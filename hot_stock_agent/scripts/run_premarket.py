"""Premarket prediction entrypoint."""
import argparse
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def main():
    parser = argparse.ArgumentParser(description="盘前预测 Pipeline")
    parser.add_argument("--date", type=str, default=None, help="数据基准日期 YYYYMMDD")
    parser.add_argument("--interactive", action="store_true", help="交互模式")
    parser.add_argument("--force", action="store_true", help="强制覆盖已有报告")
    parser.add_argument("--output-suffix", type=str, default=None, help="comparison output directory suffix")
    parser.add_argument("--news-cutoff", type=str, default=None, help="新闻截止时间，例如 2026-05-15 08:30:00")
    args = parser.parse_args()

    from hot_stock_agent.config import settings
    from hot_stock_agent.reports.generator import build_report_output_dir, generate_outputs, print_risk_panels
    from hot_stock_agent.utils.date_utils import get_prev_trade_date, today_str
    from hot_stock_agent.utils.formatters import load_json

    trade_date = args.date or today_str()
    output_dir = build_report_output_dir(trade_date, args.output_suffix)
    legacy_json = output_dir / settings.LEGACY_REPORT_INPUT_FILE
    if legacy_json.exists() and not args.force:
        print(f"[run_premarket] 报告已存在：{legacy_json}，跳过。使用 --force 可覆盖。")
        return

    print(f"[run_premarket] 盘前预测启动, reference_date={trade_date}")
    started_at = time.perf_counter()
    stage_timings = {}

    def mark_stage(name: str, stage_start: float) -> float:
        stage_timings[name] = time.perf_counter() - stage_start
        return time.perf_counter()

    from hot_stock_agent.agents.processors import copilot_reasoning, rank_aggregator, scoring_engine
    from hot_stock_agent.agents.supervisor import build_candidate_pool_with_meta, run_collectors
    from hot_stock_agent.context.overnight_context import (
        build_empty_overnight_context,
        enrich_overnight_context_from_collectors,
        write_overnight_context_files,
    )
    from hot_stock_agent.context.capital_tide import apply_capital_tide_to_context
    from hot_stock_agent.context.refine_pool import build_refine_pool

    prev_date = get_prev_trade_date(trade_date, 1)
    prev_date2 = get_prev_trade_date(trade_date, 2)
    print(f"[run_premarket] 前一交易日: {prev_date}, 前二交易日: {prev_date2}")

    stage_start = time.perf_counter()
    overnight_context = build_empty_overnight_context(trade_date, prev_date)
    candidate_result = build_candidate_pool_with_meta(prev_date, overnight_context=overnight_context)
    stage_start = mark_stage("candidate_pool", stage_start)
    candidates = candidate_result["candidates"]
    if not candidates:
        print("[run_premarket] 候选池为空，退出。")
        return

    collector_results = run_collectors(
        candidates,
        trade_date,
        prev_date,
        prev_date2,
        include_concept=False,
        market_context_basis_date=prev_date,
        market_context_basis_label="上一交易日收盘",
    )
    stage_start = mark_stage("collectors", stage_start)
    from hot_stock_agent.agents.collectors import concept as concept_collector

    collector_results["concept"] = concept_collector.collect_light(trade_date)
    stage_start = mark_stage("concept_light", stage_start)
    overnight_context = enrich_overnight_context_from_collectors(overnight_context, collector_results)
    overnight_context = apply_capital_tide_to_context(overnight_context, collector_results.get("market_context"))
    from hot_stock_agent.context.overnight_context import apply_layer3_news_to_context

    news_cutoff = args.news_cutoff or f"{trade_date[:4]}-{trade_date[4:6]}-{trade_date[6:]} 08:30:00"
    overnight_context = apply_layer3_news_to_context(overnight_context, [], cutoff_time=news_cutoff)

    cycle_data = load_json(settings.CYCLE_FILE) or {}
    cycle = cycle_data.get("cycle", "混沌")
    defense_mode = cycle_data.get("defense_mode", False)
    weights = settings.ADAPTIVE_WEIGHTS.get(cycle, settings.DEFAULT_WEIGHTS)
    from hot_stock_agent.context.market_permission import apply_market_permission_to_context

    market_ctx = collector_results.get("market_context")
    if market_ctx is not None:
        apply_market_permission_to_context(
            market_ctx,
            {"cycle": cycle, "defense_mode": defense_mode},
            overnight_context.get("capital_tide", {}),
        )

    sorted_signals = scoring_engine.calculate_scores(
        collector_results.get("popularity", {}),
        collector_results.get("capital_flow", {}),
        collector_results.get("technical", {}),
        collector_results.get("concept", {}),
        collector_results.get("institutional", {}),
        candidates,
        weights=weights,
        cycle=cycle,
        overnight_context=overnight_context,
    )
    stage_start = mark_stage("first_scoring", stage_start)

    refine_result = build_refine_pool(
        sorted_signals,
        candidate_result.get("meta", {}),
        max_size=getattr(settings, "REFINE_POOL_MAX_SIZE", 50),
        coarse_top_n=getattr(settings, "REFINE_POOL_COARSE_TOP_N", 40),
    )
    refine_codes = refine_result["codes"]
    overnight_context["refine_pool"] = refine_result["meta"]
    print(
        f"[run_premarket] 精查池: {len(refine_codes)} / {len(candidates)} "
        f"(粗排Top{refine_result['meta']['coarse_top_n']})"
    )

    collector_results["concept"] = concept_collector.collect_for_refine_pool(refine_codes, trade_date)
    stage_start = mark_stage("concept_refine", stage_start)
    overnight_context = enrich_overnight_context_from_collectors(overnight_context, collector_results)

    sorted_signals = scoring_engine.calculate_scores(
        collector_results.get("popularity", {}),
        collector_results.get("capital_flow", {}),
        collector_results.get("technical", {}),
        collector_results.get("concept", {}),
        collector_results.get("institutional", {}),
        candidates,
        weights=weights,
        cycle=cycle,
        overnight_context=overnight_context,
    )
    signals = sorted_signals
    stage_start = mark_stage("second_scoring", stage_start)

    conflict_results = copilot_reasoning.detect_conflicts(
        signals,
        candidates,
        collector_results.get("popularity", {}),
        collector_results.get("capital_flow", {}),
        collector_results.get("technical", {}),
        collector_results.get("concept", {}),
        trade_date=trade_date,
    )
    stage_start = mark_stage("conflict_detection", stage_start)

    for code in signals:
        if code in conflict_results:
            cr = conflict_results[code]
            signals[code]["conflict_alerts"] = cr.get("conflict_alerts", [])
            signals[code]["game_state"] = cr.get("game_state", "")
            signals[code]["is_alpha"] = cr.get("is_alpha", False)
            signals[code]["alpha_type"] = cr.get("alpha_type", "")

    from hot_stock_agent.utils.tushare_client import get_stock_basic_cached

    basic_df = get_stock_basic_cached()
    name_map = {}
    if basic_df is not None and not basic_df.empty:
        name_map = basic_df.set_index("ts_code")["name"].to_dict()

    concept_detail_df = collector_results.get("concept", {}).get("concept_detail")
    concept_map = {}
    if concept_detail_df is not None and not concept_detail_df.empty:
        for code in candidates:
            concepts = concept_detail_df[concept_detail_df["ts_code"] == code]["concept_name"].tolist()
            concept_map[code] = concepts

    from hot_stock_agent.agents.processors.rank_aggregator import build_reason_short

    for code in signals:
        sig = signals[code]
        sig["reason_short"] = build_reason_short(sig.get("raw", {}))
        sig["name"] = name_map.get(code, "")

    for code in sorted_signals:
        if code in name_map:
            sorted_signals[code]["name"] = name_map[code]
        if code in signals:
            sorted_signals[code]["reason_short"] = signals[code].get("reason_short", "")
        sorted_signals[code]["capital_tide"] = overnight_context.get("capital_tide", {})

    predictions = rank_aggregator.aggregate_ranks(sorted_signals, conflict_results, concept_map)
    top20_codes = [item["ts_code"] for item in predictions[:20]]

    overnight_context = apply_layer3_news_to_context(overnight_context, top20_codes, cutoff_time=news_cutoff)
    from hot_stock_agent.agents.processors.news_risk_adjuster import apply_news_risk_adjustment

    predictions = apply_news_risk_adjustment(predictions, overnight_context.get("stock_news_risks", {}))
    for code in signals:
        if code in overnight_context.get("stock_news_risks", {}):
            signals[code].setdefault("raw", {})["stock_news_risks"] = overnight_context["stock_news_risks"][code]

    report_stage_start = time.perf_counter()
    write_overnight_context_files(overnight_context, output_dir)
    full_data, report_input_data = generate_outputs(predictions, market_ctx, trade_date, "pre_market", cycle, defense_mode, weights, output_dir=output_dir, collector_results=collector_results, overnight_context=overnight_context)
    from hot_stock_agent.reports.quality_report import write_quality_report

    stage_timings["report_generation"] = time.perf_counter() - report_stage_start
    stage_timings["total"] = time.perf_counter() - started_at
    concept_detail = (collector_results.get("concept", {}) or {}).get("concept_detail")
    concept_avail = len(concept_detail) if concept_detail is not None and hasattr(concept_detail, '__len__') else 0
    # V3.19: theme radar quality summary
    theme_radar_quality = {
        "turnover_leaders": (report_input_data.get("turnover_leader_context") or {}).get("data_status", "missing"),
        "top10_theme_labels": "available" if report_input_data.get("theme_radar") else "missing",
        "generic_label_filter": "enabled",
        "intraday_continuation": (report_input_data.get("turnover_leader_context") or {}).get("data_mode", "unknown"),
    }
    write_quality_report(
        output_dir,
        trade_date=trade_date,
        stage_timings=stage_timings,
        candidate_result=candidate_result,
        collector_results=collector_results,
        overnight_context=overnight_context,
        predictions=predictions,
        market_context_quality=getattr(market_ctx, "market_context_quality", "high"),
        concept_available_count=concept_avail,
        theme_radar_quality=theme_radar_quality,
    )

    print_risk_panels(predictions)
    print(f"[run_premarket] 盘前预测完成，输出目录: {output_dir}")


if __name__ == "__main__":
    main()
