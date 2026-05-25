"""P-2 盘前决策页闭环测试 — PremarketDecisionService + AIReviewService + API."""
import os
import sys
import tempfile
import pytest
from datetime import datetime

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


def _seed_test_data(sqlite_store, duck_store, trade_date="20260523"):
    """写入一份完整的成功盘前运行数据，供测试复用。"""
    with sqlite_store.get_conn() as conn:
        conn.execute(
            "INSERT INTO workflow_runs (run_id, workflow_type, trade_date, status, data_quality, summary, finished_at)"
            " VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
            ("run_1", "premarket", trade_date, "success", "normal", "盘前完成"),
        )
        conn.execute(
            "INSERT INTO reports (report_id, run_id, trade_date, report_type, content_markdown, structured_data_json)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            ("rep_1", "run_1", trade_date, "premarket", "## 盘前报告", '{"market":"ok"}'),
        )

    with duck_store.get_conn(write_mode=True) as conn:
        for rank in range(1, 21):
            bucket = "core_1_3" if rank <= 3 else ("backup_4_10" if rank <= 10 else "watch_11_20")
            conn.execute(
                """
                INSERT INTO strategy_snapshots (
                    snapshot_id, run_id, trade_date, rank, candidate_bucket,
                    code, name, layer, total_score, first_score,
                    score_details_json, theme, buy_trigger_condition,
                    trading_strategy_json, reference_price, reference_price_source,
                    reference_price_time
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"snap_{rank}", "run_1", trade_date, rank, bucket,
                    f"000{rank:03d}.SZ", f"测试{rank}", "A", 100 - rank, 80 - rank,
                    '{"reason":"强势"}', "机器人,算力", "放量突破",
                    '{"buy_timing":"回踩承接","take_profit_strategy":["冲高分批"],"stop_loss_strategy":["跌破5日线"],"invalid_conditions":["低开低走"]}',
                    10.5, "close_price", trade_date,
                ),
            )


class TestPremarketDecisionService:
    def test_decision_groups_latest_success_run(self, tmp_path):
        sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
        duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
        _seed_test_data(sqlite_store, duck_store)

        from hot_stock_agent.services.premarket_decision_service import PremarketDecisionService
        service = PremarketDecisionService(sqlite_store, duck_store)
        data = service.get_decision("20260523")

        assert data["status"] == "success"
        assert data["run"]["run_id"] == "run_1"
        assert len(data["candidates"]["core_1_3"]) == 3
        assert len(data["candidates"]["backup_4_10"]) == 7
        assert len(data["candidates"]["watch_11_20"]) == 10
        assert data["report"]["content_markdown"] == "## 盘前报告"
        assert data["candidates"]["core_1_3"][0]["trading_strategy"]["buy_timing"] == "回踩承接"
        assert data["candidates"]["core_1_3"][0]["candidate_bucket"] == "core_1_3"
        assert data["candidates"]["backup_4_10"][0]["candidate_bucket"] == "backup_4_10"
        assert data["candidates"]["watch_11_20"][0]["candidate_bucket"] == "watch_11_20"

    def test_decision_returns_empty_state_without_success_run(self, tmp_path):
        sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
        duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))

        from hot_stock_agent.services.premarket_decision_service import PremarketDecisionService
        service = PremarketDecisionService(sqlite_store, duck_store)
        data = service.get_decision("20260523")

        assert data["status"] == "no_success_run"
        assert data["candidates"]["core_1_3"] == []
        assert data["candidates"]["backup_4_10"] == []
        assert data["candidates"]["watch_11_20"] == []


class TestAIReviewService:
    def test_ai_review_returns_not_configured_without_llm_settings(self, tmp_path):
        sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
        duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))

        from hot_stock_agent.services.ai_review_service import AIReviewService
        service = AIReviewService(sqlite_store, duck_store)
        result = service.run_review(trade_date="20260523", run_id="run_1", scope="premarket_decision")

        assert result["status"] == "not_configured"

    def test_ai_review_mock_success(self, tmp_path, monkeypatch):
        sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
        duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
        _seed_test_data(sqlite_store, duck_store)

        with sqlite_store.get_conn() as conn:
            conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('llm_provider', 'openai')")
            conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('llm_api_base', 'http://localhost:8080/v1')")
            conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('llm_api_key', 'sk-test')")
            conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('llm_model', 'gpt-4o')")

        def mock_post(*args, **kwargs):
            class MockResp:
                status_code = 200
                @staticmethod
                def json():
                    return {
                        "choices": [{"message": {"content": "# AI 盘前复核\n\n风险摘要：主线一致，但需关注高开回落。"}}]
                    }
                def raise_for_status(self):
                    pass
            return MockResp()

        monkeypatch.setattr("requests.post", mock_post)

        from hot_stock_agent.services.ai_review_service import AIReviewService
        service = AIReviewService(sqlite_store, duck_store)
        result = service.run_review(trade_date="20260523", run_id="run_1", scope="premarket_decision")

        assert result["status"] == "success"
        assert result["review_id"] is not None

        with sqlite_store.get_conn() as conn:
            row = conn.execute("SELECT * FROM ai_reviews WHERE review_id = ?", (result["review_id"],)).fetchone()
        assert row is not None
        assert row["status"] == "success"
        assert "风险摘要" in row["content_markdown"]

    def test_ai_review_failure_surfaced_in_decision_dto(self, tmp_path):
        """AI 评审失败记录应能在决策 DTO 中查到，前端可展示失败原因。"""
        sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
        duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
        _seed_test_data(sqlite_store, duck_store)

        # 写入一条 failed 的 AI 评审记录
        with sqlite_store.get_conn() as conn:
            conn.execute("""
                INSERT INTO ai_reviews
                    (review_id, run_id, trade_date, scope, model_provider, model_name,
                     status, content_markdown, error_message, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                "ai_rev_fail_1", "run_1", "20260523", "premarket_decision",
                "openai", "gpt-4o", "failed",
                "AI 评审调用失败: Connection refused",
                "Connection refused",
                "2026-05-23 10:00:00",
            ))

        from hot_stock_agent.services.premarket_decision_service import PremarketDecisionService
        service = PremarketDecisionService(sqlite_store, duck_store)
        data = service.get_decision("20260523")

        assert data["status"] == "success"
        assert data["ai_review"] is not None, "期望 ai_review 不为 None, 即使 status=failed"
        assert data["ai_review"]["status"] == "failed"
        assert data["ai_review"]["error_message"] is not None
        assert "Connection refused" in data["ai_review"]["error_message"]


