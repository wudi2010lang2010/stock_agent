from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.strategy_memory_service import StrategyMemoryService


ALLOWED_DISCIPLINE_TAGS = {
    "take_profit",
    "stop_loss",
    "trailing_exit",
    "manual_switch",
    "manual_reduce",
    "manual_other",
}


@dataclass
class TradeCloseError(Exception):
    status_code: int
    message: str


def _uuid_short() -> str:
    return uuid.uuid4().hex[:12]


def _parse_dt(value: Optional[str]) -> datetime:
    if not value:
        return datetime.now()
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except ValueError as exc:
        raise TradeCloseError(400, "卖出时间格式必须为 YYYY-MM-DD HH:MM:SS") from exc


def _round2(value: float) -> float:
    return round(value, 2)


class TradeCloseService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def record_sell(
        self,
        position_id: str,
        price: float,
        quantity: int,
        trade_time: Optional[str] = None,
        reason: Optional[str] = None,
        discipline_tag: Optional[str] = None,
        source_alert_id: Optional[str] = None,
        notes: Optional[str] = None,
        fee: float = 0.0,
        tax: float = 0.0,
    ) -> dict:
        if price <= 0:
            raise TradeCloseError(400, "卖出价格必须大于 0")
        if quantity <= 0:
            raise TradeCloseError(400, "卖出数量必须大于 0")

        discipline_tag = discipline_tag or "manual_other"
        if discipline_tag not in ALLOWED_DISCIPLINE_TAGS:
            raise TradeCloseError(400, "不支持的纪律标签")

        parsed_time = _parse_dt(trade_time)
        trade_time_str = parsed_time.strftime("%Y-%m-%d %H:%M:%S")
        trade_id = f"tr_sell_{_uuid_short()}"

        with self.sqlite_store.get_conn() as conn:
            pos = conn.execute(
                "SELECT * FROM positions WHERE position_id = ?",
                (position_id,),
            ).fetchone()
            if not pos:
                raise TradeCloseError(404, "持仓记录不存在")
            if pos["status"] != "open":
                raise TradeCloseError(400, "该持仓已关闭")
            if quantity > pos["available_quantity"]:
                raise TradeCloseError(400, "卖出数量超过可用数量")

            cost_price = float(pos["cost_price"])
            realized_pnl = _round2((price - cost_price) * quantity - fee - tax)
            return_pct = _round2((price - cost_price) / cost_price * 100)
            amount = _round2(price * quantity)
            new_qty = int(pos["quantity"]) - quantity
            new_available = int(pos["available_quantity"]) - quantity
            new_status = "closed" if new_qty == 0 else "open"
            opened_at = _parse_dt(pos["opened_at"])
            holding_days = max(0, (parsed_time.date() - opened_at.date()).days)
            total_realized = _round2((pos["realized_pnl"] or 0.0) + realized_pnl)
            is_t1_compliant = 1 if parsed_time.date() > opened_at.date() else 0

            # 计算累计收益率（必须在 trades INSERT 之前，以免 double-count）
            if new_status == "closed":
                prev_sold = conn.execute(
                    "SELECT COALESCE(SUM(quantity), 0) FROM trades WHERE position_id = ? AND side = 'sell'",
                    (position_id,),
                ).fetchone()[0]
                total_shares = prev_sold + quantity
                total_cost_basis = _round2(cost_price * total_shares)
                cumulative_return_pct = _round2(total_realized / total_cost_basis * 100) if total_cost_basis > 0 else 0.0
            else:
                cumulative_return_pct = None

            conn.execute("""
                INSERT INTO trades (
                    trade_id, position_id, code, name, side, price, quantity,
                    trade_time, amount, fee, tax, notes, realized_pnl,
                    return_pct, reason, discipline_tag, source_alert_id,
                    is_t1_compliant, holding_days, updated_at
                ) VALUES (?, ?, ?, ?, 'sell', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (
                trade_id, position_id, pos["code"], pos["name"], price, quantity,
                trade_time_str, amount, fee, tax, notes, realized_pnl, return_pct,
                reason, discipline_tag, source_alert_id, is_t1_compliant, holding_days,
            ))

            discipline_summary = json.dumps({
                "tag": discipline_tag,
                "reason": reason,
                "source_alert_id": source_alert_id,
            }, ensure_ascii=False)

            conn.execute("""
                UPDATE positions
                SET quantity = ?,
                    available_quantity = ?,
                    status = ?,
                    closed_at = ?,
                    realized_pnl = ?,
                    closed_reason = ?,
                    closed_trade_id = ?,
                    realized_return_pct = ?,
                    holding_days = ?,
                    discipline_summary = ?,
                    last_sell_price = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE position_id = ?
            """, (
                new_qty, new_available, new_status,
                trade_time_str if new_status == "closed" else None,
                total_realized, reason if new_status == "closed" else None,
                trade_id if new_status == "closed" else None,
                cumulative_return_pct,
                holding_days if new_status == "closed" else None,
                discipline_summary if new_status == "closed" else None,
                price, position_id,
            ))

        StrategyMemoryService(self.sqlite_store, self.duckdb_store).refresh_trade_links()

        return {
            "status": "success",
            "trade_id": trade_id,
            "position_id": position_id,
            "position_status": new_status,
            "remaining_quantity": new_qty,
            "realized_pnl": realized_pnl,
            "total_realized_pnl": total_realized,
            "realized_return_pct": cumulative_return_pct,
            "holding_days": holding_days,
            "message": "卖出记录已保存，持仓已关闭。" if new_status == "closed" else "卖出记录已保存，持仓仍未完全关闭。",
        }
