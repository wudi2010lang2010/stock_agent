import pandas as pd

from hot_stock_agent.agents.processors.signal_processor import process_signals
from hot_stock_agent.utils import tushare_client as tc
from hot_stock_agent.utils.local_data_store import POLICY_TTL_CACHE, get_or_fetch_frame


def test_get_or_fetch_frame_can_cache_empty_frame(tmp_path):
    path = tmp_path / "empty.json"

    df = get_or_fetch_frame(
        path,
        lambda: pd.DataFrame(columns=["ts_code", "concept_name", "id"]),
        {"dataset": "concept_detail"},
        ttl_days=30,
        policy=POLICY_TTL_CACHE,
        cache_empty=True,
    )

    assert df is not None
    assert df.empty
    assert path.exists()

    calls = {"fetch": 0}

    def fetch_again():
        calls["fetch"] += 1
        return pd.DataFrame([{"ts_code": "SHOULD_NOT_FETCH"}])

    cached = get_or_fetch_frame(
        path,
        fetch_again,
        {"dataset": "concept_detail"},
        ttl_days=30,
        policy=POLICY_TTL_CACHE,
        cache_empty=True,
    )

    assert calls["fetch"] == 0
    assert cached.empty


def test_concept_detail_no_retry_returns_empty_without_safe_call_retry(monkeypatch):
    calls = {"raw": 0}

    class FakePro:
        def concept_detail(self, **kwargs):
            calls["raw"] += 1
            return pd.DataFrame(columns=["ts_code", "concept_name", "id"])

    monkeypatch.setattr(tc, "get_pro", lambda: FakePro())

    df = tc.get_concept_detail_no_retry("688478.SH")

    assert calls["raw"] == 1
    assert df is not None
    assert df.empty


def test_ths_reason_is_stored_in_raw():
    scores = process_signals(
        {"ths_hot": pd.DataFrame([{"ts_code": "000001.SZ", "rank": 1, "reason": "人工智能+机器人"}])},
        {},
        {},
        {},
        {},
        ["000001.SZ"],
    )

    raw = scores["000001.SZ"]["raw"]
    assert raw["ths_reason"] == "人工智能+机器人"
    assert raw["ths_reason_tags"] == ["人工智能", "机器人"]


def test_ths_reason_adds_light_concept_score_without_concept_detail():
    scores = process_signals(
        {"ths_hot": pd.DataFrame([{"ts_code": "000001.SZ", "rank": 3, "reason": "人工智能+机器人"}])},
        {},
        {},
        {"concept_detail": None, "dc_concept": None, "limit_list_d_all": None},
        {},
        ["000001.SZ"],
    )

    item = scores["000001.SZ"]
    assert item["raw"]["concept_reason_score"] > 0
    assert item["concept"] >= item["raw"]["concept_reason_score"]
    assert item["data_quality"]["concept"] == "reason_only"
