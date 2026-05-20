"""Buy zone computation — 5 signal types, daily OHLC trigger."""
from __future__ import annotations


def compute_buy_zone(signal_type: str = "continuation", prev_close: float = 10.0,
                     prev_high: float = 10.5, prev_low: float = 9.5) -> dict:
    zones = {
        "continuation": (prev_close * 0.98, prev_close * 1.02),
        "pullback": (prev_close * 0.96, prev_close * 1.00),
        "breakout": (prev_high * 1.00, prev_high * 1.015),
        "limit_relay": (prev_close * 1.02, prev_close * 1.06),
    }
    lower, upper = zones.get(signal_type, zones["continuation"])
    return {
        "signal_type": signal_type,
        "buy_zone_lower": round(lower, 3),
        "buy_zone_upper": round(upper, 3),
    }


def determine_signal_type(prediction: dict) -> str:
    cycle = (prediction.get("short_emotion") or {}).get("cycle", "")
    if cycle in ("高位分歧", "高潮后谨慎"):
        return "pullback"
    if prediction.get("is_alpha"):
        return "breakout"
    if prediction.get("risk_flags") and "涨停" in str(prediction.get("risk_flags", [])):
        return "limit_relay"
    return "continuation"
