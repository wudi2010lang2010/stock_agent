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
    from hot_stock_agent.reports.generator import resolve_report_input_path
    report_input = resolve_report_input_path(report_dir)
    if not report_input.exists():
        console.print(f"[yellow]未找到盘前预测: {report_input}[/yellow]")
        return

    with open(report_input, "r", encoding="utf-8") as f:
        data = json.load(f)

    top20_codes = [p["ts_code"] for p in data.get("predictions", [])[:20]]

    # 实时行情：腾讯财经（零鉴权，盘中实时更新）
    from hot_stock_agent.utils.tencent_client import get_quotes
    tx_df = get_quotes(top20_codes + ["000001.SH", "399006.SZ"])
    tx_map = {}
    idx_snapshot = {}
    stock_snapshot = []
    if tx_df is not None and not tx_df.empty:
        for _, row in tx_df.iterrows():
            code = row["ts_code"]
            entry = {
                "ts_code": code,
                "name": row.get("name", ""),
                "close": float(row.get("close", 0)),
                "pct_chg": float(row.get("pct_chg", 0) if row.get("pct_chg") is not None else 0),
            }
            if code in ("000001.SH", "399006.SZ"):
                idx_snapshot[code] = entry
            else:
                stock_snapshot.append(entry)
        stock_snapshot.sort(key=lambda x: top20_codes.index(x["ts_code"]) if x["ts_code"] in top20_codes else 999)

    console.print(f"\n[bold]盘中快照 {args.date} {args.time}[/bold]")
    sh = idx_snapshot.get("000001.SH", {})
    cy = idx_snapshot.get("399006.SZ", {})
    console.print(f"上证: {sh.get('close', 'N/A')} ({sh.get('pct_chg', 0):+.2f}%)")
    console.print(f"创业板: {cy.get('close', 'N/A')} ({cy.get('pct_chg', 0):+.2f}%)")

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
