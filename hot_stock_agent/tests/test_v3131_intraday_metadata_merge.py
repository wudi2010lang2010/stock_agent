from hot_stock_agent.scripts.run_intraday_check import (
    build_premarket_stock_map,
    merge_premarket_metadata,
)


def test_build_premarket_stock_map_uses_ts_code_key():
    report_data = {
        "predictions": [
            {"ts_code": "002407.SZ", "name": "多氟多", "rank": 2},
            {"ts_code": "002421.SZ", "name": "达实智能", "rank": 3},
        ]
    }

    result = build_premarket_stock_map(report_data)

    assert result["002407.SZ"]["name"] == "多氟多"
    assert result["002421.SZ"]["rank"] == 3


def test_merge_premarket_metadata_keeps_realtime_price_fields():
    realtime = {
        "ts_code": "002407.SZ",
        "name": "多氟多",
        "close": 38.18,
        "pct_chg": 4.69,
        "amount": 8938000000,
        "turnover_rate": 21.75,
        "volume_ratio": 3.17,
    }
    premarket = {
        "rank": 2,
        "ts_code": "002407.SZ",
        "name": "多氟多",
        "total_score": 27.2,
        "dimensions": {"technical": 82, "capital_flow": 76},
        "sector_name": "氟化工",
        "risk_level": "低",
        "risk_flags": [],
        "reason_short": "技术放量，资金承接",
        "tag": "强势",
        "concept_tags": ["氟化工", "新能源"],
    }

    result = merge_premarket_metadata(realtime, premarket)

    assert result["close"] == 38.18
    assert result["pct_chg"] == 4.69
    assert result["rank"] == 2
    assert result["dimensions"]["technical"] == 82
    assert result["sector_name"] == "氟化工"
    assert result["risk_level"] == "低"
    assert result["reason_short"] == "技术放量，资金承接"
    assert result["concept_tags"] == ["氟化工", "新能源"]
