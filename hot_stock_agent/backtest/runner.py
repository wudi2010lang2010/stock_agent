"""Backtest runner — iterate historical trade dates, generate signals, simulate trades."""
from __future__ import annotations

from hot_stock_agent.backtest.signal_snapshot import generate_signal


def run_backtest(dates: list[str], mode: str = "pre_market") -> dict:
    """Run backtest over a list of trade_dates. Single-day failures don't stop execution."""
    signals = []
    failed = []
    for d in dates:
        try:
            sig = generate_signal(d, mode=mode)
            signals.append(sig)
        except Exception as e:
            failed.append({"trade_date": d, "reason": str(e)[:200]})

    return {
        "signal_days_count": len(signals),
        "failed_days_count": len(failed),
        "failed_days_detail": failed,
        "signals": signals,
    }


def _evaluate_signal(signal: dict) -> dict:
    """Placeholder for evaluation logic."""
    return {}
