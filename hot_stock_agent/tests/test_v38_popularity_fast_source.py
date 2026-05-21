import pandas as pd

from hot_stock_agent.agents.collectors import popularity


def test_popularity_collect_uses_cached_dc_hot(monkeypatch):
    calls = {"cached": 0, "slow": 0}

    ths_df = pd.DataFrame([{"ts_code": "000001.SZ", "rank": 1}])
    limit_df = pd.DataFrame([{"ts_code": "000001.SZ", "limit": "U"}])

    monkeypatch.setattr(popularity, "_ths_astock_hot_fallback", lambda pool: None)
    monkeypatch.setattr("hot_stock_agent.utils.ths_client.get_hot_stocks", lambda: ths_df)
    monkeypatch.setattr(
        popularity.tc,
        "get_dc_hot_cached",
        lambda trade_date: calls.__setitem__("cached", calls["cached"] + 1) or None,
    )
    monkeypatch.setattr(
        popularity.tc,
        "get_dc_hot",
        lambda trade_date: calls.__setitem__("slow", calls["slow"] + 1) or None,
    )
    monkeypatch.setattr(popularity.tc, "get_limit_list_d_all", lambda trade_date: limit_df)

    result = popularity.collect(["000001.SZ"], "20260515")

    assert calls["cached"] == 1
    assert calls["slow"] == 0
    assert result["ths_hot"] is not None
    assert result["limit_list"] is not None
