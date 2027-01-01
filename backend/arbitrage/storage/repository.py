"""Data-access functions. All writes for one scan happen inside a single transaction."""
from __future__ import annotations

import statistics
import time
from collections import defaultdict
from typing import Any, Iterable

from sqlalchemy import and_, delete, desc, func, insert, select, update
from sqlalchemy.engine import Connection, Engine

from ..sources.models import Currency, ExchangeSnapshot, Valuation
from . import db


class Repository:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    # ------------------------------------------------------------- currencies
    def upsert_currencies(self, conn: Connection, items: Iterable[Currency]) -> None:
        existing = {r.id: r for r in conn.execute(select(db.currencies.c.id, db.currencies.c.icon, db.currencies.c.category))}
        new = []
        for c in items:
            row = existing.get(c.id)
            if row is None:
                new.append({"id": c.id, "name": c.name, "category": c.category, "icon": c.icon})
                existing[c.id] = c  # type: ignore[assignment]
            elif (not row.icon and c.icon) or (not row.category and c.category):
                conn.execute(update(db.currencies).where(db.currencies.c.id == c.id)
                             .values(icon=row.icon or c.icon, category=row.category or c.category))
        if new:
            conn.execute(insert(db.currencies), new)

    def currencies(self) -> dict[str, dict[str, Any]]:
        with self.engine.connect() as conn:
            return {r.id: dict(r._mapping) for r in conn.execute(select(db.currencies))}

    def set_scout_item_id(self, cid: str, item_id: int) -> None:
        with self.engine.begin() as conn:
            conn.execute(update(db.currencies).where(db.currencies.c.id == cid).values(scout_item_id=item_id))

    # -------------------------------------------------------------- snapshots
    def find_snapshot(self, league: str, source: str, epoch: int) -> int | None:
        with self.engine.connect() as conn:
            return conn.execute(
                select(db.snapshots.c.id).where(and_(db.snapshots.c.league == league, db.snapshots.c.source == source,
                                                     db.snapshots.c.epoch == epoch))
            ).scalar()

    def insert_snapshot(self, conn: Connection, snap: ExchangeSnapshot) -> int:
        res = conn.execute(insert(db.snapshots).values(
            league=snap.league, source=snap.source, epoch=snap.epoch, fetched_at=snap.fetched_at,
            n_pairs=len(snap.pairs), total_volume_ex=snap.total_volume_ex, market_cap_ex=snap.market_cap_ex,
        ))
        sid = res.inserted_primary_key[0]
        rows = [
            {"snapshot_id": sid, "a": p.a, "b": p.b, "vol_a": p.vol_a, "vol_b": p.vol_b, "value_ex": p.value_traded_ex,
             "hs_a": p.highest_stock_a, "hs_b": p.highest_stock_b, "sv_a": p.stock_value_a_ex, "sv_b": p.stock_value_b_ex}
            for p in snap.pairs if p.has_volume
        ]
        if rows:
            conn.execute(insert(db.pair_obs), rows)
        return sid

    def insert_aux_snapshot(self, conn: Connection, league: str, source: str, epoch: int, fetched_at: float) -> int:
        existing = conn.execute(select(db.snapshots.c.id).where(and_(
            db.snapshots.c.league == league, db.snapshots.c.source == source, db.snapshots.c.epoch == epoch))).scalar()
        if existing:
            return existing
        return conn.execute(insert(db.snapshots).values(league=league, source=source, epoch=epoch,
                                                        fetched_at=fetched_at, n_pairs=0)).inserted_primary_key[0]

    def insert_valuations(self, conn: Connection, snapshot_id: int, rows: list[dict[str, Any]], replace: bool = False) -> None:
        if replace:
            conn.execute(delete(db.valuations).where(db.valuations.c.snapshot_id == snapshot_id))
        if rows:
            conn.execute(insert(db.valuations), [{"snapshot_id": snapshot_id, **r} for r in rows])

    def latest_snapshot(self, league: str, source: str = "poe2scout") -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            r = conn.execute(select(db.snapshots).where(and_(db.snapshots.c.league == league, db.snapshots.c.source == source))
                             .order_by(desc(db.snapshots.c.epoch)).limit(1)).first()
            return dict(r._mapping) if r else None

    def publish_lags(self, league: str, n: int = 24) -> list[float]:
        """Seconds between the end of each hourly window and when we first fetched it (upper bound on GGG/poe2scout lag)."""
        with self.engine.connect() as conn:
            rows = conn.execute(select(db.snapshots.c.epoch, db.snapshots.c.fetched_at).where(and_(
                db.snapshots.c.league == league, db.snapshots.c.source == "poe2scout"))
                .order_by(desc(db.snapshots.c.epoch)).limit(n)).all()
        return [r.fetched_at - (r.epoch + 3600) for r in rows if r.fetched_at > r.epoch + 3600]

    def snapshot_pairs(self, snapshot_id: int) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(select(db.pair_obs).where(db.pair_obs.c.snapshot_id == snapshot_id))]

    def pair_rate_medians(self, league: str, n_snapshots: int = 24, before_epoch: int | None = None) -> dict[tuple[str, str], float]:
        """Median VWAP (b per a) per pair over the last ``n_snapshots`` stored poe2scout snapshots."""
        with self.engine.connect() as conn:
            q = select(db.snapshots.c.id).where(and_(db.snapshots.c.league == league, db.snapshots.c.source == "poe2scout"))
            if before_epoch is not None:
                q = q.where(db.snapshots.c.epoch < before_epoch)
            ids = [r[0] for r in conn.execute(q.order_by(desc(db.snapshots.c.epoch)).limit(n_snapshots))]
            if not ids:
                return {}
            rates: dict[tuple[str, str], list[float]] = defaultdict(list)
            for r in conn.execute(select(db.pair_obs.c.a, db.pair_obs.c.b, db.pair_obs.c.vol_a, db.pair_obs.c.vol_b)
                                  .where(db.pair_obs.c.snapshot_id.in_(ids))):
                if r.vol_a > 0 and r.vol_b > 0:
                    rates[(r.a, r.b)].append(r.vol_b / r.vol_a)
        return {k: statistics.median(v) for k, v in rates.items() if len(v) >= 2}

    def pair_history(self, league: str, a: str, b: str, limit: int = 500) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            q = (select(db.snapshots.c.epoch, db.pair_obs.c.a, db.pair_obs.c.b, db.pair_obs.c.vol_a, db.pair_obs.c.vol_b,
                        db.pair_obs.c.value_ex)
                 .join(db.snapshots, db.snapshots.c.id == db.pair_obs.c.snapshot_id)
                 .where(and_(db.snapshots.c.league == league,
                             ((db.pair_obs.c.a == a) & (db.pair_obs.c.b == b)) | ((db.pair_obs.c.a == b) & (db.pair_obs.c.b == a))))
                 .order_by(desc(db.snapshots.c.epoch)).limit(limit))
            out = []
            for r in conn.execute(q):
                rate = r.vol_b / r.vol_a if r.a == a else r.vol_a / r.vol_b
                out.append({"epoch": r.epoch, "rate": rate, "value_ex": r.value_ex})
            return sorted(out, key=lambda x: x["epoch"])

    def valuation_series(self, league: str, currency_ids: list[str] | None, source: str = "consensus",
                         since_epoch: int = 0) -> dict[str, list[tuple[float, float, float | None]]]:
        """{cid: [(epoch, value_ex, volume_ex)]} ordered by time."""
        with self.engine.connect() as conn:
            q = (select(db.snapshots.c.epoch, db.valuations.c.currency_id, db.valuations.c.value_ex, db.valuations.c.volume_ex)
                 .join(db.snapshots, db.snapshots.c.id == db.valuations.c.snapshot_id)
                 .where(and_(db.snapshots.c.league == league, db.valuations.c.source == source,
                             db.snapshots.c.epoch >= since_epoch)))
            if currency_ids:
                q = q.where(db.valuations.c.currency_id.in_(currency_ids))
            out: dict[str, list] = defaultdict(list)
            for r in conn.execute(q.order_by(db.snapshots.c.epoch)):
                out[r.currency_id].append((float(r.epoch), r.value_ex, r.volume_ex))
            return dict(out)

    def latest_valuations(self, snapshot_id: int) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(select(db.valuations).where(db.valuations.c.snapshot_id == snapshot_id))]

    def valuations_at_or_before(self, league: str, epoch: int, source: str = "consensus") -> dict[str, float]:
        with self.engine.connect() as conn:
            sid = conn.execute(select(db.snapshots.c.id).where(and_(
                db.snapshots.c.league == league, db.snapshots.c.source == "poe2scout", db.snapshots.c.epoch <= epoch))
                .order_by(desc(db.snapshots.c.epoch)).limit(1)).scalar()
            if not sid:
                return {}
            return {r.currency_id: r.value_ex for r in conn.execute(
                select(db.valuations.c.currency_id, db.valuations.c.value_ex)
                .where(and_(db.valuations.c.snapshot_id == sid, db.valuations.c.source == source)))}

    def import_history_points(self, league: str, cid: str, points: list[tuple[int, float, float | None]], source: str) -> int:
        """Backfill valuation history (epoch, value_ex, volume) without duplicating existing points."""
        n = 0
        with self.engine.begin() as conn:
            for epoch, value_ex, vol in points:
                sid = self.insert_aux_snapshot(conn, league, source, epoch, time.time())
                exists = conn.execute(select(func.count()).select_from(db.valuations).where(and_(
                    db.valuations.c.snapshot_id == sid, db.valuations.c.currency_id == cid))).scalar()
                if exists:
                    continue
                conn.execute(insert(db.valuations).values(snapshot_id=sid, currency_id=cid, source=source,
                                                          value_ex=value_ex, value_div=0.0, volume_ex=vol))
                n += 1
        return n

    # ------------------------------------------------------------------ scans
    def create_scan(self, league: str) -> int:
        with self.engine.begin() as conn:
            return conn.execute(insert(db.scans).values(league=league, started_at=time.time(), status="running")).inserted_primary_key[0]

    def finish_scan(self, scan_id: int, conn: Connection | None = None, **values: Any) -> None:
        values.setdefault("finished_at", time.time())
        stmt = update(db.scans).where(db.scans.c.id == scan_id).values(**values)
        if conn is not None:
            conn.execute(stmt)
        else:
            with self.engine.begin() as c:
                c.execute(stmt)

    def latest_scan(self, league: str | None = None, status: str | None = "ok") -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            q = select(db.scans)
            if league:
                q = q.where(db.scans.c.league == league)
            if status:
                q = q.where(db.scans.c.status == status)
            r = conn.execute(q.order_by(desc(db.scans.c.id)).limit(1)).first()
            return dict(r._mapping) if r else None

    def recent_scans(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(select(db.scans).order_by(desc(db.scans.c.id)).limit(limit))]

    def insert_opportunities(self, conn: Connection, scan_id: int, opps: list[dict[str, Any]]) -> None:
        if not opps:
            return
        conn.execute(insert(db.opportunities), [{
            "scan_id": scan_id, "key": o["key"], "kind": o["kind"], "tier": o["tier"], "status": o["status"],
            "start": o["start"], "n_steps": o["n_steps"], "theoretical_edge": o["theoretical_edge"],
            "net_roi": o["net_roi"], "net_profit_div": o["net_profit_div"], "confidence": o["confidence"],
            "liquidity_score": o["liquidity_score"], "data": o,
        } for o in opps])

    def scan_opportunities(self, scan_id: int) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            return [r.data for r in conn.execute(select(db.opportunities.c.data).where(db.opportunities.c.scan_id == scan_id)
                                                 .order_by(db.opportunities.c.id))]

    def opportunity_history(self, key: str, limit: int = 200) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            q = (select(db.scans.c.epoch, db.scans.c.finished_at, db.opportunities.c.tier, db.opportunities.c.net_roi,
                        db.opportunities.c.net_profit_div, db.opportunities.c.confidence)
                 .join(db.scans, db.scans.c.id == db.opportunities.c.scan_id)
                 .where(db.opportunities.c.key == key).order_by(desc(db.scans.c.id)).limit(limit))
            return [dict(r._mapping) for r in conn.execute(q)][::-1]

    # --------------------------------------------------------------- tracking
    def active_tracking(self, league: str) -> dict[str, dict[str, Any]]:
        with self.engine.connect() as conn:
            return {r.key: dict(r._mapping) for r in conn.execute(
                select(db.tracking).where(and_(db.tracking.c.league == league, db.tracking.c.active.is_(True))))}

    def update_tracking(self, conn: Connection, league: str, epoch: int, opps: list[dict[str, Any]], now: float) -> dict[str, int]:
        from ..engine.opportunities import TIER_RANK
        active = {r.key: dict(r._mapping) for r in conn.execute(
            select(db.tracking).where(and_(db.tracking.c.league == league, db.tracking.c.active.is_(True))))}
        seen = set()
        opened = continued = 0
        for o in opps:
            k = o["key"]
            seen.add(k)
            row = active.get(k)
            if row:
                if row["last_epoch"] == epoch:
                    continue
                best_tier = o["tier"] if TIER_RANK[o["tier"]] > TIER_RANK.get(row["best_tier"] or "theoretical", 0) else row["best_tier"]
                conn.execute(update(db.tracking).where(db.tracking.c.id == row["id"]).values(
                    last_seen_at=now, last_epoch=epoch, epochs_seen=row["epochs_seen"] + 1,
                    best_roi=max(row["best_roi"] or -1e9, o["net_roi"]), last_roi=o["net_roi"], best_tier=best_tier))
                continued += 1
            else:
                conn.execute(insert(db.tracking).values(
                    key=k, league=league, kind=o["kind"], n_steps=o["n_steps"], categories=",".join(o.get("categories", [])),
                    first_seen_at=now, last_seen_at=now, first_epoch=epoch, last_epoch=epoch, epochs_seen=1,
                    best_roi=o["net_roi"], last_roi=o["net_roi"], best_tier=o["tier"], active=True))
                opened += 1
        closed = 0
        for k, row in active.items():
            if k not in seen and row["last_epoch"] != epoch:
                conn.execute(update(db.tracking).where(db.tracking.c.id == row["id"]).values(active=False, closed_at=now))
                closed += 1
        return {"opened": opened, "continued": continued, "closed": closed}

    def lifetime_stats(self, league: str) -> dict[str, Any]:
        with self.engine.connect() as conn:
            rows = [dict(r._mapping) for r in conn.execute(select(db.tracking).where(db.tracking.c.league == league))]
        groups: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            groups[f"{r['best_tier']}|{r['n_steps']}"].append(r)
        out = []
        for g, rs in groups.items():
            tier, steps = g.split("|")
            closed = [r["epochs_seen"] for r in rs if not r["active"]]
            out.append({
                "tier": tier, "n_steps": int(steps), "count": len(rs), "active": sum(1 for r in rs if r["active"]),
                "closed": len(closed),
                "median_epochs_closed": statistics.median(closed) if closed else None,
                "mean_epochs_closed": round(sum(closed) / len(closed), 2) if closed else None,
                "share_persisting_3h": round(sum(1 for r in rs if r["epochs_seen"] >= 3) / len(rs), 3),
                "median_best_roi": statistics.median([r["best_roi"] for r in rs if r["best_roi"] is not None] or [0]),
            })
        out.sort(key=lambda x: (x["tier"], x["n_steps"]))
        longest = sorted(rows, key=lambda r: r["epochs_seen"], reverse=True)[:25]
        return {"groups": out, "longest": longest, "total": len(rows)}

    # ----------------------------------------------------------------- alerts
    def add_alert(self, kind: str, key: str | None, message: str, payload: dict | None = None, delivered: bool = False) -> None:
        with self.engine.begin() as conn:
            conn.execute(insert(db.alerts).values(created_at=time.time(), kind=kind, key=key, message=message,
                                                  payload=payload, delivered=delivered))

    def recent_alert(self, kind: str, key: str, since: float) -> bool:
        with self.engine.connect() as conn:
            return bool(conn.execute(select(func.count()).select_from(db.alerts).where(and_(
                db.alerts.c.kind == kind, db.alerts.c.key == key, db.alerts.c.created_at >= since))).scalar())

    def alerts(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(select(db.alerts).order_by(desc(db.alerts.c.id)).limit(limit))]

    # ------------------------------------------------------ watchlist / trades
    def watchlist(self) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(select(db.watchlist).order_by(db.watchlist.c.added_at))]

    def add_watch(self, cid: str, note: str | None) -> None:
        with self.engine.begin() as conn:
            conn.execute(delete(db.watchlist).where(db.watchlist.c.currency_id == cid))
            conn.execute(insert(db.watchlist).values(currency_id=cid, note=note, added_at=time.time()))

    def remove_watch(self, cid: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(delete(db.watchlist).where(db.watchlist.c.currency_id == cid))

    def trades(self, trade_id: int | None = None) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            q = select(db.trades).order_by(desc(func.coalesce(db.trades.c.finished_at, db.trades.c.started_at,
                                                              db.trades.c.created_at)))
            if trade_id is not None:
                q = q.where(db.trades.c.id == trade_id)
            rows = [dict(r._mapping) for r in conn.execute(q)]
            legs: dict[int, list[dict[str, Any]]] = defaultdict(list)
            if rows:
                for r in conn.execute(select(db.trade_legs).where(db.trade_legs.c.trade_id.in_([t["id"] for t in rows]))
                                      .order_by(db.trade_legs.c.idx)):
                    legs[r.trade_id].append(dict(r._mapping))
        for t in rows:
            t["legs"] = legs.get(t["id"], [])
        return rows

    def add_trade(self, legs: list[dict[str, Any]] | None = None, **values: Any) -> int:
        values.setdefault("created_at", time.time())
        with self.engine.begin() as conn:
            tid = conn.execute(insert(db.trades).values(**values)).inserted_primary_key[0]
            self._write_legs(conn, tid, legs or [])
        return tid

    def update_trade(self, trade_id: int, legs: list[dict[str, Any]] | None = None, **values: Any) -> None:
        with self.engine.begin() as conn:
            if values:
                conn.execute(update(db.trades).where(db.trades.c.id == trade_id).values(**values))
            if legs is not None:
                conn.execute(delete(db.trade_legs).where(db.trade_legs.c.trade_id == trade_id))
                self._write_legs(conn, trade_id, legs)

    @staticmethod
    def _write_legs(conn: Connection, trade_id: int, legs: list[dict[str, Any]]) -> None:
        if legs:   # every row needs the same keys for a multi-row insert (unpriced steps lack the rate fields)
            cols = [c.name for c in db.trade_legs.c if c.name != "id"]
            rows = [{**{c: leg.get(c) for c in cols}, "trade_id": trade_id, "idx": i} for i, leg in enumerate(legs)]
            conn.execute(insert(db.trade_legs), rows)

    def delete_trade(self, trade_id: int) -> None:
        with self.engine.begin() as conn:
            conn.execute(delete(db.trade_legs).where(db.trade_legs.c.trade_id == trade_id))
            conn.execute(update(db.game_events).where(db.game_events.c.trade_id == trade_id).values(trade_id=None))
            conn.execute(delete(db.trades).where(db.trades.c.id == trade_id))

    # ------------------------------------------------------------ gold fees
    def upsert_gold_fees(self, fees: dict[str, float]) -> None:
        if not fees:
            return
        now = time.time()
        with self.engine.begin() as conn:
            conn.execute(delete(db.gold_fees).where(db.gold_fees.c.currency_id.in_(list(fees))))
            conn.execute(insert(db.gold_fees), [{"currency_id": c, "gold": g, "updated_at": now} for c, g in fees.items()])

    def gold_fees(self) -> dict[str, float]:
        with self.engine.connect() as conn:
            return {r.currency_id: r.gold for r in conn.execute(select(db.gold_fees))}

    # ------------------------------------------------------------ game log
    def insert_game_events(self, events: Iterable[Any]) -> int:
        """Store events, ignoring ones already stored (same time and text). Returns how many were new."""
        events = list(events)
        if not events:
            return 0
        lo, hi = min(e.at for e in events), max(e.at for e in events)
        with self.engine.begin() as conn:
            have = {(r.at, r.text) for r in conn.execute(select(db.game_events.c.at, db.game_events.c.text)
                                                         .where(db.game_events.c.at.between(lo, hi)))}
            new, seen = [], set()
            for e in events:
                k = (e.at, e.text)
                if k not in have and k not in seen:
                    seen.add(k)
                    new.append({"at": e.at, "kind": e.kind, "text": e.text})
            if new:
                conn.execute(insert(db.game_events), new)
        return len(new)

    def game_events(self, since: float | None = None, limit: int = 200,
                    kinds: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        q = select(db.game_events).order_by(desc(db.game_events.c.at)).limit(limit)
        if since is not None:
            q = q.where(db.game_events.c.at >= since)
        if kinds:
            q = q.where(db.game_events.c.kind.in_(kinds))
        with self.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(q)]

    def link_game_events(self, trade_id: int, start: float, end: float) -> int:
        with self.engine.begin() as conn:
            return conn.execute(update(db.game_events).where(and_(
                db.game_events.c.at.between(start, end), db.game_events.c.trade_id.is_(None),
                db.game_events.c.kind.like("exchange-%"))).values(trade_id=trade_id)).rowcount

    # -------------------------------------------------------------- retention
    def prune(self, retention_days: int) -> int:
        cutoff = time.time() - retention_days * 86400
        with self.engine.begin() as conn:
            old = [r[0] for r in conn.execute(select(db.snapshots.c.id).where(db.snapshots.c.epoch < cutoff))]
            if old:
                conn.execute(delete(db.pair_obs).where(db.pair_obs.c.snapshot_id.in_(old)))
                conn.execute(delete(db.valuations).where(db.valuations.c.snapshot_id.in_(old)))
                conn.execute(delete(db.snapshots).where(db.snapshots.c.id.in_(old)))
            old_scans = [r[0] for r in conn.execute(select(db.scans.c.id).where(db.scans.c.started_at < cutoff))]
            if old_scans:
                conn.execute(delete(db.opportunities).where(db.opportunities.c.scan_id.in_(old_scans)))
                conn.execute(delete(db.scans).where(db.scans.c.id.in_(old_scans)))
        return len(old)
