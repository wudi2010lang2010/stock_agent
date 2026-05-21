"""Backtest runner — iterate historical trade dates, generate signals, simulate trades."""
from __future__ import annotations

from hot_stock_agent.backtest.signal_snapshot import generate_signal
from hot_stock_agent.backtest.buy_zone import compute_buy_zone
from hot_stock_agent.backtest.simulator import check_trigger, simulate_sell


def run_backtest(dates: list[str], mode: str = "pre_market") -> dict:
    signals = []
    evaluations = []
    trades = []
    daily_returns = []
    failed = []
    for d in dates:
        try:
            sig = generate_signal(d, mode=mode)
            signals.append(sig)
            evals = _evaluate_predictions(sig)
            evaluations.extend(evals)
            day_trades = _simulate_signal_day(sig)
            trades.extend(day_trades)
            daily_returns.append({"trade_date": d, "daily_return": _day_return(day_trades)})
        except Exception as e:
            failed.append({"trade_date": d, "reason": str(e)[:200]})
            daily_returns.append({"trade_date": d, "daily_return": 0.0, "failed": True})

    return {
        "signal_days_count": len(signals),
        "failed_days_count": len(failed),
        "failed_days_detail": failed,
        "signals": signals,
        "prediction_evaluations": evaluations,
        "trades": trades,
        "daily_returns": daily_returns,
    }


def _day_return(trades: list[dict]) -> float:
    if not trades:
        return 0.0
    return round(sum(t.get("return_pct", 0) for t in trades) / len(trades), 2)


def _evaluate_predictions(signal: dict) -> list[dict]:
    top3 = signal.get("top3") or []
    top10 = signal.get("top10") or []
    seen = set(s.get("ts_code", "") for s in top3)
    others = [s for s in top10 if s.get("ts_code", "") not in seen]
    top_stocks = top3 + others  # no double-count
    evals = []
    td = signal["trade_date"]
    for s in top_stocks:
        code = s.get("ts_code", "")
        ohlc = _get_trade_ohlc(code, td)
        if not ohlc:
            evals.append({
                "trade_date": td, "ts_code": code, "name": s.get("name", ""),
                "rank": s.get("rank", 0), "return_pct": 0, "hit": False,
                "_missing_ohlc": True,
            })
            continue
        eval_close = ohlc.get("eval_close", 0)
        prev_close = ohlc.get("prev_close", 0)
        ret = round((eval_close - prev_close) / max(prev_close, 0.01) * 100, 2) if prev_close else 0
        evals.append({
            "trade_date": td, "ts_code": code, "name": s.get("name", ""),
            "rank": s.get("rank", 0), "prev_close": prev_close, "eval_close": eval_close,
            "return_pct": ret, "hit": ret > 0,
            "_missing_ohlc": False,
            "evaluation_basis": "same_day_close_vs_prev_close",
        })
    return evals


def _simulate_signal_day(signal: dict) -> list[dict]:
    top3 = signal.get("top3") or []
    trades = []
    td = signal["trade_date"]
    t1 = _get_t1_date(td)
    for s in top3:
        code = s.get("ts_code", "")
        ohlc = _get_trade_ohlc(code, td)
        ohlc_t1 = _get_trade_ohlc(code, t1)
        if not ohlc:
            continue
        prev_close = ohlc.get("prev_close", 0)
        day_open = ohlc.get("day_open", 0)
        day_high = ohlc.get("day_high", 0)
        day_low = ohlc.get("day_low", 0)
        t1_open = ohlc_t1.get("day_open", 0) if ohlc_t1 else 0
        if not t1_open:
            trades.append({
                "trade_date": td, "ts_code": code, "name": s.get("name", ""),
                "rank": s.get("rank", 0), "triggered": False, "trigger_method": "missing_ohlc",
                "_missing_t1": True,
            })
            continue

        zone = compute_buy_zone("pullback", prev_close=prev_close, prev_high=day_high)
        triggered, method, conf = check_trigger(
            buy_zone_lower=zone["buy_zone_lower"], buy_zone_upper=zone["buy_zone_upper"],
            day_low=day_low, day_high=day_high, day_open=day_open,
            prev_close=prev_close, limit_up_price=None,
        )
        if not triggered:
            continue

        sell = simulate_sell(buy_price=zone["buy_zone_upper"], t1_open=t1_open, t1_high=0)
        trades.append({
            "trade_date": td, "ts_code": code, "name": s.get("name", ""),
            "rank": s.get("rank", 0),
            "triggered": True, "trigger_method": method, "trigger_confidence": conf,
            "buy_price": zone["buy_zone_upper"],
            "sell_price": sell["sell_price"], "return_pct": sell["return_pct"],
        })
    return trades


def _get_trade_ohlc(code: str, trade_date: str) -> dict | None:
    """Merge OHLC from all local snapshots. Returns None if key fields missing."""
    from hot_stock_agent.utils.local_data_store import load_frame, \
        technical_daily_basic_path, technical_daily_path, technical_factor_path

    merged = {"prev_close": 0.0, "day_open": 0.0, "day_high": 0.0,
              "day_low": 0.0, "eval_close": 0.0, "t1_open": 0.0}
    keys_needed = {"prev_close", "day_open", "day_high", "day_low", "eval_close"}
    field_map = {
        "pre_close": "prev_close", "prev_close": "prev_close",
        "open": "day_open", "high": "day_high", "low": "day_low",
        "close": "eval_close", "t1_open": "t1_open",
    }

    for path_fn in [technical_daily_path, technical_daily_basic_path, technical_factor_path]:
        try:
            path = path_fn(trade_date)
            df = load_frame(path, ttl_days=None, allow_stale=True)
            if df is None or df.empty:
                continue
            row = df[df["ts_code"] == code]
            if row.empty:
                continue
            r = row.iloc[0]
            for src, dest in field_map.items():
                val = _safe_float(r.get(src))
                if val and val != 0.0:
                    if merged.get(dest, 0.0) == 0.0:
                        merged[dest] = val
        except Exception:
            continue

    # require all OHLC fields to be non-zero
    for k in keys_needed:
        if merged.get(k, 0.0) == 0.0:
            return None
    return merged


def _get_t1_date(trade_date: str) -> str:
    """Get the next trading day (Mon-Fri only)."""
    from datetime import datetime, timedelta
    dt = datetime.strptime(trade_date, "%Y%m%d")
    for _ in range(7):
        dt = dt + timedelta(days=1)
        if dt.weekday() < 5:
            return dt.strftime("%Y%m%d")
    return (datetime.strptime(trade_date, "%Y%m%d") + timedelta(days=1)).strftime("%Y%m%d")


def _safe_float(v) -> float:
    try:
        return float(v) if v is not None else 0.0
    except (ValueError, TypeError):
        return 0.0
