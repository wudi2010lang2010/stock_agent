import json
from datetime import datetime

from hot_stock_agent.models.state import MarketContext
from hot_stock_agent.reports.executability import build_run_phase
from hot_stock_agent.reports.generator import generate_outputs


def test_premarket_0929_is_auction_stage():
    """V3.16.1: 09:15-09:30 is auction stage with is_auction=True, is_late_premarket=False."""
    result = build_run_phase("pre_market", datetime(2026, 5, 19, 9, 29))

    assert result["run_phase"] == "竞价阶段"
    assert result.get("is_auction") is True
    assert result.get("is_late_premarket") is False
    assert "竞价" in result["late_warning"]


def test_premarket_0930_is_late_premarket():
    result = build_run_phase("pre_market", datetime(2026, 5, 19, 9, 30))

    assert result["run_phase"] == "盘中补跑"
    assert result["is_late_premarket"] is True
    assert result["late_warning"] == "当前已过开盘时间，本报告只能作为盘中补充观察，不可按盘前计划直接执行。"


def _prediction(rank=1, ts_code=None, close=20.0, concept_tags=None):
    return {
        "rank": rank,
        "ts_code": ts_code or f"00000{rank}.SZ",
        "name": f"测试股票{rank}",
        "close": close,
        "total_score": 80 - rank,
        "dimensions": {
            "popularity": 80,
            "capital_flow": 75,
            "technical": 70,
            "concept": 60,
            "institutional": 50,
        },
        "concept_tags": concept_tags or [],
        "risk_level": "低",
        "risk_flags": [],
        "reason_short": "多维度综合领先",
        "trading_strategy": {
            "buy_timing": "竞价强势可考虑小仓跟随",
            "position_suggestion": "小仓试错",
            "entry_conditions": ["放量突破"],
            "take_profit_strategy": ["冲高分批止盈"],
            "stop_loss_strategy": ["跌破分时均线止损"],
            "invalid_conditions": ["板块走弱"],
        },
    }


def test_late_premarket_markdown_uses_intraday_rerun_title(tmp_path):
    ctx = MarketContext(limit_stats_available=True, market_context_quality="high",trade_date="20260519", market_permission="可进攻", sentiment="强势")

    generate_outputs(
        predictions=[_prediction(rank=1, concept_tags=["云办公"])],
        market_context=ctx,
        reference_date="20260519",
        mode="pre_market",
        cycle="主升",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 19, 9, 30),
    )

    markdown = (tmp_path / "prediction.md").read_text(encoding="utf-8")
    report_input = json.loads((tmp_path / "top20_report_input.json").read_text(encoding="utf-8"))

    assert "# A股热门股票盘中补跑观察报告" in markdown
    assert "当前已过开盘时间，本报告只能作为盘中补充观察" in markdown
    assert report_input["run_phase"] == "盘中补跑"
    assert report_input["is_late_premarket"] is True


def test_market_permission_low_downgrades_top3_title_and_buy_timing(tmp_path):
    ctx = MarketContext(limit_stats_available=True, market_context_quality="high",
        trade_date="20260519",
        market_permission="低仓试错",
        market_permission_reason="市场情绪偏弱，只允许低仓试错。",
        sentiment="中性",
    )

    generate_outputs(
        predictions=[_prediction(rank=1, concept_tags=["云办公"]), _prediction(rank=2, concept_tags=["云办公"]), _prediction(rank=3, concept_tags=["云办公"])],
        market_context=ctx,
        reference_date="20260519",
        mode="pre_market",
        cycle="主升",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 19, 9, 29),
    )

    markdown = (tmp_path / "prediction.md").read_text(encoding="utf-8")
    report_input = json.loads((tmp_path / "top20_report_input.json").read_text(encoding="utf-8"))

    assert "优先观察候选" in markdown
    assert "## Top3 核心候选" not in markdown
    assert "当前市场许可不足，Top3 只代表观察优先级，不代表开仓顺序。" in markdown
    assert "竞价强势可考虑小仓跟随" not in markdown
    assert "等待盘中确认，不追高" in markdown
    assert report_input["predictions"][0]["trading_strategy"]["buy_timing"] == "等待盘中确认，不追高"
    assert report_input["predictions"][0]["trading_strategy_original"]["buy_timing"] == "竞价强势可考虑小仓跟随"


