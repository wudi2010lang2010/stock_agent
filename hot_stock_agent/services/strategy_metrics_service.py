from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


WINDOW_DAYS = {"1w": 7, "1m": 30, "1y": 365, "all": None}
HORIZONS = [1, 3, 5, 10, 20]


def _metric_id(metric_date: str, window: str, group_type: str, group_value: str, horizon: int) -> str:
    safe = f"{metric_date}_{window}_{group_type}_{group_value}_{horizon}".replace(" ", "_")
    return f"met_{safe}"


class StrategyMetricsService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def rebuild_metrics(self, metric_date: Optional[str] = None) -> dict:
        metric_date = metric_date or datetime.now().strftime("%Y%m%d")
        written = 0
        with self.sqlite_store.get_conn() as conn:
            for window_name, days in WINDOW_DAYS.items():
                window_end = metric_date
                if days is None:
                    window_start = "00000000"
                else:
                    window_start = (datetime.strptime(metric_date, "%Y%m%d") - timedelta(days=days)).strftime("%Y%m%d")

                for horizon in HORIZONS:
                    written += self._write_group(conn, metric_date, window_name, window_start, window_end, "all", "all", horizon)
                    for bucket in ["core_1_3", "backup_4_10", "watch_11_20"]:
                        written += self._write_group(conn, metric_date, window_name, window_start, window_end, "candidate_bucket", bucket, horizon)
                    for flag in ["has_buy_plan", "has_confirmed_buy", "has_closed_trade"]:
                        written += self._write_group(conn, metric_date, window_name, window_start, window_end, flag, "1", horizon)

        return {"status": "success", "metrics_written": written}

    def get_metrics_dashboard(self, window_name: str = "1m", horizon_days: int = 5) -> dict:
        with self.sqlite_store.get_conn() as conn:
            summary = conn.execute("""
                SELECT * FROM strategy_memory_metrics
                WHERE window_name = ? AND horizon_days = ?
                  AND group_type = 'all' AND group_value = 'all'
                ORDER BY computed_at DESC
                LIMIT 1
            """, (window_name, horizon_days)).fetchone()
            groups = conn.execute("""
                SELECT * FROM strategy_memory_metrics
                WHERE window_name = ? AND horizon_days = ?
                  AND NOT (group_type = 'all' AND group_value = 'all')
                ORDER BY group_type, group_value
            """, (window_name, horizon_days)).fetchall()

        real_trade_summary = self._get_real_trade_summary(window_name)
        real_trade_groups = self._get_real_trade_groups(window_name)

        return {
            "window": window_name,
            "horizon_days": horizon_days,
            "summary": dict(summary) if summary else {
                "sample_count": 0,
                "success_count": 0,
                "win_rate_profit_3": 0.0,
                "win_rate_profit_5": 0.0,
                "avg_close_return_pct": 0.0,
                "avg_max_drawdown_pct": 0.0,
            },
            "groups": [dict(row) for row in groups],
            "real_trade_summary": real_trade_summary,
            "real_trade_groups": real_trade_groups,
            "data_status": "success",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        }

    def _real_trade_window_start(self, window_name: str) -> Optional[str]:
        days = WINDOW_DAYS.get(window_name)
        if days is not None:
            return (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        return None

    def _get_real_trade_summary(self, window_name: str) -> dict:
        where = ["status = 'closed'"]
        params: list = []
        ws = self._real_trade_window_start(window_name)
        if ws:
            where.append("closed_at >= ?")
            params.append(ws)

        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(f"""
                SELECT
                    COUNT(*) AS closed_count,
                    SUM(CASE WHEN realized_pnl > 0 THEN 1 ELSE 0 END) AS win_count,
                    SUM(CASE WHEN realized_pnl < 0 THEN 1 ELSE 0 END) AS loss_count,
                    AVG(realized_return_pct) AS avg_return_pct,
                    AVG(holding_days) AS avg_holding_days,
                    COALESCE(SUM(realized_pnl), 0) AS cumulative_pnl
                FROM positions
                WHERE {" AND ".join(where)}
            """, tuple(params)).fetchone()

        n = row["closed_count"] or 0
        return {
            "closed_count": n,
            "win_count": int(row["win_count"] or 0),
            "loss_count": int(row["loss_count"] or 0),
            "win_rate": round(int(row["win_count"] or 0) / n, 4) if n else 0.0,
            "avg_return_pct": round(float(row["avg_return_pct"] or 0), 2),
            "avg_holding_days": round(float(row["avg_holding_days"] or 0), 1),
            "cumulative_pnl": round(float(row["cumulative_pnl"]), 2),
        }

    def _get_real_trade_groups(self, window_name: str) -> list[dict]:
        where = ["status = 'closed'"]
        params: list = []
        ws = self._real_trade_window_start(window_name)
        if ws:
            where.append("closed_at >= ?")
            params.append(ws)

        with self.sqlite_store.get_conn() as conn:
            return [dict(row) for row in conn.execute(f"""
                SELECT
                    candidate_bucket AS group_key,
                    COUNT(*) AS closed_count,
                    SUM(CASE WHEN realized_pnl > 0 THEN 1 ELSE 0 END) AS win_count,
                    AVG(realized_return_pct) AS avg_return_pct,
                    COALESCE(SUM(realized_pnl), 0) AS cumulative_pnl
                FROM positions
                WHERE {" AND ".join(where)}
                GROUP BY candidate_bucket
                ORDER BY closed_count DESC
            """, tuple(params)).fetchall()]

    def _write_group(
        self,
        conn,
        metric_date: str,
        window_name: str,
        window_start: str,
        window_end: str,
        group_type: str,
        group_value: str,
        horizon_days: int,
    ) -> int:
        where = [
            "i.trade_date >= ?",
            "i.trade_date <= ?",
            "o.horizon_days = ?",
        ]
        params: list = [window_start, window_end, horizon_days]

        if group_type == "candidate_bucket":
            where.append("i.candidate_bucket = ?")
            params.append(group_value)
        elif group_type in ("has_buy_plan", "has_confirmed_buy", "has_closed_trade"):
            where.append(f"i.{group_type} = ?")
            params.append(int(group_value))

        row = conn.execute(f"""
            SELECT
                COUNT(*) AS sample_count,
                SUM(CASE WHEN o.data_status = 'success' THEN 1 ELSE 0 END) AS success_count,
                AVG(CASE WHEN o.data_status = 'success' THEN o.close_return_pct END) AS avg_close_return_pct,
                AVG(CASE WHEN o.data_status = 'success' THEN o.max_return_pct END) AS avg_max_return_pct,
                AVG(CASE WHEN o.data_status = 'success' THEN o.max_drawdown_pct END) AS avg_max_drawdown_pct,
                AVG(CASE WHEN o.data_status = 'success' THEN o.hit_profit_3 END) AS win_rate_profit_3,
                AVG(CASE WHEN o.data_status = 'success' THEN o.hit_profit_5 END) AS win_rate_profit_5,
                AVG(CASE WHEN o.data_status = 'success' THEN o.hit_stop_3 END) AS stop_rate_3,
                AVG(CASE WHEN o.data_status = 'success' THEN o.hit_stop_5 END) AS stop_rate_5
            FROM strategy_memory_items i
            JOIN strategy_memory_outcomes o ON i.memory_id = o.memory_id
            WHERE {" AND ".join(where)}
        """, tuple(params)).fetchone()

        sample_count = int(row["sample_count"] or 0)
        success_count = int(row["success_count"] or 0)

        conn.execute("""
            INSERT OR REPLACE INTO strategy_memory_metrics (
                metric_id, metric_date, window_name, window_start, window_end,
                group_type, group_value, horizon_days, sample_count, success_count,
                avg_close_return_pct, avg_max_return_pct, avg_max_drawdown_pct,
                win_rate_profit_3, win_rate_profit_5, stop_rate_3, stop_rate_5,
                computed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        """, (
            _metric_id(metric_date, window_name, group_type, group_value, horizon_days),
            metric_date, window_name, window_start, window_end, group_type, group_value,
            horizon_days, sample_count, success_count,
            row["avg_close_return_pct"], row["avg_max_return_pct"], row["avg_max_drawdown_pct"],
            row["win_rate_profit_3"] or 0.0,
            row["win_rate_profit_5"] or 0.0,
            row["stop_rate_3"] or 0.0,
            row["stop_rate_5"] or 0.0,
        ))
        return 1
