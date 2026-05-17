from hot_stock_agent.scripts.run_intraday_check import (
    assess_market,
    assess_stock,
    build_intraday_markdown,
    format_amount,
)


def test_format_amount_to_yi():
    assert format_amount(123456789) == "1.23亿"
    assert format_amount(0) == "-"


def test_assess_market_defensive_when_indices_weak():
    indices = {
        "000001.SH": {"pct_chg": -1.2},
        "399006.SZ": {"pct_chg": -0.8},
    }
    stocks = [
        {"pct_chg": 4.0},
        {"pct_chg": -4.0},
        {"pct_chg": -3.5},
    ]

    result = assess_market(indices, stocks)

    assert result["label"] == "偏弱防守"
    assert "降低追高" in result["suggestion"]


def test_assess_stock_strong_volume_goes_to_strong_bucket():
    stock = {
        "ts_code": "601678.SH",
        "name": "滨化股份",
        "close": 5.81,
        "pct_chg": 10.04,
        "amount": 320000000,
        "turnover_rate": 8.2,
        "volume_ratio": 2.4,
    }

    result = assess_stock(stock)

    assert result["bucket"] == "strong"
    assert result["status"] == "放量走强"
    assert "不宜追高" in result["suggestion"]
    assert "回落" in result["invalid_if"]


def test_assess_stock_falling_volume_goes_to_risk_bucket():
    stock = {
        "ts_code": "600206.SH",
        "name": "有研新材",
        "close": 30.58,
        "pct_chg": -5.3,
        "amount": 180000000,
        "turnover_rate": 6.1,
        "volume_ratio": 1.8,
    }

    result = assess_stock(stock)

    assert result["bucket"] == "risk"
    assert result["status"] == "放量回撤"
    assert "风险" in result["suggestion"]


def test_build_intraday_markdown_contains_decision_sections():
    indices = {
        "000001.SH": {"ts_code": "000001.SH", "name": "上证指数", "close": 4135.39, "pct_chg": -1.02},
        "399006.SZ": {"ts_code": "399006.SZ", "name": "创业板指", "close": 3929.06, "pct_chg": -0.56},
    }
    stocks = [
        {
            "ts_code": "601678.SH",
            "name": "滨化股份",
            "close": 5.81,
            "pct_chg": 10.04,
            "amount": 320000000,
            "turnover_rate": 8.2,
            "volume_ratio": 2.4,
        },
        {
            "ts_code": "600206.SH",
            "name": "有研新材",
            "close": 30.58,
            "pct_chg": -5.3,
            "amount": 180000000,
            "turnover_rate": 6.1,
            "volume_ratio": 1.8,
        },
    ]

    markdown = build_intraday_markdown("20260515", "1030", indices, stocks)

    assert "# 2026-05-15 10:30 盘中决策辅助报告" in markdown
    assert "## 大盘状态" in markdown
    assert "## 强势观察" in markdown
    assert "## 风险回撤" in markdown
    assert "601678.SH" in markdown
    assert "滨化股份" in markdown
    assert "换手率" in markdown
    assert "量比" in markdown
    assert "## 数据质量" in markdown
