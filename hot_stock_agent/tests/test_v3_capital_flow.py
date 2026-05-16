import pandas as pd

from hot_stock_agent.agents.processors.signal_processor import process_signals


def test_north_total_row_does_not_score_individual_stocks():
    codes = ["000001.SZ", "000002.SZ"]
    capital_flow = {
        "moneyflow_dc_3d": None,
        "hsgt_top10": pd.DataFrame([
            {"ts_code": "__TOTAL__", "net_amount": 100.0},
        ]),
        "margin_change": None,
    }

    scores = process_signals(
        popularity_data={},
        capital_flow_data=capital_flow,
        technical_data={},
        concept_data={},
        institutional_data={},
        candidate_pool=codes,
    )

    assert scores["000001.SZ"]["capital_flow"] == 0
    assert scores["000002.SZ"]["capital_flow"] == 0
    assert "north_net_rank" not in scores["000001.SZ"]["raw"]


def test_missing_capital_flow_records_data_quality():
    codes = ["000001.SZ"]
    scores = process_signals(
        popularity_data={},
        capital_flow_data={},
        technical_data={},
        concept_data={},
        institutional_data={},
        candidate_pool=codes,
    )

    dq = scores["000001.SZ"].get("data_quality", {})
    assert dq["capital_flow"] == "missing"
