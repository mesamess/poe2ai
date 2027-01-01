"""FastAPI application: JSON API under /api, built dashboard served at /."""
from __future__ import annotations

import asyncio
import logging
import math
import mimetypes
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..backfill import HISTORY_SOURCE, backfill_currency
from ..config import ROOT_DIR
from ..context import AppContext, build_context
from ..engine.analytics import correlation_matrix, series_stats
from ..engine.routing import best_routes
from ..gamelog import GameLogWatcher
from .. import journal
from ..timeutil import iso

log = logging.getLogger(__name__)

LIMITATIONS = [
    "No public source exposes an order book or executable bid/ask prices. All rates are hourly volume-weighted "
    "averages of completed Currency Exchange trades.",
    "Net profit applies an estimated spread, square-root market impact and whole-item rounding. These are model "
    "estimates, not guaranteed fills. Log real trades in the Journal to check them.",
    "poe.ninja, poe2scout and poe2db all derive from GGG's Currency Exchange data. Differences between them "
    "indicate data quality or timing, not separate markets.",
    "Routes flagged 'flip' rely on structural quote-currency premiums and usually require posting orders and waiting.",
]


class WatchIn(BaseModel):
    currency_id: str
    note: str | None = None


class LegIn(BaseModel):
    give_currency: str
    give_qty: float | None = Field(default=None, gt=0)
    get_currency: str
    get_qty: float | None = Field(default=None, ge=0)
    expected_get_qty: float | None = None


class TradeIn(BaseModel):
    description: str | None = None
    opportunity_key: str | None = None
    notes: str | None = None
    # draft: autosaved from the log-trade window before the user chose "in progress" or "finished"; not validated,
    # and left out of every statistic until it is saved properly
    status: Literal["draft", "open", "closed"] = "closed"
    started_at: float | None = None          # unix seconds
    finished_at: float | None = None
    route: list[str] | None = None
    legs: list[LegIn] = Field(default_factory=list)
    # simple one-line trade (no steps)
    currency: str | None = None
    amount_in: float | None = None
    amount_out: float | None = None
    expected_out: float | None = None
    duration_minutes: float | None = None


def _clean(x: Any) -> Any:
    """Make floats JSON-safe (no NaN/inf)."""
    if isinstance(x, float):
        return None if math.isnan(x) or math.isinf(x) else x
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    return x


