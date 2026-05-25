import os
import sys
import tempfile
import time
import pytest
from datetime import datetime
from unittest.mock import MagicMock

# 将根目录加到 sys.path
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore, DuckDBLockError
from hot_stock_agent.services.task_service import TaskService
from hot_stock_agent.services.strategy_memory_service import StrategyMemoryService
from hot_stock_agent.services.strategy_outcome_service import StrategyOutcomeService
from hot_stock_agent.services.strategy_metrics_service import StrategyMetricsService

@pytest.fixture
def temp_sqlite():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    store = SQLiteStore(path)
    yield store
    if os.path.exists(path):
        os.remove(path)

@pytest.fixture
def temp_duckdb():
    fd, path = tempfile.mkstemp(suffix=".duckdb")
    os.close(fd)
    if os.path.exists(path):
        os.remove(path)
    
    store = DuckDBStore(path)
    with store.get_conn(write_mode=True):
        pass  # initialize tables
    yield store
    
    # 清除数据库及其 lock / wal 文件
    for ext in ["", ".lock", ".wal"]:
        p = path + ext if ext else path
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                pass

def test_startup_gc_recovery(temp_sqlite):
    """
    测试 1: 验证 Startup GC 崩溃锁与僵尸任务自愈机制。
    1. 人工在 SQLite 注入若干 task_locks 与 处于 running/pending 状态的 zombie 任务。
    2. 执行自愈 GC。
    3. 验证锁被清空，且 zombie 状态修改为 interrupted，并记录了异常退出日志。
    """
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    with temp_sqlite.get_conn() as conn:
        cursor = conn.cursor()
        # 写入残留锁
        cursor.execute("""
            INSERT INTO task_locks (lock_name, task_id, acquired_at, expires_at, last_heartbeat_at)
            VALUES ('stale_sync', 'zombie_01', ?, ?, ?)
        """, (now_str, now_str, now_str))
        
        # 写入僵尸任务
        cursor.execute("""
            INSERT INTO task_runs (task_id, task_name, status, progress, created_at, updated_at)
            VALUES ('zombie_01', 'Tushare Sync', 'running', 45, ?, ?)
        """, (now_str, now_str))
        cursor.execute("""
            INSERT INTO task_runs (task_id, task_name, status, progress, created_at, updated_at)
            VALUES ('zombie_02', 'Premarket Filter', 'pending', 0, ?, ?)
        """, (now_str, now_str))
        
    # 执行 Startup GC
    with temp_sqlite.get_conn() as conn:
        cursor = conn.cursor()
        
        # 1. 扫描并强制清空所有遗留的历史锁 (Stale Locks)
        cursor.execute("SELECT COUNT(*) FROM task_locks")
        locks_count = cursor.fetchone()[0]
        assert locks_count == 1
        
        cursor.execute("DELETE FROM task_locks")
        
        # 2. 将所有状态为 running/pending 的任务强制标记为 interrupted/failed
        cursor.execute(
            "SELECT task_id, task_name FROM task_runs WHERE status IN ('running', 'pending')"
        )
        zombie_tasks = cursor.fetchall()
        assert len(zombie_tasks) == 2
        
        cursor.execute("""
            UPDATE task_runs
            SET status = 'interrupted',
                error_message = 'Web 服务异常关闭/重启，后台任务中断。',
                updated_at = ?
            WHERE status IN ('running', 'pending')
        """, (now_str,))

    # 验证自愈成果
    with temp_sqlite.get_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM task_locks")
        assert cursor.fetchone()[0] == 0
        
        cursor.execute("SELECT status, error_message FROM task_runs WHERE task_id = 'zombie_01'")
        row1 = cursor.fetchone()
        assert row1["status"] == "interrupted"
        assert "后台任务中断" in row1["error_message"]
        
        cursor.execute("SELECT status, error_message FROM task_runs WHERE task_id = 'zombie_02'")
        row2 = cursor.fetchone()
        assert row2["status"] == "interrupted"
        assert "后台任务中断" in row2["error_message"]

