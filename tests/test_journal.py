"""Trade journal: game-log parsing, step P&L, model calibration, open→closed trades via the API."""
import time

import pytest
from fastapi.testclient import TestClient

from arbitrage import journal
from arbitrage.api.app import create_app
from arbitrage.config import AppConfig, GameLogConfig, ModelConfig
from arbitrage.context import build_context
from arbitrage.gamelog import GameLogWatcher, parse_line

NPCS = {"Ange"}
PFX = "2027/01/01 15:38:59 6737025 3ef23181 [INFO Client 316] "


@pytest.mark.parametrize("rest,kind", [
    ("Ange: Alright, your order is registered.", "exchange-posted"),
    ("Ange: Sold it!", "exchange-filled"),
    ("Ange: Come check out what came in for you!", "exchange-filled"),
    ("Ange: Something new she says", "exchange-other"),
    (": Trade accepted.", "trade-accepted"),
    (": Trade cancelled.", "trade-cancelled"),
])
def test_parse_exchange_lines(rest, kind):
    e = parse_line(PFX + rest, NPCS)
    assert e is not None and e.kind == kind
    assert e.at == time.mktime((2027, 1, 1, 15, 38, 59, 0, 0, -1))


@pytest.mark.parametrize("rest", [
    "#SomePlayer: Sold it!",              # global chat, even with an exchange phrase
    "$Trader: WTB divine",                # trade chat
    "@From Someone: hi",                  # whisper
    "%Party: go",
    "<GUILD> Player: hello",
    "RandomPlayer: hello there",          # local chat from a non-exchange speaker
    "[VULKAN] Supported device extension: VK_EXT",
])
def test_chat_is_never_kept(rest):
    assert parse_line(PFX + rest, NPCS) is None


def test_watcher_tails_incrementally_and_dedups(tmp_path):
    ctx = build_context(AppConfig(database_url=f"sqlite:///{tmp_path / 't.db'}", cache_dir=str(tmp_path / "c"), log_file=None))
    logf = tmp_path / "Client.txt"
    logf.write_text(PFX + "Ange: Sold it!\n" + PFX + "#chat: secret\n" + PFX + "Ange: I'll post")   # last line incomplete
    w = GameLogWatcher(GameLogConfig(path=str(logf)), ctx.repo)
    assert w.poll_once() == 1
    with logf.open("a") as f:
        f.write(" it right away.\n")
    assert w.poll_once() == 1
    assert w.poll_once() == 0
    kinds = sorted(e["kind"] for e in ctx.repo.game_events())
    assert kinds == ["exchange-filled", "exchange-posted"]
    assert all("secret" not in e["text"] for e in ctx.repo.game_events())


def _legs():
    return [
        {"idx": 0, "give_currency": "divine", "give_qty": 10, "get_currency": "chaos", "get_qty": 200,
         "market_rate": 21.0, "model_rate": 20.5},
        {"idx": 1, "give_currency": "chaos", "give_qty": 190, "get_currency": "divine", "get_qty": 10.6,
         "market_rate": 0.0575, "model_rate": 0.056},
    ]


def test_derive_and_pnl_with_leftover():
    values = {"divine": 300.0, "chaos": 15.0}
    legs = _legs()
    d = journal.derive(legs, values)
    assert d["amount_in"] == 10 and d["amount_out"] == 10.6 and d["currency"] == "divine"
    assert d["leftovers"] == [{"currency": "chaos", "qty": 10}] and d["leftover_ex"] == 150.0
    assert d["expected_out"] == pytest.approx(10 * 20.5 * 0.056)
    assert legs[0]["actual_rate"] == 20 and legs[0]["realized_cost"] == pytest.approx(1 - 20 / 21)
    t = {"currency": "divine", **d}
    p = journal.pnl(t, values, ex_per_div=300.0)
    assert p["profit"] == pytest.approx(10.6 + 0.5 - 10)        # 10 chaos left ≈ 0.5 div
    assert p["profit_div"] == pytest.approx(p["profit"])
    assert p["vs_expected"] == pytest.approx(11.1 / (10 * 20.5 * 0.056) - 1)


def test_open_trade_has_no_profit_yet():
    legs = _legs()
    legs[1]["get_qty"] = None
    d = journal.derive(legs, {})
    assert d["amount_out"] is None and d["steps_done"] == 1
    assert journal.pnl({"currency": "divine", **d}, {}, None)["profit"] is None


