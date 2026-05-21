"""Signal snapshot: generate and save pre_market predictions for historical dates."""
from __future__ import annotations


def generate_signal(trade_date: str, mode: str = "pre_market") -> dict:
    """Generate a V3.17.2 prediction signal as if it were trade_date 09:00."""
    return _run_premarket_for_date(trade_date)


def _run_premarket_for_date(trade_date: str) -> dict:
    """Call V3.17.2 pre_market pipeline with historical data cutoff."""
    from hot_stock_agent.scripts.run_premarket import main as run_premarket
    import sys
    import json
    from pathlib import Path

    from hot_stock_agent.config import settings
    output_dir = settings.REPORTS_DIR / f"{trade_date}_backtest"
    output_dir.mkdir(parents=True, exist_ok=True)

    # Run pre_market for this historical date
    old_argv = sys.argv
    try:
        sys.argv = ["run_premarket.py", "--date", trade_date, "--force",
                    "--output-suffix", "backtest"]
        run_premarket()
    finally:
        sys.argv = old_argv

    # Read generated signal
    from hot_stock_agent.reports.generator import resolve_report_input_for_date, resolve_report_input_path

    ri_path = resolve_report_input_path(output_dir)
    if not ri_path.exists():
        ri_path = resolve_report_input_for_date(trade_date, reports_dir=settings.REPORTS_DIR)
    if not ri_path.exists():
        raise FileNotFoundError(f"No report for {trade_date} at {ri_path}")

    with open(ri_path, "r", encoding="utf-8") as f:
        ri = json.load(f)

    predictions = ri.get("predictions", [])
    top3 = [p for p in predictions[:3]]
    top10 = [p for p in predictions[:10]]

    mc = ri.get("market_context", {})

    return {
        "trade_date": trade_date,
        "signal_time": f"{trade_date[:4]}-{trade_date[4:6]}-{trade_date[6:]} 09:00:00",
        "mode": "pre_market",
        "top3": top3,
        "top10": top10,
        "global_data_quality": ri.get("global_data_quality", {}),
        "market_context_quality": mc.get("market_context_quality", "unknown"),
        "market_permission": mc.get("market_permission", "未知"),
        "short_emotion": ri.get("short_emotion", {}),
        "execution_strategy_allowed": ri.get("execution_strategy_allowed", False),
        "watch_strategy_allowed": ri.get("watch_strategy_allowed", True),
        "hot_coverage": _compute_hot_coverage(predictions),
        "concept_available_count": _count_concept(predictions, "available"),
        "concept_empty_count": _count_concept(predictions, "empty"),
        "concept_missing_count": _count_concept(predictions, "missing"),
        "data_cutoff": {
            "market_data_until": ri.get("reference_date", trade_date),
            "news_until": f"{trade_date[:4]}-{trade_date[4:6]}-{trade_date[6:]} 09:00:00",
            "announcement_until": "",
            "report_until": "",
            "financial_until": "",
            "generated_with_mode": "pre_market",
        },
    }


def _compute_hot_coverage(predictions: list) -> float:
    if not predictions:
        return 0.0
    top20 = predictions[:20]
    missing = sum(1 for p in top20 if p.get("dimensions", {}).get("popularity", 0) == 0)
    return round(1.0 - missing / max(len(top20), 1), 2)


def _count_concept(predictions: list, status: str) -> int:
    count = 0
    for p in predictions:
        cq = p.get("data_quality", {}).get("concept", "")
        if cq == status:
            count += 1
    return count


def _news_cutoff(news_items: list[dict], cutoff_time: str) -> list[dict]:
    if not news_items:
        return []
    return [n for n in news_items if n.get("published_at", "") <= cutoff_time]
