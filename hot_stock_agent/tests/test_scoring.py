"""评分逻辑单元测试（不需要 API 调用，用 mock 数据）"""
import sys
sys.path.insert(0, "D:/claude_project")

import pandas as pd
from hot_stock_agent.agents.processors.signal_processor import process_signals
from hot_stock_agent.agents.processors.scoring_engine import calculate_scores
from hot_stock_agent.agents.processors.rank_aggregator import build_reason_short, aggregate_ranks
from hot_stock_agent.agents.processors.copilot_reasoning import detect_conflicts
from hot_stock_agent.trading.turnover_risk import is_turnover_risk_label


def _make_mock_popularity(codes_with_ranks):
    """造热度 mock 数据"""
    ths_rows = []
    dc_rows = []
    limit_rows = []
    for code, ths_r, dc_r, limit_type in codes_with_ranks:
        ths_rows.append({"ts_code": code, "rank": ths_r})
        dc_rows.append({"ts_code": code, "rank": dc_r})
        if limit_type:
            limit_rows.append({"ts_code": code, "limit": limit_type, "limit_times": 2, "open_times": 0})
    return {
        "ths_hot": pd.DataFrame(ths_rows) if ths_rows else None,
        "dc_hot": pd.DataFrame(dc_rows) if dc_rows else None,
        "limit_list": pd.DataFrame(limit_rows) if limit_rows else None,
    }


def _make_mock_capital_flow(codes_with_net):
    """造资金 mock 数据"""
    mf_rows = []
    hsgt_rows = []
    for code, net_amt, north_amt in codes_with_net:
        mf_rows.append({"ts_code": code, "net_amount": net_amt})
        if north_amt:
            hsgt_rows.append({"ts_code": code, "net_amount": north_amt})
    mf_df = pd.DataFrame(mf_rows) if mf_rows else None
    hsgt_df = pd.DataFrame(hsgt_rows) if hsgt_rows else None
    if mf_df is not None:
        mf_df["net_mf_3d"] = mf_df["net_amount"]
    return {
        "moneyflow_dc_3d": mf_df,
        "hsgt_top10": hsgt_df if hsgt_rows else None,
        "margin_change": None,
        "moneyflow_dc": mf_df,
    }


def _make_mock_technical(codes_with_factors):
    """造技术 mock 数据 (MACD/KDJ/RSI/VR)"""
    rows = []
    db_rows = []
    daily_rows = []
    for code, macd_dif, macd_dea, macd_val, kdj_j, rsi_6, vr in codes_with_factors:
        rows.append({
            "ts_code": code, "macd_dif": macd_dif, "macd_dea": macd_dea,
            "macd": macd_val, "kdj_j": kdj_j, "rsi_6": rsi_6,
            "volume_ratio": vr, "close": 10.0, "open": 9.5,
            "high": 10.2, "low": 9.3, "ma_bfq_250": 8.0,
        })
        db_rows.append({"ts_code": code, "turnover_rate": 15.0, "circ_mv": 5e8})
        daily_rows.append({"ts_code": code, "pct_chg": 5.0, "amount": 1e9})
    return {
        "factor_pro": pd.DataFrame(rows) if rows else None,
        "daily_basic": pd.DataFrame(db_rows) if db_rows else None,
        "daily": pd.DataFrame(daily_rows) if daily_rows else None,
    }


def _make_mock_concept(codes_with_concepts):
    """造题材 mock 数据"""
    detail_rows = []
    for code, concepts in codes_with_concepts:
        for c in concepts:
            detail_rows.append({"ts_code": code, "concept_name": c})
    return {
        "concept_detail": pd.DataFrame(detail_rows) if detail_rows else None,
        "dc_concept": pd.DataFrame([
            {"ts_code": "CPT1", "name": "人工智能", "strength": 500, "lead_stock_code": "000001.SZ", "pct_change": 3.5},
            {"ts_code": "CPT2", "name": "新能源", "strength": 300, "lead_stock_code": "000002.SZ", "pct_change": 1.2},
        ]),
        "limit_list_d_all": pd.DataFrame([
            {"ts_code": "000001.SZ", "limit": "U"},
            {"ts_code": "000001.SZ", "limit": "U"},
            {"ts_code": "000002.SZ", "limit": "U"},
        ]),
    }


