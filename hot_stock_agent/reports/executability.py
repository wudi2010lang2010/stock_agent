"""Report executability adapter: output-only trading practicality fields."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, time

from hot_stock_agent.trading.personal_filter import apply_personal_filter


LATE_PREMARKET_WARNING = "当前已过开盘时间，本报告只能作为盘中补充观察，不可按盘前计划直接执行。"
DOWNGRADED_BUY_TIMING = "等待盘中确认，不追高"


def build_run_phase(mode: str, generated_dt: datetime | None = None) -> dict:
    generated_dt = generated_dt or datetime.now()
    if mode == "pre_market" and generated_dt.time() >= time(9, 30):
        return {
            "run_phase": "盘中补跑",
            "is_late_premarket": True,
            "late_warning": LATE_PREMARKET_WARNING,
        }
    if mode == "pre_market":
        return {"run_phase": "盘前", "is_late_premarket": False, "late_warning": ""}
    return {"run_phase": mode, "is_late_premarket": False, "late_warning": ""}


def market_permission_allows_attack(market_context) -> bool:
    return getattr(market_context, "market_permission", "") == "可进攻"


def should_downgrade_top3(market_context, top_predictions: list[dict]) -> bool:
    if not market_permission_allows_attack(market_context):
        return True
    for item in top_predictions:
        funnel = item.get("funnel_checks") or {}
        if funnel.get("market_allowed") == "不通过":
            return True
    return False


def adapt_prediction_for_report(
    prediction: dict,
    market_context,
    funnel_checks: dict,
    report_downgraded: bool,
) -> dict:
    entry = deepcopy(prediction)
    entry["funnel_checks"] = funnel_checks
    entry["personal_filter"] = apply_personal_filter(entry)
    reasons = _downgrade_reasons(market_context, funnel_checks, entry["personal_filter"], report_downgraded)
    entry["execution_downgrade_reasons"] = reasons

    original_strategy = deepcopy(entry.get("trading_strategy_original") or entry.get("trading_strategy", {}) or {})
    if original_strategy:
        entry["trading_strategy_original"] = original_strategy
    if report_downgraded or not entry["personal_filter"]["tradable"]:
        strategy = deepcopy(original_strategy)
        strategy["buy_timing"] = DOWNGRADED_BUY_TIMING
        entry["trading_strategy"] = strategy
    return entry


def personal_filter_text(personal_filter: dict) -> str:
    if not personal_filter.get("tradable"):
        return "不适合当前账户"
    if personal_filter.get("warnings"):
        return "需降低仓位"
    return "可交易"


def _downgrade_reasons(
    market_context,
    funnel_checks: dict,
    personal_filter: dict,
    report_downgraded: bool,
) -> list[str]:
    reasons = []
    permission = getattr(market_context, "market_permission", "")
    if permission and permission != "可进攻":
        reasons.append("市场许可不足")
    if funnel_checks.get("market_allowed") == "不通过":
        reasons.append("大盘不通过")
    for reason in personal_filter.get("block_reasons", []):
        reasons.append(reason)
    for warning in personal_filter.get("warnings", []):
        reasons.append(warning)
    if report_downgraded and not reasons:
        reasons.append("报告降级观察")
    return list(dict.fromkeys(reasons))
