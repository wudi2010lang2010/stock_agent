from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Optional

from hot_stock_agent.services.trading_calendar_service import TradingCalendarService
from hot_stock_agent.storage.sqlite_store import SQLiteStore


INTRA_CHECKPOINTS = [
    "09:30", "09:45", "10:00", "10:15", "10:30", "10:45",
    "11:00", "11:15", "11:30",
    "13:00", "13:15", "13:30", "13:45",
    "14:00", "14:15", "14:30", "14:45",
]

CLS_NEWS_TIMEPOINTS = [
    "10:00", "10:30", "11:00", "11:30",
    "13:00", "13:30", "14:00", "14:30",
]

DEFAULT_JOBS = [
    {
        "job_id": "job_data_gap",
        "job_type": "data_gap_check",
        "job_name": "数据缺口轻检查",
        "schedule_type": "fixed_time",
        "schedule_value": "08:50",
    },
    {
        "job_id": "job_sync_check",
        "job_type": "sync_check",
        "job_name": "盘前数据同步检查",
        "schedule_type": "fixed_time",
        "schedule_value": "09:00",
    },
    {
        "job_id": "job_premarket",
        "job_type": "premarket",
        "job_name": "盘前筛选",
        "schedule_type": "fixed_time",
        "schedule_value": "09:20",
    },
    {
        "job_id": "job_intraday",
        "job_type": "intraday_check",
        "job_name": "盘中检查（每15分钟）",
        "schedule_type": "interval",
        "schedule_value": "15",
    },
    {
        "job_id": "job_cls_news",
        "job_type": "cls_news_radar",
        "job_name": "财联社新闻雷达（每30分钟）",
        "schedule_type": "interval",
        "schedule_value": "30",
    },
    {
        "job_id": "job_strategy_memory",
        "job_type": "strategy_memory_sync",
        "job_name": "策略记忆补齐",
        "schedule_type": "fixed_time",
        "schedule_value": "15:15",
    },
    {
        "job_id": "job_postmarket_review",
        "job_type": "postmarket_review",
        "job_name": "盘后复盘",
        "schedule_type": "fixed_time",
        "schedule_value": "15:30",
    },
]


