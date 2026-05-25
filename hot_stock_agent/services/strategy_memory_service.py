from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


def _memory_id(snapshot_id: str) -> str:
    return f"mem_{snapshot_id}" if snapshot_id else f"mem_{uuid.uuid4().hex[:12]}"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class StrategyMemoryService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def sync_memory_items(self, trade_date: Optional[str] = None) -> dict:
        where = "WHERE trade_date = ?" if trade_date else ""
        params = (trade_date,) if trade_date else ()

        with self.duckdb_store.get_conn(write_mode=False) as duck:
            rows = duck.execute(f"""
                SELECT snapshot_id, run_id, trade_date, rank, candidate_bucket,
                       code, name, layer, total_score, first_score, theme,
                       buy_trigger_condition, trading_strategy_json,
                       reference_price, reference_price_source, reference_price_time
                FROM strategy_snapshots
                {where}
                ORDER BY trade_date, rank
            """, params).fetchall()

        created = 0
        updated = 0
        now = _now()

        with self.sqlite_store.get_conn() as conn:
            for row in rows:
                snapshot_id = row[0]
                existing = conn.execute(
                    "SELECT memory_id FROM strategy_memory_items WHERE snapshot_id = ?",
                    (snapshot_id,),
                ).fetchone()

                if existing:
                    conn.execute("""
                        UPDATE strategy_memory_items
                        SET run_id = ?, trade_date = ?, workflow_type = ?,
                            code = ?, name = ?, rank = ?, candidate_bucket = ?,
                            layer = ?, total_score = ?, first_score = ?, theme = ?,
                            buy_trigger_condition = ?, trading_strategy_json = ?,
                            reference_price = ?, reference_price_source = ?,
                            reference_price_time = ?, updated_at = ?
                        WHERE snapshot_id = ?
                    """, (
                        row[1], row[2], "premarket", row[5], row[6], row[3], row[4],
                        row[7], row[8], row[9], row[10], row[11], row[12],
                        row[13], row[14], row[15], now, snapshot_id,
                    ))
                    updated += 1
                else:
                    conn.execute("""
                        INSERT INTO strategy_memory_items (
                            memory_id, snapshot_id, run_id, trade_date, workflow_type,
                            code, name, rank, candidate_bucket, layer, total_score,
                            first_score, theme, buy_trigger_condition,
                            trading_strategy_json, reference_price,
                            reference_price_source, reference_price_time, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        _memory_id(snapshot_id), snapshot_id, row[1], row[2], "premarket",
                        row[5], row[6], row[3], row[4], row[7], row[8], row[9],
                        row[10], row[11], row[12], row[13], row[14], row[15], now,
                    ))
                    created += 1

        link_result = self.refresh_trade_links(trade_date=trade_date)
        return {
            "status": "success",
            "items_created": created,
            "items_updated": updated,
            "trade_links_updated": link_result["items_updated"],
        }

    def refresh_trade_links(self, trade_date: Optional[str] = None) -> dict:
        sql = "SELECT memory_id, snapshot_id FROM strategy_memory_items"
        params: tuple = ()
        if trade_date:
            sql += " WHERE trade_date = ?"
            params = (trade_date,)

        updated = 0
        now = _now()

        with self.sqlite_store.get_conn() as conn:
            rows = conn.execute(sql, params).fetchall()
            for item in rows:
                snapshot_id = item["snapshot_id"]
                plan = conn.execute("""
                    SELECT plan_id, status
                    FROM buy_plans
                    WHERE source_snapshot_id = ?
                    ORDER BY planned_at DESC
                    LIMIT 1
                """, (snapshot_id,)).fetchone()

                position = conn.execute("""
                    SELECT position_id, status
                    FROM positions
                    WHERE source_snapshot_id = ?
                    ORDER BY opened_at DESC
                    LIMIT 1
                """, (snapshot_id,)).fetchone()

                has_buy_plan = 1 if plan else 0
                has_confirmed_buy = 1 if position or (plan and plan["status"] == "confirmed") else 0
                has_closed_trade = 1 if position and position["status"] == "closed" else 0

                conn.execute("""
                    UPDATE strategy_memory_items
                    SET has_buy_plan = ?, has_confirmed_buy = ?, has_closed_trade = ?,
                        source_plan_id = ?, source_position_id = ?, updated_at = ?
                    WHERE memory_id = ?
                """, (
                    has_buy_plan, has_confirmed_buy, has_closed_trade,
                    plan["plan_id"] if plan else None,
                    position["position_id"] if position else None,
                    now, item["memory_id"],
                ))
                updated += 1

        return {"status": "success", "items_updated": updated}

    def list_memory_items(self, trade_date: Optional[str] = None, limit: int = 200) -> list[dict]:
        sql = "SELECT * FROM strategy_memory_items"
        params: list = []
        if trade_date:
            sql += " WHERE trade_date = ?"
            params.append(trade_date)
        sql += " ORDER BY trade_date DESC, rank ASC LIMIT ?"
        params.append(limit)

        with self.sqlite_store.get_conn() as conn:
            return [dict(row) for row in conn.execute(sql, tuple(params)).fetchall()]
