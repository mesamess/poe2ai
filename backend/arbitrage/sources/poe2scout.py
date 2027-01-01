"""poe2scout.com API adapter (primary source: mirrors GGG's hourly Currency Exchange digest)."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any
from urllib.parse import quote

from ..http import HttpClient, SourceError
from ..timeutil import parse_ts
from .models import Currency, ExchangeSnapshot, PairObservation

log = logging.getLogger(__name__)
SOURCE = "poe2scout"


def _f(x: Any) -> float:
    """Coerce API numbers (which may arrive as strings) to float."""
    if x is None:
        return 0.0
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


class Poe2ScoutSource:
    def __init__(self, http: HttpClient, base: str, realm: str, ttl: dict[str, int]) -> None:
        self.http = http
        self.base = base.rstrip("/")
        self.realm = realm
        self.ttl = ttl

    def _league_url(self, league: str, path: str) -> str:
        return f"{self.base}/{self.realm}/Leagues/{quote(league)}/{path}"

    async def leagues(self) -> list[dict[str, Any]]:
        res = await self.http.get(f"{self.base}/{self.realm}/Leagues", ttl=self.ttl.get("scout_leagues", 3600))
        return res.json()

    async def current_league(self) -> str:
        leagues = await self.leagues()
        current = [lg for lg in leagues if lg.get("IsCurrent") and not str(lg["Value"]).startswith("HC ")]
        if not current:
            raise SourceError("poe2scout reports no current softcore league")
        return current[0]["Value"]

    async def snapshot_info(self, league: str) -> dict[str, Any]:
        res = await self.http.get(self._league_url(league, "ExchangeSnapshot"), ttl=self.ttl.get("scout_snapshot", 120))
        data = res.json()
        return {
            "epoch": int(_f(data.get("Epoch"))),
            "volume_ex": _f(data.get("Volume")),
            "market_cap_ex": _f(data.get("MarketCap")),
            "fetched_at": res.fetched_at,
        }

    async def exchange_snapshot(self, league: str) -> ExchangeSnapshot:
        info = await self.snapshot_info(league)
        res = await self.http.get(self._league_url(league, "SnapshotPairs"), ttl=self.ttl.get("scout_pairs", 300))
        raw = res.json()
        if not isinstance(raw, list) or not raw:
            raise SourceError("poe2scout SnapshotPairs returned no data")
        snapshot_ids = {r.get("CurrencyExchangeSnapshotId") for r in raw}
        if len(snapshot_ids) > 1:
            # Never mix snapshot periods in one graph: keep the newest snapshot id only.
            newest = max(i for i in snapshot_ids if i is not None)
            log.warning("SnapshotPairs mixed %d snapshot ids; keeping %s", len(snapshot_ids), newest)
            raw = [r for r in raw if r.get("CurrencyExchangeSnapshotId") == newest]

        currencies: dict[str, Currency] = {}
        pairs: list[PairObservation] = []
        for r in raw:
            c1, c2 = r["CurrencyOne"], r["CurrencyTwo"]
            for c in (c1, c2):
                if c["ApiId"] not in currencies:
                    currencies[c["ApiId"]] = Currency(
                        id=c["ApiId"], name=c.get("Text") or c["ApiId"],
                        category=c.get("CategoryApiId") or "", icon=c.get("IconUrl"),
                    )
            d1, d2 = r.get("CurrencyOneData") or {}, r.get("CurrencyTwoData") or {}
            pairs.append(
                PairObservation(
                    a=c1["ApiId"], b=c2["ApiId"],
                    vol_a=_f(d1.get("VolumeTraded")), vol_b=_f(d2.get("VolumeTraded")),
                    value_traded_ex=_f(r.get("Volume")),
                    stock_value_a_ex=_f(d1.get("StockValue")), stock_value_b_ex=_f(d2.get("StockValue")),
                    highest_stock_a=_f(d1.get("HighestStock")), highest_stock_b=_f(d2.get("HighestStock")),
                )
            )
        return ExchangeSnapshot(
            source=SOURCE, league=league, epoch=info["epoch"], fetched_at=res.fetched_at,
            pairs=pairs, currencies=currencies, total_volume_ex=info["volume_ex"],
            market_cap_ex=info["market_cap_ex"], from_cache=res.from_cache,
        )

    async def item_history(self, league: str, item_id: int, log_count: int = 168) -> list[tuple[datetime, float, float]]:
        """Hourly price history (Exalted) for an item id (poe2scout ``ItemId``)."""
        res = await self.http.get(
            self._league_url(league, f"Items/{item_id}/History"),
            params={"logCount": log_count}, ttl=self.ttl.get("scout_history", 1800),
        )
        out = []
        for e in res.json().get("PriceHistory", []) or []:
            if not e:
                continue
            out.append((parse_ts(e["Time"]), _f(e.get("Price")), _f(e.get("Quantity"))))
        return sorted(out)

    async def currency_item_ids(self, league: str, api_id: str) -> int | None:
        res = await self.http.get(self._league_url(league, f"Currencies/{quote(api_id)}"),
                                  ttl=self.ttl.get("scout_leagues", 3600))
        data = res.json()
        return int(data["ItemId"]) if data and data.get("ItemId") is not None else None
