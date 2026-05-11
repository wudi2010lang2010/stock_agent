"""baostock data client — OHLCV + turnover + PE/PB for technical indicator calculation"""
import baostock as bs
import pandas as pd
import time
from datetime import datetime, timedelta


_last_call_time = 0.0
LONG_WAVE = 0.0  # baostock has no rate limit (100/100 OK without wait)


def _bs_login():
    """Lazy login"""
    bs.login()


def _bs_logout():
    """Cleanup"""
    try:
        bs.logout()
    except Exception:
        pass


def get_kline_batch(codes: list, trade_date: str, lookback_days: int = 260) -> pd.DataFrame:
    """Batch pull K-line data for multiple stocks from baostock.
    Returns DataFrame with columns: ts_code, close, open, high, low, volume,
    amount, turnover_rate, pe_ttm, pb, plus raw OHLCV for indicator calc.

    Codes: tushare format '000858.SZ' → baostock format 'sz.000858'
    """
    global _last_call_time

    # Convert date range
    end_date = trade_date[:4] + '-' + trade_date[4:6] + '-' + trade_date[6:8]
    start_dt = datetime.strptime(trade_date, '%Y%m%d') - timedelta(days=lookback_days + 30)
    start_date = start_dt.strftime('%Y-%m-%d')

    _bs_login()

    try:
        results = []

        for code in codes:
            # Rate limit
            now = time.time()
            elapsed = now - _last_call_time
            if elapsed < LONG_WAVE:
                time.sleep(LONG_WAVE - elapsed)

            # Convert code format: 000858.SZ → sz.000858
            if code.endswith('.SZ'):
                bs_code = 'sz.' + code[:6]
            elif code.endswith('.SH'):
                bs_code = 'sh.' + code[:6]
            else:
                continue

            try:
                rs = bs.query_history_k_data_plus(
                    bs_code,
                    'date,open,high,low,close,volume,amount,turn,peTTM,pbMRQ',
                    start_date=start_date, end_date=end_date,
                    frequency='d', adjustflag='2'
                )
                if rs.error_code != '0':
                    _last_call_time = time.time()
                    continue

                rows = []
                while (rs.error_code == '0') & rs.next():
                    rows.append(rs.get_row_data())

                _last_call_time = time.time()

                if not rows:
                    continue

                df = pd.DataFrame(rows, columns=rs.fields)

                # Convert to numeric
                for col in ['open', 'high', 'low', 'close', 'volume', 'amount', 'turn', 'peTTM', 'pbMRQ']:
                    df[col] = pd.to_numeric(df[col], errors='coerce')

                # Pick latest row for summary
                latest = df.iloc[-1]
                results.append({
                    'ts_code': code,
                    'close': float(latest['close']),
                    'open': float(latest['open']),
                    'high': float(latest['high']),
                    'low': float(latest['low']),
                    'turnover_rate': float(latest['turn']) if pd.notna(latest['turn']) else 0.0,
                    'pe_ttm': float(latest['peTTM']) if pd.notna(latest['peTTM']) else 0.0,
                    'pb': float(latest['pbMRQ']) if pd.notna(latest['pbMRQ']) else 0.0,
                    'volume_ratio': None,  # calculated later by indicators
                    'ma_bfq_250': None,   # calculated later
                    'macd_dif': None,
                    'macd_dea': None,
                    'macd': None,
                    'kdj_k': None,
                    'kdj_d': None,
                    'kdj_j': None,
                    'rsi_6': None,
                    'rsi_12': None,
                    'rsi_24': None,
                    '_ohlcv_df': df,  # raw OHLCV for indicator calculation
                })
            except Exception as e:
                print(f'[baostock] {code} failed: {str(e)[:80]}')
                _last_call_time = time.time()
                continue

        return pd.DataFrame(results) if results else None

    finally:
        _bs_logout()
