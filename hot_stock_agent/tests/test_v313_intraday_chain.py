from hot_stock_agent.reports.intraday_chain import build_intraday_chain_summary


def test_chain_summary_compares_premarket_top3_and_current_snapshot():
    premarket = {
        "predictions": [
            {"rank": 1, "ts_code": "601678.SH", "name": "滨化股份"},
            {"rank": 2, "ts_code": "600206.SH", "name": "有研新材"},
            {"rank": 3, "ts_code": "603000.SH", "name": "测试三"},
        ]
    }
    current = {
        "stocks": [
            {"ts_code": "601678.SH", "name": "滨化股份", "pct_chg": 10.04},
            {"ts_code": "600206.SH", "name": "有研新材", "pct_chg": -5.30},
        ]
    }

    summary = build_intraday_chain_summary(premarket, current, previous=None)

    assert "盘前 Top3 兑现" in summary["premarket_top3_summary"]
    assert "滨化股份 +10.04%" in summary["premarket_top3_summary"]
    assert "有研新材 -5.30%" in summary["premarket_top3_summary"]


def test_chain_summary_compares_previous_snapshot_rank_direction():
    premarket = {"predictions": []}
    previous = {
        "stocks": [
            {"ts_code": "601678.SH", "name": "滨化股份", "pct_chg": 1.0},
            {"ts_code": "600206.SH", "name": "有研新材", "pct_chg": 3.0},
        ]
    }
    current = {
        "stocks": [
            {"ts_code": "601678.SH", "name": "滨化股份", "pct_chg": 5.0},
            {"ts_code": "600206.SH", "name": "有研新材", "pct_chg": 1.0},
        ]
    }

    summary = build_intraday_chain_summary(premarket, current, previous)

    assert "滨化股份 上升" in summary["previous_time_summary"]
    assert "有研新材 下降" in summary["previous_time_summary"]
