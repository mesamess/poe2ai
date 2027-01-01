"""Backfill hourly price history from poe2scout so charts/analytics work before we have collected our own."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from .sources.poe2scout import Poe2ScoutSource
from .storage.repository import Repository

if TYPE_CHECKING:
    from .context import AppContext

log = logging.getLogger(__name__)
HISTORY_SOURCE = "scout-history"


async def backfill_one(repo: Repository, scout: Poe2ScoutSource, league: str, cid: str, hours: int = 168) -> int:
    cur = repo.currencies().get(cid)
    item_id = cur.get("scout_item_id") if cur else None
    if not item_id:
        item_id = await scout.currency_item_ids(league, cid)
        if not item_id:
            return 0
        repo.set_scout_item_id(cid, item_id)
    hist = await scout.item_history(league, item_id, hours)
    pts = [(int(ts.timestamp()) // 3600 * 3600, price, qty) for ts, price, qty in hist if price > 0]
    return repo.import_history_points(league, cid, pts, HISTORY_SOURCE)


async def backfill_currency(ctx: "AppContext", league: str, cid: str, hours: int = 168) -> int:
    return await backfill_one(ctx.repo, ctx.scanner.scout, league, cid, hours)


async def backfill_many(repo: Repository, scout: Poe2ScoutSource, league: str, cids: list[str], hours: int) -> int:
    total = 0
    for cid in cids:
        try:
            total += await backfill_one(repo, scout, league, cid, hours)
        except Exception as exc:
            log.warning("backfill %s failed: %s", cid, exc)
    return total


async def backfill_history(ctx: "AppContext", hours: int = 168, top: int = 40) -> int:
    st = ctx.scanner.state
    if st is None and not ctx.scanner.restore_from_db():
        await ctx.scanner.scan(force=True)
    st = ctx.scanner.state
    if st is None:
        return 0
    liquid = [cid for cid, _ in sorted(st.consensus.volume_ex.items(), key=lambda kv: kv[1], reverse=True)[:top]]
    watch = [w["currency_id"] for w in ctx.repo.watchlist()]
    return await backfill_many(ctx.repo, ctx.scanner.scout, st.league, list(dict.fromkeys(watch + liquid)), hours)
