import os
import time
import threading
import traceback
from datetime import datetime, timedelta
from typing import Callable, Any
from hot_stock_agent.storage.sqlite_store import SQLiteStore

class TaskService:
    def __init__(self, sqlite_store: SQLiteStore = None):
        self.store = sqlite_store or SQLiteStore()

    def acquire_lock(self, lock_name: str, task_id: str, ttl_seconds: int = 60) -> bool:
        """
        抢占任务锁。如果锁已过期，则执行 Stale 锁自愈，强行清除抢占。
        """
        now = datetime.now()
        now_str = now.strftime("%Y-%m-%d %H:%M:%S")
        expires_at = now + timedelta(seconds=ttl_seconds)
        expires_at_str = expires_at.strftime("%Y-%m-%d %H:%M:%S")

        with self.store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM task_locks WHERE lock_name = ?", (lock_name,))
            lock = cursor.fetchone()

            if lock is None:
                cursor.execute("""
                    INSERT INTO task_locks (lock_name, task_id, acquired_at, expires_at, last_heartbeat_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (lock_name, task_id, now_str, expires_at_str, now_str))
                return True

            lock_task_id = lock["task_id"]
            if lock_task_id == task_id:
                cursor.execute("""
                    UPDATE task_locks
                    SET expires_at = ?, last_heartbeat_at = ?
                    WHERE lock_name = ? AND task_id = ?
                """, (expires_at_str, now_str, lock_name, task_id))
                return True

            lock_expires_str = lock["expires_at"]
            lock_heartbeat_str = lock["last_heartbeat_at"]
            try:
                lock_expires = datetime.strptime(lock_expires_str, "%Y-%m-%d %H:%M:%S")
                lock_heartbeat = datetime.strptime(lock_heartbeat_str, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                lock_expires = now - timedelta(seconds=1)
                lock_heartbeat = now - timedelta(seconds=60)

            is_expired = now > lock_expires
            no_heartbeat = now - lock_heartbeat > timedelta(seconds=30)

            if is_expired and no_heartbeat:
                print(f"[TaskLock] 检测到 stale 锁: {lock_name} (由任务 {lock_task_id} 持有，于 {lock_expires_str} 过期)。开始执行自愈抢占...")
                
                cursor.execute("""
                    UPDATE task_runs
                    SET status = 'interrupted',
                        error_message = '任务长时间无响应且锁超时，被新任务抢占中断。',
                        updated_at = ?
                    WHERE task_id = ? AND status IN ('running', 'pending')
                """, (now_str, lock_task_id))
                
                cursor.execute("DELETE FROM task_locks WHERE lock_name = ?", (lock_name,))
                cursor.execute("""
                    INSERT INTO task_locks (lock_name, task_id, acquired_at, expires_at, last_heartbeat_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (lock_name, task_id, now_str, expires_at_str, now_str))
                return True

            return False

    def release_lock(self, lock_name: str, task_id: str):
        with self.store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM task_locks WHERE lock_name = ? AND task_id = ?",
                (lock_name, task_id)
            )

    def heartbeat(self, lock_name: str, task_id: str, ttl_seconds: int = 60) -> bool:
        now = datetime.now()
        now_str = now.strftime("%Y-%m-%d %H:%M:%S")
        expires_at = now + timedelta(seconds=ttl_seconds)
        expires_at_str = expires_at.strftime("%Y-%m-%d %H:%M:%S")

        with self.store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE task_locks
                SET expires_at = ?, last_heartbeat_at = ?
                WHERE lock_name = ? AND task_id = ?
            """, (expires_at_str, now_str, lock_name, task_id))
            return cursor.rowcount > 0

    def get_active_lock(self, lock_name: str) -> dict | None:
        with self.store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM task_locks WHERE lock_name = ?", (lock_name,))
            lock = cursor.fetchone()
            if lock:
                return dict(lock)
            return None

    # --- 任务运行记录管理 ---

    def create_task_run(self, task_id: str, task_name: str, task_type: str = "unknown") -> None:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO task_runs (task_id, task_type, task_name, status, progress, logs, created_at, updated_at)
                VALUES (?, ?, ?, 'pending', 0, '', ?, ?)
            """, (task_id, task_type, task_name, now_str, now_str))

    def update_task_progress(self, task_id: str, progress: int, status: str, error_message: str = None) -> None:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.store.get_conn() as conn:
            cursor = conn.cursor()
            if error_message:
                cursor.execute("""
                    UPDATE task_runs
                    SET progress = ?, status = ?, error_message = ?, updated_at = ?
                    WHERE task_id = ?
                """, (progress, status, error_message, now_str, task_id))
            else:
                cursor.execute("""
                    UPDATE task_runs
                    SET progress = ?, status = ?, updated_at = ?
                    WHERE task_id = ?
                """, (progress, status, now_str, task_id))

    def append_task_log(self, task_id: str, log_line: str) -> None:
        now_str = datetime.now().strftime("[%H:%M:%S] ")
        full_line = f"{now_str}{log_line}\n"
        with self.store.get_conn() as conn:
            cursor = conn.cursor()
            # 使用 SQLite 的 sqlite3.Row 或直接操作进行字符串增量追加
            cursor.execute("SELECT logs FROM task_runs WHERE task_id = ?", (task_id,))
            row = cursor.fetchone()
            current_logs = row["logs"] if row else ""
            new_logs = current_logs + full_line
            cursor.execute(
                "UPDATE task_runs SET logs = ?, updated_at = ? WHERE task_id = ?",
                (new_logs, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), task_id)
            )

    def get_task_status(self, task_id: str) -> dict | None:
        with self.store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM task_runs WHERE task_id = ?", (task_id,))
            row = cursor.fetchone()
            if row:
                return dict(row)
            return None

    def append_task_event(
        self,
        task_id: str,
        stage: str,
        level: str,
        title: str,
        summary: str,
        metrics: dict = None,
        raw_ref: str = None,
    ) -> str:
        """写入结构化任务日志的轻量包装（委托 TaskEventService）。"""
        from hot_stock_agent.services.task_event_service import TaskEventService
        svc = TaskEventService(self.store)
        return svc.append_event(
            task_id=task_id,
            stage=stage,
            level=level,
            title=title,
            summary=summary,
            metrics=metrics,
            raw_ref=raw_ref,
        )

    def is_task_cancelled(self, task_id: str) -> bool:
        """检查任务是否被用户暂停/取消"""
        status = self.get_task_status(task_id)
        if status and status["status"] in ("cancelled", "paused"):
            return True
        return False


