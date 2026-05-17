"""Institutional: 东财 reportapi(primary) + broker_recommend。

report_rc 已废弃 — 东财 reportapi 无限流, 0.29s, 含评级+三年EPS。
"""
import json
import time
from pathlib import Path
import pandas as pd
from ...utils import tushare_client as tc
from ...config import settings
from ...utils.date_utils import month_str


def collect(candidate_pool: list, trade_date: str) -> dict:
    result = {"broker_recommend": None, "report_rc": None}

    # 券商金股 (tushare — 月度, 全量)
    month = month_str(trade_date)
    cache_file = settings.CACHE_DIR / f"broker_recommend_{month}.json"
    if _cache_valid(cache_file):
        with open(cache_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        result["broker_recommend"] = pd.DataFrame(data) if data else None
        print(f"[institutional] broker_recommend: cache hit, {len(data)} rows")
    else:
        df = tc.get_broker_recommend(month)
        if df is not None and not df.empty:
            result["broker_recommend"] = df
            _save_cache(cache_file, df)
            print(f"[institutional] broker_recommend: {len(df)} rows")

    # 研报覆盖 (东财 reportapi primary — 无限流)
    from ...utils.eastmoney_client import get_reports
    elite = candidate_pool[:settings.ELITE_COUNT]
    report_data = []
    misses = 0
    max_misses = getattr(settings, "INSTITUTIONAL_REPORT_MAX_MISSES", 5)
    for code in elite:
        df = _load_cached_report(code, trade_date)
        if df is not None and not df.empty:
            print(f"[institutional] report_rc cache hit: {code}")
            report_data.append(df)
            misses = 0
            continue

        df = get_reports(code, max_pages=1)
        if df is not None and not df.empty:
            df['query_code'] = code
            report_data.append(df)
            _save_cached_report(code, trade_date, df)
            misses = 0
        else:
            misses += 1
            if misses >= max_misses:
                print(f"[institutional] report_rc (eastmoney): stopped after {misses} consecutive misses")
                break
        time.sleep(0.3)  # polite delay

    if report_data:
        combined = pd.concat(report_data, ignore_index=True)
        # Map to tushare-compatible format for signal_processor
        combined['ts_code'] = combined['query_code'].apply(_add_suffix)
        result["report_rc"] = combined
        print(f"[institutional] report_rc (eastmoney): {len(combined)} reports, {len(set(combined['ts_code']))} stocks")
    else:
        print(f"[institutional] report_rc (eastmoney): 0 reports (may be rate limited)")

    return result


def _add_suffix(code):
    code = str(code)[:6]
    if code.startswith(('6', '9')):
        return code + '.SH'
    elif code.startswith('8'):
        return code + '.BJ'
    return code + '.SZ'


def _load_cached_report(code: str, trade_date: str) -> pd.DataFrame | None:
    from ...utils.local_data_store import institutional_report_path, load_frame

    return load_frame(institutional_report_path(trade_date, code), ttl_days=None, allow_stale=True)


def _save_cached_report(code: str, trade_date: str, df: pd.DataFrame):
    from ...utils.local_data_store import _write_frame, institutional_report_path

    if df is None or df.empty:
        return
    _write_frame(
        institutional_report_path(trade_date, code),
        df,
        {"dataset": "institutional_report", "trade_date": trade_date, "ts_code": code, "source": "eastmoney"},
    )


def _cache_valid(path: Path) -> bool:
    if not path.exists():
        return False
    age = time.time() - path.stat().st_mtime
    return age < settings.CACHE_TTL_HOURS * 3600


def _save_cache(path: Path, df: pd.DataFrame):
    settings.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    records = json.loads(df.to_json(orient="records", force_ascii=False))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False)
