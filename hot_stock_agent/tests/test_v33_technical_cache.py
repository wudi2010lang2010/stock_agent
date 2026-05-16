import pandas as pd

from hot_stock_agent.agents.collectors import technical


def test_technical_snapshot_save_and_load_excludes_raw_ohlcv(tmp_path, monkeypatch):
    monkeypatch.setattr(technical, "technical_factor_path", lambda trade_date: tmp_path / f"{trade_date}.json")

    df = pd.DataFrame([
        {
            "ts_code": "000001.SZ",
            "rsi_6": 60,
            "macd": 1.2,
            "_ohlcv_df": pd.DataFrame([{"close": 10.0}]),
        }
    ])

    technical._save_technical_frame("factor_pro", "20260515", df)
    loaded = technical._load_technical_frame("factor_pro", "20260515", ["000001.SZ"])

    assert loaded is not None
    assert loaded.iloc[0]["ts_code"] == "000001.SZ"
    assert "_ohlcv_df" not in loaded.columns


def test_technical_snapshot_load_filters_candidate_pool(tmp_path, monkeypatch):
    monkeypatch.setattr(technical, "technical_daily_path", lambda trade_date: tmp_path / f"{trade_date}.json")

    df = pd.DataFrame([
        {"ts_code": "000001.SZ", "close": 10.0},
        {"ts_code": "000002.SZ", "close": 20.0},
    ])

    technical._save_technical_frame("daily", "20260515", df)
    loaded = technical._load_technical_frame("daily", "20260515", ["000002.SZ"])

    assert loaded is not None
    assert loaded["ts_code"].tolist() == ["000002.SZ"]
