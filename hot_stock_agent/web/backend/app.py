import os
import sys
import time
import uuid
import json
import threading
from datetime import datetime
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List

# 添加根目录到 path 供导入
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore, DuckDBLockError
from hot_stock_agent.services.task_service import TaskService, TaskRunner
from hot_stock_agent.services.premarket_service import PremarketService
from hot_stock_agent.services.position_monitor_service import PositionMonitorService
from hot_stock_agent.services.data_sync_service import DataSyncService
from hot_stock_agent.services.backtest_service import BacktestService

PID_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web_server.pid")

def is_pid_running(pid: int) -> bool:
    try:
        import psutil
        return psutil.pid_exists(pid)
    except ImportError:
        if sys.platform == 'win32':
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, pid)
            if handle:
                kernel32.CloseHandle(handle)
                return True
            return False
        else:
            try:
                os.kill(pid, 0)
            except OSError:
                return False
            else:
                return True


def check_single_instance():
    current_pid = os.getpid()
    if os.path.exists(PID_FILE):
        try:
            with open(PID_FILE, "r") as f:
                content = f.read().strip()
            if content:
                existing_pid = int(content)
                if existing_pid != current_pid and is_pid_running(existing_pid):
                    print(f"ERROR: Web 系统的另一个实例 (PID: {existing_pid}) 已经在运行中。")
                    print("为防止数据冲突与多实例写锁报错，请关闭其他实例后再试。")
                    sys.exit(1)
        except (ValueError, PermissionError):
            pass
            
    # 写入当前 PID
    with open(PID_FILE, "w") as f:
        f.write(str(current_pid))

def run_startup_gc():
    print("[Startup GC] 正在执行启动期数据库垃圾回收与自愈机制...")
    from hot_stock_agent.storage.db_initializer import recover_stale_runs
    recover_stale_runs()
    store = SQLiteStore()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with store.get_conn() as conn:
        cursor = conn.cursor()
        
        # 1. 扫描并强制清空所有遗留的历史锁 (Stale Locks)
        cursor.execute("SELECT COUNT(*) FROM task_locks")
        locks_count = cursor.fetchone()[0]
        if locks_count > 0:
            cursor.execute("DELETE FROM task_locks")
            print(f"[Startup GC] 已成功清除 {locks_count} 个残留的历史任务锁。")
            
        # 2. 将所有状态为 running/pending 的任务强制标记为 interrupted/failed
        cursor.execute(
            "SELECT task_id, task_name FROM task_runs WHERE status IN ('running', 'pending')"
        )
        zombie_tasks = cursor.fetchall()
        if zombie_tasks:
            cursor.execute("""
                UPDATE task_runs
                SET status = 'interrupted',
                    error_message = 'Web 服务异常关闭/重启，后台任务中断。',
                    updated_at = ?
                WHERE status IN ('running', 'pending')
            """, (now_str,))
            print(f"[Startup GC] 已成功恢复并标记 {len(zombie_tasks)} 个僵尸运行任务为 'interrupted' 状态。")
        else:
            print("[Startup GC] 无残留僵尸任务，账本状态健康。")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # --- 启动期 ---
    # 1. 单实例 PID 检测
    check_single_instance()
    
    # 2. 执行 Startup GC (SQLite 自愈)
    run_startup_gc()
    
    # 2.5 初始化任务服务与后台线程运行器
    sqlite_store = SQLiteStore()
    task_service = TaskService(sqlite_store)
    task_runner = TaskRunner(task_service)
    
    app.state.sqlite_store = sqlite_store
    app.state.task_service = task_service
    app.state.task_runner = task_runner
    
    # 3. 初始化并持有 DuckDB 写连接独占锁，确保 Web 运行时外部脚本只能只读行情库
    print("[DuckDB] 正在初始化行情库写连接并锁定旁路锁...")
    try:
        # write_mode=True 会自动在 quotes.duckdb.lock 写入当前 Web 进程的 PID
        duck_store = DuckDBStore(write_mode=True)
        app.state.duck_store = duck_store
        print("[DuckDB] 行情库写连接独占锁获取成功。")
    except DuckDBLockError as e:
        print(f"CRITICAL: 无法获取 DuckDB 行情库写锁。原因: {e}")
        # 如果获取失败，需要删除 PID 文件并强制退出
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
        sys.exit(1)
        
    # 3.5 初始化自动盯盘服务并启动后台线程
    print("[Monitor] 正在启动盘中持仓自动盯盘服务...")
    monitor_service = PositionMonitorService(sqlite_store, duck_store)
    app.state.monitor_service = monitor_service
    
    monitor_stop_event = threading.Event()
    app.state.monitor_stop_event = monitor_stop_event
    
    def monitor_thread_func():
        print("[Monitor Thread] 自动盯盘后台线程已启动。")
        while not monitor_stop_event.is_set():
            try:
                monitor_service.monitor_positions()
            except Exception as ex:
                print(f"[Monitor Thread] 自动盯盘执行异常: {ex}")
            # 每10秒检测一次，如果触发退出则立刻中断
            monitor_stop_event.wait(10.0)
        print("[Monitor Thread] 自动盯盘后台线程安全退出。")
        
    monitor_thread = threading.Thread(target=monitor_thread_func, name="PositionMonitorDaemon", daemon=True)
    monitor_thread.start()
    app.state.monitor_thread = monitor_thread
        
    yield
    
    # --- 关闭期 ---
    print("[Shutdown] 正在关闭 Web 服务实例...")
    
    # 停止盯盘守护线程
    if hasattr(app.state, "monitor_stop_event") and app.state.monitor_stop_event:
        print("[Shutdown] 正在停止自动盯盘线程...")
        app.state.monitor_stop_event.set()
        if hasattr(app.state, "monitor_thread") and app.state.monitor_thread:
            app.state.monitor_thread.join(timeout=3.0)
            print("[Shutdown] 自动盯盘线程已安全退出。")

    # 释放 DuckDB 写锁与连接
    if hasattr(app.state, "duck_store") and app.state.duck_store:
        app.state.duck_store.close()
        print("[DuckDB] 已释放行情库写连接独占锁。")
        
    # 删除 PID 文件
    if os.path.exists(PID_FILE):
        try:
            os.remove(PID_FILE)
            print("[PID] 已清理 PID 文件。")
        except Exception:
            pass

