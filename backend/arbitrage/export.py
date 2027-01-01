"""Export a read-only static copy of the dashboard's data (for GitHub Pages).

One run = refresh the market (scan if a new hourly snapshot exists) and write the JSON the
frontend needs into ``out``. The frontend's static mode (``VITE_STATIC=1``) reads these files
instead of calling the API; filtering that the API does server-side is repeated client-side.

Files are produced by calling the real API in-process, so the JSON is identical to what the
local app serves.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from pathlib import Path
from typing import Any

from .config import AppConfig, load_config

log = logging.getLogger(__name__)

# frontend URL -> file (must match frontend/src/staticApi.ts)
FIXED = {
    "/api/status": "status.json",
    "/api/opportunities?primary_only=false&include_theoretical=true&limit=100000": "opportunities.json",
    "/api/market/currencies": "market-currencies.json",
    "/api/analytics/rankings?min_volume_ex=5000": "analytics-rankings.json",
    "/api/analytics/correlation?top=18": "analytics-correlation.json",
    "/api/analytics/lifetimes": "analytics-lifetimes.json",
    "/api/analytics/movers": "analytics-movers.json",
    "/api/market/cross-source?min_discrepancy=15&limit=60": "market-cross-source.json",
    "/api/market/anomalies?limit=60": "market-anomalies.json",
    "/api/journal/market": "journal-market.json",     # browser-side journal on the hosted page
    "/api/route/graph": "route-graph.json",           # browser-side pricing of custom chains
}


def safe_name(key: str) -> str:
    """File-safe form of an opportunity key or currency id (same rule in staticApi.ts)."""
    return re.sub(r"[^A-Za-z0-9-]", "_", key)


async def refresh_market(cfg: AppConfig) -> dict[str, Any]:
    from .context import build_context
    ctx = build_context(cfg)
    try:
        sc = ctx.scanner
        sc.restore_from_db()                      # so an unchanged snapshot is skipped, not re-scanned
        res = await sc.scan()
        # history for the most liquid currencies: every 3rd hour, or when we have none yet
        if sc.state and (time.gmtime().tm_hour % 3 == 0 or not sc.repo.valuation_series(
                sc.state.league, ["divine"], "scout-history", int(time.time() - 86400))):
            await sc.refresh_history(every_seconds=0)
        return res
    finally:
        await ctx.http.aclose()


def write_files(cfg: AppConfig, out: Path, currency_details: int) -> dict[str, Any]:
    from fastapi.testclient import TestClient

    from .api.app import create_app
    from .context import build_context

    out.mkdir(parents=True, exist_ok=True)
    (out / "opportunity").mkdir(exist_ok=True)
    (out / "currency").mkdir(exist_ok=True)
    ctx = build_context(cfg)
    written = 0

    def dump(name: str, payload: Any, shared_currencies: bool = False) -> None:
        nonlocal written
        if shared_currencies:                    # the 600-entry currency map is written once (currencies.json)
            payload = {k: v for k, v in payload.items() if k != "currencies"}
        (out / name).write_text(json.dumps(payload, separators=(",", ":")))
        written += 1

    with TestClient(create_app(ctx, start_scanner=False)) as c:
        for url, name in FIXED.items():
            r = c.get(url)
            if r.status_code != 200:
                raise RuntimeError(f"{url} -> {r.status_code}: {r.text[:200]}")
            dump(name, r.json())
        st = ctx.scanner.state
        assert st is not None
        dump("currencies.json", {cid: {"name": cur.name, "icon": cur.icon, "category": cur.category}
                                 for cid, cur in st.currencies.items()})
        for o in st.opportunities:
            r = c.get("/api/opportunities/detail", params={"key": o["key"]})
            if r.status_code == 200:
                dump(f"opportunity/{safe_name(o['key'])}.json", r.json(), shared_currencies=True)
        # currency details: the most traded currencies plus everything on a tradable route
        by_vol = sorted(st.consensus.volume_ex.items(), key=lambda kv: kv[1], reverse=True)
        cids = [cid for cid, _ in by_vol[:currency_details]]
        cids += [cid for o in st.opportunities if o["tier"] != "theoretical" and o.get("is_primary", True) for cid in o["route"]]
        cids = list(dict.fromkeys(cids))
        for cid in cids:
            r = c.get(f"/api/market/currency/{cid}", params={"backfill": "false", "ninja": "false"})
            if r.status_code == 200:
                dump(f"currency/{safe_name(cid)}.json", r.json(), shared_currencies=True)
        meta = {"generated_at": time.time(), "epoch": st.epoch, "league": st.league,
                "currency_details": len(cids), "opportunities": len(st.opportunities)}
        dump("meta.json", meta)
    with ctx.repo.engine.connect() as conn:       # fold the WAL into the db file before it is cached
        conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
    ctx.repo.engine.dispose()
    return {**meta, "files": written}


def export_static(out: str, currency_details: int = 80, scan: bool = True) -> dict[str, Any]:
    cfg = load_config()
    res = asyncio.run(refresh_market(cfg)) if scan else {"status": "not-run"}
    log.info("Scan: %s", res.get("status"))
    if res.get("status") == "error" and not res.get("epoch"):
        log.warning("Scan failed (%s); exporting the last stored snapshot", res.get("error"))
    info = write_files(cfg, Path(out), currency_details)
    return {"scan": {k: res.get(k) for k in ("status", "epoch", "error", "message")}, **info}
