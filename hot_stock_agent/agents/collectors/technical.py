"""Technical: baostock OHLCV(primary) + 腾讯财经估值(supplement).

stk_factor_pro 已废弃 — 日限额10次无法覆盖 300+只, baostock替代。
daily_basic 降级为 backup — 腾讯财经更快(0.3s vs 0.8s), 零鉴权无限流。
"""
import pandas as pd
from ...utils.baostock_client import get_kline_batch
from ...utils.indicators import calc_all_indicators
from ...utils.local_data_store import (
    load_frame,
    technical_daily_basic_path,
    technical_daily_path,
    technical_factor_path,
    _write_frame,
)


def _validate_tencent_value(v):
    if v is None or v == "" or v == "--":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _cache_key_for(kind: str, trade_date: str, candidate_pool: list, lookback: int, source: str) -> str:
    import hashlib
    pool_hash = hashlib.md5(",".join(sorted(candidate_pool)).encode()).hexdigest()[:8]
    return f"technical_{kind}/{trade_date}_{pool_hash}_lb{lookback}_{source}.json"


def _kline_end_date(trade_date: str, mode: str = "pre_market") -> str:
    if mode in ("pre_market", "post_market_replay"):
        from hot_stock_agent.utils.date_utils import get_prev_trade_date
        return get_prev_trade_date(trade_date)
    return trade_date


def _should_update_factor_pro(mode: str) -> bool:
    return mode not in ("intraday", "opening", "auction")


def collect(candidate_pool: list, trade_date: str, mode: str = "pre_market") -> dict:
    result = {"factor_pro": None, "daily_basic": None, "daily": None}

    if _technical_snapshot_local_first(trade_date):
        local_result = {
            "factor_pro": _load_technical_frame("factor_pro", trade_date, candidate_pool),
            "daily_basic": _load_technical_frame("daily_basic", trade_date, candidate_pool),
            "daily": _load_technical_frame("daily", trade_date, candidate_pool),
        }
        if local_result["factor_pro"] is not None and local_result["daily_basic"] is not None:
            print("[technical] local snapshot hit, skip remote technical collectors")
            if local_result["daily"] is None:
                local_result["daily"] = _ths_market_fallback(candidate_pool)
            return local_result

    # ── V3.17: SkillHub market adapter first (fast, cached) ──
    result["daily"] = _ths_market_fallback(candidate_pool)

    # ── V3.17.2: Primary: tushare batch daily for historical OHLCV ──
    kline_date = _kline_end_date(trade_date, mode)
    bs_used = False
    try:
        from ...utils.tushare_client import get_daily
        daily_df = get_daily(kline_date, candidate_pool)
        if daily_df is not None and not daily_df.empty:
            indicator_rows = []
            for code in candidate_pool:
                stock_bars = daily_df[daily_df["ts_code"] == code].sort_values("trade_date")
                if len(stock_bars) >= 30:
                    ind = calc_all_indicators(stock_bars)
                    ind["ts_code"] = code
                    indicator_rows.append(ind)
                else:
                    # partial missing: mark for baostock fallback
                    pass

            if indicator_rows:
                ind_df = pd.DataFrame(indicator_rows)
                result["factor_pro"] = ind_df
                _save_technical_frame("factor_pro", trade_date, ind_df)
                print(f"[technical] tushare: {len(ind_df)} stocks with indicators")

            # Partial missing: fallback individual codes to baostock
            covered = {r["ts_code"] for r in indicator_rows} if indicator_rows else set()
            missing_codes = [c for c in candidate_pool if c not in covered]
            if missing_codes:
                print(f"[technical] tushare partial: {len(missing_codes)} codes missing, baostock fallback")
                bs_result = _baostock_fallback(missing_codes, trade_date)
                if bs_result is not None and result["factor_pro"] is not None:
                    result["factor_pro"] = pd.concat([result["factor_pro"], bs_result], ignore_index=True)
                elif bs_result is not None:
                    result["factor_pro"] = bs_result
    except Exception as e:
        print(f"[technical] tushare failed: {e}")
    if result['factor_pro'] is None:
        result['factor_pro'] = _load_technical_frame("factor_pro", trade_date, candidate_pool)

    # ── Still missing? Full baostock fallback ──
    if result["factor_pro"] is None:
        bs_used = True
        result["factor_pro"] = _baostock_fallback(candidate_pool, trade_date)

    # ── V3.17.2: mootdx real-time OHLCV snapshot for daily ──
    if result.get("daily") is None:
        try:
            from ...adapters.mootdx_adapter import MootdxAdapter
            mootdx_df = MootdxAdapter().fetch_bars(candidate_pool[:50])
            if mootdx_df is not None and not mootdx_df.empty:
                result["daily"] = mootdx_df
                print(f"[technical] mootdx: {len(mootdx_df)} stocks (实时快照)")
        except Exception as e:
            print(f"[technical] mootdx failed: {e}")

    # ── Supplement: 腾讯财经 real-time valuation ──
    try:
        from ...utils.tencent_client import get_quotes
        tx_df = get_quotes(candidate_pool)
        if tx_df is not None and not tx_df.empty:
            # V3.17.2: validate fields before merging
            for col in ["turnover_rate", "volume_ratio", "pe_ttm", "pb"]:
                if col in tx_df.columns:
                    tx_df[col] = tx_df[col].apply(_validate_tencent_value)
            # Merge validated 腾讯 valuations into factor_pro
            if result['factor_pro'] is not None:
                fp = result['factor_pro']
                for col in ['pe_ttm', 'pb', 'turnover_rate', 'volume_ratio', 'limit_up', 'limit_down', 'close']:
                    tx_col = {col: col, 'close': 'close'}.get(col, col)
                    if col in fp.columns and tx_col in tx_df.columns:
                        tx_map = tx_df.set_index('ts_code')[tx_col].dropna()
                        fp[col] = fp[col].fillna(fp['ts_code'].map(tx_map))
            result['daily_basic'] = tx_df
            _save_technical_frame("daily_basic", trade_date, tx_df)
            print(f"[technical] tencent: {len(tx_df)} stocks (PE/PB/市值)")
    except Exception as e:
        print(f"[technical] tencent failed: {e}")
    if result['daily_basic'] is None:
        result['daily_basic'] = _load_technical_frame("daily_basic", trade_date, candidate_pool)

    # ── Fallback: tushare daily for price data (only if mootdx failed) ──
    if result.get("daily") is None:
        try:
            from ...utils import tushare_client as tc
            daily_df = tc.get_daily(trade_date, candidate_pool)
            if daily_df is not None and not daily_df.empty:
                result['daily'] = daily_df
                _save_technical_frame("daily", trade_date, daily_df)
                print(f"[technical] daily: {len(daily_df)} rows (tushare backup)")
        except Exception:
            pass
    if result['daily'] is None:
        result['daily'] = _load_technical_frame("daily", trade_date, candidate_pool)

    # ── V3.17: SkillHub fallback for daily ──
    return result


