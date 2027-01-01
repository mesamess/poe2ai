"""Source adapters against recorded-shape payloads (synthetic numbers) and HTTP resilience."""
import json

import httpx
import pytest

from arbitrage.http import HttpClient, SourceError
from arbitrage.sources.poe2db import parse_candles, parse_pair_rows
from arbitrage.sources.poe2scout import Poe2ScoutSource
from arbitrage.timeutil import parse_ts


def _scout_pair(a, b, va, vb, vol, sid=1):
    side = lambda v: {"ValueTraded": "1.0", "RelativePrice": 1, "StockValue": 5, "VolumeTraded": v, "HighestStock": 7}
    cur = lambda i: {"ApiId": i, "Text": i.title(), "CategoryApiId": "currency", "IconUrl": None}
    return {"CurrencyExchangeSnapshotId": sid, "Volume": vol, "CurrencyOne": cur(a), "CurrencyTwo": cur(b),
            "CurrencyOneData": side(va), "CurrencyTwoData": side(vb)}


def make_transport(routes: dict[str, object], calls: list[str]):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        for suffix, resp in routes.items():
            if request.url.path.endswith(suffix):
                if callable(resp):
                    return resp(request)
                return httpx.Response(200, text=json.dumps(resp))
        return httpx.Response(404, text="nope")
    return httpx.MockTransport(handler)


async def test_scout_snapshot_parsing_and_string_numbers(tmp_path):
    calls: list[str] = []
    routes = {
        "/ExchangeSnapshot": {"Epoch": "1798804800", "Volume": "10.5", "MarketCap": 3},
        "/SnapshotPairs": [_scout_pair("divine", "exalted", "100", 34_000, "999.5"),
                           _scout_pair("chaos", "exalted", 10, 0, 0)],
    }
    http = HttpClient(tmp_path, "test", transport=make_transport(routes, calls), max_retries=0)
    src = Poe2ScoutSource(http, "https://api.example", "poe2", {})
    snap = await src.exchange_snapshot("My League")
    assert snap.epoch == 1798804800
    assert len(snap.pairs) == 2 and snap.pairs[0].rate("divine", "exalted") == pytest.approx(340)
    assert snap.pairs[0].value_traded_ex == pytest.approx(999.5)
    assert not snap.pairs[1].has_volume
    assert "My%20League" in calls[0] or "My League" in calls[0]
    await http.aclose()


async def test_scout_never_mixes_snapshot_ids(tmp_path):
    routes = {
        "/ExchangeSnapshot": {"Epoch": 1},
        "/SnapshotPairs": [_scout_pair("divine", "exalted", 1, 300, 1, sid=5), _scout_pair("chaos", "exalted", 1, 20, 1, sid=6)],
    }
    http = HttpClient(tmp_path, "test", transport=make_transport(routes, []), max_retries=0)
    snap = await Poe2ScoutSource(http, "https://x", "poe2", {}).exchange_snapshot("L")
    assert [p.a for p in snap.pairs] == ["chaos"]
    await http.aclose()


async def test_http_retries_then_serves_stale_cache(tmp_path):
    calls: list[str] = []
    state = {"fail": False}

    def flaky(req):
        if state["fail"]:
            return httpx.Response(503)
        return httpx.Response(200, text='{"ok": 1}')

    http = HttpClient(tmp_path, "t", transport=make_transport({"/x": flaky}, calls), max_retries=2, backoff_base=0.001)
    r1 = await http.get("https://h/x", ttl=0)
    assert r1.json() == {"ok": 1} and not r1.from_cache
    state["fail"] = True
    r2 = await http.get("https://h/x", ttl=0)
    assert r2.stale and r2.json() == {"ok": 1}
    assert len(calls) == 1 + 3       # initial + 3 attempts on failure
    await http.aclose()


async def test_http_ttl_cache_and_hard_errors(tmp_path):
    calls: list[str] = []
    http = HttpClient(tmp_path, "t", transport=make_transport({"/y": {"v": 2}}, calls), max_retries=0)
    await http.get("https://h/y", ttl=60)
    r = await http.get("https://h/y", ttl=60)
    assert r.from_cache and len(calls) == 1
    with pytest.raises(SourceError):
        await http.get("https://h/missing")
    await http.aclose()


POE2DB_ROW = ('<tr><td><a href="Economy_annul">Orb</a></td><td>1 <a href="Economy_divine"><img/></a> '
              '<i class="fa-solid fa-left-right text-muted"></i> 2.25 <a href="Economy_annul"><img/></a></td>'
              '<td><svg></svg> <span>+3%</span></td><td><div class="text-end">1,534,267 <img/></div></td></tr>')


def test_poe2db_row_parsing_and_dedup():
    rows = parse_pair_rows(POE2DB_ROW + POE2DB_ROW)
    assert len(rows) == 1
    r = rows[0]
    assert (r.left, r.left_qty, r.right, r.right_qty, r.volume_24h) == ("divine", 1, "annul", 2.25, 1_534_267)
    assert r.rate("divine", "annul") == pytest.approx(2.25)
    assert r.rate("annul", "divine") == pytest.approx(1 / 2.25)


def test_poe2db_candles():
    page = 'const data0 = splitData([["2027-01-01",2.24,2.24,2.19,2.35]]); title: {\n text: "A &lt;-&gt; B",'
    title, candles = parse_candles(page)
    assert title == "A <-> B" and len(candles) == 1
    assert candles[0].range_frac == pytest.approx(0.16 / 2.27)


def test_parse_ts_handles_7_fraction_digits():
    assert parse_ts("2027-01-01T10:00:30.2926480Z").microsecond == 292648
    assert parse_ts("2027-01-01T00:00:00Z").tzinfo is not None
