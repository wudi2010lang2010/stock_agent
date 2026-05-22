"""V3.19 turnover leaders tests — Task 3."""
from hot_stock_agent.analysis.turnover_leaders import build_turnover_leader_context


def _leader(rank, code, pct, amount=1000000000, theme_tags=None):
    return {"rank": rank, "ts_code": code, "name": f"股票{rank}",
            "amount": amount, "pct_chg": pct, "theme_tags": theme_tags or []}


def test_missing_turnover_leaders_returns_data_insufficient():
    result = build_turnover_leader_context("20260521", "20260520", leaders=None, mode="pre_market")
    assert result["data_status"] == "missing"
    assert result["conclusion"] == "数据不足"
    assert result["data_mode"] == "pre_market_pending"


def test_premarket_has_pending_today_confirmation():
    leaders = [_leader(i, f"00000{i}.SZ", pct=1.0) for i in range(1, 11)]
    result = build_turnover_leader_context("20260521", "20260520", leaders=leaders, mode="pre_market")
    assert result["data_status"] == "available"
    assert result["data_mode"] == "pre_market_pending"
    assert result["leaders"][0]["status"] == "待开盘确认"
    assert result["conclusion"] == "待开盘确认"


def test_partial_coverage_rank6_10_not_misused_as_top1_5():
    """When only rank 6-10 leaders are available, top1_5 must be 数据不足."""
    leaders = [_leader(i, f"00000{i}.SZ", pct=2.0) for i in range(6, 11)]
    result = build_turnover_leader_context("20260522", "20260521", leaders=leaders, mode="intraday")
    assert result["top1_5_summary"]["status"] in ("数据不足", "部分缺失")
    assert result["top6_10_summary"]["status"] != "数据不足"
    assert result["missing_quote_count"] == 5


def test_intraday_top1_5_weak_top6_10_strong_outputs_high_low_rotation():
    leaders = []
    for i in range(1, 6):
        leaders.append(_leader(i, f"00000{i}.SZ", pct=-2.0))
    for i in range(6, 11):
        leaders.append(_leader(i, f"0000{i}.SZ", pct=2.0))
    result = build_turnover_leader_context("20260521", "20260520", leaders=leaders, mode="intraday")
    assert result["top1_5_summary"]["status"] == "核心分歧"
    assert result["top6_10_summary"]["status"] == "次核心承接"
    assert result["conclusion"] == "高低切倾向"