class TestPremarketDecisionAPI:
    def test_decision_api_returns_200(self, tmp_path, monkeypatch):
        sqlite_path = str(tmp_path / "test_web_system.db")
        duckdb_path = str(tmp_path / "test_quotes.duckdb")
        pid_file = str(tmp_path / "test_web_server.pid")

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
            response = client.get("/api/v1/premarket/decision?trade_date=20260523")
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "no_success_run"

    def test_decision_api_returns_seeded_data(self, tmp_path, monkeypatch):
        sqlite_path = str(tmp_path / "test_web_system.db")
        duckdb_path = str(tmp_path / "test_quotes.duckdb")
        pid_file = str(tmp_path / "test_web_server.pid")

        monkeypatch.setenv("HSA_SQLITE_PATH", sqlite_path)
        monkeypatch.setenv("HSA_DUCKDB_PATH", duckdb_path)
        monkeypatch.setenv("HSA_PID_FILE", pid_file)
        monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")

        for key in list(sys.modules.keys()):
            if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
                del sys.modules[key]

        _seed_test_data(SQLiteStore(sqlite_path), DuckDBStore(duckdb_path))

        from fastapi.testclient import TestClient
        from hot_stock_agent.web.backend.app import app

        with TestClient(app) as client:
            response = client.get("/api/v1/premarket/decision?trade_date=20260523")
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "success"
            assert len(data["candidates"]["core_1_3"]) == 3
            assert len(data["candidates"]["backup_4_10"]) == 7