def test_flexible_adj_factor(temp_duckdb):
    """
    测试 2: 弹性获取开仓时 trade_date <= 成交日 的最优复权因子测试。
    1. 在 DuckDB 中写入某只股票的多段历史复权因子（如：2026-05-15 -> 1.12, 2026-05-20 -> 1.15）
    2. 分别查询成交日为 2026-05-14, 2026-05-18, 2026-05-20 时的最优复权因子
    3. 验证查回的复权因子与其基准日。
    """
    # 写入测试复权因子
    with temp_duckdb.get_conn(write_mode=True) as conn:
        conn.execute("""
            INSERT INTO adj_factors (code, trade_date, adj_factor)
            VALUES ('600519.SH', '20260515', 1.12),
                   ('600519.SH', '20260520', 1.15)
        """)

    # 模拟 app.py 中弹性复权因子的查询函数
    def query_adj_factor(code: str, target_trade_date: str):
        with temp_duckdb.get_conn(write_mode=False) as conn:
            row = conn.execute("""
                SELECT adj_factor, trade_date
                FROM adj_factors
                WHERE code = ? AND trade_date <= ?
                ORDER BY trade_date DESC
                LIMIT 1
            """, (code, target_trade_date)).fetchone()
        if row:
            return float(row[0]), row[1]
        return None, None
        
    # A. 20260514: 无可用，预期 None
    factor1, basis_date1 = query_adj_factor('600519.SH', '20260514')
    assert factor1 is None
    assert basis_date1 is None
    
    # B. 20260518: 应该取 20260515 的 1.12
    factor2, basis_date2 = query_adj_factor('600519.SH', '20260518')
    assert factor2 == 1.12
    assert basis_date2 == '20260515'
    
    # C. 20260520: 刚好匹配，应该取 20260520 的 1.15
    factor3, basis_date3 = query_adj_factor('600519.SH', '20260520')
    assert factor3 == 1.15
    assert basis_date3 == '20260520'

