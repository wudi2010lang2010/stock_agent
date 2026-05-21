"""CLI 入口 + Pipeline 编排"""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
from datetime import datetime


def main():
    parser = argparse.ArgumentParser(description="Hot Stock Top 10 Prediction Agent")
    parser.add_argument("--mode", type=str, required=True,
                       choices=["pre_market", "opening", "intraday", "review", "buy", "sell", "positions"],
                       help="运行模式")
    parser.add_argument("--date", type=str, default=None, help="数据基准日期 YYYYMMDD")
    parser.add_argument("--time", type=str, default=None, help="盘中时间点 HHMM (仅 intraday 模式)")
    parser.add_argument("--interactive", action="store_true", help="交互模式 (高风险标的暂停确认)")
    parser.add_argument("--force", action="store_true", help="强制覆盖已有报告 (pre_market)")
    parser.add_argument("--output-suffix", type=str, default=None, help="comparison output directory suffix (pre_market)")
    parser.add_argument("--news-cutoff", type=str, default=None, help="news cutoff time for pre_market")
    parser.add_argument("--code", type=str, default=None, help="股票代码 (buy)")
    parser.add_argument("--name", type=str, default=None, help="股票名称 (buy)")
    parser.add_argument("--price", type=float, default=None, help="成交价格 (buy/sell)")
    parser.add_argument("--quantity", type=int, default=None, help="成交数量 (buy/sell)")
    parser.add_argument("--reason", type=str, default="", help="买入/卖出理由")
    parser.add_argument("--trade-id", type=str, default=None, help="交易编号 (sell)")
    parser.add_argument("--trade-time", type=str, default=None, help="交易时间 YYYY-MM-DD HH:MM:SS")
    parser.add_argument("--ledger-path", type=str, default=None, help="交易账本路径 (默认 state/trades.json)")
    args = parser.parse_args()

    if args.mode == "pre_market":
        import sys as _sys
        _sys.argv = ["run_premarket.py"]
        if args.date:
            _sys.argv.append("--date")
            _sys.argv.append(args.date)
        if args.interactive:
            _sys.argv.append("--interactive")
        if args.force:
            _sys.argv.append("--force")
        if args.output_suffix:
            _sys.argv.append("--output-suffix")
            _sys.argv.append(args.output_suffix)
        if args.news_cutoff:
            _sys.argv.append("--news-cutoff")
            _sys.argv.append(args.news_cutoff)
        from hot_stock_agent.scripts.run_premarket import main as premarket_main
        premarket_main()

    elif args.mode == "opening":
        import sys as _sys
        _sys.argv = ["run_opening_check.py"]
        if args.date:
            _sys.argv.append("--date")
            _sys.argv.append(args.date)
        from hot_stock_agent.scripts.run_opening_check import main as opening_main
        opening_main()

    elif args.mode == "intraday":
        if not args.time:
            print("错误: intraday 模式需要 --time 参数 (如 --time 1000)")
            sys.exit(1)
        import sys as _sys
        _sys.argv = ["run_intraday_check.py", "--time", args.time]
        if args.date:
            _sys.argv.append("--date")
            _sys.argv.append(args.date)
        from hot_stock_agent.scripts.run_intraday_check import main as intraday_main
        intraday_main()

    elif args.mode == "review":
        trade_date = args.date or datetime.now().strftime("%Y%m%d")
        _run_review(trade_date)

    elif args.mode == "buy":
        _run_buy(args, parser)

    elif args.mode == "sell":
        _run_sell(args, parser)

    elif args.mode == "positions":
        _run_positions(args)

    print(f"[main] {args.mode} 模式完成")


def _run_buy(args, parser):
    """登记用户真实买入。"""
    _require_args(parser, args, ["code", "name", "price", "quantity"])
    from hot_stock_agent.trading.ledger import record_buy

    trade_time = args.trade_time or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    trade = record_buy(
        _ledger_path(args),
        ts_code=args.code,
        name=args.name,
        price=args.price,
        quantity=args.quantity,
        buy_time=trade_time,
        reason=args.reason,
    )
    print(
        "[trade] 买入已登记: "
        f"{trade['trade_id']} {trade['ts_code']} {trade['name']} "
        f"价格 {trade['buy_price']:.2f} 数量 {trade['quantity']}"
    )


