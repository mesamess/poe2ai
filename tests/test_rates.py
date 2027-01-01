import math

import pytest

from arbitrage.config import ModelConfig
from arbitrage.engine.rates import Edge, effective_rate, fill_minutes, half_spread, impact, leg_capacity_ex
from arbitrage.sources.models import PairObservation


def test_pair_vwap_both_directions():
    p = PairObservation("divine", "exalted", vol_a=13_779, vol_b=4_748_828, value_traded_ex=1)
    assert p.rate("divine", "exalted") == pytest.approx(344.64, rel=1e-3)
    assert p.rate("exalted", "divine") == pytest.approx(1 / 344.64, rel=1e-3)
    assert p.rate("divine", "exalted") * p.rate("exalted", "divine") == pytest.approx(1.0)
    with pytest.raises(KeyError):
        p.rate("divine", "chaos")


def test_half_spread_grows_for_thin_markets_and_is_capped():
    cfg = ModelConfig(base_half_spread=0.01, liquidity_spread_k=0.01, reference_volume_ex=100_000, max_half_spread=0.15)
    deep, _ = half_spread(10_000_000, cfg)
    ref, _ = half_spread(100_000, cfg)
    thin, basis = half_spread(1_000, cfg)
    assert deep < ref < thin
    assert ref == pytest.approx(0.02)
    assert "thin-market" in basis
    tiny, _ = half_spread(1, cfg)
    assert tiny == pytest.approx(0.15)


def test_half_spread_range_evidence_only_widens():
    cfg = ModelConfig(base_half_spread=0.01, liquidity_spread_k=0.0, poe2db_range_alpha=0.5)
    narrow, b1 = half_spread(1e6, cfg, range_frac=0.01)   # 0.5% < 1% base → ignored
    wide, b2 = half_spread(1e6, cfg, range_frac=0.10)     # 5% > base → used
    assert narrow == pytest.approx(0.01) and "poe2db-range" not in b1
    assert wide == pytest.approx(0.05) and "poe2db-range" in b2


def test_impact_square_root_law():
    cfg = ModelConfig(impact_k=0.1)
    assert impact(0, 1000, cfg) == 0
    i1 = impact(10, 1000, cfg)
    i4 = impact(40, 1000, cfg)
    assert i4 == pytest.approx(2 * i1)              # 4x size → 2x impact
    assert i1 == pytest.approx(0.1 * math.sqrt(0.01))
    assert impact(1e12, 1, cfg) == 0.5               # capped


def test_effective_rate_applies_spread_and_impact():
    cfg = ModelConfig(impact_k=0.1)
    e = Edge("a", "b", vwap=10.0, value_ex=10_000, vol_frm=1000, vol_to=10_000, half_spread=0.02)
    r, imp = effective_rate(e, 100, cfg)
    assert imp == pytest.approx(0.1 * math.sqrt(0.01))
    assert r == pytest.approx(10 * 0.98 * (1 - imp))
    r_small, _ = effective_rate(e, 1, cfg)
    assert r_small > r                               # slippage: bigger trades get worse rates


def test_leg_capacity_uses_tighter_of_flow_and_stock():
    cfg = ModelConfig(participation_cap=0.05, stock_share_cap=0.25)
    e = Edge("a", "b", vwap=1, value_ex=100_000, vol_frm=1, vol_to=1, highest_stock_to=100)
    assert leg_capacity_ex(e, value_to_ex=10, cfg=cfg) == pytest.approx(250)    # stock-bound
    e2 = Edge("a", "b", vwap=1, value_ex=1_000, vol_frm=1, vol_to=1, highest_stock_to=1e9)
    assert leg_capacity_ex(e2, value_to_ex=10, cfg=cfg) == pytest.approx(50)    # flow-bound


def test_fill_minutes_increase_with_size():
    cfg = ModelConfig(fill_participation=0.1, ui_minutes_per_leg=1.5)
    e = Edge("a", "b", vwap=1, value_ex=60_000, vol_frm=1, vol_to=1)
    assert fill_minutes(0, e, cfg) == pytest.approx(1.5)
    assert fill_minutes(600, e, cfg) == pytest.approx(1.5 + 6.0)
