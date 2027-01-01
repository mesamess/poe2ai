import math

import pytest

from arbitrage.config import ModelConfig
from arbitrage.engine.confidence import ConfidenceContext, score_route
from arbitrage.engine.cycles import canonical, find_cycles
from arbitrage.engine.graph import build_graph
from arbitrage.engine.opportunities import (
    TIER_EXECUTABLE, TIER_HIGH, TIER_THEORETICAL, assign_families, evaluate_all, evaluate_cycle, structural_component,
)
from arbitrage.engine.rates import Edge
from arbitrage.engine.routing import best_routes
from arbitrage.engine.simulate import profit_curve, simulate, size_grid
from arbitrage.engine.valuation import consensus_values, core_fixed_values

from .conftest import pair, snapshot


def ctx(**kw) -> ConfidenceContext:
    base = dict(snapshot_age_min=10, stale_after_min=150, suspicious_roi=0.25, stability={}, confirmations={},
                enriched=True)
    base.update(kw)
    return ConfidenceContext(**base)


# ------------------------------------------------------------------ valuation
def test_consensus_recovers_known_values(consistent_market):
    v = consensus_values(consistent_market.pairs, "exalted")
    assert v.values["divine"] == pytest.approx(100, rel=1e-6)
    assert v.values["chaos"] == pytest.approx(10, rel=1e-6)
    assert v.values["alch"] == pytest.approx(1, rel=1e-6)
    assert all(abs(r) < 1e-9 for r in v.residuals.values())


def test_consensus_pins_core_and_flags_mispriced_pair(mispriced_market):
    fixed = core_fixed_values(mispriced_market.pairs)
    assert fixed["divine"] == pytest.approx(100) and fixed["chaos"] == pytest.approx(10)
    v = consensus_values(mispriced_market.pairs, "exalted", fixed=fixed)
    assert v.values["divine"] == pytest.approx(100)
    # the alch/divine pair is the outlier: largest residual
    worst = max(v.residuals, key=lambda k: abs(v.residuals[k]))
    assert set(worst) == {"alch", "divine"}


def test_consensus_is_robust_to_one_manipulated_pair():
    pairs = [pair("divine", "exalted", 1000, 100_000), pair("x", "exalted", 1000, 1000)]
    pairs += [pair("x", f"c{i}", 1000, 1000) for i in range(6)] + [pair(f"c{i}", "exalted", 1000, 1000) for i in range(6)]
    pairs.append(pair("x", "divine", 1000, 100))   # absurd: x = 10 ex via this pair vs 1 ex everywhere else
    v = consensus_values(pairs, "exalted", fixed=core_fixed_values(pairs))
    assert v.values["x"] == pytest.approx(1.0, rel=0.15)


# -------------------------------------------------------------------- cycles
def test_no_cycles_in_consistent_market(consistent_market, model, det):
    v = consensus_values(consistent_market.pairs)
    g = build_graph(consistent_market, v, model, det)
    assert find_cycles(g, det.anchors, 4, 3, min_edge=1e-9) == []


def test_detects_triangular_cycle(mispriced_market, model, det):
    v = consensus_values(mispriced_market.pairs)
    g = build_graph(mispriced_market, v, model, det)
    cycles = find_cycles(g, det.anchors, 3, 3, min_edge=0.01)
    keys = {c.key for c in cycles}
    # buy alch with exalted (1 ex), sell for divine at the rich rate, divine back to exalted
    assert "divine>exalted>alch>divine" in keys
    best = cycles[0]
    assert best.theoretical_edge == pytest.approx(0.2, rel=1e-6)
    # reverse direction must not be reported as profitable
    assert "divine>alch>exalted>divine" not in keys


