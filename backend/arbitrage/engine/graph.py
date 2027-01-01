"""Directed rate graph built from exactly one exchange snapshot."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from ..config import DetectionConfig, ModelConfig
from ..sources.models import ExchangeSnapshot
from .rates import Edge, half_spread
from .valuation import ConsensusValuation


@dataclass
class RateGraph:
    edges: dict[tuple[str, str], Edge] = field(default_factory=dict)
    adj: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    n_pairs_total: int = 0
    n_pairs_pruned: int = 0
    anomalies: list[dict] = field(default_factory=list)   # pairs excluded for deviating too far from consensus

    def edge(self, frm: str, to: str) -> Edge | None:
        return self.edges.get((frm, to))

    def add(self, e: Edge) -> None:
        self.edges[(e.frm, e.to)] = e
        self.adj[e.frm].append(e.to)


def build_graph(
    snap: ExchangeSnapshot,
    valuation: ConsensusValuation | None,
    model: ModelConfig,
    det: DetectionConfig,
    range_evidence: dict[str, float] | None = None,
    gold_fees: dict[str, float] | None = None,
) -> RateGraph:
    """Edges for every pair with volume that passes the liquidity minimums (both directions)."""
    g = RateGraph(n_pairs_total=len(snap.pairs))
    range_evidence = range_evidence or {}
    for p in snap.pairs:
        if not p.has_volume:
            continue
        if p.value_traded_ex < det.min_leg_value_ex or min(p.vol_a, p.vol_b) < det.min_leg_units:
            g.n_pairs_pruned += 1
            continue
        resid = valuation.residuals.get((p.a, p.b), 0.0) if valuation else 0.0
        if abs(resid) > det.max_edge_residual:
            # far from the robust consensus: most likely a thin/manipulated market or fat-finger trades
            g.anomalies.append({"a": p.a, "b": p.b, "residual": resid, "value_ex": p.value_traded_ex,
                                "vol_a": p.vol_a, "vol_b": p.vol_b, "rate": p.rate(p.a, p.b)})
            continue
        rng = max(range_evidence.get(p.a, 0.0), range_evidence.get(p.b, 0.0)) or None
        hs, basis = half_spread(p.value_traded_ex, model, rng)
        for frm, to, sign in ((p.a, p.b, 1.0), (p.b, p.a, -1.0)):
            g.add(Edge(
                frm=frm, to=to, vwap=p.rate(frm, to), value_ex=p.value_traded_ex,
                vol_frm=p.volume_of(frm), vol_to=p.volume_of(to), highest_stock_to=p.highest_stock_of(to),
                range_frac=rng, residual=sign * resid, half_spread=hs, spread_basis=basis,
                gold_fee=(gold_fees or {}).get(to),
            ))
    return g
