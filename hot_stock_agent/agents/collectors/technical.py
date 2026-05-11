"""Technical indicator collection: baostock OHLCV → local indicator calculation.

⚠ tushare stk_factor_pro 已废弃（日限额10次，候选池300+只不可行）。
  如有技术维度改造需求，请优化 baostock/indicators.py，不要恢复 stk_factor_pro。
  详见 utils/tushare_client.py:get_stk_factor_pro 注释。
"""
import pandas as pd
from ...utils import tushare_client as tc
from ...utils.baostock_client import get_kline_batch
from ...utils.indicators import calc_all_indicators


def collect(candidate_pool: list, trade_date: str) -> dict:
    """Collect technical indicators.
    Uses baostock for OHLCV (unlimited calls) → local MACD/KDJ/RSI/MA/BOLL calculation.
    Falls back to tushare daily_basic for volume_ratio + pe_ttm if baostock fails."""
    result = {"factor_pro": None, "daily_basic": None, "daily": None}

    # ── Primary: baostock OHLCV + indicator calculation ──
    # 60 days is enough for MACD(12,26,9) / KDJ(9) / RSI(24) / BOLL(20) / MA(60)
    # MA(250) uses available data as approximation
    try:
        bs_df = get_kline_batch(candidate_pool, trade_date, lookback_days=60)
        if bs_df is not None and not bs_df.empty:
            # Calculate indicators from raw OHLCV
            indicator_rows = []
            for _, row in bs_df.iterrows():
                ohlcv = row['_ohlcv_df']
                if ohlcv is not None and len(ohlcv) > 0:
                    ind = calc_all_indicators(ohlcv)
                    ind['ts_code'] = row['ts_code']
                    indicator_rows.append(ind)

            if indicator_rows:
                # Build factor_pro dataframe in the same format as stk_factor_pro
                ind_df = pd.DataFrame(indicator_rows)
                # Merge with baostock's turnover/PE
                bs_flat = bs_df[['ts_code', 'turnover_rate', 'pe_ttm', 'pb']].copy()
                ind_df = ind_df.merge(bs_flat, on='ts_code', how='left')
                result['factor_pro'] = ind_df
                print(f"[technical] baostock: {len(ind_df)} stocks with indicators")
    except Exception as e:
        print(f"[technical] baostock failed: {e}, falling back to daily_basic only")

    # ── Secondary: tushare daily_basic for volume_ratio + turnover_rate ──
    try:
        db_df = tc.get_daily_basic_batch(trade_date, candidate_pool)
        if db_df is not None and not db_df.empty:
            result['daily_basic'] = db_df
            print(f"[technical] daily_basic: {len(db_df)} rows (backup)")
    except Exception:
        pass

    # ── tushare daily for price data ──
    try:
        daily_df = tc.get_daily(trade_date, candidate_pool)
        if daily_df is not None and not daily_df.empty:
            result['daily'] = daily_df
            print(f"[technical] daily: {len(daily_df)} rows")
    except Exception:
        pass

    return result
