from hot_stock_agent.agents import supervisor


def test_run_collectors_returns_structured_meta(monkeypatch):
    def fake_popularity(pool, trade_date, prev_date, prev_date2):
        return {"ths_hot": [{"ts_code": "000001.SZ"}], "dc_hot": None}

    def fake_capital_flow(pool, trade_date, prev_date, prev_date2):
        return {"moneyflow_dc": []}

    monkeypatch.setattr(supervisor, "_collect_popularity", fake_popularity)
    monkeypatch.setattr(supervisor, "_collect_capital_flow", fake_capital_flow)

    result = supervisor.run_collectors(
        ["000001.SZ"],
        trade_date="20260515",
        prev_date="20260514",
        prev_date2="20260513",
        include_concept=False,
        collector_order=[
            ("popularity", supervisor._collect_popularity),
            ("capital_flow", supervisor._collect_capital_flow),
        ],
    )

    assert "_meta" in result
    assert result["_meta"]["collectors"]["popularity"]["status"] == "success"
    assert result["_meta"]["collectors"]["popularity"]["elapsed_seconds"] >= 0
    assert result["_meta"]["collectors"]["popularity"]["datasets"]["ths_hot"]["status"] == "available"
    assert result["_meta"]["collectors"]["popularity"]["datasets"]["dc_hot"]["status"] == "missing"
    assert result["_meta"]["collectors"]["capital_flow"]["datasets"]["moneyflow_dc"]["status"] == "missing"
