"""Trade simulator — OHLC trigger detection + T+1 open sell."""
from __future__ import annotations


def check_trigger(buy_zone_lower: float, buy_zone_upper: float,
                  day_low: float, day_high: float, day_open: float,
                  prev_close: float, limit_up_price: float | None = None) -> tuple:
    """Check if today's OHLC triggered the buy zone."""
    # One-word limit up = unbuyable
    if limit_up_price and day_open >= limit_up_price and day_low >= limit_up_price:
        return False, "daily_ohlc_approx", "low"
    # Gap missed: open too far above buy zone
    if day_open > buy_zone_upper * 1.01:
        return False, "daily_ohlc_approx", "low"
    # OHLC range overlaps with buy zone
    if day_low <= buy_zone_upper and day_high >= buy_zone_lower:
        return True, "daily_ohlc_approx", "low"
    return False, "daily_ohlc_approx", "low"


def simulate_sell(buy_price: float, t1_open: float, t1_high: float = 0) -> dict:
    """T+1 open sell (main result). t1_high is recorded but NOT used for sell price."""
    return_pct = round((t1_open - buy_price) / buy_price * 100, 2)
    return {
        "sell_price": t1_open,
        "sell_model": "open",
        "return_pct": return_pct,
        "sell_945": {"status": "no_minute_data"},
        "sell_1000": {"status": "no_minute_data"},
        "take_profit_stop_loss": {"status": "no_minute_data"},
        "theoretical_max_high": t1_high,
    }
