from pathlib import Path

from hot_stock_agent.storage.db_initializer import DBInitializer
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.intraday_radar_service import IntradayRadarService


def _stores(tmp_path: Path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()
    return SQLiteStore(str(sqlite_path)), DuckDBStore(str(duckdb_path))


def test_run_checkpoint_writes_entry(tmp_path):
    sqlite_store, duckdb_store = _stores(tmp_path)
    service = IntradayRadarService(sqlite_store, duckdb_store)

    result = service.run_checkpoint(trade_date="20260527", time_label="09:30")

    assert result["trade_date"] == "20260527"
    assert result["time_label"] == "09:30"
    assert result["data_status"] in ("success", "partial", "unavailable")
    assert "top20" in result

    # 验证写入了 intraday_checkpoints
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM intraday_checkpoints WHERE trade_date=? AND time_label=?",
            ("20260527", "09:30"),
        ).fetchone()
    assert row is not None
    assert row["data_status"] in ("success", "partial", "unavailable")


def test_run_checkpoint_top20_has_status_fields(tmp_path):
    sqlite_store, duckdb_store = _stores(tmp_path)
    service = IntradayRadarService(sqlite_store, duckdb_store)

    result = service.run_checkpoint(trade_date="20260527", time_label="10:00")

    for stock in result.get("top20", []):
        assert "code" in stock
        assert "name" in stock
        assert "status" in stock
        assert stock["status"] in ("confirmed", "observing", "unknown")


def test_run_checkpoint_marks_unavailable_when_no_data(tmp_path):
    sqlite_store, duckdb_store = _stores(tmp_path)
    service = IntradayRadarService(sqlite_store, duckdb_store)

    # 无盘前快照、无实时行情的场景
    result = service.run_checkpoint(trade_date="20270101", time_label="09:30")

    assert result["data_status"] == "unavailable"
    assert result["top20"] == []


def test_get_latest_checkpoint_returns_most_recent(tmp_path):
    sqlite_store, duckdb_store = _stores(tmp_path)
    service = IntradayRadarService(sqlite_store, duckdb_store)

    import time
    service.run_checkpoint(trade_date="20260527", time_label="09:30")
    time.sleep(1.1)
    service.run_checkpoint(trade_date="20260527", time_label="09:45")

    latest = service.get_latest_checkpoint()
    assert latest is not None
    assert latest["time_label"] == "09:45"


def test_sector_radar_has_expected_shape(tmp_path):
    sqlite_store, duckdb_store = _stores(tmp_path)
    service = IntradayRadarService(sqlite_store, duckdb_store)

    # 先跑一次 checkpoint 写入板块数据
    service.run_checkpoint(trade_date="20260527", time_label="10:00")

    radar = service.get_latest_sector_radar()
    assert "inflow_top5" in radar
    assert "outflow_top5" in radar
    assert "data_status" in radar
    assert isinstance(radar["inflow_top5"], list)
    assert isinstance(radar["outflow_top5"], list)
