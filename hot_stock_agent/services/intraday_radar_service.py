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
                           theme, reference_price, sector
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
                        "sector": row[8],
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

        sector_summary = {
            "inflow_top5": [],
            "outflow_top5": [],
            "advancing_sectors": [],
            "fading_sectors": [],
            "data_status": "unavailable",
            "data_basis": "candidate_realtime_proxy",
        }

        if top20:
            realtime_map = self._fetch_realtime_map([stock["code"] for stock in top20])
            for stock in top20:
                quote = realtime_map.get(stock["code"])
                if quote:
                    stock.update({
                        "current_price": self._to_float(quote.get("close")),
                        "pct_chg": self._to_float(quote.get("pct_chg")),
                        "open": self._to_float(quote.get("open")),
                        "high": self._to_float(quote.get("high")),
                        "low": self._to_float(quote.get("low")),
                        "amount": self._to_float(quote.get("amount")),
                        "turnover_rate": self._to_float(quote.get("turnover_rate")),
                        "volume_ratio": self._to_float(quote.get("volume_ratio")),
                        "realtime_status": "success",
                    })
                    stock["realtime_signal"] = self._classify_realtime_signal(stock)
                else:
                    stock.update({
                        "current_price": None,
                        "pct_chg": None,
                        "open": None,
                        "high": None,
                        "low": None,
                        "amount": None,
                        "turnover_rate": None,
                        "volume_ratio": None,
                        "realtime_status": "unavailable",
                        "realtime_signal": "unknown",
                    })
            sector_summary = self._build_sector_proxy(top20, trade_date, time_label)
            data_status = "partial"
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

    @staticmethod
    def _to_float(value) -> float:
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _fetch_realtime_map(codes: list[str]) -> dict[str, dict]:
        try:
            from hot_stock_agent.utils.tencent_client import get_quotes

            quotes = get_quotes(codes)
            if quotes is None or quotes.empty:
                return {}
            return {
                str(row.get("ts_code")): row.to_dict()
                for _, row in quotes.iterrows()
                if row.get("ts_code")
            }
        except Exception:
            return {}

    def _build_sector_proxy(self, stocks: list[dict], trade_date: str, time_label: str) -> dict:
        groups: dict[str, list[dict]] = {}
        for stock in stocks:
            if stock.get("realtime_status") != "success":
                continue
            sector_name = stock.get("sector") or stock.get("theme") or "未分类"
            groups.setdefault(sector_name, []).append(stock)

        if not groups:
            return {
                "inflow_top5": [],
                "outflow_top5": [],
                "advancing_sectors": [],
                "fading_sectors": [],
                "data_status": "unavailable",
                "data_basis": "candidate_realtime_proxy",
            }

        sectors = []
        for sector_name, items in groups.items():
            pct_values = [self._to_float(item.get("pct_chg")) for item in items]
            amount_values = [self._to_float(item.get("amount")) for item in items]
            proxy_amount = sum(amount * pct / 100 for amount, pct in zip(amount_values, pct_values))
            leader = max(items, key=lambda item: self._to_float(item.get("pct_chg")))
            laggard = min(items, key=lambda item: self._to_float(item.get("pct_chg")))
            sectors.append({
                "sector_name": sector_name,
                "candidate_count": len(items),
                "avg_pct_chg": round(sum(pct_values) / len(pct_values), 2),
                "candidate_amount": round(sum(amount_values), 2),
                "proxy_amount": round(proxy_amount, 2),
                "strong_count": sum(1 for pct in pct_values if pct >= 5),
                "weak_count": sum(1 for pct in pct_values if pct <= -3),
                "leader": {
                    "code": leader["code"],
                    "name": leader["name"],
                    "pct_chg": self._to_float(leader.get("pct_chg")),
                },
                "laggard": {
                    "code": laggard["code"],
                    "name": laggard["name"],
                    "pct_chg": self._to_float(laggard.get("pct_chg")),
                },
            })

        inflow = sorted(
            [sector for sector in sectors if sector["proxy_amount"] >= 0],
            key=lambda item: item["proxy_amount"],
            reverse=True,
        )[:5]
        outflow = sorted(
            [sector for sector in sectors if sector["proxy_amount"] < 0],
            key=lambda item: item["proxy_amount"],
        )[:5]
        summary = {
            "inflow_top5": inflow,
            "outflow_top5": outflow,
            "advancing_sectors": [sector for sector in sectors if sector["avg_pct_chg"] >= 3],
            "fading_sectors": [sector for sector in sectors if sector["avg_pct_chg"] <= -2],
            "data_status": "partial",
            "data_basis": "candidate_realtime_proxy",
        }
        self._write_sector_proxy(summary, trade_date, time_label)
        return summary

    def _write_sector_proxy(self, summary: dict, trade_date: str, time_label: str) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self.sqlite_store.get_conn() as conn:
            for direction, sectors in (
                ("inflow_proxy", summary["inflow_top5"]),
                ("outflow_proxy", summary["outflow_top5"]),
            ):
                for rank, sector in enumerate(sectors, start=1):
                    conn.execute(
                        """
                        INSERT INTO intraday_sector_flows (
                            flow_id, trade_date, time_label, sector_name,
                            direction, net_amount, pct_change, rank,
                            data_status, generated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'partial', ?)
                        """,
                        (
                            f"flow_{uuid.uuid4().hex[:12]}",
                            trade_date,
                            time_label,
                            sector["sector_name"],
                            direction,
                            sector["proxy_amount"],
                            sector["avg_pct_chg"],
                            rank,
                            now,
                        ),
                    )

    @staticmethod
    def _classify_realtime_signal(stock: dict) -> str:
        pct = stock.get("pct_chg")
        if pct is None:
            return "unknown"
        if pct <= -7:
            return "invalid"
        if pct <= -3:
            return "downgraded"
        if stock.get("candidate_bucket") != "core_1_3" and pct >= 5:
            return "promoted"
        if stock.get("candidate_bucket") == "core_1_3" and pct >= 3:
            return "confirmed"
        return "observing"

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
