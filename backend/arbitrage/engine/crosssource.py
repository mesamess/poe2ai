"""Cross-source valuation comparison and anomaly / staleness detection.

Reminder: all sources observe the same in-game Currency Exchange. A discrepancy here is evidence about
*data quality or timing*, not a tradable inter-market spread.
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field

from ..sources.models import Valuation
from ..sources.poe2db import Poe2dbPair


@dataclass
class CrossSourceRow:
    currency_id: str
    values_div: dict[str, float]
    median_div: float
    max_discrepancy_pct: float
    cheapest_source: str
    richest_source: str
    flags: list[str] = field(default_factory=list)


def poe2db_valuations(pairs: list[Poe2dbPair], consensus_ex: dict[str, float], ex_per_div: float,
                      fetched_at: float) -> list[Valuation]:
    """Convert poe2db main-pair ratios to valuations using the consensus value of the counterpart."""
    out = []
    for p in pairs:
        # each row describes one currency (the non-core side) quoted against a core currency
        for subject, other in ((p.right, p.left), (p.left, p.right)):
            if other not in consensus_ex:
                continue
            r = p.rate(subject, other)
            if not r:
                continue
            v_ex = r * consensus_ex[other]
            out.append(Valuation(subject, "poe2db", value_ex=v_ex, value_div=v_ex / ex_per_div,
                                 volume=p.volume_24h, fetched_at=fetched_at, extra={"quoted_vs": other}))
            break
    return out


def compare(valuations: list[Valuation], threshold_pct: float = 15.0, now: float | None = None,
            stale_seconds: float = 3 * 3600) -> list[CrossSourceRow]:
    by_cur: dict[str, dict[str, Valuation]] = {}
    for v in valuations:
        if v.value_div > 0:
            by_cur.setdefault(v.currency_id, {})[v.source] = v
    rows = []
    for cid, srcs in by_cur.items():
        if len(srcs) < 2:
            continue
        vals = {s: v.value_div for s, v in srcs.items()}
        med = statistics.median(vals.values())
        lo_src = min(vals, key=vals.get)
        hi_src = max(vals, key=vals.get)
        disc = (vals[hi_src] / vals[lo_src] - 1) * 100
        flags = []
        if disc > threshold_pct:
            flags.append("discrepancy")
        if disc > 3 * threshold_pct:
            flags.append("suspicious")
        if now is not None:
            for s, v in srcs.items():
                if v.fetched_at and now - v.fetched_at > stale_seconds:
                    flags.append(f"stale:{s}")
        rows.append(CrossSourceRow(cid, vals, med, round(disc, 2), lo_src, hi_src, flags))
    rows.sort(key=lambda r: r.max_discrepancy_pct, reverse=True)
    return rows


def rate_deviation(a: float, b: float) -> float:
    """Symmetric log deviation between two rates."""
    if a <= 0 or b <= 0:
        return math.inf
    return abs(math.log(a / b))
