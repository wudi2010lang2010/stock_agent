from hot_stock_agent.agents.processors.news_risk_adjuster import apply_news_risk_adjustment


def test_apply_news_risk_adjustment_penalizes_and_reranks():
    predictions = [
        {"rank": 1, "ts_code": "000001.SZ", "name": "高风险", "total_score": 40.0, "risk_flags": [], "raw": {}},
        {"rank": 2, "ts_code": "000002.SZ", "name": "低风险", "total_score": 35.0, "risk_flags": [], "raw": {}},
    ]
    risks = {
        "000001.SZ": [
            {"risk": "监管风险", "title": "监管问询"},
            {"risk": "减持风险", "title": "股东减持"},
        ]
    }

    adjusted = apply_news_risk_adjustment(predictions, risks)

    assert adjusted[0]["ts_code"] == "000002.SZ"
    assert adjusted[1]["ts_code"] == "000001.SZ"
    assert adjusted[1]["news_risk_penalty"] == 11.0
    assert "监管风险" in adjusted[1]["risk_flags"]
    assert adjusted[0]["rank"] == 1
    assert adjusted[0].get("trading_strategy")
