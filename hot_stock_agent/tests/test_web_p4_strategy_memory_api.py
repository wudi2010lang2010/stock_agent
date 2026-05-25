"""API tests for P4 Strategy Memory endpoints."""
import os
import sys
import pytest
from fastapi.testclient import TestClient

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from hot_stock_agent.storage.duckdb_store import DuckDBStore


@pytest.fixture
def client(monkeypatch, tmp_path):
    sqlite_path = str(tmp_path / "web_system.db")
    duckdb_path = str(tmp_path / "quotes.duckdb")
    pid_path = str(tmp_path / "web_server.pid")

    monkeypatch.setenv("HSA_SQLITE_PATH", sqlite_path)
    monkeypatch.setenv("HSA_DUCKDB_PATH", duckdb_path)
    monkeypatch.setenv("HSA_PID_FILE", pid_path)
    monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")
    monkeypatch.setenv("HSA_PORT", "29876")

    # Pre-seed DuckDB with strategy_snapshots for sync tests
    _seed_duckdb(duckdb_path)

    # Evict cached app module so import re-reads HSA_* env vars
    for key in list(sys.modules.keys()):
        if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
            del sys.modules[key]

    from hot_stock_agent.web.backend.app import app

    with TestClient(app) as c:
        yield c


def _seed_duckdb(duckdb_path: str):
    store = DuckDBStore(duckdb_path)
    with store.get_conn(write_mode=True) as conn:
        conn.execute(
            """
            INSERT INTO strategy_snapshots (
                snapshot_id, run_id, trade_date, rank, candidate_bucket,
                code, name, layer, total_score, first_score, theme,
                reference_price, reference_price_source, reference_price_time
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "snap_test_1",
                "run_test",
                "20260520",
                1,
                "core_1_3",
                "600001.SH",
                "测试股A",
                "A",
                85.0,
                80.0,
                "机器人",
                10.0,
                "manual",
                "20260520:09:00:00",
            ),
        )


class TestStrategyMemorySyncApi:
    def test_sync_creates_memory_items(self, client):
        resp = client.post("/api/v1/strategy-memory/sync", json={"trade_date": "20260520"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["items_created"] > 0
        assert data["items_updated"] == 0

    def test_sync_is_idempotent(self, client):
        resp1 = client.post("/api/v1/strategy-memory/sync", json={"trade_date": "20260520"})
        assert resp1.status_code == 200

        resp2 = client.post("/api/v1/strategy-memory/sync", json={"trade_date": "20260520"})
        assert resp2.status_code == 200
        data2 = resp2.json()
        assert data2["items_created"] == 0
        assert data2["items_updated"] >= 1

    def test_dashboard_empty_metrics(self, client):
        resp = client.get("/api/v1/strategy-memory/dashboard?window=1m&horizon=5")
        assert resp.status_code == 200
        data = resp.json()
        assert data["summary"]["sample_count"] == 0

    def test_rejects_bad_window(self, client):
        resp = client.get("/api/v1/strategy-memory/dashboard?window=invalid&horizon=5")
        assert resp.status_code == 400
        assert "window" in resp.text.lower()


class TestMultiDateSync:
    """多日期快照同步测试：验证 trade_date 过滤生效。"""

    @pytest.fixture
    def multi_date_client(self, monkeypatch, tmp_path):
        sqlite_path = str(tmp_path / "web_system_multidate.db")
        duckdb_path = str(tmp_path / "quotes_multidate.duckdb")
        pid_path = str(tmp_path / "web_server_multidate.pid")

        monkeypatch.setenv("HSA_SQLITE_PATH", sqlite_path)
        monkeypatch.setenv("HSA_DUCKDB_PATH", duckdb_path)
        monkeypatch.setenv("HSA_PID_FILE", pid_path)
        monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")
        monkeypatch.setenv("HSA_PORT", "29877")

        # 插入三个不同日期的 snapshot
        store = DuckDBStore(duckdb_path)
        with store.get_conn(write_mode=True) as conn:
            for i, d in enumerate(["20260518", "20260519", "20260520"]):
                conn.execute(
                    """
                    INSERT INTO strategy_snapshots (
                        snapshot_id, run_id, trade_date, rank, candidate_bucket,
                        code, name, layer, total_score, first_score, theme,
                        reference_price, reference_price_source, reference_price_time
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"snap_md_{i}",
                        "run_md",
                        d,
                        i + 1,
                        "core_1_3",
                        "600001.SH",
                        f"多日期股{i}",
                        "A",
                        80.0,
                        75.0,
                        "测试",
                        10.0,
                        "manual",
                        f"{d}:09:00:00",
                    ),
                )

        for key in list(sys.modules.keys()):
            if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
                del sys.modules[key]

        from hot_stock_agent.web.backend.app import app
        with TestClient(app) as c:
            yield c

    def test_sync_filters_by_trade_date(self, multi_date_client):
        """sync(trade_date='20260519') 只同步该日期。"""
        resp = multi_date_client.post("/api/v1/strategy-memory/sync", json={"trade_date": "20260519"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["items_created"] == 1
        assert data["items_updated"] == 0

    def test_sync_all_when_no_trade_date(self, multi_date_client):
        """sync() 不带 trade_date 同步全部。"""
        resp = multi_date_client.post("/api/v1/strategy-memory/sync", json={})
        assert resp.status_code == 200
        data = resp.json()
        assert data["items_created"] == 3
        assert data["items_updated"] == 0

    def test_sync_multi_date_empty_body(self, multi_date_client):
        """sync() 不带 body 也同步全部。"""
        resp = multi_date_client.post("/api/v1/strategy-memory/sync")
        assert resp.status_code == 200
        data = resp.json()
        assert data["items_created"] == 3
