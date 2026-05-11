"""同花顺数据 — 热点题材归因 + 北向资金。零鉴权, HTTP GET。

替代 tushare ths_hot (2次/日) + hsgt_top10。
"""
import requests
import time
import pandas as pd

_throttle = 0.0
GAP = 0.5


def _wait():
    global _throttle
    now = time.time()
    gap = GAP - (now - _throttle)
    if gap > 0:
        time.sleep(gap)
    _throttle = time.time()


def get_hot_stocks(date: str = None) -> pd.DataFrame:
    """同花顺当日强势股 + 题材归因 reason tags。
    date: 'YYYY-MM-DD', None=latest.
    返回字段: ts_code, name, pct_chg, turnover_rate, amount, reason(题材归因), dde(大单净量)
    """
    _wait()
    from datetime import date as dt
    if date is None:
        date = dt.today().strftime('%Y-%m-%d')

    url = (f'http://zx.10jqka.com.cn/event/api/getharden/'
           f'date/{date}/orderby/date/orderway/desc/charset/GBK/')
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/117.0.0.0 Safari/537.36'}

    try:
        r = requests.get(url, headers=headers, timeout=10)
        data = r.json()
        _throttle = time.time()
        if data.get('errocode', 0) != 0:
            print(f'[ths] hot error: {data.get("errormsg", "")}')
            return None

        rows = data.get('data') or []
        if not rows:
            return None

        df = pd.DataFrame(rows)
        # Map to tushare-compatible format
        df['ts_code'] = df['code'].apply(_add_suffix)
        df['name'] = df['name']
        df['pct_chg'] = pd.to_numeric(df.get('zhangfu', 0), errors='coerce')
        df['turnover_rate'] = pd.to_numeric(df.get('huanshou', 0), errors='coerce')
        df['amount'] = pd.to_numeric(df.get('chengjiaoe', 0), errors='coerce')
        df['reason'] = df.get('reason', '')
        df['rank'] = range(1, len(df) + 1)
        print(f'[ths] hot: {len(df)} stocks with reason tags')
        return df
    except Exception as e:
        _throttle = time.time()
        print(f'[ths] hot failed: {str(e)[:80]}')
        return None


def get_north_flow() -> dict:
    """同花顺北向资金实时分钟数据。
    返回: {'times': [...], 'hgt': [...], 'sgt': [...]}
    单位: 亿元累计净买入
    """
    _wait()
    url = 'https://data.hexin.cn/market/hsgtApi/method/dayChart/'
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/117.0.0.0 Safari/537.36',
        'Host': 'data.hexin.cn',
        'Referer': 'https://data.hexin.cn/',
    }
    try:
        r = requests.get(url, headers=headers, timeout=10)
        d = r.json()
        _throttle = time.time()
        hgt_final = d.get('hgt', [])[-1] if d.get('hgt') else 0
        sg_final = d.get('sgt', [])[-1] if d.get('sgt') else 0
        print(f'[ths] north: HGT={hgt_final}亿, SGT={sg_final}亿')
        return d
    except Exception as e:
        _throttle = time.time()
        print(f'[ths] north failed: {str(e)[:80]}')
        return None


def _add_suffix(code):
    code = str(code)
    if len(code) == 6:
        if code.startswith(('6', '9')):
            return code + '.SH'
        elif code.startswith('8'):
            return code + '.BJ'
        else:
            return code + '.SZ'
    return code
