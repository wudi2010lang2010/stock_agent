from __future__ import annotations

from datetime import datetime
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


class DailyDashboardService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def get_dashboard(self, trade_date: Optional[str] = None) -> dict:
        trade_date = trade_date or datetime.now().strftime("%Y%m%d")
        generated_at = datetime.now().isoformat(timespec="seconds")

        status_bar = self._build_status_bar(trade_date)
        premarket = self._build_premarket(trade_date)
        plans = self._build_plans(trade_date)
        positions = self._build_positions()
        sells = self._build_sells(trade_date)
        strategy_memory = self._build_strategy_memory()
        discipline = self._build_discipline(sells=sells, plans=plans)
        next_actions = self._build_next_actions(
            premarket=premarket,
            plans=plans,
            positions=positions,
            sells=sells,
            discipline=discipline,
        )

        section_statuses = [
            status_bar.get("data_status"),
            premarket.get("data_status"),
            plans.get("data_status"),
            positions.get("data_status"),
            sells.get("data_status"),
            strategy_memory.get("data_status"),
            discipline.get("data_status"),
        ]
        data_status = "partial" if any(s in ("partial", "error", "missing") for s in section_statuses) else "success"

        return {
            "trade_date": trade_date,
            "generated_at": generated_at,
            "data_status": data_status,
            "status_bar": status_bar,
            "premarket": premarket,
            "plans": plans,
            "positions": positions,
            "sells": sells,
            "strategy_memory": strategy_memory,
            "discipline": discipline,
            "next_actions": next_actions,
        }

    def _build_status_bar(self, trade_date: str) -> dict:
        with self.sqlite_store.get_conn() as conn:
            run = conn.execute("""
                SELECT run_id, status, finished_at
                FROM workflow_runs
                WHERE trade_date = ? AND workflow_type = 'premarket'
                ORDER BY finished_at DESC, started_at DESC
                LIMIT 1
            """, (trade_date,)).fetchone()
            sync = conn.execute("""
                SELECT last_sync_date, status, updated_at
                FROM sync_progress
                WHERE sync_key = 'daily_quotes_sync'
            """).fetchone()
            open_count = conn.execute("SELECT COUNT(*) AS n FROM positions WHERE status = 'open'").fetchone()["n"]
            unread_count = conn.execute("SELECT COUNT(*) AS n FROM alerts WHERE is_read = 0").fetchone()["n"]
            closed_today = conn.execute("""
                SELECT COUNT(*) AS n
                FROM positions
                WHERE status = 'closed' AND substr(closed_at, 1, 10) = ?
            """, (self._date_dash(trade_date),)).fetchone()["n"]

        return {
            "trade_date": trade_date,
            "premarket_status": run["status"] if run else "missing",
            "latest_premarket_run_id": run["run_id"] if run else None,
            "sync_status": sync["status"] if sync else "missing",
            "last_sync_date": sync["last_sync_date"] if sync else None,
            "open_position_count": open_count,
            "unread_alert_count": unread_count,
            "closed_today_count": closed_today,
            "data_status": "success" if run else "missing",
        }

    def _build_premarket(self, trade_date: str) -> dict:
        try:
            with self.sqlite_store.get_conn() as conn:
                run = conn.execute("""
                    SELECT run_id
                    FROM workflow_runs
                    WHERE trade_date = ? AND workflow_type = 'premarket' AND status = 'success'
                    ORDER BY finished_at DESC
                    LIMIT 1
                """, (trade_date,)).fetchone()
            if not run:
                return {
                    "run_id": None,
                    "total_candidates": 0,
                    "core_count": 0,
                    "backup_count": 0,
                    "watch_count": 0,
                    "top_core": [],
                    "data_status": "missing",
                    "message": "尚未找到成功的盘前流程",
                }

            with self.duckdb_store.get_conn(write_mode=False) as duck_conn:
                rows = duck_conn.execute("""
                    SELECT code, name, total_score, candidate_bucket, snapshot_id,
                           dragon_type, dragon_confidence, trade_plan_json
                    FROM strategy_snapshots
                    WHERE trade_date = ? AND run_id = ?
                    ORDER BY total_score DESC
                """, (trade_date, run["run_id"])).fetchall()

            top_core = []
            counts = {"core_1_3": 0, "backup_4_10": 0, "watch_11_20": 0}
            plan_map = self._plan_map_by_snapshot()
            for idx, row in enumerate(rows, start=1):
                bucket = row[3] or "unknown"
                if bucket in counts:
                    counts[bucket] += 1
                if bucket == "core_1_3":
                    plan = plan_map.get(row[4])
                    top_core.append({
                        "rank": idx,
                        "code": row[0],
                        "name": row[1],
                        "score": row[2],
                        "candidate_bucket": bucket,
                        "snapshot_id": row[4],
                        "has_buy_plan": plan is not None,
                        "has_confirmed_buy": bool(plan and plan.get("status") == "confirmed"),
                        "dragon_type": row[5] if len(row) > 5 else None,
                        "dragon_confidence": row[6] if len(row) > 6 else None,
                        "trade_plan_json": row[7] if len(row) > 7 else None,
                    })

            return {
                "run_id": run["run_id"],
                "total_candidates": len(rows),
                "core_count": counts["core_1_3"],
                "backup_count": counts["backup_4_10"],
                "watch_count": counts["watch_11_20"],
                "top_core": top_core,
                "data_status": "success" if rows else "empty",
            }
        except Exception as exc:
            return {
                "run_id": None,
                "total_candidates": 0,
                "core_count": 0,
                "backup_count": 0,
                "watch_count": 0,
                "top_core": [],
                "data_status": "error",
                "message": f"盘前数据读取失败: {exc}",
            }

    def _build_plans(self, trade_date: str) -> dict:
        with self.sqlite_store.get_conn() as conn:
            rows = [dict(row) for row in conn.execute("""
                SELECT bp.*,
                       p.position_id AS position_id
                FROM buy_plans bp
                LEFT JOIN positions p ON bp.source_snapshot_id = p.source_snapshot_id
                WHERE substr(bp.planned_at, 1, 10) = ?
                ORDER BY bp.planned_at DESC
            """, (self._date_dash(trade_date),)).fetchall()]

        return {
            "planned_count": sum(1 for r in rows if r.get("status") == "planned"),
            "confirmed_count": sum(1 for r in rows if r.get("status") == "confirmed"),
            "cancelled_count": sum(1 for r in rows if r.get("status") == "cancelled"),
            "core_plan_count": sum(1 for r in rows if r.get("source") == "core_candidate"),
            "backup_plan_count": sum(1 for r in rows if r.get("source") == "upgrade_backup"),
            "items": rows,
            "data_status": "success" if rows else "empty",
        }

    def _build_positions(self) -> dict:
        with self.sqlite_store.get_conn() as conn:
            rows = [dict(row) for row in conn.execute("""
                SELECT p.*,
                       es.stop_loss_pct, es.target_profit_pct, es.trailing_trigger_pct,
                       es.trailing_drawdown_pct,
                       (SELECT alert_type FROM alerts WHERE position_id = p.position_id ORDER BY trigger_time DESC LIMIT 1) AS latest_alert_type,
                       (SELECT message FROM alerts WHERE position_id = p.position_id ORDER BY trigger_time DESC LIMIT 1) AS latest_alert_message,
                       (SELECT COUNT(*) FROM alerts WHERE position_id = p.position_id AND is_read = 0) AS unread_alert_count
                FROM positions p
                LEFT JOIN exit_strategies es ON p.position_id = es.position_id
                WHERE p.status = 'open'
                ORDER BY p.opened_at DESC
            """).fetchall()]

        total_unrealized = 0.0
        unread = 0
        risk_count = 0
        for row in rows:
            cost = row.get("cost_price") or 0
            current = row.get("current_price") or 0
            qty = row.get("quantity") or 0
            row["return_pct"] = round((current - cost) / cost * 100, 2) if cost else 0.0
            row["unrealized_pnl"] = round((current - cost) * qty, 2)
            total_unrealized += row["unrealized_pnl"]
            unread += row.get("unread_alert_count") or 0
            if row.get("latest_alert_type"):
                risk_count += 1

        return {
            "open_count": len(rows),
            "total_unrealized_pnl": round(total_unrealized, 2),
            "unread_alert_count": unread,
            "risk_count": risk_count,
            "items": rows,
            "data_status": "success" if rows else "empty",
        }

    def _build_sells(self, trade_date: str) -> dict:
        with self.sqlite_store.get_conn() as conn:
            sell_trades = [dict(row) for row in conn.execute("""
                SELECT t.trade_id, t.position_id, t.code, t.name, t.price, t.quantity,
                       t.trade_time, t.amount, t.realized_pnl, t.return_pct,
                       t.discipline_tag, t.is_t1_compliant, t.holding_days, t.reason,
                       p.status AS position_status
                FROM trades t
                LEFT JOIN positions p ON t.position_id = p.position_id
                WHERE t.side = 'sell' AND substr(t.trade_time, 1, 10) = ?
                ORDER BY t.trade_time DESC
            """, (self._date_dash(trade_date),)).fetchall()]

            closed_today = conn.execute("""
                SELECT COUNT(*) AS n
                FROM positions
                WHERE status = 'closed' AND substr(closed_at, 1, 10) = ?
            """, (self._date_dash(trade_date),)).fetchone()["n"]

            realized_pnl_today = round(sum(r.get("realized_pnl") or 0 for r in sell_trades), 2)
            t1_violation_count = sum(1 for r in sell_trades if r.get("is_t1_compliant") == 0)

        return {
            "closed_today_count": closed_today,
            "realized_pnl_today": realized_pnl_today,
            "t1_violation_count": t1_violation_count,
            "items": sell_trades,
            "data_status": "success" if sell_trades else "empty",
        }

    def _build_strategy_memory(self) -> dict:
        try:
            from hot_stock_agent.services.strategy_metrics_service import StrategyMetricsService

            data = StrategyMetricsService(self.sqlite_store, self.duckdb_store).get_metrics_dashboard(
                window_name="1m",
                horizon_days=5,
            )
            summary = data.get("summary") or {}
            return {
                "window": data.get("window", "1m"),
                "horizon_days": data.get("horizon_days", 5),
                "real_trade_summary": data.get("real_trade_summary") or {},
                "real_trade_groups": data.get("real_trade_groups") or [],
                "sample_count": summary.get("sample_count", 0),
                "success_count": summary.get("success_count", 0),
                "data_status": data.get("data_status", "success"),
            }
        except Exception as exc:
            return {
                "window": "1m",
                "horizon_days": 5,
                "real_trade_summary": {},
                "real_trade_groups": [],
                "sample_count": 0,
                "success_count": 0,
                "data_status": "error",
                "message": f"策略记忆读取失败: {exc}",
            }

    def _build_discipline(self, sells: dict, plans: dict) -> dict:
        items = []
        if sells.get("t1_violation_count", 0) > 0:
            items.append({
                "level": "warning",
                "type": "t1_violation",
                "message": f"今日存在 {sells['t1_violation_count']} 条同日卖出记录，请确认是否为测试或纪律外操作。",
                "related_id": None,
            })
        for plan in plans.get("items", []):
            if plan.get("source") == "upgrade_backup" and not plan.get("upgrade_reason"):
                items.append({
                    "level": "warning",
                    "type": "backup_upgrade_without_reason",
                    "message": f"{plan.get('name')} 备选升级缺少理由，请补充复盘。",
                    "related_id": plan.get("plan_id"),
                })
        return {"items": items, "data_status": "success"}

    def _build_next_actions(self, premarket: dict, plans: dict, positions: dict, sells: dict, discipline: dict) -> list[dict]:
        actions = []
        if premarket.get("data_status") == "missing":
            actions.append({
                "priority": "high",
                "action_type": "run_premarket",
                "title": "今日尚无成功盘前流程，请先运行盘前决策。",
                "target_tab": "premarket",
            })
        if plans.get("planned_count", 0) > 0:
            actions.append({
                "priority": "high",
                "action_type": "confirm_or_cancel_plans",
                "title": f"还有 {plans['planned_count']} 个买入计划待确认或取消。",
                "target_tab": "ledger",
            })
        if positions.get("unread_alert_count", 0) > 0:
            actions.append({
                "priority": "high",
                "action_type": "review_alerts",
                "title": f"查看 {positions['unread_alert_count']} 条未读持仓提醒。",
                "target_tab": "position_monitor",
            })
        if sells.get("closed_today_count", 0) > 0:
            actions.append({
                "priority": "medium",
                "action_type": "review_closed_trades",
                "title": f"复盘今日 {sells['closed_today_count']} 笔已平仓交易。",
                "target_tab": "trade_review",
            })
        if discipline.get("items"):
            actions.append({
                "priority": "medium",
                "action_type": "review_discipline",
                "title": "检查今日纪律提醒。",
                "target_tab": "daily_dashboard",
            })
        return actions

    def _plan_map_by_snapshot(self) -> dict:
        with self.sqlite_store.get_conn() as conn:
            rows = conn.execute("""
                SELECT source_snapshot_id, plan_id, status
                FROM buy_plans
                WHERE source_snapshot_id IS NOT NULL
            """).fetchall()
        return {row["source_snapshot_id"]: dict(row) for row in rows}

    @staticmethod
    def _date_dash(trade_date: str) -> str:
        return f"{trade_date[:4]}-{trade_date[4:6]}-{trade_date[6:8]}"
