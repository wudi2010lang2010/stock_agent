from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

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

    def __init__(self, sqlite_store: SQLiteStore, task_runner):
        self.sqlite_store = sqlite_store
        self.task_runner = task_runner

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

    def tick(self, now: Optional[datetime] = None) -> list[dict]:
        if not self.is_enabled():
            return []

        if now is None:
            now = datetime.now()

        current_time = now.strftime("%H:%M")
        triggered = []

        jobs = self.list_jobs()
        for job in jobs:
            try:
                if not job.get("enabled"):
                    continue
                next_run = job.get("next_run")
                if not next_run:
                    # 首次启动：检查当前时间是否正好等于某个到点时间
                    candidate = self.compute_next_run(job["job_type"], now=now, include_current=True)
                    if candidate:
                        self._update_next_run(job["job_id"], candidate)
                        if candidate <= current_time:
                            next_run = candidate

                if next_run and next_run <= current_time:
                    result = self.run_job_once(job["job_type"], now=now)
                    triggered.append({
                        "job_type": job["job_type"],
                        "job_name": job["job_name"],
                        "task_id": result.get("task_id"),
                        "status": result.get("status"),
                    })

                    # 计算下一次运行；None 表示今天已无到点，设为 23:59 防止重复触发
                    next_run = self.compute_next_run(job["job_type"], now=now) or "23:59"
                    self._update_next_run(job["job_id"], next_run)
            except Exception as exc:
                print(f"[Scheduler] 任务 {job.get('job_type')} tick 异常: {exc}")
                continue

        return triggered

    def run_job_once(self, job_type: str, now: Optional[datetime] = None) -> dict:
        if now is None:
            now = datetime.now()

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
                job_type=job_type,
                job_id=row["job_id"],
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

        return {"status": "started", "task_id": task_id}

    def _update_next_run(self, job_id: str, next_run: Optional[str]):
        with self.sqlite_store.get_conn() as conn:
            conn.execute(
                "UPDATE scheduler_jobs SET next_run = ? WHERE job_id = ?",
                (next_run, job_id),
            )

def _scheduler_target_fn(sqlite_store, job_type, job_id):
    def target(task_id, task_service, stop_event):
        task_service.append_task_log(task_id, f"定时任务 {job_type} 开始执行\n")
        task_service.append_task_event(
            task_id=task_id, stage="scheduler", level="info",
            title=f"定时任务触发: {job_type}",
            summary=f"任务 {job_type} 已由调度器自动触发")
        try:
            # 各任务类型的实际执行逻辑由 P7.5-C 盘中和新闻服务补充
            # 当前阶段只验证调度框架能正确拉起任务
            task_service.append_task_log(task_id, "调度框架验证: 任务已成功拉起\n")
        except Exception as exc:
            task_service.append_task_log(task_id, f"执行异常: {exc}\n")
        finally:
            with sqlite_store.get_conn() as conn:
                conn.execute(
                    "UPDATE scheduler_jobs SET status = 'idle' WHERE job_id = ?",
                    (job_id,),
                )
    return target
