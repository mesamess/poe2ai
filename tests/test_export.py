"""The static export and the frontend's static mode must agree on URLs and file names."""
import re
from pathlib import Path

from arbitrage.export import FIXED, safe_name

ROOT = Path(__file__).resolve().parents[1]


def test_frontend_static_table_matches_export():
    ts = (ROOT / "frontend/src/staticApi.ts").read_text()
    table = dict(re.findall(r"'(/api/[^']*)': '([^']+\.json)'", ts))
    # the opportunities list is filtered client-side, so the frontend reads it by file name, not URL
    expected = {u: f for u, f in FIXED.items() if f != "opportunities.json"}
    assert table == expected
    assert "staticFile('opportunities.json')" in ts


def test_safe_name_matches_frontend_rule():
    assert safe_name("divine>an-audience-with-the-king>chaos>divine") == "divine_an-audience-with-the-king_chaos_divine"
    assert safe_name("a b/c") == "a_b_c"