class TaskRunner:
    """
    轻量级进程内后台任务运行器，支持多线程执行与心跳自愈锁管理。
    """
    def __init__(self, task_service: TaskService = None):
        self.service = task_service or TaskService()
        self._executor_thread = None

    def run_async(
        self, 
        task_id: str, 
        task_name: str, 
        lock_name: str, 
        target_fn: Callable[[str, TaskService, threading.Event], Any],
        ttl_seconds: int = 60
    ) -> bool:
        """
        异步拉起线程执行目标任务，自动获取并维持锁。
        """
        # 1. 创建任务运行日志
        self.service.create_task_run(task_id, task_name)
        
        # 2. 尝试获取锁
        if not self.service.acquire_lock(lock_name, task_id, ttl_seconds):
            msg = f"无法获取锁 [{lock_name}]，可能另一个实例正在运行。"
            self.service.update_task_progress(task_id, 0, "failed", msg)
            self.service.append_task_log(task_id, f"ERROR: {msg}")
            return False

        self.service.update_task_progress(task_id, 0, "running")
        self.service.append_task_log(task_id, f"任务启动: {task_name} (Lock: {lock_name})")

        # 3. 准备启动执行线程
        stop_heartbeat = threading.Event()
        
        def heartbeat_worker():
            # 心跳维持循环
            while not stop_heartbeat.is_set():
                # wait() 返回 True 表示事件被 set 了，需要退场；返回 False 表示超时 10 秒
                if stop_heartbeat.wait(10):
                    break
                try:
                    self.service.heartbeat(lock_name, task_id, ttl_seconds)
                except Exception as e:
                    print(f"[TaskRunner] 心跳失败: {e}")

        def thread_target():
            # 开启心跳线程
            hb_thread = threading.Thread(target=heartbeat_worker, daemon=True)
            hb_thread.start()

            try:
                # 执行具体业务函数
                # 业务函数内部应定期调用 service.is_task_cancelled(task_id) 检查退出
                target_fn(task_id, self.service, stop_heartbeat)
                
                # 再次确认是否属于中途退出
                if self.service.is_task_cancelled(task_id):
                    self.service.update_task_progress(task_id, 100, "interrupted", "用户中止了该任务。")
                    self.service.append_task_log(task_id, "INFO: 任务被用户中止，完美退场。")
                else:
                    self.service.update_task_progress(task_id, 100, "success")
                    self.service.append_task_log(task_id, "SUCCESS: 任务全部完成，顺利关闭。")
            except Exception as e:
                err_msg = traceback.format_exc()
                self.service.update_task_progress(task_id, 100, "failed", str(e))
                self.service.append_task_log(task_id, f"CRITICAL ERROR: {str(e)}\n{err_msg}")
            finally:
                # 1. 终止心跳
                stop_heartbeat.set()
                hb_thread.join(timeout=2)
                # 2. 释放锁
                self.service.release_lock(lock_name, task_id)

        # 启动主执行守护线程
        self._executor_thread = threading.Thread(target=thread_target, daemon=True)
        self._executor_thread.start()
        return True
