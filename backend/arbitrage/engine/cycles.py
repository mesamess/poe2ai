"""Cycle enumeration on the rate graph.

Cycles start and end at an *anchor* currency (what traders hold: Divine / Exalted / Chaos by default).
Depth-first search up to ``max_len`` legs; each cycle is canonicalised (rotated to its highest-priority anchor)
so the same loop found from different anchors is reported once. Pure-VWAP edge (no costs) is the
theoretical edge; cost-aware evaluation happens in ``simulate``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .graph import RateGraph


@dataclass(frozen=True)
class Cycle:
    nodes: tuple[str, ...]          # e.g. ("divine", "chaos", "alch") meaning divine→chaos→alch→divine
    log_edge: float                 # Σ ln(vwap)
    log_cost_edge: float = 0.0      # Σ ln(vwap·(1−half_spread))  — used for ranking candidates

    @property
    def theoretical_edge(self) -> float:
        return math.exp(self.log_edge) - 1.0

    @property
    def key(self) -> str:
        return ">".join(self.nodes + (self.nodes[0],))

    @property
    def legs(self) -> list[tuple[str, str]]:
        n = self.nodes
        return [(n[i], n[(i + 1) % len(n)]) for i in range(len(n))]


def canonical(nodes: tuple[str, ...], anchors: list[str]) -> tuple[str, ...]:
    """Rotate so the cycle starts at its highest-priority anchor (direction is preserved)."""
    pri = {a: i for i, a in enumerate(anchors)}
    best = min(range(len(nodes)), key=lambda i: (pri.get(nodes[i], len(pri)), i))
    return nodes[best:] + nodes[:best]


def find_cycles(
    g: RateGraph,
    anchors: list[str],
    max_len: int = 4,
    min_len: int = 3,
    min_edge: float = 0.0,
    limit: int = 20_000,
) -> list[Cycle]:
    threshold = math.log1p(min_edge)
    found: dict[tuple[str, ...], Cycle] = {}
    anchors_present = [a for a in anchors if a in g.adj]

    for start in anchors_present:
        path = [start]
        on_path = {start}

        def dfs(node: str, logsum: float, costsum: float) -> None:
            depth = len(path)
            for nxt in g.adj.get(node, ()):
                e = g.edges[(node, nxt)]
                ls = logsum + math.log(e.vwap)
                cs = costsum + math.log(e.vwap * (1.0 - e.half_spread))
                if nxt == start:
                    if depth >= min_len and ls > threshold:
                        cyc = canonical(tuple(path), anchors)
                        if cyc not in found:
                            found[cyc] = Cycle(cyc, ls, cs)
                    continue
                if nxt in on_path or depth >= max_len:
                    continue
                path.append(nxt)
                on_path.add(nxt)
                dfs(nxt, ls, cs)
                path.pop()
                on_path.discard(nxt)

        dfs(start, 0.0, 0.0)

    cycles = sorted(found.values(), key=lambda c: c.log_cost_edge, reverse=True)
    return cycles[:limit]
