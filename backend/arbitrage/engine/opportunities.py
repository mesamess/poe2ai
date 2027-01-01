"""Turn cycles into sized, scored, tiered trading opportunities."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

from ..config import DetectionConfig, ModelConfig
from .confidence import HARD_FLAGS, ConfidenceContext, score_route
from .cycles import Cycle
from .graph import RateGraph
from .rates import Edge
from .simulate import ProfitCurve, SimResult, profit_curve, simulate

TIER_THEORETICAL = "theoretical"
TIER_EXECUTABLE = "executable"
TIER_HIGH = "high_confidence"
TIER_RANK = {TIER_THEORETICAL: 0, TIER_EXECUTABLE: 1, TIER_HIGH: 2}


@dataclass
class Opportunity:
    key: str
    kind: str
    route: list[str]
    start: str
    end: str
    n_steps: int
    tier: str
    status: str
    theoretical_edge: float
    cost_adjusted_edge: float          # Σ ln(vwap·(1−h)) as a fraction, before size effects
    confidence: float
    liquidity_score: float
    components: dict[str, float]
    flags: list[str]
    # headline = at optimal size (max absolute net profit) if executable, else at the minimum size
    invested_units: float
    invested_ex: float
    expected_return_units: float
    gross_profit_ex: float
    net_profit_ex: float
    net_roi: float
    minutes: float
    # at configured target size
    target_units: float
    target_net_profit_ex: float
    target_net_roi: float
    # sizing
    min_units: float
    capacity_units: float
    max_profitable_units: float
    size_fragile: bool
    legs: list[dict]
    curve: list[tuple[float, float, float]]
    epochs_seen: int = 1
    first_seen_at: float | None = None
    risk_adjusted_profit_ex: float = 0.0
    categories: list[str] = field(default_factory=list)
    structural_share: float = 0.0      # fraction of the edge explained by quote-currency premiums
    idiosyncratic_edge: float = 0.0    # edge left after removing structural premiums and spreads
    execution_style: str = "take"      # "take" (fill existing orders) or "flip" (post orders and wait)
    family: str = ""                   # the legs that drive the edge; routes sharing them are variants
    is_primary: bool = True
    variants: int = 1
    gold: float = 0.0                  # Currency Exchange gold fees at the headline size
    gold_unknown_legs: int = 0         # legs whose fee is unknown (gold is then a lower bound)
    gold_cost_ex: float = 0.0          # gold priced in ex and already subtracted (0 unless configured)
    target_gold: float = 0.0

    def to_dict(self, ex_per_div: float) -> dict:
        d = asdict(self)
        d["net_profit_div"] = self.net_profit_ex / ex_per_div
        d["gross_profit_div"] = self.gross_profit_ex / ex_per_div
        d["invested_div"] = self.invested_ex / ex_per_div
        d["gold_per_div_profit"] = (self.gold / d["net_profit_div"]) if d["net_profit_div"] > 0 else None
        d["target_net_profit_div"] = self.target_net_profit_ex / ex_per_div
        d["risk_adjusted_profit_div"] = self.risk_adjusted_profit_ex / ex_per_div
        return d


def family_key(edges: list[Edge]) -> str:
    """Identify the mispricing a route exploits: its two legs with the largest positive residual.

    Many routes differ only in a low-residual 'connector' leg (e.g. Divine→X→Chaos) while exploiting the same
    underlying gap; grouping them keeps the ranking diverse and honest about how many distinct ideas exist.
    """
    drivers = sorted(edges, key=lambda e: e.residual, reverse=True)[:2]
    return "|".join(sorted(f"{e.frm}>{e.to}" for e in drivers))


def structural_component(edges: list[Edge], quote_bias: dict[str, float] | None) -> float:
    """Part of a route's log edge explained by systematic quote-currency premiums (see valuation.quote_biases)."""
    if not quote_bias:
        return 0.0
    total = 0.0
    for e in edges:
        if e.to in quote_bias and e.frm not in quote_bias:
            total += quote_bias[e.to]
        elif e.frm in quote_bias and e.to not in quote_bias:
            total -= quote_bias[e.frm]
    return total


def cost_adjusted_edge(edges: list[Edge]) -> float:
    return math.exp(sum(math.log(e.vwap * (1 - e.half_spread)) for e in edges)) - 1


def classify_status(tier: str, net_roi: float, confidence: float, flags: list[str], det: DetectionConfig) -> str:
    if "stale" in flags:
        return "stale"
    if tier == TIER_THEORETICAL:
        return "not-executable"
    if confidence < 40 or any(f in HARD_FLAGS for f in flags):
        return "risky"
    if net_roi >= det.min_roi:
        return "profitable"
    return "marginal"


