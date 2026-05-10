"""机构关注采集：broker_recommend + report_rc（前50只），带本地JSON缓存"""
import json
import time
from pathlib import Path
import pandas as pd
from ...utils import tushare_client as tc
from ...config import settings
from ...utils.date_utils import month_str


def collect(candidate_pool: list, trade_date: str) -> dict:
    """采集机构数据，broker_recommend 覆盖全量，report_rc 仅前 50"""
    result = {"broker_recommend": None, "report_rc": None}

    month = month_str(trade_date)
    cache_file = settings.CACHE_DIR / f"broker_recommend_{month}.json"

    if _cache_valid(cache_file):
        with open(cache_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        result["broker_recommend"] = pd.DataFrame(data) if data else None
        print(f"[institutional] broker_recommend: 缓存命中, {len(data)} 条")
    else:
        df = tc.get_broker_recommend(month)
        if df is not None and not df.empty:
            result["broker_recommend"] = df
            _save_cache(cache_file, df)
            print(f"[institutional] broker_recommend: {len(df)} 条")

    cache_file_rc = settings.CACHE_DIR / f"report_rc_{trade_date}.json"
    if _cache_valid(cache_file_rc):
        with open(cache_file_rc, "r", encoding="utf-8") as f:
            data = json.load(f)
        result["report_rc"] = pd.DataFrame(data) if data else None
        print(f"[institutional] report_rc: 缓存命中, {len(data)} 条")
    else:
        top50 = candidate_pool[:settings.ELITE_COUNT]
        df = tc.get_report_rc(top50, trade_date)
        if df is not None and not df.empty:
            result["report_rc"] = df
            _save_cache(cache_file_rc, df)
            print(f"[institutional] report_rc: {len(df)} 条 (前50只)")

    return result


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
