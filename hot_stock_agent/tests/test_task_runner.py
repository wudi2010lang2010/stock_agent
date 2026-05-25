import os
import tempfile
import time
import pytest
import threading
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.services.task_service import TaskService, TaskRunner

@pytest.fixture
def temp_store():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    store = SQLiteStore(path)
    yield store
    if os.path.exists(path):
        os.remove(path)

def test_task_runner_success_flow(temp_store):
    service = TaskService(temp_store)
    runner = TaskRunner(service)
    
    # 模拟一个执行 0.5s 的正常任务
    def mock_task(task_id, svc, stop_event):
        for i in range(5):
            if svc.is_task_cancelled(task_id):
                return
            svc.append_task_log(task_id, f"Progressing {i*20}%")
            svc.update_task_progress(task_id, i*20, "running")
            time.sleep(0.1)

    task_id = "test_run_001"
    success = runner.run_async(task_id, "Mock Task", "mock_lock", mock_task)
    assert success is True
    
    # 稍微等待任务在线程中执行完
    time.sleep(0.8)
    
    status = service.get_task_status(task_id)
    assert status is not None
    assert status["status"] == "success"
    assert status["progress"] == 100
    assert "SUCCESS: 任务全部完成" in status["logs"]
    
    # 验证锁已释放
    assert service.get_active_lock("mock_lock") is None

def test_task_runner_lock_conflict(temp_store):
    service = TaskService(temp_store)
    runner = TaskRunner(service)
    
    def long_task(task_id, svc, stop_event):
        time.sleep(1.0)
        
    # 启动第一个任务占锁
    success1 = runner.run_async("task_1", "Task 1", "shared_lock", long_task)
    assert success1 is True
    
    # 试图启动第二个任务，预期锁冲突失败
    success2 = runner.run_async("task_2", "Task 2", "shared_lock", long_task)
    assert success2 is False
    
    status2 = service.get_task_status("task_2")
    assert status2["status"] == "failed"
    assert "无法获取锁" in status2["error_message"]
    
    # 清理第一个任务
    time.sleep(1.2)
    service.release_lock("shared_lock", "task_1")

def test_task_runner_stale_lock_recovery(temp_store):
    service = TaskService(temp_store)
    runner = TaskRunner(service)
    
    # 1. 人工注入一个已过期的 Stale 锁到数据库，且没有更新心跳
    # 设定过期时间为 10 秒前
    stale_time = (time.time() - 10)
    stale_dt = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stale_time))
    # 设定心跳时间为 40 秒前
    heartbeat_time = (time.time() - 40)
    heartbeat_dt = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(heartbeat_time))
    
    with temp_store.get_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO task_locks (lock_name, task_id, acquired_at, expires_at, last_heartbeat_at)
            VALUES (?, ?, ?, ?, ?)
        """, ("stale_lock", "old_zombie_task", stale_dt, stale_dt, heartbeat_dt))
        
        # 伪造这个 zombie 任务还在 running
        cursor.execute("""
            INSERT INTO task_runs (task_id, task_name, status, progress, created_at, updated_at)
            VALUES (?, ?, 'running', 50, ?, ?)
        """, ("old_zombie_task", "Zombie Task", stale_dt, stale_dt))
        
    # 2. 启动新任务，验证它是否能自动抢占并清除 stale 锁，且自愈 zombie 任务状态
    def mock_target(task_id, svc, stop_event):
        pass
        
    success = runner.run_async("new_task_001", "New Task", "stale_lock", mock_target)
    assert success is True
    
    # 验证僵尸任务被中断
    zombie_status = service.get_task_status("old_zombie_task")
    assert zombie_status["status"] == "interrupted"
    assert "超时" in zombie_status["error_message"]
    
    # 验证新任务成功持有锁
    active_lock = service.get_active_lock("stale_lock")
    assert active_lock is not None
    assert active_lock["task_id"] == "new_task_001"
    
    time.sleep(0.5)

def test_task_runner_cancellation_flow(temp_store):
    service = TaskService(temp_store)
    runner = TaskRunner(service)
    
    # 模拟一个无限/长时间的任务
    def infinite_task(task_id, svc, stop_event):
        for _ in range(100):
            if svc.is_task_cancelled(task_id):
                # 收到取消信号，完美退出
                return
            time.sleep(0.1)
            
    success = runner.run_async("cancel_task", "Cancel Task", "cancel_lock", infinite_task)
    assert success is True
    
    time.sleep(0.2)
    # 人工改变 SQLite 里的任务状态为 cancelled (代表用户点击暂停/取消)
    with temp_store.get_conn() as conn:
        conn.cursor().execute(
            "UPDATE task_runs SET status = 'cancelled' WHERE task_id = ?",
            ("cancel_task",)
        )
        
    time.sleep(0.3)
    
    # 验证任务状态已经被顺利置为 interrupted (退场自愈)
    status = service.get_task_status("cancel_task")
    assert status["status"] == "interrupted"
    assert "完美退场" in status["logs"]
    assert service.get_active_lock("cancel_lock") is None
