import json

from hot_stock_agent.services.trade_plan_generator import TradePlanGenerator


def _snap(*items):
    return [
        {
            "code": item.get("code", f"00000{i}.SZ"),
            "name": item.get("name", f"测试{i}"),
            "layer": item.get("layer", "A"),
            "reference_price": item.get("reference_price"),
        }
        for i, item in enumerate(items)
    ]


def test_layer_a_generates_entry_stop_target():
    snapshots = _snap({"layer": "A", "reference_price": 10.0})
    result = TradePlanGenerator().generate(snapshots)

    plan = json.loads(result[0]["trade_plan_json"])
    assert plan["entry"]["price_zone_low"] == 9.8
    assert plan["entry"]["price_zone_high"] == 10.2
    assert plan["take_profit"]["target_low"] == 11.0
    assert plan["take_profit"]["target_high"] == 11.5
    assert plan["stop_loss"]["hard_stop_price"] == 9.6


def test_layer_c_generates_conservative_target():
    snapshots = _snap({"layer": "C", "reference_price": 10.0})
    result = TradePlanGenerator().generate(snapshots)

    plan = json.loads(result[0]["trade_plan_json"])
    assert plan["take_profit"]["target_low"] == 10.6
    assert plan["stop_loss"]["hard_stop_price"] == 9.7


def test_null_reference_price_skips_plan():
    snapshots = _snap({"layer": "A", "reference_price": None})
    result = TradePlanGenerator().generate(snapshots)

    assert result[0]["trade_plan_json"] is None


def test_trade_plan_has_all_sections():
    snapshots = _snap({"layer": "B", "reference_price": 12.0})
    result = TradePlanGenerator().generate(snapshots)

    plan = json.loads(result[0]["trade_plan_json"])
    assert "entry" in plan
    assert "take_profit" in plan
    assert "stop_loss" in plan
    assert plan["entry"]["condition"]  # 不为空
    assert plan["entry"]["avoid"]  # 不为空


def test_layer_d_basic_plan():
    snapshots = _snap({"layer": "D", "reference_price": 8.0})
    result = TradePlanGenerator().generate(snapshots)

    plan = json.loads(result[0]["trade_plan_json"])
    assert plan["entry"]["price_zone_low"] == 7.84
    assert plan["entry"]["price_zone_high"] == 8.16