def test_downgraded_report_removes_core_candidate_and_full_trade_plan_words(tmp_path):
    ctx = MarketContext(limit_stats_available=True, market_context_quality="high",
        trade_date="20260519",
        market_permission="低仓试错",
        market_permission_reason="市场情绪偏弱，只允许低仓试错。",
        sentiment="中性",
    )

    generate_outputs(
        predictions=[_prediction(rank=1, concept_tags=["云办公"]), _prediction(rank=2, concept_tags=["云办公"]), _prediction(rank=3, concept_tags=["云办公"])],
        market_context=ctx,
        reference_date="20260519",
        mode="pre_market",
        cycle="主升",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 19, 9, 29),
    )

    markdown = (tmp_path / "prediction.md").read_text(encoding="utf-8")

    assert "核心候选" not in markdown
    assert "Top3 条件化交易策略" not in markdown
    assert "Top3 非主线观察清单" in markdown
    assert "观察条件" in markdown
    assert "放弃观察条件" in markdown
    assert "风险提醒" in markdown
    assert "- 买入时机：" not in markdown
    assert "- 止盈策略：" not in markdown
    assert "- 止损策略：" not in markdown


def test_full_output_keeps_original_fields_and_adds_execution_view(tmp_path):
    ctx = MarketContext(limit_stats_available=True, market_context_quality="high",
        trade_date="20260519",
        market_permission="低仓试错",
        sentiment="中性",
    )

    generate_outputs(
        predictions=[_prediction(rank=1, close=20.0, concept_tags=["云办公"])],
        market_context=ctx,
        reference_date="20260519",
        mode="pre_market",
        cycle="主升",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 19, 9, 29),
    )

    full = json.loads((tmp_path / "top20_full.json").read_text(encoding="utf-8"))
    first = full["predictions"][0]

    assert first["rank"] == 1
    assert first["total_score"] == 79
    assert first["trading_strategy"]["buy_timing"] == "竞价强势可考虑小仓跟随"
    assert "personal_filter" not in first
    assert first["execution_view"]["personal_filter"]["tradable"] is True
    assert first["execution_view"]["trading_strategy_for_report"]["buy_timing"] == "等待盘中确认，不追高"
    assert "市场许可不足" in first["execution_view"]["execution_downgrade_reasons"]


def test_execution_view_rewrites_theme_condition_from_sector_name(tmp_path):
    ctx = MarketContext(limit_stats_available=True, market_context_quality="high",
        trade_date="20260519",
        market_permission="低仓试错",
        sentiment="中性",
        top_sector_name="云办公",
    )
    prediction = _prediction(rank=1, close=20.0, concept_tags=["云办公"])
    prediction["sector_name"] = "算力租赁"
    prediction["trading_strategy"]["entry_conditions"] = [
        "所属题材 华为概念 需要同步走强。",
    ]

    generate_outputs(
        predictions=[prediction],
        market_context=ctx,
        reference_date="20260519",
        mode="pre_market",
        cycle="主升",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 19, 9, 29),
    )

    report_input = json.loads((tmp_path / "top20_report_input.json").read_text(encoding="utf-8"))
    conditions = "；".join(report_input["predictions"][0]["trading_strategy"]["entry_conditions"])

    assert "所属题材 算力租赁 需要同步走强。" in conditions
    assert "华为概念" not in conditions


def test_market_allowed_failed_downgrades_top3_even_when_permission_can_attack(tmp_path):
    ctx = MarketContext(limit_stats_available=True, market_context_quality="high",trade_date="20260519", market_permission="可进攻", sentiment="弱势")

    generate_outputs(
        predictions=[_prediction(rank=1, concept_tags=["云办公"])],
        market_context=ctx,
        reference_date="20260519",
        mode="pre_market",
        cycle="主升",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 19, 9, 29),
    )

    markdown = (tmp_path / "prediction.md").read_text(encoding="utf-8")
    report_input = json.loads((tmp_path / "top20_report_input.json").read_text(encoding="utf-8"))

    assert "优先观察候选" in markdown
    assert report_input["predictions"][0]["funnel_checks"]["market_allowed"] == "不通过"
    assert "大盘不通过" in "；".join(report_input["predictions"][0]["execution_downgrade_reasons"])