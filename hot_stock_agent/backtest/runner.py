"""Backtest runner — iterate historical trade dates, generate signals, simulate trades."""
from __future__ import annotations

from hot_stock_agent.backtest.signal_snapshot import generate_signal
from hot_stock_agent.backtest.buy_zone import compute_buy_zone
from hot_stock_agent.backtest.simulator import check_trigger, simulate_sell


def run_backtest(dates: list[str], mode: str = "pre_market") -> dict:
    signals = []
    evaluations = []
    trades = []
    failed = []
    for d in dates:
        try:
            sig = generate_signal(d, mode=mode)
            signals.append(sig)
            evals = _evaluate_predictions(sig)
            evaluations.extend(evals)
            day_trades = _simulate_signal_day(sig)
            trades.extend(day_trades)
        except Exception as e:
            failed.append({"trade_date": d, "reason": str(e)[:200]})

    return {
        "signal_days_count": len(signals),
        "failed_days_count": len(failed),
        "failed_days_detail": failed,
        "signals": signals,
        "prediction_evaluations": evaluations,
        "trades": trades,
    }


def _evaluate_predictions(signal: dict) -> list[dict]:
    top_stocks = (signal.get("top3") or []) + (signal.get("top10") or [])
    evals = []
    td = signal["trade_date"]
    for s in top_stocks:
        code = s.get("ts_code", "")
        ohlc = _get_trade_ohlc(code, td)
        eval_close = ohlc.get("eval_close", 0) if ohlc else 0
        prev_close = ohlc.get("prev_close", 0) if ohlc else 0
        ret = round((eval_close - prev_close) / max(prev_close, 0.01) * 100, 2) if prev_close else 0
        evals.append({
            "trade_date": td, "ts_code": code, "name": s.get("name", ""),
            "rank": s.get("rank", 0), "prev_close": prev_close, "eval_close": eval_close,
            "return_pct": ret, "hit": ret > 0,
            "evaluation_basis": "same_day_close_vs_prev_close",
        })
    return evals


def _simulate_signal_day(signal: dict) -> list[dict]:
    top3 = signal.get("top3") or []
    trades = []
    td = signal["trade_date"]
    for s in top3:
        code = s.get("ts_code", "")
        ohlc = _get_trade_ohlc(code, td)
        if not ohlc:
            continue
        prev_close = ohlc.get("prev_close", 0)
        day_open = ohlc.get("day_open", day_open_fallback(prev_close))
        day_high = ohlc.get("day_high", 0)
        day_low = ohlc.get("day_low", 0)
        t1_open = ohlc.get("t1_open", 0)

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
    try:
        from hot_stock_agent.utils.local_data_store import load_frame, technical_daily_basic_path
        path = technical_daily_basic_path(trade_date)
        df = load_frame(path, ttl_days=None, allow_stale=True)
        if df is None or df.empty:
            return None
        row = df[df["ts_code"] == code]
        if row.empty:
            return None
        r = row.iloc[0]
        return {
            "prev_close": _safe_float(r.get("pre_close")),
            "day_open": _safe_float(r.get("open")),
            "day_high": _safe_float(r.get("high")),
            "day_low": _safe_float(r.get("low")),
            "eval_close": _safe_float(r.get("close")),
            "t1_open": _safe_float(r.get("open")),  # same-day open as fallback
        }
    except Exception:
        return None


def day_open_fallback(prev_close: float) -> float:
    return prev_close * 1.0


def _safe_float(v) -> float:
    try:
        return float(v) if v is not None else 0.0
    except (ValueError, TypeError):
        return 0.0
