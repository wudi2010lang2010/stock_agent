from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore


class TradeReviewService:
    def __init__(self, sqlite_store: SQLiteStore):
        self.sqlite_store = sqlite_store

    def get_review_dashboard(self, window: str = "1m") -> dict:
        window_start = self._window_start(window)
        params: list = []
        where = ["status = 'closed'"]
        if window_start:
            where.append("closed_at >= ?")
            params.append(window_start)

        sql = f"""
            SELECT *
            FROM positions
            WHERE {" AND ".join(where)}
            ORDER BY closed_at DESC
        """
        with self.sqlite_store.get_conn() as conn:
            rows = [dict(row) for row in conn.execute(sql, tuple(params)).fetchall()]

        closed_count = len(rows)
        win_count = sum(1 for row in rows if (row.get("realized_pnl") or 0) > 0)
        loss_count = sum(1 for row in rows if (row.get("realized_pnl") or 0) < 0)
        total_pnl = round(sum(row.get("realized_pnl") or 0 for row in rows), 2)
        avg_return = round(
            sum(row.get("realized_return_pct") or 0 for row in rows) / closed_count,
            2,
        ) if closed_count else 0.0
        avg_holding = round(
            sum(row.get("holding_days") or 0 for row in rows) / closed_count,
            2,
        ) if closed_count else 0.0

        return {
            "window": window,
            "summary": {
                "closed_count": closed_count,
                "win_count": win_count,
                "loss_count": loss_count,
                "win_rate": round(win_count / closed_count, 4) if closed_count else 0.0,
                "avg_return_pct": avg_return,
                "avg_holding_days": avg_holding,
                "cumulative_realized_pnl": total_pnl,
            },
            "closed_positions": rows,
        }

    @staticmethod
    def _window_start(window: str) -> Optional[str]:
        now = datetime.now()
        if window == "1w":
            return (now - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
        if window == "1m":
            return (now - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
        if window == "1y":
            return (now - timedelta(days=365)).strftime("%Y-%m-%d %H:%M:%S")
        return None
