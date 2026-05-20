"""V3.16 report auditability — full test suite covering all 7 acceptance fixes."""
import pytest, json, tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

CST = ZoneInfo("Asia/Shanghai")


def _dt(hour: int, minute: int) -> datetime:
    return datetime(2026, 5, 19, hour, minute, tzinfo=CST)


def _dummy_prediction(rank=1, ts_code="000988.SZ", name="华工科技", concept_tags=None) -> dict:
    return {
        "rank": rank, "ts_code": ts_code, "name": name, "total_score": 40.0,
        "dimensions": {"popularity": 30, "capital_flow": 0, "technical": 71, "concept": 63, "institutional": 0},
        "risk_level": "低", "risk_flags": [], "reason_short": "涨停",
        "sector_name": "", "concept_tags": concept_tags or [],
        "data_quality": {},
        "trading_strategy": {"buy_timing": "等待确认", "entry_conditions": ["所属题材 云办公 需要同步走强。"],
                             "take_profit_strategy": ["+10%"], "stop_loss_strategy": ["-5%"],
                             "invalid_conditions": ["题材退潮"]},
        "funnel_checks": {"market_allowed": "通过", "emotion_supported": "通过", "sector_confirmed": "通过",
                          "technical_trigger": "通过", "capital_confirmed": "通过", "risk_filter": "通过",
                          "summary": "全部通过"},
        "personal_filter": {"tradable": True, "warnings": [], "max_affordable_lots": 10, "estimated_position_amount": 50000},
        "execution_downgrade_reasons": [], "capital_tide": {},
        "conflict_alerts": [], "game_state": "", "is_alpha": False, "alpha_type": "", "tag": "",
        "trading_strategy_original": {}, "watch_strategy": "", "raw": {},
        "dimension_scores_raw": {},
    }


def _ctx(**overrides) -> "MarketContext":
    from hot_stock_agent.models.state import MarketContext
    defaults = {
        "trade_date": "20260519", "data_basis_date": "20260519",
        "data_basis_label": "上一交易日收盘",
        "market_context_quality": "high", "market_permission": "可进攻",
        "market_permission_reason": "", "sentiment": "强势",
        "up_count": 3000, "down_count": 1000, "up_down_ratio": 3.0,
        "limit_up_count": 82, "limit_down_count": 0, "max_ladder": 6,
        "limit_stats_available": True,
        "top_sector_name": "云办公", "top_sector_pct": 3.70,
    }
    defaults.update(overrides)
    return MarketContext(**defaults)


# ── Task 1: run_phase 四阶段 ──

class TestRunPhase:
    def test_premarket_before_0915(self):
        from hot_stock_agent.reports.executability import build_run_phase
        r = build_run_phase("pre_market", _dt(9, 14))
        assert r["run_phase"] == "盘前"

    def test_auction_0915_to_0929(self):
        from hot_stock_agent.reports.executability import build_run_phase
        r = build_run_phase("pre_market", _dt(9, 20))
        assert r["run_phase"] == "竞价阶段"

    def test_late_premarket_0930(self):
        from hot_stock_agent.reports.executability import build_run_phase
        r = build_run_phase("pre_market", _dt(10, 0))
        assert r["run_phase"] == "盘中补跑"

    def test_post_market_1500(self):
        from hot_stock_agent.reports.executability import build_run_phase
        r = build_run_phase("pre_market", _dt(20, 0))
        assert r["run_phase"] == "盘后回放"
        assert r["is_post_market"] is True

    def test_resolve_report_mode(self):
        from hot_stock_agent.reports.executability import build_run_phase, resolve_report_mode
        assert resolve_report_mode("pre_market", build_run_phase("pre_market", _dt(8, 0))) == "pre_market"
        assert resolve_report_mode("pre_market", build_run_phase("pre_market", _dt(9, 20))) == "auction"
        assert resolve_report_mode("pre_market", build_run_phase("pre_market", _dt(10, 0))) == "late_premarket"
        assert resolve_report_mode("pre_market", build_run_phase("pre_market", _dt(20, 0))) == "post_market_replay"


# ── Fix 1: mode 展示一致 ──

