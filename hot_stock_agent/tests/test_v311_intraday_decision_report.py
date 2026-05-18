from hot_stock_agent.scripts.run_intraday_check import (
    assess_market,
    assess_stock,
    build_intraday_markdown,
    format_amount,
    load_open_positions,
)
from hot_stock_agent.trading.ledger import record_buy, record_sell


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

    assert "# 2026-05-15 10:30 上午确认盘中决策辅助报告" in markdown
    assert "## 大盘状态" in markdown
    assert "## 强势观察" in markdown
    assert "## 风险回撤" in markdown
    assert "601678.SH" in markdown
    assert "滨化股份" in markdown
    assert "换手率" in markdown
    assert "量比" in markdown
    assert "## 数据质量" in markdown


def test_build_intraday_markdown_distinguishes_held_and_unheld_positions():
    indices = {
        "000001.SH": {"ts_code": "000001.SH", "name": "上证指数", "close": 4135.39, "pct_chg": -0.2},
        "399006.SZ": {"ts_code": "399006.SZ", "name": "创业板指", "close": 3929.06, "pct_chg": 0.1},
    }
    stocks = [
        {
            "ts_code": "601678.SH",
            "name": "滨化股份",
            "close": 9.50,
            "pct_chg": -4.2,
            "amount": 320000000,
            "turnover_rate": 8.2,
            "volume_ratio": 2.4,
        },
        {
            "ts_code": "600206.SH",
            "name": "有研新材",
            "close": 30.58,
            "pct_chg": 3.5,
            "amount": 180000000,
            "turnover_rate": 6.1,
            "volume_ratio": 1.8,
        },
    ]
    open_positions = {
        "601678.SH": [
            {
                "trade_id": "20260515103000-601678.SH-1",
                "ts_code": "601678.SH",
                "name": "滨化股份",
                "buy_price": 10.0,
                "buy_time": "2026-05-15 10:30:00",
                "remaining_quantity": 1000,
                "status": "open",
            }
        ]
    }

    markdown = build_intraday_markdown("20260515", "1030", indices, stocks, open_positions)

    assert "持仓状态" in markdown
    assert "持仓纪律" in markdown
    assert "已持仓处理" in markdown
    assert "未持仓观察" in markdown
    assert "T+1 不可卖" in markdown
    assert "距离 -5% 纪律线" in markdown
    assert "当日不可卖，隔夜高危" in markdown


def test_build_intraday_markdown_uses_premarket_market_context_for_sector_funnel():
    indices = {
        "000001.SH": {"ts_code": "000001.SH", "name": "上证指数", "close": 4135.39, "pct_chg": 0.2},
        "399006.SZ": {"ts_code": "399006.SZ", "name": "创业板指", "close": 3929.06, "pct_chg": 0.1},
    }
    stocks = [
        {
            "ts_code": "002421.SZ",
            "name": "达实智能",
            "close": 3.53,
            "pct_chg": 9.97,
            "amount": 1_138_000_000,
            "turnover_rate": 17.05,
            "volume_ratio": 3.48,
            "sector_name": "AI智能体",
            "concept_tags": ["AI应用", "机器人概念"],
            "dimensions": {"technical": 82, "capital_flow": 71},
            "risk_level": "低",
        }
    ]

    markdown = build_intraday_markdown(
        "20260515",
        "1030",
        indices,
        stocks,
        premarket_market_context={"top_sector_name": "AI智能体"},
    )

    assert "板块通过" in markdown
    assert "缺少 sector_confirmed" not in markdown


def test_load_open_positions_ignores_closed_trades(tmp_path):
    ledger_path = tmp_path / "trades.json"
    open_trade = record_buy(
        ledger_path,
        ts_code="601678.SH",
        name="滨化股份",
        price=5.81,
        quantity=1000,
        buy_time="2026-05-15 10:30:00",
    )
    closed_trade = record_buy(
        ledger_path,
        ts_code="600206.SH",
        name="有研新材",
        price=30.58,
        quantity=100,
        buy_time="2026-05-15 10:31:00",
    )
    record_sell(
        ledger_path,
        trade_id=closed_trade["trade_id"],
        price=31.0,
        quantity=100,
        sell_time="2026-05-18 09:45:00",
    )

    positions = load_open_positions(ledger_path)

    assert list(positions) == ["601678.SH"]
    assert positions["601678.SH"][0]["trade_id"] == open_trade["trade_id"]


def test_held_position_with_missing_realtime_price_does_not_fake_stop_loss():
    stock = {
        "ts_code": "601678.SH",
        "name": "滨化股份",
        "close": 0,
        "pct_chg": 0,
        "amount": 0,
        "turnover_rate": 0,
        "volume_ratio": 0,
    }
    position_trades = [
        {
            "trade_id": "20260515103000-601678.SH-1",
            "ts_code": "601678.SH",
            "name": "滨化股份",
            "buy_price": 10.0,
            "buy_time": "2026-05-15 10:30:00",
            "remaining_quantity": 1000,
            "status": "open",
        }
    ]

    result = assess_stock(stock, position_trades, "20260518")

    assert result["position_state"] == "已持仓处理（1笔）"
    assert "实时现价缺失" in result["position_discipline"]
    assert "-100" not in result["position_discipline"]
    assert "触及 -5%" not in result["position_discipline"]
