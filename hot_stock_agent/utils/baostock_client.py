"""baostock data client — OHLCV + turnover + PE/PB for technical indicator calculation"""
import baostock as bs
import pandas as pd
import time
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError

BAOSTOCK_TIMEOUT = 3.0         # 单次查询超时
BAOSTOCK_LOGIN_TIMEOUT = 5.0   # 登录超时


def _run_with_timeout(fn, timeout: float, *args, **kwargs):
    """在线程中执行 fn(*args, **kwargs)，超时抛出 FuturesTimeoutError"""
    ex = ThreadPoolExecutor(max_workers=1)
    future = ex.submit(fn, *args, **kwargs)
    try:
        result = future.result(timeout=timeout)
    except FuturesTimeoutError:
        future.cancel()
        ex.shutdown(wait=False, cancel_futures=True)
        raise
    except Exception:
        ex.shutdown(wait=False, cancel_futures=True)
        raise
    else:
        ex.shutdown(wait=True, cancel_futures=True)
        return result


def get_kline_batch(codes: list, trade_date: str, lookback_days: int = 60) -> pd.DataFrame:
    """Batch pull K-line data for multiple stocks from baostock (with per-stock timeout).
    Returns DataFrame with columns: ts_code, close, open, high, low, volume,
    amount, turnover_rate, pe_ttm, pb, plus raw OHLCV for indicator calc.

    Codes: tushare format '000858.SZ' → baostock format 'sz.000858'
    """

    end_date = trade_date[:4] + '-' + trade_date[4:6] + '-' + trade_date[6:8]
    start_dt = datetime.strptime(trade_date, '%Y%m%d') - timedelta(days=lookback_days + 30)
    start_date = start_dt.strftime('%Y-%m-%d')

    # ── login with timeout ──
    try:
        _run_with_timeout(bs.login, BAOSTOCK_LOGIN_TIMEOUT)
        print("[baostock] login ok")
    except FuturesTimeoutError:
        print("[baostock] login timeout — baostock unavailable, skip")
        return None
    except Exception as e:
        print(f"[baostock] login error: {e}")
        return None

    try:
        results = []
        fail_count = 0

        for code in codes:
            if code.endswith('.SZ'):
                bs_code = 'sz.' + code[:6]
            elif code.endswith('.SH'):
                bs_code = 'sh.' + code[:6]
            else:
                continue

            try:
                rs = _run_with_timeout(
                    bs.query_history_k_data_plus,
                    BAOSTOCK_TIMEOUT,
                    bs_code,
                    'date,open,high,low,close,volume,amount,turn,peTTM,pbMRQ',
                    start_date=start_date, end_date=end_date,
                    frequency='d', adjustflag='2',
                )
                if rs is None or rs.error_code != '0':
                    fail_count += 1
                    continue

                rows = []
                while (rs.error_code == '0') & rs.next():
                    rows.append(rs.get_row_data())

                if not rows:
                    continue

                df = pd.DataFrame(rows, columns=rs.fields)
                for col in ['open', 'high', 'low', 'close', 'volume', 'amount', 'turn', 'peTTM', 'pbMRQ']:
                    df[col] = pd.to_numeric(df[col], errors='coerce')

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
                    'volume_ratio': None,
                    'ma_bfq_250': None,
                    'macd_dif': None, 'macd_dea': None, 'macd': None,
                    'kdj_k': None, 'kdj_d': None, 'kdj_j': None,
                    'rsi_6': None, 'rsi_12': None, 'rsi_24': None,
                    '_ohlcv_df': df,
                })
            except FuturesTimeoutError:
                fail_count += 1
                continue
            except Exception as e:
                print(f'[baostock] {code} failed: {str(e)[:80]}')
                fail_count += 1
                continue

        if fail_count:
            print(f"[baostock] {fail_count}/{len(codes)} timed out")
        return pd.DataFrame(results) if results else None

    finally:
        try:
            _run_with_timeout(bs.logout, 2.0)
        except Exception:
            pass
