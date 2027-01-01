"""The hosted page prices custom chains in the browser (frontend/src/routeModel.ts). It must give the same
answer as the Python model behind /api/route/check, so this test runs both on one synthetic market."""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from arbitrage.config import AppConfig, DetectionConfig
from arbitrage.engine.graph import build_graph
from arbitrage.engine.simulate import simulate
from arbitrage.engine.valuation import consensus_values, core_fixed_values
from arbitrage.scanner import evaluate_route, route_graph_payload

from .conftest import pair, snapshot

ROOT = Path(__file__).resolve().parents[1]
MODEL_TS = ROOT / "frontend" / "src" / "routeModel.ts"
AGE_MIN = 30.0

RUNNER = """
import { readFileSync } from 'node:fs'
import { parseGraph, checkRoute } from '%s'
const { payload, routes, age, units } = JSON.parse(readFileSync(0, 'utf8'))
const g = parseGraph(payload)
console.log(JSON.stringify(routes.map(r => checkRoute(g, r, units, age))))
"""

ROUTES = [
    ["divine", "exalted", "alch", "divine"],          # the mispricing: profitable
    ["divine", "alch", "exalted", "divine"],          # the same loop backwards: a loss
    ["divine", "chaos", "alch", "divine"],
    ["exalted", "alch", "divine", "exalted"],
    ["chaos", "alch", "divine", "exalted", "chaos"],  # four steps
    ["divine", "chaos", "divine"],                    # two steps
    ["exalted", "thin", "divine", "exalted"],         # thin, jumpy leg (flags, lower confidence)
    ["divine", "nowhere", "divine"],                  # no such pair
    ["divine", "chaos"],                              # not a round trip
]


def market():
    return snapshot([
        pair("divine", "exalted", 1_000, 100_000, 2_000_000, hs_b=40_000),
        pair("chaos", "exalted", 10_000, 100_000, 800_000),
        pair("divine", "chaos", 1_000, 10_000, 600_000),
        pair("alch", "exalted", 100_000, 100_000, 90_000, hs_a=3_000),
        pair("alch", "chaos", 100_000, 10_000, 150_000),
        pair("alch", "divine", 100_000, 1_150, 120_000),
        pair("thin", "exalted", 400, 2_000, 4_000),
        pair("thin", "divine", 400, 21, 3_000),
    ])


def build():
    cfg = AppConfig(detection=DetectionConfig(anchors=["divine", "exalted", "chaos"], min_leg_value_ex=0, min_leg_units=1,
                                              min_epochs_for_high_confidence=1, high_confidence_threshold=40))
    snap = market()
    v = consensus_values(snap.pairs, fixed=core_fixed_values(snap.pairs))
    fees = {"divine": 50.0, "exalted": 2.0, "alch": 1.5, "chaos": 8.0}          # no fee known for "thin"
    g = build_graph(snap, v, cfg.model, cfg.detection, gold_fees=fees)
    stability = {(e.frm, e.to): 0.02 for e in g.edges.values() if "thin" not in (e.frm, e.to)}
    stability[("exalted", "thin")] = stability[("thin", "exalted")] = 0.3          # a rate jump
    seen = {"divine>exalted>alch>divine": 4}
    cats = {"divine": "currency", "exalted": "currency", "chaos": "currency", "alch": "currency", "thin": "ritual"}
    return cfg, g, v, stability, seen, cats


def python_check(cfg, g, v, stability, seen, cats, nodes, units):
    """scanner.check_route for an unlisted route, on this synthetic market."""
    if len(nodes) < 3 or nodes[0] != nodes[-1]:
        return {"ok": False}
    key = ">".join(nodes)
    if any(g.edge(a, b) is None for a, b in zip(nodes, nodes[1:])):
        return {"ok": False, "key": key}
    o = evaluate_route(nodes, g, v.values, v.values["divine"], cfg, AGE_MIN, stability, seen.get(key, 0) + 1, cats,
                       v.quote_bias)
    out = {"ok": True, "key": key, "opportunity": o.to_dict(v.values["divine"])}
    edges = [g.edge(a, b) for a, b in zip(nodes, nodes[1:])]
    r = simulate(edges, float(units), v.values, cfg.model)
    out["at_size"] = {"net_profit_div": r.net_profit_ex / v.values["divine"], "net_roi": r.net_roi, "completed": r.completed,
                      "gold": r.gold, "gold_unknown_legs": r.gold_unknown_legs}
    return out


def same(a, b, path="") -> list[str]:
    """Differences between two JSON-like values (numbers to 1e-9 relative)."""
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None or isinstance(a, str):
        return [] if a == b else [f"{path}: {a!r} != {b!r}"]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return [] if math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9) else [f"{path}: {a} != {b}"]
    if isinstance(a, dict):
        return [d for k in a if k in b for d in same(a[k], b[k], f"{path}.{k}")] + \
               [f"{path}.{k}: missing in TS" for k in a if k not in b]
    if isinstance(a, (list, tuple)):
        if len(a) != len(b):
            return [f"{path}: length {len(a)} != {len(b)}"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in same(x, y, f"{path}[{i}]")]
    return [] if a == b else [f"{path}: {a!r} != {b!r}"]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js to run the browser model")
def test_browser_route_model_matches_python():
    cfg, g, v, stability, seen, cats = build()
    payload = route_graph_payload(g, v.values, v.values["divine"], cfg, stability, seen, cats, v.quote_bias, [], "L", 0)
    units = 37
    proc = subprocess.run(["node", "--input-type=module", "-e", RUNNER % MODEL_TS.as_uri()],
                          input=json.dumps({"payload": payload, "routes": ROUTES, "age": AGE_MIN, "units": units}),
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    ts = json.loads(proc.stdout)
    checked = 0
    for nodes, t in zip(ROUTES, ts):
        p = python_check(cfg, g, v, stability, seen, cats, nodes, units)
        assert t["ok"] == p["ok"], (nodes, t.get("reason"))
        if not p["ok"]:
            continue
        diffs = same(p["opportunity"], t["opportunity"], ">".join(nodes)) + same(p["at_size"], t["at_size"], "at_size")
        assert not diffs, "\n".join(diffs[:20])
        checked += 1
    assert checked == 7
    # the market really exercises the model: a profitable route, a loss, a flagged thin route, gold unknown
    by_key = {t["key"]: t["opportunity"] for t in ts if t["ok"]}
    assert by_key["divine>exalted>alch>divine"]["net_profit_ex"] > 0
    assert by_key["divine>alch>exalted>divine"]["tier"] == "theoretical"
    assert "rate-jump" in by_key["exalted>thin>divine>exalted"]["flags"]
    assert by_key["exalted>thin>divine>exalted"]["gold_unknown_legs"] > 0