def test_cycle_canonicalisation_and_dedup(mispriced_market, model, det):
    assert canonical(("alch", "chaos", "divine"), ["divine", "exalted", "chaos"]) == ("divine", "alch", "chaos")
    v = consensus_values(mispriced_market.pairs)
    g = build_graph(mispriced_market, v, model, det)
    cycles = find_cycles(g, det.anchors, 4, 3, min_edge=0.0)
    keys = [c.key for c in cycles]
    assert len(keys) == len(set(keys))


def test_liquidity_pruning_removes_thin_pairs(mispriced_market, model, det):
    det.min_leg_units = 5_000          # alch/divine has only 1 200 divine traded
    g = build_graph(mispriced_market, consensus_values(mispriced_market.pairs), model, det)
    assert g.edge("alch", "divine") is None
    assert find_cycles(g, det.anchors, 4, 3, min_edge=0.01) == []


# ---------------------------------------------------------------- simulation
def _edges(g, route):
    return [g.edge(route[i], route[i + 1]) for i in range(len(route) - 1)]


def test_simulation_profit_math_without_costs(mispriced_market, model, det):
    v = consensus_values(mispriced_market.pairs, fixed=core_fixed_values(mispriced_market.pairs))
    g = build_graph(mispriced_market, v, model, det)
    edges = _edges(g, ["divine", "exalted", "alch", "divine"])
    sim = simulate(edges, 10, v.values, model)
    # 10 div → 1000 ex → 1000 alch → 12 div
    assert [leg.q_out for leg in sim.legs] == [1000, 1000, 12]
    assert sim.final_units == 12
    assert sim.invested_ex == pytest.approx(1000)
    assert sim.net_profit_ex == pytest.approx(200)
    assert sim.net_roi == pytest.approx(0.2)
    assert sim.gross_roi == pytest.approx(0.2)


def test_integer_lots_and_change_are_accounted(mispriced_market, model, det):
    v = consensus_values(mispriced_market.pairs, fixed=core_fixed_values(mispriced_market.pairs))
    g = build_graph(mispriced_market, v, model, det)
    edges = _edges(g, ["exalted", "alch", "divine", "exalted"])
    sim = simulate(edges, 150, v.values, model)
    # 150 ex → 150 alch → floor(1.8)=1 div spending ceil(1/0.012)=84 alch, 66 alch kept as change
    assert sim.legs[1].q_out == 1
    assert sim.legs[1].q_spent == 84
    assert sim.legs[1].change == pytest.approx(66)
    alch_value = v.values["alch"]                            # robust consensus value (≈1 ex)
    assert sim.change_value_ex == pytest.approx(66 * alch_value)   # no spread in zero-cost model
    assert sim.final_units == 100
    assert sim.net_profit_ex == pytest.approx(100 + 66 * alch_value - 150)


def test_costs_reduce_and_can_eliminate_profit(mispriced_market, det):
    fixed = core_fixed_values(mispriced_market.pairs)
    v = consensus_values(mispriced_market.pairs, fixed=fixed)
    cheap = ModelConfig(base_half_spread=0.01, liquidity_spread_k=0, impact_k=0, participation_cap=1, stock_share_cap=1)
    costly = ModelConfig(base_half_spread=0.07, liquidity_spread_k=0, impact_k=0, participation_cap=1, stock_share_cap=1)
    route = ["divine", "exalted", "alch", "divine"]
    s1 = simulate(_edges(build_graph(mispriced_market, v, cheap, det), route), 100, v.values, cheap)
    s2 = simulate(_edges(build_graph(mispriced_market, v, costly, det), route), 100, v.values, costly)
    assert 0 < s1.net_roi < 0.2
    assert s2.net_roi < 0        # 3 legs × 7% spread > 20% edge


