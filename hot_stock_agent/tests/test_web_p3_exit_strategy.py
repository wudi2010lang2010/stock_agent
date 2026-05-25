"""P-3 离场策略创建测试 — confirm_buy 后自动生成 exit_strategies + 幂等验证。"""
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


def _seed_buy_plan(sqlite_store, duck_store, plan_id="plan_p3_1",
                    snapshot_id="snap_p3_1", trade_date="20260523",
                    run_id="run_p3", code="009999.SZ", name="P3测试"):
    """写入 workflow_run + DuckDB snapshot + buy_plan（planned），供 confirm_buy 测试使用。"""
    with sqlite_store.get_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO workflow_runs (run_id, workflow_type, trade_date, status, finished_at)"
            " VALUES (?, 'premarket', ?, 'success', CURRENT_TIMESTAMP)",
            (run_id, trade_date),
        )
    with duck_store.get_conn(write_mode=True) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO strategy_snapshots (
                snapshot_id, run_id, trade_date, rank, candidate_bucket,
                code, name, layer, total_score, first_score,
                score_details_json, theme, buy_trigger_condition,
                trading_strategy_json, reference_price, reference_price_source, reference_price_time
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (snapshot_id, run_id, trade_date, 1, "core_1_3",
             code, name, "A", 95.0, 80.0,
             '{"reason":"强势"}', "机器人", "放量突破",
             '{}', 10.5, "close_price", trade_date),
        )
    with sqlite_store.get_conn() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO buy_plans (plan_id, run_id, code, name, price,
                reference_price, quantity, status, source, source_snapshot_id,
                planned_at, upgrade_reason)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'planned', 'core_selection', ?, CURRENT_TIMESTAMP, NULL)
            """,
            (plan_id, run_id, code, name, 10.5, 10.5, 1000, snapshot_id),
        )


class TestExitStrategyCreation:
    """confirm_buy 成功后应自动创建 exit_strategies。"""

    def test_confirm_buy_creates_exit_strategy(self, tmp_path, monkeypatch):
        """确认买入后 positions 和 exit_strategies 同时存在。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_buy_plan(sqlite_store, duck_store)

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
            resp = client.post("/api/v1/trading/confirm_buy", json={
                "plan_id": "plan_p3_1",
                "code": "009999.SZ", "name": "P3测试",
                "price": 10.5, "quantity": 1000,
                "trade_time": "2026-05-23 09:31:00",
            })
            assert resp.status_code == 200, resp.text
            data = resp.json()
            assert data["status"] == "success"
            position_id = data["position_id"]

        # 验证 positions 表
        with sqlite_store.get_conn() as conn:
            pos = conn.execute(
                "SELECT position_id, code, status FROM positions WHERE position_id = ?",
                (position_id,)
            ).fetchone()
        assert pos is not None, f"持仓 {position_id} 未创建"
        assert pos["status"] == "open"

        # 验证 exit_strategies 表 — 这步在 P3-1 应该失败（P3-2 实现后通过）
        with sqlite_store.get_conn() as conn:
            es = conn.execute(
                "SELECT strategy_id, position_id, stop_loss_pct, target_profit_pct, "
                "trailing_trigger_pct, trailing_drawdown_pct, trigger_status "
                "FROM exit_strategies WHERE position_id = ?",
                (position_id,)
            ).fetchone()
        assert es is not None, f"离场策略未创建 — confirm_buy 未调用 ensure_exit_strategy_for_position"
        assert es["position_id"] == position_id
        assert es["stop_loss_pct"] == -5.0
        assert es["target_profit_pct"] == 10.0
        assert es["trailing_trigger_pct"] == 5.0
        assert es["trailing_drawdown_pct"] == 1.5
        assert es["trigger_status"] == "none"

    def test_exit_strategy_idempotent_no_duplicate(self, tmp_path, monkeypatch):
        """同一持仓多次补齐不会创建重复 exit_strategies。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_buy_plan(sqlite_store, duck_store, plan_id="plan_p3_1b")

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
            resp = client.post("/api/v1/trading/confirm_buy", json={
                "plan_id": "plan_p3_1b",
                "code": "009999.SZ", "name": "P3测试",
                "price": 10.5, "quantity": 1000,
                "trade_time": "2026-05-23 09:31:00",
            })
            assert resp.status_code == 200, resp.text
            position_id = resp.json()["position_id"]

        # 模拟重复调用 ensure（通过重新导入模块间接测试）
        from hot_stock_agent.services.exit_strategy_service import ensure_exit_strategy_for_position
        with sqlite_store.get_conn() as conn:
            ensure_exit_strategy_for_position(conn, position_id)

        # 验证仍然只有一条
        with sqlite_store.get_conn() as conn:
            rows = conn.execute(
                "SELECT COUNT(*) as cnt FROM exit_strategies WHERE position_id = ?",
                (position_id,)
            ).fetchone()
        assert rows["cnt"] == 1, f"期望 1 条 exit_strategy, 得到 {rows['cnt']} 条"
