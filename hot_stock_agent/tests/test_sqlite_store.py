import os
import tempfile
import pytest
from datetime import datetime
from hot_stock_agent.storage.sqlite_store import SQLiteStore

@pytest.fixture
def temp_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    yield path
    if os.path.exists(path):
        os.remove(path)

def test_sqlite_store_init(temp_db):
    store = SQLiteStore(temp_db)
    
    # 验证是否自动建表并插入默认配置
    with store.get_conn() as conn:
        cursor = conn.cursor()
        
        # 验证表是否存在
        tables = ["app_settings", "task_runs", "task_locks", "buy_plans", "trades", 
                  "positions", "exit_strategies", "alerts", "scheduler_jobs", "sync_progress"]
        for table in tables:
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
            row = cursor.fetchone()
            assert row is not None, f"Table {table} should exist"
            
        # 验证默认配置项是否插入
        cursor.execute("SELECT value FROM app_settings WHERE key='qpm_limit'")
        row = cursor.fetchone()
        assert row is not None
        assert row["value"] == "60"

def test_sqlite_store_crud(temp_db):
    store = SQLiteStore(temp_db)
    
    with store.get_conn() as conn:
        cursor = conn.cursor()
        
        # 1. 测试 task_runs 插入和查询
        cursor.execute("""
            INSERT INTO task_runs (task_id, task_name, status, progress, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, ("task_001", "sync_data", "running", 10, "2026-05-22 12:00:00", "2026-05-22 12:00:00"))
        
        cursor.execute("SELECT * FROM task_runs WHERE task_id=?", ("task_001",))
        row = cursor.fetchone()
        assert row is not None
        assert row["task_name"] == "sync_data"
        assert row["progress"] == 10
        assert row["status"] == "running"
        
        # 2. 测试 positions 插入和查询
        cursor.execute("""
            INSERT INTO positions (position_id, code, name, quantity, available_quantity, cost_price, current_price, status, adj_factor_at_open, adj_factor_basis_date, opened_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ("pos_001", "600519", "贵州茅台", 100, 100, 1500.0, 1505.0, "open", 1.05, "2026-05-22", "2026-05-22 09:30:00"))
        
        cursor.execute("SELECT * FROM positions WHERE position_id=?", ("pos_001",))
        row = cursor.fetchone()
        assert row is not None
        assert row["code"] == "600519"
        assert row["adj_factor_at_open"] == 1.05
        assert row["adj_factor_basis_date"] == "2026-05-22"
