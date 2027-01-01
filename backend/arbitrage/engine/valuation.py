"""Consensus fair value of every currency from all pair markets of one snapshot.

Robust weighted least squares in log space:

    minimise Σ w_ij · ρ(ln p_i − ln p_j − ln r_ij),   with p_anchor = 1

where r_ij is the VWAP (units of j per unit of i  ⇒  p_i / p_j = r_ij), w_ij grows with traded value and
unit count, and ρ is a Huber loss implemented by iterative reweighting so that manipulated / fat-finger
pairs do not drag consensus. Residuals per pair say how cheap or rich each individual pair market is.
"""
from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass

import numpy as np

from ..sources.models import PairObservation


@dataclass
class ConsensusValuation:
    anchor: str
    values: dict[str, float]                   # value of one unit, in anchor units (Exalted)
    n_pairs: dict[str, int]
    volume_ex: dict[str, float]
    dispersion: dict[str, float]               # weighted std of the currency's pair residuals (log)
    residuals: dict[tuple[str, str], float]    # ln(vwap a→b) − ln(p_a/p_b)
    # quote currency -> weighted median residual of "item → quote" legs (log). Positive means items fetch
    # systematically MORE of this quote currency than consensus (the quote currency is "cheap" in item markets).
    quote_bias: dict[str, float] | None = None

    def value(self, cid: str) -> float | None:
        return self.values.get(cid)

    def to(self, cid: str, value_in_anchor: float, target: str) -> float | None:
        t = self.values.get(target)
        return value_in_anchor / t if t else None


def _component(pairs: list[PairObservation], anchor: str) -> set[str]:
    adj: dict[str, set[str]] = defaultdict(set)
    for p in pairs:
        adj[p.a].add(p.b)
        adj[p.b].add(p.a)
    seen, q = {anchor}, deque([anchor])
    while q:
        n = q.popleft()
        for m in adj[n]:
            if m not in seen:
                seen.add(m)
                q.append(m)
    return seen if anchor in adj else set()


def pair_weight(p: PairObservation) -> float:
    units = min(p.vol_a, p.vol_b)
    return math.log1p(max(p.value_traded_ex, 0.0)) * (1.0 - math.exp(-units / 10.0))


def core_fixed_values(pairs: list[PairObservation], anchor: str = "exalted",
                      core: tuple[str, ...] = ("divine", "chaos")) -> dict[str, float]:
    """Value of core currencies taken from their own direct pair with the anchor (the market's headline quote)."""
    fixed = {anchor: 1.0}
    for p in pairs:
        if not p.has_volume:
            continue
        for c in core:
            if {p.a, p.b} == {c, anchor}:
                fixed[c] = p.rate(c, anchor)
    return fixed


def _weighted_median(vals: list[float], weights: list[float]) -> float:
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    half = sum(weights) / 2
    acc = 0.0
    for i in order:
        acc += weights[i]
        if acc >= half:
            return vals[i]
    return vals[order[-1]] if order else 0.0


def quote_biases(usable: list[PairObservation], resid: dict[tuple[str, str], float], weights: list[float],
                 quotes: tuple[str, ...]) -> dict[str, float]:
    out = {}
    for q in quotes:
        vals, ws = [], []
        for p, w in zip(usable, weights):
            if p.b == q and p.a not in quotes:
                vals.append(resid[(p.a, p.b)])
            elif p.a == q and p.b not in quotes:
                vals.append(-resid[(p.a, p.b)])
            else:
                continue
            ws.append(w)
        if len(vals) >= 5:
            out[q] = _weighted_median(vals, ws)
    return out


def consensus_values(
    pairs: list[PairObservation], anchor: str = "exalted", huber_delta: float = 0.1, iterations: int = 4,
    fixed: dict[str, float] | None = None,
) -> ConsensusValuation:
    """``fixed`` pins some currencies' values (in anchor units); all others are solved for."""
    fixed = dict(fixed or {})
    fixed[anchor] = 1.0
    usable = [p for p in pairs if p.has_volume and pair_weight(p) > 0]
    comp = _component(usable, anchor)
    usable = [p for p in usable if p.a in comp and p.b in comp]
    fixed = {c: v for c, v in fixed.items() if c in comp and v > 0}
    logfix = {c: math.log(v) for c, v in fixed.items()}
    nodes = sorted(comp - set(fixed))
    idx = {c: i for i, c in enumerate(nodes)}
    m, n = len(usable), len(nodes)
    if m == 0 or n == 0:
        return ConsensusValuation(anchor, dict(fixed), {}, {}, {}, {})

    A = np.zeros((m, n))
    y = np.empty(m)
    w0 = np.empty(m)
    for k, p in enumerate(usable):
        # ln p_a − ln p_b = ln(vol_b / vol_a)
        y[k] = math.log(p.vol_b / p.vol_a)
        if p.a in idx:
            A[k, idx[p.a]] = 1.0
        else:
            y[k] -= logfix[p.a]
        if p.b in idx:
            A[k, idx[p.b]] = -1.0
        else:
            y[k] += logfix[p.b]
        w0[k] = pair_weight(p)

    w = w0.copy()
    x = np.zeros(n)
    for _ in range(iterations):
        sw = np.sqrt(w)
        x, *_ = np.linalg.lstsq(A * sw[:, None], y * sw, rcond=None)
        r = y - A @ x
        absr = np.abs(r)
        huber = np.where(absr <= huber_delta, 1.0, huber_delta / np.maximum(absr, 1e-12))
        w = w0 * huber

    resid = y - A @ x
    values = dict(fixed)
    values.update({c: float(math.exp(x[i])) for c, i in idx.items()})

    n_pairs: dict[str, int] = defaultdict(int)
    vol: dict[str, float] = defaultdict(float)
    rsum: dict[str, float] = defaultdict(float)
    wsum: dict[str, float] = defaultdict(float)
    residuals: dict[tuple[str, str], float] = {}
    for k, p in enumerate(usable):
        residuals[(p.a, p.b)] = float(resid[k])
        for c in (p.a, p.b):
            n_pairs[c] += 1
            vol[c] += p.value_traded_ex
            rsum[c] += w0[k] * resid[k] ** 2
            wsum[c] += w0[k]
    dispersion = {c: math.sqrt(rsum[c] / wsum[c]) if wsum[c] > 0 else 0.0 for c in n_pairs}
    quotes = tuple(sorted(fixed))
    bias = quote_biases(usable, residuals, list(w0), quotes)
    return ConsensusValuation(anchor, values, dict(n_pairs), dict(vol), dispersion, residuals, bias)
