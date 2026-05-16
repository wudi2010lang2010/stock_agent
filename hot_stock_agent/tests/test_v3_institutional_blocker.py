from hot_stock_agent.agents.collectors import institutional


def test_institutional_reports_stop_after_consecutive_misses(monkeypatch, tmp_path):
    calls = []

    monkeypatch.setattr(institutional.settings, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(institutional.settings, "ELITE_COUNT", 50)
    monkeypatch.setattr(institutional.settings, "INSTITUTIONAL_REPORT_MAX_MISSES", 4)
    monkeypatch.setattr(institutional, "_cache_valid", lambda path: False)
    monkeypatch.setattr(institutional.tc, "get_broker_recommend", lambda month: None)
    monkeypatch.setattr(institutional.time, "sleep", lambda seconds: None)

    def fake_get_reports(code, max_pages=1):
        calls.append(code)
        return None

    monkeypatch.setattr("hot_stock_agent.utils.eastmoney_client.get_reports", fake_get_reports)

    result = institutional.collect([f"{i:06d}.SZ" for i in range(20)], "20260515")

    assert result["report_rc"] is None
    assert len(calls) == 4