def create_app(ctx: AppContext | None = None, start_scanner: bool = True) -> FastAPI:
    ctx = ctx or build_context()
    scanner, repo, cfg = ctx.scanner, ctx.repo, ctx.cfg
    watcher = GameLogWatcher(cfg.game_log, repo)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        scanner.restore_from_db()
        tasks = []
        if start_scanner and cfg.scanner.enabled:
            tasks.append(asyncio.create_task(scanner.run_forever()))
        if start_scanner and cfg.game_log.enabled:
            tasks.append(asyncio.create_task(watcher.run_forever()))
        yield
        for task in tasks:
            task.cancel()
        await ctx.http.aclose()

    app = FastAPI(title="PoE2 Arbitrage Intelligence", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["*"], allow_headers=["*"])

    def state_or_404():
        if scanner.state is None:
            raise HTTPException(503, "No market data yet. The first scan is still running or failed; see /api/status.")
        return scanner.state

    def names() -> dict[str, dict[str, Any]]:
        st = scanner.state
        if not st:
            return {}
        return {cid: {"name": c.name, "icon": c.icon, "category": c.category} for cid, c in st.currencies.items()}

    # ------------------------------------------------------------- overview
    @app.get("/api/status")
    def status() -> dict[str, Any]:
        st = scanner.state
        last_ok = repo.latest_scan(None, "ok")
        last_any = repo.latest_scan(None, None)
        out: dict[str, Any] = {
            "league": scanner.league or cfg.league, "scanner": {
                "running": scanner.running, "interval_seconds": cfg.scanner.interval_seconds,
                "last_run_at": iso(scanner.last_run_at), "next_run_at": iso(scanner.next_run_at),
                "next_snapshot_expected_at": iso(scanner.next_snapshot_expected_at()),
                "publish_lag_minutes": round(scanner.publish_lag_seconds() / 60, 1),
                "last_error": scanner.last_error,
            },
            "last_successful_scan": last_ok and {**last_ok, "started_at": iso(last_ok["started_at"]),
                                                 "finished_at": iso(last_ok["finished_at"])},
            "last_scan": last_any and {"id": last_any["id"], "status": last_any["status"], "message": last_any["message"],
                                       "finished_at": iso(last_any["finished_at"])},
            "limitations": LIMITATIONS,
        }
        if st:
            opps = st.opportunities
            prim = [o for o in opps if o.get("is_primary", True)]
            execs = [o for o in prim if o["tier"] != "theoretical"]
            high = [o for o in execs if o["tier"] == "high_confidence"]
            best = max(execs, key=lambda o: o["risk_adjusted_profit_ex"], default=None)
            out.update({
                "snapshot": {"epoch": st.epoch, "snapshot_time": iso(st.epoch + 3600), "window_start": iso(st.epoch), "age_minutes": round(st.snapshot_age_min, 1),
                             "stale": st.snapshot_age_min > cfg.detection.stale_after_minutes,
                             "fetched_at": iso(st.snapshot_fetched_at)},
                "ex_per_div": st.ex_per_div,
                "chaos_ex": st.consensus.values.get("chaos"),
                # headline rates for the header strip (consensus values in ex; the UI shows them as "1 X = n Y")
                "headline": {cid: {"value_ex": st.consensus.values[cid], "name": st.currencies[cid].name,
                                   "icon": st.currencies[cid].icon}
                             for cid in ("mirror", "divine", "chaos", "exalted")
                             if cid in st.consensus.values and cid in st.currencies},
                "currencies_tracked": len(st.consensus.values),
                "pairs_tracked": len(st.graph.edges) // 2,
                "cycles_found": st.n_cycles,
                "counts": {
                    "opportunity_families": len(execs), "high_confidence": len(high),
                    "executable_routes": sum(1 for o in opps if o["tier"] != "theoretical"),
                    "theoretical_routes": sum(1 for o in opps if o["tier"] == "theoretical"),
                },
                "best_opportunity": best,
                # one route per family; families can still share legs/liquidity, so this is an upper bound
                "aggregate_potential_profit_div": sum(max(o["net_profit_div"], 0) for o in execs),
                "aggregate_high_confidence_profit_div": sum(max(o["net_profit_div"], 0) for o in high),
                "sources": st.sources,
                "quote_bias_pct": {k: round((math.exp(v) - 1) * 100, 2) for k, v in (st.consensus.quote_bias or {}).items()},
            })
        return _clean(out)

    @app.post("/api/scan")
    async def trigger_scan(force: bool = False) -> dict[str, Any]:
        if scanner.running:
            raise HTTPException(409, "A scan is already running")
        return await scanner.scan(force=force)

    # -------------------------------------------------------- opportunities
    @app.get("/api/opportunities")
    def opportunities(
        tier: str | None = None, status_: str | None = Query(None, alias="status"), start: str | None = None,
        min_roi: float | None = None, min_confidence: float | None = None, max_steps: int | None = None,
        primary_only: bool = True, include_theoretical: bool = False, limit: int = 300,
    ) -> dict[str, Any]:
        st = state_or_404()
        rows = st.opportunities
        if primary_only:
            rows = [o for o in rows if o.get("is_primary", True)]
        if not include_theoretical and not tier:
            rows = [o for o in rows if o["tier"] != "theoretical"]
        if tier:
            rows = [o for o in rows if o["tier"] == tier]
        if status_:
            rows = [o for o in rows if o["status"] == status_]
        if start:
            rows = [o for o in rows if o["start"] == start]
        if min_roi is not None:
            rows = [o for o in rows if o["net_roi"] >= min_roi]
        if min_confidence is not None:
            rows = [o for o in rows if o["confidence"] >= min_confidence]
        if max_steps is not None:
            rows = [o for o in rows if o["n_steps"] <= max_steps]
        slim = [{k: v for k, v in o.items() if k not in ("curve", "legs")} for o in rows[:limit]]
        return _clean({"epoch": st.epoch, "ex_per_div": st.ex_per_div, "age_minutes": st.snapshot_age_min,
                       "currencies": names(), "items": slim, "total": len(rows)})

    @app.get("/api/opportunities/detail")
    def opportunity_detail(key: str) -> dict[str, Any]:
        st = state_or_404()
        o = next((x for x in st.opportunities if x["key"] == key), None)
        if o is None:
            raise HTTPException(404, "Opportunity not in the latest scan")
        variants = [{k: x[k] for k in ("key", "route", "net_roi", "net_profit_div", "confidence", "tier")}
                    for x in st.opportunities if x.get("family") == o.get("family") and x["key"] != key][:20]
        history = repo.opportunity_history(key)
        for h in history:
            h["finished_at"] = iso(h["finished_at"])
        track = [r for r in repo.active_tracking(st.league).values() if r["key"] == key]
        return _clean({"opportunity": o, "variants": variants, "history": history,
                       "tracking": track[0] if track else None, "currencies": names(), "ex_per_div": st.ex_per_div,
                       "model": cfg.model.model_dump()})

    # --------------------------------------------------------------- market
    def series_for(league: str, cids: list[str] | None, since: int) -> dict[str, list[tuple[float, float]]]:
        """One consistent series per currency: poe2scout hourly history when available, else our consensus.

        Never mix the two: they are computed differently and splicing them creates fake price jumps.
        """
        back = repo.valuation_series(league, cids, HISTORY_SOURCE, since)
        own = repo.valuation_series(league, cids, "consensus", since)
        out = {}
        for cid in set(back) | set(own):
            src = back.get(cid) if len(back.get(cid, [])) >= 6 else own.get(cid, [])
            out[cid] = [(float(t), v) for t, v, _ in src or []]
        return out

    def _history_changes(league: str) -> dict[str, dict[str, float | None]]:
        now = time.time()
        out = {}
        for cid, pts in series_for(league, None, int(now - 8 * 86400)).items():
            if not pts:
                continue
            last_t, last_v = pts[-1]

            def change(hours: float) -> float | None:
                target = last_t - hours * 3600
                tol = max(1800.0, hours * 3600 * 0.05)          # 7d lookback tolerates ~8h
                t0, v0 = min(pts, key=lambda p: abs(p[0] - target))
                if abs(t0 - target) > tol or t0 >= last_t or v0 <= 0:
                    return None
                return (last_v / v0 - 1) * 100
            out[cid] = {"change_1h": change(1), "change_24h": change(24), "change_7d": change(24 * 7)}
        return out

    @app.get("/api/market/currencies")
    def market_currencies(min_volume_ex: float = 0, category: str | None = None) -> dict[str, Any]:
        st = state_or_404()
        by_src: dict[str, dict[str, Any]] = {}
        for v in st.valuations:
            by_src.setdefault(v.currency_id, {})[v.source] = v
        cross = {r.currency_id: r for r in st.cross_source}
        changes = _history_changes(st.league)
        watch = {w["currency_id"] for w in repo.watchlist()}
        rows = []
        for cid, value in st.consensus.values.items():
            vol = st.consensus.volume_ex.get(cid, 0.0)
            c = st.currencies.get(cid)
            if vol < min_volume_ex or (category and (c.category if c else "") != category):
                continue
            ninja = by_src.get(cid, {}).get("poe.ninja")
            cr = cross.get(cid)
            rows.append({
                "id": cid, "name": c.name if c else cid, "category": c.category if c else "", "icon": c.icon if c else None,
                "value_ex": value, "value_div": value / st.ex_per_div, "volume_ex": vol,
                "n_pairs": st.consensus.n_pairs.get(cid, 0), "dispersion": st.consensus.dispersion.get(cid),
                "ninja_div": ninja.value_div if ninja else None,
                "ninja_change_7d": ninja.change_7d_pct if ninja else None,
                "sparkline": ninja.sparkline if ninja else None,
                "poe2db_div": by_src.get(cid, {}).get("poe2db").value_div if by_src.get(cid, {}).get("poe2db") else None,
                "discrepancy_pct": cr.max_discrepancy_pct if cr else None,
                "cross_flags": cr.flags if cr else [],
                **changes.get(cid, {"change_1h": None, "change_24h": None, "change_7d": None}),
                "watched": cid in watch,
            })
        rows.sort(key=lambda r: r["volume_ex"], reverse=True)
        cats = sorted({c.category for c in st.currencies.values() if c.category})
        return _clean({"items": rows, "categories": cats, "ex_per_div": st.ex_per_div, "epoch": st.epoch})

    @app.get("/api/market/currency/{cid}")
    async def market_currency(cid: str, backfill: bool = True, ninja: bool = True) -> dict[str, Any]:
        st = state_or_404()
        if cid not in st.consensus.values:
            raise HTTPException(404, "Unknown currency")
        now = time.time()
        back = repo.valuation_series(st.league, [cid], HISTORY_SOURCE, int(now - 8 * 86400)).get(cid, [])
        if backfill and len(back) < 24:
            try:
                await backfill_currency(ctx, st.league, cid, 168)
                back = repo.valuation_series(st.league, [cid], HISTORY_SOURCE, int(now - 8 * 86400)).get(cid, [])
            except Exception as exc:
                log.warning("on-demand backfill %s failed: %s", cid, exc)
        own = repo.valuation_series(st.league, [cid], "consensus").get(cid, [])
        ninja_daily: list[dict[str, Any]] = []
        try:
            for pr in (await scanner.ninja.pair_details(st.league, cid) if ninja else []):
                ninja_daily.append({"vs": pr.to, "rate": pr.rate, "volume": pr.volume, "history": pr.history})
        except Exception as exc:
            log.debug("ninja details %s: %s", cid, exc)
        pairs = []
        for (a, b), e in st.graph.edges.items():
            if a != cid:
                continue
            pairs.append({"counterpart": b, "rate": e.vwap, "value_ex": e.value_ex, "units_traded": e.vol_frm,
                          "residual_pct": (math.exp(e.residual) - 1) * 100, "half_spread": e.half_spread,
                          "implied_value_ex": e.vwap * st.consensus.values.get(b, 0)})
        pairs.sort(key=lambda p: p["value_ex"], reverse=True)
        stats = series_stats(cid, series_for(st.league, [cid], int(now - 8 * 86400)).get(cid, []))
        c = st.currencies.get(cid)
        return _clean({
            "id": cid, "name": c.name if c else cid, "icon": c.icon if c else None, "category": c.category if c else "",
            "value_ex": st.consensus.values[cid], "value_div": st.consensus.values[cid] / st.ex_per_div,
            "volume_ex": st.consensus.volume_ex.get(cid), "dispersion": st.consensus.dispersion.get(cid),
            "history": {"scout_hourly": [{"t": iso(t), "v": v} for t, v, _ in back],
                        "consensus": [{"t": iso(t), "v": v} for t, v, _ in own]},
            "ninja_pairs": ninja_daily, "pairs": pairs[:60], "stats": stats.__dict__,
            "currencies": names(), "ex_per_div": st.ex_per_div,
            "core_values_ex": {c: st.consensus.values.get(c) for c in ("divine", "exalted", "chaos")},
        })

    @app.get("/api/market/cross-source")
    def cross_source(min_discrepancy: float = 0, limit: int = 200) -> dict[str, Any]:
        st = state_or_404()
        rows = [r.__dict__ for r in st.cross_source if r.max_discrepancy_pct >= min_discrepancy][:limit]
        return _clean({"items": rows, "currencies": names()})

    @app.get("/api/market/anomalies")
    def anomalies(limit: int = 200) -> dict[str, Any]:
        st = state_or_404()
        rows = sorted(st.graph.anomalies, key=lambda r: r["value_ex"], reverse=True)[:limit]
        for r in rows:
            r["deviation_pct"] = (math.exp(r["residual"]) - 1) * 100
        return _clean({"items": rows, "currencies": names(), "threshold_pct": (math.exp(cfg.detection.max_edge_residual) - 1) * 100})

    @app.get("/api/market/pair-history")
    def pair_history(a: str, b: str) -> dict[str, Any]:
        st = state_or_404()
        h = repo.pair_history(st.league, a, b)
        return _clean({"items": [{**x, "t": iso(x["epoch"])} for x in h]})

    # ------------------------------------------------------------ analytics
    @app.get("/api/analytics/rankings")
    def rankings(min_volume_ex: float = 5_000, hours: int = 168, limit: int = 40) -> dict[str, Any]:
        st = state_or_404()
        since = int(time.time() - hours * 3600)
        rows = []
        for cid, pts in series_for(st.league, None, since).items():
            vol = st.consensus.volume_ex.get(cid, 0.0)
            if vol < min_volume_ex:
                continue
            s = series_stats(cid, pts)
            if s.n < 6:
                continue
            rows.append({**s.__dict__, "volume_ex": vol, "value_ex": st.consensus.values.get(cid)})
        by_vol = sorted([r for r in rows if r["volatility_daily"] is not None], key=lambda r: r["volatility_daily"], reverse=True)
        liquidity = sorted(({"currency_id": cid, "volume_ex": v, "n_pairs": st.consensus.n_pairs.get(cid, 0),
                             "value_ex": st.consensus.values.get(cid)}
                            for cid, v in st.consensus.volume_ex.items()), key=lambda r: r["volume_ex"], reverse=True)
        unusual = sorted([r for r in rows if r["last_return_z"] is not None], key=lambda r: abs(r["last_return_z"]), reverse=True)
        trending = sorted([r for r in rows if r["trend_long"] is not None], key=lambda r: r["trend_long"], reverse=True)
        return _clean({"volatility": by_vol[:limit], "liquidity": liquidity[:limit], "unusual": unusual[:limit],
                       "trending_up": trending[:limit], "trending_down": trending[::-1][:limit],
                       "currencies": names(), "n_series": len(rows)})

    @app.get("/api/analytics/correlation")
    def correlation(top: int = 20, hours: int = 168) -> dict[str, Any]:
        st = state_or_404()
        liquid = [c for c, _ in sorted(st.consensus.volume_ex.items(), key=lambda kv: kv[1], reverse=True)[: top + 3]
                  if c != "exalted"][:top]
        since = int(time.time() - hours * 3600)
        ids, mat = correlation_matrix(series_for(st.league, liquid, since))
        return _clean({"ids": ids, "matrix": mat, "currencies": names()})

    @app.get("/api/analytics/lifetimes")
    def lifetimes() -> dict[str, Any]:
        st = state_or_404()
        data = repo.lifetime_stats(st.league)
        for r in data["longest"]:
            r["first_seen_at"] = iso(r["first_seen_at"])
            r["last_seen_at"] = iso(r["last_seen_at"])
            r["closed_at"] = iso(r["closed_at"])
        return _clean({**data, "currencies": names()})

    @app.get("/api/analytics/movers")
    def movers(min_volume_ex: float = 10_000) -> dict[str, Any]:
        st = state_or_404()
        return _clean({"items": scanner.movers(st.league, min_volume_ex), "currencies": names()})

    @app.get("/api/analytics/size-profile")
    def size_profile(key: str) -> dict[str, Any]:
        st = state_or_404()
        o = next((x for x in st.opportunities if x["key"] == key), None)
        if not o:
            raise HTTPException(404, "Opportunity not in the latest scan")
        v_start = st.consensus.values[o["start"]]
        return _clean({"points": [{"units": u, "invest_div": u * v_start / st.ex_per_div,
                                   "net_profit_div": p / st.ex_per_div, "roi": r} for u, p, r in o.get("curve", [])]})

    # ---------------------------------------------------------------- route
    @app.get("/api/route")
    def route(frm: str, to: str, amount: float = Query(gt=0), max_hops: int = Query(3, ge=1, le=4)) -> dict[str, Any]:
        st = state_or_404()
        rs = best_routes(st.graph, frm, to, amount, st.consensus.values, cfg.model, max_hops=max_hops, top=8)
        return _clean({"routes": [{**r.__dict__, "credible": r.credible} for r in rs], "currencies": names(),
                       "ex_per_div": st.ex_per_div})

    @app.get("/api/route/graph")
    def route_graph() -> dict[str, Any]:
        """The latest hour's tradable pairs + model settings, so the hosted page can price custom chains."""
        return _clean(scanner.route_graph())

    @app.get("/api/route/check")
    def route_check(route: str, units: float | None = Query(None, gt=0)) -> dict[str, Any]:
        """Re-price a round trip on the latest snapshot ("divine>chaos>…>divine"), listed or not."""
        nodes = [x for x in route.split(">") if x]
        return _clean({**scanner.check_route(nodes, units), "currencies": names(),
                       "ex_per_div": scanner.state.ex_per_div if scanner.state else None})

    # ------------------------------------------------------ watchlist/trades
    @app.get("/api/watchlist")
    def get_watchlist() -> dict[str, Any]:
        st = scanner.state
        items = []
        for w in repo.watchlist():
            cid = w["currency_id"]
            items.append({**w, "added_at": iso(w["added_at"]),
                          "value_ex": st.consensus.values.get(cid) if st else None,
                          "value_div": (st.consensus.values.get(cid) or 0) / st.ex_per_div if st else None,
                          "in_opportunities": sum(1 for o in (st.opportunities if st else [])
                                                  if cid in o["route"] and o["tier"] != "theoretical")})
        return _clean({"items": items, "currencies": names()})

    @app.post("/api/watchlist")
    def add_watch(w: WatchIn) -> dict[str, str]:
        repo.add_watch(w.currency_id, w.note)
        return {"ok": "added"}

    @app.delete("/api/watchlist/{cid}")
    def del_watch(cid: str) -> dict[str, str]:
        repo.remove_watch(cid)
        return {"ok": "removed"}

    def _values() -> tuple[dict[str, float], float | None]:
        st = scanner.state
        return (st.consensus.values, st.ex_per_div) if st else ({}, None)

    def _trade_out(t: dict[str, Any], fees: dict[str, float] | None = None) -> dict[str, Any]:
        values, ex_per_div = _values()
        if t["legs"]:
            journal.derive(t["legs"], values)        # adds per-step actual rate and realized/model cost
            # gold is worked out from the fee list on every read, never typed or stored
            t.update(journal.gold(t["legs"], repo.gold_fees() if fees is None else fees, cfg.model.gold_fee_basis))
        else:
            t.update(gold=None, gold_unknown_legs=0)
        t.update(journal.pnl(t, values, ex_per_div))
        t["gold_per_div_profit"] = t["gold"] / t["profit_div"] if t.get("gold") and (t.get("profit_div") or 0) > 0 else None
        t["slippage_vs_expected"] = t["vs_expected"]
        t["paused"] = bool(t.get("paused_at"))
        if t.get("finished_at") and t.get("started_at"):       # paused time doesn't count
            t["duration_minutes"] = max(0.0, t["finished_at"] - t["started_at"] - (t.get("paused_seconds") or 0)) / 60
        for k in ("created_at", "started_at", "finished_at", "paused_at"):
            t[k] = iso(t.get(k))
        return t

    def _save_trade(t: TradeIn, existing: dict[str, Any] | None = None) -> dict[str, Any]:
        st = scanner.state
        values, _ = _values()
        vals: dict[str, Any] = t.model_dump(exclude={"legs"}, exclude_unset=existing is not None)
        if existing is not None:                      # an update keeps stored fields that weren't sent
            vals = {**{k: existing.get(k) for k in ("started_at", "finished_at")}, **vals}
        legs_out = None
        if t.legs:
            legs = [leg.model_dump() for leg in t.legs]
            for a, b in zip(legs, legs[1:]):
                if t.status != "draft" and a["get_currency"] != b["give_currency"]:
                    raise HTTPException(422, f"Step sequence broken: received {a['get_currency']}, then gave {b['give_currency']}")
            if t.status == "closed" and not all(journal.leg_done(leg) for leg in legs):
                raise HTTPException(422, "Fill in every step's quantities, or save the trade as still in progress")
            legs_out = journal.price_legs(legs, st.graph if st else None, values, cfg.model,
                                          existing["legs"] if existing else None)
            d = journal.derive(legs_out, values)
            vals.update(currency=d["currency"], amount_in=d["amount_in"], amount_out=d["amount_out"],
                        expected_out=d["expected_out"], leftover_ex=d["leftover_ex"])
            for leg in legs_out:                      # derived, not stored
                for k in ("actual_rate", "realized_cost", "model_cost", "id", "trade_id", "idx"):
                    leg.pop(k, None)
        elif not (t.currency and t.amount_in and t.amount_out is not None):
            raise HTTPException(422, "Give either steps, or currency + amount in + amount out")
        was_draft = existing is not None and existing.get("status") == "draft"
        if (existing is None or was_draft) and t.status == "open" and not vals.get("started_at"):
            vals["started_at"] = time.time()          # started now, so the duration is known when it's finished
        if t.status == "closed" and not vals.get("finished_at"):
            vals["finished_at"] = time.time()
        if t.status == "closed" and existing is not None and existing.get("paused_at"):   # finishing ends a pause
            vals["paused_seconds"] = (existing.get("paused_seconds") or 0) + max(0.0, time.time() - existing["paused_at"])
            vals["paused_at"] = None
        if not vals.get("started_at") and vals.get("finished_at") and t.duration_minutes:
            vals["started_at"] = vals["finished_at"] - t.duration_minutes * 60
        if existing is None:
            vals["league"] = scanner.league
            vals["snapshot_epoch"] = st.epoch if st else None
            tid = repo.add_trade(legs=legs_out, **vals)
        else:
            tid = existing["id"]
            repo.update_trade(tid, legs=legs_out, **vals)
        if vals.get("started_at") and t.status != "draft":
            repo.link_game_events(tid, vals["started_at"] - 60, (vals.get("finished_at") or time.time()) + 60)
        return {"id": tid, **_clean(_trade_out(repo.trades(tid)[0]))}

    @app.get("/api/journal/market")
    def journal_market() -> dict[str, Any]:
        """What a browser-side journal needs to price and total trades like the server does
        (the hosted page stores trades in the browser): values, pair rates, gold fees, model knobs."""
        st = state_or_404()
        m = cfg.model
        return _clean({
            "epoch": st.epoch, "ex_per_div": st.ex_per_div,
            "values": {k: round(v, 6) for k, v in st.consensus.values.items()},
            # "from>to": [vwap, half_spread, pair value (ex) that hour]
            "edges": {f"{a}>{b}": [e.vwap, round(e.half_spread, 6), round(e.value_ex, 2)] for (a, b), e in st.graph.edges.items()},
            "gold_fees": repo.gold_fees(), "gold_fee_basis": m.gold_fee_basis,
            "model": {"impact_k": m.impact_k, "base_half_spread": m.base_half_spread},
        })

    @app.get("/api/trades")
    def get_trades() -> dict[str, Any]:
        fees = repo.gold_fees()
        rows = [_trade_out(t, fees) for t in repo.trades()]
        real = [r for r in rows if r.get("status") != "draft"]          # drafts don't count anywhere
        closed = [r for r in real if r.get("status") != "open" and r["profit"] is not None]
        slips = [r["vs_expected"] for r in closed if r["vs_expected"] is not None]
        return _clean({"items": rows, "summary": {
            "n": len(closed), "open": sum(1 for r in rows if r.get("status") == "open"),
            "drafts": sum(1 for r in rows if r.get("status") == "draft"),
            "realized_profit_div": sum(r["profit_div"] or 0 for r in closed),
            "win_rate": (sum(1 for r in closed if r["profit"] > 0) / len(closed)) if closed else None,
            "avg_vs_expected": (sum(slips) / len(slips)) if slips else None,
            "gold_spent": sum(r["gold"] or 0 for r in real),          # every filled-in step, open trades included
            "gold_unknown_legs": sum(r["gold_unknown_legs"] or 0 for r in real),
            "has_gold_fees": bool(fees),
            "calibration": journal.calibration(real, cfg.model),
        }, "currencies": names()})

    LEG_KEYS = ("give_currency", "get_currency", "give_qty", "get_qty", "expected_get_qty",
                "market_rate", "model_rate", "model_half_spread", "model_impact")
    TRADE_KEYS = ("id", "status", "created_at", "started_at", "finished_at", "paused_at", "paused_seconds", "opportunity_key", "route", "notes",
                  "description", "currency", "amount_in", "amount_out", "expected_out", "leftover_ex",
                  "league", "snapshot_epoch")

    @app.get("/api/trades/export")
    def export_trades() -> dict[str, Any]:
        """The whole journal as a backup file, in the same format as the hosted page's browser journal
        (frontend/src/localJournal.ts), so it can be imported there too."""
        rows = repo.trades()
        trades = [{**{k: t.get(k) for k in TRADE_KEYS}, "status": t.get("status") or "closed",
                   "legs": [{k: leg.get(k) for k in LEG_KEYS} for leg in t.get("legs", [])]} for t in rows]
        return _clean({"format": "poe2ai-journal", "version": 1, "source": "local-app",
                       "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                       "next_id": max((t["id"] for t in trades), default=0) + 1, "trades": trades})

    @app.post("/api/trades")
    def add_trade(t: TradeIn) -> dict[str, Any]:
        return _save_trade(t)

    @app.put("/api/trades/{tid}")
    def update_trade(tid: int, t: TradeIn) -> dict[str, Any]:
        rows = repo.trades(tid)
        if not rows:
            raise HTTPException(404, "No such trade")
        return _save_trade(t, rows[0])

    @app.post("/api/trades/{tid}/pause")
    def pause_trade(tid: int, paused: bool = Query(...)) -> dict[str, Any]:
        """Pause or resume a trade in progress: paused time is left out of its duration."""
        rows = repo.trades(tid)
        if not rows:
            raise HTTPException(404, "No such trade")
        t, now = rows[0], time.time()
        if t.get("status") != "open":
            raise HTTPException(422, "Only a trade in progress can be paused")
        if paused and not t.get("paused_at"):
            repo.update_trade(tid, paused_at=now)
        elif not paused and t.get("paused_at"):
            repo.update_trade(tid, paused_at=None, paused_seconds=(t.get("paused_seconds") or 0) + max(0.0, now - t["paused_at"]))
        return _clean(_trade_out(repo.trades(tid)[0]))

    @app.delete("/api/trades/{tid}")
    def del_trade(tid: int) -> dict[str, str]:
        repo.delete_trade(tid)
        return {"ok": "deleted"}

    # ------------------------------------------------------------- game log
    @app.get("/api/game/status")
    def game_status() -> dict[str, Any]:
        s = watcher.status
        recent = repo.game_events(since=time.time() - 6 * 3600, limit=500)
        fills = [e for e in recent if e["kind"] == "exchange-filled" and not e["trade_id"]]
        last = recent[0] if recent else None
        return _clean({
            "enabled": s.enabled, "running": start_scanner and s.enabled, "found": s.found, "path": s.path,
            "error": s.error, "lines_read": s.lines_read, "events_stored": s.events_stored,
            "last_event": {**last, "at": iso(last["at"])} if last else None,
            "unlinked_fill_at": iso(fills[0]["at"]) if fills else None,
            "suggestion": _iso_window(journal.suggest_window(recent, cfg.game_log.suggest_gap_minutes)),
            "open_trades": sum(1 for t in repo.trades() if t.get("status") == "open"),
        })

    @app.get("/api/game/events")
    def game_events(hours: float = Query(48, gt=0, le=24 * 60), limit: int = Query(300, le=2000)) -> dict[str, Any]:
        rows = repo.game_events(since=time.time() - hours * 3600, limit=limit)
        return _clean({"items": [{**r, "at": iso(r["at"])} for r in rows]})

    def _iso_window(w: dict[str, Any] | None) -> dict[str, Any] | None:
        if not w:
            return None
        return {**w, "started_at_unix": w["started_at"], "finished_at_unix": w["finished_at"],
                "started_at": iso(w["started_at"]), "finished_at": iso(w["finished_at"])}

    @app.get("/api/alerts")
    def get_alerts() -> dict[str, Any]:
        rows = repo.alerts()
        for r in rows:
            r["created_at"] = iso(r["created_at"])
        return {"items": rows, "discord_configured": bool(cfg.alerts.discord_webhook_url)}

    @app.get("/api/scans")
    def scans() -> dict[str, Any]:
        rows = repo.recent_scans()
        for r in rows:
            r["started_at"] = iso(r["started_at"])
            r["finished_at"] = iso(r["finished_at"])
        return {"items": rows}

    @app.get("/api/config")
    def get_config() -> dict[str, Any]:
        d = cfg.model_dump()
        if d["alerts"].get("discord_webhook_url"):
            d["alerts"]["discord_webhook_url"] = "***configured***"
        return d

    # ------------------------------------------------------------- frontend
    dist = ROOT_DIR / "frontend" / "dist"
    mimetypes.add_type("application/manifest+json", ".webmanifest")   # PWA manifest
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            f = dist / path
            if path and f.is_file() and Path(f).resolve().is_relative_to(dist.resolve()):
                return FileResponse(f)
            return FileResponse(dist / "index.html")

    return app
