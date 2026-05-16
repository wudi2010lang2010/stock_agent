"""Local-first data store for low-frequency and snapshot data."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

import pandas as pd

from ..config import settings


LOCAL_DATA_DIR = settings.BASE_DIR / "data"
LOCAL_DIR = LOCAL_DATA_DIR / "local"
SNAPSHOT_DIR = LOCAL_DATA_DIR / "snapshots"

POLICY_LOCAL_FIRST = "local_first"
POLICY_TTL_CACHE = "ttl_cache"
POLICY_REMOTE_FIRST = "remote_first"
POLICY_REMOTE_FIRST_STRICT = "remote_first_strict"


def _now() -> datetime:
    return datetime.now()


def _safe_name(value: str) -> str:
    return str(value).replace("/", "_").replace("\\", "_").replace(":", "_")


def _write_frame(path: Path, df: pd.DataFrame, meta: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = json.loads(df.to_json(orient="records", force_ascii=False, date_format="iso"))
    payload = {
        "meta": {
            **meta,
            "saved_at": _now().strftime("%Y-%m-%d %H:%M:%S"),
        },
        "rows": rows,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def _read_payload(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    if isinstance(data, list) and data and isinstance(data[0], dict):
        data = data[0]
    if not isinstance(data, dict):
        return None
    return data


def _payload_to_frame(payload: dict) -> pd.DataFrame:
    rows = payload.get("rows") or []
    return pd.DataFrame(rows)


def _is_fresh(payload: dict, ttl_days: int | None) -> bool:
    if ttl_days is None:
        return True
    saved_at = (payload.get("meta") or {}).get("saved_at", "")
    try:
        saved_dt = datetime.strptime(saved_at, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return False
    return _now() - saved_dt <= timedelta(days=ttl_days)


def load_frame(path: Path, ttl_days: int | None = None, allow_stale: bool = False) -> pd.DataFrame | None:
    payload = _read_payload(path)
    if payload is None:
        return None
    if not allow_stale and not _is_fresh(payload, ttl_days):
        return None
    return _payload_to_frame(payload)


def get_or_fetch_frame(
    path: Path,
    fetcher: Callable[[], pd.DataFrame | None],
    meta: dict,
    ttl_days: int | None = None,
    allow_stale_on_error: bool = True,
    policy: str = POLICY_LOCAL_FIRST,
    cache_empty: bool = False,
) -> pd.DataFrame | None:
    if policy not in {POLICY_LOCAL_FIRST, POLICY_TTL_CACHE, POLICY_REMOTE_FIRST, POLICY_REMOTE_FIRST_STRICT}:
        raise ValueError(f"unknown datastore policy: {policy}")

    if policy in {POLICY_LOCAL_FIRST, POLICY_TTL_CACHE}:
        cached = load_frame(path, ttl_days=ttl_days)
        if cached is not None:
            print(f"[datastore] hit {path}")
            return cached

    try:
        df = fetcher()
    except Exception as e:
        print(f"[datastore] fetch failed {path}: {str(e)[:100]}")
        df = None

    if df is not None and (not df.empty or cache_empty):
        save_meta = {**meta, "policy": policy}
        if df.empty:
            save_meta["empty"] = True
            save_meta["empty_reason"] = "no_rows"
        _write_frame(path, df, save_meta)
        print(f"[datastore] saved {path} rows={len(df)}")
        return df

    if allow_stale_on_error and policy != POLICY_REMOTE_FIRST_STRICT:
        stale = load_frame(path, ttl_days=None, allow_stale=True)
        if stale is not None:
            print(f"[datastore] stale fallback {path}")
            return stale
    return None


def stock_basic_path() -> Path:
    return LOCAL_DIR / "stock_basic.json"


def daily_basic_path(trade_date: str) -> Path:
    return SNAPSHOT_DIR / "daily_basic" / f"{trade_date}.json"


def limit_list_path(trade_date: str) -> Path:
    return SNAPSHOT_DIR / "limit_list_d" / f"{trade_date}.json"


def dc_concept_path(trade_date: str) -> Path:
    return SNAPSHOT_DIR / "dc_concept" / f"{trade_date}.json"


def dc_hot_path(trade_date: str) -> Path:
    return SNAPSHOT_DIR / "dc_hot" / f"{trade_date}.json"


def concept_detail_path(ts_code: str) -> Path:
    return LOCAL_DIR / "concept_detail" / f"{_safe_name(ts_code)}.json"


def institutional_report_path(trade_date: str, ts_code: str) -> Path:
    return SNAPSHOT_DIR / "institutional_report" / trade_date / f"{_safe_name(ts_code)}.json"


def technical_factor_path(trade_date: str) -> Path:
    return SNAPSHOT_DIR / "technical_factor" / f"{trade_date}.json"


def technical_daily_basic_path(trade_date: str) -> Path:
    return SNAPSHOT_DIR / "technical_daily_basic" / f"{trade_date}.json"


def technical_daily_path(trade_date: str) -> Path:
    return SNAPSHOT_DIR / "technical_daily" / f"{trade_date}.json"
