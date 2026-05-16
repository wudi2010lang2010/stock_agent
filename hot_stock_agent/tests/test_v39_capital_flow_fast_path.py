import pandas as pd

from hot_stock_agent.agents.collectors import capital_flow, market_context
from hot_stock_agent.agents import supervisor


def test_capital_flow_uses_injected_north_flow(monkeypatch):
    calls = {"north": 0}
    north = {"hgt": [1.0], "sgt": [2.0]}

    monkeypatch.setattr(
        "hot_stock_agent.utils.ths_client.get_north_flow",
        lambda: calls.__setitem__("north", calls["north"] + 1) or None,
    )
    monkeypatch.setattr(capital_flow.tc, "get_moneyflow_dc_no_retry", lambda trade_date: None, raising=False)
    monkeypatch.setattr(capital_flow.tc, "get_margin_change", lambda prev_date2, prev_date: None)
    monkeypatch.setattr("hot_stock_agent.utils.akshare_client.get_stock_fund_flow", lambda code: None)

    result = capital_flow.collect(["000001.SZ"], "20260515", "20260514", "20260513", north_flow=north)

    assert calls["north"] == 0
    assert result["north_flow"] == north


def test_market_context_uses_injected_north_flow(monkeypatch):
    calls = {"north": 0}
    north = {"hgt": [1.0], "sgt": [2.0]}

    monkeypatch.setattr(
        "hot_stock_agent.utils.ths_client.get_north_flow",
        lambda: calls.__setitem__("north", calls["north"] + 1) or None,
    )
    monkeypatch.setattr(market_context.tc, "get_daily_info", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_limit_list_d_all", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_dc_concept", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_index_daily", lambda ts_code, trade_date: None)
    monkeypatch.setattr("hot_stock_agent.utils.iwencai_client.get_top_sectors", lambda n: [])

    ctx = market_context.collect(["000001.SZ"], "20260515", north_flow=north)

    assert calls["north"] == 0
    assert ctx.north_flow_total == 3.0


def test_capital_flow_uses_no_retry_and_configured_backup_limit(monkeypatch):
    calls = {"no_retry": 0, "backup": []}

    monkeypatch.setattr(
        capital_flow.tc,
        "get_moneyflow_dc_no_retry",
        lambda trade_date: calls.__setitem__("no_retry", calls["no_retry"] + 1) or None,
        raising=False,
    )
    monkeypatch.setattr(capital_flow.tc, "get_margin_change", lambda prev_date2, prev_date: None)
    monkeypatch.setattr(capital_flow.settings, "CAPITAL_FLOW_BACKUP_FUND_FLOW_MAX", 1, raising=False)
    monkeypatch.setattr(capital_flow.settings, "CAPITAL_FLOW_BACKUP_FUND_FLOW_TIMEOUT", 1.0, raising=False)
    monkeypatch.setattr("hot_stock_agent.utils.baostock_client._run_with_timeout", lambda fn, timeout, code: fn(code))

    def fake_fund_flow(code):
        calls["backup"].append(code)
        return pd.DataFrame([{"ts_code": code, "net_amount": 100.0}])

    monkeypatch.setattr("hot_stock_agent.utils.akshare_client.get_stock_fund_flow", fake_fund_flow)

    result = capital_flow.collect(
        ["000001.SZ", "000002.SZ"],
        "20260515",
        "20260514",
        "20260513",
        north_flow={"hgt": [0], "sgt": [0]},
    )

    assert calls["no_retry"] == 1
    assert calls["backup"] == ["000001.SZ"]
    assert len(result["moneyflow_dc"]) == 1


def test_run_collectors_fetches_north_flow_once_for_capital_and_market(monkeypatch):
    calls = {"north": 0}
    north = {"hgt": [1.0], "sgt": [2.0]}

    monkeypatch.setattr(
        "hot_stock_agent.utils.ths_client.get_north_flow",
        lambda: calls.__setitem__("north", calls["north"] + 1) or north,
    )
    monkeypatch.setattr(supervisor, "_collect_popularity", lambda *args: {})
    monkeypatch.setattr(supervisor, "_collect_technical", lambda *args: {})
    monkeypatch.setattr(supervisor, "_collect_institutional", lambda *args: {})
    monkeypatch.setattr(
        supervisor,
        "_collect_capital_flow",
        lambda pool, trade_date, prev_date, prev_date2, north_flow=None: {"north_flow": north_flow},
    )
    monkeypatch.setattr(
        supervisor,
        "_collect_market_context",
        lambda pool, trade_date, prev_date, prev_date2, north_flow=None: {"north_flow": north_flow},
    )

    result = supervisor.run_collectors(["000001.SZ"], "20260515", "20260514", "20260513", include_concept=False)

    assert calls["north"] == 1
    assert result["capital_flow"]["north_flow"] == north
    assert result["market_context"]["north_flow"] == north
