from pathlib import Path
from unittest.mock import patch

import pandas as pd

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


def _seed_top20(duckdb_store):
    with duckdb_store.get_conn(write_mode=True) as conn:
        conn.execute(
            """
            INSERT INTO strategy_snapshots (
                snapshot_id, run_id, trade_date, rank, candidate_bucket,
                code, name, layer, total_score, theme, sector, reference_price
            ) VALUES
                ('snap_1', 'run_1', '20260527', 1, 'core_1_3',
                 '300001.SZ', '强势一号', 'A', 88, '机器人', '机器人', 10.0),
                ('snap_2', 'run_1', '20260527', 2, 'backup_4_10',
                 '300002.SZ', '弱势二号', 'B', 76, '机器人', '机器人', 20.0),
                ('snap_3', 'run_1', '20260527', 3, 'watch_11_20',
                 '300003.SZ', '领跌三号', 'C', 60, '地产', '地产', 8.0)
            """
        )


def test_run_checkpoint_enriches_top20_with_realtime_quotes_and_sector_proxy(tmp_path):
    sqlite_store, duckdb_store = _stores(tmp_path)
    _seed_top20(duckdb_store)
    service = IntradayRadarService(sqlite_store, duckdb_store)
    quotes = pd.DataFrame([
        {
            "ts_code": "300001.SZ", "name": "强势一号", "close": 10.8,
            "open": 10.1, "high": 10.9, "low": 10.0, "pct_chg": 8.0,
            "amount": 100000000.0, "turnover_rate": 6.0, "volume_ratio": 2.0,
        },
        {
            "ts_code": "300002.SZ", "name": "弱势二号", "close": 19.4,
            "open": 20.1, "high": 20.2, "low": 19.2, "pct_chg": -3.0,
            "amount": 50000000.0, "turnover_rate": 3.0, "volume_ratio": 0.8,
        },
        {
            "ts_code": "300003.SZ", "name": "领跌三号", "close": 7.6,
            "open": 8.0, "high": 8.0, "low": 7.5, "pct_chg": -5.0,
            "amount": 30000000.0, "turnover_rate": 2.0, "volume_ratio": 0.7,
        },
    ])

    with patch("hot_stock_agent.utils.tencent_client.get_quotes", return_value=quotes):
        result = service.run_checkpoint(trade_date="20260527", time_label="10:00")

    assert result["data_status"] == "partial"
    assert result["top20"][0]["current_price"] == 10.8
    assert result["top20"][0]["pct_chg"] == 8.0
    assert result["top20"][0]["realtime_status"] == "success"
    assert result["sector_summary"]["data_basis"] == "candidate_realtime_proxy"
    assert result["sector_summary"]["data_status"] == "partial"
    assert result["sector_summary"]["inflow_top5"][0]["sector_name"] == "机器人"
    assert result["sector_summary"]["outflow_top5"][0]["laggard"]["name"] == "领跌三号"


def test_run_checkpoint_does_not_fake_realtime_when_quote_api_fails(tmp_path):
    sqlite_store, duckdb_store = _stores(tmp_path)
    _seed_top20(duckdb_store)
    service = IntradayRadarService(sqlite_store, duckdb_store)

    with patch("hot_stock_agent.utils.tencent_client.get_quotes", return_value=None):
        result = service.run_checkpoint(trade_date="20260527", time_label="10:00")

    assert result["data_status"] == "partial"
    assert result["top20"][0]["realtime_status"] == "unavailable"
    assert result["top20"][0]["current_price"] is None
    assert result["sector_summary"]["data_status"] == "unavailable"
