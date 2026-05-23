import os
import time
import uuid
import threading
from datetime import datetime


def _alert_severity(alert_type: str) -> str:
    mapping = {
        "stop_loss_5": "critical",
        "stop_loss_4": "high",
        "stop_loss_3": "warning",
        "stop_loss_2": "info",
        "connection_lost": "warning",
        "take_profit": "info",
    }
    return mapping.get(alert_type, "info")
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.utils.tencent_client import get_quotes

def uuid_short():
    return uuid.uuid4().hex[:8]

class PositionMonitorService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duck_store = duckdb_store

    def monitor_positions(self):
        """
        盘中盯盘核心方法。从 SQLite 获取 open 状态持仓，
        调用腾讯实时报价抓取最新价格，对比开仓复权因子处理除权平滑，
        若触及防线 (-3%, -4%, -5%) 自动产生警报并安全写入 alerts 表，
        且安全支持可选的 Windows 桌面通知。
        """
        # 1. 查询所有 open 状态的持仓
        with self.sqlite_store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM positions WHERE status = 'open'")
            positions = [dict(row) for row in cursor.fetchall()]
            
        if not positions:
            return
            
        # 2. 组装股票代码
        codes = [pos["code"] for pos in positions]
        # 添加大盘指数方便大盘环境监控
        codes_to_fetch = list(set(codes + ["000001.SH", "399006.SZ"]))
        
        # 3. 抓取实时行情
        tx_map = {}
        try:
            tx_df = get_quotes(codes_to_fetch)
            if tx_df is not None and not tx_df.empty:
                tx_map = tx_df.set_index("ts_code").to_dict(orient="index")
        except Exception as e:
            print(f"[PositionMonitor] 抓取腾讯实时行情失败: {e}，触发提醒降级防线。")
            self._log_system_alert("connection_lost", f"盯盘实时行情网关连接失败: {e}")
            return
            
        if not tx_map:
            print("[PositionMonitor] 实时行情数据为空，可能限速或无网络，触发提醒降级。")
            self._log_system_alert("connection_lost", "实时行情获取失败 (空数据)，盯盘服务降级")
            return
            
        # 4. 对每个持仓进行逐一评估与复权因子计算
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
                
            # 4.1 获取最新可用复权因子并处理除权息
            current_adj_factor = pos["adj_factor_at_open"] or 1.0
            try:
                # 在 Web 全局唯一的写连接上安全读取 DuckDB (只读，用 DuckDBStore._lock 保护)
                with DuckDBStore._lock:
                    today_date = datetime.now().strftime("%Y%m%d")
                    cursor_duck = self.duck_store.conn.execute("""
                        SELECT adj_factor 
                        FROM adj_factors 
                        WHERE code = ? AND trade_date <= ? 
                        ORDER BY trade_date DESC 
                        LIMIT 1
                    """, (code, today_date))
                    row = cursor_duck.fetchone()
                    if row:
                        current_adj_factor = float(row[0])
            except Exception as e:
                # 即使查不到，也不报错崩溃，平滑降级
                print(f"[PositionMonitor] 获取 {code} 盘中最新复权因子失败: {e}")
                
            # 计算折算比例
            ratio = 1.0
            adj_factor_at_open = pos["adj_factor_at_open"]
            if adj_factor_at_open and current_adj_factor:
                if abs(adj_factor_at_open - current_adj_factor) > 1e-5:
                    ratio = adj_factor_at_open / current_adj_factor
                    
            cost_price = pos["cost_price"]
            cost_price_adj = cost_price * ratio
            
            # 计算最新收益率
            return_pct = round((current_price - cost_price_adj) / cost_price_adj * 100, 2)
            
            # 4.2 硬核防守纪律判定 (-3%, -4%, -5%)
            alert_type = None
            alert_msg = None
            
            if return_pct <= -5.0:
                alert_type = "stop_loss_5"
                alert_msg = f"持仓【{name}】已触及 -5% 终极纪律防线！现价 {current_price:.2f} 元，折算成本 {cost_price_adj:.2f} 元，浮亏 {return_pct:.2f}%。"
            elif return_pct <= -4.0:
                alert_type = "stop_loss_4"
                alert_msg = f"持仓【{name}】逼近 -5% 纪律防线，强风险提示！现价 {current_price:.2f} 元，折算成本 {cost_price_adj:.2f} 元，浮亏 {return_pct:.2f}%。"
            elif return_pct <= -3.0:
                alert_type = "stop_loss_3"
                alert_msg = f"持仓【{name}】亏损达 -3% 警戒线，进入预警，严禁补仓摊平！现价 {current_price:.2f} 元，折算成本 {cost_price_adj:.2f} 元，浮亏 {return_pct:.2f}%。"
                
            # 4.3 写入警报 (做 5分钟 节流限制)
            if alert_type and alert_msg:
                self._trigger_alert(pos_id, code, name, alert_type, current_price, alert_msg)
                
            # 4.4 实时更新 positions 表的当前最新价格
            with self.sqlite_store.get_conn() as conn:
                cursor_sql = conn.cursor()
                cursor_sql.execute("""
                    UPDATE positions 
                    SET current_price = ? 
                    WHERE position_id = ?
                """, (current_price, pos_id))
                
    def _trigger_alert(self, position_id: str, code: str, name: str, alert_type: str, price: float, message: str):
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        with self.sqlite_store.get_conn() as conn:
            cursor = conn.cursor()
            # 检查 5分钟 内是否有相同类型和股票的警报
            five_mins_ago = datetime.fromtimestamp(time.time() - 300).strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute("""
                SELECT COUNT(*) FROM alerts 
                WHERE position_id = ? AND alert_type = ? AND trigger_time >= ?
            """, (position_id, alert_type, five_mins_ago))
            if cursor.fetchone()[0] > 0:
                return # 5分钟内已警报过，防止刷屏
                
            # 插入警报
            alert_uuid = f"alt_{uuid_short()}"
            severity = _alert_severity(alert_type)
            data_status = "degraded" if alert_type == "connection_lost" else "normal"
            cursor.execute("""
                INSERT INTO alerts (alert_id, position_id, code, name, alert_type, severity, data_status, trigger_price, trigger_time, message, is_read)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """, (alert_uuid, position_id, code, name, alert_type, severity, data_status, price, now_str, message))
            print(f"[ALERT TRIGGERED] [{alert_type}] {message}")
            
        # 尝试发送 Windows 桌面通知
        self._send_windows_notification(name, message)
        
    def _send_windows_notification(self, title: str, message: str):
        # 检查是否启用了 Windows 原生通知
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
            
        # 安全降级防线：如果 win10toast 不存在或发生任何 OS 异常，通过 try-except 完美吞掉，绝不卡死盯盘主线程
        try:
            from win10toast import ToastNotifier
            toaster = ToastNotifier()
            toaster.show_toast(
                title=f"🌌 盯盘警报: {title}",
                msg=message,
                icon_path=None,
                duration=6,
                threaded=True
            )
        except Exception as e:
            # 吞掉异常并做日志提示，保障盯盘流畅度
            print(f"[Windows Notification] 桌面通知模块调用失败或不可用 (已安全降级): {e}")

    def _log_system_alert(self, alert_type: str, message: str):
        # 系统级警报 (例如行情断开)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.sqlite_store.get_conn() as conn:
            cursor = conn.cursor()
            # 5分钟内防止对 connection_lost 重复插入
            five_mins_ago = datetime.fromtimestamp(time.time() - 300).strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute("""
                SELECT COUNT(*) FROM alerts 
                WHERE position_id = 'system' AND alert_type = ? AND trigger_time >= ?
            """, (alert_type, five_mins_ago))
            if cursor.fetchone()[0] > 0:
                return
                
            alert_uuid = f"alt_sys_{int(time.time())}"
            severity = _alert_severity(alert_type)
            data_status = "degraded" if alert_type == "connection_lost" else "normal"
            cursor.execute("""
                INSERT INTO alerts (alert_id, position_id, code, name, alert_type, severity, data_status, trigger_price, trigger_time, message, is_read)
                VALUES (?, 'system', 'system', '系统盯盘', ?, ?, ?, 0.0, ?, ?, 0)
            """, (alert_uuid, alert_type, severity, data_status, now_str, message))