def test_calibration_suggests_spread_only_with_enough_steps():
    m = ModelConfig()
    few = [{"legs": [{"realized_cost": 0.05, "model_cost": 0.02}] * 3}]
    assert journal.calibration(few, m)["verdict"] == "not enough steps yet"
    many = [{"legs": [{"realized_cost": 0.05, "model_cost": 0.02}] * 8}]
    c = journal.calibration(many, m)
    assert c["verdict"] == "model too optimistic"
    assert c["suggested_base_half_spread"] == pytest.approx(m.base_half_spread + 0.03)


def test_suggest_window_picks_latest_unlinked_burst():
    ev = [{"at": t, "kind": k, "trade_id": None} for t, k in
          [(1000, "exchange-posted"), (1300, "exchange-filled"),            # old burst
           (10000, "exchange-posted"), (10500, "exchange-posted"), (11000, "exchange-filled"),
           (11100, "trade-accepted")]]
    w = journal.suggest_window(ev, gap_minutes=20)
    assert w == {"started_at": 10000, "finished_at": 11000, "n_events": 3, "n_filled": 1, "n_posted": 2}


def test_api_open_then_close_trade(tmp_path):
    cfg = AppConfig(database_url=f"sqlite:///{tmp_path / 't.db'}", cache_dir=str(tmp_path / "c"), log_file=None)
    with TestClient(create_app(build_context(cfg), start_scanner=False)) as c:
        legs = [{"give_currency": "divine", "give_qty": 10, "get_currency": "chaos", "get_qty": 200},
                {"give_currency": "chaos", "get_currency": "divine"}]
        r = c.post("/api/trades", json={"status": "closed", "legs": legs})
        assert r.status_code == 422                                  # unfinished steps can't be closed
        bad = [legs[0], {"give_currency": "exalted", "get_currency": "divine"}]
        assert c.post("/api/trades", json={"status": "open", "legs": bad}).status_code == 422
        t = c.post("/api/trades", json={"status": "open", "legs": legs, "started_at": time.time() - 600}).json()
        assert t["status"] == "open" and t["profit"] is None
        s = c.get("/api/trades").json()["summary"]
        assert s["open"] == 1 and s["n"] == 0
        legs[1].update(give_qty=200, get_qty=11)
        t = c.put(f"/api/trades/{t['id']}", json={"status": "closed", "legs": legs}).json()
        assert t["status"] == "closed" and t["profit"] == pytest.approx(1.0) and t["duration_minutes"] == pytest.approx(10, abs=0.5)
        assert [leg["actual_rate"] for leg in t["legs"]] == [20, 0.055]
        s = c.get("/api/trades").json()["summary"]
        assert s["n"] == 1 and s["open"] == 0 and s["win_rate"] == 1.0
        assert c.get("/api/game/status").json()["running"] is False


def test_repo_stores_mixed_priced_and_unpriced_steps(tmp_path):
    ctx = build_context(AppConfig(database_url=f"sqlite:///{tmp_path / 't.db'}", cache_dir=str(tmp_path / "c"), log_file=None))
    legs = [{"give_currency": "divine", "give_qty": 1, "get_currency": "chaos", "get_qty": 20, "market_rate": 21.0, "model_rate": 20.5},
            {"give_currency": "chaos", "give_qty": None, "get_currency": "divine", "get_qty": None}]
    tid = ctx.repo.add_trade(legs=legs, currency="divine", amount_in=1, status="open")
    got = ctx.repo.trades(tid)[0]["legs"]
    assert [leg["market_rate"] for leg in got] == [21.0, None] and [leg["idx"] for leg in got] == [0, 1]


def test_api_draft_is_unvalidated_and_excluded_until_saved(tmp_path):
    cfg = AppConfig(database_url=f"sqlite:///{tmp_path / 't.db'}", cache_dir=str(tmp_path / "c"), log_file=None)
    with TestClient(create_app(build_context(cfg), start_scanner=False)) as c:
        half = [{"give_currency": "divine", "give_qty": 10, "get_currency": "chaos", "get_qty": 200},
                {"give_currency": "", "get_currency": ""}]                 # mid-edit: chain not filled in yet
        d = c.post("/api/trades", json={"status": "draft", "legs": half}).json()
        assert d["status"] == "draft" and d["started_at"] is None
        s = c.get("/api/trades").json()["summary"]
        assert s["drafts"] == 1 and s["open"] == 0 and s["n"] == 0 and s["gold_spent"] == 0
        done = [half[0], {"give_currency": "chaos", "give_qty": 200, "get_currency": "divine", "get_qty": 11}]
        t = c.put(f"/api/trades/{d['id']}", json={"status": "open", "legs": done}).json()
        assert t["status"] == "open" and t["started_at"] is not None       # becomes a real trade, start time set now
        s = c.get("/api/trades").json()["summary"]
        assert s["drafts"] == 0 and s["open"] == 1
