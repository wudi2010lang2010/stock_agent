from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


class IntradayRadarService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def run_checkpoint(self, trade_date: str, time_label: str) -> dict:
        checkpoint_id = f"icp_{trade_date}_{time_label}_{uuid.uuid4().hex[:8]}"
        generated_at = datetime.now().isoformat(timespec="seconds")

        top20 = []
        top20_error = None
        try:
            with self.duckdb_store.get_conn(write_mode=False) as conn:
                rows = conn.execute(
                    """
                    SELECT snapshot_id, code, name, rank, candidate_bucket, total_score,
                           theme, reference_price
                    FROM strategy_snapshots
                    WHERE trade_date = ?
                    ORDER BY total_score DESC
                    LIMIT 20
                    """,
                    (trade_date,),
                ).fetchall()

            if rows:
                top20 = [
                    {
                        "snapshot_id": row[0],
                        "code": row[1],
                        "name": row[2],
                        "rank": row[3],
                        "candidate_bucket": row[4],
                        "score": row[5],
                        "theme": row[6],
                        "reference_price": row[7],
                        "status": self._classify_top20_status(row[4] or "unknown"),
                    }
                    for row in rows
                ]
        except Exception as exc:
            top20_error = str(exc)

        position_summary = {"open_count": 0, "alert_count": 0}
        try:
            with self.sqlite_store.get_conn() as conn:
                pos_row = conn.execute(
                    "SELECT COUNT(*) FROM positions WHERE status='open'"
                ).fetchone()
                alert_row = conn.execute(
                    "SELECT COUNT(*) FROM alerts WHERE is_read=0"
                ).fetchone()
            position_summary = {
                "open_count": pos_row[0] if pos_row else 0,
                "alert_count": alert_row[0] if alert_row else 0,
            }
        except Exception as exc:
            position_summary["error"] = str(exc)

        sector_summary = {"inflow_top5": [], "outflow_top5": [], "data_status": "unavailable"}

        if top20:
            data_status = "success"
        elif top20_error:
            data_status = "unavailable"
        else:
            data_status = "unavailable"

        with self.sqlite_store.get_conn() as conn:
            conn.execute(
                """
                INSERT INTO intraday_checkpoints (
                    checkpoint_id, trade_date, time_label, data_status,
                    top20_summary_json, position_summary_json, sector_summary_json,
                    generated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    checkpoint_id,
                    trade_date,
                    time_label,
                    data_status,
                    json.dumps(top20, ensure_ascii=False),
                    json.dumps(position_summary, ensure_ascii=False),
                    json.dumps(sector_summary, ensure_ascii=False),
                    generated_at,
                ),
            )

        return {
            "checkpoint_id": checkpoint_id,
            "trade_date": trade_date,
            "time_label": time_label,
            "data_status": data_status,
            "top20": top20,
            "position_summary": position_summary,
            "sector_summary": sector_summary,
            "generated_at": generated_at,
        }

    def get_latest_checkpoint(self) -> Optional[dict]:
        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(
                """
                SELECT checkpoint_id, trade_date, time_label, data_status,
                       top20_summary_json, position_summary_json, sector_summary_json,
                       generated_at
                FROM intraday_checkpoints
                ORDER BY created_at DESC
                LIMIT 1
                """
            ).fetchone()

        if not row:
            return None

        return {
            "checkpoint_id": row["checkpoint_id"],
            "trade_date": row["trade_date"],
            "time_label": row["time_label"],
            "data_status": row["data_status"],
            "top20": json.loads(row["top20_summary_json"]),
            "position_summary": json.loads(row["position_summary_json"]),
            "sector_summary": json.loads(row["sector_summary_json"]),
            "generated_at": row["generated_at"],
        }

    def get_latest_sector_radar(self) -> dict:
        cp = self.get_latest_checkpoint()
        if cp and cp.get("sector_summary"):
            return cp["sector_summary"]

        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(
                """
                SELECT sector_summary_json
                FROM intraday_checkpoints
                ORDER BY created_at DESC
                LIMIT 1
                """
            ).fetchone()

        if row:
            return json.loads(row["sector_summary_json"])

        return {"inflow_top5": [], "outflow_top5": [], "data_status": "unavailable"}

    @staticmethod
    def _classify_top20_status(bucket: str) -> str:
        if bucket == "core_1_3":
            return "confirmed"
        elif bucket == "backup_4_10":
            return "observing"
        elif bucket == "watch_11_20":
            return "observing"
        return "unknown"
