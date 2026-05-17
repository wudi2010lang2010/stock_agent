from hot_stock_agent.trading.calendar import (
    can_sell_t1,
    is_trade_day,
    next_trade_date,
    prev_trade_date,
)


SAMPLE_CALENDAR = {
    "20260515": True,  # Friday
    "20260516": False,  # Saturday
    "20260517": False,  # Sunday
    "20260518": True,  # Monday
}


def test_trade_day_helpers_skip_weekend():
    assert is_trade_day("20260515", SAMPLE_CALENDAR) is True
    assert is_trade_day("20260516", SAMPLE_CALENDAR) is False
    assert next_trade_date("20260515", SAMPLE_CALENDAR) == "20260518"
    assert prev_trade_date("20260518", SAMPLE_CALENDAR) == "20260515"


def test_can_sell_t1_uses_next_trade_day_not_calendar_day():
    assert can_sell_t1("20260515", "20260515", SAMPLE_CALENDAR) is False
    assert can_sell_t1("20260515", "20260516", SAMPLE_CALENDAR) is False
    assert can_sell_t1("20260515", "20260517", SAMPLE_CALENDAR) is False
    assert can_sell_t1("20260515", "20260518", SAMPLE_CALENDAR) is True
