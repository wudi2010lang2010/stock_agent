"""Personal account suitability filter for report wording only."""
from __future__ import annotations

from math import floor


DEFAULT_PERSONAL_PROFILE = {
    "capital": 19000,
    "max_single_position_pct": 0.35,
    "min_lot": 100,
    "allow_star_market": False,
    "allow_bj": False,
    "allow_new_third_board": False,
    "max_stock_price": 80.0,
}


def apply_personal_filter(stock: dict, profile: dict | None = None) -> dict:
    profile = {**DEFAULT_PERSONAL_PROFILE, **(profile or {})}
    ts_code = str(stock.get("ts_code", "") or "")
    price = _price_of(stock)
    warnings = []
    block_reasons = []

    if ts_code.startswith("688") and ts_code.endswith(".SH") and not profile["allow_star_market"]:
        block_reasons.append("科创板权限/风险不适合当前账户")
    if ts_code.endswith(".BJ") and not profile["allow_bj"]:
        block_reasons.append("北交所权限/风险不适合当前账户")
    if _is_new_third_board(ts_code) and not profile["allow_new_third_board"]:
        block_reasons.append("新三板不适合当前账户")
    if price > float(profile["max_stock_price"]):
        warnings.append("高价小资金不友好")

    max_position_amount = float(profile["capital"]) * float(profile["max_single_position_pct"])
    lot_cost = price * int(profile["min_lot"]) if price > 0 else 0
    max_affordable_lots = floor(max_position_amount / lot_cost) if lot_cost > 0 else 0
    estimated_position_amount = round(max_affordable_lots * lot_cost, 2)

    if max_affordable_lots <= 0:
        block_reasons.append("单票仓位纪律下不足一手")

    block_reasons = list(dict.fromkeys(block_reasons))
    warnings = list(dict.fromkeys(warnings))

    return {
        "tradable": len(block_reasons) == 0,
        "max_affordable_lots": int(max_affordable_lots),
        "estimated_position_amount": estimated_position_amount,
        "warnings": warnings,
        "block_reasons": block_reasons,
    }


def apply_personal_filters(predictions: list[dict], profile: dict | None = None) -> list[dict]:
    result = []
    for item in predictions:
        entry = dict(item)
        entry["personal_filter"] = apply_personal_filter(entry, profile)
        result.append(entry)
    return result


def _price_of(stock: dict) -> float:
    for key in ("close", "price", "latest_price"):
        try:
            value = stock.get(key)
            if value is not None and float(value) > 0:
                return float(value)
        except (TypeError, ValueError):
            continue
    raw = stock.get("raw") or {}
    for key in ("close", "price", "latest_price"):
        try:
            value = raw.get(key)
            if value is not None and float(value) > 0:
                return float(value)
        except (TypeError, ValueError):
            continue
    return 0.0


def _is_new_third_board(ts_code: str) -> bool:
    return ts_code.startswith("4") or ts_code.startswith("8")
