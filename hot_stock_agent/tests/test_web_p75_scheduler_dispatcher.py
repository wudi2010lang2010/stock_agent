from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from hot_stock_agent.services.task_service import TaskService
from hot_stock_agent.storage.db_initializer import DBInitializer
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.storage.sqlite_store import SQLiteStore


def _deps(tmp_path: Path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()
    sqlite_store = SQLiteStore(str(sqlite_path))
    return sqlite_store, DuckDBStore(str(duckdb_path)), TaskService(sqlite_store)


def test_dispatch_intraday_calls_real_radar_service(tmp_path):
    from hot_stock_agent.services.scheduler_dispatcher import SchedulerJobDispatcher

    sqlite_store, duckdb_store, task_service = _deps(tmp_path)
    dispatcher = SchedulerJobDispatcher(sqlite_store, duckdb_store)
    now = datetime(2026, 6, 1, 10, 15)

    with patch(
        "hot_stock_agent.services.intraday_radar_service.IntradayRadarService.run_checkpoint",
        return_value={"data_status": "partial"},
    ) as run_checkpoint:
        result = dispatcher.dispatch("intraday_check", "task_1", task_service, None, now=now)

    run_checkpoint.assert_called_once_with(trade_date="20260601", time_label="1015")
    assert result["data_status"] == "partial"


def test_dispatch_cls_news_calls_real_news_service(tmp_path):
    from hot_stock_agent.services.scheduler_dispatcher import SchedulerJobDispatcher

    sqlite_store, duckdb_store, task_service = _deps(tmp_path)
    dispatcher = SchedulerJobDispatcher(sqlite_store, duckdb_store)
    now = datetime(2026, 6, 1, 10, 30)

    with patch(
        "hot_stock_agent.services.cls_news_radar_service.ClsNewsRadarService.run_window_analysis",
        return_value={"data_status": "success"},
    ) as run_window:
        result = dispatcher.dispatch("cls_news_radar", "task_2", task_service, None, now=now)

    run_window.assert_called_once_with(trade_date="20260601", time_label="1030")
    assert result["data_status"] == "success"


def test_dispatch_unknown_job_fails_explicitly(tmp_path):
    from hot_stock_agent.services.scheduler_dispatcher import SchedulerJobDispatcher

    sqlite_store, duckdb_store, task_service = _deps(tmp_path)
    dispatcher = SchedulerJobDispatcher(sqlite_store, duckdb_store)

    with pytest.raises(ValueError, match="未知定时任务类型"):
        dispatcher.dispatch("unknown_job", "task_3", task_service, None)
