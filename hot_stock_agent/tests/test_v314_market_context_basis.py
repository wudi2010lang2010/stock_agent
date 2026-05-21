import pandas as pd

from hot_stock_agent.agents.collectors import market_context
from hot_stock_agent.context.short_emotion import build_short_emotion_snapshot
from hot_stock_agent.models.state import MarketContext


def test_market_context_has_basis_quality_and_permission_defaults():
    ctx = MarketContext(trade_date="20260519")

    assert ctx.data_basis_date == "20260519"
    assert ctx.data_basis_label == ""
    assert ctx.breadth_available is False
    assert ctx.daily_info_available is False
    assert ctx.limit_stats_available is False
    assert ctx.sector_available is False
    assert ctx.market_context_quality == "low"
    assert ctx.market_context_warnings == []
    assert ctx.market_permission == "数据不足"
    assert ctx.market_permission_reason == ""


def test_market_context_marks_missing_breadth_as_data_insufficient(monkeypatch):
    monkeypatch.setattr(market_context, "_ths_astock_limit_fallback", lambda ctx, td: None)
    monkeypatch.setattr(market_context.tc, "get_daily_info", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_daily", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_limit_list_d_all", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_index_daily", lambda code, trade_date: None)
    monkeypatch.setattr(
        "hot_stock_agent.utils.iwencai_client.get_top_sectors",
        lambda top_n: [{"name": "高压氧舱", "pct_change": 3.2}],
    )

    ctx = market_context.collect([], "20260519", north_flow={})

    assert ctx.breadth_available is False
    assert ctx.daily_info_available is False
    assert ctx.limit_stats_available is False
    assert ctx.sector_available is True
    assert ctx.sentiment == "数据不足"
    assert ctx.money_loss_effect == "待确认"
    assert ctx.market_context_quality == "low"
    assert "涨跌家数缺失" in ctx.market_context_warnings


def test_sector_only_does_not_raise_quality_to_medium(monkeypatch):
    monkeypatch.setattr(market_context, "_ths_astock_limit_fallback", lambda ctx, td: None)
    monkeypatch.setattr(market_context.tc, "get_daily_info", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_daily", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_limit_list_d_all", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_index_daily", lambda code, trade_date: None)
    monkeypatch.setattr(
        "hot_stock_agent.utils.iwencai_client.get_top_sectors",
        lambda top_n: [{"name": "高压氧舱", "pct_change": 3.2}],
    )

    ctx = market_context.collect([], "20260519", north_flow={})

    assert ctx.sector_available is True
    assert ctx.market_context_quality == "low"


def test_market_context_amount_uses_two_market_yi_unit_without_double_counting(monkeypatch):
    monkeypatch.setattr(
        market_context.tc,
        "get_daily_info",
        lambda trade_date: pd.DataFrame(
            [
                {"ts_code": "SH_A", "amount": 8666.25},
                {"ts_code": "SH_MARKET", "amount": 13175.02},
                {"ts_code": "SH_FUND", "amount": 3359.46},
                {"ts_code": "SZ_GEM", "amount": 7631.09},
                {"ts_code": "SZ_MAIN", "amount": 8164.58},
                {"ts_code": "SZ_MARKET", "amount": 15795.68},
            ]
        ),
    )
    monkeypatch.setattr(
        market_context.tc,
        "get_daily",
        lambda trade_date: pd.DataFrame({"pct_chg": [1.0, -0.5]}),
    )
    monkeypatch.setattr(market_context.tc, "get_limit_list_d_all", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_index_daily", lambda code, trade_date: None)
    monkeypatch.setattr("hot_stock_agent.utils.iwencai_client.get_top_sectors", lambda top_n: [])

    ctx = market_context.collect([], "20260519", north_flow={})

    assert ctx.total_amount == 24461.93


def test_short_emotion_marks_zero_fields_missing_when_sources_unavailable():
    ctx = MarketContext(
        trade_date="20260519",
        breadth_available=False,
        limit_stats_available=False,
        sector_available=False,
    )

    result = build_short_emotion_snapshot({"cycle": "主升"}, ctx)

    assert "limit_up_count" in result["missing_fields"]
    assert "limit_down_count" in result["missing_fields"]
    assert "max_ladder" in result["missing_fields"]
    assert "advance_rate" in result["missing_fields"]
    assert "blow_up_rate" in result["missing_fields"]
    assert "money_loss_effect" in result["missing_fields"]
    assert result["confidence"] == "低"
