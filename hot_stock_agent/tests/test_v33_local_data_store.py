from pathlib import Path

import pandas as pd

from hot_stock_agent.utils.local_data_store import (
    POLICY_LOCAL_FIRST,
    POLICY_REMOTE_FIRST,
    POLICY_REMOTE_FIRST_STRICT,
    get_or_fetch_frame,
    load_frame,
)


def test_get_or_fetch_frame_saves_and_reuses_local_data(tmp_path: Path):
    path = tmp_path / "stock_basic.json"
    calls = {"count": 0}

    def fetcher():
        calls["count"] += 1
        return pd.DataFrame([{"ts_code": "000001.SZ", "name": "平安银行"}])

    first = get_or_fetch_frame(path, fetcher, {"dataset": "stock_basic"}, ttl_days=30)
    second = get_or_fetch_frame(path, fetcher, {"dataset": "stock_basic"}, ttl_days=30)

    assert calls["count"] == 1
    assert first.iloc[0]["ts_code"] == "000001.SZ"
    assert second.iloc[0]["name"] == "平安银行"


def test_load_frame_returns_none_for_missing_path(tmp_path: Path):
    assert load_frame(tmp_path / "missing.json", ttl_days=30) is None


def test_get_or_fetch_frame_uses_stale_fallback_when_fetch_fails(tmp_path: Path):
    path = tmp_path / "daily_basic.json"

    def fetcher_ok():
        return pd.DataFrame([{"ts_code": "000001.SZ", "turnover_rate": 2.5}])

    saved = get_or_fetch_frame(path, fetcher_ok, {"dataset": "daily_basic"}, ttl_days=0)
    assert saved is not None

    def fetcher_fail():
        raise RuntimeError("remote down")

    stale = get_or_fetch_frame(
        path,
        fetcher_fail,
        {"dataset": "daily_basic"},
        ttl_days=0,
        allow_stale_on_error=True,
    )

    assert stale is not None
    assert stale.iloc[0]["turnover_rate"] == 2.5


def test_local_first_policy_uses_existing_file_before_fetch(tmp_path: Path):
    path = tmp_path / "daily_basic.json"
    calls = {"count": 0}

    def fetcher_old():
        return pd.DataFrame([{"ts_code": "000001.SZ", "value": 1}])

    get_or_fetch_frame(path, fetcher_old, {"dataset": "daily_basic"}, policy=POLICY_LOCAL_FIRST)

    def fetcher_new():
        calls["count"] += 1
        return pd.DataFrame([{"ts_code": "000001.SZ", "value": 2}])

    result = get_or_fetch_frame(path, fetcher_new, {"dataset": "daily_basic"}, policy=POLICY_LOCAL_FIRST)

    assert calls["count"] == 0
    assert result.iloc[0]["value"] == 1


def test_remote_first_policy_refreshes_existing_file(tmp_path: Path):
    path = tmp_path / "quotes.json"

    def fetcher_old():
        return pd.DataFrame([{"ts_code": "000001.SZ", "value": 1}])

    get_or_fetch_frame(path, fetcher_old, {"dataset": "quotes"}, policy=POLICY_LOCAL_FIRST)

    def fetcher_new():
        return pd.DataFrame([{"ts_code": "000001.SZ", "value": 2}])

    result = get_or_fetch_frame(path, fetcher_new, {"dataset": "quotes"}, policy=POLICY_REMOTE_FIRST)

    assert result.iloc[0]["value"] == 2


def test_remote_first_policy_falls_back_to_local_when_fetch_fails(tmp_path: Path):
    path = tmp_path / "quotes.json"

    def fetcher_ok():
        return pd.DataFrame([{"ts_code": "000001.SZ", "value": 1}])

    get_or_fetch_frame(path, fetcher_ok, {"dataset": "quotes"}, policy=POLICY_LOCAL_FIRST)

    def fetcher_fail():
        raise RuntimeError("remote down")

    result = get_or_fetch_frame(path, fetcher_fail, {"dataset": "quotes"}, policy=POLICY_REMOTE_FIRST)

    assert result.iloc[0]["value"] == 1


def test_remote_first_strict_does_not_use_local_when_fetch_fails(tmp_path: Path):
    path = tmp_path / "realtime.json"

    def fetcher_ok():
        return pd.DataFrame([{"ts_code": "000001.SZ", "value": 1}])

    get_or_fetch_frame(path, fetcher_ok, {"dataset": "realtime"}, policy=POLICY_LOCAL_FIRST)

    def fetcher_fail():
        raise RuntimeError("remote down")

    result = get_or_fetch_frame(path, fetcher_fail, {"dataset": "realtime"}, policy=POLICY_REMOTE_FIRST_STRICT)

    assert result is None
