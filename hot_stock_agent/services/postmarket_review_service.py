from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Optional

from hot_stock_agent.services.daily_dashboard_service import DailyDashboardService
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.storage.sqlite_store import SQLiteStore


class PostmarketReviewService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def get_review(self, trade_date: Optional[str] = None) -> dict:
        trade_date = self._normalize_trade_date(trade_date)
        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(
                """
                SELECT *
                FROM postmarket_reviews
                WHERE trade_date = ?
                """,
                (trade_date,),
            ).fetchone()
        if not row:
            return {"trade_date": trade_date, "status": "missing", "review": None}
        return {"trade_date": trade_date, "status": row["status"], "review": self._row_to_review(row)}

    def generate_review(self, trade_date: Optional[str] = None, force: bool = False) -> dict:
        trade_date = self._normalize_trade_date(trade_date)
        existing = self.get_review(trade_date)
        if existing["review"] and not force:
            return {
                "trade_date": trade_date,
                "status": existing["status"],
                "created": False,
                "message": "已存在盘后复盘",
                "review": existing["review"],
            }

        dashboard = DailyDashboardService(self.sqlite_store, self.duckdb_store).get_dashboard(trade_date)
        summary = self._build_summary(dashboard)
        discipline = self._build_discipline(dashboard)
        next_day_focus = self._build_next_day_focus(dashboard)
        markdown = self._build_markdown(trade_date, summary, discipline, next_day_focus)
        data_status = dashboard.get("data_status", "partial")
        status = "success" if data_status == "success" else "partial"
        review_id = f"pmr_{trade_date}_{uuid.uuid4().hex[:8]}"
        generated_at = datetime.now().isoformat(timespec="seconds")

        with self.sqlite_store.get_conn() as conn:
            conn.execute(
                """
                INSERT INTO postmarket_reviews(
                    review_id, trade_date, status, data_status, source_dashboard_json,
                    summary_json, discipline_json, next_day_focus_json,
                    review_markdown, generated_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(trade_date) DO UPDATE SET
                    review_id = excluded.review_id,
                    status = excluded.status,
                    data_status = excluded.data_status,
                    source_dashboard_json = excluded.source_dashboard_json,
                    summary_json = excluded.summary_json,
                    discipline_json = excluded.discipline_json,
                    next_day_focus_json = excluded.next_day_focus_json,
                    review_markdown = excluded.review_markdown,
                    generated_at = excluded.generated_at,
                    updated_at = excluded.updated_at
                """,
                (
                    review_id,
                    trade_date,
                    status,
                    data_status,
                    json.dumps(dashboard, ensure_ascii=False),
                    json.dumps(summary, ensure_ascii=False),
                    json.dumps(discipline, ensure_ascii=False),
                    json.dumps(next_day_focus, ensure_ascii=False),
                    markdown,
                    generated_at,
                    generated_at,
                ),
            )

        review = self.get_review(trade_date)["review"]
        return {
            "trade_date": trade_date,
            "status": status,
            "created": True,
            "message": "盘后复盘已生成",
            "review": review,
        }

    def _build_summary(self, dashboard: dict) -> dict:
        premarket = dashboard.get("premarket") or {}
        plans = dashboard.get("plans") or {}
        positions = dashboard.get("positions") or {}
        sells = dashboard.get("sells") or {}
        strategy_memory = dashboard.get("strategy_memory") or {}
        return {
            "premarket_status": (dashboard.get("status_bar") or {}).get("premarket_status", "missing"),
            "total_candidates": premarket.get("total_candidates", 0),
            "core_count": premarket.get("core_count", 0),
            "backup_count": premarket.get("backup_count", 0),
            "watch_count": premarket.get("watch_count", 0),
            "planned_count": plans.get("planned_count", 0),
            "confirmed_count": plans.get("confirmed_count", 0),
            "cancelled_count": plans.get("cancelled_count", 0),
            "open_position_count": positions.get("open_count", 0),
            "unread_alert_count": positions.get("unread_alert_count", 0),
            "sell_trade_count": len(sells.get("items") or []),
            "closed_today_count": sells.get("closed_today_count", 0),
            "realized_pnl_today": sells.get("realized_pnl_today", 0.0),
            "t1_violation_count": sells.get("t1_violation_count", 0),
            "strategy_memory_status": strategy_memory.get("data_status", "missing"),
        }

    def _build_discipline(self, dashboard: dict) -> list[dict]:
        items: list[dict] = []
        premarket = dashboard.get("premarket") or {}
        plans = dashboard.get("plans") or {}
        positions = dashboard.get("positions") or {}
        sells = dashboard.get("sells") or {}
        strategy_memory = dashboard.get("strategy_memory") or {}

        if premarket.get("data_status") == "missing":
            items.append(self._discipline("high", "missing_premarket", "今日没有成功盘前流程，复盘可信度不足。"))
        if plans.get("planned_count", 0) > 0:
            items.append(self._discipline("high", "pending_buy_plan", f"还有 {plans['planned_count']} 个买入计划未确认或取消。"))
        if positions.get("unread_alert_count", 0) > 0:
            items.append(self._discipline("high", "unread_alert", f"还有 {positions['unread_alert_count']} 条未读持仓提醒。"))
        if sells.get("t1_violation_count", 0) > 0:
            items.append(self._discipline("high", "t1_violation", f"今日存在 {sells['t1_violation_count']} 条 T+1 风险卖出记录。"))
        for plan in plans.get("items") or []:
            if plan.get("source") == "upgrade_backup" and not plan.get("upgrade_reason"):
                items.append(self._discipline("medium", "backup_upgrade_without_reason", f"{plan.get('name')} 备选升级缺少理由。", plan.get("plan_id")))
        for sell in sells.get("items") or []:
            if not sell.get("reason") or not sell.get("discipline_tag"):
                items.append(self._discipline("medium", "sell_without_review_reason", f"{sell.get('name')} 卖出记录缺少原因或纪律标签。", sell.get("trade_id")))
        if strategy_memory.get("data_status") in ("partial", "error", "missing"):
            items.append(self._discipline("medium", "strategy_memory_not_ready", "策略记忆统计未处于完整成功状态。"))
        if not items and not sells.get("items") and not positions.get("unread_alert_count", 0):
            items.append(self._discipline("info", "quiet_day", "今日无明显纪律问题，以观察和复盘为主。"))
        return items

    def _build_next_day_focus(self, dashboard: dict) -> list[dict]:
        focus: list[dict] = []
        positions = dashboard.get("positions") or {}
        premarket = dashboard.get("premarket") or {}
        sells = dashboard.get("sells") or {}
        strategy_memory = dashboard.get("strategy_memory") or {}

        for position in positions.get("items") or []:
            focus.append({
                "focus_type": "position_watch",
                "priority": "high",
                "code": position.get("code"),
                "name": position.get("name"),
                "reason": "仍为 open 持仓，明天需继续按离场策略盯盘。",
            })
            if position.get("unread_alert_count", 0) > 0:
                focus.append({
                    "focus_type": "risk_follow_up",
                    "priority": "high",
                    "code": position.get("code"),
                    "name": position.get("name"),
                    "reason": "存在未读持仓提醒，明天开盘前需要先处理。",
                })
        for candidate in premarket.get("top_core") or []:
            if not candidate.get("has_buy_plan"):
                focus.append({
                    "focus_type": "core_candidate_review",
                    "priority": "medium",
                    "code": candidate.get("code"),
                    "name": candidate.get("name"),
                    "reason": "今日核心候选未生成买入计划，明天仅作复看，不构成买入建议。",
                })
        for sell in sells.get("items") or []:
            if (sell.get("realized_pnl") or 0) < 0:
                focus.append({
                    "focus_type": "loss_review",
                    "priority": "medium",
                    "code": sell.get("code"),
                    "name": sell.get("name"),
                    "reason": "今日卖出为亏损，需要复盘买入触发和离场纪律。",
                })
        if strategy_memory.get("data_status") in ("partial", "error", "missing"):
            focus.append({
                "focus_type": "strategy_memory_refresh",
                "priority": "medium",
                "code": None,
                "name": None,
                "reason": "策略记忆统计不完整，明天决策前建议先刷新统计。",
            })
        return focus

    def _build_markdown(self, trade_date: str, summary: dict, discipline: list[dict], focus: list[dict]) -> str:
        lines = [
            f"## {trade_date} 盘后复盘",
            "",
            "### 今日摘要",
            f"- 盘前状态：{summary['premarket_status']}，候选总数：{summary['total_candidates']}。",
            f"- 买入计划：待确认 {summary['planned_count']}，已确认 {summary['confirmed_count']}，已取消 {summary['cancelled_count']}。",
            f"- 当前持仓：{summary['open_position_count']}，未读提醒：{summary['unread_alert_count']}。",
            f"- 今日卖出：{summary['sell_trade_count']} 笔，已平仓：{summary['closed_today_count']}，真实盈亏：{summary['realized_pnl_today']}。",
            f"- T+1 风险记录：{summary['t1_violation_count']}。",
            "",
            "### 纪律提醒",
        ]
        lines.extend([f"- [{item['level']}] {item['message']}" for item in discipline])
        lines.extend(["", "### 明日关注"])
        if focus:
            lines.extend([f"- [{item['priority']}] {item['name'] or '系统'}：{item['reason']}" for item in focus])
        else:
            lines.append("- 暂无明确关注项。")
        lines.extend(["", "本复盘仅用于交易辅助和纪律追踪，不构成自动买卖指令。"])
        return "\n".join(lines)

    @staticmethod
    def _discipline(level: str, item_type: str, message: str, related_id: str | None = None) -> dict:
        return {"level": level, "type": item_type, "message": message, "related_id": related_id}

    @staticmethod
    def _normalize_trade_date(trade_date: Optional[str]) -> str:
        value = trade_date or datetime.now().strftime("%Y%m%d")
        if len(value) != 8 or not value.isdigit():
            raise ValueError("trade_date 必须使用 YYYYMMDD 格式")
        return value

    @staticmethod
    def _row_to_review(row) -> dict:
        return {
            "review_id": row["review_id"],
            "trade_date": row["trade_date"],
            "status": row["status"],
            "data_status": row["data_status"],
            "summary": json.loads(row["summary_json"]),
            "discipline": json.loads(row["discipline_json"]),
            "next_day_focus": json.loads(row["next_day_focus_json"]),
            "review_markdown": row["review_markdown"],
            "generated_at": row["generated_at"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
