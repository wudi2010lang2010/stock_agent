import json

from hot_stock_agent.agents.processors.rank_aggregator import aggregate_ranks
from hot_stock_agent.agents.processors import scoring_engine
from hot_stock_agent.services.premarket_persistence import build_snapshot_rows


def test_scoring_engine_stores_round1_score_before_final_rescore(monkeypatch):
    def fake_process_signals(*args, **kwargs):
        return {
            "000001.SZ": {
                "popularity": 1,
                "capital_flow": 2,
                "technical": 3,
                "concept": 4,
                "institutional": 0,
                "raw": {"broker_score": 8, "report_score": 10},
            }
        }

    monkeypatch.setattr(
        "hot_stock_agent.agents.processors.signal_processor.process_signals",
        fake_process_signals,
    )
    monkeypatch.setattr(scoring_engine.settings, "ELITE_COUNT", 1)

    result = scoring_engine.calculate_scores(
        {}, {}, {}, {}, {}, ["000001.SZ"],
        weights={
            "popularity": 1,
            "capital_flow": 1,
            "technical": 1,
            "concept": 1,
            "institutional": 1,
        },
    )

    assert result["000001.SZ"]["first_score"] == 14.0
    assert result["000001.SZ"]["total_score"] == 19.0


def test_aggregate_ranks_preserves_first_score_for_snapshot_persistence():
    sorted_signals = {
        "000001.SZ": {
            "name": "T1",
            "total_score": 88.8,
            "first_score": 66.6,
            "popularity": 1,
            "capital_flow": 2,
            "technical": 3,
            "concept": 4,
            "institutional": 5,
            "raw": {},
        }
    }

    predictions = aggregate_ranks(sorted_signals, {}, {})
    rows = build_snapshot_rows(predictions, "20260524", "run_1")

    assert predictions[0]["first_score"] == 66.6
    assert rows[0]["first_score"] == 66.6
    assert json.loads(rows[0]["score_details_json"])["first_score"] == 66.6
