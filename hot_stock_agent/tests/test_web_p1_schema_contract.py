"""P-1 schema contract tests — Task 1."""
import sqlite3
from pathlib import Path
import pytest
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.services.task_service import TaskService


def _columns(db_path: Path, table: str) -> set[str]:
    with sqlite3.connect(db_path) as conn:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def test_task_runs_schema_matches_task_service(tmp_path):
    db_path = tmp_path / "web_system.db"
    store = SQLiteStore(str(db_path))
    service = TaskService(store)
    service.create_task_run("task_1", "盘前测试任务")
    task = service.get_task_status("task_1")
    assert task["task_id"] == "task_1"
    assert task["status"] == "pending"
    assert "created_at" in _columns(db_path, "task_runs")
    assert "updated_at" in _columns(db_path, "task_runs")


def test_buy_plans_schema_has_real_price_and_upgrade_check(tmp_path):
    db_path = tmp_path / "web_system.db"
    SQLiteStore(str(db_path))
    cols = _columns(db_path, "buy_plans")
    assert {"reference_price", "reference_price_source", "reference_price_time",
            "planned_price", "upgrade_reason"}.issubset(cols)
    with sqlite3.connect(db_path) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO buy_plans (
                    plan_id, code, name, reference_price, reference_price_source,
                    reference_price_time, planned_price, quantity, status, source,
                    upgrade_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("p1", "000001.SZ", "平安银行", 10.0, "close_price",
                 "20260522", 10.1, 100, "planned", "upgrade_backup", "太短"),
            )
