"""P-3 盯盘服务集成测试 — ExitSignalEngine + PositionMonitorService 联动。"""
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
from datetime import datetime

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.position_monitor_service import PositionMonitorService
from hot_stock_agent.services.exit_strategy_service import (
    ensure_exit_strategy_for_position,
    get_exit_strategy,
)


def _seed_position(sqlite_store, position_id="pos_mon_1", code="009999.SZ",
                    name="盯盘测试", cost_price=10.0, quantity=1000):
    """写入一条 open 状态的持仓供盯盘测试。"""
    with sqlite_store.get_conn() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO positions (
                position_id, code, name, quantity, available_quantity,
                cost_price, current_price, status, opened_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?)
            """,
            (position_id, code, name, quantity, quantity,
             cost_price, cost_price, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )


def _fake_quotes_close(code, close_price):
    """创建模拟的腾讯行情 DataFrame。"""
    return pd.DataFrame([{
        "ts_code": code,
        "close": close_price,
        "name": "测试",
        "open": close_price * 0.99,
        "high": close_price * 1.02,
        "low": close_price * 0.98,
        "pre_close": close_price * 0.995,
        "vol": 1000000,
        "amount": close_price * 1000000,
    }])


class TestPositionMonitor:
    def test_take_profit_alert_written(self, tmp_path, monkeypatch):
        """行情价格达到目标止盈 → 写入 take_profit 提醒。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_position(sqlite_store)

        # 为目标持仓创建离场策略（目标止盈 5%，便于测试）
        with sqlite_store.get_conn() as conn:
            ensure_exit_strategy_for_position(conn, "pos_mon_1", {
                "stop_loss_pct": -5.0,
                "target_profit_pct": 5.0,
                "trailing_trigger_pct": 5.0,
                "trailing_drawdown_pct": 1.5,
            })

        # 模拟行情：当前价 10.6 → +6% > 5% 目标止盈
        monkeypatch.setattr(
            "hot_stock_agent.services.position_monitor_service.get_quotes",
            lambda codes: _fake_quotes_close("009999.SZ", 10.6),
        )

        service = PositionMonitorService(sqlite_store, duck_store)
        result = service.monitor_positions()

        assert result["positions_checked"] == 1
        assert result["data_status"] == "realtime"
        assert result["alerts_created"] >= 1, "应创建提醒"

        # 验证 alerts 表
        with sqlite_store.get_conn() as conn:
            alerts = conn.execute(
                "SELECT alert_type, severity, message, is_read FROM alerts WHERE position_id = 'pos_mon_1'"
            ).fetchall()
        alert_types = [a["alert_type"] for a in alerts]
        assert "take_profit" in alert_types, f"期望 take_profit, 得到 {alert_types}"

        # 验证持仓 current_price 已更新
        with sqlite_store.get_conn() as conn:
            pos = conn.execute(
                "SELECT current_price FROM positions WHERE position_id = 'pos_mon_1'"
            ).fetchone()
        assert pos["current_price"] == 10.6

    def test_connection_lost_on_failure(self, tmp_path, monkeypatch):
        """实时行情失败 → 只写 connection_lost，不更新当前价。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_position(sqlite_store)

        # 模拟行情失败
        def failing_quotes(codes):
            raise Exception("网络不可达")

        monkeypatch.setattr(
            "hot_stock_agent.services.position_monitor_service.get_quotes",
            failing_quotes,
        )

        service = PositionMonitorService(sqlite_store, duck_store)
        result = service.monitor_positions()

        assert result["data_status"] == "degraded"
        assert len(result["errors"]) > 0
        assert "网络不可达" in result["errors"][0]

        # 验证 connection_lost 提醒写入
        with sqlite_store.get_conn() as conn:
            alerts = conn.execute(
                "SELECT alert_type FROM alerts WHERE alert_type = 'connection_lost'"
            ).fetchall()
        assert len(alerts) >= 1, "应写入 connection_lost 提醒"

        # 验证持仓 current_price 未被更新（仍为成本价 10.0）
        with sqlite_store.get_conn() as conn:
            pos = conn.execute(
                "SELECT current_price FROM positions WHERE position_id = 'pos_mon_1'"
            ).fetchone()
        assert pos["current_price"] == 10.0, "行情失败不应更新当前价"

    def test_trailing_runtime_state_updated(self, tmp_path, monkeypatch):
        """行情触发移动止盈 → exit_strategies 运行态更新。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_position(sqlite_store)

        with sqlite_store.get_conn() as conn:
            ensure_exit_strategy_for_position(conn, "pos_mon_1", {
                "trailing_trigger_pct": 3.0,  # 3% 就激活，便于测试
                "trailing_drawdown_pct": 1.5,
            })

        # 模拟行情：当前价 10.4 → +4% > 3%
        monkeypatch.setattr(
            "hot_stock_agent.services.position_monitor_service.get_quotes",
            lambda codes: _fake_quotes_close("009999.SZ", 10.4),
        )

        service = PositionMonitorService(sqlite_store, duck_store)
        result = service.monitor_positions()

        assert result["alerts_created"] >= 1

        # 验证运行态字段
        with sqlite_store.get_conn() as conn:
            es = get_exit_strategy(conn, "pos_mon_1")
        assert es is not None
        assert es["is_trailing_active"] == 1, "移动止盈应已激活"
        assert es["trigger_status"] == "trailing_watch"
        assert es["highest_price_since_open"] == 10.4
        assert es["highest_profit_pct"] == 4.0

    def test_alert_dedup_does_not_increment_count(self, tmp_path, monkeypatch):
        """短时间重复触发同一类型告警 → 第二次 alerts_created 应为 0。"""
        sqlite_path = str(tmp_path / "web_system.db")
        duckdb_path = str(tmp_path / "quotes.duckdb")

        sqlite_store = SQLiteStore(sqlite_path)
        duck_store = DuckDBStore(duckdb_path)
        _seed_position(sqlite_store)

        with sqlite_store.get_conn() as conn:
            ensure_exit_strategy_for_position(conn, "pos_mon_1", {
                "target_profit_pct": 5.0,
            })

        # 第一次运行：10.6 → +6% > 5%，触发 take_profit
        monkeypatch.setattr(
            "hot_stock_agent.services.position_monitor_service.get_quotes",
            lambda codes: _fake_quotes_close("009999.SZ", 10.6),
        )
        service = PositionMonitorService(sqlite_store, duck_store)
        result1 = service.monitor_positions()
        assert result1["alerts_created"] >= 1, "第一次应创建提醒"

        # 第二次立即运行：同样价格，应被去重节流
        result2 = service.monitor_positions()
        assert result2["alerts_created"] == 0, f"第二次应被去重，实际: {result2['alerts_created']}"
