"""P-1 premarket persistence tests."""
import json
import pandas as pd
from hot_stock_agent.services.premarket_persistence import (
    build_snapshot_id,
    build_snapshot_rows,
    _extract_reference_price,
)


def test_build_snapshot_id_unique_per_code_and_date():
    id1 = build_snapshot_id("20260522", "000001.SZ")
    id2 = build_snapshot_id("20260522", "000002.SZ")
    assert id1 != id2
    assert "20260522" in id1
    assert "000001.SZ" in id1


def test_build_snapshot_rows_maps_candidate_bucket_correctly():
    predictions = [
        {"ts_code": f"00000{i}.SZ", "name": f"T{i}", "total_score": 80 - i}
        for i in range(1, 21)
    ]
    rows = build_snapshot_rows(predictions[:3], "20260522", "run_1")
    assert rows[0]["candidate_bucket"] == "core_1_3"
    assert rows[0]["rank"] == 1

    rows_full = build_snapshot_rows(predictions, "20260522", "run_1")
    assert rows_full[3]["candidate_bucket"] == "backup_4_10"
    assert rows_full[10]["candidate_bucket"] == "watch_11_20"


def test_build_snapshot_rows_uses_trade_date_not_snapshot_date():
    rows = build_snapshot_rows(
        [{"ts_code": "000001.SZ", "name": "A", "total_score": 40}],
        "20260522", "run_1",
    )
    assert "trade_date" in rows[0]
    assert rows[0]["trade_date"] == "20260522"
    assert "snapshot_date" not in rows[0]


def test_extract_reference_price_from_daily_basic():
    df = pd.DataFrame([
        {"ts_code": "000001.SZ", "close": 10.5, "pre_close": 10.0},
    ])
    price = _extract_reference_price("000001.SZ", df)
    assert price == 10.5


def test_extract_reference_price_fallback_to_zero():
    price = _extract_reference_price("000001.SZ", None)
    assert price == 0.0


def test_build_snapshot_rows_keeps_trading_strategy_json():
    predictions = [{
        "ts_code": "000001.SZ",
        "name": "平安银行",
        "total_score": 88.0,
        "first_score": 80.0,
        "layer": "A",
        "reason_short": "放量突破",
        "concept_tags": ["金融科技"],
        "trading_strategy": {
            "entry_timing": "回踩承接",
            "take_profit": "冲高分批止盈",
            "stop_loss": "跌破关键支撑止损",
            "give_up_conditions": ["低开低走"],
        },
    }]

    rows = build_snapshot_rows(predictions, "20260523", "run_1")

    assert "trading_strategy_json" in rows[0]
    parsed = json.loads(rows[0]["trading_strategy_json"])
    assert "回踩承接" in parsed["entry_timing"]