def _run_sell(args, parser):
    """登记用户真实卖出。"""
    _require_args(parser, args, ["trade_id", "price", "quantity"])
    from hot_stock_agent.trading.ledger import record_sell

    trade_time = args.trade_time or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    trade = record_sell(
        _ledger_path(args),
        trade_id=args.trade_id,
        price=args.price,
        quantity=args.quantity,
        sell_time=trade_time,
        reason=args.reason,
    )
    last_sell = trade["sells"][-1]
    print(
        "[trade] 卖出已登记: "
        f"{trade['trade_id']} {trade['ts_code']} {trade['name']} "
        f"价格 {last_sell['price']:.2f} 数量 {last_sell['quantity']} "
        f"收益率 {last_sell['return_pct']:+.2f}%"
    )


def _run_positions(args=None):
    """打印当前未平仓持仓。"""
    from hot_stock_agent.config import settings
    from hot_stock_agent.trading.ledger import load_ledger

    ledger = load_ledger(_ledger_path(args) if args else settings.LEDGER_FILE)
    open_trades = [
        trade for trade in ledger.get("trades", [])
        if trade.get("status") == "open" and int(trade.get("remaining_quantity", 0)) > 0
    ]
    if not open_trades:
        print("[trade] 当前持仓: 暂无")
        return

    print("[trade] 当前持仓")
    print("trade_id | 代码 | 名称 | 成本 | 剩余数量 | 买入时间")
    for trade in open_trades:
        print(
            f"{trade['trade_id']} | {trade['ts_code']} | {trade['name']} | "
            f"{float(trade['buy_price']):.2f} | {trade['remaining_quantity']} | {trade['buy_time']}"
        )


def _require_args(parser, args, names):
    missing = [name for name in names if getattr(args, name) is None]
    if missing:
        parser.error("缺少参数: " + ", ".join(f"--{name.replace('_', '-')}" for name in missing))


def _ledger_path(args) -> Path:
    if args.ledger_path:
        return Path(args.ledger_path)
    from hot_stock_agent.config import settings
    return settings.LEDGER_FILE


def calculate_review_metrics(predictions: list, pct_map: dict, hot_overlap: int = 0) -> dict:
    """Calculate deterministic V3 review metrics from predictions and pct changes."""
    top10 = predictions[:10]
    top5 = predictions[:5]

    def _positive_rate(items):
        if not items:
            return 0.0
        positives = 0
        counted = 0
        for p in items:
            pct = pct_map.get(p["ts_code"])
            if pct is None:
                continue
            counted += 1
            if pct > 0:
                positives += 1
        return round(positives / counted, 3) if counted else 0.0

    values = [float(pct_map[p["ts_code"]]) for p in top10 if p["ts_code"] in pct_map]
    avg_pct = round(sum(values) / len(values), 3) if values else 0.0
    drop_over_3 = sum(1 for v in values if v < -3)

    return {
        "top5_positive_rate": _positive_rate(top5),
        "top10_positive_rate": _positive_rate(top10),
        "top10_average_pct": avg_pct,
        "hot_overlap": hot_overlap,
        "hot_overlap_rate": round(hot_overlap / max(len(top10), 1), 3),
        "drop_over_3_count": drop_over_3,
    }


def build_real_trade_statistics_lines(ledger: dict) -> list:
    """渲染真实交易账本统计。"""
    from hot_stock_agent.trading.ledger import summarize_closed_trades

    summary = summarize_closed_trades(ledger)
    lines = [
        "## 真实交易统计",
        "",
        "> 只统计用户实际登记买入并实际登记卖出的闭合交易，不统计预测胜率。",
        "",
        f"- 累计闭合交易：{summary['total_closed_trades']} 笔",
        f"- 盈利/亏损：{summary['wins']} / {summary['losses']}",
        f"- 真实交易胜率：{summary['win_rate'] * 100:.1f}%",
        f"- 平均收益率：{summary['average_return_pct']:+.2f}%",
        f"- 最大盈利：{summary['max_gain_pct']:+.2f}%",
        f"- 最大亏损：{summary['max_loss_pct']:+.2f}%",
        f"- 累计已实现盈亏：{summary['cumulative_realized_pnl']:+.2f}",
    ]
    for limit in (5, 20, 60):
        recent = summarize_closed_trades(ledger, limit=limit)
        if recent["total_closed_trades"] > 0:
            lines.append(
                f"- 最近 {limit} 笔胜率：{recent['win_rate'] * 100:.1f}% "
                f"({recent['wins']}/{recent['total_closed_trades']})"
            )
    return lines


