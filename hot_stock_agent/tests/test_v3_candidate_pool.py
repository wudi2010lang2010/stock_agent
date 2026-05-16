import pandas as pd

from hot_stock_agent.agents import supervisor


def _basic(codes):
    return pd.DataFrame([{"ts_code": c, "name": f"Name{idx}"} for idx, c in enumerate(codes)])


def _daily_basic(codes):
    return pd.DataFrame([
        {
            "ts_code": c,
            "turnover_rate": 5.0,
            "volume_ratio": 2.0,
            "circ_mv": 200000.0,
        }
        for c in codes
    ])


def _patch_cached_sources(monkeypatch, limit_df=None, daily_df=None, basic_df=None):
    monkeypatch.setattr(supervisor.tc, "get_limit_list_d_cached", lambda trade_date: limit_df)
    monkeypatch.setattr(supervisor.tc, "get_daily_basic_cached", lambda trade_date: daily_df)
    monkeypatch.setattr(supervisor.tc, "get_stock_basic_cached", lambda: basic_df)


def test_build_candidate_pool_keeps_legacy_list_interface(monkeypatch):
    codes = ["000001.SZ", "000002.SZ", "000003.SZ"]

    _patch_cached_sources(monkeypatch, daily_df=_daily_basic(codes), basic_df=_basic(codes))
    monkeypatch.setattr(supervisor.tc, "get_limit_list_d", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_ths_hot", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_dc_hot", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_daily_basic", lambda trade_date: _daily_basic(codes))
    monkeypatch.setattr(supervisor.tc, "get_stock_basic", lambda: _basic(codes))
    monkeypatch.setattr(supervisor.tc, "get_daily_basic_batch", lambda trade_date, filtered: _daily_basic(filtered))
    monkeypatch.setattr(supervisor, "_filter_blacklist", lambda filtered: filtered)
    monkeypatch.setattr(supervisor.settings, "CANDIDATE_ACTIVE_TOP_N_DEGRADED", 2, raising=False)
    monkeypatch.setattr("hot_stock_agent.utils.iwencai_client.get_limit_up_candidates", lambda trade_date: None)
    monkeypatch.setattr("hot_stock_agent.utils.ths_client.get_hot_stocks", lambda trade_date: None)

    result = supervisor.build_candidate_pool("20260515")

    assert isinstance(result, list)
    assert result == ["000001.SZ", "000002.SZ"]


def test_candidate_pool_meta_records_sources_and_prioritizes_stronger_tiers(monkeypatch):
    all_codes = ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"]
    limit_df = pd.DataFrame([
        {"ts_code": "000003.SZ", "limit": "U", "limit_times": 2},
    ])
    ths_df = pd.DataFrame([
        {"ts_code": "000002.SZ", "rank": 1},
    ])
    daily_df = pd.DataFrame([
        {"ts_code": "000001.SZ", "turnover_rate": 9.0, "volume_ratio": 1.0, "circ_mv": 200000.0},
        {"ts_code": "000004.SZ", "turnover_rate": 3.0, "volume_ratio": 5.0, "circ_mv": 200000.0},
    ])

    _patch_cached_sources(monkeypatch, limit_df=limit_df, daily_df=daily_df, basic_df=_basic(all_codes))
    monkeypatch.setattr(supervisor.tc, "get_limit_list_d", lambda trade_date: limit_df)
    monkeypatch.setattr(supervisor.tc, "get_ths_hot", lambda trade_date: ths_df)
    monkeypatch.setattr(supervisor.tc, "get_dc_hot", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_daily_basic", lambda trade_date: daily_df)
    monkeypatch.setattr(supervisor.tc, "get_stock_basic", lambda: _basic(all_codes))
    monkeypatch.setattr(supervisor.tc, "get_daily_basic_batch", lambda trade_date, filtered: _daily_basic(filtered))
    monkeypatch.setattr(supervisor, "_filter_blacklist", lambda filtered: filtered)
    monkeypatch.setattr(supervisor.settings, "CANDIDATE_ACTIVE_TOP_N_NORMAL", 10, raising=False)

    result = supervisor.build_candidate_pool_with_meta("20260515")

    assert result["candidates"][:4] == ["000003.SZ", "000002.SZ", "000001.SZ", "000004.SZ"]
    assert result["meta"]["000003.SZ"]["candidate_tier"] == "A"
    assert "limit_up" in result["meta"]["000003.SZ"]["candidate_sources"]
    assert result["meta"]["000002.SZ"]["candidate_tier"] == "B"
    assert "ths_hot" in result["meta"]["000002.SZ"]["candidate_sources"]
    assert result["meta"]["000001.SZ"]["candidate_tier"] == "C"
    assert "turnover_top" in result["meta"]["000001.SZ"]["candidate_sources"]
    assert "volume_ratio_top" in result["meta"]["000004.SZ"]["candidate_sources"]


def test_degraded_active_pool_is_capped(monkeypatch):
    codes = [f"{i:06d}.SZ" for i in range(10)]
    daily_df = pd.DataFrame([
        {
            "ts_code": c,
            "turnover_rate": 10.0 - idx,
            "volume_ratio": 20.0 - idx,
            "circ_mv": 200000.0,
        }
        for idx, c in enumerate(codes)
    ])

    _patch_cached_sources(monkeypatch, daily_df=daily_df, basic_df=_basic(codes))
    monkeypatch.setattr(supervisor.tc, "get_limit_list_d", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_ths_hot", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_dc_hot", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_daily_basic", lambda trade_date: daily_df)
    monkeypatch.setattr(supervisor.tc, "get_stock_basic", lambda: _basic(codes))
    monkeypatch.setattr(supervisor.tc, "get_daily_basic_batch", lambda trade_date, filtered: _daily_basic(filtered))
    monkeypatch.setattr(supervisor, "_filter_blacklist", lambda filtered: filtered)
    monkeypatch.setattr(supervisor.settings, "CANDIDATE_ACTIVE_TOP_N_DEGRADED", 3, raising=False)
    monkeypatch.setattr("hot_stock_agent.utils.iwencai_client.get_limit_up_candidates", lambda trade_date: None)
    monkeypatch.setattr("hot_stock_agent.utils.ths_client.get_hot_stocks", lambda trade_date: None)

    result = supervisor.build_candidate_pool_with_meta("20260515")

    assert result["degraded"] is True
    assert len(result["candidates"]) == 3
    assert all(result["meta"][code]["candidate_tier"] == "C" for code in result["candidates"])


def test_ths_zero_auth_hot_fallback_enters_b_tier(monkeypatch):
    codes = ["000001.SZ", "000002.SZ", "000003.SZ"]
    ths_fallback = pd.DataFrame([
        {"ts_code": "000002.SZ", "rank": 1},
        {"ts_code": "000003.SZ", "rank": 2},
    ])
    daily_df = pd.DataFrame([
        {"ts_code": "000001.SZ", "turnover_rate": 9.0, "volume_ratio": 9.0, "circ_mv": 200000.0},
    ])

    _patch_cached_sources(monkeypatch, daily_df=daily_df, basic_df=_basic(codes))
    monkeypatch.setattr(supervisor.tc, "get_limit_list_d", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_ths_hot", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_dc_hot", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_daily_basic", lambda trade_date: daily_df)
    monkeypatch.setattr(supervisor.tc, "get_stock_basic", lambda: _basic(codes))
    monkeypatch.setattr(supervisor.tc, "get_daily_basic_batch", lambda trade_date, filtered: _daily_basic(filtered))
    monkeypatch.setattr(supervisor, "_filter_blacklist", lambda filtered: filtered)
    monkeypatch.setattr(supervisor.settings, "CANDIDATE_ACTIVE_TOP_N_DEGRADED", 1, raising=False)
    monkeypatch.setattr("hot_stock_agent.utils.iwencai_client.get_limit_up_candidates", lambda trade_date: None)
    monkeypatch.setattr("hot_stock_agent.utils.ths_client.get_hot_stocks", lambda trade_date: ths_fallback)

    result = supervisor.build_candidate_pool_with_meta("20260515")

    assert result["candidates"][:2] == ["000002.SZ", "000003.SZ"]
    assert result["meta"]["000002.SZ"]["candidate_tier"] == "B"
    assert "ths_hot_zero_auth" in result["meta"]["000002.SZ"]["candidate_sources"]
    assert result["meta"]["000001.SZ"]["candidate_tier"] == "C"


def test_iwencai_limit_up_fallback_enters_a_tier(monkeypatch):
    codes = ["000001.SZ", "000002.SZ", "000003.SZ"]
    iwencai_limit = pd.DataFrame([
        {"ts_code": "000003.SZ", "name": "三号", "limit": "U", "limit_times": 3},
        {"ts_code": "000002.SZ", "name": "二号", "limit": "U", "limit_times": 1},
    ])
    ths_fallback = pd.DataFrame([
        {"ts_code": "000001.SZ", "rank": 1},
    ])

    _patch_cached_sources(monkeypatch, basic_df=_basic(codes))
    monkeypatch.setattr(supervisor.tc, "get_limit_list_d", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_ths_hot", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_dc_hot", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_daily_basic", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_stock_basic", lambda: _basic(codes))
    monkeypatch.setattr(supervisor.tc, "get_daily_basic_batch", lambda trade_date, filtered: _daily_basic(filtered))
    monkeypatch.setattr(supervisor, "_filter_blacklist", lambda filtered: filtered)
    monkeypatch.setattr("hot_stock_agent.utils.iwencai_client.get_limit_up_candidates", lambda trade_date: iwencai_limit)
    monkeypatch.setattr("hot_stock_agent.utils.ths_client.get_hot_stocks", lambda trade_date: ths_fallback)

    result = supervisor.build_candidate_pool_with_meta("20260515")

    assert result["candidates"] == ["000003.SZ", "000002.SZ", "000001.SZ"]
    assert result["meta"]["000003.SZ"]["candidate_tier"] == "A"
    assert result["meta"]["000003.SZ"]["source_confidence"] == 0.9
    assert "iwencai_limit_up" in result["meta"]["000003.SZ"]["candidate_sources"]
    assert result["meta"]["000001.SZ"]["candidate_tier"] == "B"


def test_candidate_pool_accepts_context_candidates(monkeypatch):
    _patch_cached_sources(monkeypatch)
    monkeypatch.setattr(supervisor.tc, "get_limit_list_d", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_ths_hot", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_dc_hot", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_daily_basic", lambda trade_date: None)
    monkeypatch.setattr(supervisor, "apply_filters", lambda codes, trade_date, degraded=False: codes)
    monkeypatch.setattr("hot_stock_agent.utils.iwencai_client.get_limit_up_candidates", lambda trade_date: None)
    monkeypatch.setattr("hot_stock_agent.utils.ths_client.get_hot_stocks", lambda trade_date: None)

    context = {
        "context_candidates": [
            {
                "ts_code": "300001.SZ",
                "source": "overnight_news",
                "tier": "D",
                "confidence": 0.7,
                "reason": "隔夜新闻催化",
            },
            {
                "ts_code": "300002.SZ",
                "source": "strong_theme_core",
                "tier": "E",
                "confidence": 0.65,
                "reason": "昨日强题材核心股",
            },
        ]
    }

    result = supervisor.build_candidate_pool_with_meta("20260514", overnight_context=context)

    assert result["candidates"] == ["300001.SZ", "300002.SZ"]
    assert result["meta"]["300001.SZ"]["candidate_tier"] == "D"
    assert result["meta"]["300002.SZ"]["candidate_tier"] == "E"
