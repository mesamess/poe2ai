"""Scan pipeline and background scheduler."""
from __future__ import annotations

import asyncio
import logging
import math
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from .alerts import Alerter
from .config import AppConfig
from .engine.analytics import series_stats
from .engine.confidence import ConfidenceContext
from .engine.crosssource import CrossSourceRow, compare, poe2db_valuations, rate_deviation
from .engine.cycles import Cycle, find_cycles
from .engine.graph import RateGraph, build_graph
from .engine.opportunities import Opportunity, assign_families, evaluate_all, evaluate_cycle, rank_key
from .engine.simulate import simulate
from .engine.valuation import ConsensusValuation, consensus_values, core_fixed_values
from .http import HttpClient, SourceError
from .sources.models import Currency, ExchangeSnapshot, PairObservation, Valuation
from .sources.poe2db import Poe2dbSource
from .sources.poe2scout import Poe2ScoutSource
from .sources.poeninja import PoeNinjaSource
from .storage.repository import Repository

log = logging.getLogger(__name__)
CORE = ("divine", "exalted", "chaos")


def _hm(ts: float | None) -> str:
    return time.strftime("%H:%M", time.gmtime(ts)) if ts else "?"


@dataclass
class MarketState:
    league: str
    epoch: int
    snapshot_fetched_at: float
    snapshot_id: int
    scan_id: int
    currencies: dict[str, Currency]
    consensus: ConsensusValuation
    graph: RateGraph
    ex_per_div: float
    valuations: list[Valuation]
    cross_source: list[CrossSourceRow]
    opportunities: list[dict[str, Any]]
    sources: dict[str, dict[str, Any]]
    updated_at: float = field(default_factory=time.time)
    n_cycles: int = 0
    gold_fees: dict[str, float] = field(default_factory=dict)   # currency id -> CX gold fee per unit received

    @property
    def snapshot_age_min(self) -> float:
        """Minutes since the END of the hourly snapshot window (epoch marks the window start)."""
        return (time.time() - (self.epoch + 3600)) / 60.0


def evaluate_route(nodes: list[str], graph: RateGraph, values: dict[str, float], ex_per_div: float, cfg: AppConfig,
                   age_min: float, stability: dict[tuple[str, str], float], epochs_seen: int,
                   categories: dict[str, str], quote_bias: dict[str, float]) -> Opportunity | None:
    """Price one round trip (nodes end where they start; every edge must exist) the way check_route does.
    frontend/src/routeModel.ts mirrors this; tests/test_route_model.py compares the two."""
    ctx = ConfidenceContext(snapshot_age_min=age_min, stale_after_min=cfg.detection.stale_after_minutes,
                            suspicious_roi=cfg.detection.suspicious_roi, stability=stability)
    log_edge = sum(math.log(graph.edge(a, b).vwap) for a, b in zip(nodes, nodes[1:]))   # type: ignore[union-attr]
    return evaluate_cycle(Cycle(tuple(nodes[:-1]), log_edge), graph, values, ex_per_div, cfg.model, cfg.detection, ctx,
                          epochs_seen, categories, quote_bias)


def route_graph_payload(graph: RateGraph, values: dict[str, float], ex_per_div: float, cfg: AppConfig,
                        stability: dict[tuple[str, str], float], epochs_seen: dict[str, int],
                        categories: dict[str, str], quote_bias: dict[str, float], listed: list[str],
                        league: str, epoch: int) -> dict[str, Any]:
    """Everything the hosted page needs to run evaluate_route in the browser (data/route-graph.json)."""
    m, d = cfg.model, cfg.detection
    return {
        "ok": True, "league": league, "epoch": epoch, "ex_per_div": ex_per_div,
        "edge_fields": ["frm", "to", "vwap", "value_ex", "vol_frm", "vol_to", "highest_stock_to", "residual",
                        "half_spread", "spread_basis", "gold_fee", "stability"],
        "edges": [[e.frm, e.to, e.vwap, e.value_ex, e.vol_frm, e.vol_to, e.highest_stock_to, e.residual,
                   e.half_spread, e.spread_basis, e.gold_fee, stability.get((e.frm, e.to))] for e in graph.edges.values()],
        "values": values, "quote_bias": quote_bias, "categories": categories, "epochs_seen": epochs_seen, "listed": listed,
        "model": {k: getattr(m, k) for k in ("impact_k", "participation_cap", "stock_share_cap", "fill_participation",
                                             "ui_minutes_per_leg", "gold_value_ex_per_1000", "gold_fee_basis")},
        "detection": {k: getattr(d, k) for k in ("min_roi", "min_trade_value_ex", "target_investment_div",
                                                 "high_confidence_threshold", "min_epochs_for_high_confidence",
                                                 "suspicious_roi", "stale_after_minutes")},
    }