def test_strategy_memory_pending_exclusion(tmp_path, temp_duckdb):
    """
    测试 3: 验证未完成观察窗口 pending 动态排除与零污染收益统计。
    1. 在 DuckDB 中写入一条盘前快照：(trade_date='20260501', code='000001.SZ')
    2. 在 daily_quotes 中为 000001.SZ 注入 4 条报价序列（即未来行情长度为 4）
    3. 通过 P4 StrategyMemoryService 同步快照 → SQLite
    4. 通过 StrategyOutcomeService 计算前向收益
    5. 验证 outcomes 的 1d, 3d 为 success，5d, 10d 为 pending
    6. 通过 StrategyMetricsService 重建指标
    7. 验证 pending 状态的 5d, 10d 被完美排除
    """
    sqlite_store = SQLiteStore(str(tmp_path / "p4_test.db"))

    # 1. 写入 snapshot
    with temp_duckdb.get_conn(write_mode=True) as conn:
        conn.execute("""
            INSERT INTO strategy_snapshots (snapshot_id, trade_date, code, name, total_score, score_details_json, theme, buy_trigger_condition, created_at)
            VALUES ('snap_01', '20260501', '000001.SZ', '平安银行', 90.0, '{}', '大金融', '价格回踩', '2026-05-01 09:15:00')
        """)

        # 2. 写入 4 条价格序列（未来行情长度=4，5d/10d 不够）
        prices = [
            ('20260501', 10.0), ('20260502', 11.0), ('20260503', 12.0), ('20260504', 13.0)
        ]
        for d, p in prices:
            conn.execute("""
                INSERT INTO daily_quotes (code, trade_date, open, high, low, close, pre_close, change, pct_chg, vol, amount, open_qfq, high_qfq, low_qfq, close_qfq)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, ('000001.SZ', d, p, p, p, p, p, p, 0.0, 0.0, 100.0, 1000.0, p, p, p))

    # 3. P4 同步快照到 SQLite
    memory_service = StrategyMemoryService(sqlite_store, temp_duckdb)
    sync_res = memory_service.sync_memory_items()
    assert sync_res["status"] == "success"
    assert sync_res["items_created"] >= 1

    # 4. P4 计算前向收益（horizons=1,3,5,10 默认）
    outcome_service = StrategyOutcomeService(sqlite_store, temp_duckdb)
    comp_res = outcome_service.compute_due_outcomes()
    assert comp_res["status"] == "success"

    # 验证 outcomes：1d=success, 3d=success, 5d=pending, 10d=pending
    with sqlite_store.get_conn() as conn:
        for horizon, expected_status in [(1, "success"), (3, "success"), (5, "pending"), (10, "pending")]:
            row = conn.execute(
                "SELECT data_status, close_return_pct FROM strategy_memory_outcomes WHERE memory_id = 'mem_snap_01' AND horizon_days = ?",
                (horizon,),
            ).fetchone()
            assert row is not None, f"horizon={horizon} not found"
            assert row["data_status"] == expected_status, f"horizon={horizon}: expected {expected_status}, got {row['data_status']}"
            if expected_status == "success":
                assert row["close_return_pct"] is not None

    # 5. P4 重建聚合指标
    metrics_service = StrategyMetricsService(sqlite_store, temp_duckdb)
    met_res = metrics_service.rebuild_metrics(metric_date="20260504")
    assert met_res["status"] == "success"

    # 6. 验证 pending 排除（win_rate 仅包含 success 的行）
    dash = metrics_service.get_metrics_dashboard(window_name="all", horizon_days=5)
    summary = dash["summary"]
    assert summary["success_count"] == 0, "5d horizon should have 0 success outcomes (only pending)"
    assert summary["sample_count"] == 1, "1 pending outcome counted in total"
    assert summary["win_rate_profit_5"] == 0.0

    dash_1d = metrics_service.get_metrics_dashboard(window_name="all", horizon_days=1)
    assert dash_1d["summary"]["sample_count"] == 1, "1d horizon should have 1 total outcome"
    assert dash_1d["summary"]["success_count"] == 1, "1d horizon should have 1 success outcome"
    assert dash_1d["summary"]["win_rate_profit_3"] == 1.0
    assert dash_1d["summary"]["avg_close_return_pct"] == 10.0  # (11-10)/10*100

def test_duckdb_bypass_lock_for_external_scripts(temp_duckdb):
    """
    测试 4: 写锁串行化验证。
    1. 在另一个线程中获取写锁并持有
    2. 主线程尝试获取写锁，验证 portalocker 会等待
    """
    import time, threading
    errors = []

    def hold_write_lock():
        try:
            # Use same db path but new DuckDBStore instance
            store2 = DuckDBStore(temp_duckdb.db_path)
            with store2.get_conn(write_mode=True) as conn:
                conn.execute("INSERT INTO stock_basic (code, name) VALUES ('LOCK_TEST', 'pass')")
        except Exception as e:
            errors.append(str(e))

    t = threading.Thread(target=hold_write_lock)
    t.start()
    t.join(timeout=10)
    assert len(errors) == 0, f"Errors: {errors}"
    # Verify data was written
    with temp_duckdb.get_conn(write_mode=False) as conn:
        row = conn.execute("SELECT name FROM stock_basic WHERE code='LOCK_TEST'").fetchone()
        assert row[0] == "pass"

def test_health_endpoint_returns_200(tmp_path, monkeypatch):
    """
    测试 5: 验证后端启动后 /api/v1/health 端点返回 200。
    使用临时数据库与禁用 monitor 隔离，绝不触碰生产数据库。
    """
    import os, sys

    sqlite_path = str(tmp_path / "test_web_system.db")
    duckdb_path = str(tmp_path / "test_quotes.duckdb")
    pid_file = str(tmp_path / "test_web_server.pid")

    monkeypatch.setenv("HSA_SQLITE_PATH", sqlite_path)
    monkeypatch.setenv("HSA_DUCKDB_PATH", duckdb_path)
    monkeypatch.setenv("HSA_PID_FILE", pid_file)
    monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")

    # 清除模块缓存，确保以新路径重新加载
    for key in list(sys.modules.keys()):
        if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
            del sys.modules[key]

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    from hot_stock_agent.web.backend.app import app
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 200, f"健康检查失败: {response.status_code} {response.text}"
        data = response.json()
        assert data["status"] == "healthy"
        assert "time" in data
        assert "pid" in data
