"""T+1 与交易纪律评估。"""
from __future__ import annotations

from datetime import datetime
from typing import Any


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
    """A 股 T+1 简化判断：买入日之后才可卖。"""
    return _normalize_date(current_date) > _normalize_date(buy_date)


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
    if len(value) >= 10 and value[4] == "-":
        return datetime.strptime(value[:10], "%Y-%m-%d").strftime("%Y%m%d")
    return value[:8]


def _normalize_date(value: str) -> str:
    if len(value) >= 10 and value[4] == "-":
        return datetime.strptime(value[:10], "%Y-%m-%d").strftime("%Y%m%d")
    return value
