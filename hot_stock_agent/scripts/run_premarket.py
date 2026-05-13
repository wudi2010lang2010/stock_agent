"""盘前预测入口脚本 — Windows 任务计划 8:30 调用"""
import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import argparse


def main():
    parser = argparse.ArgumentParser(description="盘前预测 Pipeline")
    parser.add_argument("--date", type=str, default=None, help="数据基准日期 YYYYMMDD")
    parser.add_argument("--interactive", action="store_true", help="交互模式")
    parser.add_argument("--force", action="store_true", help="强制覆盖已有报告")
    args = parser.parse_args()

    from hot_stock_agent.utils.date_utils import get_prev_trade_date, today_str
    from hot_stock_agent.config import settings

    if args.date:
        trade_date = args.date
    else:
        trade_date = get_prev_trade_date(today_str(), 1)

    # 保护已有报告不被意外覆盖
    claude_json = settings.REPORTS_DIR / trade_date / "top20_claude.json"
    if claude_json.exists() and not args.force:
        print(f"[run_premarket] 报告已存在 {claude_json}，跳过 (--force 可强制覆盖)")
        return

    print(f"[run_premarket] 盘前预测启动, reference_date={trade_date}")

    from hot_stock_agent.agents.supervisor import build_candidate_pool, run_collectors
    from hot_stock_agent.agents.processors import signal_processor, scoring_engine, rank_aggregator
    from hot_stock_agent.agents.processors import copilot_reasoning
    from hot_stock_agent.reports.generator import generate_outputs, print_risk_panels
    from hot_stock_agent.utils.formatters import load_json

    prev_date = get_prev_trade_date(trade_date, 1)
    prev_date2 = get_prev_trade_date(trade_date, 2)
    print(f"[run_premarket] 前一交易日: {prev_date}, 前二交易日: {prev_date2}")

    candidates = build_candidate_pool(prev_date)  # 用前一日收盘数据构建候选池
    if not candidates:
        print("[run_premarket] 候选池为空，退出")
        return

    collector_results = run_collectors(candidates, trade_date, prev_date, prev_date2)

    signals = signal_processor.process_signals(
        collector_results.get("popularity", {}),
        collector_results.get("capital_flow", {}),
        collector_results.get("technical", {}),
        collector_results.get("concept", {}),
        collector_results.get("institutional", {}),
        candidates,
    )

    cycle_data = load_json(settings.CYCLE_FILE) or {}
    cycle = cycle_data.get("cycle", "混沌")
    defense_mode = cycle_data.get("defense_mode", False)
    weights = settings.ADAPTIVE_WEIGHTS.get(cycle, settings.DEFAULT_WEIGHTS)

    sorted_signals = scoring_engine.calculate_scores(
        collector_results.get("popularity", {}),
        collector_results.get("capital_flow", {}),
        collector_results.get("technical", {}),
        collector_results.get("concept", {}),
        collector_results.get("institutional", {}),
        candidates,
        weights=weights,
        cycle=cycle,
    )

    conflict_results = copilot_reasoning.detect_conflicts(
        signals, candidates,
        collector_results.get("popularity", {}),
        collector_results.get("capital_flow", {}),
        collector_results.get("technical", {}),
        collector_results.get("concept", {}),
        trade_date=trade_date,
    )

    for code in signals:
        if code in conflict_results:
            cr = conflict_results[code]
            signals[code]["conflict_alerts"] = cr.get("conflict_alerts", [])
            signals[code]["game_state"] = cr.get("game_state", "")
            signals[code]["is_alpha"] = cr.get("is_alpha", False)
            signals[code]["alpha_type"] = cr.get("alpha_type", "")

    # 填充股票名称
    from hot_stock_agent.utils.tushare_client import get_stock_basic
    basic_df = get_stock_basic()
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

    # sorted_signals 是 calculate_scores 内部重新创建的，需要同步 name + reason_short
    for code in sorted_signals:
        if code in name_map:
            sorted_signals[code]["name"] = name_map[code]
        if code in signals:
            sorted_signals[code]["reason_short"] = signals[code].get("reason_short", "")

    predictions = rank_aggregator.aggregate_ranks(sorted_signals, conflict_results, concept_map)

    market_ctx = collector_results.get("market_context")

    generate_outputs(predictions, market_ctx, trade_date, "pre_market", cycle, defense_mode, weights)

    print_risk_panels(predictions)
    print(f"[run_premarket] 盘前预测完成 — 输出: {settings.REPORTS_DIR / trade_date}")


if __name__ == "__main__":
    main()
