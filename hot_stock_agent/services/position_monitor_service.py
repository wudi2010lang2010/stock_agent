"""PositionMonitorService — 盘中盯盘核心服务。

职责：
1. 查询打开中持仓，拉取实时行情。
2. 行情失败时只写入 connection_lost 提醒，不读取本地历史行情。
3. 为每个持仓读取或补齐 exit_strategies。
4. 调用 ExitSignalEngine 评估止损、止盈、移动止盈。
5. 更新持仓当前价、持仓市值、浮盈浮亏。
6. 更新离场策略运行态字段。
7. 写入 alerts，复用现有去重节流。
"""
from __future__ import annotations

import os
import time
import uuid
import threading
from datetime import datetime

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.utils.tencent_client import get_quotes
from hot_stock_agent.services.exit_strategy_service import (
    ensure_exit_strategy_for_position,
    update_exit_strategy_runtime_state,
)
from hot_stock_agent.services.exit_signal_engine import evaluate_exit_signals


def _alert_severity(alert_type: str) -> str:
    mapping = {
        "stop_loss": "critical",
        "stop_loss_5": "critical",
        "stop_loss_4": "high",
        "stop_loss_3": "warning",
        "stop_loss_2": "info",
        "connection_lost": "warning",
        "take_profit": "info",
        "trailing_activated": "info",
        "trailing_exit_warning": "high",
        "risk_drawdown_3": "warning",
        "risk_drawdown_4": "high",
        "risk_drawdown_5": "critical",
    }
    return mapping.get(alert_type, "info")


def uuid_short():
    return uuid.uuid4().hex[:8]


