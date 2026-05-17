"""真实交易账本。

只记录用户手动告知的买卖行为，不代表系统自动下单。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


DEFAULT_STOP_LOSS_PCT = -5.0


def load_ledger(path: Path) -> dict[str, Any]:
    """读取交易账本；不存在时返回空账本。"""
    if not path.exists():
        return {"version": 1, "trades": []}

    with open(path, "r", encoding="utf-8") as f:
        ledger = json.load(f)

    ledger.setdefault("version", 1)
    ledger.setdefault("trades", [])
    return ledger


def save_ledger(path: Path, ledger: dict[str, Any]) -> None:
    """保存交易账本。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=2)


def record_buy(
    path: Path,
    *,
    ts_code: str,
    name: str,
    price: float,
    quantity: int,
    buy_time: str,
    reason: str = "",
    strategy_tags: list[str] | None = None,
    source_reports: dict | None = None,
) -> dict[str, Any]:
    """登记一笔真实买入。"""
    ledger = load_ledger(path)
    trade_id = _build_trade_id(ledger, ts_code, buy_time)
    trade = {
        "trade_id": trade_id,
        "ts_code": ts_code,
        "name": name,
        "buy_price": float(price),
        "quantity": int(quantity),
        "remaining_quantity": int(quantity),
        "buy_time": buy_time,
        "status": "open",
        "stop_loss_pct": DEFAULT_STOP_LOSS_PCT,
        "reason": reason,
        "strategy_tags": list(strategy_tags or []),
        "source_reports": dict(source_reports or {}),
        "sells": [],
    }
    ledger["trades"].append(trade)
    save_ledger(path, ledger)
    return trade


def record_sell(
    path: Path,
    *,
    trade_id: str,
    price: float,
    quantity: int,
    sell_time: str,
    reason: str = "",
) -> dict[str, Any]:
    """登记一笔真实卖出。"""
    ledger = load_ledger(path)
    trade = _find_trade(ledger, trade_id)
    sell_quantity = int(quantity)
    remaining_quantity = int(trade.get("remaining_quantity", trade.get("quantity", 0)))
    if sell_quantity <= 0:
        raise ValueError("卖出数量必须大于 0")
    if sell_quantity > remaining_quantity:
        raise ValueError("卖出数量不能超过剩余持仓")

    buy_price = float(trade["buy_price"])
    sell_price = float(price)
    realized_pnl = round((sell_price - buy_price) * sell_quantity, 2)
    sell_record = {
        "sell_time": sell_time,
        "price": sell_price,
        "quantity": sell_quantity,
        "reason": reason,
        "realized_pnl": realized_pnl,
        "return_pct": _calc_return_pct(buy_price, sell_price),
    }

    trade.setdefault("sells", []).append(sell_record)
    trade["remaining_quantity"] = remaining_quantity - sell_quantity
    trade["realized_pnl"] = round(
        sum(float(sell.get("realized_pnl", 0.0)) for sell in trade["sells"]),
        2,
    )
    if trade["remaining_quantity"] == 0:
        trade["status"] = "closed"
        trade["closed_time"] = sell_time
        trade["return_pct"] = _calc_trade_return_pct(trade)

    save_ledger(path, ledger)
    return trade


def summarize_closed_trades(ledger: dict[str, Any], limit: int | None = None) -> dict[str, Any]:
    """统计真实已闭合交易。"""
    closed_trades = [
        trade for trade in ledger.get("trades", [])
        if trade.get("status") == "closed"
    ]
    if limit is not None:
        closed_trades = closed_trades[-limit:]

    returns = [float(trade.get("return_pct", 0.0)) for trade in closed_trades]
    pnl_values = [float(trade.get("realized_pnl", 0.0)) for trade in closed_trades]
    wins = sum(1 for value in returns if value > 0)
    losses = sum(1 for value in returns if value <= 0)
    total = len(closed_trades)

    return {
        "total_closed_trades": total,
        "wins": wins,
        "losses": losses,
        "win_rate": round(wins / total, 3) if total else 0.0,
        "average_return_pct": round(sum(returns) / total, 2) if total else 0.0,
        "max_gain_pct": round(max(returns), 2) if returns else 0.0,
        "max_loss_pct": round(min(returns), 2) if returns else 0.0,
        "cumulative_realized_pnl": round(sum(pnl_values), 2),
    }


def _build_trade_id(ledger: dict[str, Any], ts_code: str, buy_time: str) -> str:
    timestamp = _format_trade_timestamp(buy_time)
    prefix = f"{timestamp}-{ts_code}"
    existing = [
        trade.get("trade_id", "")
        for trade in ledger.get("trades", [])
        if str(trade.get("trade_id", "")).startswith(f"{prefix}-")
    ]
    return f"{prefix}-{len(existing) + 1}"


def _format_trade_timestamp(value: str) -> str:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y%m%d%H%M%S"):
        try:
            return datetime.strptime(value, fmt).strftime("%Y%m%d%H%M%S")
        except ValueError:
            continue
    raise ValueError("buy_time 必须是 YYYY-MM-DD HH:MM:SS 或 YYYYMMDDHHMMSS")


def _find_trade(ledger: dict[str, Any], trade_id: str) -> dict[str, Any]:
    for trade in ledger.get("trades", []):
        if trade.get("trade_id") == trade_id:
            return trade
    raise ValueError(f"未找到交易: {trade_id}")


def _calc_return_pct(cost: float, current: float) -> float:
    if cost <= 0:
        raise ValueError("成本价必须大于 0")
    return round((current - cost) / cost * 100, 2)


def _calc_trade_return_pct(trade: dict[str, Any]) -> float:
    cost = float(trade["buy_price"]) * int(trade["quantity"])
    if cost <= 0:
        raise ValueError("交易成本必须大于 0")
    return round(float(trade.get("realized_pnl", 0.0)) / cost * 100, 2)
