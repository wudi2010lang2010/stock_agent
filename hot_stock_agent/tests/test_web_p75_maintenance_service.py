import os
from pathlib import Path

from hot_stock_agent.storage.db_initializer import DBInitializer
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.maintenance_service import MaintenanceService


def _stores(tmp_path: Path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    backup_dir = tmp_path / "backups"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()
    return SQLiteStore(str(sqlite_path)), DuckDBStore(str(duckdb_path)), str(backup_dir)


def _seed_test_trading_data(sqlite_store: SQLiteStore):
    with sqlite_store.get_conn() as conn:
        conn.execute("""
            INSERT INTO buy_plans(plan_id, code, name, price, quantity, status, source, planned_at)
            VALUES('plan_test', '000001.SZ', 'test', 10.0, 100, 'planned', 'core_candidate', '2026-05-26 09:00:00')
        """)
        conn.execute("""
            INSERT INTO positions(position_id, code, name, quantity, available_quantity, cost_price, current_price, status, opened_at)
            VALUES('pos_test', '000001.SZ', 'test', 100, 100, 10.0, 10.5, 'open', '2026-05-26 09:35:00')
        """)
        conn.execute("""
            INSERT INTO trades(trade_id, position_id, code, name, side, price, quantity, trade_time, amount)
            VALUES('tr_test', 'pos_test', '000001.SZ', 'test', 'buy', 10.0, 100, '2026-05-26 09:35:00', 1000.0)
        """)
        conn.execute("""
            INSERT INTO exit_strategies(strategy_id, position_id) VALUES('strat_test', 'pos_test')
        """)
        conn.execute("""
            INSERT INTO alerts(alert_id, code, name, alert_type, severity, trigger_time, message)
            VALUES('alt_test', '000001.SZ', 'test', 'info', 'info', '2026-05-26 10:00:00', 'test')
        """)
        conn.execute("""
            INSERT INTO postmarket_reviews(review_id, trade_date, status, data_status, source_dashboard_json, summary_json, discipline_json, next_day_focus_json, review_markdown, generated_at)
            VALUES('pmr_test', '20260526', 'success', 'success', '{}', '{}', '[]', '[]', '# test', '2026-05-26 15:30:00')
        """)


def test_preview_clear_trading_data(tmp_path):
    sqlite_store, duck_store, backup_dir = _stores(tmp_path)
    _seed_test_trading_data(sqlite_store)
    service = MaintenanceService(sqlite_store, duck_store, backup_dir)

    preview = service.preview_clear_trading_data()

    assert preview["buy_plans"] >= 1
    assert preview["positions"] >= 1
    assert preview["trades"] >= 1
    assert preview["alerts"] >= 1
    assert "workflow_runs" not in preview


def test_clear_test_trading_data_rejects_wrong_confirm(tmp_path):
    sqlite_store, duck_store, backup_dir = _stores(tmp_path)
    _seed_test_trading_data(sqlite_store)
    service = MaintenanceService(sqlite_store, duck_store, backup_dir)

    import pytest
    with pytest.raises(ValueError, match="确认文字"):
        service.clear_test_trading_data(confirm_text="错字")


def test_clear_test_trading_data_clears_allowed_tables(tmp_path):
    sqlite_store, duck_store, backup_dir = _stores(tmp_path)
    _seed_test_trading_data(sqlite_store)
    service = MaintenanceService(sqlite_store, duck_store, backup_dir)

    result = service.clear_test_trading_data(confirm_text="清空测试交易数据")

    assert result["status"] == "success"
    assert result["backup_id"] is not None
    # 验证备份文件存在
    assert result["backup_path"] is not None
    assert os.path.exists(result["backup_path"]) if result["backup_path"] else True
    # 验证已清空
    with sqlite_store.get_conn() as conn:
        plan_count = conn.execute("SELECT COUNT(*) FROM buy_plans").fetchone()[0]
        pos_count = conn.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
        trade_count = conn.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
    assert plan_count == 0
    assert pos_count == 0
    assert trade_count == 0


def test_clear_trading_data_preserves_workflow_runs(tmp_path):
    sqlite_store, duck_store, backup_dir = _stores(tmp_path)
    with sqlite_store.get_conn() as conn:
        conn.execute("""
            INSERT INTO workflow_runs(run_id, workflow_type, trade_date, status)
            VALUES('run_preserve', 'premarket', '20260526', 'success')
        """)
    _seed_test_trading_data(sqlite_store)
    service = MaintenanceService(sqlite_store, duck_store, backup_dir)

    service.clear_test_trading_data(confirm_text="清空测试交易数据")

    with sqlite_store.get_conn() as conn:
        count = conn.execute("SELECT COUNT(*) FROM workflow_runs").fetchone()[0]
    assert count == 1


def test_recompute_statistics_requires_task_runner(tmp_path):
    sqlite_store, duck_store, backup_dir = _stores(tmp_path)
    service = MaintenanceService(sqlite_store, duck_store, backup_dir)

    import pytest
    with pytest.raises(RuntimeError, match="TaskRunner"):
        service.recompute_statistics(task_runner=None)


def test_recompute_statistics_launches_async(tmp_path):
    sqlite_store, duck_store, backup_dir = _stores(tmp_path)
    from hot_stock_agent.services.task_service import TaskService, TaskRunner
    task_service = TaskService(sqlite_store)
    task_runner = TaskRunner(task_service)
    service = MaintenanceService(sqlite_store, duck_store, backup_dir)

    result = service.recompute_statistics(task_runner=task_runner)

    assert result["status"] == "started"
    assert result["task_id"] is not None
    # 验证 task_runs 记录已创建
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM task_runs WHERE task_id = ?", (result["task_id"],)
        ).fetchone()
    assert row is not None
    assert row["task_name"] == "统计重算"
