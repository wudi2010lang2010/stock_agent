from hot_stock_agent.context.market_permission import (
    apply_market_permission_to_context,
    resolve_market_permission,
)
from hot_stock_agent.models.state import MarketContext


def test_permission_is_data_insufficient_when_market_quality_low():
    ctx = MarketContext(trade_date="20260519", market_context_quality="low")

    result = resolve_market_permission(ctx, {"cycle": "主升"}, {"phase": "涨潮"})

    assert result["permission"] == "数据不足"
    assert "市场数据质量低" in result["reason"]


def test_freezing_tide_blocks_new_positions():
    ctx = MarketContext(
        trade_date="20260519",
        market_context_quality="high",
        sentiment="中性",
        money_loss_effect="中",
    )

    result = resolve_market_permission(ctx, {"cycle": "主升"}, {"phase": "冰点"})

    assert result["permission"] == "禁开新仓"
    assert "冰点" in result["reason"]


def test_retreat_tide_caps_permission_even_when_cycle_is_main_rise():
    ctx = MarketContext(
        trade_date="20260519",
        market_context_quality="high",
        sentiment="中性",
        money_loss_effect="中",
    )

    result = resolve_market_permission(ctx, {"cycle": "主升"}, {"phase": "退潮"})

    assert result["permission"] == "只观察"
    assert "资金潮汐退潮" in result["reason"]


def test_strong_money_loss_caps_permission_to_watch_only():
    ctx = MarketContext(
        trade_date="20260519",
        market_context_quality="high",
        sentiment="强势",
        money_loss_effect="强",
    )

    result = resolve_market_permission(ctx, {"cycle": "主升"}, {"phase": "涨潮"})

    assert result["permission"] == "只观察"
    assert "亏钱效应强" in result["reason"]


def test_apply_market_permission_writes_fields_to_context():
    ctx = MarketContext(
        trade_date="20260519",
        market_context_quality="high",
        sentiment="中性",
        money_loss_effect="中",
    )

    apply_market_permission_to_context(ctx, {"cycle": "主升"}, {"phase": "退潮"})

    assert ctx.market_permission == "只观察"
    assert "退潮" in ctx.market_permission_reason
