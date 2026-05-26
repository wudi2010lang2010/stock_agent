import sys

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("HSA_SQLITE_PATH", str(tmp_path / "web_system.db"))
    monkeypatch.setenv("HSA_DUCKDB_PATH", str(tmp_path / "quotes.duckdb"))
    monkeypatch.setenv("HSA_PID_FILE", str(tmp_path / "web_server.pid"))
    monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")
    monkeypatch.setenv("HSA_PORT", "29877")

    for key in list(sys.modules.keys()):
        if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
            del sys.modules[key]

    from hot_stock_agent.web.backend.app import app
    with TestClient(app) as c:
        yield c


def test_daily_dashboard_api_returns_full_shape(client):
    resp = client.get("/api/v1/daily-dashboard?trade_date=20260526")

    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["trade_date"] == "20260526"
    for key in [
        "status_bar",
        "premarket",
        "plans",
        "positions",
        "sells",
        "strategy_memory",
        "discipline",
        "next_actions",
    ]:
        assert key in data


def test_daily_dashboard_api_rejects_bad_trade_date(client):
    resp = client.get("/api/v1/daily-dashboard?trade_date=2026-05-26")

    assert resp.status_code == 400
    assert "YYYYMMDD" in resp.text
