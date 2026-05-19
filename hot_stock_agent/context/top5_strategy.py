def build_top5_strategy(stock: dict) -> dict:
    raw = stock.get("raw", {})
    risk_level = stock.get("risk_level", "中")
    theme = _select_theme(stock)
    volume_ratio = float(raw.get("volume_ratio", 0) or 0)
    tide_phase = (stock.get("capital_tide") or {}).get("phase", "")

    if tide_phase == "退潮":
        position = "防守为主，优先观察；除非核心股放量承接并带动板块回流，否则不追高。"
    elif tide_phase == "冰点":
        position = "轻仓试错或观察，等待新主线确认后再提高仓位。"
    elif tide_phase == "高潮":
        position = "谨慎参与，避免追后排加速，只考虑核心股分歧低吸。"
    elif risk_level == "高":
        position = "谨慎观察，除非竞价和板块同时强确认，否则不追高。"
    elif volume_ratio >= 2:
        position = "标准仓位以下，等待量价确认后分批参与。"
    else:
        position = "轻仓试探，优先等待回踩确认。"

    theme_text = f"所属题材 {theme} 需要同步走强。" if theme else "所属题材未强确认，需等待盘中板块共振。"

    return {
        "buy_timing": _buy_timing_by_tide(tide_phase),
        "entry_conditions": [
            "开盘后价格不低于昨日收盘价附近，不能低开低走。",
            "分时成交量明显放大，且主动买盘持续。",
            theme_text,
        ],
        "take_profit_strategy": [
            "第一止盈位参考盘中冲高 3%-5% 区间，放量封板则保留强势观察。",
            "冲高后跌破分时均价线且板块同步回落时，优先落袋。",
        ],
        "stop_loss_strategy": [
            "跌破开盘价且无法快速收回时降低仓位。",
            "跌破分时均价线并持续放量走弱时止损。",
            "板块不延续或题材证伪时，不等待技术反抽。",
        ],
        "position_suggestion": position,
        "invalid_conditions": [
            "竞价明显不及预期。",
            "开盘低开低走。",
            "所属板块未延续或快速退潮。",
            "放量滞涨或冲高回落。",
        ],
    }


def _buy_timing_by_tide(tide_phase: str) -> str:
    if tide_phase == "退潮":
        return "退潮期不追高，只等待核心股分歧后重新站回分时均价线并带动板块回流。"
    if tide_phase == "冰点":
        return "冰点期以观察为主，只在新主线核心股放量确认后轻仓试错。"
    if tide_phase == "高潮":
        return "高潮期避免开盘追高，优先等待核心股分歧回踩后承接确认。"
    if tide_phase == "回流":
        return "回流期只看核心股承接，放量站稳关键价位后再考虑。"
    return "优先等待竞价不弱、开盘后放量站稳分时均价线，或回踩均价线不破后再考虑。"


def _select_theme(stock: dict) -> str:
    raw = stock.get("raw", {}) or {}
    sector_name = str(stock.get("sector_name") or raw.get("sector_name") or "").strip()
    if sector_name:
        return sector_name

    top_sector = str(stock.get("top_sector_name") or raw.get("market_top_sector_name") or "").strip()
    concept_tags = stock.get("concept_tags") or raw.get("concept_tags") or []
    for tag in concept_tags:
        tag_text = str(tag).strip()
        if tag_text and top_sector and (tag_text in top_sector or top_sector in tag_text):
            return tag_text

    ths_tags = stock.get("ths_reason_tags") or raw.get("ths_reason_tags") or []
    if isinstance(ths_tags, str):
        ths_tags = [ths_tags]
    for tag in ths_tags:
        tag_text = str(tag).strip()
        if tag_text:
            return tag_text

    return str(raw.get("context_theme_name", "") or "").strip()
