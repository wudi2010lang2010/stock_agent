"""V3.18-smoke CLI — run backtest on specified trade dates."""
import argparse
from pathlib import Path

from hot_stock_agent.backtest.runner import run_backtest
from hot_stock_agent.backtest.report import write_reports


def main():
    p = argparse.ArgumentParser(description="V3.18-smoke backtest runner")
    p.add_argument("--dates", required=True, help="Comma-separated trade dates, e.g. 20260518,20260519")
    p.add_argument("--output-dir", default="hot_stock_agent/output/backtest_smoke",
                   help="Output directory for backtest reports")
    args = p.parse_args()
    dates = [d.strip() for d in args.dates.split(",") if d.strip()]

    print(f"Running V3.18-smoke backtest on {len(dates)} dates: {dates[0]} - {dates[-1]}")
    result = run_backtest(dates, mode="pre_market")
    print(f"Signals: {result['signal_days_count']}, Failed: {result['failed_days_count']}")
    for f in result.get("failed_days_detail", []):
        print(f"  Failed {f['trade_date']}: {f['reason']}")

    out = Path(args.output_dir)
    p_evals = result.get("prediction_evaluations", [])
    p_trades = result.get("trades", [])
    write_reports(result["signals"], p_trades, result.get("daily_returns", []),
                  out, prediction_evaluations=p_evals,
                  failed_days=result["failed_days_count"],
                  failed_detail=result["failed_days_detail"])
    print(f"Reports: {out}")


if __name__ == "__main__":
    main()
