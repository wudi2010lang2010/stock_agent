import pandas as pd

from hot_stock_agent.agents.collectors import market_context
from hot_stock_agent.config import settings
from hot_stock_agent.utils import iwencai_client
from hot_stock_agent.utils import tushare_client as tc


def test_market_context_skips_dc_concept_when_realtime_sector_succeeds(monkeypatch):
    calls = {"dc_concept": 0, "top_n": None}

    monkeypatch.setattr(settings, "MARKET_CONTEXT_TOP_SECTOR_LIMIT", 2, raising=False)
    monkeypatch.setattr(market_context.tc, "get_daily_info", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_limit_list_d_all", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_index_daily", lambda ts_code, trade_date: None)

    def fake_dc_concept(trade_date):
        calls["dc_concept"] += 1
        return pd.DataFrame([{"name": "不应访问", "pct_change": 9.9}])

    def fake_top_sectors(top_n):
        calls["top_n"] = top_n
        return [
            {"name": "机器人", "pct_change": 4.2},
            {"name": "算力", "pct_change": 3.1},
        ]

    monkeypatch.setattr(market_context.tc, "get_dc_concept", fake_dc_concept)
    monkeypatch.setattr("hot_stock_agent.utils.iwencai_client.get_top_sectors", fake_top_sectors)

    ctx = market_context.collect(["000001.SZ"], "20260515", north_flow={"hgt": [0], "sgt": [0]})

    assert calls["top_n"] == 2
    assert calls["dc_concept"] == 0
    assert ctx.top_sector_name == "机器人"
    assert ctx.top_sector_pct == 4.2


def test_iwencai_query_sectors_enforces_local_limit(monkeypatch):
    class FakeResponse:
        status_code = 200

        def json(self):
            rows = []
            for idx in range(5):
                rows.append({
                    "code": f"BK{idx}",
                    "name": f"板块{idx}",
                    "unused1": "",
                    "unused2": "",
                    "pct_change": idx,
                })
            return {"status_code": 0, "datas": rows}

    monkeypatch.setattr(iwencai_client, "KEY", "test-key")
    monkeypatch.setattr(iwencai_client.requests, "post", lambda *args, **kwargs: FakeResponse())

    sectors = iwencai_client.query_sectors(limit=2)

    assert len(sectors) == 2
    assert [item["name"] for item in sectors] == ["板块0", "板块1"]


def test_limit_list_d_failure_fast_fails_within_ttl(monkeypatch):
    calls = {"remote": 0}

    tc._limit_list_cache = None
    tc._limit_list_cache_date = None
    tc._limit_list_failure_date = None
    tc._limit_list_failure_time = 0.0

    class FakePro:
        def limit_list_d(self, **kwargs):
            return None

    def fake_safe_call(api_func, **kwargs):
        calls["remote"] += 1
        return None

    monkeypatch.setattr(settings, "LIMIT_LIST_D_FAILURE_TTL_SECONDS", 70, raising=False)
    monkeypatch.setattr(tc, "get_pro", lambda: FakePro())
    monkeypatch.setattr(tc, "safe_call", fake_safe_call)
    monkeypatch.setattr(tc.time, "time", lambda: 1000.0)

    first = tc.get_limit_list_d("20260515")
    second = tc.get_limit_list_d("20260515")

    assert first is None
    assert second is None
    assert calls["remote"] == 1


def test_limit_list_d_retries_after_failure_ttl(monkeypatch):
    calls = {"remote": 0}
    now = {"value": 1000.0}

    tc._limit_list_cache = None
    tc._limit_list_cache_date = None
    tc._limit_list_failure_date = None
    tc._limit_list_failure_time = 0.0

    class FakePro:
        def limit_list_d(self, **kwargs):
            return None

    def fake_safe_call(api_func, **kwargs):
        calls["remote"] += 1
        return None

    monkeypatch.setattr(settings, "LIMIT_LIST_D_FAILURE_TTL_SECONDS", 70, raising=False)
    monkeypatch.setattr(tc, "get_pro", lambda: FakePro())
    monkeypatch.setattr(tc, "safe_call", fake_safe_call)
    monkeypatch.setattr(tc.time, "time", lambda: now["value"])

    tc.get_limit_list_d("20260515")
    now["value"] = 1071.0
    tc.get_limit_list_d("20260515")

    assert calls["remote"] == 2
