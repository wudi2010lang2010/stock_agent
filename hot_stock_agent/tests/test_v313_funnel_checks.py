from hot_stock_agent.reports.funnel_checks import build_funnel_checks


def test_funnel_checks_marks_missing_data_as_pending():
    result = build_funnel_checks(stock={}, market={}, emotion={})

    assert result["market_allowed"] == "待完善"
    assert result["sector_confirmed"] == "待完善"
    assert "缺少" in result["summary"]


def test_funnel_checks_uses_existing_fields_without_changing_score():
    stock = {
        "ts_code": "601678.SH",
        "sector_name": "减速器",
        "dimensions": {"technical": 80, "capital_flow": 75},
        "risk_level": "低",
        "risk_flags": [],
        "reason_short": "MACD金叉，资金流入",
    }
    market = {"sentiment": "偏强", "top_sector_name": "减速器"}
    emotion = {"cycle": "启动", "confidence": "高"}

    result = build_funnel_checks(stock, market, emotion)

    assert result["market_allowed"] == "通过"
    assert result["emotion_supported"] == "通过"
    assert result["sector_confirmed"] == "通过"
    assert result["technical_trigger"] == "通过"
    assert result["capital_confirmed"] == "通过"
    assert result["risk_filter"] == "通过"
