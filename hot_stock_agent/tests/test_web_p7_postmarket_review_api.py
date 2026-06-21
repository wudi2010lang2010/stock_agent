from fastapi.testclient import TestClient

from hot_stock_agent.storage.db_initializer import DBInitializer
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.web.backend.app import app


def _client(tmp_path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()
    app.state.sqlite_store = SQLiteStore(str(sqlite_path))
    app.state.duck_store = DuckDBStore(str(duckdb_path))
    return TestClient(app)


def test_get_postmarket_review_missing(tmp_path):
    client = _client(tmp_path)

    resp = client.get("/api/v1/postmarket-review?trade_date=20260526")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "missing"
    assert body["review"] is None


def test_generate_postmarket_review(tmp_path):
    client = _client(tmp_path)

    resp = client.post(
        "/api/v1/postmarket-review/generate",
        json={"trade_date": "20260526", "force": True},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in ("success", "partial")
    assert body["created"] is True
    assert body["review"]["trade_date"] == "20260526"
    assert "summary" in body["review"]
    assert "discipline" in body["review"]
    assert "next_day_focus" in body["review"]
    assert "盘后复盘" in body["review"]["review_markdown"]


def test_postmarket_review_rejects_invalid_trade_date(tmp_path):
    client = _client(tmp_path)

    get_resp = client.get("/api/v1/postmarket-review?trade_date=2026-05-26")
    post_resp = client.post(
        "/api/v1/postmarket-review/generate",
        json={"trade_date": "2026-05-26", "force": True},
    )

    assert get_resp.status_code == 400
    assert post_resp.status_code == 400
