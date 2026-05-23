"""P-1 web API contract tests."""
import sqlite3
import pytest
from pathlib import Path
from datetime import datetime

from hot_stock_agent.storage.sqlite_store import SQLiteStore


def test_sync_progress_has_start_end_date(tmp_path):
    db_path = str(tmp_path / "web_system.db")
    store = SQLiteStore(db_path)
    with store.get_conn() as conn:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("""
            INSERT INTO sync_progress (sync_key, start_date, end_date, status, updated_at)
            VALUES ('test_sync', '20260520', '20260522', 'completed', ?)
        """, (now,))
        row = conn.execute("SELECT start_date, end_date FROM sync_progress WHERE sync_key='test_sync'").fetchone()
        assert row["start_date"] == "20260520"
        assert row["end_date"] == "20260522"


def test_alerts_has_severity_and_data_status(tmp_path):
    db_path = str(tmp_path / "web_system.db")
    store = SQLiteStore(db_path)
    with store.get_conn() as conn:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("""
            INSERT INTO alerts (alert_id, code, name, alert_type, severity, data_status, trigger_time, message)
            VALUES ('t1', '000001.SZ', '测试', 'data_gap', 'warning', 'degraded', ?, '测试提醒')
        """, (now,))
        row = conn.execute("SELECT severity, data_status FROM alerts WHERE alert_id='t1'").fetchone()
        assert row["severity"] == "warning"
        assert row["data_status"] == "degraded"


def test_buy_plans_schema_has_reference_price_cols(tmp_path):
    """Verify buy_plans schema contains reference_price columns."""
    db_path = str(tmp_path / "web_system.db")
    store = SQLiteStore(db_path)
    with store.get_conn() as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(buy_plans)").fetchall()}
        required = {"reference_price", "reference_price_source", "reference_price_time", "planned_price"}
        assert required.issubset(cols), f"Missing: {required - cols}"