class TestModeConsistency:
    """prediction.md mode must match JSON mode."""

    def test_markdown_mode_matches_json_mode(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction()]
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(20, 0))
            # JSON mode
            with open(out / "top20_report_input.json", "r", encoding="utf-8") as f:
                json_mode = json.load(f)["mode"]
            # Markdown mode
            md = (out / "prediction.md").read_text(encoding="utf-8")
            md_mode_line = [l for l in md.split("\n") if "模式" in l and "**" in l][0]
            md_mode = md_mode_line.split("**模式**: ")[1].split(" |")[0].strip()
            assert md_mode == json_mode, f"Markdown mode '{md_mode}' != JSON mode '{json_mode}'"
            assert "post_market_replay" in md_mode_line


# ── Fix 2-3: global_data_quality 展示 + low 抑制策略 ──

class TestGlobalDataQualityDisplay:
    """prediction.md must reflect global_data_quality, and suppress strategy when low."""

    def _make_collector_meta(self, **overrides):
        base = {
            "market_context": {"elapsed_seconds": 4.0, "status": "success", "datasets": {}},
            "limit_stats": {"elapsed_seconds": 1.0, "status": "success", "datasets": {}},
            "popularity": {"elapsed_seconds": 10.0, "status": "success",
                           "datasets": {"dc_hot": {"status": "missing"}, "hsgt_top10": {"status": "missing"}}},
            "technical": {"elapsed_seconds": 0.1, "status": "success",
                          "datasets": {"daily": {"status": "missing"}}},
            "capital_flow": {"elapsed_seconds": 5.0, "status": "success", "datasets": {}},
        }
        base.update(overrides)
        return {"collectors": base}

    def test_markdown_quality_summary_uses_global_data_quality(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction()]
        meta = self._make_collector_meta()
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0),
                             collector_results={"_meta": meta},
                             stage_timings={"total": 60},
                             candidate_result={"candidates": list(range(100))})
            # Check report_input.json for global_data_quality
            with open(out / "top20_report_input.json", "r", encoding="utf-8") as f:
                ri = json.load(f)
            gdq = ri.get("global_data_quality", {})
            gdq_status = gdq.get("status", "unknown")
            # prediction.md must NOT say "缺失说明：无"
            md = (out / "prediction.md").read_text(encoding="utf-8")
            assert "缺失说明：无" not in md, "Should not say '缺失说明：无' when data is missing"
            if gdq_status in ("degraded", "low"):
                assert "dc_hot" in md or "hsgt_top10" in md or "daily" in md or "缺失" in md

    def test_low_quality_suppresses_top3_strategy(self):
        """When global_data_quality is low, report must not output execution strategy lines."""
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction()]
        meta = self._make_collector_meta(
            market_context={"elapsed_seconds": 0, "status": "missing", "datasets": {}},
            limit_stats={"elapsed_seconds": 0, "status": "missing", "datasets": {}},
            technical={"elapsed_seconds": 0, "status": "missing",
                       "datasets": {"daily": {"status": "missing"}, "factor_pro": {"status": "missing"}}},
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0),
                             collector_results={"_meta": meta},
                             stage_timings={"total": 60},
                             candidate_result={"candidates": list(range(100))})
            md = (out / "prediction.md").read_text(encoding="utf-8")
            # Must NOT have execution strategy
            assert "可交易性" not in md
            assert "最大可买" not in md
            assert "买入时机" not in md
            assert "止盈策略" not in md
            assert "止损策略" not in md
            assert "条件化交易策略" not in md
            assert "条件化观察策略" not in md
            # Must have observation-only notice
            assert "仅作观察" in md or "不可执行" in md or "数据不足" in md


# ── Fix 4: 情绪双口径 ──

class TestDualEmotionSource:
    """short_emotion must be in report_input, with basis_date/source. Report shows dual source."""

    def test_short_emotion_has_basis_date_and_source(self):
        from hot_stock_agent.context.short_emotion import build_short_emotion_snapshot
        snap = build_short_emotion_snapshot({"cycle": "主升"}, _ctx(),
                                            basis_date="20260518", source="上一交易日收盘")
        assert snap["basis_date"] == "20260518"
        assert snap["source"] == "上一交易日收盘"

    def test_short_emotion_in_report_input(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction()]
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0))
            with open(out / "top20_report_input.json", "r", encoding="utf-8") as f:
                ri = json.load(f)
            assert "short_emotion" in ri, "report_input must include short_emotion_snapshot"
            se = ri["short_emotion"]
            assert "basis_date" in se
            assert "source" in se

    def test_markdown_dual_emotion_source(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction()]
        ctx = _ctx(data_basis_date="20260518", data_basis_label="上一交易日收盘")
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, ctx, "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0))
            md = (out / "prediction.md").read_text(encoding="utf-8")
            # Should show market_context source info
            assert "市场上下文口径" in md or "数据基准" in md


