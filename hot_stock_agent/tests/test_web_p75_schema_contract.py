import sqlite3

from hot_stock_agent.storage.db_initializer import DBInitializer


def test_p75_new_tables_exist(tmp_path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"

    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()

    with sqlite3.connect(sqlite_path) as conn:
        conn.row_factory = sqlite3.Row
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }

    required = [
        "task_events",
        "maintenance_backups",
        "intraday_checkpoints",
        "intraday_sector_flows",
        "intraday_sector_leaders",
        "intraday_news_events",
        "intraday_news_analysis",
    ]
    for table_name in required:
        assert table_name in tables, f"表 {table_name} 缺失"


def test_task_events_columns(tmp_path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()

    with sqlite3.connect(sqlite_path) as conn:
        conn.row_factory = sqlite3.Row
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(task_events)").fetchall()
        }

    assert {
        "event_id", "task_id", "event_time", "stage", "level",
        "title", "summary", "metrics_json", "raw_ref", "created_at",
    }.issubset(columns)


def test_maintenance_backups_columns(tmp_path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()

    with sqlite3.connect(sqlite_path) as conn:
        conn.row_factory = sqlite3.Row
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(maintenance_backups)").fetchall()
        }

    assert {
        "backup_id", "trade_date", "backup_path", "file_size",
        "tables_cleared", "rows_deleted", "created_at",
    }.issubset(columns)


def test_intraday_checkpoints_columns(tmp_path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()

    with sqlite3.connect(sqlite_path) as conn:
        conn.row_factory = sqlite3.Row
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(intraday_checkpoints)").fetchall()
        }

    assert {
        "checkpoint_id", "trade_date", "time_label", "data_status",
        "top20_summary_json", "position_summary_json", "sector_summary_json",
        "generated_at", "created_at",
    }.issubset(columns)


def test_scheduler_jobs_extended_columns(tmp_path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()

    with sqlite3.connect(sqlite_path) as conn:
        conn.row_factory = sqlite3.Row
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(scheduler_jobs)").fetchall()
        }

    assert {
        "job_id", "job_type", "job_name", "enabled", "status",
        "schedule_type", "schedule_value", "last_run_at", "next_run",
        "last_task_id", "created_at", "updated_at",
    }.issubset(columns)
