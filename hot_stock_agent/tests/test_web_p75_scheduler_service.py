from pathlib import Path
from datetime import datetime

from hot_stock_agent.storage.db_initializer import DBInitializer
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.services.task_service import TaskService, TaskRunner
from hot_stock_agent.services.scheduler_service import (
    SchedulerService,
    INTRA_CHECKPOINTS,
    CLS_NEWS_TIMEPOINTS,
)


def _make_service(tmp_path: Path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()
    sqlite_store = SQLiteStore(str(sqlite_path))
    task_service = TaskService(sqlite_store)
    task_runner = TaskRunner(task_service)
    return SchedulerService(sqlite_store, task_runner), sqlite_store


def _now(hour: int, minute: int) -> datetime:
    return datetime(2026, 5, 27, hour, minute, 0)


def _at(year: int, month: int, day: int, hour: int, minute: int) -> datetime:
    return datetime(year, month, day, hour, minute, 0)


def test_seed_default_jobs_creates_all_types(tmp_path):
    service, _ = _make_service(tmp_path)
    service.seed_default_jobs()
    jobs = service.list_jobs()

    job_types = {j["job_type"] for j in jobs}
    assert "data_gap_check" in job_types
    assert "sync_check" in job_types
    assert "premarket" in job_types
    assert "intraday_check" in job_types
    assert "cls_news_radar" in job_types
    assert "strategy_memory_sync" in job_types
    assert "postmarket_review" in job_types


def test_scheduler_disabled_by_default(tmp_path):
    service, _ = _make_service(tmp_path)
    service.seed_default_jobs()

    assert service.is_enabled() is False


def test_set_enabled_toggles_global_state(tmp_path):
    service, _ = _make_service(tmp_path)
    service.seed_default_jobs()

    service.set_enabled(True)
    assert service.is_enabled() is True

    service.set_enabled(False)
    assert service.is_enabled() is False


def test_intraday_checkpoints_match_design():
    assert INTRA_CHECKPOINTS == [
        "09:30", "09:45", "10:00", "10:15", "10:30", "10:45",
        "11:00", "11:15", "11:30",
        "13:00", "13:15", "13:30", "13:45",
        "14:00", "14:15", "14:30", "14:45",
    ]


def test_cls_news_timepoints_match_design():
    assert CLS_NEWS_TIMEPOINTS == [
        "10:00", "10:30", "11:00", "11:30",
        "13:00", "13:30", "14:00", "14:30",
    ]


def test_cls_news_not_at_0930():
    assert "09:30" not in CLS_NEWS_TIMEPOINTS
    for p in CLS_NEWS_TIMEPOINTS:
        hour = int(p[:2])
        assert hour >= 10


def test_compute_next_run_intraday_during_trading(tmp_path):
    service, _ = _make_service(tmp_path)
    service.seed_default_jobs()

    # 09:30 → next=09:45
    nxt = service.compute_next_run("intraday_check", now=_now(9, 30))
    assert nxt == "09:45"

    # 10:00 → next=10:15
    nxt = service.compute_next_run("intraday_check", now=_now(10, 0))
    assert nxt == "10:15"

    # 11:30 → next=13:00 (lunch break over)
    nxt = service.compute_next_run("intraday_check", now=_now(11, 30))
    assert nxt == "13:00"

    # 14:45 → next=None (end of trading)
    nxt = service.compute_next_run("intraday_check", now=_now(14, 45))
    assert nxt is None


def test_no_intraday_during_lunch(tmp_path):
    service, _ = _make_service(tmp_path)
    service.seed_default_jobs()

    # 11:31 到 12:59 之间，午休不运行
    for h, m in [(11, 35), (12, 0), (12, 30), (12, 59)]:
        nxt = service.compute_next_run("intraday_check", now=_now(h, m))
        # next 应该是 13:00
        assert nxt == "13:00"


def test_no_intraday_after_1445(tmp_path):
    service, _ = _make_service(tmp_path)
    service.seed_default_jobs()

    nxt = service.compute_next_run("intraday_check", now=_now(14, 46))
    assert nxt is None

    nxt = service.compute_next_run("intraday_check", now=_now(15, 0))
    assert nxt is None


def test_compute_next_run_cls_news(tmp_path):
    service, _ = _make_service(tmp_path)
    service.seed_default_jobs()

    # 09:30 → 不生成 cls_news
    nxt = service.compute_next_run("cls_news_radar", now=_now(9, 30))
    assert nxt != "09:30"
    assert nxt >= "10:00"

    # 10:00 → next=10:30
    nxt = service.compute_next_run("cls_news_radar", now=_now(10, 0))
    assert nxt == "10:30"

    # 11:30 → next=13:00
    nxt = service.compute_next_run("cls_news_radar", now=_now(11, 30))
    assert nxt == "13:00"

    # 14:30 → next=None
    nxt = service.compute_next_run("cls_news_radar", now=_now(14, 30))
    assert nxt is None


def test_compute_next_run_postmarket_review(tmp_path):
    service, _ = _make_service(tmp_path)
    service.seed_default_jobs()

    # 15:30 → next=None（已经是当天最后一个时间点）
    nxt = service.compute_next_run("postmarket_review", now=_now(15, 30))
    assert nxt is None

    # 09:00 → next=15:30
    nxt = service.compute_next_run("postmarket_review", now=_now(9, 0))
    assert nxt == "15:30"


def test_tick_does_nothing_when_disabled(tmp_path):
    service, _ = _make_service(tmp_path)
    service.seed_default_jobs()
    service.set_enabled(False)

    triggered = service.tick(now=_now(9, 30))
    assert triggered == []


def test_tick_triggers_due_job(tmp_path):
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()

    # 手动开启、设置某个 job 的 next_run 为当前时间
    service.set_enabled(True)
    with sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260527', 1)")
        conn.execute(
            "UPDATE scheduler_jobs SET next_run='09:30', enabled=1 WHERE job_type='intraday_check'"
        )

    triggered = service.tick(now=_now(9, 30))
    assert len(triggered) >= 1
    assert any(t["job_type"] == "intraday_check" for t in triggered)


def test_run_job_once_launches_task(tmp_path):
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()

    result = service.run_job_once("intraday_check", now=_now(9, 30))

    assert result["status"] == "started"
    assert result["task_id"] is not None
    # 验证 task_runs 记录已创建
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM task_runs WHERE task_id = ?", (result["task_id"],)
        ).fetchone()
    assert row is not None


