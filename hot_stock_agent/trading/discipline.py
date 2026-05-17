"""T+1 与交易纪律评估。"""
from __future__ import annotations

from typing import Any

from hot_stock_agent.trading.calendar import can_sell_t1 as calendar_can_sell_t1
from hot_stock_agent.trading.calendar import normalize_date


def calc_return_pct(cost: float, current: float) -> float:
    """计算收益率百分比。"""
    if cost <= 0:
        raise ValueError("成本价必须大于 0")
    return round((current - cost) / cost * 100, 2)


def evaluate_loss_guard(cost: float, current: float) -> dict[str, Any]:
    """评估 -3%、-4%、-5% 亏损纪律。"""
    return_pct = calc_return_pct(cost, current)
    if return_pct <= -5.0:
        return {
            "level": "discipline_stop",
            "message": "触及 -5% 纪律线",
            "return_pct": return_pct,
        }
    if return_pct <= -4.0:
        return {
            "level": "strong_risk",
            "message": "接近 -5% 纪律线，强风险提示",
            "return_pct": return_pct,
        }
    if return_pct <= -3.0:
        return {
            "level": "watch",
            "message": "亏损达到 -3%，进入预警",
            "return_pct": return_pct,
        }
    return {
        "level": "normal",
        "message": "未触发亏损纪律",
        "return_pct": return_pct,
    }


def can_sell_t1(buy_date: str, current_date: str) -> bool:
    """A 股 T+1：下一个交易日及之后才可卖。"""
    return calendar_can_sell_t1(buy_date, current_date)


def evaluate_position(
    trade: dict[str, Any],
    current_price: float,
    current_date: str,
) -> dict[str, Any]:
    """评估单个持仓在当前价格下的纪律动作。"""
    cost = float(trade["buy_price"])
    return_pct = calc_return_pct(cost, current_price)
    buy_date = _extract_date(str(trade["buy_time"]))
    can_sell = can_sell_t1(buy_date, current_date)
    loss_guard = evaluate_loss_guard(cost, current_price)

    if loss_guard["level"] == "discipline_stop":
        action = "触及 -5% 纪律线，优先止损" if can_sell else "当日不可卖，隔夜高危，次日优先处理"
    elif loss_guard["level"] == "strong_risk":
        action = "强风险提示，控制仓位并准备纪律处理"
    elif loss_guard["level"] == "watch":
        action = "亏损预警，禁止补仓摊平"
    else:
        action = "未触发亏损纪律，按原计划跟踪"

    return {
        "trade_id": trade.get("trade_id", ""),
        "ts_code": trade.get("ts_code", ""),
        "name": trade.get("name", ""),
        "cost": cost,
        "current_price": float(current_price),
        "return_pct": return_pct,
        "can_sell": can_sell,
        "remaining_quantity": int(trade.get("remaining_quantity", 0)),
        "loss_guard": loss_guard,
        "action": action,
    }


def _extract_date(value: str) -> str:
    return normalize_date(value)
