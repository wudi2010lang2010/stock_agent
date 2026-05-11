"""akshare data client — low-frequency backup for rate-limited tushare APIs.
Only used when tushare returns None/empty. Single calls with 2s gap.
All output is transformed to tushare-compatible column names for seamless integration."""
import time
import pandas as pd
import akshare as ak

_last_call = 0.0
GAP = 2.0


def _wait():
    global _last_call
    now = time.time()
    gap = GAP - (now - _last_call)
    if gap > 0:
        time.sleep(gap)
    _last_call = time.time()


def get_lhb_detail(date: str = None) -> pd.DataFrame:
    """龙虎榜明细 → tushare limit_list_d format.
    Returns DataFrame with columns: ts_code, limit='U', limit_times=1, open_times=0.
    All stocks on the dragon-tiger list are treated as active (like limit_up)."""
    _wait()
    try:
        df = ak.stock_lhb_detail_em()
        _last_call = time.time()
        if df is None or df.empty:
            return None

        # Map columns: ak uses Chinese names
        col_map = {}
        for c in df.columns:
            if '代码' in c:
                col_map[c] = 'ts_code'
            elif '名称' in c:
                col_map[c] = 'name'

        df = df.rename(columns=col_map)

        if 'ts_code' not in df.columns:
            # Try to find code column by position/value pattern
            for c in df.columns:
                if df[c].dtype == object:
                    sample = str(df[c].iloc[0])
                    if sample.endswith('.SH') or sample.endswith('.SZ'):
                        df = df.rename(columns={c: 'ts_code'})
                        break

        if 'ts_code' not in df.columns:
            print(f'[akshare] lhb_detail: cannot find stock code column')
            return None

        # Add market suffix (.SH/.SZ) to 6-digit codes
        def add_suffix(code):
            code = str(code)
            if len(code) == 6:
                if code.startswith(('60', '68', '90')):
                    return code + '.SH'
                else:
                    return code + '.SZ'
            return code

        df['ts_code'] = df['ts_code'].apply(add_suffix)

        # Build tushare-compatible format: all stocks treated as hot
        result = df[['ts_code']].copy()
        result['limit'] = 'U'
        result['limit_times'] = 1
        result['open_times'] = 0
        if 'name' in df.columns:
            result['name'] = df['name']
        print(f'[akshare] lhb_detail: {len(result)} stocks converted')
        return result

    except Exception as e:
        _last_call = time.time()
        print(f'[akshare] lhb_detail failed: {str(e)[:80]}')
        return None


def get_north_flow(date: str = None) -> pd.DataFrame:
    """北向资金历史 → tushare hsgt_top10 format.
    Returns DataFrame with columns: ts_code, net_amount (北向净买入).
    Combines沪股通 + 深股通 data."""
    _wait()
    results = []
    try:
        for market in ['沪股通', '深股通']:
            try:
                df = ak.stock_hsgt_hist_em(symbol=market)
                if df is not None and not df.empty:
                    df['market'] = market
                    results.append(df)
                time.sleep(1.5)
            except Exception:
                pass
        _last_call = time.time()

        if not results:
            return None

        combined = pd.concat(results, ignore_index=True)

        # Map columns to tushare format (broader matching)
        col_map = {}
        for c in combined.columns:
            if '代码' in c and 'ts_code' not in col_map.values():
                col_map[c] = 'ts_code'
            elif ('净买额' in c or '成交净买' in c) and 'net_amount' not in col_map.values():
                col_map[c] = 'net_amount'

        combined = combined.rename(columns=col_map)

        if 'ts_code' not in combined.columns or 'net_amount' not in combined.columns:
            print(f'[akshare] north_flow: missing required columns, got {list(combined.columns)[:8]}')
            return None

        # Keep latest day only, aggregate per stock
        result = combined.groupby('ts_code').agg({'net_amount': 'sum'}).reset_index()
        # Top 10 by net buy
        result = result.nlargest(10, 'net_amount')
        print(f'[akshare] north_flow: {len(result)} stocks (top 10 by net buy)')
        return result

    except Exception as e:
        _last_call = time.time()
        print(f'[akshare] north_flow failed: {str(e)[:80]}')
        return None


def get_stock_fund_flow(ts_code: str) -> pd.DataFrame:
    """个股资金流向 → tushare moneyflow_dc format.
    ts_code: '000858.SZ' → market='sz', stock='000858'.
    Returns DataFrame with columns: ts_code, net_amount."""
    _wait()
    try:
        if '.' in ts_code:
            code, market = ts_code.split('.')
            market = market.lower()
        else:
            return None

        df = ak.stock_individual_fund_flow(stock=code, market=market)
        _last_call = time.time()

        if df is None or df.empty:
            return None

        # Map columns: akshare uses '主力净流入-净额' or similar for net flow
        col_map = {}
        for c in df.columns:
            if '主力净流入' in c and '净额' in c:
                col_map[c] = 'net_amount'

        df = df.rename(columns=col_map)
        df['ts_code'] = ts_code

        if 'net_amount' not in df.columns:
            # Fallback: try any column with '净' and '额'
            for c in df.columns:
                if '净' in c and '额' in c:
                    col_map[c] = 'net_amount'
                    break
            df = df.rename(columns=col_map)

        # Keep latest row
        if 'net_amount' in df.columns:
            latest = df[['ts_code', 'net_amount']].iloc[-1:].copy()
            latest['net_amount'] = pd.to_numeric(latest['net_amount'], errors='coerce')
            print(f'[akshare] fund_flow {ts_code}: net={latest.iloc[0]["net_amount"]:.0f}')
            return latest

        return None

    except Exception as e:
        _last_call = time.time()
        print(f'[akshare] fund_flow {ts_code} failed: {str(e)[:80]}')
        return None
