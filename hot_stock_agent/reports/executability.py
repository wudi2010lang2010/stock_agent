"""Report executability adapter: output-only trading practicality fields."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, time
from zoneinfo import ZoneInfo

from hot_stock_agent.trading.personal_filter import apply_personal_filter
from hot_stock_agent.reports.theme_filter import is_excluded_theme


CST = ZoneInfo("Asia/Shanghai")
AUCTION_START = time(9, 15)
MARKET_OPEN = time(9, 30)
MARKET_CLOSE = time(15, 0)

AUCTION_WARNING = "当前处于竞价阶段，不可按盘前计划直接执行。"
LATE_PREMARKET_WARNING = "当前已过开盘时间，本报告只能作为盘中补充观察，不可按盘前计划直接执行。"
POST_MARKET_WARNING = "报告生成时间已过当日收盘，不可用于当天实盘执行，只能用于复盘验证。"
DOWNGRADED_BUY_TIMING = "等待盘中确认，不追高"


def _now_cst() -> datetime:
    return datetime.now(CST)


def build_run_phase(mode: str, generated_dt: datetime | None = None) -> dict:
    generated_dt = generated_dt or _now_cst()
    if mode == "pre_market":
        t = generated_dt.time()
        if t >= MARKET_CLOSE:
            return {
                "run_phase": "盘后回放",
                "is_late_premarket": False,
                "is_post_market": True,
                "late_warning": POST_MARKET_WARNING,
            }
        if t >= MARKET_OPEN:
            return {
                "run_phase": "盘中补跑",
                "is_late_premarket": True,
                "is_post_market": False,
                "late_warning": LATE_PREMARKET_WARNING,
            }
        if t >= AUCTION_START:
            return {
                "run_phase": "竞价阶段",
                "is_late_premarket": False,
                "is_auction": True,
                "is_post_market": False,
                "late_warning": AUCTION_WARNING,
            }
        return {
            "run_phase": "盘前",
            "is_late_premarket": False,
            "is_post_market": False,
            "late_warning": "",
        }
    return {"run_phase": mode, "is_late_premarket": False, "is_post_market": False, "late_warning": ""}


def resolve_report_mode(mode: str, run_phase: dict) -> str:
    if run_phase.get("is_post_market"):
        return "post_market_replay"
    if run_phase.get("is_auction"):
        return "auction"
    if run_phase.get("is_late_premarket"):
        return "late_premarket"
    return mode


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
        strategy = _strategy_for_report(entry, market_context, original_strategy)
        strategy["buy_timing"] = DOWNGRADED_BUY_TIMING
        entry["trading_strategy"] = strategy
    return entry


def personal_filter_text(personal_filter: dict) -> str:
    if not personal_filter.get("tradable"):
        return "不适合当前账户"
    if personal_filter.get("warnings"):
        return "需降低仓位"
    return "可交易"


def _strategy_for_report(entry: dict, market_context, strategy: dict) -> dict:
    result = deepcopy(strategy)
    conditions = list(result.get("entry_conditions", []) or [])
    theme_text = _theme_condition_text(entry, market_context)
    replaced = False
    normalized = []
    for condition in conditions:
        text = str(condition)
        if "所属题材" in text or "所属板块" in text:
            normalized.append(theme_text)
            replaced = True
        else:
            normalized.append(text)
    if not replaced:
        normalized.append(theme_text)
    result["entry_conditions"] = normalized
    return result


def _theme_condition_text(entry: dict, market_context) -> str:
    theme = _select_execution_theme(entry, market_context)
    if theme:
        return f"所属题材 {theme} 需要同步走强。"
    return "所属题材未强确认，需等待盘中板块共振。"


def _select_execution_theme(entry: dict, market_context) -> str:
    raw = entry.get("raw", {}) or {}
    sector_name = str(entry.get("sector_name") or raw.get("sector_name") or "").strip()
    if sector_name:
        return sector_name

    top_sector = str(getattr(market_context, "top_sector_name", "") or "").strip()
    concept_tags = entry.get("concept_tags") or raw.get("concept_tags") or []
    for tag in concept_tags:
        tag_text = str(tag).strip()
        if tag_text and top_sector and (tag_text in top_sector or top_sector in tag_text):
            return tag_text

    ths_tags = entry.get("ths_reason_tags") or raw.get("ths_reason_tags") or []
    if isinstance(ths_tags, str):
        ths_tags = [tag.strip() for tag in ths_tags.split("，")]
    for tag in ths_tags:
        tag_text = str(tag).strip()
        if tag_text and not is_excluded_theme(tag_text):
            return tag_text

    return str(raw.get("context_theme_name", "") or "").strip()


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
