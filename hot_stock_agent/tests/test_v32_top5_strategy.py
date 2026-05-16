from hot_stock_agent.context.top5_strategy import build_top5_strategy


def test_build_top5_strategy_has_required_fields():
    stock = {
        "rank": 1,
        "ts_code": "300001.SZ",
        "name": "测试股份",
        "risk_level": "中",
        "raw": {
            "news_catalyst_score": 85,
            "sector_continuation_score": 80,
            "volume_ratio": 2.5,
            "context_theme_name": "存储芯片",
        },
    }

    strategy = build_top5_strategy(stock)

    assert strategy["buy_timing"]
    assert strategy["entry_conditions"]
    assert strategy["take_profit_strategy"]
    assert strategy["stop_loss_strategy"]
    assert strategy["position_suggestion"]
    assert strategy["invalid_conditions"]