def test_first_tick_triggers_when_at_timepoint(tmp_path):
    """首次到点：next_run=NULL 但当前时间恰好是盘中检查时间点，tick 应触发任务"""
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()
    service.set_enabled(True)

    # 启用 intraday_check 但 next_run=NULL
    with sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260527', 1)")
        conn.execute(
            "UPDATE scheduler_jobs SET enabled=1, next_run=NULL WHERE job_type='intraday_check'"
        )

    triggered = service.tick(now=_now(9, 30))
    assert len(triggered) >= 1
    assert any(t["job_type"] == "intraday_check" for t in triggered)
    # 触发后 next_run 应更新为下一个时间点
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT next_run FROM scheduler_jobs WHERE job_type='intraday_check'"
        ).fetchone()
    assert row["next_run"] == "2026-05-27 09:45"


def test_first_tick_not_at_timepoint_only_sets_next(tmp_path):
    """不在任何时间点时，首次 tick 只设置 next_run 不触发"""
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()
    service.set_enabled(True)

    with sqlite_store.get_conn() as conn:
        conn.execute(
            "UPDATE scheduler_jobs SET enabled=1, next_run=NULL WHERE job_type='intraday_check'"
        )

    # 09:27 不在任何检查时间点上
    triggered = service.tick(now=_now(9, 27))
    assert triggered == []
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT next_run FROM scheduler_jobs WHERE job_type='intraday_check'"
        ).fetchone()
    assert row["next_run"] == "2026-05-27 09:30"


def test_seed_idempotent(tmp_path):
    service, _ = _make_service(tmp_path)
    service.seed_default_jobs()
    first = len(service.list_jobs())
    service.seed_default_jobs()
    second = len(service.list_jobs())

    assert first == second


def test_last_intraday_checkpoint_rolls_to_next_day(tmp_path):
    """14:45 执行后必须直接保存第二天首个检查点，不能停在 23:59。"""
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()
    service.set_enabled(True)
    with sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260527', 1)")
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260528', 1)")
        conn.execute(
            "UPDATE scheduler_jobs SET enabled=1, next_run='14:45' "
            "WHERE job_type='intraday_check'"
        )

    triggered = service.tick(now=_at(2026, 5, 27, 14, 45))

    assert any(t["job_type"] == "intraday_check" for t in triggered)
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT next_run FROM scheduler_jobs WHERE job_type='intraday_check'"
        ).fetchone()
    assert row["next_run"] == "2026-05-28 09:30"


