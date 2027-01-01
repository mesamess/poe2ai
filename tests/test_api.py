"""API smoke tests against a temporary database (no network: the scanner is not started)."""
from fastapi.testclient import TestClient

from arbitrage.config import AppConfig
from arbitrage.context import build_context
from arbitrage.api.app import create_app


def make_client(tmp_path):
    cfg = AppConfig(database_url=f"sqlite:///{tmp_path / 't.db'}", cache_dir=str(tmp_path / "cache"), log_file=None)
    return TestClient(create_app(build_context(cfg), start_scanner=False))


def test_status_without_data_and_503s(tmp_path):
    with make_client(tmp_path) as c:
        s = c.get("/api/status").json()
        assert s["limitations"] and "snapshot" not in s
        assert c.get("/api/opportunities").status_code == 503
        assert c.get("/api/market/currencies").status_code == 503


def test_trades_and_watchlist_crud(tmp_path):
    with make_client(tmp_path) as c:
        tid = c.post("/api/trades", json={"currency": "divine", "amount_in": 10, "amount_out": 11, "expected_out": 11.5}).json()["id"]
        t = c.get("/api/trades").json()
        assert t["summary"]["n"] == 1 and t["summary"]["win_rate"] == 1.0
        assert abs(t["items"][0]["slippage_vs_expected"] - (11 / 11.5 - 1)) < 1e-9
        c.delete(f"/api/trades/{tid}")
        assert c.get("/api/trades").json()["summary"]["n"] == 0
        c.post("/api/watchlist", json={"currency_id": "divine", "note": "x"})
        assert [w["currency_id"] for w in c.get("/api/watchlist").json()["items"]] == ["divine"]
        c.delete("/api/watchlist/divine")
        assert c.get("/api/watchlist").json()["items"] == []
        assert c.get("/api/config").json()["league"] == "auto"


def test_route_check_needs_data_and_a_round_trip(tmp_path):
    with make_client(tmp_path) as c:
        r = c.get("/api/route/check", params={"route": "divine>chaos>divine"}).json()
        assert r["ok"] is False and "scan" in r["reason"]
        assert c.get("/api/route/check", params={"route": "divine>chaos>divine", "units": 0}).status_code == 422


def test_journal_market_needs_data(tmp_path):
    with make_client(tmp_path) as c:
        assert c.get("/api/journal/market").status_code == 503


def test_journal_export_matches_browser_backup_format(tmp_path):
    with make_client(tmp_path) as c:
        c.post("/api/trades", json={"status": "closed", "legs": [
            {"give_currency": "divine", "get_currency": "chaos", "give_qty": 10, "get_qty": 200},
            {"give_currency": "chaos", "get_currency": "divine", "give_qty": 200, "get_qty": 11}]})
        d = c.get("/api/trades/export").json()
        assert d["format"] == "poe2ai-journal" and d["version"] == 1 and d["next_id"] == 2
        t = d["trades"][0]
        assert t["status"] == "closed" and t["amount_in"] == 10 and t["amount_out"] == 11
        assert [(l["give_currency"], l["get_qty"]) for l in t["legs"]] == [("divine", 200), ("chaos", 11)]
        assert isinstance(t["created_at"], float)


def test_pause_excludes_paused_time(tmp_path, monkeypatch):
    import arbitrage.api.app as appmod
    clock = [1_000_000.0]
    monkeypatch.setattr(appmod.time, "time", lambda: clock[0])
    legs = [{"give_currency": "divine", "get_currency": "chaos", "give_qty": 10, "get_qty": 200},
            {"give_currency": "chaos", "get_currency": "divine", "give_qty": None, "get_qty": None}]
    with make_client(tmp_path) as c:
        tid = c.post("/api/trades", json={"status": "open", "legs": legs}).json()["id"]
        clock[0] += 600                                    # 10 min working
        assert c.post(f"/api/trades/{tid}/pause", params={"paused": True}).json()["paused"] is True
        clock[0] += 3600                                   # 1 h paused
        assert c.post(f"/api/trades/{tid}/pause", params={"paused": False}).json()["paused"] is False
        clock[0] += 300                                    # 5 min more
        c.post(f"/api/trades/{tid}/pause", params={"paused": True})
        clock[0] += 900                                    # paused again, then finished while paused
        legs[1].update(give_qty=200, get_qty=11)
        t = c.put(f"/api/trades/{tid}", json={"status": "closed", "legs": legs}).json()
        assert t["paused"] is False and abs(t["duration_minutes"] - 15) < 1e-6
        assert c.post(f"/api/trades/{tid}/pause", params={"paused": True}).status_code == 422