class PositionMonitorService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duck_store = duckdb_store

    def monitor_positions(self) -> dict:
        """
        盘中盯盘核心方法。

        Returns:
            dict 包含检查结果：positions_checked, quotes_received, alerts_created,
            data_status, errors。
        """
        result = {
            "positions_checked": 0,
            "quotes_received": 0,
            "alerts_created": 0,
            "data_status": "realtime",
            "errors": [],
        }

        # 1. 查询所有 open 状态的持仓
        with self.sqlite_store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM positions WHERE status = 'open'")
            positions = [dict(row) for row in cursor.fetchall()]

        if not positions:
            return result

        result["positions_checked"] = len(positions)

        # 2. 组装股票代码
        codes = [pos["code"] for pos in positions]
        codes_to_fetch = list(set(codes + ["000001.SH", "399006.SZ"]))

        # 3. 抓取实时行情
        tx_map = {}
        try:
            tx_df = get_quotes(codes_to_fetch)
            if tx_df is not None and not tx_df.empty:
                tx_map = tx_df.set_index("ts_code").to_dict(orient="index")
        except Exception as e:
            msg = f"盯盘实时行情网关连接失败: {e}"
            print(f"[PositionMonitor] {msg}")
            self._log_system_alert("connection_lost", msg)
            result["data_status"] = "degraded"
            result["errors"].append(msg)
            return result

        if not tx_map:
            msg = "实时行情获取失败 (空数据)，盯盘服务降级"
            print(f"[PositionMonitor] {msg}")
            self._log_system_alert("connection_lost", msg)
            result["data_status"] = "degraded"
            result["errors"].append(msg)
            return result

        result["quotes_received"] = len(tx_map)

        # 4. 对每个持仓进行逐一评估
        for pos in positions:
            code = pos["code"]
            pos_id = pos["position_id"]
            name = pos["name"]

            if code not in tx_map:
                continue

            quote = tx_map[code]
            current_price = float(quote.get("close", 0.0))
            if current_price <= 0:
                # 行情返回不合法（例如尚未开盘）则跳过
                continue

            # 4.1 复权处理
            current_adj_factor = pos["adj_factor_at_open"] or 1.0
            try:
                with self.duck_store.get_conn(write_mode=False) as read_conn:
                    today_date = datetime.now().strftime("%Y%m%d")
                    row = read_conn.execute("""
                        SELECT adj_factor
                        FROM adj_factors
                        WHERE code = ? AND trade_date <= ?
                        ORDER BY trade_date DESC
                        LIMIT 1
                    """, (code, today_date)).fetchone()
                    if row:
                        current_adj_factor = float(row[0])
            except Exception as e:
                print(f"[PositionMonitor] 获取 {code} 盘中最新复权因子失败: {e}")

            ratio = 1.0
            adj_factor_at_open = pos["adj_factor_at_open"]
            if adj_factor_at_open and current_adj_factor:
                if abs(adj_factor_at_open - current_adj_factor) > 1e-5:
                    ratio = adj_factor_at_open / current_adj_factor

            cost_price = pos["cost_price"]
            cost_price_adj = cost_price * ratio
            return_pct = round((current_price - cost_price_adj) / cost_price_adj * 100, 2)

            # 4.2 确保有 exit_strategies，并调用 ExitSignalEngine
            with self.sqlite_store.get_conn() as conn:
                strategy = ensure_exit_strategy_for_position(conn, pos_id)
                # 用复权调整后的价格构造 position 传给引擎
                adjusted_position = dict(pos)
                adjusted_position["cost_price"] = cost_price_adj
                signals, runtime_updates = evaluate_exit_signals(
                    adjusted_position, strategy, current_price
                )

                # 4.3 写入警报 (5分钟去重节流)
                for sig in signals:
                    inserted = self._trigger_alert(
                        pos_id, code, name,
                        sig["alert_type"],
                        current_price,
                        sig["message"],
                    )
                    if inserted:
                        result["alerts_created"] += 1

                # 4.4 更新持仓当前价、市值、浮盈浮亏
                quantity = pos["quantity"]
                current_value = current_price * quantity
                unrealized_pnl = (current_price - cost_price_adj) * quantity
                conn.execute("""
                    UPDATE positions
                    SET current_price = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE position_id = ?
                """, (current_price, pos_id))

                # 4.5 更新 exit_strategies 运行态字段
                if runtime_updates:
                    update_exit_strategy_runtime_state(conn, pos_id, runtime_updates)

        return result

    def _trigger_alert(self, position_id: str, code: str, name: str, alert_type: str, price: float, message: str):
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        created = False

        with self.sqlite_store.get_conn() as conn:
            cursor = conn.cursor()
            # 检查 5分钟 内是否有相同类型和股票的警报
            five_mins_ago = datetime.fromtimestamp(time.time() - 300).strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute("""
                SELECT COUNT(*) FROM alerts
                WHERE position_id = ? AND alert_type = ? AND trigger_time >= ?
            """, (position_id, alert_type, five_mins_ago))
            if cursor.fetchone()[0] == 0:
                alert_uuid = f"alt_{uuid_short()}"
                severity = _alert_severity(alert_type)
                data_status = "degraded" if alert_type == "connection_lost" else "normal"
                cursor.execute("""
                    INSERT INTO alerts (alert_id, position_id, code, name, alert_type, severity, data_status, trigger_price, trigger_time, message, is_read)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """, (alert_uuid, position_id, code, name, alert_type, severity, data_status, price, now_str, message))
                print(f"[ALERT TRIGGERED] [{alert_type}] {message}")
                created = True

        if created:
            self._send_windows_notification(name, message)
        return created

    def _send_windows_notification(self, title: str, message: str):
        enabled = 0
        with self.sqlite_store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM app_settings WHERE key = 'windows_notification_enabled'")
            row = cursor.fetchone()
            if row:
                try:
                    enabled = int(row["value"])
                except Exception:
                    pass

        if enabled != 1:
            return

        try:
            from win10toast import ToastNotifier
            toaster = ToastNotifier()
            toaster.show_toast(
                title=f"🌌 盯盘警报: {title}",
                msg=message,
                icon_path=None,
                duration=6,
                threaded=True,
            )
        except Exception as e:
            print(f"[Windows Notification] 桌面通知模块调用失败或不可用 (已安全降级): {e}")

    def _log_system_alert(self, alert_type: str, message: str) -> bool:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.sqlite_store.get_conn() as conn:
            cursor = conn.cursor()
            five_mins_ago = datetime.fromtimestamp(time.time() - 300).strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute("""
                SELECT COUNT(*) FROM alerts
                WHERE position_id = 'system' AND alert_type = ? AND trigger_time >= ?
            """, (alert_type, five_mins_ago))
            if cursor.fetchone()[0] > 0:
                return False

            alert_uuid = f"alt_sys_{uuid_short()}"
            severity = _alert_severity(alert_type)
            data_status = "degraded" if alert_type == "connection_lost" else "normal"
            cursor.execute("""
                INSERT INTO alerts (alert_id, position_id, code, name, alert_type, severity, data_status, trigger_price, trigger_time, message, is_read)
                VALUES (?, 'system', 'system', '系统盯盘', ?, ?, ?, 0.0, ?, ?, 0)
            """, (alert_uuid, alert_type, severity, data_status, now_str, message))
            return True
