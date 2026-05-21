from pathlib import Path
from datetime import datetime

from hot_stock_agent.models.state import MarketContext
from hot_stock_agent.context.overnight_context import write_overnight_context_files
from hot_stock_agent.reports.generator import build_report_output_dir, generate_outputs, resolve_report_input_path


def _prediction(raw=None, rank=1, concept_tags=None):
    return {
        "rank": rank,
        "ts_code": f"00000{rank}.SZ",
        "name": f"测试股票{rank}",
        "total_score": 70 - rank,
        "dimensions": {
            "popularity": 70,
            "capital_flow": 60,
            "technical": 65,
            "concept": 50,
            "institutional": 40,
        },
        "risk_level": "低",
        "risk_flags": [],
        "reason_short": "多维度综合领先",
        "raw": raw or {"rsi_6": 88, "macd_dif": 0.12},
        "concept_tags": concept_tags or [],
    }


def test_generate_outputs_writes_report_input_without_raw_fields(tmp_path):
    ctx = MarketContext(trade_date="20260514")
    generate_outputs(
        predictions=[_prediction()],
        market_context=ctx,
        reference_date="20260514",
        mode="pre_market",
        cycle="混沌",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
    )

    report_input = tmp_path / "top20_report_input.json"
    assert report_input.exists()

    text = report_input.read_text(encoding="utf-8")
    assert "rsi_6" not in text
    assert "macd_dif" not in text
    assert "top20_report_input" not in text


def test_generate_outputs_writes_concept_tags_to_report_input(tmp_path):
    ctx = MarketContext(trade_date="20260514")
    prediction = _prediction()
    prediction["concept_tags"] = ["人工智能", "消费电子"]
    generate_outputs(
        predictions=[prediction],
        market_context=ctx,
        reference_date="20260514",
        mode="pre_market",
        cycle="混沌",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
    )

    report_input = (tmp_path / "top20_report_input.json").read_text(encoding="utf-8")
    assert "concept_tags" in report_input
    assert "人工智能" in report_input
    assert "rsi_6" not in report_input


def test_generate_outputs_keeps_legacy_claude_file_during_compatibility(tmp_path):
    ctx = MarketContext(trade_date="20260514")
    generate_outputs(
        predictions=[_prediction()],
        market_context=ctx,
        reference_date="20260514",
        mode="pre_market",
        cycle="混沌",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
    )

    assert (tmp_path / "top20_report_input.json").exists()
    assert (tmp_path / "top20_claude.json").exists()


def test_generate_outputs_writes_v312_premarket_trading_loop_sections(tmp_path):
    ctx = MarketContext(
        trade_date="20260514",
        up_count=3200,
        down_count=1800,
        up_down_ratio=1.78,
        sentiment="偏强",
        max_ladder=4,
        top_sector_name="人工智能",
        top_sector_pct=2.35,
        north_flow_total=12.5,
        north_flow_detail="北向资金净流入",
        market_permission="可进攻",
    )
    generate_outputs(
        predictions=[_prediction(rank=i, concept_tags=["人工智能"]) for i in range(1, 11)],
        market_context=ctx,
        reference_date="20260514",
        mode="pre_market",
        cycle="启动",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 14, 9, 29),
    )

    markdown = (tmp_path / "prediction.md").read_text(encoding="utf-8")
    expected_sections = [
        "## 大盘",
        "## 短线情绪周期",
        "## 市场热度标签 / 主线候选",
        "## 候选池漏斗",
        "## Top3 核心候选",
        "## Top4-10 备选观察",
        "## 操作/风控",
    ]
    cursor = -1
    for section in expected_sections:
        next_pos = markdown.find(section)
        assert next_pos > cursor
        cursor = next_pos

    assert "大盘允许" in markdown
    assert "短线情绪支持" in markdown
    assert "主线板块确认" in markdown
    assert "活跃股过滤" in markdown
    assert "技术启动确认" in markdown
    assert "资金确认" in markdown
    assert "风控过滤" in markdown
    assert "Top3/Top10 输出" in markdown
    assert "核心候选，不等于无条件买入" in markdown
    assert "备选观察，不作为买入清单" in markdown
    assert "测试股票3" in markdown
    assert "测试股票4" in markdown


def test_generate_outputs_writes_v314_market_context_trust_lines(tmp_path):
    ctx = MarketContext(
        trade_date="20260519",
        data_basis_date="20260518",
        data_basis_label="上一交易日收盘",
        market_context_quality="medium",
        market_context_warnings=["涨跌停与连板数据缺失"],
        market_permission="只观察",
        market_permission_reason="资金潮汐退潮，优先防守。",
        sentiment="中性",
        up_down_ratio=1.2,
    )

    generate_outputs(
        predictions=[_prediction(rank=1)],
        market_context=ctx,
        reference_date="20260519",
        mode="pre_market",
        cycle="主升",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
    )

    # V3.16: quality now from global_data_quality; pass collector_results to set it
    collector_results = {
        "_meta": {
            "collectors": {
                "limit_stats": {"elapsed_seconds": 1.0, "status": "success",
                                "datasets": {"limit_list_d": {"status": "missing"}}},
            }
        }
    }
    generate_outputs(
        predictions=[_prediction(rank=1)],
        market_context=ctx,
        reference_date="20260519",
        mode="pre_market",
        cycle="主升",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
        collector_results=collector_results,
    )

    markdown = (tmp_path / "prediction.md").read_text(encoding="utf-8")

    assert "**报告日期**: 20260519" in markdown
    assert "**数据基准**: 20260519" not in markdown
    assert "数据基准：20260518 上一交易日收盘" in markdown
    assert "数据质量：" in markdown
    assert "市场许可：只观察；资金潮汐退潮，优先防守。" in markdown


def test_resolve_report_input_prefers_v3_file(tmp_path):
    legacy = tmp_path / "top20_claude.json"
    v3 = tmp_path / "top20_report_input.json"
    legacy.write_text("{}", encoding="utf-8")
    v3.write_text("{}", encoding="utf-8")

    assert resolve_report_input_path(tmp_path) == v3


def test_resolve_report_input_falls_back_to_legacy_file(tmp_path):
    legacy = tmp_path / "top20_claude.json"
    legacy.write_text("{}", encoding="utf-8")

    assert resolve_report_input_path(tmp_path) == legacy


def test_build_report_output_dir_appends_safe_suffix(tmp_path):
    output_dir = build_report_output_dir("20260515", "v31_candidate_pool", reports_dir=tmp_path)

    assert output_dir == tmp_path / "20260515_v31_candidate_pool"


def test_build_report_output_dir_uses_default_without_suffix(tmp_path):
    output_dir = build_report_output_dir("20260515", None, reports_dir=tmp_path)

    assert output_dir == tmp_path / "20260515"


def test_write_overnight_context_files_creates_json_and_md(tmp_path):
    ctx = {
        "trade_date": "20260515",
        "prev_trade_date": "20260514",
        "market_review": {"summary": "昨日涨停 80 只。", "strong_themes": []},
        "themes": [],
        "news_items": [],
        "data_quality": {"news_available": False},
        "warnings": ["新闻数据不可用。"],
    }

    write_overnight_context_files(ctx, tmp_path)

    assert (tmp_path / "overnight_context.json").exists()
    assert (tmp_path / "overnight_context.md").exists()
    assert "昨日涨停" in (tmp_path / "overnight_context.md").read_text(encoding="utf-8")
