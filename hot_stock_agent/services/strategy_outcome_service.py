from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


DEFAULT_HORIZONS = [1, 3, 5, 10, 20]


def _outcome_id(memory_id: str, horizon_days: int) -> str:
    return f"out_{memory_id}_{horizon_days}d"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _pct(value: float) -> float:
    return round(value * 100, 2)


class StrategyOutcomeService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def compute_outcome(self, memory_id: str, horizon_days: int) -> dict:
        with self.sqlite_store.get_conn() as conn:
            item = conn.execute(
                "SELECT * FROM strategy_memory_items WHERE memory_id = ?",
                (memory_id,),
            ).fetchone()

        if not item:
            return {"status": "error", "data_status": "failed", "error_message": "memory_id 不存在"}

        reference_price = item["reference_price"]
        if not reference_price or reference_price <= 0:
            reference_price = None

        with self.duckdb_store.get_conn(write_mode=False) as duck:
            quotes = duck.execute("""
                SELECT trade_date, high_qfq, low_qfq, close_qfq, high, low, close
                FROM daily_quotes
                WHERE code = ? AND trade_date >= ?
                ORDER BY trade_date ASC
            """, (item["code"], item["trade_date"])).fetchall()

        if not quotes:
            return self._write_outcome(
                dict(item), horizon_days, None, None, None, None, None, None,
                data_status="missing_data",
                error_message="历史行情缺失",
            )

        if reference_price is None:
            first_close = quotes[0][3] if quotes[0][3] is not None else quotes[0][6]
            reference_price = float(first_close) if first_close else None

        if not reference_price or reference_price <= 0:
            return self._write_outcome(
                dict(item), horizon_days, None, None, None, None, None, None,
                data_status="missing_data",
                error_message="参考价缺失",
            )

        if len(quotes) <= horizon_days:
            return self._write_outcome(
                dict(item), horizon_days, None, None, None, None, None, None,
                data_status="pending",
                error_message="未来交易日不足",
            )

        window = quotes[1:horizon_days + 1]
        end_row = window[-1]
        end_date = end_row[0]
        end_close = float(end_row[3] if end_row[3] is not None else end_row[6])
        highs = [float(r[1] if r[1] is not None else r[4]) for r in window if (r[1] is not None or r[4] is not None)]
        lows = [float(r[2] if r[2] is not None else r[5]) for r in window if (r[2] is not None or r[5] is not None)]

        if not highs or not lows:
            return self._write_outcome(
                dict(item), horizon_days, None, None, None, None, None, None,
                data_status="missing_data",
                error_message="高低价缺失",
            )

        max_high = max(highs)
        min_low = min(lows)
        close_return_pct = _pct((end_close - reference_price) / reference_price)
        max_return_pct = _pct((max_high - reference_price) / reference_price)
        max_drawdown_pct = max(0, _pct((reference_price - min_low) / reference_price))

        return self._write_outcome(
            dict(item), horizon_days, end_date, reference_price, end_close,
            max_high, min_low, close_return_pct, max_return_pct, max_drawdown_pct,
            "success", None,
        )

    def compute_due_outcomes(
        self,
        as_of_date: Optional[str] = None,
        horizons: Optional[list[int]] = None,
    ) -> dict:
        horizons = horizons or DEFAULT_HORIZONS
        with self.sqlite_store.get_conn() as conn:
            items = [dict(row) for row in conn.execute(
                "SELECT memory_id FROM strategy_memory_items ORDER BY trade_date DESC"
            ).fetchall()]

        counters = {"computed": 0, "pending": 0, "missing_data": 0, "failed": 0}
        for item in items:
            for horizon in horizons:
                result = self.compute_outcome(item["memory_id"], horizon)
                status = result.get("data_status")
                if status == "success":
                    counters["computed"] += 1
                elif status == "pending":
                    counters["pending"] += 1
                elif status == "missing_data":
                    counters["missing_data"] += 1
                else:
                    counters["failed"] += 1

        return {"status": "success", **counters}

    def _write_outcome(
        self,
        item: dict,
        horizon_days: int,
        end_date,
        reference_price,
        end_close,
        max_high,
        min_low,
        close_return_pct,
        max_return_pct=None,
        max_drawdown_pct=None,
        data_status="success",
        error_message=None,
    ) -> dict:
        if data_status == "success":
            hit_profit_3 = 1 if max_return_pct is not None and max_return_pct >= 3 else 0
            hit_profit_5 = 1 if max_return_pct is not None and max_return_pct >= 5 else 0
            hit_stop_3 = 1 if max_drawdown_pct is not None and max_drawdown_pct >= 3 else 0
            hit_stop_5 = 1 if max_drawdown_pct is not None and max_drawdown_pct >= 5 else 0
        else:
            hit_profit_3 = hit_profit_5 = hit_stop_3 = hit_stop_5 = 0

        now = _now()
        payload = {
            "outcome_id": _outcome_id(item["memory_id"], horizon_days),
            "memory_id": item["memory_id"],
            "horizon_days": horizon_days,
            "start_date": item["trade_date"],
            "end_date": end_date,
            "reference_price": reference_price,
            "end_close_price": end_close,
            "max_high_price": max_high,
            "min_low_price": min_low,
            "close_return_pct": close_return_pct,
            "max_return_pct": max_return_pct,
            "max_drawdown_pct": max_drawdown_pct,
            "hit_profit_3": hit_profit_3,
            "hit_profit_5": hit_profit_5,
            "hit_stop_3": hit_stop_3,
            "hit_stop_5": hit_stop_5,
            "data_status": data_status,
            "error_message": error_message,
            "computed_at": now if data_status == "success" else None,
            "updated_at": now,
        }

        with self.sqlite_store.get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO strategy_memory_outcomes (
                    outcome_id, memory_id, horizon_days, start_date, end_date,
                    reference_price, end_close_price, max_high_price, min_low_price,
                    close_return_pct, max_return_pct, max_drawdown_pct,
                    hit_profit_3, hit_profit_5, hit_stop_3, hit_stop_5,
                    data_status, error_message, computed_at, updated_at
                ) VALUES (
                    :outcome_id, :memory_id, :horizon_days, :start_date, :end_date,
                    :reference_price, :end_close_price, :max_high_price, :min_low_price,
                    :close_return_pct, :max_return_pct, :max_drawdown_pct,
                    :hit_profit_3, :hit_profit_5, :hit_stop_3, :hit_stop_5,
                    :data_status, :error_message, :computed_at, :updated_at
                )
            """, payload)

        return {"status": "success", **payload}
