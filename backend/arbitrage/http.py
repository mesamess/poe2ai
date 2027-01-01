"""Resilient async HTTP client with rate limiting, retries and a TTL disk cache.

* per-host minimum interval between requests
* exponential backoff with jitter on network errors, 429 and 5xx (honours Retry-After)
* TTL cache on disk keyed by URL; on failure, a stale cached copy is served (stale-if-error)
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

log = logging.getLogger(__name__)


class SourceError(RuntimeError):
    """Raised when a source cannot be fetched and no cached copy exists."""


@dataclass
class FetchResult:
    body: str
    fetched_at: float        # unix time when the body was originally downloaded
    from_cache: bool
    stale: bool = False      # served from cache after a failed refresh

    def json(self) -> Any:
        return json.loads(self.body)


class HttpClient:
    def __init__(
        self,
        cache_dir: str | Path,
        user_agent: str,
        timeout: float = 20.0,
        max_retries: int = 4,
        backoff_base: float = 1.5,
        min_interval: dict[str, float] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.min_interval = min_interval or {}
        self._last_request: dict[str, float] = {}
        self._host_locks: dict[str, asyncio.Lock] = {}
        self._client = httpx.AsyncClient(
            headers={"User-Agent": user_agent, "Accept": "application/json, text/html;q=0.9"},
            timeout=timeout,
            follow_redirects=True,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------ cache
    def _cache_path(self, key: str) -> Path:
        return self.cache_dir / (hashlib.sha256(key.encode()).hexdigest()[:32] + ".json")

    def _read_cache(self, key: str) -> tuple[str, float] | None:
        p = self._cache_path(key)
        if not p.exists():
            return None
        try:
            obj = json.loads(p.read_text())
            return obj["body"], float(obj["fetched_at"])
        except Exception:  # corrupt cache entry
            return None

    def _write_cache(self, key: str, body: str, fetched_at: float) -> None:
        p = self._cache_path(key)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"key": key, "fetched_at": fetched_at, "body": body}))
        tmp.replace(p)

    # -------------------------------------------------------------- throttle
    async def _throttle(self, host: str) -> None:
        lock = self._host_locks.setdefault(host, asyncio.Lock())
        async with lock:
            interval = self.min_interval.get(host, 0.0)
            wait = self._last_request.get(host, 0.0) + interval - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_request[host] = time.monotonic()

    # ------------------------------------------------------------------ main
    async def get(self, url: str, params: dict[str, Any] | None = None, ttl: float = 0) -> FetchResult:
        req = self._client.build_request("GET", url, params=params)
        key = str(req.url)
        cached = self._read_cache(key)
        now = time.time()
        if cached and ttl > 0 and now - cached[1] < ttl:
            return FetchResult(cached[0], cached[1], from_cache=True)

        host = urlparse(key).netloc
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            await self._throttle(host)
            try:
                resp = await self._client.send(req)
                if resp.status_code == 429 or resp.status_code >= 500:
                    retry_after = resp.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after and retry_after.isdigit() else None
                    raise _Retryable(f"HTTP {resp.status_code}", delay)
                if resp.status_code >= 400:
                    raise SourceError(f"GET {key} -> HTTP {resp.status_code}: {resp.text[:200]}")
                body = resp.text
                fetched = time.time()
                self._write_cache(key, body, fetched)
                return FetchResult(body, fetched, from_cache=False)
            except SourceError:
                raise
            except (_Retryable, httpx.TransportError) as exc:
                last_exc = exc
                if attempt >= self.max_retries:
                    break
                delay = getattr(exc, "delay", None) or self.backoff_base * (2**attempt)
                delay = min(delay, 60.0) * (0.75 + random.random() * 0.5)
                log.warning("GET %s failed (%s); retry %d/%d in %.1fs", key, exc, attempt + 1, self.max_retries, delay)
                await asyncio.sleep(delay)

        if cached:
            log.warning("Serving stale cache for %s after failure: %s", key, last_exc)
            return FetchResult(cached[0], cached[1], from_cache=True, stale=True)
        raise SourceError(f"GET {key} failed after {self.max_retries + 1} attempts: {last_exc}")


class _Retryable(Exception):
    def __init__(self, msg: str, delay: float | None = None) -> None:
        super().__init__(msg)
        self.delay = delay