# ── Fix 5: sector_membership ──

class TestSectorMembership:
    def test_sector_membership_exists_for_top3(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [
            _dummy_prediction(1, "000988.SZ", "华工科技", concept_tags=["AI算力"]),
            _dummy_prediction(2, "601678.SH", "滨化股份", concept_tags=["在线办公"]),
            _dummy_prediction(3, "002421.SZ", "达实智能", concept_tags=["机器人"]),
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0))
            with open(out / "top20_report_input.json", "r", encoding="utf-8") as f:
                ri = json.load(f)
            for p in ri["predictions"][:3]:
                assert "sector_membership" in p, f"{p['ts_code']} missing sector_membership"
                sm = p["sector_membership"]
                assert sm["status"] in ("main_sector", "related_sector", "unrelated", "unknown")

    def test_online_office_matches_cloud_office_via_alias(self):
        from hot_stock_agent.reports.sector_matcher import classify_sector_membership
        r = classify_sector_membership({"concept_tags": ["在线办公"]}, "云办公")
        assert r["status"] == "main_sector"

    def test_robot_unrelated_to_cloud_office(self):
        from hot_stock_agent.reports.sector_matcher import classify_sector_membership
        r = classify_sector_membership({"concept_tags": ["机器人", "减速器"]}, "云办公")
        assert r["status"] == "unrelated"

    def test_markdown_shows_sector_membership_label(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction(1, "002421.SZ", "达实智能", concept_tags=["机器人"])]
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0))
            md = (out / "prediction.md").read_text(encoding="utf-8")
            assert any(tag in md for tag in ["主线候选", "套利候选", "非主线候选"])


# ── Fix 6: 黑名单全分支过滤 ──

class TestThemeBlacklist:
    def test_blacklist_not_in_entry_conditions(self):
        """entry_conditions must not contain blacklisted themes."""
        from hot_stock_agent.reports.executability import _select_execution_theme
        stock = {"concept_tags": ["转融券标的", "融资融券", "沪股通", "深股通", "云办公"],
                 "sector_name": "", "raw": {}}
        result = _select_execution_theme(stock, _ctx(top_sector_name="云办公"))
        assert "转融券" not in result
        assert "融资融券" not in result
        assert "沪股通" not in result
        assert "深股通" not in result

    def test_select_execution_theme_ths_fallback_filters_blacklist(self):
        from hot_stock_agent.reports.executability import _select_execution_theme
        stock = {"ths_reason_tags": "转融券标的，沪股通，融资融券",
                 "concept_tags": [], "sector_name": "", "raw": {}}
        result = _select_execution_theme(stock, _ctx())
        assert "转融券" not in result
        assert "沪股通" not in result

    def test_blacklist_not_in_overnight_strong_themes(self):
        from hot_stock_agent.context.overnight_context import summarize_market_review
        import pandas as pd
        limit = pd.DataFrame({"ts_code": ["000001.SZ", "000002.SZ"], "limit": ["U", "U"],
                              "limit_times": [2, 1]})
        concept = pd.DataFrame({"ts_code": ["000001.SZ", "000001.SZ", "000002.SZ"],
                                "concept_name": ["云办公", "转融券标的", "沪股通"]})
        result = summarize_market_review(limit, concept)
        for theme in result.get("strong_themes", []):
            assert not any(excl in theme.get("theme_name", "") for excl in
                           ["转融券标的", "融资融券", "沪股通", "深股通", "MSCI"]), \
                f"Blacklisted theme found in strong_themes: {theme}"


# ── Fix 7: 补充直测 ──

# ── Final fix: global_data_quality 传递链路 + low 策略抑制 ──

