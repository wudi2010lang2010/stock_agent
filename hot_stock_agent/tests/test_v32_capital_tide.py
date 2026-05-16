from types import SimpleNamespace

from hot_stock_agent.context.capital_tide import analyze_capital_tide
from hot_stock_agent.context.top5_strategy import build_top5_strategy


def test_capital_tide_detects_retreat_phase():
    market = SimpleNamespace(up_down_ratio=0.2, total_amount=5000, max_ladder=1, sentiment="弱势")
    context = {
        "market_review": {"limit_up_count": 20, "limit_down_count": 8, "max_ladder": 1},
        "themes": [],
    }

    tide = analyze_capital_tide(market, context)

    assert tide["phase"] == "退潮"
    assert tide["retreat_score"] >= 35


def test_capital_tide_detects_high_tide_phase():
    market = SimpleNamespace(up_down_ratio=1.5, total_amount=12000, max_ladder=5, sentiment="强势")
    context = {
        "market_review": {"limit_up_count": 90, "limit_down_count": 0, "max_ladder": 5},
        "themes": [
            {"strength": 0.9, "crowding_risk": 0.8},
            {"strength": 0.8, "crowding_risk": 0.7},
        ],
    }

    tide = analyze_capital_tide(market, context)

    assert tide["phase"] in {"高潮", "涨潮"}
    assert tide["market_water_level"] >= 55


def test_retreat_phase_strategy_is_defensive():
    stock = {
        "risk_level": "中",
        "capital_tide": {"phase": "退潮"},
        "raw": {"volume_ratio": 3},
    }

    strategy = build_top5_strategy(stock)

    assert "防守" in strategy["position_suggestion"] or "观察" in strategy["position_suggestion"]
