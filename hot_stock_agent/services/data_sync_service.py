import os
import time
import threading
from datetime import datetime, timedelta
import pandas as pd
import tushare as ts
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.task_service import TaskService

class DataSyncService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duck_store = duckdb_store

    def _get_tushare_client(self):
        """
        实时获取 SQLite app_settings 中的 Tushare Token。
        若未配置，则尝试降级到环境变量。
        """
        token = ""
        with self.sqlite_store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM app_settings WHERE key = 'tushare_token'")
            row = cursor.fetchone()
            if row:
                token = row["value"].strip()
        
        if not token:
            token = os.environ.get("TUSHARE_TOKEN", "").strip()
            
        if not token:
            raise ValueError("TUSHARE_TOKEN 未配置，请先在系统设置中保存 Token！")
            
        # 设置 token 并初始化 pro_api
        ts.set_token(token)
        return ts.pro_api()

    def _get_token_from_settings(self) -> str:
        """从 SQLite app_settings 读取存储的真实 Token（未经脱敏）。"""
        with self.sqlite_store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM app_settings WHERE key = 'tushare_token'")
            row = cursor.fetchone()
            if row and row["value"]:
                return row["value"].strip()
        return ""

    def test_token(self, token: str) -> bool:
        """
        测试 Token 是否连通有效 (查询超轻量交易日历接口)
        """
        try:
            ts.set_token(token)
            pro = ts.pro_api()
            # 拉取 1 天交易日历来验证
            today = datetime.now().strftime("%Y%m%d")
            df = pro.trade_cal(exchange='', start_date=today, end_date=today)
            return df is not None and not df.empty
        except Exception as e:
            print(f"[DataSync] 连通性测试失败: {e}")
            return False

    def sync_historical_data(
        self, 
        task_id: str, 
        task_service: TaskService, 
        stop_event: threading.Event,
        start_date: str = None,
        end_date: str = None
    ):
        """
        历史行情增量同步核心逻辑 (交易日切片批量拉取)
        """
        # 1. 动态载入 Tushare 接口
        try:
            pro = self._get_tushare_client()
        except Exception as e:
            task_service.update_task_progress(task_id, 0, "failed", str(e))
            task_service.append_task_log(task_id, f"ERROR: {e}")
            return

        # 2. 确定增量断点日期范围 (start_date, end_date)
        sync_key = "daily_quotes_sync"
        if not start_date:
            with self.sqlite_store.get_conn() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT last_sync_date FROM sync_progress WHERE sync_key = ?", (sync_key,))
                row = cursor.fetchone()
                if row and row["last_sync_date"]:
                    # 从上一次同步日期的后一天开始
                    last_date_str = row["last_sync_date"]
                    try:
                        dt = datetime.strptime(last_date_str, "%Y%m%d")
                        start_date = (dt + timedelta(days=1)).strftime("%Y%m%d")
                    except ValueError:
                        start_date = "20260101"
                else:
                    # 默认从 2026-01-01 开始增量
                    start_date = "20260101"

        if not end_date:
            end_date = datetime.now().strftime("%Y%m%d")

        task_service.append_task_log(task_id, f"INFO: 同步时间段确认为: {start_date} 至 {end_date}")

        if start_date > end_date:
            task_service.update_task_progress(task_id, 100, "success")
            task_service.append_task_log(task_id, "SUCCESS: 已经是最新数据，无需增量同步。")
            return

        # 3. 获取该时间段内的全部交易日列表
        try:
            cal_df = pro.trade_cal(exchange='', start_date=start_date, end_date=end_date)
            from hot_stock_agent.services.trading_calendar_service import TradingCalendarService
            TradingCalendarService(self.sqlite_store).upsert_calendar_df(
                cal_df, start_date=start_date, end_date=end_date,
            )
            open_days_df = cal_df[cal_df["is_open"] == 1]
            trade_days = sorted(open_days_df["cal_date"].tolist())
        except Exception as e:
            msg = f"无法获取 Tushare 交易日历: {e}"
            task_service.update_task_progress(task_id, 0, "failed", msg)
            task_service.append_task_log(task_id, f"CRITICAL: {msg}")
            return

        total_days = len(trade_days)
        task_service.append_task_log(task_id, f"INFO: 合计需要增量同步 A 股交易日: {total_days} 天。")

        if total_days == 0:
            task_service.update_task_progress(task_id, 100, "success")
            task_service.append_task_log(task_id, "SUCCESS: 目标区间内无开盘日，同步已完成。")
            return

        # 4. 获取系统限速 QPM 配置
        qpm_limit = 60
        with self.sqlite_store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM app_settings WHERE key = 'qpm_limit'")
            row = cursor.fetchone()
            if row:
                try:
                    qpm_limit = int(row["value"])
                except Exception:
                    pass
        # 每次 API 调用的均摊等待时间
        delay_seconds = 60.0 / qpm_limit
        task_service.append_task_log(task_id, f"INFO: Tushare 限流阀设置: {qpm_limit} QPM，每次请求均摊延时 {delay_seconds:.2f} 秒。")

        # 记录同步开始状态到 SQLite
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.sqlite_store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO sync_progress (sync_key, start_date, end_date, last_sync_date, status, updated_at)
                VALUES (?, ?, ?, ?, 'running', ?)
            """, (sync_key, start_date, end_date, start_date, now_str))

        # 5. 循环对每一个交易日切片进行同步
        for index, d in enumerate(trade_days):
            # A. 优雅取消检测
            if task_service.is_task_cancelled(task_id) or stop_event.is_set():
                task_service.append_task_log(task_id, f"WARNING: 检测到同步任务被手动取消。当前成功断点已记录至 {d} 前夕。")
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                with self.sqlite_store.get_conn() as conn:
                    cursor = conn.cursor()
                    cursor.execute("""
                        UPDATE sync_progress 
                        SET status = 'paused', updated_at = ? 
                        WHERE sync_key = ?
                    """, (now_str, sync_key))
                # 注意：TaskRunner 会捕捉状态并在 update_task_progress 中自动处理为 interrupted 状态，这里只需要返回即可
                return

            task_service.append_task_log(task_id, f"⏳ 正在同步交易日 {d} ({index + 1}/{total_days})...")
            
            try:
                # B. 行情日线拉取
                time.sleep(delay_seconds)
                daily_df = pro.daily(trade_date=d)
                
                # C. 复权因子拉取
                time.sleep(delay_seconds)
                adj_df = pro.adj_factor(trade_date=d)
                
                # D. 每日指标拉取
                time.sleep(delay_seconds)
                basic_df = pro.daily_basic(trade_date=d)

            except Exception as api_err:
                msg = f"交易日 {d} 接口拉取失败: {api_err}，已在当前断点挂起。"
                task_service.update_task_progress(task_id, int((index) / total_days * 100), "failed", msg)
                task_service.append_task_log(task_id, f"ERROR: {msg}")
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                with self.sqlite_store.get_conn() as conn:
                    cursor = conn.cursor()
                    cursor.execute("""
                        UPDATE sync_progress 
                        SET status = 'failed', updated_at = ? 
                        WHERE sync_key = ?
                    """, (now_str, sync_key))
                return

            # E. 写入 DuckDB (在 Web 独占写锁下直接用 DuckDB conn 写入)
            try:
                # 获取 DuckDB 共享互斥写连接锁
                with self.duck_store.get_conn(write_mode=True) as conn:
                    # 1. 写入日线行情 (DELETE 增量覆盖模式防冲突)
                    if daily_df is not None and not daily_df.empty:
                        # 转换列名，匹配 daily_quotes 结构
                        daily_df = daily_df.rename(columns={"ts_code": "code"})
                        daily_df["change"] = daily_df["close"] - daily_df["pre_close"]
                        # 创建前复权占位列 (等同步完所有日期统一重算更新)
                        daily_df["open_qfq"] = daily_df["open"]
                        daily_df["high_qfq"] = daily_df["high"]
                        daily_df["low_qfq"] = daily_df["low"]
                        daily_df["close_qfq"] = daily_df["close"]
                        
                        cols = ["code", "trade_date", "open", "high", "low", "close", "pre_close", "change", "pct_chg", "vol", "amount", "open_qfq", "high_qfq", "low_qfq", "close_qfq"]
                        daily_to_save = daily_df[cols]
                        
                        conn.execute("DELETE FROM daily_quotes WHERE trade_date = ?", (d,))
                        # 将 DataFrame 注册为 DuckDB 的临时表插入
                        conn.execute("INSERT INTO daily_quotes SELECT * FROM daily_to_save")
                        
                    # 2. 写入复权因子
                    if adj_df is not None and not adj_df.empty:
                        adj_df = adj_df.rename(columns={"ts_code": "code"})
                        cols = ["code", "trade_date", "adj_factor"]
                        adj_to_save = adj_df[cols]
                        
                        conn.execute("DELETE FROM adj_factors WHERE trade_date = ?", (d,))
                        conn.execute("INSERT INTO adj_factors SELECT * FROM adj_to_save")
                        
                    # 3. 写入每日基本指标
                    if basic_df is not None and not basic_df.empty:
                        basic_df = basic_df.rename(columns={"ts_code": "code"})
                        cols = ["code", "trade_date", "turnover_rate", "pe", "pb", "total_share", "float_share", "total_mv", "circ_mv"]
                        basic_to_save = basic_df[cols]
                        
                        conn.execute("DELETE FROM daily_basic WHERE trade_date = ?", (d,))
                        conn.execute("INSERT INTO daily_basic SELECT * FROM basic_to_save")

            except Exception as db_err:
                msg = f"将交易日 {d} 写入行情库 DuckDB 异常: {db_err}"
                task_service.update_task_progress(task_id, int((index) / total_days * 100), "failed", msg)
                task_service.append_task_log(task_id, f"ERROR: {msg}")
                return

            # F. 保存单步成功断点并更新进度条
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with self.sqlite_store.get_conn() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE sync_progress 
                    SET last_sync_date = ?, updated_at = ? 
                    WHERE sync_key = ?
                """, (d, now_str, sync_key))

            progress_val = int((index + 1) / total_days * 100)
            task_service.update_task_progress(task_id, progress_val, "running")
            task_service.append_task_log(task_id, f"✅ 交易日 {d} 数据同步存盘成功 (行情: {len(daily_df)} 条, 因子: {len(adj_df)} 条)。")

        # 6. 数据同步完成，执行全市场前复权 QFQ 重算折算更新
        task_service.append_task_log(task_id, "⚙️ 正在对行情库执行全量前复权折算价格更新重算...")
        try:
            with self.duck_store.get_conn(write_mode=True) as conn:
                # 重新计算前复权价格
                conn.execute("""
                    WITH latest_adj AS (
                        SELECT code, adj_factor as latest_factor
                        FROM adj_factors a
                        WHERE trade_date = (
                            SELECT MAX(trade_date) FROM adj_factors b WHERE b.code = a.code
                        )
                    ),
                    factor_map AS (
                        SELECT f.code, f.trade_date, f.adj_factor, l.latest_factor
                        FROM adj_factors f
                        JOIN latest_adj l ON f.code = l.code
                    )
                    UPDATE daily_quotes
                    SET open_qfq = daily_quotes.open * factor_map.adj_factor / factor_map.latest_factor,
                        high_qfq = daily_quotes.high * factor_map.adj_factor / factor_map.latest_factor,
                        low_qfq = daily_quotes.low * factor_map.adj_factor / factor_map.latest_factor,
                        close_qfq = daily_quotes.close * factor_map.adj_factor / factor_map.latest_factor
                    FROM factor_map
                    WHERE daily_quotes.code = factor_map.code 
                      AND daily_quotes.trade_date = factor_map.trade_date
                """)
            task_service.append_task_log(task_id, "✨ 前复权 QFQ 价格重算全部完成！")
        except Exception as qfq_err:
            msg = f"前复权重算折算更新失败: {qfq_err}"
            task_service.append_task_log(task_id, f"WARNING: {msg}")
            # 不阻断成功，依然算做主链路成功，但记录警告

        # 7. 更新同步记录为已完成
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.sqlite_store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE sync_progress 
                SET status = 'completed', updated_at = ? 
                WHERE sync_key = ?
            """, (now_str, sync_key))

        task_service.append_task_log(task_id, "SUCCESS: 历史行情与每日基础指标增量同步全面完成！")