def _ths_market_fallback(candidate_pool: list):
    try:
        from ...adapters.ths_market_adapter import ThsMarketAdapter
        adapter = ThsMarketAdapter()
        data = adapter.fetch_market_batch(candidate_pool[:50])
        if isinstance(data, dict) and data.get("status") == "degraded":
            return None
        if isinstance(data, dict) and data:
            rows = []
            for code, snap in data.items():
                if isinstance(snap, dict):
                    rows.append({
                        "ts_code": code,
                        "open": snap.get("open"),
                        "high": snap.get("high"),
                        "low": snap.get("low"),
                        "close": snap.get("close"),
                        "pct_chg": snap.get("pct_change") or 0.0,
                        "turnover_rate": snap.get("turnover_rate"),
                        "volume_ratio": snap.get("volume_ratio"),
                    })
            if rows:
                print(f"[technical] ths_market fallback: {len(rows)} stocks")
                import pandas as pd
                return pd.DataFrame(rows)
    except Exception as e:
        print(f"[technical] ths_market fallback failed: {e}")
    return None


def _technical_path(kind: str, trade_date: str):
    if kind == "factor_pro":
        return technical_factor_path(trade_date)
    if kind == "daily_basic":
        return technical_daily_basic_path(trade_date)
    if kind == "daily":
        return technical_daily_path(trade_date)
    raise ValueError(f"unknown technical snapshot kind: {kind}")


def _technical_snapshot_local_first(trade_date: str) -> bool:
    from datetime import datetime

    today = datetime.now().strftime("%Y%m%d")
    if trade_date < today:
        return True
    if trade_date > today:
        return False
    return datetime.now().hour >= 16


def _baostock_fallback(candidate_pool: list, trade_date: str):
    try:
        bs_df = get_kline_batch(candidate_pool, trade_date, lookback_days=60)
        if bs_df is not None and not bs_df.empty:
            indicator_rows = []
            for _, row in bs_df.iterrows():
                ohlcv = row.get("_ohlcv_df") if isinstance(row, dict) else getattr(row, "_ohlcv_df", None)
                # Support both DataFrame row and dict
                if ohlcv is None and hasattr(row, "__getitem__"):
                    ohlcv = row["_ohlcv_df"]
                if ohlcv is not None and len(ohlcv) > 0:
                    ind = calc_all_indicators(ohlcv)
                    ind["ts_code"] = row.get("ts_code") if isinstance(row, dict) else getattr(row, "ts_code", "")
                    indicator_rows.append(ind)
            if indicator_rows:
                ind_df = pd.DataFrame(indicator_rows)
                if "ts_code" in bs_df.columns and "turnover_rate" in bs_df.columns:
                    bs_flat = bs_df[["ts_code", "turnover_rate", "pe_ttm", "pb"]].copy()
                    ind_df = ind_df.merge(bs_flat, on="ts_code", how="left")
                print(f"[technical] baostock fallback: {len(ind_df)} stocks")
                return ind_df
    except Exception as e:
        print(f"[technical] baostock fallback failed: {e}")
    return None


def _save_technical_frame(kind: str, trade_date: str, df: pd.DataFrame):
    if df is None or df.empty:
        return
    clean = df.drop(columns=["_ohlcv_df"], errors="ignore")
    _write_frame(
        _technical_path(kind, trade_date),
        clean,
        {"dataset": f"technical_{kind}", "trade_date": trade_date, "source": "collector"},
    )


def _load_technical_frame(kind: str, trade_date: str, candidate_pool: list) -> pd.DataFrame | None:
    df = load_frame(_technical_path(kind, trade_date), ttl_days=None, allow_stale=True)
    if df is None or df.empty:
        return None
    if "ts_code" in df.columns:
        df = df[df["ts_code"].isin(candidate_pool)]
    if df.empty:
        return None
    print(f"[technical] {kind}: {len(df)} rows from local snapshot")
    return df