class Scanner:
    def __init__(self, cfg: AppConfig, repo: Repository, http: HttpClient) -> None:
        self.cfg = cfg
        self.repo = repo
        s = cfg.sources
        self.scout = Poe2ScoutSource(http, s.poe2scout_base, s.poe2scout_realm, s.cache_ttl)
        self.ninja = PoeNinjaSource(http, s.poeninja_base, s.poeninja_types, s.cache_ttl)
        self.poe2db = Poe2dbSource(http, s.poe2db_base, s.cache_ttl)
        self.alerter = Alerter(cfg.alerts, repo)
        self.state: MarketState | None = None
        self.league: str | None = None
        self._lock = asyncio.Lock()
        self.last_run_at: float | None = None
        self.next_run_at: float | None = None
        self.last_error: str | None = None
        self.running = False
        self.last_history_refresh: float = 0.0

    # ------------------------------------------------------------------ league
    async def resolve_league(self) -> str:
        if self.cfg.league and self.cfg.league.lower() != "auto":
            self.league = self.cfg.league
        elif not self.league:
            self.league = await self.scout.current_league()
            log.info("Auto-detected league: %s", self.league)
        return self.league

    # -------------------------------------------------------------------- scan
    async def scan(self, force: bool = False) -> dict[str, Any]:
        async with self._lock:
            self.running = True
            try:
                return await self._scan(force)
            finally:
                self.running = False
                self.last_run_at = time.time()

    async def _scan(self, force: bool) -> dict[str, Any]:
        t0 = time.time()
        league = await self.resolve_league()
        scan_id = self.repo.create_scan(league)
        det, model = self.cfg.detection, self.cfg.model
        sources: dict[str, dict[str, Any]] = {}
        try:
            info = await self.scout.snapshot_info(league)
            if not force and self.state and self.state.league == league and self.state.epoch == info["epoch"]:
                exp = self.next_snapshot_expected_at()
                msg = (f"No new Currency Exchange snapshot yet: latest covers {_hm(info['epoch'])}–"
                       f"{_hm(info['epoch'] + 3600)} UTC" + (f"; next expected ≈ {_hm(exp)} UTC" if exp else ""))
                self.repo.finish_scan(scan_id, status="skipped", epoch=info["epoch"], message=msg)
                return {"status": "skipped", "epoch": info["epoch"], "scan_id": scan_id, "message": msg,
                        "window_start": info["epoch"], "window_end": info["epoch"] + 3600, "next_expected_at": exp}

            snap = await self.scout.exchange_snapshot(league)
            self._sanity_check(snap)
            sources["poe2scout"] = {"ok": True, "epoch": snap.epoch, "fetched_at": snap.fetched_at,
                                    "pairs": len(snap.pairs), "from_cache": snap.from_cache}

            consensus = consensus_values(snap.pairs, "exalted", fixed=core_fixed_values(snap.pairs))
            ex_per_div = consensus.values.get("divine")
            if not ex_per_div:
                raise SourceError("Divine Orb missing from consensus valuation")
            values = consensus.values
            valuations = [Valuation(cid, "consensus", v, v / ex_per_div, volume=consensus.volume_ex.get(cid),
                                    fetched_at=snap.fetched_at) for cid, v in values.items()]

            currencies = dict(snap.currencies)
            ext_vals, ninja_cur = await self._secondary_valuations(league, values, ex_per_div, sources)
            for cid, c in ninja_cur.items():
                currencies.setdefault(cid, c)
            valuations += ext_vals
            cross = compare(valuations, now=time.time())

            gold_fees = await self._gold_fees(currencies, sources)
            medians = self.repo.pair_rate_medians(league, 24, before_epoch=snap.epoch)
            graph = build_graph(snap, consensus, model, det, gold_fees=gold_fees)
            stability = {}
            for (a, b), med in medians.items():
                e = graph.edge(a, b)
                if e:
                    d = rate_deviation(e.vwap, med)
                    stability[(a, b)] = stability[(b, a)] = d
            ctx = ConfidenceContext(snapshot_age_min=(time.time() - snap.epoch - 3600) / 60, stale_after_min=det.stale_after_minutes,
                                    suspicious_roi=det.suspicious_roi, stability=stability)

            cycles = find_cycles(graph, det.anchors, det.max_cycle_length, 3, det.min_theoretical_edge,
                                 det.max_cycles_evaluated)
            active = self.repo.active_tracking(league)
            epochs_seen = {k: (r["epochs_seen"] - (1 if r["last_epoch"] == snap.epoch else 0)) for k, r in active.items()}
            categories = {cid: c.category for cid, c in currencies.items()}
            opps = evaluate_all(cycles, graph, values, ex_per_div, model, det, ctx, epochs_seen, categories,
                                consensus.quote_bias)
            opps = await self._enrich(league, opps, cycles, snap, consensus, ctx, epochs_seen, categories, sources)
            for o in opps:
                tr = active.get(o.key)
                o.first_seen_at = tr["first_seen_at"] if tr else time.time()
            opp_dicts = [o.to_dict(ex_per_div) for o in opps]

            with self.repo.engine.begin() as conn:
                self.repo.upsert_currencies(conn, currencies.values())
                snapshot_id = self.repo.find_snapshot(league, "poe2scout", snap.epoch)
                is_new = snapshot_id is None
                if is_new:
                    snapshot_id = self.repo.insert_snapshot(conn, snap)
                rows = [{"currency_id": v.currency_id, "source": v.source, "value_ex": v.value_ex,
                         "value_div": v.value_div, "volume_ex": v.volume,
                         "n_pairs": consensus.n_pairs.get(v.currency_id) if v.source == "consensus" else None,
                         "dispersion": consensus.dispersion.get(v.currency_id) if v.source == "consensus" else None}
                        for v in valuations]
                # a re-scan of the same epoch replaces valuations (never duplicates them)
                self.repo.insert_valuations(conn, snapshot_id, rows, replace=not is_new)
                self.repo.insert_opportunities(conn, scan_id, opp_dicts)
                tracking = self.repo.update_tracking(conn, league, snap.epoch, opp_dicts, time.time())
                n_exec = sum(1 for o in opp_dicts if o["tier"] != "theoretical")
                self.repo.finish_scan(
                    scan_id, conn, status="ok", snapshot_id=snapshot_id, epoch=snap.epoch,
                    n_currencies=len(values), n_pairs=len(graph.edges) // 2, n_cycles=len(cycles),
                    n_opportunities=n_exec, sources=sources,
                    message=f"{len(cycles)} cycles, {n_exec} executable; tracking {tracking}; {time.time() - t0:.1f}s",
                )

            self.state = MarketState(
                league=league, epoch=snap.epoch, snapshot_fetched_at=snap.fetched_at, snapshot_id=snapshot_id,
                scan_id=scan_id, currencies=currencies, consensus=consensus, graph=graph, ex_per_div=ex_per_div,
                valuations=valuations, cross_source=cross, opportunities=opp_dicts, sources=sources, n_cycles=len(cycles),
            )
            self.last_error = None
            await self._alerts(league, opp_dicts, currencies)
            self.repo.prune(self.cfg.scanner.history_retention_days)
            log.info("Scan %d ok: epoch %d, %d cycles, %d executable, %.1fs", scan_id, snap.epoch, len(cycles), n_exec,
                     time.time() - t0)
            return {"status": "ok", "scan_id": scan_id, "epoch": snap.epoch, "cycles": len(cycles),
                    "executable": n_exec, "seconds": round(time.time() - t0, 1)}
        except Exception as exc:
            log.exception("Scan %d failed", scan_id)
            self.last_error = f"{type(exc).__name__}: {exc}"
            self.repo.finish_scan(scan_id, status="error", message=self.last_error, sources=sources)
            return {"status": "error", "scan_id": scan_id, "error": self.last_error}

    # ----------------------------------------------------------------- helpers
    def _sanity_check(self, snap: ExchangeSnapshot) -> None:
        with_vol = sum(1 for p in snap.pairs if p.has_volume)
        if with_vol < 50:
            raise SourceError(f"Snapshot has only {with_vol} pairs with volume — refusing to scan partial data")
        for need in ("divine", "exalted"):
            if need not in snap.currencies:
                raise SourceError(f"Snapshot missing core currency {need}")

    async def _gold_fees(self, currencies: dict[str, Currency], sources: dict[str, dict[str, Any]]) -> dict[str, float]:
        """CX gold fee per currency id, from poe2db's Currency Exchange list (cached a day); last stored copy on failure."""
        stored = self.repo.gold_fees()
        if not self.cfg.sources.enable_poe2db:
            return stored
        try:
            by_name, fetched = await self.poe2db.gold_fees()
            ids = {c.name.lower(): cid for cid, c in currencies.items()}
            fees = {ids[n.lower()]: g for n, g in by_name.items() if n.lower() in ids}
            if len(fees) < 20 or "divine" not in fees:
                raise SourceError(f"gold fee list looks wrong ({len(fees)} matched)")
            self.repo.upsert_gold_fees(fees)
            sources["gold_fees"] = {"ok": True, "items": len(fees), "fetched_at": fetched}
            return {**stored, **fees}
        except Exception as exc:
            log.warning("gold fees unavailable, using stored copy (%d): %s", len(stored), exc)
            sources["gold_fees"] = {"ok": False, "error": str(exc), "items": len(stored)}
            return stored

    async def _secondary_valuations(self, league: str, values: dict[str, float], ex_per_div: float,
                                    sources: dict[str, dict[str, Any]]) -> tuple[list[Valuation], dict[str, Currency]]:
        out: list[Valuation] = []
        cur: dict[str, Currency] = {}
        if self.cfg.sources.enable_poeninja:
            try:
                nv, cur = await self.ninja.valuations(league)
                out += nv
                sources["poe.ninja"] = {"ok": True, "items": len(nv), "fetched_at": max(v.fetched_at for v in nv)}
            except Exception as exc:  # secondary: degrade, don't abort
                log.warning("poe.ninja unavailable: %s", exc)
                sources["poe.ninja"] = {"ok": False, "error": str(exc)}
        if self.cfg.sources.enable_poe2db:
            try:
                pairs, fetched = await self.poe2db.economy_overview()
                pv = poe2db_valuations(pairs, values, ex_per_div, fetched)
                out += pv
                sources["poe2db"] = {"ok": True, "items": len(pv), "fetched_at": fetched}
            except Exception as exc:
                log.warning("poe2db unavailable: %s", exc)
                sources["poe2db"] = {"ok": False, "error": str(exc)}
        return out, cur

    async def _enrich(self, league: str, opps: list[Opportunity], cycles: list[Cycle], snap: ExchangeSnapshot,
                      consensus: ConsensusValuation, ctx: ConfidenceContext, epochs_seen: dict[str, int],
                      categories: dict[str, str], sources: dict[str, dict[str, Any]]) -> list[Opportunity]:
        """Cross-check the top candidates against poe.ninja pair rates and poe2db ranges, then re-score them."""
        det, model = self.cfg.detection, self.cfg.model
        top = [o for o in opps if o.tier != "theoretical"][: det.enrich_top_n]
        if not top:
            return opps
        wanted: list[str] = []
        for o in top:
            for c in o.route:
                if c not in wanted:
                    wanted.append(c)
        wanted = wanted[:16]
        ref_rates: dict[tuple[str, str], list[float]] = {}
        range_ev: dict[str, float] = {}

        ref_hist: dict[tuple[str, str], float] = {}

        async def ninja_one(cid: str) -> None:
            if not self.cfg.sources.enable_poeninja or cid in CORE:
                return
            try:
                for pr in await self.ninja.pair_details(league, cid):
                    ref_rates.setdefault((pr.frm, pr.to), []).append(pr.rate)
                    ref_rates.setdefault((pr.to, pr.frm), []).append(1 / pr.rate)
                    recent = [r for _, r in (pr.history or [])[-4:-1] if r > 0]   # last 3 complete days
                    if recent:
                        med = sorted(recent)[len(recent) // 2]
                        ref_hist[(pr.frm, pr.to)] = med
                        ref_hist[(pr.to, pr.frm)] = 1 / med
            except Exception as exc:
                log.debug("ninja details %s failed: %s", cid, exc)

        async def poe2db_one(cid: str) -> None:
            if not self.cfg.sources.enable_poe2db:
                return
            try:
                pairs, _, candles, _ = await self.poe2db.currency_page(cid)
                for p in pairs:
                    for frm, to in ((p.left, p.right), (p.right, p.left)):
                        r = p.rate(frm, to)
                        if r:
                            ref_rates.setdefault((frm, to), []).append(r)
                if candles and cid not in CORE:
                    recent = candles[-3:]
                    range_ev[cid] = sum(c.range_frac for c in recent) / len(recent)
            except Exception as exc:
                log.debug("poe2db page %s failed: %s", cid, exc)

        await asyncio.gather(*(ninja_one(c) for c in wanted), *(poe2db_one(c) for c in wanted))
        sources["enrichment"] = {"currencies": len(wanted), "reference_rates": len(ref_rates), "ranges": len(range_ev)}

        graph2 = build_graph(snap, consensus, model, det, range_evidence=range_ev, gold_fees=self.repo.gold_fees())
        confirmations: dict[tuple[str, str], float] = {}
        for (a, b), rates in ref_rates.items():
            e = graph2.edge(a, b)
            if e:
                confirmations[(a, b)] = min(rate_deviation(e.vwap, r) for r in rates)
        stability = dict(ctx.stability)
        for (a, b), med in ref_hist.items():       # daily history fallback where we have no hourly history yet
            e = graph2.edge(a, b)
            if e and (a, b) not in stability:
                stability[(a, b)] = rate_deviation(e.vwap, med)
        ctx2 = ConfidenceContext(ctx.snapshot_age_min, ctx.stale_after_min, ctx.suspicious_roi, stability,
                                 confirmations, enriched=True)
        by_key = {c.key: c for c in cycles}
        replaced = {}
        for o in top:
            cyc = by_key.get(o.key)
            if cyc:
                new = evaluate_cycle(cyc, graph2, consensus.values, consensus.values["divine"], model, det, ctx2,
                                     epochs_seen.get(o.key, 0) + 1, categories, consensus.quote_bias)
                if new:
                    replaced[o.key] = new
        merged = [replaced.get(o.key, o) for o in opps]
        merged.sort(key=rank_key, reverse=True)
        return assign_families(merged)

    async def _alerts(self, league: str, opps: list[dict], currencies: dict[str, Currency]) -> None:
        if not self.cfg.alerts.discord_webhook_url:
            return
        names = {cid: c.name for cid, c in currencies.items()}
        try:
            await self.alerter.opportunities(opps, names)
            await self.alerter.price_moves(self.movers(league, min_volume_ex=50_000), names)
        except Exception as exc:
            log.warning("alerting failed: %s", exc)

    def movers(self, league: str, min_volume_ex: float = 10_000, hours: int = 72) -> list[dict[str, Any]]:
        since = int(time.time() - hours * 3600)
        series = self.repo.valuation_series(league, None, "consensus", since)
        out = []
        for cid, pts in series.items():
            if len(pts) < 3 or (pts[-1][2] or 0) < min_volume_ex:
                continue
            st = series_stats(cid, [(t, v) for t, v, _ in pts])
            last_change = (pts[-1][1] / pts[-2][1] - 1) * 100 if pts[-2][1] > 0 else 0.0
            out.append({"currency_id": cid, "z": st.last_return_z, "last_change_pct": round(last_change, 2),
                        "change_window_pct": st.change_pct, "volatility": st.volatility, "n": st.n})
        out.sort(key=lambda m: abs(m["z"] or 0), reverse=True)
        return out

    # ---------------------------------------------------------------- restore
    def restore_from_db(self) -> bool:
        """Rebuild in-memory state from the latest stored snapshot after a restart (no network)."""
        league = self.cfg.league if self.cfg.league.lower() != "auto" else None
        scan = self.repo.latest_scan(league, "ok")
        if not scan or not scan.get("snapshot_id"):
            return False
        snap_row = self.repo.latest_snapshot(scan["league"])
        if not snap_row or snap_row["id"] != scan["snapshot_id"]:
            snap_row = snap_row or {}
        pairs_rows = self.repo.snapshot_pairs(scan["snapshot_id"])
        if not pairs_rows:
            return False
        pairs = [PairObservation(r["a"], r["b"], r["vol_a"], r["vol_b"], r["value_ex"], r["sv_a"] or 0, r["sv_b"] or 0,
                                 r["hs_a"] or 0, r["hs_b"] or 0) for r in pairs_rows]
        cur_rows = self.repo.currencies()
        currencies = {cid: Currency(cid, r["name"], r["category"] or "", r["icon"]) for cid, r in cur_rows.items()}
        snap = ExchangeSnapshot("poe2scout", scan["league"], scan["epoch"], snap_row.get("fetched_at", 0.0), pairs, currencies)
        consensus = consensus_values(pairs, "exalted", fixed=core_fixed_values(pairs))
        ex_per_div = consensus.values.get("divine") or 1.0
        gold_fees = self.repo.gold_fees()
        graph = build_graph(snap, consensus, self.cfg.model, self.cfg.detection, gold_fees=gold_fees)
        vals = [Valuation(r["currency_id"], r["source"], r["value_ex"], r["value_div"], r["volume_ex"])
                for r in self.repo.latest_valuations(scan["snapshot_id"])]
        self.league = scan["league"]
        self.state = MarketState(
            league=scan["league"], epoch=scan["epoch"], snapshot_fetched_at=snap.fetched_at,
            snapshot_id=scan["snapshot_id"], scan_id=scan["id"], currencies=currencies, consensus=consensus,
            graph=graph, ex_per_div=ex_per_div, valuations=vals, cross_source=compare(vals),
            opportunities=self.repo.scan_opportunities(scan["id"]), sources=scan.get("sources") or {},
            updated_at=scan.get("finished_at") or time.time(), n_cycles=scan.get("n_cycles") or 0,
        )
        log.info("Restored state from scan %d (epoch %d)", scan["id"], scan["epoch"])
        return True

    async def refresh_history(self, every_seconds: float = 3 * 3600, top: int = 30) -> int:
        """Periodically pull poe2scout hourly history for liquid + watched currencies (cheap, cached)."""
        from .backfill import backfill_many
        if not self.state or time.time() - self.last_history_refresh < every_seconds:
            return 0
        self.last_history_refresh = time.time()
        liquid = [c for c, _ in sorted(self.state.consensus.volume_ex.items(), key=lambda kv: kv[1], reverse=True)[:top]]
        watch = [w["currency_id"] for w in self.repo.watchlist()]
        n = await backfill_many(self.repo, self.scout, self.state.league, list(dict.fromkeys(watch + liquid)), 24)
        log.info("History refresh: %d new points", n)
        return n

    # --------------------------------------------------------------- schedule
    def publish_lag_seconds(self) -> float:
        """Typical delay between the end of an hourly window and its availability (observed; default 12 min)."""
        if not self.league:
            return 720.0
        lags = sorted(self.repo.publish_lags(self.league))
        if len(lags) < 3:
            return 720.0
        return float(min(3600.0, max(120.0, lags[len(lags) // 4])))   # 25th pct: our own polling inflates lags

    def _stability(self, st: "MarketState") -> dict[tuple[str, str], float]:
        """|ln(current vwap / 24-snapshot median)| per edge (both directions), as the confidence score uses it."""
        stability: dict[tuple[str, str], float] = {}
        for (a, b), med in self.repo.pair_rate_medians(st.league, 24, before_epoch=st.epoch).items():
            e = st.graph.edge(a, b)
            if e:
                stability[(a, b)] = stability[(b, a)] = rate_deviation(e.vwap, med)
        return stability

    def route_graph(self) -> dict[str, Any]:
        """The latest hour's tradable edges, values and model settings, for pricing custom chains in the browser."""
        st = self.state
        if st is None:
            return {"ok": False, "reason": "No market data yet: run a scan first."}
        active = self.repo.active_tracking(st.league)
        return route_graph_payload(st.graph, st.consensus.values, st.ex_per_div, self.cfg, self._stability(st),
                                   {k: r["epochs_seen"] for k, r in active.items()},
                                   {c: x.category for c, x in st.currencies.items() if x.category},
                                   st.consensus.quote_bias, [o["key"] for o in st.opportunities], st.league, st.epoch)

    def check_route(self, nodes: list[str], units: float | None = None) -> dict[str, Any]:
        """Re-price a round trip (e.g. one you traded before) on the latest snapshot, whether or not the scan
        listed it. Same model as the scan: spread + impact + lot sizes; still an estimate, not a quote."""
        st = self.state
        if st is None:
            return {"ok": False, "reason": "No market data yet: run a scan first."}
        if len(nodes) < 3 or nodes[0] != nodes[-1]:
            return {"ok": False, "reason": "Only round trips (ending in the currency they start with) can be re-checked."}
        key = ">".join(nodes)
        listed = next((o for o in st.opportunities if o["key"] == key), None)
        missing = [f"{a} → {b}" for a, b in zip(nodes, nodes[1:]) if st.graph.edge(a, b) is None]
        if missing:
            return {"ok": False, "key": key, "listed": False,
                    "reason": "No trades in the latest hour for: " + ", ".join(missing) + ". It can't be priced right now."}
        opp = listed
        if opp is None:
            league = st.league
            active = self.repo.active_tracking(league)
            seen = active[key]["epochs_seen"] if key in active else 0
            o = evaluate_route(nodes, st.graph, st.consensus.values, st.ex_per_div, self.cfg, st.snapshot_age_min,
                               self._stability(st), seen + 1, {c: x.category for c, x in st.currencies.items()},
                               st.consensus.quote_bias)
            if o is None:
                return {"ok": False, "key": key, "listed": False, "reason": "Some currencies on this route have no value right now."}
            opp = o.to_dict(st.ex_per_div)
        out: dict[str, Any] = {"ok": True, "key": key, "listed": listed is not None, "opportunity": opp}
        if units and units > 0:                                      # the size you traded last time
            edges = [st.graph.edge(a, b) for a, b in zip(nodes, nodes[1:])]
            r = simulate(edges, float(units), st.consensus.values, self.cfg.model)   # type: ignore[arg-type]
            out["at_size"] = {"units": units, "net_profit_div": r.net_profit_ex / st.ex_per_div, "net_roi": r.net_roi,
                              "completed": r.completed, "gold": r.gold, "gold_unknown_legs": r.gold_unknown_legs,
                              "legs": [asdict(leg) for leg in r.legs]}
        return out

    def next_snapshot_expected_at(self) -> float | None:
        if not self.state:
            return None
        return self.state.epoch + 7200 + self.publish_lag_seconds()

    def _next_delay(self) -> float:
        """Sleep long while no snapshot is due; poll fast from shortly after the hour until the new one appears."""
        sc = self.cfg.scanner
        idle, fast = max(60, sc.interval_seconds), max(30, sc.fast_poll_seconds)
        if not self.state:
            return fast
        now = time.time()
        due_window_end = self.state.epoch + 7200          # end of the window we are waiting for
        fast_from = due_window_end + sc.fast_poll_start_minutes * 60
        if now < fast_from:
            return max(30.0, min(idle, fast_from - now))
        if now < due_window_end + 3600:                   # due or overdue: keep polling quickly for up to an hour
            return fast
        return idle

    async def run_forever(self) -> None:
        if not self.cfg.scanner.run_on_startup:
            await asyncio.sleep(max(60, self.cfg.scanner.interval_seconds))
        while True:
            try:
                await self.scan()
                await self.refresh_history()
            except Exception:  # never let the loop die
                log.exception("Unexpected scanner error")
            delay = self._next_delay()
            self.next_run_at = time.time() + delay
            await asyncio.sleep(delay)

def summarize_opportunity(o: dict[str, Any]) -> dict[str, Any]:
    keep = ("key", "route", "start", "tier", "status", "net_roi", "net_profit_div", "confidence", "n_steps")
    return {k: o.get(k) for k in keep}