def build_trade_discipline_review_lines(ledger: dict) -> list:
    """渲染已闭合交易的纪律复盘。"""
    closed_trades = [
        trade for trade in ledger.get("trades", [])
        if trade.get("status") == "closed"
    ]
    lines = ["## 交易纪律复盘", ""]
    if not closed_trades:
        lines.append("- 暂无已闭合真实交易。")
        return lines

    for trade in closed_trades:
        return_pct = float(trade.get("return_pct", 0.0))
        reason_text = "；".join(
            str(sell.get("reason", ""))
            for sell in trade.get("sells", [])
            if sell.get("reason")
        )
        if return_pct <= -5.0 and _has_stop_loss_reason(reason_text):
            discipline = "执行止损"
        elif return_pct <= -5.0:
            discipline = "违反 -5% 纪律"
        elif _has_planned_sell_reason(reason_text):
            discipline = "按计划卖出"
        else:
            discipline = "未触发纪律问题"
        lines.append(
            f"- {trade.get('ts_code', '')} {trade.get('name', '')}: "
            f"{return_pct:+.2f}% / {discipline}"
        )
    return lines


def build_standard_timepoint_review_lines(report_dir: Path) -> list:
    """渲染已生成盘中快照的标准时间点链路。"""
    import glob
    import re
    from hot_stock_agent.reports.intraday_timepoints import get_timepoint_label

    snapshots = sorted(glob.glob(str(report_dir / "intraday_*.json")))
    lines = ["## 标准时间点链路", ""]
    if not snapshots:
        lines.append("- 暂无盘中快照。")
        return lines

    for snapshot in snapshots:
        time_m = re.search(r"intraday_(\d{4})", snapshot)
        if not time_m:
            continue
        time_text = time_m.group(1)
        lines.append(f"- {time_text[:2]}:{time_text[2:]}：{get_timepoint_label(time_text)}")
    return lines


def _has_stop_loss_reason(reason_text: str) -> bool:
    return any(keyword in reason_text for keyword in ("止损", "纪律", "风控"))


def _has_planned_sell_reason(reason_text: str) -> bool:
    return any(keyword in reason_text for keyword in ("止盈", "计划", "落袋", "卖出"))


def _run_review(trade_date: str):
    """盘后复盘：对比预测 vs 实际收盘"""
    import json
    from hot_stock_agent.config import settings
    from hot_stock_agent.utils import tushare_client as tc
    from hot_stock_agent.utils.state_manager import save_review, add_blacklist, update_cycle
    from hot_stock_agent.reports.generator import resolve_report_dir_for_date, resolve_report_input_path
    from hot_stock_agent.trading.ledger import load_ledger

    report_dir = resolve_report_dir_for_date(trade_date, reports_dir=settings.REPORTS_DIR, require_input=True)
    ledger = load_ledger(settings.LEDGER_FILE)
    report_input = resolve_report_input_path(report_dir)
    if not report_input.exists():
        print(f"[review] 未找到预测文件: {report_input}")
        return

    with open(report_input, "r", encoding="utf-8") as f:
        data = json.load(f)

    predictions = data.get("predictions", [])[:10]
    top10_codes = [p["ts_code"] for p in predictions]

    daily_df = tc.get_daily(trade_date, top10_codes)
    daily_map = {}
    if daily_df is not None and not daily_df.empty:
        daily_map = daily_df.set_index("ts_code")["pct_chg"].to_dict()
    else:
        # tushare daily 可能尚未更新，用腾讯财经实时价兜底
        from hot_stock_agent.utils.tencent_client import get_quotes
        tx_df = get_quotes(top10_codes)
        if tx_df is not None and not tx_df.empty:
            daily_map = tx_df.set_index("ts_code")["pct_chg"].to_dict()
            print("[review] 使用腾讯财经实时价")

    confirmed, falsified, uncertain = [], [], []

    for p in predictions:
        code = p["ts_code"]
        actual_pct = daily_map.get(code)
        if actual_pct is None:
            uncertain.append({"ts_code": code, "name": p.get("name", ""), "reason": "无收盘数据"})
        elif actual_pct > 0:
            confirmed.append({"ts_code": code, "name": p.get("name", ""),
                            "actual_pct": round(float(actual_pct), 2), "match": True})
        else:
            falsified.append({"ts_code": code, "name": p.get("name", ""),
                            "actual_pct": round(float(actual_pct), 2), "fail_reason": "收盘下跌"})
            add_blacklist(code, p.get("name", ""), "收盘下跌")

    win_rate = len(confirmed) / max(len(predictions), 1)
    metrics = calculate_review_metrics(predictions, daily_map, hot_overlap=0)
    save_review(trade_date, confirmed, falsified, uncertain, win_rate, metrics)

    limit_all = tc.get_limit_list_d_all(trade_date)
    limit_up_count, blow_rate, max_ladder = 0, 0.0, 0
    if limit_all is not None and not limit_all.empty:
        limit_up_count = int((limit_all["limit"] == "U").sum()) if "limit" in limit_all.columns else 0
        total = len(limit_all)
        blow_count = total - limit_up_count if total > 0 else 0
        blow_rate = blow_count / total if total > 0 else 0
        if "limit_times" in limit_all.columns:
            max_ladder = int(limit_all["limit_times"].max()) if not limit_all.empty else 0

    update_cycle(limit_up_count, blow_rate, win_rate, max_ladder)

    print(f"[review] 复盘完成 — 确认: {len(confirmed)}, 证伪: {len(falsified)}, 胜率: {win_rate:.0%}")

    lines = [
        f"# 复盘报告 {trade_date}",
        f"**预测复盘胜率**: {win_rate:.0%} ({len(confirmed)}/{len(predictions)})",
        "",
        *build_real_trade_statistics_lines(ledger),
        "",
        *build_trade_discipline_review_lines(ledger),
        "",
        "## 预测确认",
    ]
    for c in confirmed:
        lines.append(f"- {c['ts_code']} {c['name']} 实际涨幅 {c['actual_pct']:+.1f}%")
    lines.extend(["", "## 预测证伪"])
    for f_item in falsified:
        lines.append(f"- {f_item['ts_code']} {f_item['name']} 实际涨幅 {f_item['actual_pct']:+.1f}%")
    if uncertain:
        lines.extend(["", "## 预测不确定"])
        for u in uncertain:
            lines.append(f"- {u['ts_code']} {u['name']}: {u['reason']}")

    with open(report_dir / "review.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[review] review.md → {report_dir / 'review.md'}")

    # ── 生成每日综合报告 ──
    _generate_daily_report(report_dir, trade_date, predictions, confirmed, falsified, win_rate, ledger)

    print(f"[review] daily_report.md → {report_dir / 'daily_report.md'}")


