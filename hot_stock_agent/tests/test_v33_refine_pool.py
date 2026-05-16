from hot_stock_agent.context.refine_pool import build_refine_pool


def test_refine_pool_includes_coarse_top_and_candidate_tier_fallbacks():
    sorted_signals = {
        "000001.SZ": {"capital_flow": 10, "technical": 10, "raw": {}},
        "000002.SZ": {"capital_flow": 10, "technical": 10, "raw": {}},
        "000003.SZ": {"capital_flow": 10, "technical": 10, "raw": {}},
        "000004.SZ": {"capital_flow": 10, "technical": 10, "raw": {}},
    }
    candidate_meta = {
        "000004.SZ": {"candidate_tier": "A", "candidate_sources": ["iwencai_limit_up"]},
        "000003.SZ": {"candidate_tier": "B", "candidate_sources": ["ths_hot_zero_auth"]},
    }

    result = build_refine_pool(sorted_signals, candidate_meta, max_size=4, coarse_top_n=2)

    assert result["codes"] == ["000001.SZ", "000002.SZ", "000004.SZ", "000003.SZ"]
    assert "粗排Top2" in result["meta"]["reasons_by_code"]["000001.SZ"]
    assert "A层涨停/连板兜底" in result["meta"]["reasons_by_code"]["000004.SZ"]
    assert "B层热榜兜底" in result["meta"]["reasons_by_code"]["000003.SZ"]


def test_refine_pool_respects_max_size():
    sorted_signals = {
        f"00000{i}.SZ": {"capital_flow": 10, "technical": 10, "raw": {}}
        for i in range(1, 6)
    }

    result = build_refine_pool(sorted_signals, {}, max_size=3, coarse_top_n=5)

    assert len(result["codes"]) == 3
    assert result["meta"]["refine_pool_size"] == 3


def test_refine_pool_adds_strong_signal_fallback_reasons():
    sorted_signals = {
        "000001.SZ": {"capital_flow": 80, "technical": 20, "raw": {}},
        "000002.SZ": {"capital_flow": 20, "technical": 80, "raw": {}},
        "000003.SZ": {"capital_flow": 20, "technical": 20, "raw": {"ths_rank": 5}},
    }

    result = build_refine_pool(sorted_signals, {}, max_size=3, coarse_top_n=0)
    reasons = result["meta"]["reasons_by_code"]

    assert "资金强势兜底" in reasons["000001.SZ"]
    assert "技术强势兜底" in reasons["000002.SZ"]
    assert "同花顺热榜Top20" in reasons["000003.SZ"]
