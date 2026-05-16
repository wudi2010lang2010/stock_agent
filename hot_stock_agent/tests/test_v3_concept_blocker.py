from hot_stock_agent.agents.collectors import concept


def test_concept_detail_stops_after_consecutive_misses(monkeypatch):
    calls = []

    monkeypatch.setattr(concept.settings, "CONCEPT_DETAIL_MAX_CALLS", 50)
    monkeypatch.setattr(concept.settings, "CONCEPT_DETAIL_MAX_MISSES", 3)

    def fake_get_concept_detail(code):
        calls.append(code)
        return None

    monkeypatch.setattr(concept.tc, "get_concept_detail_cached", fake_get_concept_detail)
    monkeypatch.setattr(concept.tc, "get_dc_concept_cached", lambda trade_date: None)
    monkeypatch.setattr(concept.tc, "get_limit_list_d_all", lambda trade_date: None)

    result = concept.collect([f"{i:06d}.SZ" for i in range(20)], "20260514")

    assert result["concept_detail"] is None
    assert len(calls) == 3
