from hot_stock_agent.trading.discipline import (
    calc_return_pct,
    can_sell_t1,
    evaluate_loss_guard,
    evaluate_position,
)


def test_calc_return_pct_rounds_to_two_decimals():
    assert calc_return_pct(5.81, 6.05) == 4.13
    assert calc_return_pct(30.58, 29.00) == -5.17


def test_evaluate_loss_guard_returns_warning_levels():
    assert evaluate_loss_guard(10.0, 9.70)["level"] == "watch"
    assert evaluate_loss_guard(10.0, 9.60)["level"] == "strong_risk"
    assert evaluate_loss_guard(10.0, 9.50)["level"] == "discipline_stop"


def test_can_sell_t1_blocks_same_day_and_allows_later_day():
    assert can_sell_t1("20260515", "20260515") is False
    assert can_sell_t1("20260515", "20260518") is True


def test_evaluate_position_marks_same_day_stop_as_overnight_high_risk():
    trade = {
        "trade_id": "20260515103000-601678.SH-1",
        "ts_code": "601678.SH",
        "name": "滨化股份",
        "buy_price": 10.0,
        "buy_time": "2026-05-15 10:30:00",
        "remaining_quantity": 1000,
        "status": "open",
    }

    result = evaluate_position(trade, current_price=9.50, current_date="20260515")

    assert result["return_pct"] == -5.0
    assert result["can_sell"] is False
    assert result["loss_guard"]["level"] == "discipline_stop"
    assert result["action"] == "当日不可卖，隔夜高危，次日优先处理"


def test_evaluate_position_marks_next_day_stop_as_discipline_sell():
    trade = {
        "trade_id": "20260515103000-601678.SH-1",
        "ts_code": "601678.SH",
        "name": "滨化股份",
        "buy_price": 10.0,
        "buy_time": "2026-05-15 10:30:00",
        "remaining_quantity": 1000,
        "status": "open",
    }

    result = evaluate_position(trade, current_price=9.50, current_date="20260518")

    assert result["can_sell"] is True
    assert result["action"] == "触及 -5% 纪律线，优先止损"