class SchedulerService:
    ENABLED_KEY = "scheduler_enabled"

    def __init__(self, sqlite_store: SQLiteStore, task_runner, duckdb_store=None, calendar_service=None):
        self.sqlite_store = sqlite_store
        self.task_runner = task_runner
        self.duckdb_store = duckdb_store
        self.calendar_service = calendar_service or TradingCalendarService(sqlite_store)

    def seed_default_jobs(self):
        with self.sqlite_store.get_conn() as conn:
            for job in DEFAULT_JOBS:
                existing = conn.execute(
                    "SELECT job_id FROM scheduler_jobs WHERE job_type = ?",
                    (job["job_type"],),
                ).fetchone()
                if not existing:
                    conn.execute(
                        """
                        INSERT INTO scheduler_jobs (
                            job_id, job_type, job_name, enabled, status,
                            schedule_type, schedule_value, last_run_at, next_run
                        ) VALUES (?, ?, ?, 0, 'idle', ?, ?, NULL, NULL)
                        """,
                        (
                            job["job_id"],
                            job["job_type"],
                            job["job_name"],
                            job["schedule_type"],
                            job["schedule_value"],
                        ),
                    )
        self.recover_stale_job_states()

    def recover_stale_job_states(self) -> int:
        """恢复后台重启后失去活跃任务支撑的 running 调度项。"""
        with self.sqlite_store.get_conn() as conn:
            cursor = conn.execute(
                """
                UPDATE scheduler_jobs
                SET status = 'idle'
                WHERE status = 'running'
                  AND (
                      last_task_id IS NULL
                      OR NOT EXISTS (
                          SELECT 1
                          FROM task_runs
                          WHERE task_runs.task_id = scheduler_jobs.last_task_id
                            AND task_runs.status = 'running'
                      )
                  )
                """
            )
            return cursor.rowcount

    def is_enabled(self) -> bool:
        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = ?",
                (self.ENABLED_KEY,),
            ).fetchone()
        return row is not None and row["value"] == "1"

    def set_enabled(self, enabled: bool):
        value = "1" if enabled else "0"
        with self.sqlite_store.get_conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)",
                (self.ENABLED_KEY, value),
            )

    def list_jobs(self) -> list[dict]:
        with self.sqlite_store.get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM scheduler_jobs ORDER BY schedule_value, job_type"
            ).fetchall()
        return [dict(row) for row in rows]

    def compute_next_run(self, job_type: str, now: Optional[datetime] = None, include_current: bool = False) -> Optional[str]:
        if now is None:
            now = datetime.now()
        current_time = now.strftime("%H:%M")

        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(
                "SELECT schedule_type, schedule_value FROM scheduler_jobs WHERE job_type = ?",
                (job_type,),
            ).fetchone()

        if not row:
            return None

        schedule_type = row["schedule_type"]
        schedule_value = row["schedule_value"]

        if schedule_type == "fixed_time":
            if include_current and current_time == schedule_value:
                return schedule_value
            return schedule_value if current_time < schedule_value else None

        if schedule_type == "interval":
            return self._compute_interval_next(job_type, current_time, include_current=include_current)

        return None

    def _compute_interval_next(self, job_type: str, current_time: str, include_current: bool = False) -> Optional[str]:
        if job_type == "intraday_check":
            points = INTRA_CHECKPOINTS
        elif job_type == "cls_news_radar":
            points = CLS_NEWS_TIMEPOINTS
        else:
            return None

        for p in points:
            if include_current and p >= current_time:
                return p
            if p > current_time:
                return p
        return None

    def compute_next_run_at(
        self,
        job_type: str,
        now: Optional[datetime] = None,
        include_current: bool = False,
    ) -> Optional[str]:
        """计算带日期的下一次运行时间，确保跨日和重启后仍可恢复。

        当当天时间点已全部耗尽时，优先使用交易日历查找下一开市日；
        仅在交易日历无数据时才回退到自然日下一天。
        """
        now = now or datetime.now()
        next_time = self.compute_next_run(job_type, now=now, include_current=include_current)
        if next_time:
            return f"{now.strftime('%Y-%m-%d')} {next_time}"

        # 当天时间点已耗尽，优先查交易日历
        result = self.compute_next_trade_run_at(job_type, now)
        if result:
            return result

        # 交易日历无数据，回退到自然日下一天
        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(
                "SELECT schedule_type, schedule_value FROM scheduler_jobs WHERE job_type = ?",
                (job_type,),
            ).fetchone()
        if not row:
            return None

        if row["schedule_type"] == "fixed_time":
            first_time = row["schedule_value"]
        elif job_type == "intraday_check":
            first_time = INTRA_CHECKPOINTS[0]
        elif job_type == "cls_news_radar":
            first_time = CLS_NEWS_TIMEPOINTS[0]
        else:
            return None

        next_date = (now + timedelta(days=1)).strftime("%Y-%m-%d")
        return f"{next_date} {first_time}"

    def compute_next_trade_run_at(self, job_type: str, now: datetime) -> Optional[str]:
        next_day = self.calendar_service.next_trade_day(now.strftime("%Y%m%d"))
        if not next_day:
            return None
        if job_type == "intraday_check":
            first_time = INTRA_CHECKPOINTS[0]
        elif job_type == "cls_news_radar":
            first_time = CLS_NEWS_TIMEPOINTS[0]
        else:
            with self.sqlite_store.get_conn() as conn:
                row = conn.execute(
                    "SELECT schedule_value FROM scheduler_jobs WHERE job_type = ?",
                    (job_type,),
                ).fetchone()
            first_time = row["schedule_value"] if row else None
        if not first_time:
            return None
        return f"{next_day[:4]}-{next_day[4:6]}-{next_day[6:]} {first_time}"

    def _normalize_next_run(self, job_type: str, next_run: Optional[str], now: datetime) -> Optional[str]:
        """兼容旧版 HH:MM 数据；旧版 23:59 哨兵需要按当前日期重新计算。"""
        if not next_run or next_run == "23:59":
            return self.compute_next_run_at(job_type, now=now, include_current=True)

        if len(next_run) == 5:
            return f"{now.strftime('%Y-%m-%d')} {next_run}"

        try:
            parsed = datetime.strptime(next_run, "%Y-%m-%d %H:%M")
            if parsed.date() < now.date():
                return self.compute_next_run_at(job_type, now=now, include_current=True)
            return next_run
        except ValueError:
            return self.compute_next_run_at(job_type, now=now, include_current=True)

    def tick(self, now: Optional[datetime] = None) -> list[dict]:
        if not self.is_enabled():
            return []

        if now is None:
            now = datetime.now()

        current_at = now.strftime("%Y-%m-%d %H:%M")
        triggered = []

        jobs = self.list_jobs()
        for job in jobs:
            try:
                if not job.get("enabled"):
                    continue
                stored_next_run = job.get("next_run")
                next_run = self._normalize_next_run(job["job_type"], stored_next_run, now)
                if next_run != stored_next_run:
                    self._update_next_run(job["job_id"], next_run)

                if next_run and next_run <= current_at:
                    day_status = self.calendar_service.get_day_status(now.strftime("%Y%m%d"))
                    if not day_status["auto_run_allowed"]:
                        self._update_next_run(
                            job["job_id"],
                            self.compute_next_trade_run_at(job["job_type"], now),
                        )
                        with self.sqlite_store.get_conn() as conn:
                            conn.execute(
                                "UPDATE scheduler_jobs SET status='idle' WHERE job_id=?",
                                (job["job_id"],),
                            )
                        continue

                    result = self.run_job_once(job["job_type"], now=now, manual=False)
                    triggered.append({
                        "job_type": job["job_type"],
                        "job_name": job["job_name"],
                        "task_id": result.get("task_id"),
                        "status": result.get("status"),
                    })

                    next_run = self.compute_next_run_at(job["job_type"], now=now)
                    self._update_next_run(job["job_id"], next_run)
            except Exception as exc:
                print(f"[Scheduler] 任务 {job.get('job_type')} tick 异常: {exc}")
                continue

        return triggered

    def run_job_once(self, job_type: str, now: Optional[datetime] = None, manual: bool = True) -> dict:
        if now is None:
            now = datetime.now()

        manual_warning = None
        if manual:
            manual_warning = self.calendar_service.build_manual_warning(now.strftime("%Y%m%d"))

        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(
                "SELECT job_id, job_name FROM scheduler_jobs WHERE job_type = ?",
                (job_type,),
            ).fetchone()

        if not row:
            return {"status": "error", "message": f"未知任务类型: {job_type}"}

        task_id = f"task_{job_type}_{uuid.uuid4().hex[:8]}"
        now_str = now.strftime("%Y-%m-%d %H:%M:%S")
        current_time = now.strftime("%H:%M")

        # 更新 last_run_at
        with self.sqlite_store.get_conn() as conn:
            conn.execute(
                "UPDATE scheduler_jobs SET last_run_at = ?, status = 'running', "
                "last_task_id = ? WHERE job_id = ?",
                (now_str, task_id, row["job_id"]),
            )

        # 通过 TaskRunner 异步启动
        success = self.task_runner.run_async(
            task_id=task_id,
            task_name=row["job_name"],
            lock_name=f"scheduler_{job_type}_{current_time}",
            target_fn=_scheduler_target_fn(
                sqlite_store=self.sqlite_store,
                duckdb_store=self.duckdb_store,
                job_type=job_type,
                job_id=row["job_id"],
                now=now,
            ),
            ttl_seconds=300,
        )

        if not success:
            with self.sqlite_store.get_conn() as conn:
                conn.execute(
                    "UPDATE scheduler_jobs SET status = 'failed' WHERE job_id = ?",
                    (row["job_id"],),
                )
            return {"status": "error", "task_id": task_id, "message": "获取锁失败"}

        result = {"status": "started", "task_id": task_id}
        if manual_warning:
            result["manual_warning"] = manual_warning
        return result

    def _update_next_run(self, job_id: str, next_run: Optional[str]):
        with self.sqlite_store.get_conn() as conn:
            conn.execute(
                "UPDATE scheduler_jobs SET next_run = ? WHERE job_id = ?",
                (next_run, job_id),
            )

