"""9:35 开盘快照校验入口"""
import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import json
from datetime import datetime


def main():
    parser = argparse.ArgumentParser(description="开盘快照校验")
    parser.add_argument("--date", type=str, default=datetime.now().strftime("%Y%m%d"),
                       help="校验日期 YYYYMMDD")
    args = parser.parse_args()

    from hot_stock_agent.config import settings
    from hot_stock_agent.validators.opening_check import run_opening_check

    from hot_stock_agent.reports.generator import resolve_report_dir_for_date, resolve_report_input_path
    report_dir = resolve_report_dir_for_date(args.date, reports_dir=settings.REPORTS_DIR, require_input=True)
    report_input = resolve_report_input_path(report_dir)
    if not report_input.exists():
        print(f"[run_opening_check] 未找到盘前预测: {report_input}")
        return

    with open(report_input, "r", encoding="utf-8") as f:
        data = json.load(f)

    top20_codes = [p["ts_code"] for p in data.get("predictions", [])[:20]]
    print(f"[run_opening_check] 校验 Top {len(top20_codes)} 只, date={args.date}")

    results = run_opening_check(top20_codes, args.date)

    output_path = report_dir / "opening_check.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump({"date": args.date, "results": results.get("results", [])},
                  f, ensure_ascii=False, indent=2)
    print(f"[run_opening_check] 校验结果 → {output_path}")


if __name__ == "__main__":
    main()
