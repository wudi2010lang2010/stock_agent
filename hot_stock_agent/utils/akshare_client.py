"""akshare data client — low-frequency backup for rate-limited tushare APIs.
Only used when tushare returns None (rate limited). Single calls with 2s gap."""
import time
import pandas as pd
import akshare as ak

_last_call = 0.0
GAP = 2.0  # 2s between calls to avoid disconnect


def _wait():
    global _last_call
    now = time.time()
    gap = GAP - (now - _last_call)
    if gap > 0:
        time.sleep(gap)
    _last_call = time.time()


def get_lhb_detail(date: str = None) -> pd.DataFrame:
    """龙虎榜明细 — backup for tushare limit_list_d (1次/日).
    date format: '20260508' → '2026-05-08' or None for latest."""
    _wait()
    try:
        if date:
            date_str = f"{date[:4]}-{date[4:6]}-{date[6:8]}"
        else:
            date_str = None
        df = ak.stock_lhb_detail_em(date=date_str) if date_str else ak.stock_lhb_detail_em()
        _last_call = time.time()
        if df is not None and not df.empty:
            # Map to tushare-compatible format
            df = df.rename(columns={'代码': 'ts_code', '名称': 'name'}) if '代码' in df.columns else df
            print(f'[akshare] lhb_detail: {len(df)} rows')
        return df
    except Exception as e:
        _last_call = time.time()
        print(f'[akshare] lhb_detail failed: {str(e)[:80]}')
        return None


def get_north_flow(date: str = None) -> pd.DataFrame:
    """北向资金历史 — backup for tushare hsgt_top10.
    Returns沪股通 + 深股通 combined."""
    _wait()
    results = []
    try:
        for market in ['沪股通', '深股通']:
            try:
                df = ak.stock_hsgt_hist_em(symbol=market)
                if df is not None and not df.empty:
                    df['market'] = market
                    results.append(df)
                time.sleep(1)
            except Exception:
                pass
        _last_call = time.time()
        if results:
            combined = pd.concat(results, ignore_index=True)
            print(f'[akshare] north_flow: {len(combined)} rows')
            return combined
        return None
    except Exception as e:
        _last_call = time.time()
        print(f'[akshare] north_flow failed: {str(e)[:80]}')
        return None


def get_stock_fund_flow(ts_code: str) -> pd.DataFrame:
    """个股资金流向 — backup for tushare moneyflow_dc.
    ts_code format: '000858.SZ' → market='sz', stock='000858'"""
    _wait()
    try:
        if '.' in ts_code:
            code, market = ts_code.split('.')
            market = market.lower()
        else:
            return None
        df = ak.stock_individual_fund_flow(stock=code, market=market)
        _last_call = time.time()
        if df is not None and not df.empty:
            df['ts_code'] = ts_code
            print(f'[akshare] fund_flow {ts_code}: {len(df)} rows')
        return df
    except Exception as e:
        _last_call = time.time()
        print(f'[akshare] fund_flow {ts_code} failed: {str(e)[:80]}')
        return None