class TestGlobalDQPropagation:
    """global_data_quality must propagate from quality report to all output files."""

    def test_global_data_quality_propagates_to_report_input(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction()]
        gdq = {"status": "low", "missing_components": ["hsgt_top10", "daily", "dc_hot"],
               "affects": ["核心数据缺失，不允许输出Top3执行策略"]}
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0),
                             global_data_quality=gdq)
            for fname in ["top20_report_input.json", "top20_full.json", "top20_claude.json"]:
                with open(out / fname, "r", encoding="utf-8") as f:
                    data = json.load(f)
                assert data.get("global_data_quality", {}).get("status") == "low", \
                    f"{fname}: expected low, got {data.get('global_data_quality', {}).get('status')}"
                assert "hsgt_top10" in str(data.get("global_data_quality", {}).get("missing_components", []))

    def test_markdown_shows_low_quality_missing_components(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction()]
        gdq = {"status": "low", "missing_components": ["hsgt_top10", "daily", "dc_hot"],
               "core_missing": ["hsgt_top10", "daily"], "non_core_missing": ["dc_hot"],
               "affects": ["核心数据缺失，不允许输出Top3执行策略"]}
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0),
                             global_data_quality=gdq)
            md = (out / "prediction.md").read_text(encoding="utf-8")
            assert "数据质量：low" in md
            assert "hsgt_top10" in md
            assert "daily" in md

    def test_low_quality_suppresses_top3_strategy_section(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction()]
        gdq = {"status": "low", "missing_components": ["daily"],
               "affects": ["核心数据缺失，不允许输出Top3执行策略"]}
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0),
                             global_data_quality=gdq)
            md = (out / "prediction.md").read_text(encoding="utf-8")
            assert "条件化交易策略" not in md
            assert "条件化观察策略" not in md

    def test_low_quality_no_execution_fields_in_markdown(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction()]
        gdq = {"status": "low", "missing_components": ["daily"],
               "affects": ["核心数据缺失，不允许输出Top3执行策略"]}
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0),
                             global_data_quality=gdq)
            md = (out / "prediction.md").read_text(encoding="utf-8")
            assert "可交易性" not in md
            assert "最大可买" not in md
            assert "买入时机" not in md
            assert "止盈策略" not in md
            assert "止损策略" not in md
            assert "触发条件" not in md

    def test_low_quality_json_marks_report_suppressed(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction()]
        gdq = {"status": "low", "missing_components": ["daily"],
               "affects": ["核心数据缺失，不允许输出Top3执行策略"]}
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0),
                             global_data_quality=gdq)
            with open(out / "top20_report_input.json", "r", encoding="utf-8") as f:
                ri = json.load(f)
            ts = ri["predictions"][0].get("trading_strategy", {})
            assert ts.get("report_suppressed_by_quality") is True, \
                f"trading_strategy should be marked suppressed: {ts}"


# ── Fix: MSCI概念 blacklist ──

class TestMSCIBlacklist:
    def test_msci_concept_in_exclude_tags(self):
        from hot_stock_agent.reports.theme_filter import THEME_EXCLUDE_TAGS, is_excluded_theme
        assert "MSCI概念" in THEME_EXCLUDE_TAGS
        assert is_excluded_theme("MSCI概念") is True

    def test_msci_concept_filtered_from_overnight_themes(self):
        from hot_stock_agent.context.overnight_context import summarize_market_review
        import pandas as pd
        limit = pd.DataFrame({"ts_code": ["000001.SZ", "000002.SZ"], "limit": ["U", "U"],
                              "limit_times": [2, 1]})
        concept = pd.DataFrame({"ts_code": ["000001.SZ", "000001.SZ", "000002.SZ"],
                                "concept_name": ["云办公", "MSCI概念", "沪股通"]})
        result = summarize_market_review(limit, concept)
        themes = [t["theme_name"] for t in result.get("strong_themes", [])]
        assert "MSCI概念" not in themes
        assert "沪股通" not in themes


# ── 最后口径修复：双情绪源 + emotion_basis_compare + 缺失分层 ──

