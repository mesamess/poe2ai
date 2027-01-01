"""Confidence scoring for trade routes.

The score (0–100) is a weighted geometric mean of independent evidence components, so a single very weak
component (e.g. stale data, a 5-unit leg) drags the whole score down instead of being averaged away.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .rates import Edge

WEIGHTS = {
    "freshness": 1.5,
    "liquidity": 1.5,
    "trade_count": 1.0,
    "stability": 1.0,
    "cross_source": 0.6,       # same upstream data ⇒ integrity check, not independent proof
    "persistence": 1.2,
    "legs": 0.5,
    "plausibility": 1.5,
}
HARD_FLAGS = {"stale", "implausible-roi", "contradicted", "rate-jump"}


@dataclass
class ConfidenceContext:
    snapshot_age_min: float
    stale_after_min: float
    suspicious_roi: float
    # (frm, to) -> |ln(current vwap / rolling median)|, None if no history
    stability: dict[tuple[str, str], float] = field(default_factory=dict)
    # (frm, to) -> |ln(scout vwap / independent source rate)|
    confirmations: dict[tuple[str, str], float] = field(default_factory=dict)
    enriched: bool = False


@dataclass
class ConfidenceResult:
    score: float
    liquidity_score: float
    components: dict[str, float]
    flags: list[str]


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def liquidity_component(edges: list[Edge]) -> float:
    v = min(e.value_ex for e in edges)
    return _clamp(math.log10(max(v, 1.0) / 1e3) / 3.0)       # 1k ex/h → 0, 1M ex/h → 1


def trade_count_component(edges: list[Edge]) -> float:
    u = min(e.min_units for e in edges)
    return _clamp(math.log10(max(u, 1.0)) / 3.5)              # ~3 000 units → 1


def score_route(edges: list[Edge], net_roi: float, epochs_seen: int, ctx: ConfidenceContext) -> ConfidenceResult:
    flags: list[str] = []
    c: dict[str, float] = {}

    age = ctx.snapshot_age_min
    c["freshness"] = 1.0 if age <= 75 else _clamp(1 - (age - 75) / max(ctx.stale_after_min - 15, 1))
    if age > ctx.stale_after_min:
        flags.append("stale")

    c["liquidity"] = liquidity_component(edges)
    if c["liquidity"] < 0.25:
        flags.append("thin-leg")
    c["trade_count"] = trade_count_component(edges)
    if c["trade_count"] < 0.4:
        flags.append("low-trade-count")

    devs = [ctx.stability[(e.frm, e.to)] for e in edges if (e.frm, e.to) in ctx.stability]
    if devs:
        worst = max(devs)
        c["stability"] = math.exp(-worst / 0.12)
        if worst > 0.25:
            flags.append("rate-jump")
    else:
        c["stability"] = 0.6
        flags.append("no-history")

    conf = [ctx.confirmations[(e.frm, e.to)] for e in edges if (e.frm, e.to) in ctx.confirmations]
    if conf:
        c["cross_source"] = sum(math.exp(-d / 0.08) for d in conf) / len(conf)
        if max(conf) > 0.2:
            flags.append("contradicted")
    else:
        c["cross_source"] = 0.6
        if not ctx.enriched:
            flags.append("unverified")

    c["persistence"] = {1: 0.45, 2: 0.7, 3: 0.85}.get(epochs_seen, 1.0 if epochs_seen > 3 else 0.45)
    if epochs_seen <= 1:
        flags.append("new")
    c["legs"] = {2: 1.0, 3: 1.0, 4: 0.85, 5: 0.7}.get(len(edges), 0.6)
    # Large edges in a market anyone can arbitrage are far more often artifacts than free money.
    c["plausibility"] = 1.0 if net_roi <= 0.05 else math.exp(-(net_roi - 0.05) / 0.15)
    if net_roi > ctx.suspicious_roi:
        flags.append("implausible-roi")
    if any("poe2db-range" in e.spread_basis for e in edges):
        flags.append("wide-range")

    wsum = sum(WEIGHTS.values())
    score = math.exp(sum(WEIGHTS[k] * math.log(max(v, 0.02)) for k, v in c.items()) / wsum) * 100
    liq = 100 * math.sqrt(c["liquidity"] * c["trade_count"])
    return ConfidenceResult(round(score, 1), round(liq, 1), {k: round(v, 3) for k, v in c.items()}, flags)
