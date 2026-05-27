from pathlib import Path
from unittest.mock import patch

from hot_stock_agent.storage.db_initializer import DBInitializer
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.cls_news_radar_service import ClsNewsRadarService


def _stores(tmp_path: Path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()
    return SQLiteStore(str(sqlite_path)), DuckDBStore(str(duckdb_path))


def _mock_ak_news():
    """模拟 AKShare cls 新闻返回（窗口 09:30-10:00）"""
    return [
        {"title": "机器人板块大涨，龙头封板", "content": "机器人概念股集体走强。", "pub_time": "2026-05-27 09:45:00"},
        {"title": "算力需求持续增长", "content": "算力板块业绩超预期。", "pub_time": "2026-05-27 09:55:00"},
        {"title": "机器人板块大涨，龙头封板", "content": "机器人概念股集体走强。", "pub_time": "2026-05-27 09:45:00"},  # 重复标题
        {"title": "房地产政策出台", "content": "地产板块迎来利好。", "pub_time": "2026-05-27 10:05:00"},  # 不在窗口内 (10:05 > 10:00)
    ]


def test_news_not_at_0930():
    service = ClsNewsRadarService(None, None)
    result = service.run_window_analysis(trade_date="20260527", time_label="0930")

    assert result["data_status"] == "rejected"
    assert "09:30" in result["message"]


def test_run_news_window_dedup_and_filter(tmp_path):
    sqlite_store, duckdb_store = _stores(tmp_path)
    service = ClsNewsRadarService(sqlite_store, duckdb_store)

    with patch.object(service, "_fetch_cls_news", return_value=_mock_ak_news()):
        result = service.run_window_analysis(trade_date="20260527", time_label="1000")

    assert result["data_status"] == "success"
    # 4 条原始新闻，过滤窗口(09:30-10:00)后去重 = 2 条有效（机器人 09:45 + 算力 09:55）
    assert result["valid_news"] == 2
    assert result["total_news"] == 4


def test_news_stores_to_db(tmp_path):
    sqlite_store, duckdb_store = _stores(tmp_path)
    service = ClsNewsRadarService(sqlite_store, duckdb_store)

    with patch.object(service, "_fetch_cls_news", return_value=_mock_ak_news()):
        service.run_window_analysis(trade_date="20260527", time_label="1030")

    # 验证写入 intraday_news_events
    with sqlite_store.get_conn() as conn:
        news_count = conn.execute(
            "SELECT COUNT(*) FROM intraday_news_events WHERE trade_date='20260527' AND time_label='1030'"
        ).fetchone()[0]
    assert news_count >= 1


def test_news_failure_marks_unavailable(tmp_path):
    sqlite_store, duckdb_store = _stores(tmp_path)
    service = ClsNewsRadarService(sqlite_store, duckdb_store)

    with patch.object(service, "_fetch_cls_news", side_effect=Exception("网络错误")):
        result = service.run_window_analysis(trade_date="20260527", time_label="1030")

    assert result["data_status"] == "unavailable"
    assert "网络错误" in result["message"]


def test_get_latest_analysis(tmp_path):
    sqlite_store, duckdb_store = _stores(tmp_path)
    service = ClsNewsRadarService(sqlite_store, duckdb_store)

    with patch.object(service, "_fetch_cls_news", return_value=_mock_ak_news()):
        service.run_window_analysis(trade_date="20260527", time_label="1000")

    latest = service.get_latest_analysis()
    assert latest is not None
    assert latest["trade_date"] == "20260527"
    assert latest["time_label"] == "1000"
