"""Trade journal logic: price logged steps against the market, derive P&L, calibrate the cost model.

Pure functions (no I/O) so they can be unit-tested; the API layer feeds them market state.
"""
from __future__ import annotations

import statistics
from typing import Any

from .config import ModelConfig
from .engine.graph import RateGraph
from .engine.rates import effective_rate


def price_legs(legs: list[dict[str, Any]], graph: RateGraph | None, values_ex: dict[str, float],
               model: ModelConfig, previous: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Attach the market VWAP and the model's effective rate *at the logged size* to each step.

    A step keeps the prices stored when it was first logged, unless its currencies or quantity changed,
    so later market moves don't rewrite what the model expected at the time.
    """
    prev = {(p["idx"], p["give_currency"], p["get_currency"], p.get("give_qty")): p for p in (previous or [])}
    out = []
    for i, leg in enumerate(legs):
        leg = dict(leg)
        old = prev.get((i, leg["give_currency"], leg["get_currency"], leg.get("give_qty")))
        if old and old.get("market_rate") is not None:
            for k in ("market_rate", "model_rate", "model_half_spread", "model_impact"):
                leg[k] = old.get(k)
        elif graph is not None and leg.get("give_qty"):
            e = graph.edge(leg["give_currency"], leg["get_currency"])
            if e is not None:
                size_ex = leg["give_qty"] * values_ex.get(leg["give_currency"], 0.0)
                r_eff, imp = effective_rate(e, size_ex, model)
                leg.update(market_rate=e.vwap, model_rate=r_eff, model_half_spread=e.half_spread, model_impact=imp)
        out.append(leg)
    return out


def leg_done(leg: dict[str, Any]) -> bool:
    return bool(leg.get("give_qty")) and leg.get("get_qty") is not None


def derive(legs: list[dict[str, Any]], values_ex: dict[str, float]) -> dict[str, Any]:
    """Trade totals from its steps. Units are the start currency unless named ``*_ex``."""
    if not legs:
        return {}
    cur = legs[0]["give_currency"]
    amount_in = legs[0].get("give_qty")
    last = legs[-1]
    closed_loop = last["get_currency"] == cur
    amount_out = last.get("get_qty") if closed_loop and leg_done(last) else None
    leftover_ex = 0.0
    leftovers = []
    for a, b in zip(legs, legs[1:]):                 # received in step i but not spent in step i+1
        if leg_done(a) and b.get("give_qty") is not None and a["get_currency"] == b["give_currency"]:
            left = a["get_qty"] - b["give_qty"]
            if abs(left) > 1e-9:
                leftovers.append({"currency": a["get_currency"], "qty": left})
                leftover_ex += left * values_ex.get(a["get_currency"], 0.0)
    rates = [leg.get("model_rate") for leg in legs]
    expected_out = (amount_in * _prod(rates)) if amount_in and closed_loop and all(rates) else None
    for leg in legs:
        leg["actual_rate"] = leg["get_qty"] / leg["give_qty"] if leg_done(leg) else None
        leg["realized_cost"] = (1 - leg["actual_rate"] / leg["market_rate"]) if leg["actual_rate"] and leg.get("market_rate") else None
        leg["model_cost"] = (1 - leg["model_rate"] / leg["market_rate"]) if leg.get("model_rate") and leg.get("market_rate") else None
    return {"currency": cur, "amount_in": amount_in, "amount_out": amount_out, "expected_out": expected_out,
            "leftover_ex": leftover_ex, "leftovers": leftovers, "closed_loop": closed_loop,
            "steps_done": sum(1 for leg in legs if leg_done(leg))}


def gold(legs: list[dict[str, Any]], fees: dict[str, float], basis: str = "per_unit_received") -> dict[str, Any]:
    """Currency Exchange gold fee of a logged trade, from the fee list (charged on what each step received).

    Sets ``leg["gold"]`` (None while the step isn't filled in or the item's fee is unknown)."""
    total, unknown = 0.0, 0
    for leg in legs:
        fee = fees.get(leg["get_currency"])
        if not leg_done(leg):
            leg["gold"] = None
            continue
        if fee is None:
            leg["gold"] = None
            unknown += 1
            continue
        leg["gold"] = fee * leg["get_qty"] if basis == "per_unit_received" else (fee if leg["get_qty"] > 0 else 0.0)
        total += leg["gold"]
    return {"gold": total, "gold_unknown_legs": unknown}


def pnl(trade: dict[str, Any], values_ex: dict[str, float], ex_per_div: float | None) -> dict[str, Any]:
    """Profit figures for a stored trade (works for legacy trades without steps too)."""
    a_in, a_out = trade.get("amount_in"), trade.get("amount_out")
    if a_in is None or a_out is None:
        return {"profit": None, "roi": None, "vs_expected": None, "profit_div": None}
    v = values_ex.get(trade["currency"])
    leftover_units = (trade.get("leftover_ex") or 0.0) / v if v else 0.0
    profit = a_out + leftover_units - a_in
    exp = trade.get("expected_out")
    return {
        "profit": profit,
        "roi": profit / a_in if a_in else None,
        "vs_expected": (a_out + leftover_units) / exp - 1 if exp else None,
        "profit_div": profit * v / ex_per_div if v and ex_per_div else None,
    }


def calibration(trades: list[dict[str, Any]], model: ModelConfig) -> dict[str, Any]:
    """Compare the cost you actually paid per step (vs hourly VWAP) with what the model assumed."""
    real, modeled = [], []
    for t in trades:
        for leg in t.get("legs", []):
            if leg.get("realized_cost") is not None and leg.get("model_cost") is not None:
                real.append(leg["realized_cost"])
                modeled.append(leg["model_cost"])
    if not real:
        return {"n_steps": 0}
    med_real, med_model = statistics.median(real), statistics.median(modeled)
    out = {"n_steps": len(real), "median_realized_cost": med_real, "median_model_cost": med_model,
           "model_error": med_real - med_model}
    if len(real) >= 8:   # enough steps to suggest a new base spread
        out["suggested_base_half_spread"] = max(0.0, round(model.base_half_spread + (med_real - med_model), 4))
    out["verdict"] = ("not enough steps yet" if len(real) < 8 else
                      "model too optimistic" if med_real > med_model + 0.005 else
                      "model too cautious" if med_real < med_model - 0.005 else "model about right")
    return out


def suggest_window(events: list[dict[str, Any]], gap_minutes: float) -> dict[str, Any] | None:
    """The most recent burst of exchange activity not yet linked to a trade: events with gaps < gap_minutes."""
    ev = sorted((e for e in events if e["kind"].startswith("exchange-") and not e.get("trade_id")),
                key=lambda e: e["at"], reverse=True)
    if not ev:
        return None
    burst = [ev[0]]
    for e in ev[1:]:
        if burst[-1]["at"] - e["at"] > gap_minutes * 60:
            break
        burst.append(e)
    return {"started_at": burst[-1]["at"], "finished_at": burst[0]["at"], "n_events": len(burst),
            "n_filled": sum(1 for e in burst if e["kind"] == "exchange-filled"),
            "n_posted": sum(1 for e in burst if e["kind"] == "exchange-posted")}


def _prod(xs: list[Any]) -> float:
    p = 1.0
    for x in xs:
        p *= x
    return p


