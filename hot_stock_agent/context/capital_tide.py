def _clip(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, float(value or 0)))


def analyze_capital_tide(market_context=None, overnight_context: dict = None) -> dict:
    context = overnight_context or {}
    review = context.get("market_review", {})
    themes = context.get("themes", [])

    up_down_ratio = float(getattr(market_context, "up_down_ratio", 0) or 0)
    total_amount = float(getattr(market_context, "total_amount", 0) or 0)
    max_ladder_today = int(getattr(market_context, "max_ladder", 0) or 0)
    sentiment = str(getattr(market_context, "sentiment", "") or "")

    limit_up_count = int(review.get("limit_up_count", 0) or 0)
    limit_down_count = int(review.get("limit_down_count", 0) or 0)
    max_ladder_prev = int(review.get("max_ladder", 0) or 0)

    market_water_level = _clip(limit_up_count * 0.8 + up_down_ratio * 20 + min(total_amount / 200, 20))
    theme_tide_strength = _clip(sum(float(t.get("strength", 0) or 0) for t in themes[:5]) * 20)
    diffusion_score = _clip(len(themes) * 8 + limit_up_count * 0.4)
    crowding_score = _clip(
        max_ladder_prev * 12
        + max_ladder_today * 10
        + sum(float(t.get("crowding_risk", 0) or 0) for t in themes[:5]) * 20
    )
    retreat_score = _clip(limit_down_count * 8 + max(0, 1 - up_down_ratio) * 35)
    return_flow_score = _clip(theme_tide_strength * 0.4 + max(0, 50 - retreat_score) * 0.4)

    if "弱" in sentiment and retreat_score >= 35:
        phase = "退潮"
    elif market_water_level <= 25 and theme_tide_strength <= 25:
        phase = "冰点"
    elif crowding_score >= 70 and retreat_score < 45:
        phase = "高潮"
    elif return_flow_score >= 45 and retreat_score < 40 and theme_tide_strength >= 35:
        phase = "回流"
    elif market_water_level >= 55 and theme_tide_strength >= 35:
        phase = "涨潮"
    else:
        phase = "未知"

    strategy_bias = {
        "涨潮": "可关注核心股突破和回踩确认。",
        "高潮": "降低追高意愿，只看核心分歧低吸。",
        "退潮": "防守为主，避免追后排和高位加速。",
        "冰点": "轻仓观察，等待新主线确认。",
        "回流": "只看旧主线核心股承接，不追后排。",
        "未知": "潮汐不清晰，按原有风控执行。",
    }[phase]

    reason = (
        f"市场水位 {market_water_level:.1f}，题材潮汐 {theme_tide_strength:.1f}，"
        f"拥挤 {crowding_score:.1f}，退潮风险 {retreat_score:.1f}。"
    )

    return {
        "phase": phase,
        "market_water_level": round(market_water_level, 1),
        "theme_tide_strength": round(theme_tide_strength, 1),
        "diffusion_score": round(diffusion_score, 1),
        "crowding_score": round(crowding_score, 1),
        "retreat_score": round(retreat_score, 1),
        "return_flow_score": round(return_flow_score, 1),
        "strategy_bias": strategy_bias,
        "reason": reason,
    }


def apply_capital_tide_to_context(context: dict, market_context=None) -> dict:
    context["capital_tide"] = analyze_capital_tide(market_context, context)
    return context
