"""poe.ninja PoE2 economy adapter (secondary source / confirmation + daily history)."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..http import HttpClient, SourceError
from .models import Currency, PairRateRef, Valuation

log = logging.getLogger(__name__)
SOURCE = "poe.ninja"


class PoeNinjaSource:
    def __init__(self, http: HttpClient, base: str, types: list[str], ttl: dict[str, int]) -> None:
        self.http = http
        self.base = base.rstrip("/")
        self.types = types
        self.ttl = ttl
        self._details_ids: dict[str, tuple[str, str]] = {}   # currency id -> (type, detailsId)

    async def leagues(self) -> list[dict[str, Any]]:
        res = await self.http.get(f"{self.base}/poe2/api/data/index-state", ttl=self.ttl.get("ninja_leagues", 3600))
        return res.json().get("economyLeagues", [])

    async def overview(self, league: str, type_: str) -> tuple[dict[str, Any], float]:
        res = await self.http.get(
            f"{self.base}/poe2/api/economy/exchange/current/overview",
            params={"league": league, "type": type_}, ttl=self.ttl.get("ninja_overview", 600),
        )
        return res.json(), res.fetched_at

    async def valuations(self, league: str) -> tuple[list[Valuation], dict[str, Currency]]:
        """All items across configured categories, valued in Divine (poe.ninja primary) and Exalted."""
        results = await asyncio.gather(*(self.overview(league, t) for t in self.types), return_exceptions=True)
        vals: list[Valuation] = []
        currencies: dict[str, Currency] = {}
        for type_, res in zip(self.types, results):
            if isinstance(res, Exception):
                log.warning("poe.ninja overview %s failed: %s", type_, res)
                continue
            data, fetched_at = res
            core = data.get("core") or {}
            ex_per_div = (core.get("rates") or {}).get("exalted")
            if core.get("primary") != "divine" or not ex_per_div:
                log.warning("poe.ninja %s: unexpected core currency %s", type_, core.get("primary"))
                continue
            items = {it["id"]: it for it in data.get("items", [])}
            for ln in data.get("lines", []):
                cid = ln["id"]
                it = items.get(cid, {})
                currencies[cid] = Currency(cid, it.get("name", cid), it.get("category", type_), it.get("image"))
                if it.get("detailsId"):
                    self._details_ids[cid] = (type_, it["detailsId"])
                pv = ln.get("primaryValue")
                if not pv:
                    continue
                spark = ln.get("sparkline") or {}
                vals.append(
                    Valuation(
                        currency_id=cid, source=SOURCE, value_div=float(pv), value_ex=float(pv) * float(ex_per_div),
                        volume=ln.get("volumePrimaryValue"), change_7d_pct=spark.get("totalChange"),
                        sparkline=spark.get("data"), fetched_at=fetched_at,
                        extra={"max_volume_currency": ln.get("maxVolumeCurrency"),
                               "max_volume_rate": ln.get("maxVolumeRate"), "type": type_},
                    )
                )
            # core currencies (divine itself, etc.) are not always in lines
            for cur in core.get("items", []):
                currencies.setdefault(cur["id"], Currency(cur["id"], cur["name"], cur.get("category", ""), cur.get("image")))
                if cur.get("detailsId"):
                    self._details_ids.setdefault(cur["id"], (type_, cur["detailsId"]))
        if not vals:
            raise SourceError("poe.ninja returned no valuations")
        # divine itself: value 1 div
        if not any(v.currency_id == "divine" for v in vals):
            ref = next((v for v in vals if v.currency_id == "exalted"), None)
            if ref and ref.value_div > 0:
                vals.append(Valuation("divine", SOURCE, value_ex=1 / ref.value_div, value_div=1.0, fetched_at=ref.fetched_at))
        return vals, currencies

    async def pair_details(self, league: str, currency_id: str) -> list[PairRateRef]:
        """Pair rates of ``currency_id`` vs divine/exalted/chaos with 21-day daily history."""
        if currency_id not in self._details_ids:
            await self.valuations(league)
        if currency_id not in self._details_ids:
            return []
        type_, details_id = self._details_ids[currency_id]
        res = await self.http.get(
            f"{self.base}/poe2/api/economy/exchange/current/details",
            params={"league": league, "type": type_, "id": details_id}, ttl=self.ttl.get("ninja_details", 1800),
        )
        out = []
        for p in res.json().get("pairs", []):
            if not p.get("rate"):
                continue
            hist = [(h["timestamp"][:10], float(h["rate"])) for h in p.get("history", []) if h.get("rate")]
            out.append(PairRateRef(frm=currency_id, to=p["id"], rate=float(p["rate"]), source=SOURCE,
                                   volume=p.get("volumePrimaryValue"), history=sorted(hist)))
        return out
