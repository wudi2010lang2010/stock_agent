"""Market permission arbitration for premarket reports."""
from __future__ import annotations


def resolve_market_permission(market_context, cycle_state=None, capital_tide=None) -> dict:
    cycle = (cycle_state or {}).get("cycle", "")
    phase = (capital_tide or {}).get("phase", "")
    quality = getattr(market_context, "market_context_quality", "low")
    sentiment = str(getattr(market_context, "sentiment", "") or "")
    money_loss = str(getattr(market_context, "money_loss_effect", "") or "")

    if quality == "low":
        return {"permission": "数据不足", "reason": "市场数据质量低，禁止输出确定性市场判断。"}
    if phase == "冰点":
        return {
            "permission": "禁开新仓",
            "reason": f"资金潮汐冰点，即使短线周期为{cycle or '未知'}，也禁止新开仓。",
        }
    if phase == "退潮":
        return {
            "permission": "只观察",
            "reason": f"资金潮汐退潮，即使短线周期为{cycle or '未知'}，也不允许激进开仓。",
        }
    if money_loss == "强":
        return {"permission": "只观察", "reason": "亏钱效应强，优先防守。"}
    if "弱" in sentiment:
        return {"permission": "低仓试错", "reason": "市场情绪偏弱，只允许低仓试错。"}
    if cycle in ("启动", "主升", "修复") and phase in ("涨潮", "回流"):
        return {
            "permission": "可进攻",
            "reason": f"短线周期{cycle}且资金潮汐{phase}，允许进攻但仍需盘中确认。",
        }
    return {"permission": "低仓试错", "reason": "市场条件未形成强一致，只能低仓试错。"}


def apply_market_permission_to_context(market_context, cycle_state=None, capital_tide=None):
    result = resolve_market_permission(market_context, cycle_state, capital_tide)
    market_context.market_permission = result["permission"]
    market_context.market_permission_reason = result["reason"]
    return market_context
