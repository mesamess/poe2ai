"""Journal trader levels (frontend/src/levels.ts): 100 named levels, Level 1 "Crook" at 0, Level 100 at 100,000 Divine."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

LEVELS = Path(__file__).resolve().parents[1] / "frontend" / "src" / "levels.ts"
RUNNER = """
import { LEVEL_NAMES, LEVEL_THRESHOLDS, levelFor } from %s
const probe = [-50, 0, 0.1, 63, 99999, 100000, 1e7].map(p => { const l = levelFor(p); return [p, l.level, l.progress, l.toNext] })
console.log(JSON.stringify({ names: LEVEL_NAMES, t: LEVEL_THRESHOLDS, probe }))
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js to run the frontend module")
def test_level_ladder():
    out = subprocess.run(["node", "--input-type=module", "-e", RUNNER % json.dumps(LEVELS.as_uri())],
                         capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    names, t = d["names"], d["t"]
    assert len(names) == 100 and len(set(names)) == 100 and names[0] == "Crook"
    assert len(t) == 100 and t[0] == 0 and t[-1] == 100_000
    assert all(b > a for a, b in zip(t, t[1:])), "thresholds must strictly increase"
    probe = {p: (lvl, prog, to) for p, lvl, prog, to in d["probe"]}
    assert probe[-50][:2] == (1, 0)             # a net loss stays at Level 1 with an empty bar
    assert probe[0][0] == 1 and probe[0.1][0] == 2
    assert probe[99999][0] == 99 and probe[100000] == (100, 1, 0) and probe[1e7][0] == 100
    lvl63, prog63, to63 = probe[63]
    assert t[lvl63 - 1] <= 63 < t[lvl63] and 0 < prog63 < 1 and to63 == pytest.approx(t[lvl63] - 63)
