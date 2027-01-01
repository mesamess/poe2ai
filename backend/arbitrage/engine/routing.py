"""Best conversion route between two currencies (hop-limited, cost-aware).

Answers "I hold A and want B — what's the best way to convert, and how much better than the direct pair?"
Uses a hop-limited dynamic program (Bellman-Ford style, k relaxations) on ln(effective rate), which is
correct with the arbitrary-sign weights that exchange rates produce; paths are kept simple.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from ..config import ModelConfig
from .graph import RateGraph
from .rates import effective_rate
from .simulate import simulate


@dataclass
class Route:
    path: list[str]
    amount_in: float
    amount_out: float
    effective_rate: float
    vs_direct_pct: float | None
    value_in_ex: float
    value_out_ex: float
    efficiency: float           # value_out / value_in at consensus values
    minutes: float
    legs: list[dict]
    min_leg_value_ex: float = 0.0
    max_abs_residual_pct: float = 0.0
    flags: list[str] | None = None
    gold: float = 0.0                 # Currency Exchange gold fees for the whole route
    gold_unknown_legs: int = 0

    @property
    def credible(self) -> bool:
        return not ({"implausible-gain", "off-consensus-leg"} & set(self.flags or []))


def best_routes(g: RateGraph, frm: str, to: str, amount: float, values: dict[str, float], cfg: ModelConfig,
                max_hops: int = 3, top: int = 5, max_credible_gain: float = 0.15) -> list[Route]:
    if frm not in g.adj or to not in values or frm not in values:
        return []
    trade_val = amount * values[frm]

    def lr(a: str, b: str) -> float:
        e = g.edges[(a, b)]
        r, _ = effective_rate(e, trade_val, cfg)
        return math.log(r) if r > 0 else -math.inf

    # dp[node] = list of (logrun, path) best few paths reaching node with exactly h hops
    frontier: dict[str, list[tuple[float, list[str]]]] = {frm: [(0.0, [frm])]}
    candidates: list[tuple[float, list[str]]] = []
    for _ in range(max_hops):
        nxt: dict[str, list[tuple[float, list[str]]]] = {}
        for node, plist in frontier.items():
            for ls, path in plist:
                for m in g.adj.get(node, ()):
                    if m in path:
                        continue
                    val = ls + lr(node, m)
                    if m == to:
                        candidates.append((val, path + [m]))
                        continue
                    bucket = nxt.setdefault(m, [])
                    bucket.append((val, path + [m]))
        # keep best 3 per node to bound the search
        frontier = {n: sorted(v, key=lambda t: t[0], reverse=True)[:3] for n, v in nxt.items()}

    candidates.sort(key=lambda t: t[0], reverse=True)
    direct = next((math.exp(v) for v, p in candidates if len(p) == 2), None)
    routes: list[Route] = []
    seen: set[tuple[str, ...]] = set()
    direct_path = [frm, to]
    ordered = [p for _, p in candidates[:80]]
    if any(p == direct_path for _, p in candidates) and direct_path not in ordered:
        ordered.append(direct_path)
    for path in ordered:
        if tuple(path) in seen:
            continue
        seen.add(tuple(path))
        edges = [g.edges[(path[i], path[i + 1])] for i in range(len(path) - 1)]
        sim = simulate(edges, amount, values, cfg)
        if not sim.completed:
            continue
        out_units = sim.final_units
        eff_rate = out_units / amount
        efficiency = (out_units * values[to] + sim.change_value_ex) / (amount * values[frm])
        max_resid = max(abs(e.residual) for e in edges)
        flags = (["thin-leg"] if min(e.value_ex for e in edges) < 10_000 else []) \
            + (["off-consensus-leg"] if max_resid > 0.25 else []) \
            + (["implausible-gain"] if efficiency > 1 + max_credible_gain else [])
        routes.append(Route(
            path=path, amount_in=amount, amount_out=out_units, effective_rate=eff_rate,
            vs_direct_pct=(eff_rate / direct - 1) * 100 if direct else None,
            value_in_ex=amount * values[frm], value_out_ex=out_units * values[to] + sim.change_value_ex,
            efficiency=efficiency, minutes=sim.minutes, legs=[asdict(leg) for leg in sim.legs],
            min_leg_value_ex=min(e.value_ex for e in edges),
            max_abs_residual_pct=(math.exp(max_resid) - 1) * 100, flags=flags,
            gold=sim.gold, gold_unknown_legs=sim.gold_unknown_legs,
        ))
    # Credible routes first (no implausible gain / far-off-consensus legs), then the rest for transparency.
    routes.sort(key=lambda r: (not r.credible, -r.amount_out))
    return routes[:top]
