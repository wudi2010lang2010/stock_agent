from hot_stock_agent.reports.intraday_timepoints import (
    get_timepoint_label,
    is_standard_timepoint,
    previous_standard_time,
)


def test_standard_timepoint_labels():
    assert get_timepoint_label("0930") == "开盘检查"
    assert get_timepoint_label("1030") == "上午确认"
    assert get_timepoint_label("1330") == "下午再确认"
    assert get_timepoint_label("1430") == "尾盘风险和隔夜决策"


def test_previous_standard_time():
    assert previous_standard_time("0930") is None
    assert previous_standard_time("1030") == "0930"
    assert previous_standard_time("1330") == "1030"
    assert previous_standard_time("1430") == "1330"


def test_custom_timepoint_is_allowed_but_marked_custom():
    assert is_standard_timepoint("1115") is False
    assert get_timepoint_label("1115") == "自定义盘中检查"
