"""Trading calendar helpers for A-share T+1 rules."""
from __future__ import annotations

from datetime import datetime, timedelta


def normalize_date(value: str) -> str:
    if len(value) >= 10 and value[4] == "-":
        return datetime.strptime(value[:10], "%Y-%m-%d").strftime("%Y%m%d")
    return value[:8]


def is_trade_day(date: str, calendar: dict[str, bool] | None = None) -> bool:
    day = normalize_date(date)
    if calendar is not None:
        return bool(calendar.get(day, False))
    parsed = datetime.strptime(day, "%Y%m%d")
    return parsed.weekday() < 5


def next_trade_date(date: str, calendar: dict[str, bool] | None = None) -> str:
    day = datetime.strptime(normalize_date(date), "%Y%m%d")
    for offset in range(1, 15):
        candidate = (day + timedelta(days=offset)).strftime("%Y%m%d")
        if is_trade_day(candidate, calendar):
            return candidate
    raise ValueError("未来 14 天内未找到交易日")


def prev_trade_date(date: str, calendar: dict[str, bool] | None = None) -> str:
    day = datetime.strptime(normalize_date(date), "%Y%m%d")
    for offset in range(1, 15):
        candidate = (day - timedelta(days=offset)).strftime("%Y%m%d")
        if is_trade_day(candidate, calendar):
            return candidate
    raise ValueError("过去 14 天内未找到交易日")


def can_sell_t1(
    buy_date: str,
    current_date: str,
    calendar: dict[str, bool] | None = None,
) -> bool:
    current_day = normalize_date(current_date)
    if not is_trade_day(current_day, calendar):
        return False
    return current_day >= next_trade_date(buy_date, calendar)
