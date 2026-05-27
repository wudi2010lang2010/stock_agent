from pathlib import Path

from hot_stock_agent.storage.db_initializer import DBInitializer
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.services.task_event_service import TaskEventService


def _stores(tmp_path: Path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()
    sqlite_store = SQLiteStore(str(sqlite_path))
    sqlite_store._duckdb_path = str(duckdb_path)
    return sqlite_store


def test_append_event_writes_task_events(tmp_path):
    sqlite_store = _stores(tmp_path)
    service = TaskEventService(sqlite_store)

    service.append_event(
        task_id="task_test",
        stage="candidate_pool",
        level="info",
        title="候选池完成",
        summary="A层 18 只，B层 25 只，C层 42 只",
        metrics={"layer_a": 18, "layer_b": 25, "elapsed_sec": 12.4},
        raw_ref="snap_test",
    )

    events = service.list_events("task_test")
    assert len(events) == 1
    assert events[0]["stage"] == "candidate_pool"
    assert events[0]["level"] == "info"
    assert events[0]["title"] == "候选池完成"
    assert "A层 18 只" in events[0]["summary"]


def test_list_events_ordered_by_time(tmp_path):
    sqlite_store = _stores(tmp_path)
    service = TaskEventService(sqlite_store)

    service.append_event(task_id="task_test", stage="s1", level="info", title="T1", summary="")
    service.append_event(task_id="task_test", stage="s2", level="info", title="T2", summary="")
    service.append_event(task_id="task_test", stage="s3", level="error", title="T3", summary="失败")

    events = service.list_events("task_test")
    assert len(events) == 3
    assert events[0]["stage"] == "s1"
    assert events[-1]["stage"] == "s3"


def test_append_event_without_metrics(tmp_path):
    sqlite_store = _stores(tmp_path)
    service = TaskEventService(sqlite_store)

    service.append_event(task_id="task_test", stage="sync", level="info", title="OK", summary="done")

    events = service.list_events("task_test")
    assert len(events) == 1
    assert events[0]["metrics_json"] is None


def test_empty_events_list(tmp_path):
    sqlite_store = _stores(tmp_path)
    service = TaskEventService(sqlite_store)

    events = service.list_events("nonexistent")

    assert events == []