def _make_mock_institutional(codes_with_broker):
    """造机构 mock 数据"""
    broker_rows = []
    for code, rec_count in codes_with_broker:
        for _ in range(rec_count):
            broker_rows.append({"ts_code": code})
    return {
        "broker_recommend": pd.DataFrame(broker_rows) if broker_rows else None,
        "report_rc": None,
    }


def test_scoring_pipeline():
    """验证完整评分管道：3 只股票，不同特征"""
    codes = ["000001.SZ", "000002.SZ", "000003.SZ"]

    popularity = _make_mock_popularity([
        ("000001.SZ", 3, 5, "U"),    # 热榜高位 + 涨停
        ("000002.SZ", 15, 20, None), # 热榜中位
        ("000003.SZ", 60, 80, None), # 热榜低位
    ])

    capital_flow = _make_mock_capital_flow([
        ("000001.SZ", 5e8, 2e8),     # 主力+北向双流入
        ("000002.SZ", -1e8, 0),       # 主力流出
        ("000003.SZ", 0, 0),          # 无数据
    ])

    technical = _make_mock_technical([
        ("000001.SZ", 0.5, 0.3, 0.2, 65, 62, 2.5),   # MACD金叉+KDJ正常+RSI正常+放量
        ("000002.SZ", -0.3, -0.1, -0.2, 85, 88, 0.5), # MACD死叉+KDJ过热+RSI超买+缩量
        ("000003.SZ", 0.1, 0.05, 0.05, 50, 50, 1.0),  # 中性
    ])

    concept = _make_mock_concept([
        ("000001.SZ", ["人工智能", "芯片", "5G"]),
        ("000002.SZ", ["新能源"]),
        ("000003.SZ", ["房地产", "基建"]),
    ])

    institutional = _make_mock_institutional([
        ("000001.SZ", 3),   # 3家券商推荐
        ("000002.SZ", 0),
        ("000003.SZ", 1),
    ])

    # 跑评分
    signals = process_signals(popularity, capital_flow, technical, concept, institutional, codes)

    # 验证所有股票都有评分
    assert all(c in signals for c in codes), "所有股票应有评分"

    # 000001 应该是最高分（热榜前三+涨停+资金流入+金叉+龙头+3券商推荐）
    s1 = signals["000001.SZ"]
    assert s1["popularity"] > 50, f"热榜+涨停热度应高, got {s1['popularity']}"
    assert s1["capital_flow"] > 30, f"资金流入评分应高, got {s1['capital_flow']}"
    assert s1["concept"] > 50, f"龙头+多概念应高, got {s1['concept']}"

    # 000002 技术面应差（死叉+超买+缩量）
    s2 = signals["000002.SZ"]
    assert s2["technical"] < 50, f"死叉+超买+缩量技术面应差, got {s2['technical']}"
    assert s2["capital_flow"] < 30, f"资金流出评分应低, got {s2['capital_flow']}"

    # 跑评分引擎
    sorted_signals = calculate_scores(popularity, capital_flow, technical, concept, institutional, codes)
    ranked_codes = list(sorted_signals.keys())
    assert ranked_codes[0] == "000001.SZ", f"000001应排第一, got {ranked_codes[0]}"

    # 跑冲突检测
    conflicts = detect_conflicts(signals, codes, popularity, capital_flow, technical, concept, trade_date="20260508")
    assert "000001.SZ" in conflicts

    # 跑 reason_short
    reason = build_reason_short(signals["000001.SZ"]["raw"])
    assert "涨停" in reason or "热榜" in reason or "龙头" in reason or "MACD" in reason

    print("[PASS] scoring pipeline: 3 stocks, correct ranking, conflict detection OK")


