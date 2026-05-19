from hot_stock_agent.trading.personal_filter import apply_personal_filter


def test_star_market_is_not_tradable_for_current_profile():
    result = apply_personal_filter({"ts_code": "688001.SH", "name": "测试科创", "close": 20.0})

    assert result["tradable"] is False
    assert "科创板权限/风险不适合当前账户" in result["block_reasons"]


def test_high_price_marks_small_capital_warning():
    result = apply_personal_filter({"ts_code": "000001.SZ", "name": "高价股", "close": 147.0})

    assert result["tradable"] is False
    assert "高价小资金不友好" in result["warnings"]
    assert "单票仓位纪律下不足一手" in result["block_reasons"]


def test_position_lots_use_19000_capital_35_percent_and_100_share_lot():
    result = apply_personal_filter({"ts_code": "000001.SZ", "name": "测试股", "close": 20.0})

    assert result["tradable"] is True
    assert result["max_affordable_lots"] == 3
    assert result["estimated_position_amount"] == 6000
    assert result["warnings"] == []
    assert result["block_reasons"] == []


def test_bj_market_is_not_tradable():
    result = apply_personal_filter({"ts_code": "430001.BJ", "name": "北交所", "close": 10.0})

    assert result["tradable"] is False
    assert "北交所权限/风险不适合当前账户" in result["block_reasons"]
