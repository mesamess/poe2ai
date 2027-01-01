"""Exchange-rate primitives and the execution-cost model.

Vocabulary
----------
vwap        units of ``to`` received per unit of ``frm`` at the pair's hourly volume-weighted average.
half-spread estimated cost of crossing from the VWAP to the side of the book we must trade against.
impact      additional price concession that grows with trade size relative to hourly flow (square-root law).
r_eff       vwap · (1 − half_spread) · (1 − impact)
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..config import ModelConfig


@dataclass
class Edge:
    frm: str
    to: str
    vwap: float
    value_ex: float                  # pair traded value during the snapshot hour (Exalted)
    vol_frm: float                   # units of frm traded
    vol_to: float                    # units of to traded
    highest_stock_to: float = 0.0    # largest stock of `to` observed on the book (units)
    range_frac: float | None = None  # external daily (high-low)/mid evidence, if any
    residual: float = 0.0            # ln(vwap) − ln(consensus rate); >0 = this pair pays more than consensus
    half_spread: float = 0.0
    spread_basis: list[str] = field(default_factory=list)
    gold_fee: float | None = None    # Currency Exchange gold fee per unit of `to` received (None = unknown)

    @property
    def min_units(self) -> float:
        return min(self.vol_frm, self.vol_to)


def half_spread(value_ex: float, cfg: ModelConfig, range_frac: float | None = None) -> tuple[float, list[str]]:
    """Estimated half-spread of a pair: base + liquidity term, floored by external range evidence."""
    basis = ["base"]
    liq = cfg.liquidity_spread_k * math.sqrt(cfg.reference_volume_ex / max(value_ex, 1.0))
    hs = cfg.base_half_spread + liq
    if liq > cfg.base_half_spread:
        basis.append("thin-market")
    if range_frac is not None and range_frac > 0:
        rng = cfg.poe2db_range_alpha * range_frac
        if rng > hs:
            hs = rng
            basis.append("poe2db-range")
    return min(hs, cfg.max_half_spread), basis


def impact(trade_value_ex: float, pair_value_ex: float, cfg: ModelConfig) -> float:
    """Square-root market impact as a fraction of price."""
    if trade_value_ex <= 0:
        return 0.0
    return min(0.5, cfg.impact_k * math.sqrt(trade_value_ex / max(pair_value_ex, 1.0)))


def effective_rate(edge: Edge, trade_value_ex: float, cfg: ModelConfig) -> tuple[float, float]:
    """Return (effective rate, impact) for converting a trade of ``trade_value_ex`` along ``edge``."""
    imp = impact(trade_value_ex, edge.value_ex, cfg)
    return edge.vwap * (1.0 - edge.half_spread) * (1.0 - imp), imp


def leg_capacity_ex(edge: Edge, value_to_ex: float, cfg: ModelConfig) -> float:
    """Largest trade (in Exalted) we consider practical on this leg."""
    flow_cap = cfg.participation_cap * edge.value_ex
    if edge.highest_stock_to > 0 and value_to_ex > 0:
        stock_cap = cfg.stock_share_cap * edge.highest_stock_to * value_to_ex
        return min(flow_cap, stock_cap)
    return flow_cap


def fill_minutes(trade_value_ex: float, edge: Edge, cfg: ModelConfig) -> float:
    """Rough time estimate for one leg: manual handling + waiting for enough counter-flow."""
    flow_per_min = max(edge.value_ex, 1.0) * cfg.fill_participation / 60.0
    return cfg.ui_minutes_per_leg + trade_value_ex / flow_per_min


def cycle_product(rates: list[float]) -> float:
    p = 1.0
    for r in rates:
        p *= r
    return p
