import pandas as pd

from hot_stock_agent.agents.collectors import concept


def test_collect_light_does_not_fetch_concept_detail(monkeypatch):
    calls = {"detail": 0}

    def fake_detail(code):
        calls["detail"] += 1
        return pd.DataFrame([{"ts_code": code, "concept_name": "测试概念"}])

    monkeypatch.setattr(concept.tc, "get_concept_detail_cached", fake_detail)
    monkeypatch.setattr(concept.tc, "get_dc_concept_cached", lambda trade_date: pd.DataFrame([{"name": "板块"}]))
    monkeypatch.setattr(concept.tc, "get_limit_list_d_all", lambda trade_date: None)

    result = concept.collect_light("20260515")

    assert calls["detail"] == 0
    assert result["concept_detail"] is None
    assert len(result["dc_concept"]) == 1


def test_collect_for_refine_pool_fetches_only_refine_codes(monkeypatch):
    calls = []

    def fake_detail(code):
        calls.append(code)
        return pd.DataFrame([{"ts_code": code, "concept_name": "测试概念"}])

    monkeypatch.setattr(concept.tc, "get_concept_detail_cached", fake_detail)
    monkeypatch.setattr(concept.tc, "get_dc_concept", lambda trade_date: None)
    monkeypatch.setattr(concept.tc, "get_limit_list_d_all", lambda trade_date: None)
    monkeypatch.setattr(concept.settings, "CONCEPT_DETAIL_MAX_CALLS", 10)
    monkeypatch.setattr(concept.settings, "CONCEPT_DETAIL_MAX_MISSES", 3)

    result = concept.collect_for_refine_pool(["000001.SZ", "000002.SZ"], "20260515")

    assert calls == ["000001.SZ", "000002.SZ"]
    assert result["concept_detail"]["ts_code"].tolist() == ["000001.SZ", "000002.SZ"]


def test_collect_for_refine_pool_treats_detail_timeout_as_miss(monkeypatch):
    calls = []

    def fake_run_with_timeout(fn, timeout, code):
        calls.append((timeout, code))
        if code == "000001.SZ":
            raise concept.FuturesTimeoutError()
        return fn(code)

    def fake_detail(code):
        return pd.DataFrame([{"ts_code": code, "concept_name": "娴嬭瘯姒傚康"}])

    monkeypatch.setattr(concept, "_run_with_timeout", fake_run_with_timeout)
    monkeypatch.setattr(concept.tc, "get_concept_detail_cached", fake_detail)
    monkeypatch.setattr(concept.tc, "get_dc_concept", lambda trade_date: None)
    monkeypatch.setattr(concept.tc, "get_limit_list_d_all", lambda trade_date: None)
    monkeypatch.setattr(concept.settings, "CONCEPT_DETAIL_TIMEOUT_SECONDS", 0.1)
    monkeypatch.setattr(concept.settings, "CONCEPT_DETAIL_MAX_MISSES", 2)

    result = concept.collect_for_refine_pool(["000001.SZ", "000002.SZ"], "20260515")

    assert calls == [(0.1, "000001.SZ"), (0.1, "000002.SZ")]
    assert result["concept_detail"]["ts_code"].tolist() == ["000002.SZ"]
