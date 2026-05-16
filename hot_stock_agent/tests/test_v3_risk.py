from hot_stock_agent.agents.processors import signal_processor
from hot_stock_agent.agents.processors.signal_processor import calculate_risk_level


def test_calculate_risk_level_low_for_zero_or_one_regular_flag():
    assert calculate_risk_level([]) == "低"
    assert calculate_risk_level(["换手异常"]) == "低"


def test_calculate_risk_level_medium_for_two_regular_flags():
    assert calculate_risk_level(["换手异常", "资金背离"]) == "中"


def test_calculate_risk_level_high_for_three_regular_flags():
    assert calculate_risk_level(["换手异常", "资金背离", "炸板风险"]) == "高"


def test_calculate_risk_level_high_for_critical_flags():
    assert calculate_risk_level(["连板过热"]) == "高"
    assert calculate_risk_level(["即将解禁"]) == "高"
    assert calculate_risk_level(["业绩预警"]) == "高"


def test_detect_event_risks_does_not_duplicate_cached_flags(monkeypatch):
    signal_processor._event_risk_cache.clear()
    scores = {
        "000001.SZ": {
            "popularity": 10,
            "capital_flow": 0,
            "technical": 0,
            "concept": 0,
            "risk_flags": [],
        }
    }

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"datas": [{"event": "即将解禁"}]}

    monkeypatch.setattr(signal_processor.settings, "IWENCAI_KEY", "test-key", raising=False)
    monkeypatch.setattr("requests.post", lambda *args, **kwargs: FakeResponse())

    signal_processor._detect_event_risks(scores)

    assert scores["000001.SZ"]["risk_flags"] == ["即将解禁"]
