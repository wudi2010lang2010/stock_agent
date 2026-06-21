import os

import pandas as pd

from hot_stock_agent.agents.collectors import institutional, technical
from hot_stock_agent.utils import tushare_client as tc
from hot_stock_agent.utils.local_data_store import dc_concept_path, institutional_report_path


def test_v34_paths_are_stable():
    assert str(dc_concept_path("20260515")).endswith(
        os.path.join("data", "snapshots", "dc_concept", "20260515.json")
    )
    assert str(institutional_report_path("20260515", "000001.SZ")).endswith(
        os.path.join("data", "snapshots", "institutional_report", "20260515", "000001.SZ.json")
    )


def test_dc_concept_cached_uses_local_first_for_finalized_date(monkeypatch):
    calls = {}

    def fake_get_or_fetch_frame(path, fetcher, meta, ttl_days=None, policy=None, **kwargs):
        calls["policy"] = policy
        return pd.DataFrame([{"trade_date": "20260515", "name": "测试概念"}])

    monkeypatch.setattr(tc, "_is_finalized_trade_date", lambda trade_date: True)
    monkeypatch.setattr("hot_stock_agent.utils.local_data_store.get_or_fetch_frame", fake_get_or_fetch_frame)

    df = tc.get_dc_concept_cached("20260515")

    assert len(df) == 1
    assert calls["policy"] == "local_first"


def test_dc_hot_cached_uses_local_first_for_finalized_date(monkeypatch):
    calls = {}

    def fake_get_or_fetch_frame(path, fetcher, meta, ttl_days=None, policy=None, **kwargs):
        calls["path"] = str(path)
        calls["policy"] = policy
        calls["fetcher"] = fetcher
        return pd.DataFrame([{"ts_code": "000001.SZ", "rank": 1}])

    monkeypatch.setattr(tc, "_is_finalized_trade_date", lambda trade_date: True)
    monkeypatch.setattr("hot_stock_agent.utils.local_data_store.get_or_fetch_frame", fake_get_or_fetch_frame)

    df = tc.get_dc_hot_cached("20260515")

    assert len(df) == 1
    assert calls["policy"] == "local_first"
    assert "dc_hot" in calls["path"]
    assert calls["fetcher"].__name__ == "<lambda>"


def test_technical_collect_uses_local_snapshots_for_finalized_date(monkeypatch):
    calls = {"remote": 0}

    def fake_load(kind, trade_date, candidate_pool):
        return pd.DataFrame([{"ts_code": "000001.SZ", "kind": kind}])

    def fake_remote(*args, **kwargs):
        calls["remote"] += 1
        return None

    monkeypatch.setattr(technical, "_technical_snapshot_local_first", lambda trade_date: True)
    monkeypatch.setattr(technical, "_load_technical_frame", fake_load)
    monkeypatch.setattr(technical, "get_kline_batch", fake_remote)

    result = technical.collect(["000001.SZ"], "20260515")

    assert calls["remote"] == 0
    assert result["factor_pro"] is not None
    assert result["daily_basic"] is not None
    assert result["daily"] is not None


def test_institutional_report_cache_hit_skips_eastmoney(monkeypatch):
    calls = {"remote": 0}

    def fake_load_report(code, trade_date):
        return pd.DataFrame([{"query_code": code, "title": "本地研报"}])

    def fake_get_reports(code, max_pages=1):
        calls["remote"] += 1
        return None

    monkeypatch.setattr(institutional, "_load_cached_report", fake_load_report)
    monkeypatch.setattr(institutional, "_save_cached_report", lambda code, trade_date, df: None)
    monkeypatch.setattr(institutional.tc, "get_broker_recommend", lambda month: None)
    monkeypatch.setattr("hot_stock_agent.utils.eastmoney_client.get_reports", fake_get_reports)
    monkeypatch.setattr(institutional.time, "sleep", lambda seconds: None)

    result = institutional.collect(["000001.SZ"], "20260515")

    assert calls["remote"] == 0
    assert result["report_rc"] is not None
    assert result["report_rc"]["ts_code"].tolist() == ["000001.SZ"]