class TestEmotionBasisCompare:
    """emotion_basis_compare must detect inconsistent limit stats between overnight and market_context."""

    def test_emotion_basis_compare_detects_inconsistent_limit_stats(self):
        from hot_stock_agent.reports.generator import _build_emotion_basis_compare
        overnight_review = {"limit_up_count": 20, "limit_down_count": 5, "max_ladder": 1,
                            "market_regime": "防守"}
        emotion = {"limit_up_count": 82, "limit_down_count": 0, "max_ladder": 6,
                   "basis_date": "20260518", "source": "上一交易日收盘"}
        result = _build_emotion_basis_compare(overnight_review, emotion, "20260518")
        assert result["is_inconsistent"] is True
        assert result["overnight"]["limit_up_count"] == 20
        assert result["overnight"]["max_ladder"] == 1
        assert result["market_context"]["limit_up_count"] == 82
        assert result["market_context"]["max_ladder"] == 6

    def test_emotion_basis_compare_consistent_when_same(self):
        from hot_stock_agent.reports.generator import _build_emotion_basis_compare
        overnight_review = {"limit_up_count": 82, "max_ladder": 6}
        emotion = {"limit_up_count": 82, "max_ladder": 6,
                   "basis_date": "20260518", "source": "上一交易日收盘"}
        result = _build_emotion_basis_compare(overnight_review, emotion, "20260518")
        assert result["is_inconsistent"] is False

    def test_prediction_md_shows_dual_emotion_basis_warning(self):
        from hot_stock_agent.reports.generator import generate_outputs
        overnight = {"market_review": {"limit_up_count": 20, "max_ladder": 1, "market_regime": "防守",
                                       "limit_down_count": 5, "summary": "昨涨停20，连板高度1"},
                     "prev_trade_date": "20260518"}
        predictions = [_dummy_prediction()]
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0),
                             overnight_context=overnight)
            md = (out / "prediction.md").read_text(encoding="utf-8")
            assert "情绪口径说明" in md or "口径不一致" in md or "复盘口径" in md


class TestDataQualityMD:
    """data_quality_report.md must include global_data_quality section."""

    def test_data_quality_md_shows_global_data_quality(self):
        from hot_stock_agent.reports.quality_report import build_quality_report, _render_markdown
        report = build_quality_report("20260519", {"total": 60}, {"candidates": list(range(100))},
                                      {"_meta": {"collectors": {}}}, {}, [])
        md = _render_markdown(report)
        assert "全局数据质量" in md
        assert report["global_data_quality"]["status"] in md

    def test_non_core_missing_dataset_is_reported_separately(self):
        """Non-core missing like limit_list_d_all should appear separately from core missing."""
        from hot_stock_agent.reports.generator import generate_outputs
        meta = {"collectors": {
            "limit_stats": {"elapsed_seconds": 1.0, "status": "success",
                            "datasets": {"limit_list_d_all": {"status": "missing"}}},
            "popularity": {"elapsed_seconds": 10.0, "status": "success",
                           "datasets": {"dc_hot": {"status": "missing"}, "hsgt_top10": {"status": "missing"}}},
            "technical": {"elapsed_seconds": 0.1, "status": "success",
                          "datasets": {"daily": {"status": "missing"}}},
        }}
        predictions = [_dummy_prediction()]
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260519", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0),
                             collector_results={"_meta": meta})
            md = (out / "prediction.md").read_text(encoding="utf-8")
            # Core missing should be shown
            assert "dc_hot" in md or "hsgt_top10" in md or "daily" in md
            # Non-core missing should also appear somewhere
            with open(out / "top20_report_input.json", "r", encoding="utf-8") as f:
                ri = json.load(f)
            gdq = ri.get("global_data_quality", {})
            missing = gdq.get("missing_components", [])
            assert "limit_list_d_all" in missing or "limit_list_d_all" in str(missing)


# ── V3.16.1: 竞价口径修复 ──

class TestAuctionTitle:
    def test_auction_title_is_auction_not_late_premarket(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction()]
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260520", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(9, 20))
            md = (out / "prediction.md").read_text(encoding="utf-8")
            assert "竞价阶段观察报告" in md
            assert "盘中补跑" not in md

    def test_auction_has_is_auction_true(self):
        from hot_stock_agent.reports.executability import build_run_phase
        r = build_run_phase("pre_market", _dt(9, 20))
        assert r.get("is_auction") is True
        assert r.get("is_late_premarket") is False


