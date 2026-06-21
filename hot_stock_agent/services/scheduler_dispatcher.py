from __future__ import annotations

import json
from datetime import datetime

from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.storage.sqlite_store import SQLiteStore


class SchedulerJobDispatcher:
    """把定时任务类型映射到真实业务服务，避免“只记日志即成功”。"""

    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def dispatch(self, job_type, task_id, task_service, stop_event, now=None):
        now = now or datetime.now()
        handlers = {
            "data_gap_check": self._run_data_gap_check,
            "sync_check": self._run_sync_check,
            "premarket": self._run_premarket,
            "intraday_check": self._run_intraday_check,
            "cls_news_radar": self._run_cls_news_radar,
            "strategy_memory_sync": self._run_strategy_memory_sync,
            "postmarket_review": self._run_postmarket_review,
        }
        handler = handlers.get(job_type)
        if handler is None:
            raise ValueError(f"未知定时任务类型: {job_type}")

        result = handler(task_id, task_service, stop_event, now)
        summary = json.dumps(result or {"status": "success"}, ensure_ascii=False, default=str)
        task_service.append_task_log(task_id, f"定时业务执行结果: {summary}\n")
        task_service.append_task_event(
            task_id=task_id,
            stage="scheduler_dispatch",
            level="info",
            title=f"定时任务完成: {job_type}",
            summary=summary[:500],
        )
        return result

    def _run_intraday_check(self, task_id, task_service, stop_event, now):
        from hot_stock_agent.services.intraday_radar_service import IntradayRadarService

        return IntradayRadarService(self.sqlite_store, self.duckdb_store).run_checkpoint(
            trade_date=now.strftime("%Y%m%d"),
            time_label=now.strftime("%H%M"),
        )

    def _run_cls_news_radar(self, task_id, task_service, stop_event, now):
        from hot_stock_agent.services.cls_news_radar_service import ClsNewsRadarService

        return ClsNewsRadarService(self.sqlite_store, self.duckdb_store).run_window_analysis(
            trade_date=now.strftime("%Y%m%d"),
            time_label=now.strftime("%H%M"),
        )

    def _run_premarket(self, task_id, task_service, stop_event, now):
        from hot_stock_agent.services.premarket_service import PremarketService

        PremarketService(self.duckdb_store).run_premarket_task(
            task_id, task_service, stop_event, trade_date=now.strftime("%Y%m%d")
        )
        return {"status": "success", "trade_date": now.strftime("%Y%m%d")}

    def _run_strategy_memory_sync(self, task_id, task_service, stop_event, now):
        from hot_stock_agent.services.strategy_memory_service import StrategyMemoryService
        from hot_stock_agent.services.strategy_metrics_service import StrategyMetricsService
        from hot_stock_agent.services.strategy_outcome_service import StrategyOutcomeService

        memory = StrategyMemoryService(self.sqlite_store, self.duckdb_store).sync_memory_items()
        outcomes = StrategyOutcomeService(self.sqlite_store, self.duckdb_store).compute_due_outcomes()
        metrics = StrategyMetricsService(self.sqlite_store, self.duckdb_store).rebuild_metrics(
            metric_date=now.strftime("%Y%m%d")
        )
        return {"status": "success", "memory": memory, "outcomes": outcomes, "metrics": metrics}

    def _run_postmarket_review(self, task_id, task_service, stop_event, now):
        from hot_stock_agent.services.postmarket_review_service import PostmarketReviewService

        return PostmarketReviewService(self.sqlite_store, self.duckdb_store).generate_review(
            trade_date=now.strftime("%Y%m%d"),
            force=True,
        )

    def _run_sync_check(self, task_id, task_service, stop_event, now):
        with self.sqlite_store.get_conn() as conn:
            token = conn.execute(
                "SELECT value FROM app_settings WHERE key='tushare_token'"
            ).fetchone()
            progress = conn.execute(
                "SELECT last_sync_date, status, updated_at FROM sync_progress "
                "WHERE sync_key='daily_quotes_sync'"
            ).fetchone()
        return {
            "status": "success",
            "data_status": "success" if token and token["value"].strip() else "unavailable",
            "token_configured": bool(token and token["value"].strip()),
            "sync_progress": dict(progress) if progress else None,
        }

    def _run_data_gap_check(self, task_id, task_service, stop_event, now):
        with self.duckdb_store.get_conn(write_mode=False) as conn:
            row = conn.execute(
                "SELECT MIN(trade_date), MAX(trade_date), COUNT(DISTINCT trade_date), COUNT(*) "
                "FROM daily_quotes"
            ).fetchone()
        synced_days = int(row[2] or 0)
        return {
            "status": "success",
            "data_status": "partial" if synced_days else "unavailable",
            "message": "轻检查仅报告本地行情覆盖范围；未接交易日历时不伪造缺口结论。",
            "start_date": row[0],
            "end_date": row[1],
            "synced_days": synced_days,
            "quote_rows": int(row[3] or 0),
        }
