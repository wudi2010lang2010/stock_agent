"""排序、断点、Top 20 输出 + reason_short 规则引擎 + 同题材熔断"""
from typing import List
from ...config import settings


def build_reason_short(signals: dict) -> str:
    """拼接 2~3 个最强数值信号（Python 规则，不用 LLM）"""
    reasons = []
    ths_rank = signals.get("ths_rank")
    if ths_rank is not None and ths_rank <= 10:
        reasons.append(f"同花顺热榜#{int(ths_rank)}")
    dc_rank = signals.get("dc_rank")
    if dc_rank is not None and dc_rank <= 10:
        reasons.append(f"东财热榜#{int(dc_rank)}")
    if signals.get("is_limit_up"):
        reasons.append("涨停")
    if signals.get("is_sector_leader"):
        reasons.append("板块龙头")
    if signals.get("macd_score", 0) >= 80:
        reasons.append("MACD金叉")
    if len(reasons) < 2 and signals.get("north_net_amount", 0) > 1e8:
        reasons.append("北向净买")
    return "，".join(reasons[:3]) if reasons else "多维度综合领先"


def aggregate_ranks(
    sorted_signals: dict,
    conflict_results: dict,
    concept_detail_map: dict,
) -> list:
    """
    将排序后的 signals 与 conflict_results 合并，产出 Top 20 列表。
    """
    results = []
    for rank_idx, (code, sig) in enumerate(sorted_signals.items(), start=1):
        entry = {
            "rank": rank_idx,
            "ts_code": code,
            "name": sig.get("name", ""),
            "total_score": round(sig.get("total_score", 0), 1),
            "first_score": round(sig.get("first_score", 0), 1),
            "dimensions": {
                "popularity": round(sig.get("popularity", 0), 1),
                "capital_flow": round(sig.get("capital_flow", 0), 1),
                "technical": round(sig.get("technical", 0), 1),
                "concept": round(sig.get("concept", 0), 1),
                "institutional": round(sig.get("institutional", 0), 1),
            },
            "risk_level": sig.get("risk_level", "低"),
            "risk_flags": sig.get("risk_flags", []),
            "reason_short": sig.get("reason_short", ""),
            "sector_name": sig.get("raw", {}).get("sector_name", sig.get("sector_name", "")),
            "concept_tags": _build_concept_tags(sig.get("raw", {}), concept_detail_map.get(code, [])),
            "raw": sig.get("raw", {}),
            "data_quality": sig.get("data_quality", {}),
            "capital_tide": sig.get("capital_tide", {}),
        }

        if code in conflict_results:
            cr = conflict_results[code]
            entry["conflict_alerts"] = cr.get("conflict_alerts", [])
            entry["game_state"] = cr.get("game_state", "")
            entry["is_alpha"] = cr.get("is_alpha", False)
            entry["alpha_type"] = cr.get("alpha_type", "")

        if rank_idx <= 5:
            from ...context.top5_strategy import build_top5_strategy
            entry["trading_strategy"] = build_top5_strategy(entry)
        elif rank_idx <= 10:
            entry["watch_strategy"] = "仅作为观察池，等待板块和个股强确认，不输出完整交易计划。"

        results.append(entry)

    results = apply_sector_limit(results, concept_detail_map)
    return results


def _build_concept_tags(raw: dict, concept_names: list) -> list:
    tags = []
    for source in (raw.get("ths_reason_tags", []), concept_names or []):
        if isinstance(source, str):
            source = [source]
        for item in source:
            text = str(item or "").strip()
            if text and text not in tags:
                tags.append(text)
    return tags[:8]


def apply_sector_limit(top_candidates: list, concept_detail: dict) -> list:
    """Top 10 中同一核心概念不得超过 3 只。第 4 只触发 OVEREXPOSED。"""
    concept_counts = {}
    for stock in top_candidates:
        concepts = concept_detail.get(stock["ts_code"], [])
        blocked = False
        for c in concepts:
            if concept_counts.get(c, 0) >= settings.CANDIDATE_SECTOR_LIMIT:
                stock["tag"] = "OVEREXPOSED"
                stock.setdefault("risk_flags", []).append("题材熔断")
                blocked = True
                break
        if not blocked:
            for c in concepts:
                concept_counts[c] = concept_counts.get(c, 0) + 1
    return top_candidates
