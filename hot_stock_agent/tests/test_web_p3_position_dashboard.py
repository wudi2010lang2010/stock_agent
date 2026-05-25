"""P-3 持仓仪表盘&盯盘触发 API 测试。"""
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.exit_strategy_service import ensure_exit_strategy_for_position


def _seed_position(sqlite_store, position_id="pos_dash_1", code="009999.SZ",
                    name="仪表盘测试", cost_price=10.0, quantity=1000):
    with sqlite_store.get_conn() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO positions (
                position_id, code, name, quantity, available_quantity,
                cost_price, current_price, status, opened_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?)
            """,
            (position_id, code, name, quantity, quantity,
             cost_price, cost_price, "2026-05-25 09:30:00"),
        )
        ensure_exit_strategy_for_position(conn, position_id, {
            "stop_loss_pct": -5.0,
            "target_profit_pct": 10.0,
        })
        # 写入一条测试提醒
        conn.execute(
            "INSERT OR IGNORE INTO alerts (alert_id, position_id, code, name, alert_type, severity, "
            "data_status, trigger_price, trigger_time, message, is_read) "
            "VALUES ('alt_dash_1', ?, ?, ?, 'take_profit', 'info', 'normal', 10.5, "
            "'2026-05-25 10:00:00', '测试提醒', 0)",
            (position_id, code, name),
        )


class TestPositionDashboard:
    """GET /api/v1/trading/position-dashboard"""

    def test_dashboard_returns_positions_with_strategies(self, tmp_path, monkeypatch):
        """dashboard 返回持仓 + 离场策略 + 提醒摘要。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_position(sqlite_store)

        monkeypatch.setenv("HSA_SQLITE_PATH", sqlite_path)
        monkeypatch.setenv("HSA_DUCKDB_PATH", duckdb_path)
        monkeypatch.setenv("HSA_PID_FILE", pid_file)
        monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")

        for key in list(sys.modules.keys()):
            if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
                del sys.modules[key]

        from fastapi.testclient import TestClient
        from hot_stock_agent.web.backend.app import app

        with TestClient(app) as client:
            resp = client.get("/api/v1/trading/position-dashboard")

        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["total_count"] >= 1
        pos = next((p for p in data["positions"] if p["position_id"] == "pos_dash_1"), None)
        assert pos is not None, "未找到测试持仓"
        assert pos["stop_loss_pct"] == -5.0
        assert pos["target_profit_pct"] == 10.0
        assert pos["latest_alert_type"] == "take_profit"
        assert pos["unread_alert_count"] >= 1
        assert pos["current_value"] == 10.0 * 1000
        assert pos["return_pct"] == 0.0  # cost=current=10

    def test_dashboard_empty_when_no_positions(self, tmp_path, monkeypatch):
        """无持仓时返回空列表。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        SQLiteStore(sqlite_path)
        DuckDBStore(duckdb_path)

        monkeypatch.setenv("HSA_SQLITE_PATH", sqlite_path)
        monkeypatch.setenv("HSA_DUCKDB_PATH", duckdb_path)
        monkeypatch.setenv("HSA_PID_FILE", pid_file)
        monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")

        for key in list(sys.modules.keys()):
            if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
                del sys.modules[key]

        from fastapi.testclient import TestClient
        from hot_stock_agent.web.backend.app import app

        with TestClient(app) as client:
            resp = client.get("/api/v1/trading/position-dashboard")

        assert resp.status_code == 200
        assert resp.json()["total_count"] == 0


class TestExitStrategyUpdate:
    """POST /api/v1/trading/positions/{position_id}/exit-strategy"""

    def test_update_validates_and_persists(self, tmp_path, monkeypatch):
        """合法参数更新离场策略。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_position(sqlite_store)

        monkeypatch.setenv("HSA_SQLITE_PATH", sqlite_path)
        monkeypatch.setenv("HSA_DUCKDB_PATH", duckdb_path)
        monkeypatch.setenv("HSA_PID_FILE", pid_file)
        monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")

        for key in list(sys.modules.keys()):
            if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
                del sys.modules[key]

        from fastapi.testclient import TestClient
        from hot_stock_agent.web.backend.app import app
        from hot_stock_agent.services.exit_strategy_service import get_exit_strategy

        with TestClient(app) as client:
            resp = client.post("/api/v1/trading/positions/pos_dash_1/exit-strategy", json={
                "stop_loss_pct": -8.0,
                "target_profit_pct": 15.0,
                "trailing_trigger_pct": 6.0,
                "trailing_drawdown_pct": 2.0,
            })

        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "success"

        with sqlite_store.get_conn() as conn:
            es = get_exit_strategy(conn, "pos_dash_1")
        assert es is not None
        assert es["stop_loss_pct"] == -8.0
        assert es["target_profit_pct"] == 15.0
        assert es["trailing_trigger_pct"] == 6.0
        assert es["trailing_drawdown_pct"] == 2.0

    def test_rejects_invalid_stop_loss(self, tmp_path, monkeypatch):
        """stop_loss_pct >= 0 被拒绝。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        DuckDBStore(duckdb_path)
        _seed_position(sqlite_store)

        monkeypatch.setenv("HSA_SQLITE_PATH", sqlite_path)
        monkeypatch.setenv("HSA_DUCKDB_PATH", duckdb_path)
        monkeypatch.setenv("HSA_PID_FILE", pid_file)
        monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")

        for key in list(sys.modules.keys()):
            if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
                del sys.modules[key]

        from fastapi.testclient import TestClient
        from hot_stock_agent.web.backend.app import app

        with TestClient(app) as client:
            resp = client.post("/api/v1/trading/positions/pos_dash_1/exit-strategy", json={
                "stop_loss_pct": 3.0,
            })
        assert resp.status_code == 400

    def test_404_on_nonexistent_position(self, tmp_path, monkeypatch):
        """不存在的 position_id 返回 404。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        SQLiteStore(sqlite_path)
        DuckDBStore(duckdb_path)

        monkeypatch.setenv("HSA_SQLITE_PATH", sqlite_path)
        monkeypatch.setenv("HSA_DUCKDB_PATH", duckdb_path)
        monkeypatch.setenv("HSA_PID_FILE", pid_file)
        monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")

        for key in list(sys.modules.keys()):
            if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
                del sys.modules[key]

        from fastapi.testclient import TestClient
        from hot_stock_agent.web.backend.app import app

        with TestClient(app) as client:
            resp = client.post("/api/v1/trading/positions/nonexistent_pos/exit-strategy", json={
                "target_profit_pct": 10.0,
            })
        assert resp.status_code == 404

    def test_rejects_closed_position(self, tmp_path, monkeypatch):
        """已关闭持仓调用离场策略编辑应返回 400。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        DuckDBStore(duckdb_path)
        _seed_position(sqlite_store)
        # 将持仓状态改为 closed
        with sqlite_store.get_conn() as conn:
            conn.execute(
                "UPDATE positions SET status = 'closed', closed_at = CURRENT_TIMESTAMP WHERE position_id = 'pos_dash_1'"
            )

        monkeypatch.setenv("HSA_SQLITE_PATH", sqlite_path)
        monkeypatch.setenv("HSA_DUCKDB_PATH", duckdb_path)
        monkeypatch.setenv("HSA_PID_FILE", pid_file)
        monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")

        for key in list(sys.modules.keys()):
            if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
                del sys.modules[key]

        from fastapi.testclient import TestClient
        from hot_stock_agent.web.backend.app import app

        with TestClient(app) as client:
            resp = client.post("/api/v1/trading/positions/pos_dash_1/exit-strategy", json={
                "stop_loss_pct": -8.0,
            })
        assert resp.status_code == 400
        assert "已关闭" in resp.text


class TestMonitorRunOnce:
    """POST /api/v1/trading/monitor/run-once"""

    def test_run_once_returns_result_structure(self, tmp_path, monkeypatch):
        """手动触发盯盘返回标准结果结构。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_position(sqlite_store)

        monkeypatch.setenv("HSA_SQLITE_PATH", sqlite_path)
        monkeypatch.setenv("HSA_DUCKDB_PATH", duckdb_path)
        monkeypatch.setenv("HSA_PID_FILE", pid_file)
        # 不设 HSA_DISABLE_MONITOR — 让 lifespan 创建 monitor_service

        for key in list(sys.modules.keys()):
            if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
                del sys.modules[key]

        from fastapi.testclient import TestClient
        from hot_stock_agent.web.backend.app import app

        with TestClient(app) as client:
            resp = client.post("/api/v1/trading/monitor/run-once")

        assert resp.status_code == 200, resp.text
        data = resp.json()
        # 即使行情失败也应返回标准字段
        assert "positions_checked" in data
        assert "alerts_created" in data
        assert "data_status" in data
        assert "errors" in data

    def test_run_once_degraded_on_failure(self, tmp_path, monkeypatch):
        """行情断开时 data_status = degraded。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_position(sqlite_store)

        # 模拟行情失败
        def failing_quotes(codes):
            raise Exception("行情源不可达")

        monkeypatch.setattr(
            "hot_stock_agent.services.position_monitor_service.get_quotes",
            failing_quotes,
        )
        monkeypatch.setenv("HSA_SQLITE_PATH", sqlite_path)
        monkeypatch.setenv("HSA_DUCKDB_PATH", duckdb_path)
        monkeypatch.setenv("HSA_PID_FILE", pid_file)
        # 不设 HSA_DISABLE_MONITOR — 让 lifespan 创建 monitor_service

        for key in list(sys.modules.keys()):
            if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
                del sys.modules[key]

        from fastapi.testclient import TestClient
        from hot_stock_agent.web.backend.app import app

        with TestClient(app) as client:
            resp = client.post("/api/v1/trading/monitor/run-once")

        assert resp.status_code == 200, resp.text
        assert resp.json()["data_status"] == "degraded"
