"""P-2 交易闭环集成测试 — buy_plan 创建/去重/confirm_buy 追溯字段 + 无效 plan 拒绝。"""
import os
import sys
import json
import time

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.storage.db_initializer import DBInitializer


def _seed_snapshot(sqlite_store, duck_store, snapshot_id="snap_p2t_1",
                   trade_date="20260523", run_id="run_p2t",
                   code="009999.SZ", name="交易测试", bucket="core_1_3",
                   reference_price=10.5):
    """写入一条完整的策略快照 + workflow_run + DuckDB snapshot，供确认成交测试复用。"""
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
            (snapshot_id, run_id, trade_date, 1, bucket,
             code, name, "A", 95.0, 80.0,
             '{"reason":"强势"}', "机器人,算力", "放量突破",
             '{"buy_timing":"回踩承接","take_profit_strategy":["冲高分批"],"stop_loss_strategy":["跌破5日线"],"invalid_conditions":["低开低走"]}',
             reference_price, "close_price", trade_date),
        )


class TestTradingConfirmAPI:
    def test_create_buy_plan_sets_run_id(self, tmp_path, monkeypatch):
        """创建计划时反查 snapshot.run_id 并写入 buy_plans.run_id。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_snapshot(sqlite_store, duck_store)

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
            resp = client.post("/api/v1/trading/plans", json={
                "code": "009999.SZ", "name": "交易测试",
                "price": 10.5, "quantity": 1000,
                "source": "core_selection",
                "source_snapshot_id": "snap_p2t_1",
            })
            assert resp.status_code == 200, resp.text
            plan_id = resp.json()["plan_id"]

        with sqlite_store.get_conn() as conn:
            row = conn.execute("SELECT run_id FROM buy_plans WHERE plan_id = ?", (plan_id,)).fetchone()
        assert row is not None
        assert row["run_id"] == "run_p2t", f"期望 run_id=run_p2t, 得到 {row['run_id']}"

    def test_create_buy_plan_duplicate_source_snapshot_rejected(self, tmp_path, monkeypatch):
        """同一 source_snapshot_id 创建第二个计划应返回 409。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_snapshot(sqlite_store, duck_store)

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
            # 首次创建应成功
            resp1 = client.post("/api/v1/trading/plans", json={
                "code": "009999.SZ", "name": "交易测试",
                "price": 10.5, "quantity": 1000,
                "source": "core_selection",
                "source_snapshot_id": "snap_p2t_1",
            })
            assert resp1.status_code == 200, resp1.text

            # 再次创建同一 source_snapshot_id 应 409
            resp2 = client.post("/api/v1/trading/plans", json={
                "code": "009999.SZ", "name": "交易测试",
                "price": 10.5, "quantity": 1000,
                "source": "core_selection",
                "source_snapshot_id": "snap_p2t_1",
            })
            assert resp2.status_code == 409, f"期望 409, 得到 {resp2.status_code}: {resp2.text}"
            assert "重复创建" in resp2.json()["detail"]

    def test_confirm_buy_with_valid_plan_traces_fields(self, tmp_path, monkeypatch):
        """确认成交后 trades.plan_id / positions.source_fields 正确写入。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_snapshot(sqlite_store, duck_store, bucket="backup_4_10")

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
            # 先创建计划
            plan_resp = client.post("/api/v1/trading/plans", json={
                "code": "009999.SZ", "name": "交易测试",
                "price": 10.5, "quantity": 1000,
                "source": "upgrade_backup",
                "source_snapshot_id": "snap_p2t_1",
                "upgrade_reason": "测试提升——技术面确认突破，量价配合良好。",
            })
            assert plan_resp.status_code == 200, plan_resp.text
            plan_id = plan_resp.json()["plan_id"]

            # 确认成交
            confirm_resp = client.post("/api/v1/trading/confirm_buy", json={
                "plan_id": plan_id,
                "code": "009999.SZ", "name": "交易测试",
                "price": 10.8, "quantity": 1000,
                "trade_time": "2026-05-23 09:31:00",
            })
            assert confirm_resp.status_code == 200, confirm_resp.text
            data = confirm_resp.json()
            assert data["status"] == "success"
            position_id = data["position_id"]
            trade_id = data["trade_id"]

        # 验证 trades 表有 plan_id
        with sqlite_store.get_conn() as conn:
            trade = conn.execute(
                "SELECT plan_id, position_id, code FROM trades WHERE trade_id = ?", (trade_id,)
            ).fetchone()
        assert trade is not None, "成交记录不存在"
        assert trade["plan_id"] == plan_id, f"trades.plan_id 期望 {plan_id}, 得到 {trade['plan_id']}"

        # 验证 positions 表有 source 追溯字段
        with sqlite_store.get_conn() as conn:
            pos = conn.execute(
                "SELECT source_snapshot_id, candidate_bucket, upgrade_reason FROM positions WHERE position_id = ?",
                (position_id,)
            ).fetchone()
        assert pos is not None, "持仓记录不存在"
        assert pos["source_snapshot_id"] == "snap_p2t_1", f"source_snapshot_id 未正确继承: {pos['source_snapshot_id']}"
        assert pos["candidate_bucket"] == "backup_4_10", f"candidate_bucket 未正确继承: {pos['candidate_bucket']}"
        assert pos["upgrade_reason"] is not None, "upgrade_reason 未继承"
        assert "测试提升" in pos["upgrade_reason"]

        # 验证 buy_plans 状态已变为 confirmed
        with sqlite_store.get_conn() as conn:
            plan = conn.execute(
                "SELECT status FROM buy_plans WHERE plan_id = ?", (plan_id,)
            ).fetchone()
        assert plan["status"] == "confirmed"

    # ── P2 来源约束：watch_11_20 拒绝 ──────────────────────────────────
    def test_watch_11_20_cannot_create_plan(self, tmp_path, monkeypatch):
        """watch_11_20 快照创建买入计划应返回 400。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_snapshot(sqlite_store, duck_store, bucket="watch_11_20")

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
            resp = client.post("/api/v1/trading/plans", json={
                "code": "009999.SZ", "name": "交易测试",
                "price": 10.5, "quantity": 1000,
                "source": "upgrade_backup",
                "source_snapshot_id": "snap_p2t_1",
                "upgrade_reason": "测试提升——技术面确认突破，量价配合良好。",
            })
            assert resp.status_code == 400, f"期望 400, 得到 {resp.status_code}: {resp.text}"

    # ── P2 来源约束：无快照拒绝 ────────────────────────────────────────
    def test_core_candidate_requires_snapshot_id(self, tmp_path, monkeypatch):
        """core_candidate 不传 source_snapshot_id 应返回 400。"""
        monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")
        monkeypatch.setenv("HSA_SQLITE_PATH", str(tmp_path / "web_system.db"))
        monkeypatch.setenv("HSA_DUCKDB_PATH", str(tmp_path / "quotes.duckdb"))
        monkeypatch.setenv("HSA_PID_FILE", str(tmp_path / "web_server.pid"))

        for key in list(sys.modules.keys()):
            if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
                del sys.modules[key]

        from fastapi.testclient import TestClient
        from hot_stock_agent.web.backend.app import app

        with TestClient(app) as client:
            resp = client.post("/api/v1/trading/plans", json={
                "code": "009999.SZ", "name": "交易测试",
                "price": 10.5, "quantity": 1000,
                "source": "core_candidate",
            })
            assert resp.status_code == 400, f"期望 400, 得到 {resp.status_code}: {resp.text}"

    def test_upgrade_backup_requires_snapshot_id(self, tmp_path, monkeypatch):
        """upgrade_backup 不传 source_snapshot_id 应返回 400。"""
        monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")
        monkeypatch.setenv("HSA_SQLITE_PATH", str(tmp_path / "web_system.db"))
        monkeypatch.setenv("HSA_DUCKDB_PATH", str(tmp_path / "quotes.duckdb"))
        monkeypatch.setenv("HSA_PID_FILE", str(tmp_path / "web_server.pid"))

        for key in list(sys.modules.keys()):
            if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
                del sys.modules[key]

        from fastapi.testclient import TestClient
        from hot_stock_agent.web.backend.app import app

        with TestClient(app) as client:
            resp = client.post("/api/v1/trading/plans", json={
                "code": "009999.SZ", "name": "交易测试",
                "price": 10.5, "quantity": 1000,
                "source": "upgrade_backup",
                "upgrade_reason": "测试提升——技术面确认突破，量价配合良好。",
            })
            assert resp.status_code == 400, f"期望 400, 得到 {resp.status_code}: {resp.text}"

    # ── P2 来源约束：后端覆盖前端伪装 ──────────────────────────────────
    def test_backup_4_10_frontend_core_disguise_overridden(self, tmp_path, monkeypatch):
        """backup_4_10 快照 + 前端 source=core_candidate → 后端改为 upgrade_backup 写入。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_snapshot(sqlite_store, duck_store, bucket="backup_4_10")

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
            resp = client.post("/api/v1/trading/plans", json={
                "code": "009999.SZ", "name": "交易测试",
                "price": 10.5, "quantity": 1000,
                "source": "core_candidate",
                "source_snapshot_id": "snap_p2t_1",
                "upgrade_reason": "测试提升——技术面确认突破，量价配合良好。",
            })
            assert resp.status_code == 200, resp.text
            plan_id = resp.json()["plan_id"]

        with sqlite_store.get_conn() as conn:
            row = conn.execute("SELECT source FROM buy_plans WHERE plan_id = ?", (plan_id,)).fetchone()
        assert row is not None
        assert row["source"] == "upgrade_backup", f"期望 source=upgrade_backup, 得到 {row['source']}"

    # ── P2 参考价约束：快照参考价为空时拒绝 ──────────────────────────────
    def test_core_1_3_with_null_reference_price_rejected(self, tmp_path, monkeypatch):
        """core_1_3 快照参考价为 NULL → 创建买入计划应返回 400。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_snapshot(sqlite_store, duck_store, reference_price=None)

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
            resp = client.post("/api/v1/trading/plans", json={
                "code": "009999.SZ", "name": "交易测试",
                "price": 99.9, "quantity": 1000,
                "source": "core_selection",
                "source_snapshot_id": "snap_p2t_1",
            })
            assert resp.status_code == 400, f"期望 400, 得到 {resp.status_code}: {resp.text}"
            assert "有效参考价" in resp.json()["detail"]

    def test_confirm_buy_with_nonexistent_plan_rejected(self, tmp_path, monkeypatch):
        """不存在的 plan_id → 404。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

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
                "plan_id": "plan_nonexistent",
                "code": "009999.SZ", "name": "交易测试",
                "price": 10.8, "quantity": 1000,
            })
            assert resp.status_code == 404, f"期望 404, 得到 {resp.status_code}: {resp.text}"

    def test_confirm_buy_with_already_confirmed_plan_rejected(self, tmp_path, monkeypatch):
        """已确认的计划再次确认 → 400。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")
        pid_file = str(tmp_path / "web_server.pid")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_snapshot(sqlite_store, duck_store)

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
            plan_resp = client.post("/api/v1/trading/plans", json={
                "code": "009999.SZ", "name": "交易测试",
                "price": 10.5, "quantity": 1000,
                "source": "core_selection",
                "source_snapshot_id": "snap_p2t_1",
            })
            assert plan_resp.status_code == 200
            plan_id = plan_resp.json()["plan_id"]

            # 第一次确认 → 200
            r1 = client.post("/api/v1/trading/confirm_buy", json={
                "plan_id": plan_id,
                "code": "009999.SZ", "name": "交易测试",
                "price": 10.8, "quantity": 1000,
            })
            assert r1.status_code == 200, r1.text

            # 第二次确认同一计划 → 400
            r2 = client.post("/api/v1/trading/confirm_buy", json={
                "plan_id": plan_id,
                "code": "009999.SZ", "name": "交易测试",
                "price": 10.8, "quantity": 1000,
            })
            assert r2.status_code == 400, f"期望 400, 得到 {r2.status_code}: {r2.text}"
            assert "无法重复确认" in r2.json()["detail"]