def _generate_daily_report(report_dir, trade_date, predictions, confirmed, falsified, win_rate, ledger=None):
    """汇总盘前预测 + 盘中快照 + 复盘 → daily_report.md"""
    import json, glob

    lines = [
        f"# 每日综合报告 — {trade_date}",
        "",
        "## 1. 盘前预测 Top 10",
        "",
        "| # | 代码 | 名称 | 总分 | 核心理由 | 风险 |",
        "|---|------|------|------|---------|------|",
    ]
    for p in predictions[:10]:
        name = p.get("name", "")
        reason = p.get("reason_short", "")
        risk = ", ".join(p.get("risk_flags", [])) or "低"
        lines.append(
            f"| {p['rank']} | {p['ts_code']} | {name} | {p['total_score']} | {reason} | {risk} |"
        )
    lines.append("")

    # 盘中快照
    snapshots = sorted(glob.glob(str(report_dir / "intraday_*.json")))
    if snapshots:
        lines.extend(["## 2. 盘中快照", ""])
        lines.extend(build_standard_timepoint_review_lines(report_dir))
        lines.append("")
        for s in snapshots:
            import re
            time_m = re.search(r'intraday_(\d{4})', s)
            time_label = time_m.group(1) if time_m else ""
            with open(s, "r", encoding="utf-8") as f:
                snap = json.load(f)
            idx = snap.get("indices", {})
            sh_pct = idx.get("000001.SH", {}).get("pct_chg", 0)
            cy_pct = idx.get("399006.SZ", {}).get("pct_chg", 0)

            lines.append(f"### {time_label[:2]}:{time_label[2:]} — 上证 {sh_pct:+.2f}% 创业板 {cy_pct:+.2f}%")
            lines.append("")
            lines.append("| # | 代码 | 名称 | 现价 | 涨跌幅 |")
            lines.append("|---|------|------|------|--------|")
            for st in snap.get("stocks", [])[:10]:
                lines.append(
                    f"| - | {st['ts_code']} | {st.get('name','')} | {st['close']:.2f} | {st.get('pct_chg',0):+.2f}% |"
                )
            lines.append("")

    # 复盘
    lines.extend([
        "## 3. 复盘结果",
        "",
        f"**预测复盘胜率**: {win_rate:.0%} ({len(confirmed)}/{len(predictions)})",
        "",
    ])
    if ledger is not None:
        lines.extend(build_real_trade_statistics_lines(ledger))
        lines.extend(["", *build_trade_discipline_review_lines(ledger), ""])
    lines.extend([
        "",
        "### 确认（上涨）",
    ])
    for c in confirmed:
        lines.append(f"- {c['ts_code']} {c['name']} 实际涨幅 {c['actual_pct']:+.1f}%")
    lines.extend(["", "### 证伪（下跌）"])
    for f_item in falsified:
        lines.append(f"- {f_item['ts_code']} {f_item['name']} 实际涨幅 {f_item['actual_pct']:+.1f}%")

    with open(report_dir / "daily_report.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