def test_last_intraday_checkpoint_skips_weekend_to_next_trade_day(tmp_path):
    """14:45 执行后若周末休市，next_run 应跳到下一开市日 09:30，而非自然日下一天。"""
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()
    service.set_enabled(True)
    with sqlite_store.get_conn() as conn:
        # 06-05 周五开市，06-06/07 周末休市，06-08 周一开市
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260605', 1)")
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260606', 0)")
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260607', 0)")
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260608', 1)")
        conn.execute(
            "UPDATE scheduler_jobs SET enabled=1, next_run='14:45' "
            "WHERE job_type='intraday_check'"
        )

    triggered = service.tick(now=_at(2026, 6, 5, 14, 45))

    assert any(t["job_type"] == "intraday_check" for t in triggered)
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT next_run FROM scheduler_jobs WHERE job_type='intraday_check'"
        ).fetchone()
    # 必须跳过 06-06/07，直接写 06-08 09:30
    assert row["next_run"] == "2026-06-08 09:30"


def test_persisted_next_run_triggers_after_restart(tmp_path):
    """服务重启后应继续使用带日期的 next_run，不依赖内存状态。"""
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()
    service.set_enabled(True)
    with sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260528', 1)")
        conn.execute(
            "UPDATE scheduler_jobs SET enabled=1, next_run='2026-05-28 09:30' "
            "WHERE job_type='intraday_check'"
        )

    restarted = SchedulerService(sqlite_store, service.task_runner)
    triggered = restarted.tick(now=_at(2026, 5, 28, 9, 30))

    assert any(t["job_type"] == "intraday_check" for t in triggered)
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT next_run FROM scheduler_jobs WHERE job_type='intraday_check'"
        ).fetchone()
    assert row["next_run"] == "2026-05-28 09:45"


def test_stale_previous_day_schedule_rolls_forward_without_catch_up(tmp_path):
    """跨日过期任务不能在早晨补跑昨天的检查，应滚动到今天下一检查点。"""
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()
    service.set_enabled(True)
    with sqlite_store.get_conn() as conn:
        conn.execute(
            "UPDATE scheduler_jobs SET enabled=1, next_run='2026-05-27 14:45' "
            "WHERE job_type='intraday_check'"
        )

    triggered = service.tick(now=_at(2026, 5, 28, 9, 0))

    assert triggered == []
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT next_run FROM scheduler_jobs WHERE job_type='intraday_check'"
        ).fetchone()
    assert row["next_run"] == "2026-05-28 09:30"


def test_seed_recovers_running_job_without_active_task(tmp_path):
    """服务重启后，已中断任务对应的调度项不能永久停留在 running。"""
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()
    with sqlite_store.get_conn() as conn:
        conn.execute(
            """
            INSERT INTO task_runs (
                task_id, task_type, task_name, status, progress, logs,
                created_at, updated_at
            ) VALUES ('task_cls_interrupted', 'unknown', '财联社雷达', 'interrupted', 0, '',
                      '2026-05-27 10:00:00', '2026-05-27 10:00:01')
            """
        )
        conn.execute(
            """
            UPDATE scheduler_jobs
            SET status='running', last_task_id='task_cls_interrupted'
            WHERE job_type='cls_news_radar'
            """
        )

    service.seed_default_jobs()

    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT status FROM scheduler_jobs WHERE job_type='cls_news_radar'"
        ).fetchone()
    assert row["status"] == "idle"


def test_tick_skips_closed_day_and_rolls_to_next_trade_day(tmp_path):
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()
    service.set_enabled(True)
    with sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260606', 0)")
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260608', 1)")
        conn.execute(
            "UPDATE scheduler_jobs SET enabled=1, next_run='2026-06-06 09:30' "
            "WHERE job_type='intraday_check'"
        )

    triggered = service.tick(now=_at(2026, 6, 6, 9, 30))

    assert triggered == []
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT next_run, status FROM scheduler_jobs WHERE job_type='intraday_check'"
        ).fetchone()
    assert row["next_run"] == "2026-06-08 09:30"
    assert row["status"] == "idle"


def test_tick_skips_when_calendar_missing(tmp_path):
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()
    service.set_enabled(True)
    with sqlite_store.get_conn() as conn:
        conn.execute(
            "UPDATE scheduler_jobs SET enabled=1, next_run='2026-06-06 09:30' "
            "WHERE job_type='intraday_check'"
        )

    triggered = service.tick(now=_at(2026, 6, 6, 9, 30))

    assert triggered == []
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT status FROM scheduler_jobs WHERE job_type='intraday_check'"
        ).fetchone()
    assert row["status"] == "idle"


def test_manual_run_once_closed_day_returns_warning_and_starts(tmp_path):
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()
    with sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260606', 0)")

    result = service.run_job_once("intraday_check", now=_at(2026, 6, 6, 9, 30), manual=True)

    assert result["status"] == "started"
    assert "仅用于调试或复盘" in result["manual_warning"]
