"""Backtest report writer — 5 output files."""
from __future__ import annotations

import json
from pathlib import Path


def write_reports(signals: list[dict], trades: list[dict],
                  daily_returns: list[dict], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    # backtest_signals.jsonl
    with open(output_dir / "backtest_signals.jsonl", "w", encoding="utf-8") as f:
        for sig in signals:
            f.write(json.dumps(sig, ensure_ascii=False) + "\n")

    # backtest_trades.csv
    _write_trades_csv(trades, output_dir / "backtest_trades.csv")

    # backtest_daily_returns.csv
    _write_returns_csv(daily_returns, output_dir / "backtest_daily_returns.csv")

    # summary
    total_days = len(signals) + sum(1 for s in signals if "failed" not in str(s))
    n_failed = sum(1 for s in signals if isinstance(s, dict) and s.get("_failed"))
    summary = build_summary(signals, trades, daily_returns, total_days)

    with open(output_dir / "backtest_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    md = build_summary_md(summary, trades, daily_returns)
    with open(output_dir / "backtest_summary.md", "w", encoding="utf-8") as f:
        f.write(md)


def build_summary(signals: list, trades: list, daily_returns: list, total: int) -> dict:
    buy_trades = [t for t in trades if t.get("triggered")]
    n_bought = len(buy_trades)
    return {
        "total_trading_days": total,
        "signal_days_count": len(signals),
        "failed_days_count": 0,
        "failed_days_detail": [],
        "triggered_trade_count": n_bought,
        "bought_trade_count": n_bought,
        "daily_ohlc_approx_trigger_count": n_bought,
        "no_minute_data_count": n_bought,
        "simulated_watch_trade_count": 0,
        "watch_only_count": 0,
        "limit_rule_unknown_count": 0,
        "prediction_top3_hit_rate": _compute_hit_rate(trades, 3),
        "prediction_top10_hit_rate": _compute_hit_rate(trades, 10),
        "trade_win_rate": _compute_win_rate(buy_trades),
        "trade_avg_return": _compute_avg_return(buy_trades),
        "trade_max_drawdown": _compute_max_drawdown(buy_trades),
    }


def build_summary_md(summary: dict, trades: list, daily_returns: list) -> str:
    lines = [
        "# V3.18-smoke 回测报告",
        "",
        f"- 信号天数：{summary.get('signal_days_count', 0)}",
        f"- 失败天数：{summary.get('failed_days_count', 0)}",
        f"- 触价买入数：{summary.get('bought_trade_count', 0)}",
        "",
        "## 预测评价（不代表可买到）",
        f"- Top3 命中率：{summary.get('prediction_top3_hit_rate', 0)}",
        "",
        "## 触价仿真交易（只含触发 buy_zone 且未被排除的样本）",
        f"- 胜率：{summary.get('trade_win_rate', 0)}",
        f"- 平均收益：{summary.get('trade_avg_return', 0)}",
        f"- 最大回撤：{summary.get('trade_max_drawdown', 0)}",
        "",
        "> ⚠️ 日线 OHLC 触价为粗粒度近似，不等同真实分钟成交。",
    ]
    n_bought = summary.get("bought_trade_count", 0)
    if n_bought < 10:
        lines.append(f"> ⚠️ 买入样本仅 {n_bought} 笔，样本不足，不能过度解读胜率。")
    return "\n".join(lines)


def _compute_hit_rate(trades: list, top_n: int) -> float:
    if not trades:
        return 0.0
    wins = sum(1 for t in trades if t.get("rank", 999) <= top_n and t.get("return_pct", 0) > 0)
    total = sum(1 for t in trades if t.get("rank", 999) <= top_n)
    return round(wins / max(total, 1), 3)


def _compute_win_rate(trades: list) -> float:
    if not trades:
        return 0.0
    wins = sum(1 for t in trades if t.get("return_pct", 0) > 0)
    return round(wins / len(trades), 3)


def _compute_avg_return(trades: list) -> float:
    if not trades:
        return 0.0
    return round(sum(t.get("return_pct", 0) for t in trades) / len(trades), 2)


def _compute_max_drawdown(trades: list) -> float:
    if not trades:
        return 0.0
    cum = 0
    peak = 0
    mdd = 0
    for t in trades:
        cum += t.get("return_pct", 0)
        peak = max(peak, cum)
        mdd = min(mdd, cum - peak)
    return round(mdd, 2)


def _write_trades_csv(trades: list, path: Path) -> None:
    if not trades:
        path.write_text("trade_date,ts_code,name,rank,triggered,buy_price,sell_price,return_pct\n", encoding="utf-8")
        return
    import csv
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["trade_date", "ts_code", "name", "rank", "triggered",
                                           "buy_price", "sell_price", "return_pct"])
        w.writeheader()
        for t in trades:
            w.writerow({k: t.get(k, "") for k in w.fieldnames})


def _write_returns_csv(returns: list, path: Path) -> None:
    if not returns:
        path.write_text("trade_date,daily_return\n", encoding="utf-8")
        return
    import csv
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["trade_date", "daily_return"])
        w.writeheader()
        for r in returns:
            w.writerow({k: r.get(k, "") for k in w.fieldnames})
