import os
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


def _seed_position(client):
    store = client.app.state.sqlite_store
    with store.get_conn() as conn:
        conn.execute("""
            INSERT INTO positions (
                position_id, code, name, quantity, available_quantity,
                cost_price, current_price, status, opened_at, source_snapshot_id
            ) VALUES (
                'pos_api_p5', '600001.SH', 'API测试股', 1000, 1000,
                10.0, 10.5, 'open', '2026-05-20 09:35:00', 'snap_api_p5'
            )
        """)


def test_sell_api_closes_position(client):
    _seed_position(client)
    resp = client.post("/api/v1/trading/positions/pos_api_p5/sell", json={
        "price": 11.0,
        "quantity": 1000,
        "trade_time": "2026-05-22 10:30:00",
        "reason": "达到止盈目标",
        "discipline_tag": "take_profit",
        "notes": "按计划离场",
    })

    assert resp.status_code == 200
    data = resp.json()
    assert data["position_status"] == "closed"
    assert data["realized_pnl"] == 1000.0


def test_sell_api_rejects_oversell(client):
    _seed_position(client)
    resp = client.post("/api/v1/trading/positions/pos_api_p5/sell", json={
        "price": 11.0,
        "quantity": 1100,
        "trade_time": "2026-05-22 10:30:00",
        "reason": "超量测试",
        "discipline_tag": "manual_other",
    })

    assert resp.status_code == 400
    assert "超过可用数量" in resp.text
