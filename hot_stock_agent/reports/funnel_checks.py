"""Explain candidate funnel checks without changing scores."""
from __future__ import annotations


def build_funnel_checks(stock: dict, market: dict, emotion: dict) -> dict:
    missing = []
    sentiment = market.get("sentiment")
    top_sector = market.get("top_sector_name")
    sector = stock.get("sector_name")
    dims = stock.get("dimensions", {})

    market_allowed = "待完善" if not sentiment else "不通过" if "弱" in str(sentiment) else "通过"
    emotion_supported = (
        "待完善"
        if not emotion.get("cycle")
        else "谨慎"
        if emotion.get("cycle") in ("冰点", "退潮", "分歧")
        else "通过"
    )
    sector_confirmed = (
        "待完善"
        if not top_sector or not sector
        else "通过"
        if top_sector == sector
        else "谨慎"
    )
    technical_trigger = (
        "待完善"
        if "technical" not in dims
        else "通过"
        if float(dims.get("technical", 0)) >= 70
        else "谨慎"
    )
    capital_confirmed = (
        "待完善"
        if "capital_flow" not in dims
        else "通过"
        if float(dims.get("capital_flow", 0)) >= 70
        else "谨慎"
    )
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
