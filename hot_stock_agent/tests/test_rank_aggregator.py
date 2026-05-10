"""Tests for rank_aggregator"""
from hot_stock_agent.agents.processors.rank_aggregator import build_reason_short, apply_sector_limit


def test_build_reason_short_limit_up_and_hot_rank():
    signals = {"ths_rank": 3, "is_limit_up": True, "macd_score": 80}
    result = build_reason_short(signals)
    assert "同花顺热榜#3" in result
    assert "涨停" in result


def test_build_reason_short_fallback():
    signals = {}
    result = build_reason_short(signals)
    assert result == "多维度综合领先"


def test_apply_sector_limit_blocks_4th():
    candidates = [
        {"ts_code": "A.SH", "rank": 1},
        {"ts_code": "B.SH", "rank": 2},
        {"ts_code": "C.SH", "rank": 3},
        {"ts_code": "D.SH", "rank": 4},
    ]
    concept_detail = {
        "A.SH": ["人工智能"],
        "B.SH": ["人工智能"],
        "C.SH": ["人工智能"],
        "D.SH": ["人工智能"],
    }
    result = apply_sector_limit(candidates, concept_detail)
    assert result[3].get("tag") == "OVEREXPOSED"
    assert "题材熔断" in result[3].get("risk_flags", [])
