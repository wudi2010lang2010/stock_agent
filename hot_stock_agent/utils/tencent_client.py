"""腾讯财经行情 — PE/PB/市值/换手率/量比/涨跌停，HTTP GET, 零鉴权。

替代 tushare daily_basic（同字段但更快, 0.3s vs 0.8s）。无限流。
"""
import urllib.request
import time
import pandas as pd

_last_call = 0.0
GAP = 0.1  # 腾讯财经不封IP，保守 0.1s


def _wait():
    global _last_call
    now = time.time()
    gap = GAP - (now - _last_call)
    if gap > 0:
        time.sleep(gap)
    _last_call = time.time()


def get_quotes(codes: list) -> pd.DataFrame:
    """批量拉取腾讯财经实时行情。
    返回: DataFrame with ts_code, name, close, pe_ttm, pb, turnover_rate,
          volume_ratio, total_mv, circ_mv, limit_up, limit_down, pct_chg, amount
    """
    _wait()
    # Build prefixed codes (respect market suffix for SH/SZ disambiguation)
    prefixed = []
    for c in codes:
        num = c[:6]
        if c.endswith('.SH'):
            prefixed.append(f'sh{num}')
        elif c.endswith('.SZ'):
            prefixed.append(f'sz{num}')
        elif c.endswith('.BJ'):
            prefixed.append(f'bj{num}')
        elif c.startswith(('6', '9')):
            prefixed.append(f'sh{num}')
        else:
            prefixed.append(f'sz{num}')

    url = 'https://qt.gtimg.cn/q=' + ','.join(prefixed)
    req = urllib.request.Request(url)
    req.add_header('User-Agent', 'Mozilla/5.0')

    try:
        resp = urllib.request.urlopen(req, timeout=10)
        data = resp.read().decode('gbk')
        _last_call = time.time()
    except Exception as e:
        _last_call = time.time()
        print(f'[tencent] failed: {str(e)[:80]}')
        return None

    results = []
    for line in data.strip().split(';'):
        if not line.strip() or '=' not in line or '"' not in line:
            continue
        vals = line.split('"')[1].split('~')
        if len(vals) < 53:
            continue
        try:
            raw = line.split('=')[0].split('_')[-1]  # e.g. 'sh000001' or 'sz000001'
            market = raw[:2]  # 'sh' or 'sz' or 'bj'
            code = raw[2:]
            suffix_map = {'sh': '.SH', 'sz': '.SZ', 'bj': '.BJ'}
            ts_code = code + suffix_map.get(market, '.SZ')

            results.append({
                'ts_code': ts_code,
                'name': vals[1],
                'close': float(vals[3]) if vals[3] else 0,
                'open': float(vals[5]) if vals[5] else 0,
                'high': float(vals[33]) if vals[33] else 0,
                'low': float(vals[34]) if vals[34] else 0,
                'pct_chg': float(vals[32]) if vals[32] else 0,
                'amount': float(vals[37]) * 10000 if vals[37] else 0,  # 万→元
                'turnover_rate': float(vals[38]) if vals[38] else 0,
                'pe_ttm': float(vals[39]) if vals[39] else 0,
                'total_mv': float(vals[44]) * 1e8 if vals[44] else 0,  # 亿→元
                'circ_mv': float(vals[45]) * 1e8 if vals[45] else 0,
                'pb': float(vals[46]) if vals[46] else 0,
                'limit_up': float(vals[47]) if vals[47] else 0,
                'limit_down': float(vals[48]) if vals[48] else 0,
                'volume_ratio': float(vals[49]) if vals[49] else 0,
            })
        except (ValueError, IndexError):
            continue

    if results:
        print(f'[tencent] {len(results)} stocks')
    return pd.DataFrame(results) if results else None
