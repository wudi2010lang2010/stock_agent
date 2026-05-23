import os
import json
from datetime import datetime, timedelta
from hot_stock_agent.storage.duckdb_store import DuckDBStore

class BacktestService:
    def __init__(self, duckdb_store: DuckDBStore):
        self.duck_store = duckdb_store

    def recompute_strategy_memory(self) -> dict:
        """
        重算策略记忆 (前向表现收益回测)
        1. 遍历 strategy_snapshots 里的所有 (trade_date, code) 记录
        2. 查询 daily_quotes 中 trade_date >= trade_date 的可用前复权收盘价序列 (按 trade_date 升序)
        3. 依据可用交易日数量计算 1d/3d/5d/10d 的收益与 status。
        4. 结果更新回 strategy_outcomes 中。
        """
        # A. 查询所有已有的 snapshots 记录
        try:
            with self.duck_store.get_conn(write_mode=True) as conn:
                snapshots = conn.execute("""
                    SELECT snapshot_id, trade_date, code, name
                    FROM strategy_snapshots
                """).fetchall()
        except Exception as e:
            return {"status": "error", "processed": 0, "message": f"查询盘前决策快照数据异常: {e}"}

        if not snapshots:
            return {"status": "success", "processed": 0, "message": "暂无盘前决策快照数据，无需重算。"}

        processed_count = 0
        updated_at_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # B. 逐条计算前向表现
        with self.duck_store.get_conn(write_mode=True) as conn:
            for snap_id, snap_date, code, name in snapshots:
                try:
                    # 查询该股在 trade_date 之后的所有前复权收盘价记录
                    quotes = conn.execute("""
                        SELECT trade_date, close_qfq 
                        FROM daily_quotes 
                        WHERE code = ? AND trade_date >= ? 
                        ORDER BY trade_date ASC
                    """, (code, snap_date)).fetchall()
                except Exception as quote_err:
                    print(f"[BacktestService] 获取 {code} 在 {snap_date} 的日线价格出错: {quote_err}")
                    continue
                
                if not quotes:
                    # 如果行情库中查不到任何未来价格数据，全部设为 pending
                    conn.execute("""
                        INSERT OR REPLACE INTO strategy_outcomes (
                            snapshot_id, code, pnl_1d, pnl_3d, pnl_5d, pnl_10d, 
                            status_1d, status_3d, status_5d, status_10d, updated_at
                        ) VALUES (?, ?, NULL, NULL, NULL, NULL, 'pending', 'pending', 'pending', 'pending', ?)
                    """, (snap_id, code, updated_at_str))
                    processed_count += 1
                    continue
                
                # 序列第一天即快照基准日
                p0 = float(quotes[0][1]) if quotes[0][1] is not None else None
                length = len(quotes)
                
                pnl_1d, pnl_3d, pnl_5d, pnl_10d = None, None, None, None
                status_1d, status_3d, status_5d, status_10d = 'pending', 'pending', 'pending', 'pending'
                
                if p0 is not None and p0 > 0:
                    # 1d
                    if length > 1:
                        p1 = quotes[1][1]
                        if p1 is not None:
                            pnl_1d = (float(p1) - p0) / p0
                            status_1d = 'completed'
                    # 3d
                    if length > 3:
                        p3 = quotes[3][1]
                        if p3 is not None:
                            pnl_3d = (float(p3) - p0) / p0
                            status_3d = 'completed'
                    # 5d
                    if length > 5:
                        p5 = quotes[5][1]
                        if p5 is not None:
                            pnl_5d = (float(p5) - p0) / p0
                            status_5d = 'completed'
                    # 10d
                    if length > 10:
                        p10 = quotes[10][1]
                        if p10 is not None:
                            pnl_10d = (float(p10) - p0) / p0
                            status_10d = 'completed'
                
                # 保存/更新至 strategy_outcomes
                conn.execute("""
                    INSERT OR REPLACE INTO strategy_outcomes (
                        snapshot_id, code, pnl_1d, pnl_3d, pnl_5d, pnl_10d, 
                        status_1d, status_3d, status_5d, status_10d, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    snap_id, code, pnl_1d, pnl_3d, pnl_5d, pnl_10d, 
                    status_1d, status_3d, status_5d, status_10d, updated_at_str
                ))
                processed_count += 1
                
        return {"status": "success", "processed": processed_count, "message": f"成功重算并同步策略记忆 outcomes 共 {processed_count} 条记录。"}

    def get_statistics(self, time_frame: str = 'all') -> dict:
        """
        计算策略记忆的多维度统计结果 (综合胜率、平均收益与题材/候选层归因)
        time_frame: '1w' (近7天), '1m' (近30天), '1y' (近1年), 'all' (全部)
        """
        with self.duck_store.get_conn(write_mode=False) as conn:
            return self._get_statistics_inner(conn, time_frame)

    def _get_statistics_inner(self, conn, time_frame: str = 'all') -> dict:
        date_filter = ""
        if time_frame in ('1w', '1m', '1y'):
            days = 7 if time_frame == '1w' else (30 if time_frame == '1m' else 365)
            cutoff_date = (datetime.now() - timedelta(days=days)).strftime("%Y%m%d")
            date_filter = f"WHERE s.trade_date >= '{cutoff_date}'"
            
        # 1. 综合胜率与平均收益率 (只统计各自状态为 completed 的记录，物理屏蔽 pending 污染)
        summary_query = f"""
            SELECT 
                COUNT(CASE WHEN o.status_1d = 'completed' THEN 1 END) as count_1d,
                SUM(CASE WHEN o.status_1d = 'completed' AND o.pnl_1d > 0 THEN 1 ELSE 0 END) as win_1d,
                AVG(CASE WHEN o.status_1d = 'completed' THEN o.pnl_1d END) as avg_pnl_1d,
                
                COUNT(CASE WHEN o.status_3d = 'completed' THEN 1 END) as count_3d,
                SUM(CASE WHEN o.status_3d = 'completed' AND o.pnl_3d > 0 THEN 1 ELSE 0 END) as win_3d,
                AVG(CASE WHEN o.status_3d = 'completed' THEN o.pnl_3d END) as avg_pnl_3d,
                
                COUNT(CASE WHEN o.status_5d = 'completed' THEN 1 END) as count_5d,
                SUM(CASE WHEN o.status_5d = 'completed' AND o.pnl_5d > 0 THEN 1 ELSE 0 END) as win_5d,
                AVG(CASE WHEN o.status_5d = 'completed' THEN o.pnl_5d END) as avg_pnl_5d,
                
                COUNT(CASE WHEN o.status_10d = 'completed' THEN 1 END) as count_10d,
                SUM(CASE WHEN o.status_10d = 'completed' AND o.pnl_10d > 0 THEN 1 ELSE 0 END) as win_10d,
                AVG(CASE WHEN o.status_10d = 'completed' THEN o.pnl_10d END) as avg_pnl_10d
            FROM strategy_outcomes o
            JOIN strategy_snapshots s ON o.snapshot_id = s.snapshot_id AND o.code = s.code
            {date_filter}
        """
        
        try:
            summary_row = conn.execute(summary_query).fetchone()
        except Exception as e:
            print(f"[BacktestService] 查询 outcomes 汇总统计异常: {e}")
            summary_row = [0] * 12
        
        # 格式化综合数据
        def calc_metrics(count, win, avg_val):
            if count and count > 0:
                return {
                    "count": int(count),
                    "win_rate": float(win) / count,
                    "avg_pnl": float(avg_val) if avg_val is not None else 0.0
                }
            return {"count": 0, "win_rate": 0.0, "avg_pnl": 0.0}
            
        metrics = {
            "1d": calc_metrics(summary_row[0], summary_row[1], summary_row[2]),
            "3d": calc_metrics(summary_row[3], summary_row[4], summary_row[5]),
            "5d": calc_metrics(summary_row[6], summary_row[7], summary_row[8]),
            "10d": calc_metrics(summary_row[9], summary_row[10], summary_row[11]),
        }
        
        # 2. 按题材归因 (Theme Attribution)
        theme_query = f"""
            SELECT 
                s.theme,
                COUNT(*) as total_samples,
                COUNT(CASE WHEN o.status_3d = 'completed' THEN 1 END) as count_3d,
                SUM(CASE WHEN o.status_3d = 'completed' AND o.pnl_3d > 0 THEN 1 ELSE 0 END) as win_3d,
                AVG(CASE WHEN o.status_3d = 'completed' THEN o.pnl_3d END) as avg_pnl_3d
            FROM strategy_snapshots s
            LEFT JOIN strategy_outcomes o ON s.snapshot_id = o.snapshot_id AND s.code = o.code
            {date_filter}
            GROUP BY s.theme
            HAVING total_samples > 0
            ORDER BY total_samples DESC
            LIMIT 15
        """
        try:
            theme_rows = conn.execute(theme_query).fetchall()
        except Exception as e:
            print(f"[BacktestService] 查询题材归因异常: {e}")
            theme_rows = []
            
        theme_attrib = []
        for r in theme_rows:
            theme, total, count3, win3, avg3 = r
            win_rate_3d = float(win3) / count3 if count3 and count3 > 0 else 0.0
            theme_attrib.append({
                "theme": theme or "未分类题材",
                "samples": int(total),
                "completed_3d": int(count3) if count3 else 0,
                "win_rate_3d": win_rate_3d,
                "avg_pnl_3d": float(avg3) if avg3 is not None else 0.0
            })
            
        # 3. 按候选层级归因 (Layer Attribution)
        layer_query = f"""
            SELECT 
                s.layer,
                COUNT(*) as total_samples,
                COUNT(CASE WHEN o.status_3d = 'completed' THEN 1 END) as count_3d,
                SUM(CASE WHEN o.status_3d = 'completed' AND o.pnl_3d > 0 THEN 1 ELSE 0 END) as win_3d,
                AVG(CASE WHEN o.status_3d = 'completed' THEN o.pnl_3d END) as avg_pnl_3d
            FROM strategy_snapshots s
            LEFT JOIN strategy_outcomes o ON s.snapshot_id = o.snapshot_id AND s.code = o.code
            {date_filter}
            GROUP BY s.layer
            ORDER BY s.layer ASC
        """
        try:
            layer_rows = conn.execute(layer_query).fetchall()
        except Exception as e:
            print(f"[BacktestService] 查询层级归因异常: {e}")
            layer_rows = []
            
        layer_attrib = []
        for r in layer_rows:
            layer, total, count3, win3, avg3 = r
            win_rate_3d = float(win3) / count3 if count3 and count3 > 0 else 0.0
            layer_attrib.append({
                "layer": layer,
                "samples": int(total),
                "completed_3d": int(count3) if count3 else 0,
                "win_rate_3d": win_rate_3d,
                "avg_pnl_3d": float(avg3) if avg3 is not None else 0.0
            })
            
        return {
            "time_frame": time_frame,
            "metrics": metrics,
            "theme_attribution": theme_attrib,
            "layer_attribution": layer_attrib
        }
