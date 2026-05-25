"""五维加权综合评分 + 双轮评分逻辑"""
from ...config import settings


def calculate_scores(
    popularity_data: dict,
    capital_flow_data: dict,
    technical_data: dict,
    concept_data: dict,
    institutional_data: dict,
    candidate_pool: list,
    weights: dict = None,
    overnight_context: dict = None,
    cycle: str = "混沌",
) -> dict:
    """
    双轮评分：
    第一轮：全量 → 热度+资金+技术+题材+券商金股
    第二轮：前 50 名 → 补充 report_rc → 重新计算完整机构维度
    """
    from .signal_processor import process_signals

    if weights is None:
        weights = settings.ADAPTIVE_WEIGHTS.get(cycle, settings.DEFAULT_WEIGHTS)

    # ── 第一轮：全量粗排 ──
    signals = process_signals(
        popularity_data, capital_flow_data, technical_data,
        concept_data, institutional_data, candidate_pool,
        overnight_context=overnight_context,
    )

    round1_scores = []
    for code in signals:
        s = signals[code]
        r1_inst = s["raw"].get("broker_score", 0) * 0.5
        total = (
            weights["popularity"] * s["popularity"] +
            weights["capital_flow"] * s["capital_flow"] +
            weights["technical"] * s["technical"] +
            weights["concept"] * s["concept"] +
            weights["institutional"] * r1_inst
        )
        total = _apply_context_adjustment(total, s)
        s["first_score"] = round(total, 1)
        round1_scores.append((code, total))

    round1_scores.sort(key=lambda x: x[1], reverse=True)
    elite_codes = [c for c, _ in round1_scores[:settings.ELITE_COUNT]]
    print(f"[scoring_engine] Round1 done, Top {settings.ELITE_COUNT}: {elite_codes[:5]}...")
    # ── 第二轮：前 50 精算机构维度 ──
    for code in elite_codes:
        if code in signals:
            report_score = signals[code]["raw"].get("report_score", 0)
            broker_score = signals[code]["raw"].get("broker_score", 0)
            signals[code]["institutional"] = 0.5 * broker_score + 0.5 * report_score

    final_scores = []
    for code in signals:
        s = signals[code]
        total = (
            weights["popularity"] * s["popularity"] +
            weights["capital_flow"] * s["capital_flow"] +
            weights["technical"] * s["technical"] +
            weights["concept"] * s["concept"] +
            weights["institutional"] * s["institutional"]
        )
        total = _apply_context_adjustment(total, s)
        s["total_score"] = round(total, 1)
        final_scores.append((code, total, s))

    final_scores.sort(key=lambda x: x[1], reverse=True)

    sorted_signals = {code: sig for code, _, sig in final_scores}
    print(f"[scoring_engine] 第二轮完成, 共 {len(sorted_signals)} 只")

    return sorted_signals


def _apply_context_adjustment(total_score: float, signals: dict) -> float:
    raw = signals.get("raw", {})
    context_bonus = min(
        8.0,
        0.04 * raw.get("news_catalyst_score", 0)
        + 0.04 * raw.get("sector_continuation_score", 0),
    )
    tide_bonus = min(4.0, 0.5 * raw.get("capital_tide_score", 0))
    context_penalty = min(
        8.0,
        0.15 * raw.get("theme_crowding_penalty", 0)
        + 0.15 * raw.get("retreat_penalty", 0)
        + 0.5 * raw.get("tide_mismatch_penalty", 0)
        + 0.4 * raw.get("event_risk_penalty", 0),
    )
    return total_score + context_bonus + tide_bonus - context_penalty