class TestLimitStatsMissing:
    def test_limit_stats_unavailable_shows_missing_not_zero(self):
        from hot_stock_agent.context.short_emotion import build_short_emotion_snapshot
        ctx = _ctx(limit_up_count=0, limit_down_count=0, max_ladder=0, limit_stats_available=False)
        snap = build_short_emotion_snapshot({"cycle": "主升"}, ctx)
        assert snap["limit_up_count"] is None
        assert snap["limit_down_count"] is None
        assert snap["max_ladder"] is None

    def test_limit_stats_missing_marks_cycle_unknown(self):
        from hot_stock_agent.context.short_emotion import build_short_emotion_snapshot
        ctx = _ctx(limit_stats_available=False)
        snap = build_short_emotion_snapshot({"cycle": "主升"}, ctx)
        assert snap["emotion_supported"] in ("谨慎", "不判定")


class TestWeakMainSector:
    def test_weak_sector_pct_shows_unconfirmed(self):
        from hot_stock_agent.reports.generator import _sector_text
        ctx = _ctx(top_sector_pct=0.62)
        text = _sector_text(ctx)
        assert "未确认" in text

    def test_all_top3_unrelated_shows_unconfirmed_sector(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [
            _dummy_prediction(1, "000001.SZ", "A", concept_tags=["机器人"]),
            _dummy_prediction(2, "000002.SZ", "B", concept_tags=["汽车"]),
            _dummy_prediction(3, "000003.SZ", "C", concept_tags=["医药"]),
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(top_sector_name="云办公", top_sector_pct=0.62),
                             "20260520", "pre_market", "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0))
            md = (out / "prediction.md").read_text(encoding="utf-8")
            assert "未确认" in md


class TestTop3NonMainTitle:
    def test_all_unrelated_top3_uses_non_main_title(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [
            _dummy_prediction(1, "000001.SZ", "A", concept_tags=["机器人"]),
            _dummy_prediction(2, "000002.SZ", "B", concept_tags=["汽车"]),
            _dummy_prediction(3, "000003.SZ", "C", concept_tags=["医药"]),
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260520", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0))
            md = (out / "prediction.md").read_text(encoding="utf-8")
            assert "非主线确认" in md


class TestExecutionStrategyAllowed:
    def test_low_quality_sets_execution_strategy_allowed_false(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction()]
        gdq = {"status": "low", "core_missing": ["daily"], "non_core_missing": [], "missing_components": ["daily"], "affects": ["核心数据缺失"]}
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260520", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0),
                             global_data_quality=gdq)
            with open(out / "top20_report_input.json", "r", encoding="utf-8") as f:
                ri = json.load(f)
            assert ri.get("execution_strategy_allowed") is False

    def test_high_quality_sets_execution_strategy_allowed_true(self):
        from hot_stock_agent.reports.generator import generate_outputs
        predictions = [_dummy_prediction()]
        gdq = {"status": "high", "core_missing": [], "non_core_missing": [], "missing_components": [], "affects": []}
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir)
            generate_outputs(predictions, _ctx(), "20260520", "pre_market",
                             "主升", False, {}, output_dir=out, generated_dt=_dt(8, 0),
                             global_data_quality=gdq)
            with open(out / "top20_report_input.json", "r", encoding="utf-8") as f:
                ri = json.load(f)
            assert ri.get("execution_strategy_allowed") is True


class TestAdditionalAcceptance:
    def test_sector_membership_not_default_passing(self):
        """When top_sector is 云办公 and stock has no matching concept, sector_confirmed should NOT be 通过."""
        from hot_stock_agent.reports.funnel_checks import build_funnel_checks
        stock = _dummy_prediction(1, "002421.SZ", "达实智能", concept_tags=["机器人", "汽车零部件"])
        market = {"sentiment": "强势", "top_sector_name": "云办公"}
        emotion = {"cycle": "主升", "defense_mode": False}
        funnel = build_funnel_checks(stock, market, emotion)
        # Should not just pass by default
        assert funnel["sector_confirmed"] != "通过", \
            f"sector_confirmed should not be 通过 for unrelated stock, got: {funnel['sector_confirmed']}"

    def test_auction_stage_marks_is_auction_true_not_late_premarket(self):
        """V3.16.1: auction has is_auction=True, not is_late_premarket=True."""
        from hot_stock_agent.reports.executability import build_run_phase
        r = build_run_phase("pre_market", _dt(9, 20))
        assert r.get("is_auction") is True
        assert r.get("is_late_premarket") is False
        assert r["is_post_market"] is False
