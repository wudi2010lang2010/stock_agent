from __future__ import annotations

import os
import shutil
import uuid
from datetime import datetime

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


class MaintenanceService:
    CONFIRM_TEXT = "清空测试交易数据"

    ALLOWED_CLEAR_TABLES = [
        "buy_plans",
        "trades",
        "positions",
        "exit_strategies",
        "alerts",
        "postmarket_reviews",
        "ai_reviews",
    ]

    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore, backup_dir: str = None):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store
        self.backup_dir = backup_dir or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "data", "backups"
        )

    def preview_clear_trading_data(self) -> dict:
        preview = {}
        with self.sqlite_store.get_conn() as conn:
            for table in self.ALLOWED_CLEAR_TABLES:
                try:
                    count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                except Exception:
                    count = 0
                preview[table] = count
        return preview

    def clear_test_trading_data(self, confirm_text: str) -> dict:
        if confirm_text != self.CONFIRM_TEXT:
            raise ValueError("确认文字不匹配，必须输入：清空测试交易数据")

        os.makedirs(self.backup_dir, exist_ok=True)
        backup_id = f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        backup_path = os.path.join(self.backup_dir, f"{backup_id}.db")
        sqlite_path = self.sqlite_store.db_path
        trade_date = datetime.now().strftime("%Y%m%d")

        # 复制 SQLite 文件作为备份，失败立即返回
        try:
            shutil.copy2(sqlite_path, backup_path)
            file_size = os.path.getsize(backup_path)
        except Exception as exc:
            return {"status": "error", "message": f"备份失败: {exc}"}

        # 清空允许的表 — 全成全败：单事务，任一失败则回滚
        cleared_count = 0
        delete_error: dict | None = None
        with self.sqlite_store.get_conn() as conn:
            try:
                conn.execute("BEGIN")
                for table in self.ALLOWED_CLEAR_TABLES:
                    result = conn.execute(f"DELETE FROM {table}")
                    cleared_count += result.rowcount if result.rowcount else 0
                conn.execute("COMMIT")
            except Exception as exc:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
                delete_error = {
                    "table": "unknown",
                    "error": str(exc),
                }

        # 无论成功与否，记录备份信息（可追溯）
        with self.sqlite_store.get_conn() as backup_conn:
            backup_conn.execute(
                """
                INSERT INTO maintenance_backups (
                    backup_id, trade_date, backup_path, file_size,
                    tables_cleared, rows_deleted
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    backup_id,
                    trade_date,
                    backup_path,
                    file_size,
                    ",".join(self.ALLOWED_CLEAR_TABLES),
                    cleared_count,
                ),
            )

        if delete_error:
            raise RuntimeError(f"清空交易数据失败: {delete_error['error']}（已回滚，备份: {backup_path}）")

        return {
            "status": "success",
            "backup_id": backup_id,
            "backup_path": backup_path,
            "tables_cleared": self.ALLOWED_CLEAR_TABLES,
            "rows_deleted": cleared_count,
            "message": f"已清空 {cleared_count} 条测试交易数据，备份保存至 {backup_path}",
        }

    def recompute_statistics(self, task_runner=None) -> dict:
        """通过 TaskRunner 异步执行统计重算。task_runner 为 None 时抛 RuntimeError，由 API 层返回 503。"""
        if task_runner is None:
            raise RuntimeError("TaskRunner 不可用，无法启动异步重算任务。")

        task_id = f"task_recompute_{uuid.uuid4().hex[:8]}"

        success = task_runner.run_async(
            task_id=task_id,
            task_name="统计重算",
            lock_name="maintenance_recompute",
            target_fn=_recompute_target_fn(sqlite_store=self.sqlite_store, duckdb_store=self.duckdb_store),
            ttl_seconds=120,
        )

        if not success:
            raise RuntimeError("无法获取任务锁，可能已有重算任务在运行。")

        return {"status": "started", "task_id": task_id, "message": "统计重算任务已启动，将在后台执行。"}


def _recompute_target_fn(sqlite_store, duckdb_store):
    """返回闭包，让 TaskRunner.run_async 调用"""
    def target(task_id, task_service, stop_event):
        task_service.append_task_event(
            task_id=task_id, stage="recompute", level="info",
            title="重算开始", summary="后台任务已启动")
        _run_recompute_logic(task_id, task_service, stop_event, sqlite_store, duckdb_store)
    return target


def _run_recompute_logic(task_id, task_service, stop_event, sqlite_store, duckdb_store):
    from hot_stock_agent.services.strategy_memory_service import StrategyMemoryService
    from hot_stock_agent.services.strategy_metrics_service import StrategyMetricsService

    task_service.append_task_log(task_id, "开始执行策略记忆同步...\n")

    sms = StrategyMemoryService(sqlite_store, duckdb_store)
    sync_result = sms.sync_memory_items()

    task_service.append_task_event(
        task_id=task_id, stage="strategy_sync", level="info",
        title="策略记忆同步完成",
        summary=f"新建 {sync_result.get('items_created', 0)}, 更新 {sync_result.get('items_updated', 0)}",
        metrics=sync_result)

    if stop_event.is_set():
        return

    task_service.append_task_log(task_id, "开始重建策略指标...\n")

    sms_metrics = StrategyMetricsService(sqlite_store, duckdb_store)
    met_result = sms_metrics.rebuild_metrics()

    task_service.append_task_event(
        task_id=task_id, stage="metrics_rebuild", level="info",
        title="指标重建完成",
        summary=f"写入 {met_result.get('metrics_written', 0)} 组",
        metrics=met_result)

    summary = (
        f"策略记忆同步: {sync_result.get('items_created', 0)} 新建, "
        f"{sync_result.get('items_updated', 0)} 更新; "
        f"指标重建: {met_result.get('metrics_written', 0)} 组"
    )
    task_service.append_task_log(task_id, summary + "\n")
    task_service.append_task_event(
        task_id=task_id, stage="recompute", level="info",
        title="重算完成", summary=summary)