def test_risk_detection():
    """验证风险标签检测"""
    codes = ["000001.SZ"]

    popularity = _make_mock_popularity([
        ("000001.SZ", 1, 2, "U"),
    ])
    # 修改 limit_times 来触发连板过热
    popularity["limit_list"]["limit_times"] = 3

    capital_flow = _make_mock_capital_flow([
        ("000001.SZ", -1e8, 0),  # 主力流出 → 资金背离
    ])

    technical = _make_mock_technical([
        ("000001.SZ", 0.5, 0.3, 0.2, 65, 90, 2.5),  # RSI=90 → 高位超买
    ])
    technical["daily_basic"]["turnover_rate"] = 25.0  # 换手率25% → 异常

    concept = _make_mock_concept([("000001.SZ", ["人工智能"])])
    institutional = _make_mock_institutional([("000001.SZ", 0)])

    signals = process_signals(popularity, capital_flow, technical, concept, institutional, codes)
    flags = signals["000001.SZ"]["risk_flags"]

    assert "连板过热" in flags, f"应有连板过热, got {flags}"
    assert "高位超买" in flags, f"应有高位超买, got {flags}"
    assert any(is_turnover_risk_label(flag) for flag in flags), f"应有换手风险细分标签, got {flags}"
    assert "资金背离" in flags, f"应有资金背离, got {flags}"

    print(f"[PASS] risk detection: 4 risk flags triggered {flags}")


def test_signal_processor_boundary():
    """Verify boundary cases: empty data, zero scores, max scores"""
    codes = ["000001.SZ"]
    empty_data = {"ths_hot": None, "dc_hot": None, "limit_list": None}
    empty_capital = {"moneyflow_dc_3d": None, "hsgt_top10": None, "margin_change": None, "moneyflow_dc": None}
    empty_tech = {"factor_pro": None, "daily_basic": None, "daily": None}
    empty_concept = {"concept_detail": None, "dc_concept": None, "limit_list_d_all": None}
    empty_inst = {"broker_recommend": None, "report_rc": None}

    signals = process_signals(empty_data, empty_capital, empty_tech, empty_concept, empty_inst, codes)
    s = signals["000001.SZ"]

    # With no data, all dimensions should be 0
    assert s["popularity"] == 0.0, f"popularity should be 0, got {s['popularity']}"
    assert s["capital_flow"] == 0.0, f"capital_flow should be 0, got {s['capital_flow']}"
    assert s["risk_flags"] == [], f"no risk flags expected, got {s['risk_flags']}"
    print("[PASS] boundary: empty data produces zero scores")


def test_scoring_engine_consistency():
    """Verify scoring engine produces consistent rankings"""
    codes = ["000001.SZ", "000002.SZ"]
    popularity = {
        "ths_hot": pd.DataFrame([{"ts_code": "000001.SZ", "rank": 5}]),
        "dc_hot": pd.DataFrame([{"ts_code": "000001.SZ", "rank": 10}]),
        "limit_list": None,
    }
    capital_flow = {
        "moneyflow_dc_3d": pd.DataFrame([{"ts_code": "000001.SZ", "net_mf_3d": 1e8}, {"ts_code": "000002.SZ", "net_mf_3d": -1e8}]),
        "hsgt_top10": None, "margin_change": None, "moneyflow_dc": None,
    }
    technical = {"factor_pro": None, "daily_basic": None, "daily": None}
    concept = {"concept_detail": None, "dc_concept": None, "limit_list_d_all": None}
    institutional = {"broker_recommend": None, "report_rc": None}

    sorted_signals = calculate_scores(popularity, capital_flow, technical, concept, institutional, codes)
    ranked = list(sorted_signals.keys())
    assert ranked[0] == "000001.SZ", f"stock with positive signals should rank first, got {ranked[0]}"
    print(f"[PASS] scoring consistency: rank order correct {ranked}")


if __name__ == "__main__":
    test_scoring_pipeline()
    test_risk_detection()
    test_signal_processor_boundary()
    test_scoring_engine_consistency()
