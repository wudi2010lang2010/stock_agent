"""Turnover risk label classification for report risk wording only."""
from __future__ import annotations


TURNOVER_LABELS = {"健康高换手", "高位爆量分歧", "放量滞涨", "冲高回落", "换手异常"}


def classify_turnover_risk(turnover_rate, pct_chg, close, open, high, low, volume_ratio) -> str:
    turnover_rate = _normalize_turnover_rate(turnover_rate)
    pct_chg = _safe_float(pct_chg)
    close = _safe_float(close)
    open_price = _safe_float(open)
    high = _safe_float(high)
    low = _safe_float(low)
    volume_ratio = _safe_float(volume_ratio)

    upper_shadow_ratio = _upper_shadow_ratio(open_price, close, high, low)
    if volume_ratio >= 2.5 and pct_chg < 2:
        return "放量滞涨"
    if upper_shadow_ratio >= 0.45 and (pct_chg <= 5 or close <= open_price):
        return "冲高回落"
    if turnover_rate >= 15 and (volume_ratio >= 2.2 or volume_ratio == 0):
        return "高位爆量分歧"
    if turnover_rate >= 8 and volume_ratio >= 3:
        return "高位爆量分歧"
    if turnover_rate >= 8 and pct_chg >= 2 and upper_shadow_ratio < 0.35 and volume_ratio <= 3:
        return "健康高换手"
    return "换手异常"


def is_turnover_risk_label(label: str) -> bool:
    return label in TURNOVER_LABELS


def _upper_shadow_ratio(open_price: float, close: float, high: float, low: float) -> float:
    day_range = max(high - low, 0)
    if day_range <= 0:
        return 0.0
    body_top = max(open_price, close)
    upper_shadow = max(high - body_top, 0)
    return upper_shadow / day_range


def _safe_float(value) -> float:
    try:
        if value is None:
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _normalize_turnover_rate(value) -> float:
    rate = _safe_float(value)
    if 0 < rate <= 1:
        return rate * 100
    return rate