def test_slippage_makes_profit_curve_peak_and_vanish(mispriced_market, det):
    fixed = core_fixed_values(mispriced_market.pairs)
    v = consensus_values(mispriced_market.pairs, fixed=fixed)
    m = ModelConfig(base_half_spread=0.01, liquidity_spread_k=0, impact_k=0.5, participation_cap=1, stock_share_cap=1)
    edges = _edges(build_graph(mispriced_market, v, m, det), ["divine", "exalted", "alch", "divine"])
    curve = profit_curve(edges, v.values, m, min_trade_value_ex=100)
    rois = [r for _, _, r in curve.points]
    assert rois[0] > rois[-1]                         # ROI falls with size
    assert curve.optimal is not None and curve.optimal.net_profit_ex > 0
    assert 0 < curve.max_profitable_units < curve.capacity_units   # disappears at large size
    assert curve.optimal.start_units <= curve.max_profitable_units


def test_size_grid_is_integer_and_bounded():
    g = size_grid(3, 1000, 10)
    assert g[0] == 3 and g[-1] == 1000
    assert all(float(x).is_integer() for x in g) and g == sorted(set(g))
    assert size_grid(5, 2) == [5]


# ----------------------------------------------------------- tiers/confidence
def test_tiers_distinguish_theoretical_executable_high(mispriced_market, det):
    fixed = core_fixed_values(mispriced_market.pairs)
    v = consensus_values(mispriced_market.pairs, fixed=fixed)
    cheap = ModelConfig(base_half_spread=0.01, liquidity_spread_k=0, impact_k=0.01, participation_cap=0.5, stock_share_cap=1)
    g = build_graph(mispriced_market, v, cheap, det)
    cyc = [c for c in find_cycles(g, det.anchors, 3, 3, 0.0) if c.key == "divine>exalted>alch>divine"][0]
    stab = {(e.frm, e.to): 0.0 for e in g.edges.values()}
    opp = evaluate_cycle(cyc, g, v.values, v.values["divine"], cheap, det, ctx(stability=stab), epochs_seen=3)
    assert opp.tier in (TIER_EXECUTABLE, TIER_HIGH) and opp.net_profit_ex > 0

    costly = ModelConfig(base_half_spread=0.08, liquidity_spread_k=0, impact_k=0, participation_cap=1, stock_share_cap=1)
    g2 = build_graph(mispriced_market, v, costly, det)
    opp2 = evaluate_cycle(cyc, g2, v.values, v.values["divine"], costly, det, ctx(), epochs_seen=3)
    assert opp2.tier == TIER_THEORETICAL and "spread-eats-edge" in opp2.flags

    # first sighting can never be high-confidence with the default persistence requirement
    det.min_epochs_for_high_confidence = 2
    opp3 = evaluate_cycle(cyc, g, v.values, v.values["divine"], cheap, det, ctx(stability=stab), epochs_seen=1)
    assert opp3.tier != TIER_HIGH


def test_confidence_penalises_stale_thin_implausible():
    good = [Edge("a", "b", 1, 5e6, 1e5, 1e5), Edge("b", "c", 1, 5e6, 1e5, 1e5), Edge("c", "a", 1, 5e6, 1e5, 1e5)]
    stab = {(e.frm, e.to): 0.01 for e in good}
    base = score_route(good, 0.03, 4, ctx(stability=stab))
    assert base.score > 70 and not base.flags
    stale = score_route(good, 0.03, 4, ctx(stability=stab, snapshot_age_min=400))
    assert "stale" in stale.flags and stale.score < base.score - 20
    thin = [Edge("a", "b", 1, 1500, 5, 5)] + good[1:]
    t = score_route(thin, 0.03, 4, ctx(stability=stab))
    assert {"thin-leg", "low-trade-count"} <= set(t.flags) and t.score < base.score
    wild = score_route(good, 0.6, 4, ctx(stability=stab))
    assert "implausible-roi" in wild.flags and wild.score < base.score
    jump = score_route(good, 0.03, 4, ctx(stability={**stab, ("a", "b"): 0.5}))
    assert "rate-jump" in jump.flags


