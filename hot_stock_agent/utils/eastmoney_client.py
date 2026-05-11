"""东财 reportapi — 研报列表+评级+三年EPS。HTTP GET, 零鉴权。

替代 tushare report_rc (10次/日限制)。无限流。
"""
import requests
import time
import pandas as pd

_last_call = 0.0
GAP = 0.3


def _wait():
    global _last_call
    now = time.time()
    gap = GAP - (now - _last_call)
    if gap > 0:
        time.sleep(gap)
    _last_call = time.time()


REPORT_API = 'https://reportapi.eastmoney.com/report/list'
HEADERS = {
    'User-Agent': 'Mozilla/5.0',
    'Referer': 'https://data.eastmoney.com/',
}


def get_reports(code: str, max_pages: int = 3) -> pd.DataFrame:
    """拉取单只股票近30天研报列表。
    code: '000858' (6位代码, SH/SZ后缀均可)
    返回: DataFrame with orgSName, title, emRatingName(评级),
          predictThisYearEps, predictNextYearEps, predictNextTwoYearEps
    """
    _wait()
    code_6 = code[:6]
    all_records = []

    try:
        for page in range(1, max_pages + 1):
            params = {
                'industryCode': '*', 'pageSize': '100', 'industry': '*',
                'rating': '*', 'ratingChange': '*',
                'beginTime': '2000-01-01', 'endTime': '2030-01-01',
                'pageNo': str(page), 'fields': '', 'qType': '0',
                'code': code_6,
                'p': str(page), 'pageNum': str(page), 'pageNumber': str(page),
            }
            r = requests.get(REPORT_API, params=params, headers=HEADERS, timeout=15)
            d = r.json()
            rows = d.get('data') or []
            if not rows:
                break
            all_records.extend(rows)
            if page >= (d.get('TotalPage', 1) or 1):
                break
            time.sleep(0.2)

        _last_call = time.time()
        if all_records:
            df = pd.DataFrame(all_records)
            return df
        return None

    except Exception as e:
        _last_call = time.time()
        print(f'[eastmoney] report {code} failed: {str(e)[:80]}')
        return None


def get_report_count(code: str) -> int:
    """获取单只股票近30天研报数量（轻量版）"""
    df = get_reports(code, max_pages=1)
    return len(df) if df is not None else 0