def evaluate_cycle(
    cycle: Cycle,
    g: RateGraph,
    values: dict[str, float],
    ex_per_div: float,
    model: ModelConfig,
    det: DetectionConfig,
    ctx: ConfidenceContext,
    epochs_seen: int = 1,
    categories: dict[str, str] | None = None,
    quote_bias: dict[str, float] | None = None,
) -> Opportunity | None:
    edges = [g.edge(a, b) for a, b in cycle.legs]
    if any(e is None for e in edges) or any(n not in values for n in cycle.nodes):
        return None
    edges = [e for e in edges if e is not None]
    start = cycle.nodes[0]
    v_start = values[start]
    cae = cost_adjusted_edge(edges)

    curve: ProfitCurve | None = None
    if cae > 0:
        curve = profit_curve(edges, values, model, det.min_trade_value_ex)
    min_units = max(1.0, math.ceil(det.min_trade_value_ex / v_start))
    target_units = max(min_units, round(det.target_investment_div * ex_per_div / v_start))
    if curve and curve.capacity_units >= min_units:
        target_units = min(target_units, max(min_units, math.floor(curve.capacity_units)))
    target_sim = simulate(edges, target_units, values, model)

    executable = bool(curve and curve.optimal and curve.optimal.completed and curve.optimal.net_profit_ex > 0)
    head: SimResult = curve.optimal if executable and curve and curve.optimal else simulate(edges, min_units, values, model)

    conf = score_route(edges, head.net_roi, epochs_seen, ctx)
    flags = list(conf.flags)
    structural = structural_component(edges, quote_bias)
    share = max(0.0, min(1.0, structural / cycle.log_edge)) if cycle.log_edge > 0 else 0.0
    spread_cost = -sum(math.log(1 - e.half_spread) for e in edges)
    idio = math.exp(cycle.log_edge - max(structural, 0.0) - spread_cost) - 1
    style = "flip" if share >= 0.5 else "take"
    if style == "flip":
        flags.append("structural-premium")
    size_fragile = executable and target_sim.net_profit_ex <= 0
    if size_fragile:
        flags.append("size-fragile")
    if not executable and cae <= 0:
        flags.append("spread-eats-edge")
    elif not executable:
        flags.append("lot-size-or-capacity")

    tier = TIER_THEORETICAL
    if executable:
        tier = TIER_EXECUTABLE
        if (target_sim.net_roi >= det.min_roi and conf.score >= det.high_confidence_threshold
                and not any(f in HARD_FLAGS for f in flags) and idio >= det.min_roi
                and epochs_seen >= det.min_epochs_for_high_confidence and "no-history" not in flags):
            tier = TIER_HIGH
    status = classify_status(tier, head.net_roi, conf.score, flags, det)
    cats = sorted({(categories or {}).get(n, "") for n in cycle.nodes} - {""})

    return Opportunity(
        key=cycle.key, kind="cycle", route=list(cycle.nodes) + [start], start=start, end=start,
        n_steps=len(edges), tier=tier, status=status, theoretical_edge=cycle.theoretical_edge,
        cost_adjusted_edge=cae, confidence=conf.score, liquidity_score=conf.liquidity_score,
        components=conf.components, flags=flags,
        invested_units=head.start_units, invested_ex=head.invested_ex,
        expected_return_units=head.net_return_ex / v_start, gross_profit_ex=head.gross_profit_ex,
        net_profit_ex=head.net_profit_ex, net_roi=head.net_roi, minutes=head.minutes,
        target_units=target_units, target_net_profit_ex=target_sim.net_profit_ex, target_net_roi=target_sim.net_roi,
        min_units=min_units, capacity_units=curve.capacity_units if curve else 0.0,
        max_profitable_units=curve.max_profitable_units if curve else 0.0, size_fragile=size_fragile,
        legs=[asdict(leg) for leg in head.legs], curve=curve.points if curve else [],
        epochs_seen=epochs_seen,
        risk_adjusted_profit_ex=max(head.net_profit_ex, 0.0) * conf.score / 100.0 if executable else 0.0,
        categories=cats,
        family=family_key(edges),
        structural_share=share, idiosyncratic_edge=idio, execution_style=style,
        gold=head.gold, gold_unknown_legs=head.gold_unknown_legs, gold_cost_ex=head.gold_cost_ex,
        target_gold=target_sim.gold,
    )


def rank_key(o: Opportunity) -> tuple:
    return (TIER_RANK[o.tier], o.risk_adjusted_profit_ex, o.confidence, o.net_roi)


def evaluate_all(
    cycles: list[Cycle],
    g: RateGraph,
    values: dict[str, float],
    ex_per_div: float,
    model: ModelConfig,
    det: DetectionConfig,
    ctx: ConfidenceContext,
    epochs_seen: dict[str, int] | None = None,
    categories: dict[str, str] | None = None,
    quote_bias: dict[str, float] | None = None,
) -> list[Opportunity]:
    epochs_seen = epochs_seen or {}
    out: list[Opportunity] = []
    for cyc in cycles:
        opp = evaluate_cycle(cyc, g, values, ex_per_div, model, det, ctx,
                             epochs_seen.get(cyc.key, 0) + 1, categories, quote_bias)
        if opp:
            out.append(opp)
    out.sort(key=rank_key, reverse=True)
    executable = [o for o in out if o.tier != TIER_THEORETICAL][: det.keep_top_n]
    theoretical = [o for o in out if o.tier == TIER_THEORETICAL][: det.report_theoretical_top_n]
    return assign_families(executable + theoretical)


def assign_families(opps: list[Opportunity]) -> list[Opportunity]:
    """Mark the best route of each family as primary and count its variants (input must be ranked)."""
    counts: dict[str, int] = {}
    for o in opps:
        counts[o.family] = counts.get(o.family, 0) + 1
    seen: set[str] = set()
    for o in opps:
        o.is_primary = o.family not in seen
        o.variants = counts[o.family]
        seen.add(o.family)
    return opps
