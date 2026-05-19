from hot_stock_agent.reports.quality_report import _render_markdown, build_quality_report
from hot_stock_agent.trading.turnover_risk import classify_turnover_risk


def test_high_turnover_up_with_strong_close_is_healthy():
    result = classify_turnover_risk(
        turnover_rate=12,
        pct_chg=6,
        close=10.8,
        open=10.0,
        high=11.0,
        low=9.9,
        volume_ratio=1.8,
    )

    assert result == "健康高换手"


def test_high_turnover_with_upper_shadow_is_intraday_pullback():
    result = classify_turnover_risk(
        turnover_rate=12,
        pct_chg=2,
        close=10.2,
        open=10.0,
        high=11.0,
        low=9.9,
        volume_ratio=1.8,
    )

    assert result == "冲高回落"


def test_high_turnover_and_high_volume_ratio_is_blowup_divergence():
    result = classify_turnover_risk(
        turnover_rate=18,
        pct_chg=5,
        close=10.5,
        open=10.0,
        high=10.7,
        low=9.9,
        volume_ratio=3.2,
    )

    assert result == "高位爆量分歧"


def test_high_volume_ratio_but_weak_gain_is_volume_stagnation():
    result = classify_turnover_risk(
        turnover_rate=8,
        pct_chg=0.5,
        close=10.05,
        open=10.0,
        high=10.2,
        low=9.9,
        volume_ratio=3.0,
    )

    assert result == "放量滞涨"


def test_quality_report_counts_turnover_risk_labels():
    report = build_quality_report(
        trade_date="20260519",
        stage_timings={},
        candidate_result={"candidates": []},
        collector_results={},
        overnight_context={},
        predictions=[
            {"rank": 1, "ts_code": "000001.SZ", "name": "A", "risk_level": "中", "risk_flags": ["健康高换手"]},
            {"rank": 2, "ts_code": "000002.SZ", "name": "B", "risk_level": "高", "risk_flags": ["冲高回落"]},
            {"rank": 3, "ts_code": "000003.SZ", "name": "C", "risk_level": "高", "risk_flags": ["冲高回落"]},
        ],
    )

    assert report["risks"]["turnover_risk_flags"] == {"冲高回落": 2, "健康高换手": 1}


def test_quality_report_markdown_renders_turnover_risk_summary():
    markdown = _render_markdown({
        "trade_date": "20260519",
        "total_elapsed_seconds": 0,
        "candidate_count": 0,
        "refine_pool_size": 0,
        "stage_timings": {},
        "collector_timings": [],
        "optimization_hints": [],
        "concept_detail": {},
        "top20_quality": [],
        "risks": {
            "high_risk_count": 1,
            "medium_risk_count": 0,
            "risk_flags": {"冲高回落": 1},
            "turnover_risk_flags": {"冲高回落": 1},
        },
    })

    assert "### 换手风险细分" in markdown
    assert "- 冲高回落: 1" in markdown
