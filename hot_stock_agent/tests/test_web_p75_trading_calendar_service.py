from pathlib import Path
from unittest.mock import Mock

import pandas as pd

from hot_stock_agent.storage.db_initializer import DBInitializer
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.services.trading_calendar_service import TradingCalendarService


def _store(tmp_path: Path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()
    return SQLiteStore(str(sqlite_path))


def test_open_day_allows_auto_run(tmp_path):
    store = _store(tmp_path)
    with store.get_conn() as conn:
        conn.execute(
            "INSERT INTO trade_calendar(exchange, cal_date, is_open) VALUES ('SSE', '20260604', 1)"
        )
        conn.execute(
            "INSERT INTO trade_calendar(exchange, cal_date, is_open) VALUES ('SSE', '20260605', 1)"
        )

    status = TradingCalendarService(store).get_day_status("20260604")

    assert status["status"] == "open"
    assert status["auto_run_allowed"] is True
    assert status["manual_run_allowed"] is True
    assert status["next_trade_date"] == "20260605"


def test_closed_day_blocks_auto_but_allows_manual(tmp_path):
    store = _store(tmp_path)
    with store.get_conn() as conn:
        conn.execute(
            "INSERT INTO trade_calendar(exchange, cal_date, is_open) VALUES ('SSE', '20260606', 0)"
        )
        conn.execute(
            "INSERT INTO trade_calendar(exchange, cal_date, is_open) VALUES ('SSE', '20260608', 1)"
        )

    status = TradingCalendarService(store).get_day_status("20260606")

    assert status["status"] == "closed"
    assert status["auto_run_allowed"] is False
    assert status["manual_run_allowed"] is True
    assert status["next_trade_date"] == "20260608"
    assert "仅用于调试或复盘" in status["manual_warning"]


def test_missing_calendar_blocks_auto_protectively(tmp_path):
    store = _store(tmp_path)

    status = TradingCalendarService(store).get_day_status("20260604")

    assert status["status"] == "unknown"
    assert status["data_status"] == "empty"
    assert status["auto_run_allowed"] is False
    assert status["manual_run_allowed"] is True
    assert "交易日历不可用" in status["manual_warning"]


def test_next_trade_day_skips_consecutive_closed_days(tmp_path):
    store = _store(tmp_path)
    with store.get_conn() as conn:
        conn.executemany(
            "INSERT INTO trade_calendar(exchange, cal_date, is_open) VALUES ('SSE', ?, ?)",
            [
                ("20260606", 0),
                ("20260607", 0),
                ("20260608", 1),
            ],
        )

    assert TradingCalendarService(store).next_trade_day("20260606") == "20260608"


def test_sync_calendar_writes_rows_and_metadata(tmp_path):
    store = _store(tmp_path)
    pro = Mock()
    pro.trade_cal.return_value = pd.DataFrame([
        {"exchange": "SSE", "cal_date": "20260604", "is_open": 1},
        {"exchange": "SSE", "cal_date": "20260605", "is_open": 1},
        {"exchange": "SSE", "cal_date": "20260606", "is_open": 0},
    ])

    result = TradingCalendarService(store).sync_calendar(
        start_date="20260604",
        end_date="20260606",
        pro=pro,
    )

    assert result["status"] == "success"
    assert result["rows"] == 3
    with store.get_conn() as conn:
        count = conn.execute("SELECT COUNT(*) FROM trade_calendar").fetchone()[0]
        source = conn.execute(
            "SELECT value FROM app_settings WHERE key='trade_calendar_source'"
        ).fetchone()["value"]
    assert count == 3
    assert source == "tushare"


def test_sync_calendar_keeps_closed_days_for_scheduler(tmp_path):
    store = _store(tmp_path)
    pro = Mock()
    pro.trade_cal.return_value = pd.DataFrame([
        {"exchange": "SSE", "cal_date": "20260606", "is_open": 0},
        {"exchange": "SSE", "cal_date": "20260608", "is_open": 1},
    ])

    TradingCalendarService(store).sync_calendar("20260606", "20260608", pro=pro)

    with store.get_conn() as conn:
        rows = conn.execute(
            "SELECT cal_date, is_open FROM trade_calendar ORDER BY cal_date"
        ).fetchall()
    assert [(row["cal_date"], row["is_open"]) for row in rows] == [
        ("20260606", 0),
        ("20260608", 1),
    ]


def test_upsert_calendar_df_writes_existing_trade_cal_response(tmp_path):
    store = _store(tmp_path)
    df = pd.DataFrame([
        {"exchange": "SSE", "cal_date": "20260604", "is_open": 1},
        {"exchange": "SSE", "cal_date": "20260606", "is_open": 0},
    ])

    result = TradingCalendarService(store).upsert_calendar_df(
        df,
        start_date="20260604",
        end_date="20260606",
    )

    assert result["rows"] == 2
