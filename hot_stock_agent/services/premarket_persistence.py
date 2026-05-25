"""V3.19 premarket persistence — standalone functions for DuckDB Top20 snapshot writes."""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any


def build_snapshot_id(trade_date: str, code: str) -> str:
    """Generate a unique snapshot_id per stock per trade_date."""
    return f"snap_pre_{trade_date}_{code}"


def build_snapshot_rows(
    predictions: list[dict],
    trade_date: str,
    run_id: str,
    daily_basic_df: Any = None,
) -> list[dict]:
    """Convert prediction list to DuckDB strategy_snapshots row dicts."""
    rows = []
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for idx, item in enumerate(predictions[:20]):
        code = item.get("ts_code", "")
        name = item.get("name", "")
        rank = idx + 1
        if rank <= 3:
            bucket = "core_1_3"
        elif rank <= 10:
            bucket = "backup_4_10"
        else:
            bucket = "watch_11_20"

        total_score = float(item.get("total_score", 0))
        first_score = float(item.get("first_score", 0))
        theme = _extract_theme(item)
        buy_trigger = item.get("reason_short", "")
        reference_price = _extract_reference_price(code, daily_basic_df)

        trading_strategy = item.get("trading_strategy", {})
        trading_strategy_json = json.dumps(trading_strategy, ensure_ascii=False) if isinstance(trading_strategy, dict) else str(trading_strategy)

        score_details = json.dumps({
            "rank": rank, "first_score": first_score, "final_score": total_score,
            "reason_short": buy_trigger,
        }, ensure_ascii=False)

        rows.append({
            "snapshot_id": build_snapshot_id(trade_date, code),
            "run_id": run_id,
            "trade_date": trade_date,
            "rank": rank,
            "candidate_bucket": bucket,
            "code": code,
            "name": name,
            "layer": item.get("layer", "A"),
            "total_score": total_score,
            "first_score": first_score,
            "score_details_json": score_details,
            "theme": theme,
            "buy_trigger_condition": buy_trigger,
            "trading_strategy_json": trading_strategy_json,
            "reference_price": reference_price,
            "reference_price_source": "close_price" if reference_price > 0 else "unavailable",
            "reference_price_time": trade_date if reference_price > 0 else "",
            "created_at": created_at,
        })
    return rows


def _extract_theme(item: dict) -> str:
    concept_tags = item.get("concept_tags", [])
    if isinstance(concept_tags, list):
        return ",".join(str(t) for t in concept_tags[:3])
    return ""


def _extract_reference_price(code: str, daily_basic_df: Any = None) -> float:
    if daily_basic_df is not None and hasattr(daily_basic_df, "columns"):
        row = daily_basic_df[daily_basic_df.get("ts_code", "") == code] if "ts_code" in daily_basic_df.columns else None
        if row is not None and not row.empty:
            return float(row.iloc[0].get("close", 0) or row.iloc[0].get("pre_close", 0) or 0)
    return 0.0


def write_snapshots(conn, rows: list[dict]) -> None:
    """Write snapshot rows to DuckDB using the given connection."""
    for row in rows:
        conn.execute("""
            INSERT OR REPLACE INTO strategy_snapshots (
                snapshot_id, run_id, trade_date, rank, candidate_bucket,
                code, name, layer, total_score, first_score, score_details_json,
                theme, buy_trigger_condition, trading_strategy_json,
                reference_price, reference_price_source, reference_price_time, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            row["snapshot_id"], row["run_id"], row["trade_date"], row["rank"],
            row["candidate_bucket"], row["code"], row["name"], row["layer"],
            row["total_score"], row["first_score"], row["score_details_json"],
            row["theme"], row["buy_trigger_condition"], row.get("trading_strategy_json", "{}"),
            row["reference_price"], row["reference_price_source"], row["reference_price_time"], row["created_at"],
        ))
