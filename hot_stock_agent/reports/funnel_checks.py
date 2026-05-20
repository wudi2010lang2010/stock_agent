"""Explain candidate funnel checks without changing scores."""
from __future__ import annotations

from hot_stock_agent.reports.sector_matcher import match_sector_theme


def build_funnel_checks(stock: dict, market: dict, emotion: dict) -> dict:
    missing = []
    sentiment = market.get("sentiment")
    dims = stock.get("dimensions", {})
    sector_match = match_sector_theme(market, stock)

    permission = market.get("market_permission", "")
    if permission == "数据不足":
        market_allowed = "仅观察"
    elif not sentiment:
        market_allowed = "待完善"
    elif "弱" in str(sentiment):
        market_allowed = "不通过"
    elif permission and permission not in ("可进攻", ""):
        market_allowed = "低仓通过"
    else:
        market_allowed = "通过"
    emotion_supported = emotion.get("emotion_supported",
        "待完善" if not emotion.get("cycle")
        else "谨慎" if emotion.get("cycle") in ("冰点", "退潮", "分歧")
        else "通过"
    )
    sector_confirmed = sector_match["status"]
    technical_trigger = _technical_trigger(stock, dims)
    capital_confirmed = _capital_confirmed(stock, dims)
    risk_filter = "不通过" if stock.get("risk_level") == "高" else "通过" if stock.get("risk_level") else "待完善"

    for name, value in {
        "market_allowed": market_allowed,
        "sector_confirmed": sector_confirmed,
        "technical_trigger": technical_trigger,
        "capital_confirmed": capital_confirmed,
    }.items():
        if value == "待完善":
            missing.append(name)

    summary = "；".join(
        [
            f"大盘{market_allowed}",
            f"情绪{emotion_supported}",
            f"板块{sector_confirmed}",
            f"技术{technical_trigger}",
            f"资金{capital_confirmed}",
            f"风控{risk_filter}",
        ]
    )
    if missing:
        summary += "；缺少 " + ",".join(missing)

    return {
        "market_allowed": market_allowed,
        "emotion_supported": emotion_supported,
        "sector_confirmed": sector_confirmed,
        "activity_filter": "待完善",
        "technical_trigger": technical_trigger,
        "capital_confirmed": capital_confirmed,
        "risk_filter": risk_filter,
        "summary": summary,
    }


def _technical_trigger(stock: dict, dims: dict) -> str:
    if "technical" in dims:
        return "通过" if _safe_float(dims.get("technical")) >= 70 else "谨慎"
    pct = _safe_float(stock.get("pct_chg"))
    volume_ratio = _safe_float(stock.get("volume_ratio"))
    if pct == 0 and volume_ratio == 0:
        return "待完善"
    if pct >= 3 and volume_ratio >= 1.5:
        return "通过"
    if pct > 0 or volume_ratio >= 1.2:
        return "谨慎"
    return "谨慎"


def _capital_confirmed(stock: dict, dims: dict) -> str:
    if "capital_flow" in dims:
        return "通过" if _safe_float(dims.get("capital_flow")) >= 70 else "谨慎"
    amount = _safe_float(stock.get("amount"))
    turnover = _safe_float(stock.get("turnover_rate"))
    volume_ratio = _safe_float(stock.get("volume_ratio"))
    if amount == 0 and turnover == 0 and volume_ratio == 0:
        return "待完善"
    if amount >= 1_000_000_000 and turnover >= 5 and volume_ratio >= 1.2:
        return "通过"
    if amount >= 300_000_000 or turnover >= 3 or volume_ratio >= 1.0:
        return "谨慎"
    return "谨慎"


def _safe_float(value) -> float:
    try:
        if value is None:
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0
