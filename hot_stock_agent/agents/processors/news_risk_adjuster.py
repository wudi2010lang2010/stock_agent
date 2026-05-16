def apply_news_risk_adjustment(predictions: list[dict], stock_news_risks: dict) -> list[dict]:
    adjusted = []
    for item in predictions:
        entry = dict(item)
        risks = stock_news_risks.get(entry.get("ts_code", ""), []) if stock_news_risks else []
        penalty = _risk_penalty(risks)
        if penalty:
            entry["news_risk_penalty"] = penalty
            entry["stock_news_risks"] = risks
            entry["total_score"] = round(float(entry.get("total_score", 0) or 0) - penalty, 1)
            flags = entry.setdefault("risk_flags", [])
            for risk in risks:
                label = risk.get("risk", "")
                if label and label not in flags:
                    flags.append(label)
            entry["reason_short"] = f"{entry.get('reason_short', '')}；个股新闻风险扣分".strip("；")
        adjusted.append(entry)

    adjusted.sort(key=lambda x: float(x.get("total_score", 0) or 0), reverse=True)
    for idx, entry in enumerate(adjusted, start=1):
        entry["rank"] = idx
        entry.pop("trading_strategy", None)
        entry.pop("watch_strategy", None)
        if idx <= 5:
            from hot_stock_agent.context.top5_strategy import build_top5_strategy
            entry["trading_strategy"] = build_top5_strategy(entry)
        elif idx <= 10:
            entry["watch_strategy"] = "仅作为观察池，等待板块和个股强确认，不输出完整交易计划。"
    return adjusted


def _risk_penalty(risks: list[dict]) -> float:
    weights = {
        "监管风险": 6.0,
        "问询风险": 5.0,
        "减持风险": 5.0,
        "业绩下滑": 4.0,
        "交易异常波动": 3.0,
        "无重大事项支撑": 3.0,
    }
    total = 0.0
    seen = set()
    for item in risks or []:
        label = item.get("risk", "")
        if not label or label in seen:
            continue
        seen.add(label)
        total += weights.get(label, 2.0)
    return min(12.0, total)
