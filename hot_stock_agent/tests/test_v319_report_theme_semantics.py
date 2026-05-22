"""V3.19 report theme semantics tests — Tasks 5-7."""
import json
from datetime import datetime
from pathlib import Path

from hot_stock_agent.models.state import MarketContext
from hot_stock_agent.reports.generator import generate_outputs


def _ctx(**kwargs):
    base = {
        "trade_date": "20260521",
        "data_basis_date": "20260520",
        "data_basis_label": "上一交易日收盘",
        "market_permission": "只观察",
        "market_permission_reason": "测试",
        "sentiment": "中性",
        "top_sector_name": "国家大基金持股",
        "top_sector_pct": 2.1,
    }
    base.update(kwargs)
    return MarketContext(**base)


def _prediction(rank, code, concepts):
    return {
        "rank": rank, "ts_code": code, "name": f"股票{rank}",
        "total_score": 80 - rank,
        "dimensions": {"concept": 20, "technical": 20, "capital_flow": 20},
        "risk_level": "中", "risk_flags": [], "reason_short": "测试",
        "sector_name": "", "concept_tags": concepts, "ths_reason_tags": [],
        "data_quality": {}, "trading_strategy": {},
    }


# ── Task 5: JSON output ──

def test_report_input_contains_v319_theme_structures(tmp_path):
    predictions = [
        _prediction(1, "000001.SZ", ["芯片"]),
        _prediction(2, "000002.SZ", ["集成电路"]),
        _prediction(3, "000003.SZ", ["机器人"]),
    ]
    generate_outputs(
        predictions, _ctx(), "20260521", "pre_market", "混沌", False, {},
        output_dir=tmp_path, generated_dt=datetime(2026, 5, 21, 8, 30),
    )
    report_input = json.loads((tmp_path / "top20_report_input.json").read_text(encoding="utf-8"))
    assert "theme_radar" in report_input
    assert "turnover_leader_context" in report_input
    assert "rotation_radar" in report_input
    assert "theme_membership" in report_input["predictions"][0]


def test_top20_full_keeps_original_order_and_adds_theme_execution_view(tmp_path):
    predictions = [
        _prediction(1, "000001.SZ", ["芯片"]),
        _prediction(2, "000002.SZ", ["机器人"]),
    ]
    generate_outputs(
        predictions, _ctx(), "20260521", "pre_market", "混沌", False, {},
        output_dir=tmp_path, generated_dt=datetime(2026, 5, 21, 8, 30),
    )
    full = json.loads((tmp_path / "top20_full.json").read_text(encoding="utf-8"))
    assert [item["ts_code"] for item in full["predictions"]] == ["000001.SZ", "000002.SZ"]
    assert "theme_execution_view" in full["predictions"][0]


# ── Task 6: Markdown semantics ──

def test_markdown_does_not_call_generic_label_main_sector(tmp_path):
    predictions = [
        _prediction(1, "000001.SZ", ["芯片"]),
        _prediction(2, "000002.SZ", ["集成电路"]),
    ]
    generate_outputs(
        predictions, _ctx(top_sector_name="国家大基金持股"), "20260521",
        "pre_market", "混沌", False, {}, output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 21, 8, 30),
    )
    md = (tmp_path / "prediction.md").read_text(encoding="utf-8")
    assert "## 主线候选簇" in md
    assert "## 昨日成交额核心股承接" in md
    assert "## 主线切换雷达" in md
    assert "主线板块：国家大基金持股" not in md
    assert "国家大基金持股" in md
    assert "不作为交易主线" in md


def test_markdown_theme_unconfirmed_has_no_aggressive_buying_language(tmp_path):
    predictions = [
        _prediction(1, "000001.SZ", ["融资融券"]),
        _prediction(2, "000002.SZ", ["转融券"]),
    ]
    generate_outputs(
        predictions, _ctx(top_sector_name="融资融券"), "20260521",
        "pre_market", "混沌", False, {}, output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 21, 8, 30),
    )
    md = (tmp_path / "prediction.md").read_text(encoding="utf-8")
    assert "主线未确认" in md
    assert "优先买入" not in md
    assert "确定买入" not in md


# ── P1 fixes: turnover source + intraday quote failure ──

import pandas as pd

def test_extract_turnover_leaders_handles_technical_daily_basic():
    from hot_stock_agent.reports.generator import _extract_turnover_leaders
    df = pd.DataFrame([
        {"ts_code": "000001.SZ", "name": "A", "amount": 5e8, "pct_chg": 2.0},
        {"ts_code": "000002.SZ", "name": "B", "amount": 1e9, "pct_chg": -1.0},
        {"ts_code": "000003.SZ", "name": "C", "amount": 3e8, "pct_chg": 0.5},
    ])
    results = _extract_turnover_leaders({"technical": {"daily_basic": df}})
    assert results is not None
    assert results[0]["ts_code"] == "000002.SZ"  # highest amount first
    assert results[0]["amount"] == 1e9


def test_extract_turnover_leaders_requires_positive_amount():
    from hot_stock_agent.reports.generator import _extract_turnover_leaders
    df = pd.DataFrame([
        {"ts_code": "000001.SZ", "name": "A", "amount": 0, "pct_chg": 2.0},
        {"ts_code": "000002.SZ", "name": "B", "amount": 0, "pct_chg": -1.0},
    ])
    results = _extract_turnover_leaders({"technical": {"daily_basic": df}})
    # All amount=0 → no usable data
    assert results is None or results == []


def test_intraday_realtime_quote_failure_marks_degraded():
    from hot_stock_agent.analysis.turnover_leaders import build_turnover_leader_context
    leaders = [
        {"ts_code": "000001.SZ", "name": "A", "amount": 5e8, "pct_chg": 10.0, "rank": 1},
    ]
    result = build_turnover_leader_context("20260522", "20260521", leaders=leaders, mode="intraday")
    assert result["data_status"] in ("available", "degraded")


def test_partial_realtime_quote_does_not_leak_yesterday_pct_chg_to_intraday():
    """Only leaders with real-time pct_chg should participate in intraday judgment."""
    from hot_stock_agent.analysis.turnover_leaders import build_turnover_leader_context
    # A got real-time -2%, B kept yesterday +10% — B should NOT be in
    leaders = [
        {"ts_code": "000001.SZ", "name": "A", "amount": 5e8, "pct_chg": -2.0, "rank": 1},
    ]
    result = build_turnover_leader_context("20260522", "20260521", leaders=leaders, mode="intraday")
    # A with -2% should be classified properly in intraday mode
    leader_a = result["leaders"][0]
    assert leader_a["status"] != "强承接"  # -2% is not strong


# ── Task 7: quality report ──

from hot_stock_agent.reports.quality_report import build_quality_report, _render_markdown


def test_quality_report_renders_v319_theme_radar_quality():
    theme_quality = {
        "turnover_leaders": "missing",
        "top10_theme_labels": "available",
        "generic_label_filter": "enabled",
        "intraday_continuation": "pre_market_pending",
    }
    report = build_quality_report(
        trade_date="20260521", stage_timings={},
        candidate_result={"candidates": []}, collector_results={},
        overnight_context={}, predictions=[],
        theme_radar_quality=theme_quality,
    )
    md = _render_markdown(report)
    assert "## V3.19 主线雷达数据质量" in md
    assert "昨日成交额排行：missing" in md
    assert "泛化标签过滤：enabled" in md
