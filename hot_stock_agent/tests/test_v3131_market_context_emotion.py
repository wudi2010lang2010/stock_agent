import pandas as pd

from hot_stock_agent.agents.collectors import market_context


def test_market_context_derives_short_emotion_fields(monkeypatch):
    daily = pd.DataFrame(
        [
            {"ts_code": "000001.SZ", "pct_chg": 2.0},
            {"ts_code": "000002.SZ", "pct_chg": 1.0},
            {"ts_code": "000003.SZ", "pct_chg": -1.0},
            {"ts_code": "000004.SZ", "pct_chg": -2.0},
        ]
    )
    limit_all = pd.DataFrame(
        [
            {"ts_code": "000001.SZ", "limit": "U", "limit_times": 3},
            {"ts_code": "000002.SZ", "limit": "U", "limit_times": 1},
            {"ts_code": "000003.SZ", "limit": "D", "limit_times": 0},
            {"ts_code": "000004.SZ", "limit": "Z", "limit_times": 0},
        ]
    )

    monkeypatch.setattr(market_context, "_ths_astock_limit_fallback", lambda ctx, td: None)
    monkeypatch.setattr(market_context.tc, "get_daily_info", lambda trade_date: pd.DataFrame([{"amount": 100000000}]))
    monkeypatch.setattr(market_context.tc, "get_daily", lambda trade_date: daily)
    monkeypatch.setattr(market_context.tc, "get_limit_list_d_all", lambda trade_date: limit_all)
    monkeypatch.setattr(market_context.tc, "get_index_daily", lambda ts_code, trade_date: None)
    monkeypatch.setattr("hot_stock_agent.utils.iwencai_client.get_top_sectors", lambda n: [{"name": "人工智能", "pct_change": 3.2}])

    ctx = market_context.collect(["000001.SZ"], "20260518", north_flow={"hgt": [1.0], "sgt": [2.0]})

    assert ctx.limit_up_count == 2
    assert ctx.limit_down_count == 1
    assert ctx.advance_rate == 0.5
    assert ctx.blow_up_rate == 0.5
    assert ctx.high_position_feedback == "高位分歧"
    assert ctx.money_loss_effect == "中"
    assert ctx.theme_persistence == "人工智能领涨，题材有延续观察价值"
