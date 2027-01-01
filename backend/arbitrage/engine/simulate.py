"""Cost-aware, integer-lot simulation of a multi-step trade route.

Each leg converts ``q_in`` whole units at the effective rate. The Currency Exchange delivers whole items,
so the output is floored; only the input actually needed for that output is spent and the remainder
("change") is kept and valued conservatively at consensus value minus its half-spread.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

from ..config import ModelConfig
from .rates import Edge, effective_rate, fill_minutes, leg_capacity_ex


@dataclass
class LegResult:
    frm: str
    to: str
    q_in: float
    q_spent: float
    q_out: float
    vwap: float
    r_eff: float
    half_spread: float
    impact: float
    trade_value_ex: float
    pair_value_ex: float
    minutes: float
    change: float            # units of `frm` not spent (kept)
    spread_basis: list[str] = field(default_factory=list)
    gold: float | None = None  # Currency Exchange gold fee for this leg (None = fee unknown)


@dataclass
class SimResult:
    start: str
    start_units: float
    final_units: float
    invested_ex: float
    gross_return_ex: float    # at pure VWAP, no costs, no flooring
    net_return_ex: float      # after costs + flooring, incl. change value
    change_value_ex: float
    minutes: float
    legs: list[LegResult]
    completed: bool
    gold: float = 0.0            # total gold fee of the legs whose fee is known
    gold_unknown_legs: int = 0
    gold_cost_ex: float = 0.0    # gold priced in Exalted (only when model.gold_value_ex_per_1000 > 0)

    @property
    def gross_profit_ex(self) -> float:
        return self.gross_return_ex - self.invested_ex

    @property
    def net_profit_ex(self) -> float:
        return self.net_return_ex - self.invested_ex

    @property
    def net_roi(self) -> float:
        return self.net_profit_ex / self.invested_ex if self.invested_ex > 0 else 0.0

    @property
    def gross_roi(self) -> float:
        return self.gross_profit_ex / self.invested_ex if self.invested_ex > 0 else 0.0

    def to_dict(self) -> dict:
        d = asdict(self)
        d.update(net_profit_ex=self.net_profit_ex, gross_profit_ex=self.gross_profit_ex,
                 net_roi=self.net_roi, gross_roi=self.gross_roi)
        return d


def leg_gold(e: Edge, q_out: float, cfg: ModelConfig) -> float | None:
    """Gold fee of one exchange: charged on the item received, per unit (default) or once per order."""
    if e.gold_fee is None:
        return None
    if q_out <= 0:
        return 0.0
    return e.gold_fee * q_out if cfg.gold_fee_basis == "per_unit_received" else e.gold_fee


def simulate(edges: list[Edge], start_units: float, values: dict[str, float], cfg: ModelConfig) -> SimResult:
    start = edges[0].frm
    v_start = values[start]
    invested = start_units * v_start
    q = float(start_units)
    gross_q = float(start_units)
    legs: list[LegResult] = []
    change_value = 0.0
    minutes = 0.0
    completed = True
    for e in edges:
        gross_q *= e.vwap
        trade_val = q * values[e.frm]
        r, imp = effective_rate(e, trade_val, cfg)
        out = math.floor(q * r + 1e-9)
        spent = min(q, math.ceil(out / r - 1e-9)) if out > 0 else 0.0
        change = q - spent
        change_value += change * values[e.frm] * (1.0 - e.half_spread)
        mins = fill_minutes(trade_val, e, cfg)
        minutes += mins
        legs.append(LegResult(
            frm=e.frm, to=e.to, q_in=q, q_spent=spent, q_out=out, vwap=e.vwap, r_eff=r,
            half_spread=e.half_spread, impact=imp, trade_value_ex=trade_val, pair_value_ex=e.value_ex,
            minutes=mins, change=change, spread_basis=list(e.spread_basis), gold=leg_gold(e, out, cfg),
        ))
        q = float(out)
        if q <= 0:
            completed = False
            break
    final = q if completed else 0.0
    gold = sum(leg.gold or 0.0 for leg in legs)
    gold_cost_ex = gold / 1000.0 * cfg.gold_value_ex_per_1000 if cfg.gold_value_ex_per_1000 > 0 else 0.0
    return SimResult(
        start=start, start_units=start_units, final_units=final, invested_ex=invested,
        gross_return_ex=gross_q * v_start, net_return_ex=final * v_start + change_value - gold_cost_ex,
        change_value_ex=change_value, minutes=minutes, legs=legs, completed=completed,
        gold=gold, gold_unknown_legs=sum(1 for leg in legs if leg.gold is None), gold_cost_ex=gold_cost_ex,
    )


def capacity_units(edges: list[Edge], values: dict[str, float], cfg: ModelConfig) -> float:
    """Max practical start size (units of the start currency) = tightest leg capacity."""
    cap_ex = min(leg_capacity_ex(e, values[e.to], cfg) for e in edges)
    return cap_ex / values[edges[0].frm]


@dataclass
class ProfitCurve:
    points: list[tuple[float, float, float]]   # (start_units, net_profit_ex, net_roi)
    optimal: SimResult | None                  # max absolute net profit
    max_profitable_units: float                # largest tested size still profitable (0 if none)
    capacity_units: float
    min_units: float


def size_grid(lo: float, hi: float, n: int = 24) -> list[float]:
    lo = max(1.0, math.ceil(lo))
    hi = max(lo, math.floor(hi))
    if hi <= lo:
        return [lo]
    pts = {lo, hi}
    ratio = (hi / lo) ** (1.0 / (n - 1))
    x = lo
    for _ in range(n):
        pts.add(float(round(x)))
        x *= ratio
    return sorted(p for p in pts if lo <= p <= hi)


def profit_curve(edges: list[Edge], values: dict[str, float], cfg: ModelConfig, min_trade_value_ex: float,
                 n_points: int = 24) -> ProfitCurve:
    v_start = values[edges[0].frm]
    min_units = max(1.0, math.ceil(min_trade_value_ex / v_start))
    cap = capacity_units(edges, values, cfg)
    if cap < min_units:
        return ProfitCurve([], None, 0.0, cap, min_units)
    best: SimResult | None = None
    pts = []
    max_prof = 0.0
    for u in size_grid(min_units, cap, n_points):
        s = simulate(edges, u, values, cfg)
        pts.append((u, s.net_profit_ex, s.net_roi))
        if s.net_profit_ex > 0:
            max_prof = u
        if best is None or s.net_profit_ex > best.net_profit_ex:
            best = s
    return ProfitCurve(pts, best, max_prof, cap, min_units)
