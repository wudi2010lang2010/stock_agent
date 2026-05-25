"""纯逻辑测试 — ExitSignalEngine 所有信号类型的覆盖。"""
import pytest
from datetime import datetime

from hot_stock_agent.services.exit_signal_engine import evaluate_exit_signals


def _make_position(cost_price=10.0):
    return {"cost_price": cost_price}


def _make_strategy(**overrides):
    base = {
        "stop_loss_pct": -5.0,
        "target_profit_pct": 10.0,
        "trailing_trigger_pct": 5.0,
        "trailing_drawdown_pct": 1.5,
        "is_trailing_active": 0,
        "highest_price_since_open": None,
        "highest_profit_pct": 0.0,
        "trigger_status": "none",
    }
    base.update(overrides)
    return base


NOW = datetime(2026, 5, 25, 10, 30, 0)


class TestExitSignalEngine:
    def test_stop_loss_triggered(self):
        """成本 10，当前 9.5，止损 -5% → stop_loss + risk_drawdown_5。"""
        pos = _make_position(10.0)
        strat = _make_strategy(stop_loss_pct=-5.0)
        signals, updates = evaluate_exit_signals(pos, strat, 9.5, NOW)

        # 应同时触发 stop_loss 和 risk_drawdown_5
        types = {s["alert_type"] for s in signals}
        assert "stop_loss" in types, "应触发 stop_loss"
        assert "risk_drawdown_5" in types, "应触发 risk_drawdown_5"
        for s in signals:
            assert s["return_pct"] == -5.0
            assert s["trigger_price"] == 9.5
        # stop_loss severity 应为 critical
        sl = [s for s in signals if s["alert_type"] == "stop_loss"][0]
        assert sl["severity"] == "critical"

    def test_take_profit_triggered(self):
        """成本 10，当前 11，目标止盈 10% → take_profit。"""
        pos = _make_position(10.0)
        strat = _make_strategy(target_profit_pct=10.0)
        signals, updates = evaluate_exit_signals(pos, strat, 11.0, NOW)

        types = {s["alert_type"] for s in signals}
        assert "take_profit" in types, "应触发 take_profit"
        tp = [s for s in signals if s["alert_type"] == "take_profit"][0]
        assert tp["return_pct"] == 10.0
        assert tp["severity"] == "info"
        # 应同时激活移动止盈（10.0 >= 5.0）
        assert "trailing_activated" in types, "收益 >= trailing_trigger_pct 应激活移动止盈"
        assert updates.get("is_trailing_active") == 1
        assert updates.get("trigger_status") == "trailing_watch"

    def test_trailing_activated_first_time(self):
        """成本 10，当前 10.6，移动止盈 5% → 首次激活 trailing。"""
        pos = _make_position(10.0)
        strat = _make_strategy(trailing_trigger_pct=5.0)
        signals, updates = evaluate_exit_signals(pos, strat, 10.6, NOW)

        assert trailing_activated(signals), "应首次激活移动止盈"
        assert updates.get("is_trailing_active") == 1
        assert updates.get("trigger_status") == "trailing_watch"
        # 不应触发其他信号
        assert not any(s["alert_type"] in ("stop_loss", "take_profit") for s in signals)
        # 应更新最高价和最高收益
        assert updates.get("highest_price_since_open") == 10.6
        assert updates.get("highest_profit_pct") == 6.0

    def test_trailing_exit_warning_on_drawdown(self):
        """已激活移动止盈，最高收益 8%，当前收益 6%，回撤 2% > 1.5% → exit_warning。"""
        pos = _make_position(10.0)
        strat = _make_strategy(
            trailing_trigger_pct=5.0,
            trailing_drawdown_pct=1.5,
            is_trailing_active=1,
            highest_price_since_open=10.8,
            highest_profit_pct=8.0,
            trigger_status="trailing_watch",
        )
        signals, updates = evaluate_exit_signals(pos, strat, 10.6, NOW)

        assert trailing_exit_warning(signals), "应触发移动止盈回撤警告"
        tw = [s for s in signals if s["alert_type"] == "trailing_exit_warning"][0]
        assert tw["severity"] == "high"
        assert tw["return_pct"] == 6.0
        assert updates.get("trigger_status") == "exit_warning"
        # 不应触发其他信号
        assert not any(s["alert_type"] in ("stop_loss", "take_profit") for s in signals)

    def test_no_signal_on_small_move(self):
        """成本 10，当前 10.1（+1%），无信号。"""
        pos = _make_position(10.0)
        strat = _make_strategy()
        signals, updates = evaluate_exit_signals(pos, strat, 10.1, NOW)

        assert len(signals) == 0, "小幅波动不应触发任何信号"
        # 应更新最高价
        assert updates.get("highest_price_since_open") == 10.1
        assert updates.get("highest_profit_pct") == 1.0


# ── helpers ──

def trailing_activated(signals: list) -> bool:
    return any(s["alert_type"] == "trailing_activated" for s in signals)


def trailing_exit_warning(signals: list) -> bool:
    return any(s["alert_type"] == "trailing_exit_warning" for s in signals)
