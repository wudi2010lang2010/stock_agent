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


def test_build_top5_strategy_prefers_stock_sector_name_over_context_theme():
    stock = {
        "rank": 1,
        "ts_code": "300001.SZ",
        "name": "测试股份",
        "risk_level": "中",
        "sector_name": "算力租赁",
        "raw": {
            "volume_ratio": 2.5,
            "context_theme_name": "华为概念",
        },
    }

    strategy = build_top5_strategy(stock)
    conditions = "；".join(strategy["entry_conditions"])

    assert "所属题材 算力租赁 需要同步走强。" in conditions
    assert "华为概念" not in conditions


def test_build_top5_strategy_uses_confirmed_top_sector_concept_tag():
    stock = {
        "rank": 1,
        "ts_code": "300001.SZ",
        "name": "测试股份",
        "risk_level": "中",
        "concept_tags": ["云办公", "Token"],
        "raw": {
            "volume_ratio": 2.5,
            "context_theme_name": "标普道琼斯A股",
            "market_top_sector_name": "云办公",
        },
    }

    strategy = build_top5_strategy(stock)
    conditions = "；".join(strategy["entry_conditions"])

    assert "所属题材 云办公 需要同步走强。" in conditions
    assert "标普道琼斯A股" not in conditions


def test_build_top5_strategy_uses_unconfirmed_theme_text_when_no_reliable_theme():
    stock = {
        "rank": 1,
        "ts_code": "300001.SZ",
        "name": "测试股份",
        "risk_level": "中",
        "raw": {
            "volume_ratio": 2.5,
        },
    }

    strategy = build_top5_strategy(stock)

    assert "所属题材未强确认，需等待盘中板块共振。" in strategy["entry_conditions"]