app = FastAPI(
    title="Hot Stock Agent Web API",
    description="A-share trading decision-support Web System API",
    version="1.0.0",
    lifespan=lifespan
)

# 配置跨域中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # 允许任何 localhost 或调试前端访问
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Pydantic 模型 ---
class SettingsUpdate(BaseModel):
    tushare_token: Optional[str] = None
    qpm_limit: Optional[int] = None
    windows_notification_enabled: Optional[int] = None

class PremarketRunRequest(BaseModel):
    trade_date: Optional[str] = None # 格式 YYYYMMDD，可选，默认今天

# --- 接口路由 ---

@app.get("/api/v1/health")
def health_check():
    return {
        "status": "healthy",
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "pid": os.getpid()
    }

# 1. 任务管理接口
@app.get("/api/v1/tasks/{task_id}")
def get_task(task_id: str):
    task_service: TaskService = app.state.task_service
    task_info = task_service.get_task_status(task_id)
    if not task_info:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task_info

@app.post("/api/v1/tasks/{task_id}/cancel")
def cancel_task(task_id: str):
    task_service: TaskService = app.state.task_service
    task_info = task_service.get_task_status(task_id)
    if not task_info:
        raise HTTPException(status_code=404, detail="任务不存在")
    
    if task_info["status"] in ("running", "pending"):
        task_service.update_task_progress(task_id, task_info["progress"], "cancelled", "用户手动取消了任务。")
        task_service.append_task_log(task_id, "WARNING: 用户请求暂停/取消任务。")
        return {"status": "cancelling", "message": "已向任务发送取消信号，等待安全退出。"}
    
    return {"status": task_info["status"], "message": f"任务已处于 {task_info['status']} 状态。"}

