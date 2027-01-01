"""poe2db.tw Economy adapter (HTML parsing; used sparingly for enrichment).

poe2db exposes no JSON API. We parse:
  * ``/Economy``        – main-pair ratio + 24h volume per currency
  * ``/Economy_<id>``   – all pairs of a currency with 24h ratio/volume, plus daily OHLC candles of the main pair
"""
from __future__ import annotations

import html as htmllib
import json
import logging
import re
from dataclasses import dataclass

from ..http import HttpClient
from .models import Candle

log = logging.getLogger(__name__)
SOURCE = "poe2db"

_ROW = re.compile(r"<tr>(.*?)</tr>", re.S)
_TD = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_ECON_LINK = re.compile(r'href="Economy_([^"]+)"')
_NUM = re.compile(r"[-+]?\d[\d,]*\.?\d*")
_CANDLES = re.compile(r"splitData\((\[\[.*?\]\])\)", re.S)
_TITLE = re.compile(r'title:\s*\{\s*text:\s*"([^"]+)"')
_TAGS = re.compile(r"<[^>]+>")


@dataclass
class Poe2dbPair:
    """``left_qty`` of ``left`` ↔ ``right_qty`` of ``right`` (24h average), plus 24h volume."""

    left: str
    left_qty: float
    right: str
    right_qty: float
    volume_24h: float | None

    def rate(self, frm: str, to: str) -> float | None:
        if frm == self.left and to == self.right:
            return self.right_qty / self.left_qty
        if frm == self.right and to == self.left:
            return self.left_qty / self.right_qty
        return None


def _num(s: str) -> float | None:
    m = _NUM.search(s)
    return float(m.group(0).replace(",", "")) if m else None


def parse_pair_rows(page: str) -> list[Poe2dbPair]:
    out: list[Poe2dbPair] = []
    seen: set[tuple[str, str]] = set()
    for row in _ROW.findall(page):
        tds = _TD.findall(row)
        for i, td in enumerate(tds):
            if "fa-left-right" not in td:
                continue
            links = _ECON_LINK.findall(td)
            left_part, right_part = td.split("fa-left-right", 1)
            lq, rq = _num(_TAGS.sub(" ", left_part)), _num(_TAGS.sub(" ", right_part.split("</i>", 1)[-1]))
            if len(links) < 2 or not lq or not rq:
                continue
            vol = None
            for later in tds[i + 1:]:
                if "text-end" in later:
                    vol = _num(_TAGS.sub(" ", later))
            key = (links[0], links[1])
            if key not in seen:
                seen.add(key)
                out.append(Poe2dbPair(links[0], lq, links[1], rq, vol))
            break
    return out


def parse_candles(page: str) -> tuple[str | None, list[Candle]]:
    m = _CANDLES.search(page)
    if not m:
        return None, []
    try:
        raw = json.loads(m.group(1))
    except json.JSONDecodeError:
        return None, []
    title = _TITLE.search(page)
    candles = [Candle(r[0], float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in raw if len(r) >= 5]
    return (htmllib.unescape(title.group(1)) if title else None), candles


_GOLD_ROW = re.compile(r'<a class="[^"]*"[^>]*href="[^"]+">([^<]+)</a><span>([\d,.]+)</span>')


def parse_gold_fees(body: str) -> dict[str, float]:
    """poe2db's Currency Exchange page: item name -> gold fee (rows are "<a>Name</a><span>gold</span>")."""
    fees: dict[str, float] = {}
    for name, val in _GOLD_ROW.findall(body):
        try:
            fees[htmllib.unescape(name).strip()] = float(val.replace(",", ""))
        except ValueError:
            continue
    return fees


class Poe2dbSource:
    def __init__(self, http: HttpClient, base: str, ttl: dict[str, int]) -> None:
        self.http = http
        self.base = base.rstrip("/")
        self.ttl = ttl

    async def economy_overview(self) -> tuple[list[Poe2dbPair], float]:
        res = await self.http.get(f"{self.base}/Economy", ttl=self.ttl.get("poe2db_page", 3600))
        return parse_pair_rows(res.body), res.fetched_at

    async def gold_fees(self) -> tuple[dict[str, float], float]:
        res = await self.http.get(f"{self.base}/us/Currency_Exchange", ttl=self.ttl.get("poe2db_gold_fees", 86400))
        return parse_gold_fees(res.body), res.fetched_at

    async def currency_page(self, currency_id: str) -> tuple[list[Poe2dbPair], str | None, list[Candle], float]:
        res = await self.http.get(f"{self.base}/Economy_{currency_id}", ttl=self.ttl.get("poe2db_page", 3600))
        pairs = parse_pair_rows(res.body)
        title, candles = parse_candles(res.body)
        return pairs, title, candles, res.fetched_at
