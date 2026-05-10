"""盘中轻量快照入口 — 每 30 分钟运行，仅用 rt_k"""
import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import json
from datetime import datetime
from hot_stock_agent.config import settings
from hot_stock_agent.utils import tushare_client as tc
from rich.console import Console
from rich.table import Table

console = Console()


def main():
    parser = argparse.ArgumentParser(description="盘中轻量快照")
    parser.add_argument("--time", type=str, required=True, help="时间点 HHMM (如 1000, 1030)")
    parser.add_argument("--date", type=str, default=datetime.now().strftime("%Y%m%d"),
                       help="日期 YYYYMMDD")
    args = parser.parse_args()

    report_dir = settings.REPORTS_DIR / args.date
    claude_json = report_dir / "top20_claude.json"
    if not claude_json.exists():
        console.print(f"[yellow]未找到盘前预测: {claude_json}[/yellow]")
        return

    with open(claude_json, "r", encoding="utf-8") as f:
        data = json.load(f)

    top20_codes = [p["ts_code"] for p in data.get("predictions", [])[:20]]

    idx_snapshot = {}
    for idx_code in ["000001.SH", "399006.SZ"]:
        df = tc.safe_call(tc.get_pro().index_daily, ts_code=idx_code, trade_date=args.date)
        if df is not None and not df.empty:
            idx_snapshot[idx_code] = {
                "close": float(df.iloc[0].get("close", 0)),
                "pct_chg": float(df.iloc[0].get("pct_chg", 0)),
            }

    stock_snapshot = []
    code_str = ",".join(top20_codes)
    rt_df = tc.safe_call(tc.get_pro().rt_k, ts_code=code_str)
    if rt_df is not None and not rt_df.empty:
        for _, row in rt_df.iterrows():
            stock_snapshot.append({
                "ts_code": row.get("ts_code", ""),
                "name": row.get("name", ""),
                "close": float(row.get("close", row.get("price", 0))),
                "pct_chg": float(row.get("pct_chg", 0)),
            })

    console.print(f"\n[bold]盘中快照 {args.date} {args.time}[/bold]")
    console.print(f"上证: {idx_snapshot.get('000001.SH', {}).get('pct_chg', 'N/A')}%")
    console.print(f"创业板: {idx_snapshot.get('399006.SZ', {}).get('pct_chg', 'N/A')}%")

    table = Table(box=None, padding=(0, 1))
    table.add_column("代码")
    table.add_column("名称")
    table.add_column("现价")
    table.add_column("涨跌幅")
    for s in stock_snapshot:
        table.add_row(s["ts_code"], s.get("name", ""), f"{s['close']:.2f}", f"{s.get('pct_chg', 0):+.2f}%")
    console.print(table)

    output_path = report_dir / f"intraday_{args.time}.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump({"date": args.date, "time": args.time, "indices": idx_snapshot, "stocks": stock_snapshot},
                  f, ensure_ascii=False, indent=2)
    console.print(f"[green]快照 → {output_path}[/green]")


if __name__ == "__main__":
    main()