def test_structural_component_sign():
    bias = {"divine": 0.1, "chaos": -0.05}
    edges = [Edge("chaos", "x", 1, 1, 1, 1), Edge("x", "divine", 1, 1, 1, 1), Edge("divine", "chaos", 1, 1, 1, 1)]
    # buying x with chaos uses chaos premium (+0.05), selling x for divine uses divine premium (+0.1)
    assert structural_component(edges, bias) == pytest.approx(0.15)


def test_evaluate_all_ranks_and_groups_families(mispriced_market, model, det):
    v = consensus_values(mispriced_market.pairs, fixed=core_fixed_values(mispriced_market.pairs))
    g = build_graph(mispriced_market, v, model, det)
    cycles = find_cycles(g, det.anchors, 4, 3, 0.0)
    opps = evaluate_all(cycles, g, v.values, v.values["divine"], model, det, ctx())
    execs = [o for o in opps if o.tier != TIER_THEORETICAL]
    assert execs and all(o.net_profit_ex > 0 for o in execs)
    assert [o.risk_adjusted_profit_ex for o in execs] == sorted([o.risk_adjusted_profit_ex for o in execs], reverse=True)
    fams = {o.family for o in opps}
    assert sum(o.is_primary for o in opps) == len(fams)
    assign_families(opps)   # idempotent
    assert sum(o.is_primary for o in opps) == len(fams)


# ------------------------------------------------------------------- routing
def test_routing_finds_better_indirect_path(mispriced_market, model, det):
    v = consensus_values(mispriced_market.pairs, fixed=core_fixed_values(mispriced_market.pairs))
    g = build_graph(mispriced_market, v, model, det)
    routes = best_routes(g, "exalted", "divine", 1000, v.values, model, max_credible_gain=0.5)
    assert routes[0].path == ["exalted", "alch", "divine"]
    assert routes[0].amount_out == 12
    direct = [r for r in routes if r.path == ["exalted", "divine"]][0]
    assert direct.amount_out == 10
    assert routes[0].vs_direct_pct == pytest.approx(20, rel=1e-6)


def test_routing_demotes_implausible_gains(mispriced_market, model, det):
    v = consensus_values(mispriced_market.pairs, fixed=core_fixed_values(mispriced_market.pairs))
    g = build_graph(mispriced_market, v, model, det)
    routes = best_routes(g, "exalted", "divine", 1000, v.values, model, max_credible_gain=0.10)
    assert routes[0].credible
    bad = [r for r in routes if r.path == ["exalted", "alch", "divine"]][0]
    assert "implausible-gain" in bad.flags and not bad.credible


def test_snapshot_fixture_helper():
    s = snapshot([pair("a", "b", 1, 2)])
    assert set(s.currencies) == {"a", "b"}
    assert math.isclose(s.pairs[0].rate("a", "b"), 2)


def test_scanner_polls_fast_only_when_snapshot_due(tmp_path, monkeypatch):
    import time as _t
    from types import SimpleNamespace
    from arbitrage.config import AppConfig
    from arbitrage.scanner import Scanner
    cfg = AppConfig()
    sc = Scanner.__new__(Scanner)
    sc.cfg = cfg
    epoch = 1_800_000_000                          # window start of latest snapshot (on the hour)
    sc.state = SimpleNamespace(epoch=epoch)
    due_end = epoch + 7200                         # end of the window we are waiting for
    monkeypatch.setattr(_t, "time", lambda: due_end - 1800)        # half an hour before: sleep until fast window
    assert Scanner._next_delay(sc) == pytest.approx(min(cfg.scanner.interval_seconds, 1800 + 180))
    monkeypatch.setattr(_t, "time", lambda: due_end + 300)         # 5 min after the hour: fast polling
    assert Scanner._next_delay(sc) == cfg.scanner.fast_poll_seconds
    monkeypatch.setattr(_t, "time", lambda: due_end + 7200)        # long overdue: back to idle interval
    assert Scanner._next_delay(sc) == cfg.scanner.interval_seconds
