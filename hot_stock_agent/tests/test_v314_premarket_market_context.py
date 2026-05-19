from hot_stock_agent.agents import supervisor


def test_collect_market_context_uses_prev_date_for_premarket_basis(monkeypatch):
    captured = {}

    def fake_collect(pool, trade_date, north_flow=None):
        captured["trade_date"] = trade_date
        from hot_stock_agent.models.state import MarketContext

        return MarketContext(trade_date="20260519", data_basis_date=trade_date)

    monkeypatch.setattr(
        "hot_stock_agent.agents.collectors.market_context.collect",
        fake_collect,
    )

    result = supervisor._collect_market_context(
        ["000001.SZ"],
        "20260519",
        "20260518",
        "20260515",
        north_flow={},
        basis_date="20260518",
        basis_label="上一交易日收盘",
    )

    assert captured["trade_date"] == "20260518"
    assert result.trade_date == "20260519"
    assert result.data_basis_date == "20260518"
    assert result.data_basis_label == "上一交易日收盘"