# 2. 盘前筛选接口
@app.post("/api/v1/premarket/run")
def run_premarket(req: PremarketRunRequest):
    task_runner: TaskRunner = app.state.task_runner
    task_service: TaskService = app.state.task_service
    duck_store: DuckDBStore = app.state.duck_store
    
    trade_date = req.trade_date or datetime.now().strftime("%Y%m%d")
    task_id = f"premarket_{trade_date}_{int(time.time())}"
    task_name = f"盘前筛选 ({trade_date})"
    lock_name = "premarket_run"
    
    def premarket_wrapper(t_id: str, svc: TaskService, stop_evt: threading.Event):
        premarket_service = PremarketService(duckdb_store=duck_store)
        premarket_service.run_premarket_task(t_id, svc, stop_evt, trade_date=trade_date)
        
    success = task_runner.run_async(
        task_id=task_id,
        task_name=task_name,
        lock_name=lock_name,
        target_fn=premarket_wrapper,
        ttl_seconds=120
    )
    
    if not success:
        active_lock = task_service.get_active_lock(lock_name)
        active_task_id = active_lock["task_id"] if active_lock else "unknown"
        raise HTTPException(
            status_code=409, 
            detail=f"抢占写锁失败，已有另一个盘前/盘中任务在后台运行中 (当前持有锁任务 ID: {active_task_id})。"
        )
        
    return {
        "status": "started",
        "task_id": task_id,
        "message": "盘前筛选任务已异步启动"
    }

