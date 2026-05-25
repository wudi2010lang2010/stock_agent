"""P-2 盘前决策聚合服务 — 从 SQLite + DuckDB 组装页面级 DTO，只读不写网络。"""
from __future__ import annotations

import json
from datetime import datetime

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


class PremarketDecisionService:
    def __init__(self, sqlite_store: SQLiteStore, duck_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duck_store = duck_store

    def get_decision(self, trade_date: str) -> dict:
        try:
            return self._get_decision_impl(trade_date)
        except Exception as e:
            return {
                "status": "error",
                "trade_date": trade_date,
                "message": f"盘前决策数据组装失败: {e}",
                "run": None,
                "report": None,
                "ai_review": None,
                "candidates": {"core_1_3": [], "backup_4_10": [], "watch_11_20": []},
            }

    def _get_decision_impl(self, trade_date: str) -> dict:
        # 1. 查最新成功 workflow_run
        with self.sqlite_store.get_conn() as conn:
            row = conn.execute("""
                SELECT run_id, trade_date, status, data_quality, summary, finished_at
                FROM workflow_runs
                WHERE trade_date = ? AND workflow_type = 'premarket' AND status = 'success'
                ORDER BY finished_at DESC LIMIT 1
            """, (trade_date,)).fetchone()

        if not row:
            return {
                "status": "no_success_run",
                "trade_date": trade_date,
                "run": None,
                "report": None,
                "ai_review": None,
                "candidates": {"core_1_3": [], "backup_4_10": [], "watch_11_20": []},
            }

        run = dict(row)

        # 2. 查同 run_id 的 report
        with self.sqlite_store.get_conn() as conn:
            rep_row = conn.execute("""
                SELECT report_id, content_markdown, structured_data_json, created_at
                FROM reports
                WHERE run_id = ? AND report_type = 'premarket'
                ORDER BY created_at DESC LIMIT 1
            """, (run["run_id"],)).fetchone()

        report = dict(rep_row) if rep_row else None

        # 3. 查 DuckDB strategy_snapshots
        with self.duck_store.get_conn(write_mode=False) as conn:
            snapshots = conn.execute("""
                SELECT snapshot_id, rank, candidate_bucket, code, name, layer,
                       total_score, first_score, score_details_json, theme,
                       buy_trigger_condition, trading_strategy_json,
                       reference_price, reference_price_source, reference_price_time
                FROM strategy_snapshots
                WHERE run_id = ? AND trade_date = ?
                ORDER BY rank ASC
            """, (run["run_id"], trade_date)).fetchall()

        core, backup, watch = [], [], []
        all_snapshot_ids = []
        for s in snapshots:
            item = self._build_candidate_item(s)
            bucket = s[2]
            all_snapshot_ids.append(s[0])  # snapshot_id at index 0
            if bucket == "core_1_3":
                core.append(item)
            elif bucket == "backup_4_10":
                backup.append(item)
            else:
                watch.append(item)

        # 4. 最近 AI 评审（不限制 status，让前端按 success/failed/not_configured 展示）
        with self.sqlite_store.get_conn() as conn:
            ai_row = conn.execute("""
                SELECT review_id, status, content_markdown, risk_summary, error_message, created_at
                FROM ai_reviews
                WHERE run_id = ?
                ORDER BY created_at DESC LIMIT 1
            """, (run["run_id"],)).fetchone()

        ai_review = dict(ai_row) if ai_row else None

        # 5. 当天已关联的买入计划索引 — 优先按 snapshot_id 关联，回退到日期段
        buy_plan_index = self._query_buy_plan_index(all_snapshot_ids, trade_date)

        return {
            "status": "success",
            "trade_date": trade_date,
            "run": run,
            "report": report,
            "ai_review": ai_review,
            "buy_plan_index": buy_plan_index,
            "candidates": {"core_1_3": core, "backup_4_10": backup, "watch_11_20": watch},
        }

    def _query_buy_plan_index(self, snapshot_ids: list, trade_date: str) -> list:
        """按 snapshot_id 关联买入计划，回退到 planned_at 日期段查询。"""
        with self.sqlite_store.get_conn() as conn:
            # 首选：按 source_snapshot_id 精确匹配
            if snapshot_ids:
                try:
                    placeholders = ",".join(["?"] * len(snapshot_ids))
                    rows = conn.execute(f"""
                        SELECT plan_id, code, status FROM buy_plans
                        WHERE source_snapshot_id IN ({placeholders})
                    """, snapshot_ids).fetchall()
                    if rows:
                        return [dict(r) for r in rows]
                except Exception:
                    pass  # 列不存在或其它错误，回退到日期查询

            # 回退：按 trade_date 推导的日期段
            td = datetime.strptime(trade_date, "%Y%m%d")
            day_start = td.strftime("%Y-%m-%d 00:00:00")
            day_end = td.strftime("%Y-%m-%d 23:59:59")
            try:
                rows = conn.execute("""
                    SELECT plan_id, code, status FROM buy_plans
                    WHERE planned_at >= ? AND planned_at < ?
                """, (day_start, day_end)).fetchall()
                return [dict(r) for r in rows]
            except Exception:
                return []

    def _build_candidate_item(self, row) -> dict:
        # SELECT: snapshot_id(0), rank(1), candidate_bucket(2), code(3), name(4), layer(5),
        #         total_score(6), first_score(7), score_details_json(8), theme(9),
        #         buy_trigger_condition(10), trading_strategy_json(11),
        #         reference_price(12), reference_price_source(13), reference_price_time(14)
        score_details = {}
        if row[8]:
            try:
                score_details = json.loads(row[8])
            except (json.JSONDecodeError, TypeError):
                pass

        trading_strategy = {}
        if row[11]:
            try:
                trading_strategy = json.loads(row[11])
            except (json.JSONDecodeError, TypeError):
                pass

        return {
            "snapshot_id": row[0],
            "rank": row[1],
            "candidate_bucket": row[2],
            "code": row[3],
            "name": row[4],
            "layer": row[5],
            "total_score": float(row[6]) if row[6] is not None else 0.0,
            "first_score": float(row[7]) if row[7] is not None else 0.0,
            "score_details": score_details,
            "theme": row[9] or "",
            "buy_trigger_condition": row[10] or "",
            "trading_strategy": trading_strategy,
            "reference_price": float(row[12]) if row[12] is not None else None,
            "reference_price_source": row[13] or "",
            "reference_price_time": row[14] or "",
        }