def _scheduler_target_fn(sqlite_store, duckdb_store, job_type, job_id, now):
    def target(task_id, task_service, stop_event):
        task_service.append_task_log(task_id, f"定时任务 {job_type} 开始执行\n")
        task_service.append_task_event(
            task_id=task_id, stage="scheduler", level="info",
            title=f"定时任务触发: {job_type}",
            summary=f"任务 {job_type} 已由调度器自动触发")
        try:
            if duckdb_store is None:
                raise RuntimeError("DuckDBStore 未注入，无法执行定时业务任务")
            from hot_stock_agent.services.scheduler_dispatcher import SchedulerJobDispatcher
            dispatcher = SchedulerJobDispatcher(sqlite_store, duckdb_store)
            dispatcher.dispatch(job_type, task_id, task_service, stop_event, now=now)
        except Exception as exc:
            task_service.append_task_log(task_id, f"执行异常: {exc}\n")
            with sqlite_store.get_conn() as conn:
                conn.execute(
                    "UPDATE scheduler_jobs SET status = 'failed' WHERE job_id = ?",
                    (job_id,),
                )
            raise
        else:
            with sqlite_store.get_conn() as conn:
                conn.execute(
                    "UPDATE scheduler_jobs SET status = 'idle' WHERE job_id = ?",
                    (job_id,),
                )
    return target