@app.get("/api/v1/premarket/results")
def get_premarket_results(trade_date: Optional[str] = None):
    from hot_stock_agent.storage.db_initializer import recover_stale_runs
    recover_stale_runs()
    
    sqlite_store: SQLiteStore = app.state.sqlite_store
    duck_store: DuckDBStore = app.state.duck_store
    if not trade_date:
        trade_date = datetime.now().strftime("%Y%m%d")
        
    try:
        # 先在 SQLite 查询最新一条成功的 workflow_run
        with sqlite_store.get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT run_id FROM workflow_runs 
                WHERE trade_date = ? AND workflow_type = 'premarket' AND status = 'success'
                ORDER BY finished_at DESC LIMIT 1
            """, (trade_date,))
            run_row = cursor.fetchone()
            
        if not run_row:
            return {"trade_date": trade_date, "count": 0, "results": [], "message": "尚未找到成功执行完毕的工作流"}
            
        latest_run_id = run_row["run_id"]

        with duck_store.get_conn(write_mode=False) as duck_conn:
            # 加入 run_id 校验，只读取与最新成功的 run_id 一致的数据
            d_cursor = duck_conn.execute("""
                SELECT code, name, layer, total_score, score_details_json, theme, buy_trigger_condition, reference_price, created_at, candidate_bucket
                FROM strategy_snapshots 
                WHERE trade_date = ? AND run_id = ?
                ORDER BY total_score DESC
            """, (trade_date, latest_run_id))
            rows = d_cursor.fetchall()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"数据库读取异常: {str(e)}")
        
    results = []
    for row in rows:
        score_details = {}
        if row[4]:
            try:
                score_details = json.loads(row[4])
            except Exception:
                pass
                
        results.append({
            "code": row[0],
            "name": row[1],
            "layer": row[2],
            "score": row[3],
            "score_details": score_details,
            "theme": row[5],
            "buy_trigger_condition": row[6],
            "reference_price": row[7],
            "created_at": row[8],
            "candidate_bucket": row[9] if len(row) > 9 else "unknown"
        })
        
    return {
        "trade_date": trade_date,
        "run_id": latest_run_id,
        "count": len(results),
        "results": results
    }

# 3. 系统配置接口
@app.get("/api/v1/settings")
def get_settings():
    sqlite_store: SQLiteStore = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT key, value FROM app_settings")
        rows = cursor.fetchall()
        
    settings = {}
    for row in rows:
        key, val = row["key"], row["value"]
        if key == "tushare_token" and val:
            val = "******"
        elif key == "qpm_limit":
            try:
                val = int(val)
            except ValueError:
                val = 60
        elif key == "windows_notification_enabled":
            try:
                val = int(val)
            except ValueError:
                val = 0
        settings[key] = val
        
    return settings

@app.post("/api/v1/settings")
def update_settings(settings: SettingsUpdate):
    sqlite_store: SQLiteStore = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        if settings.tushare_token is not None and settings.tushare_token != "******":
            cursor.execute(
                "INSERT OR REPLACE INTO app_settings (key, value) VALUES ('tushare_token', ?)",
                (settings.tushare_token,)
            )
        if settings.qpm_limit is not None:
            cursor.execute(
                "INSERT OR REPLACE INTO app_settings (key, value) VALUES ('qpm_limit', ?)",
                (str(settings.qpm_limit),)
            )
        if settings.windows_notification_enabled is not None:
            cursor.execute(
                "INSERT OR REPLACE INTO app_settings (key, value) VALUES ('windows_notification_enabled', ?)",
                (str(settings.windows_notification_enabled),)
            )
    return {"status": "success", "message": "配置已保存"}

# 4. 交易接口 Pydantic 模型
class BuyPlanCreate(BaseModel):
    code: str
    name: str
    price: float  # deprecated: mirrored from planned_price for backward compat
    quantity: int
    source: str
    notes: Optional[str] = None
    source_snapshot_id: Optional[str] = None
    upgrade_reason: Optional[str] = None
    reference_price: Optional[float] = None
    reference_price_source: Optional[str] = None
    reference_price_time: Optional[str] = None
    planned_price: Optional[float] = None

class ConfirmBuyRequest(BaseModel):
    plan_id: Optional[str] = None
    code: str
    name: str
    price: float
    quantity: int
    trade_time: Optional[str] = None

class ConfirmSellRequest(BaseModel):
    price: float
    quantity: int
    trade_time: Optional[str] = None

# 4.1 获取买入计划
@app.get("/api/v1/trading/plans")
def get_buy_plans():
    sqlite_store: SQLiteStore = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM buy_plans ORDER BY planned_at DESC")
        rows = cursor.fetchall()
    return [dict(row) for row in rows]

# 4.2 创建买入计划
@app.post("/api/v1/trading/plans")
def create_buy_plan(req: BuyPlanCreate):
    if req.source == 'upgrade_backup':
        if not req.upgrade_reason or len(req.upgrade_reason.strip()) < 10:
            raise HTTPException(status_code=400, detail="备选提升为计划必须填写提升原由，且不少于 10 个字。")
            
    sqlite_store: SQLiteStore = app.state.sqlite_store
    plan_id = f"plan_{req.code}_{int(time.time())}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        ref_price = req.reference_price or req.price
        ref_source = req.reference_price_source or "user_input"
        ref_time = req.reference_price_time or now_str
        planned = req.planned_price or req.price
        cursor.execute("""
            INSERT INTO buy_plans (plan_id, code, name, price, reference_price, reference_price_source,
                reference_price_time, planned_price, quantity, status, source, source_snapshot_id,
                planned_at, notes, upgrade_reason)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned', ?, ?, ?, ?, ?)
        """, (plan_id, req.code, req.name, req.price, ref_price, ref_source, ref_time, planned,
              req.quantity, req.source, req.source_snapshot_id, now_str, req.notes, req.upgrade_reason))
    return {"status": "success", "plan_id": plan_id, "message": "买入计划创建成功"}

# 4.3 取消买入计划
@app.post("/api/v1/trading/plans/{plan_id}/cancel")
def cancel_buy_plan(plan_id: str):
    sqlite_store: SQLiteStore = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE buy_plans SET status = 'cancelled' WHERE plan_id = ?", (plan_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="计划不存在")
    return {"status": "success", "message": "计划已取消"}

# 4.4 确认成交买入 (confirm_buy)
@app.post("/api/v1/trading/confirm_buy")
def confirm_buy(req: ConfirmBuyRequest):
    sqlite_store: SQLiteStore = app.state.sqlite_store
    duck_store: DuckDBStore = app.state.duck_store
    
    trade_time = req.trade_time or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # 从 trade_time 提取 YYYYMMDD 格式用于查复权因子
    try:
        dt = datetime.strptime(trade_time, "%Y-%m-%d %H:%M:%S")
        trade_date = dt.strftime("%Y%m%d")
    except Exception:
        trade_date = datetime.now().strftime("%Y%m%d")
        
    # 弹性获取开仓时 trade_date <= 成交日 最新的一条复权因子并记录基准日期
    adj_factor = None
    adj_basis_date = None
    try:
        cursor = duck_store.conn.execute("""
            SELECT adj_factor, trade_date 
            FROM adj_factors 
            WHERE code = ? AND trade_date <= ? 
            ORDER BY trade_date DESC 
            LIMIT 1
        """, (req.code, trade_date))
        row = cursor.fetchone()
        if row:
            adj_factor = float(row[0])
            adj_basis_date = row[1]
    except Exception as e:
        print(f"[ConfirmBuy] 查询复权因子失败，原因可能是 adj_factors 表未就绪或未同步: {e}")
        
    position_id = f"pos_{req.code}_{int(time.time())}"
    trade_id = f"tr_{req.code}_{int(time.time())}"
    amount = req.price * req.quantity
    
    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        
        # 1. 插入成交记录
        cursor.execute("""
            INSERT INTO trades (trade_id, position_id, code, name, side, price, quantity, trade_time, amount)
            VALUES (?, ?, ?, ?, 'buy', ?, ?, ?, ?)
        """, (trade_id, position_id, req.code, req.name, req.price, req.quantity, trade_time, amount))
        
        # 2. 如果有关联计划，更新其状态
        if req.plan_id:
            cursor.execute("UPDATE buy_plans SET status = 'confirmed' WHERE plan_id = ?", (req.plan_id,))
            
        # 3. 插入持仓记录
        cursor.execute("""
            INSERT INTO positions (
                position_id, code, name, quantity, available_quantity, cost_price, 
                current_price, status, adj_factor_at_open, adj_factor_basis_date, opened_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)
        """, (
            position_id, req.code, req.name, req.quantity, req.quantity, req.price,
            req.price, adj_factor, adj_basis_date, trade_time
        ))
        
    return {
        "status": "success",
        "position_id": position_id,
        "trade_id": trade_id,
        "adj_factor": adj_factor,
        "adj_factor_basis_date": adj_basis_date,
        "message": f"买入成交确认成功。弹性复权因子: {adj_factor or '未获取'} (基准日: {adj_basis_date or '无'})"
    }

# 4.5 获取持仓列表
@app.get("/api/v1/trading/positions")
def get_positions(status: Optional[str] = None):
    sqlite_store: SQLiteStore = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        if status:
            cursor.execute("SELECT * FROM positions WHERE status = ? ORDER BY opened_at DESC", (status,))
        else:
            cursor.execute("SELECT * FROM positions ORDER BY opened_at DESC")
        rows = cursor.fetchall()
    return [dict(row) for row in rows]

# 4.6 平仓成交卖出 (confirm_sell)
@app.post("/api/v1/trading/positions/{position_id}/sell")
def confirm_sell(position_id: str, req: ConfirmSellRequest):
    sqlite_store: SQLiteStore = app.state.sqlite_store
    trade_time = req.trade_time or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    trade_id = f"tr_sell_{int(time.time())}"
    amount = req.price * req.quantity
    
    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        
        # 1. 查找持仓信息
        cursor.execute("SELECT * FROM positions WHERE position_id = ?", (position_id,))
        pos = cursor.fetchone()
        if not pos:
            raise HTTPException(status_code=404, detail="持仓记录不存在")
        if pos["status"] != "open":
            raise HTTPException(status_code=400, detail="该持仓已关闭")
            
        cur_qty = pos["quantity"]
        avail_qty = pos["available_quantity"]
        
        if req.quantity > avail_qty:
            raise HTTPException(status_code=400, detail=f"卖出数量 {req.quantity} 超过可用持仓量 {avail_qty}")
            
        cost_price = pos["cost_price"]
        # 计算已实现盈亏 (卖出价 - 成本价) * 卖出数量
        realized_pnl = (req.price - cost_price) * req.quantity
        
        # 2. 插入卖出成交记录
        cursor.execute("""
            INSERT INTO trades (trade_id, position_id, code, name, side, price, quantity, trade_time, amount)
            VALUES (?, ?, ?, ?, 'sell', ?, ?, ?, ?)
        """, (trade_id, position_id, pos["code"], pos["name"], req.price, req.quantity, trade_time, amount))
        
        # 3. 更新持仓
        new_qty = cur_qty - req.quantity
        new_avail_qty = avail_qty - req.quantity
        new_status = "open" if new_qty > 0 else "closed"
        closed_at = trade_time if new_qty == 0 else None
        
        # 累计已实现盈亏
        total_pnl = (pos["realized_pnl"] or 0.0) + realized_pnl
        
        cursor.execute("""
            UPDATE positions
            SET quantity = ?,
                available_quantity = ?,
                status = ?,
                closed_at = ?,
                realized_pnl = ?
            WHERE position_id = ?
        """, (new_qty, new_avail_qty, new_status, closed_at, total_pnl, position_id))
        
    return {
        "status": "success",
        "trade_id": trade_id,
        "realized_pnl": realized_pnl,
        "message": f"卖出平仓确认成功。本次实现盈亏: {realized_pnl:.2f} 元。"
    }

# 4.7 警报接口
class MarkReadRequest(BaseModel):
    alert_ids: Optional[List[str]] = None

@app.get("/api/v1/trading/alerts")
def get_alerts(unread_only: bool = False, limit: int = 50):
    sqlite_store: SQLiteStore = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        if unread_only:
            cursor.execute("SELECT * FROM alerts WHERE is_read = 0 ORDER BY trigger_time DESC LIMIT ?", (limit,))
        else:
            cursor.execute("SELECT * FROM alerts ORDER BY trigger_time DESC LIMIT ?", (limit,))
        rows = cursor.fetchall()
    return [dict(row) for row in rows]

@app.post("/api/v1/trading/alerts/mark-read")
def mark_alerts_read(req: MarkReadRequest):
    sqlite_store: SQLiteStore = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        if req.alert_ids:
            placeholders = ",".join(["?"] * len(req.alert_ids))
            cursor.execute(f"UPDATE alerts SET is_read = 1 WHERE alert_id IN ({placeholders})", req.alert_ids)
        else:
            cursor.execute("UPDATE alerts SET is_read = 1")
    return {"status": "success", "message": "警报已标记为已读"}

# 5. 数据同步接口
class SyncTestRequest(BaseModel):
    token: str

class SyncRunRequest(BaseModel):
    start_date: Optional[str] = None
    end_date: Optional[str] = None

@app.post("/api/v1/sync/test")
def test_sync_token(req: SyncTestRequest):
    sqlite_store = app.state.sqlite_store
    duck_store = app.state.duck_store
    sync_service = DataSyncService(sqlite_store, duck_store)
    success = sync_service.test_token(req.token)
    if success:
        return {"status": "success", "message": "Tushare Token 校验通过，连通正常！"}
    else:
        raise HTTPException(status_code=400, detail="Token 校验失败，无法获取交易日历数据。")

@app.post("/api/v1/sync/run")
def run_data_sync(req: SyncRunRequest):
    task_runner: TaskRunner = app.state.task_runner
    task_service: TaskService = app.state.task_service
    sqlite_store = app.state.sqlite_store
    duck_store = app.state.duck_store
    
    sync_service = DataSyncService(sqlite_store, duck_store)
    
    task_id = f"sync_{int(time.time())}"
    task_name = "增量数据同步 (Tushare)"
    lock_name = "data_sync"
    
    def sync_wrapper(t_id: str, svc: TaskService, stop_evt: threading.Event):
        sync_service.sync_historical_data(
            task_id=t_id,
            task_service=svc,
            stop_event=stop_evt,
            start_date=req.start_date,
            end_date=req.end_date
        )
        
    success = task_runner.run_async(
        task_id=task_id,
        task_name=task_name,
        lock_name=lock_name,
        target_fn=sync_wrapper,
        ttl_seconds=300
    )
    
    if not success:
        active_lock = task_service.get_active_lock(lock_name)
        active_task_id = active_lock["task_id"] if active_lock else "unknown"
        raise HTTPException(
            status_code=409, 
            detail=f"数据同步任务正在后台运行中，请勿重复启动 (当前持有锁任务 ID: {active_task_id})。"
        )
        
    return {
        "status": "started",
        "task_id": task_id,
        "message": "数据同步任务已成功在后台拉起"
    }

@app.get("/api/v1/sync/status")
def get_sync_status():
    sqlite_store = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM sync_progress WHERE sync_key = 'daily_quotes_sync'")
        row = cursor.fetchone()
    if row:
        return dict(row)
    return {
        "sync_key": "daily_quotes_sync",
        "last_sync_date": "20260101",
        "status": "pending",
        "updated_at": "从未同步"
    }

# 6. 回测与策略记忆接口
@app.post("/api/v1/backtest/recompute")
def recompute_backtest():
    duck_store = app.state.duck_store
    backtest_service = BacktestService(duck_store)
    result = backtest_service.recompute_strategy_memory()
    if result["status"] == "error":
        raise HTTPException(status_code=500, detail=result["message"])
    return result

@app.get("/api/v1/backtest/statistics")
def get_backtest_statistics(time_frame: str = 'all'):
    if time_frame not in ('1w', '1m', '1y', 'all'):
        raise HTTPException(status_code=400, detail="不支持的时间范围参数")
    duck_store = app.state.duck_store
    backtest_service = BacktestService(duck_store)
    return backtest_service.get_statistics(time_frame=time_frame)




