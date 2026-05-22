"""V3.19 theme radar — builds theme candidates from Top10 predictions."""
from __future__ import annotations

from collections import defaultdict
from hot_stock_agent.analysis.theme_taxonomy import collect_theme_labels


def build_theme_radar(
    predictions: list,
    top_sector_name: str = "",
    turnover_context: dict | None = None,
    mode: str = "pre_market",
) -> dict:
    top10 = list(predictions or [])[:10]
    grouped = defaultdict(list)
    invalid_by_label = {}

    if top_sector_name:
        top_sector_check = collect_theme_labels({"sector_name": top_sector_name})
        for item in top_sector_check["invalid_labels"]:
            invalid_by_label[item["label"]] = item

    for stock in top10:
        labels = collect_theme_labels(stock)
        for item in labels["invalid_labels"]:
            invalid_by_label[item["label"]] = item
        for label in labels["tradable_labels"]:
            grouped[label].append(stock)

    candidates = []
    for label, stocks in grouped.items():
        matched_count = len(stocks)
        # Score based on matched_count, evidence completeness, turnover validation
        top10_score = min(60, matched_count * 12)  # max 60 for 5+ matches
        turnover_score = _turnover_theme_score(label, turnover_context)
        score = top10_score + turnover_score
        status = _theme_status(score, matched_count)
        candidates.append({
            "theme_name": label,
            "status": status,
            "confidence": _confidence(score),
            "score": score,
            "matched_count": matched_count,
            "matched_stocks": [item.get("ts_code", "") for item in stocks],
            "evidence": [f"Top10 中 {matched_count} 只股票匹配{label}"],
            "missing_evidence": _missing_evidence(turnover_context),
            "is_tradable_theme": True,
        })

    candidates.sort(key=lambda item: (-item["score"], -item["matched_count"], item["theme_name"]))
    # Filter: matched_count >= 2 or has turnover/limit-up evidence
    candidates_filtered = []
    scattered = []
    for c in candidates:
        if c["matched_count"] >= 2 or c.get("score", 0) >= 30:
            candidates_filtered.append(c)
        else:
            scattered.append(c)
    theme_status = "主线未确认"
    if candidates_filtered and candidates_filtered[0]["score"] >= 40:
        theme_status = "主线候选"
    elif candidates_filtered:
        theme_status = "主线候选未完全确认"

    return {
        "theme_status": theme_status,
        "theme_candidates": candidates_filtered,
        "scattered_themes": scattered,
        "invalid_theme_labels": list(invalid_by_label.values()),
        "mode": mode,
    }


def attach_theme_membership(predictions: list, radar: dict) -> list:
    candidates = radar.get("theme_candidates", [])
    candidate_names = [item["theme_name"] for item in candidates]
    confirmed_names = [item["theme_name"] for item in candidates if item.get("status") == "主线确认"]
    enriched = []
    for stock in predictions or []:
        labels = collect_theme_labels(stock)
        matched = [label for label in labels["tradable_labels"] if label in candidate_names]
        item = dict(stock)
        item["theme_membership"] = {
            "matched_themes": matched,
            "is_in_confirmed_theme": any(label in confirmed_names for label in matched),
            "is_in_candidate_theme": bool(matched),
            "theme_evidence": [f"命中{label}" for label in matched],
            "invalid_theme_labels": labels["invalid_labels"],
        }
        enriched.append(item)
    return enriched


def _turnover_theme_score(theme_name: str, turnover_context: dict | None) -> int:
    if not turnover_context or turnover_context.get("data_status") != "available":
        return 0
    count = 0
    for leader in turnover_context.get("leaders", []):
        if theme_name in (leader.get("theme_tags") or []):
            count += 1
    return min(25, count * 8)


def _theme_status(score: int, matched_count: int) -> str:
    if score >= 55 and matched_count >= 3:
        return "主线确认"
    if score >= 40:
        return "候选"
    if score >= 24:
        return "观察候选"
    return "未确认"


def _confidence(score: int) -> str:
    if score >= 55:
        return "高"
    if score >= 40:
        return "中"
    return "低"


def _missing_evidence(turnover_context: dict | None) -> list:
    if not turnover_context or turnover_context.get("data_status") != "available":
        return ["昨日成交额核心承接数据不足"]
    return []
