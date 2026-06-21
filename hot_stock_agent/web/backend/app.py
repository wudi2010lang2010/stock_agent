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
from hot_stock_agent.storage.duckdb_store import DuckDBStore, TooManyRetriesError
from hot_stock_agent.services.task_service import TaskService, TaskRunner
from hot_stock_agent.services.premarket_service import PremarketService
from hot_stock_agent.services.position_monitor_service import PositionMonitorService
from hot_stock_agent.services.data_sync_service import DataSyncService
from hot_stock_agent.services.exit_strategy_service import ensure_exit_strategy_for_position, update_exit_strategy
from hot_stock_agent.services.strategy_memory_service import StrategyMemoryService
from hot_stock_agent.services.strategy_outcome_service import StrategyOutcomeService
from hot_stock_agent.services.strategy_metrics_service import StrategyMetricsService
from hot_stock_agent.services.trade_close_service import TradeCloseService, TradeCloseError
from hot_stock_agent.services.trade_review_service import TradeReviewService

PID_FILE = os.environ.get("HSA_PID_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "web_server.pid"))
DUCKDB_PATH = os.environ.get("HSA_DUCKDB_PATH", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data", "quotes.duckdb"))
SQLITE_PATH = os.environ.get("HSA_SQLITE_PATH", "")  # empty → use SQLiteStore default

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
    check_port = int(os.environ.get("HSA_PORT", "8000"))
    if os.path.exists(PID_FILE):
        try:
            with open(PID_FILE, "r") as f:
                content = f.read().strip()
            if content:
                existing_pid = int(content)
                if existing_pid != current_pid and is_pid_running(existing_pid):
                    import socket
                    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    s.settimeout(0.5)
                    port_in_use = s.connect_ex(("127.0.0.1", check_port)) == 0
                    s.close()
                    if not port_in_use:
                        os.remove(PID_FILE)
                        print(f"[PID] 旧 PID 文件已清理（{check_port} 端口未被占用）。")
                    else:
                        print(f"ERROR: {check_port} 端口已被占用 (PID: {existing_pid})。")
                        print("请关闭占用此端口的程序后再试。")
                        sys.exit(1)
        except (ValueError, PermissionError):
            pass

    with open(PID_FILE, "w") as f:
        f.write(str(current_pid))

def run_startup_gc(sqlite_path: str = ""):
    print("[Startup GC] 正在执行启动期数据库垃圾回收与自愈机制...")
    from hot_stock_agent.storage.db_initializer import recover_stale_runs
    recover_stale_runs(sqlite_path or None)
    store = SQLiteStore(sqlite_path or None)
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
    run_startup_gc(SQLITE_PATH)

    # 2.5 初始化任务服务与后台线程运行器
    sqlite_store = SQLiteStore(SQLITE_PATH or None)
    task_service = TaskService(sqlite_store)
    task_runner = TaskRunner(task_service)

    app.state.sqlite_store = sqlite_store
    app.state.task_service = task_service
    app.state.task_runner = task_runner

    # 3. 初始化 DuckDB 行情库连接 (threading 串行化写入)
    print("[DuckDB] 正在初始化行情库...")
    try:
        duck_store = DuckDBStore(str(DUCKDB_PATH))
        # initialize tables on first write
        with duck_store.get_conn(write_mode=True):
            pass
        app.state.duck_store = duck_store
        print("[DuckDB] 行情库连接初始化成功。")
    except TooManyRetriesError as e:
        print(f"CRITICAL: DuckDB 行情库连接失败。原因: {e}")
        # 如果获取失败，需要删除 PID 文件并强制退出
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
        sys.exit(1)
        
    # 3.5 初始化自动盯盘服务并启动后台线程 (测试环境可跳过)
    if _monitor_daemon_enabled():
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
                monitor_stop_event.wait(10.0)
            print("[Monitor Thread] 自动盯盘后台线程安全退出。")

        monitor_thread = threading.Thread(target=monitor_thread_func, name="PositionMonitorDaemon", daemon=True)
        monitor_thread.start()
        app.state.monitor_thread = monitor_thread

    # 4. 初始化本机调度服务并启动后台 tick 线程 (测试环境可跳过)
    if _scheduler_daemon_enabled():
        print("[Scheduler] 正在初始化本机定时任务调度服务...")
        from hot_stock_agent.services.scheduler_service import SchedulerService
        scheduler_service = SchedulerService(sqlite_store, task_runner, duck_store)
        try:
            scheduler_service.seed_default_jobs()
        except Exception as exc:
            print(f"[Scheduler] seed_default_jobs 失败: {exc}，调度服务继续运行。")
        app.state.scheduler_service = scheduler_service

        scheduler_stop_event = threading.Event()
        app.state.scheduler_stop_event = scheduler_stop_event

        def scheduler_thread_func():
            print("[Scheduler Thread] 调度后台线程已启动（默认全局关闭，唤醒后检测到未启用则跳过所有任务）。")
            while not scheduler_stop_event.is_set():
                try:
                    scheduler_service.tick()
                except Exception as ex:
                    print(f"[Scheduler Thread] tick 异常: {ex}")
                scheduler_stop_event.wait(30.0)
            print("[Scheduler Thread] 调度后台线程安全退出。")

        scheduler_thread = threading.Thread(target=scheduler_thread_func, name="SchedulerDaemon", daemon=True)
        scheduler_thread.start()
        app.state.scheduler_thread = scheduler_thread

    yield

    # --- 关闭期 ---
    print("[Shutdown] 正在关闭 Web 服务实例...")

    # 停止调度守护线程
    if hasattr(app.state, "scheduler_stop_event") and app.state.scheduler_stop_event is not None:
        print("[Shutdown] 正在停止调度线程...")
        app.state.scheduler_stop_event.set()
        if hasattr(app.state, "scheduler_thread") and app.state.scheduler_thread is not None:
            app.state.scheduler_thread.join(timeout=3.0)
            print("[Shutdown] 调度线程已安全退出。")

    # 停止盯盘守护线程 (仅当启动过)
    if hasattr(app.state, "monitor_stop_event") and app.state.monitor_stop_event is not None:
        print("[Shutdown] 正在停止自动盯盘线程...")
        app.state.monitor_stop_event.set()
        if hasattr(app.state, "monitor_thread") and app.state.monitor_thread is not None:
            app.state.monitor_thread.join(timeout=3.0)
            print("[Shutdown] 自动盯盘线程已安全退出。")

    # DuckDB get_conn() releases lock automatically on context exit, no explicit close needed
        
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
    llm_provider: Optional[str] = None
    llm_api_base: Optional[str] = None
    llm_api_key: Optional[str] = None
    llm_model: Optional[str] = None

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

@app.get("/api/v1/premarket/runs")
def get_premarket_runs(trade_date: Optional[str] = None):
    """返回当天所有盘前工作流运行状态，前端刷新后恢复轮询。"""
    if not trade_date:
        trade_date = datetime.now().strftime("%Y%m%d")
    sqlite_store: SQLiteStore = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        rows = conn.execute("""
            SELECT run_id, task_id, status, started_at, finished_at, summary
            FROM workflow_runs
            WHERE trade_date = ? AND workflow_type = 'premarket'
            ORDER BY started_at DESC
        """, (trade_date,)).fetchall()
    return {"trade_date": trade_date, "runs": [dict(r) for r in rows]}


@app.get("/api/v1/premarket/results")
def get_premarket_results(trade_date: Optional[str] = None):
    from hot_stock_agent.storage.db_initializer import recover_stale_runs
    recover_stale_runs(SQLITE_PATH or None)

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
                SELECT code, name, layer, total_score, score_details_json, theme, buy_trigger_condition, reference_price, created_at, candidate_bucket, snapshot_id,
                       dragon_type, dragon_confidence, dragon_reason, dragon_verify, trade_plan_json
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
            "candidate_bucket": row[9] if len(row) > 9 else "unknown",
            "snapshot_id": row[10] if len(row) > 10 else None,
            "dragon_type": row[11] if len(row) > 11 else None,
            "dragon_confidence": row[12] if len(row) > 12 else None,
            "dragon_reason": row[13] if len(row) > 13 else None,
            "dragon_verify": row[14] if len(row) > 14 else None,
            "trade_plan_json": row[15] if len(row) > 15 else None,
        })

    # P7.6: 如果任一结果缺少 dragon_type，自动增强
    if results and any(r.get("dragon_type") is None for r in results):
        try:
            from hot_stock_agent.services.dragon_identifier import DragonIdentifier
            from hot_stock_agent.services.trade_plan_generator import TradePlanGenerator

            enriched = DragonIdentifier().identify(results)
            enriched = TradePlanGenerator().generate(enriched)

            with duck_store.get_conn(write_mode=True) as write_conn:
                for s in enriched:
                    write_conn.execute(
                        """UPDATE strategy_snapshots
                           SET dragon_type=?, dragon_confidence=?, dragon_reason=?,
                               dragon_verify=?, trade_plan_json=?
                           WHERE snapshot_id=?""",
                        (s.get("dragon_type"), s.get("dragon_confidence"),
                         s.get("dragon_reason"), s.get("dragon_verify"),
                         s.get("trade_plan_json"), s.get("snapshot_id")),
                    )
            results = enriched
        except Exception as exc:
            print(f"[P7.6] enrichment failed, returning unenriched results: {exc}")

    return {
        "trade_date": trade_date,
        "run_id": latest_run_id,
        "count": len(results),
        "results": results
    }

# 2.5 盘前决策页聚合接口
@app.get("/api/v1/premarket/decision")
def get_premarket_decision(trade_date: Optional[str] = None):
    sqlite_store: SQLiteStore = app.state.sqlite_store
    duck_store: DuckDBStore = app.state.duck_store
    if not trade_date:
        trade_date = datetime.now().strftime("%Y%m%d")
    from hot_stock_agent.services.premarket_decision_service import PremarketDecisionService
    service = PremarketDecisionService(sqlite_store, duck_store)
    result = service.get_decision(trade_date)
    if result.get("status") == "error":
        raise HTTPException(status_code=500, detail=result.get("message", "盘前决策数据聚合失败"))
    return result


class AIReviewRequest(BaseModel):
    trade_date: str
    run_id: str
    scope: str = "premarket_decision"


@app.post("/api/v1/premarket/ai-review")
def run_ai_review(req: AIReviewRequest):
    sqlite_store: SQLiteStore = app.state.sqlite_store
    duck_store: DuckDBStore = app.state.duck_store
    from hot_stock_agent.services.ai_review_service import AIReviewService
    service = AIReviewService(sqlite_store, duck_store)
    result = service.run_review(trade_date=req.trade_date, run_id=req.run_id, scope=req.scope)
    if result["status"] == "not_configured":
        return {"status": "not_configured", "message": result["message"], "review_id": None}
    return result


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
        elif key == "llm_api_key" and val:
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
    try:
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
            for llm_key in ("llm_provider", "llm_api_base", "llm_api_key", "llm_model"):
                val = getattr(settings, llm_key, None)
                if val is not None and val != "******":
                    cursor.execute(
                        "INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)",
                        (llm_key, val),
                    )
        return {"status": "success", "message": "配置已保存"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"数据库写入失败: {e}")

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
    reason: Optional[str] = None
    discipline_tag: Optional[str] = None
    source_alert_id: Optional[str] = None
    notes: Optional[str] = None
    fee: float = 0.0
    tax: float = 0.0

class ExitStrategyUpdate(BaseModel):
    stop_loss_pct: Optional[float] = None
    target_profit_pct: Optional[float] = None
    trailing_trigger_pct: Optional[float] = None
    trailing_drawdown_pct: Optional[float] = None
    hard_exit_conditions: Optional[str] = None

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
    sqlite_store: SQLiteStore = app.state.sqlite_store
    duck_store: DuckDBStore = app.state.duck_store
    plan_id = f"plan_{req.code}_{int(time.time())}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 反查 strategy_snapshots 获取快照字段（candidate_bucket / reference_price / run_id）
    snapshot_info = None
    if req.source_snapshot_id:
        try:
            with duck_store.get_conn(write_mode=False) as read_conn:
                row = read_conn.execute(
                    """SELECT candidate_bucket, reference_price, reference_price_source,
                              reference_price_time, run_id
                       FROM strategy_snapshots WHERE snapshot_id = ?""",
                    (req.source_snapshot_id,)
                ).fetchone()
            if row:
                snapshot_info = {
                    "candidate_bucket": row[0],
                    "reference_price": row[1],
                    "reference_price_source": row[2],
                    "reference_price_time": row[3],
                    "run_id": row[4],
                }
        except Exception:
            pass

    # 来源校验：有快照时以数据库 candidate_bucket 推导 source，覆盖前端传入值
    if snapshot_info:
        bucket = snapshot_info["candidate_bucket"]
        if bucket == "watch_11_20":
            raise HTTPException(
                status_code=400,
                detail="观察池标的（Top11-20）不允许创建买入计划"
            )
        elif bucket == "core_1_3":
            derived_source = "core_candidate"
        elif bucket == "backup_4_10":
            derived_source = "upgrade_backup"
        else:
            raise HTTPException(status_code=400, detail=f"未知候选池分层: {bucket}")
    else:
        # 无有效快照时，core_candidate / upgrade_backup 必须传 source_snapshot_id
        if req.source in ("core_candidate", "upgrade_backup"):
            raise HTTPException(
                status_code=400,
                detail="核心/备选池计划必须指定有效的 source_snapshot_id"
            )
        derived_source = req.source

    # upgrade_backup 必须填写提升理由
    if derived_source == 'upgrade_backup':
        if not req.upgrade_reason or len(req.upgrade_reason.strip()) < 10:
            raise HTTPException(status_code=400, detail="备选提升为计划必须填写提升原由，且不少于 10 个字。")

    # 参考价约束：P2 候选池计划必须依赖快照有效参考价
    if snapshot_info and derived_source in ("core_candidate", "upgrade_backup"):
        ref_price_db = snapshot_info.get("reference_price")
        if ref_price_db is None or ref_price_db <= 0:
            raise HTTPException(
                status_code=400,
                detail="该快照缺少有效参考价，禁止创建买入计划"
            )

    # 重复克隆保护：同一 source_snapshot_id 的未取消计划不能重复创建
    if req.source_snapshot_id:
        with sqlite_store.get_conn() as conn:
            existing = conn.execute(
                "SELECT plan_id FROM buy_plans WHERE source_snapshot_id = ? AND status = 'planned'",
                (req.source_snapshot_id,)
            ).fetchone()
        if existing:
            raise HTTPException(
                status_code=409,
                detail=f"该标的已有未确认的买入计划 ({existing['plan_id']})，请勿重复创建。"
            )

    # 参考价以数据库快照为准，仅当快照无参考价时回退到请求体
    if snapshot_info and snapshot_info["reference_price"] is not None and snapshot_info["reference_price"] > 0:
        ref_price = snapshot_info["reference_price"]
        ref_source = snapshot_info["reference_price_source"] or "close_price"
        ref_time = snapshot_info["reference_price_time"] or now_str
    else:
        ref_price = req.reference_price or req.price
        ref_source = req.reference_price_source or "user_input"
        ref_time = req.reference_price_time or now_str

    plan_run_id = snapshot_info["run_id"] if snapshot_info else None

    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        planned = req.planned_price or req.price
        cursor.execute("""
            INSERT INTO buy_plans (plan_id, run_id, code, name, price, reference_price, reference_price_source,
                reference_price_time, planned_price, quantity, status, source, source_snapshot_id,
                planned_at, notes, upgrade_reason)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned', ?, ?, ?, ?, ?)
        """, (plan_id, plan_run_id, req.code, req.name, req.price, ref_price, ref_source, ref_time, planned,
              req.quantity, derived_source, req.source_snapshot_id, now_str, req.notes, req.upgrade_reason))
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
        with duck_store.get_conn(write_mode=False) as read_conn:
            row = read_conn.execute("""
                SELECT adj_factor, trade_date
                FROM adj_factors
                WHERE code = ? AND trade_date <= ?
                ORDER BY trade_date DESC
                LIMIT 1
            """, (req.code, trade_date)).fetchone()
        if row:
            adj_factor = float(row[0])
            adj_basis_date = row[1]
    except Exception as e:
        print(f"[ConfirmBuy] 查询复权因子失败，原因可能是 adj_factors 表未就绪或未同步: {e}")
        
    position_id = f"pos_{req.code}_{int(time.time())}"
    trade_id = f"tr_{req.code}_{int(time.time())}"
    amount = req.price * req.quantity

    # 查询关联计划的来源字段
    plan_source_snapshot_id = None
    plan_candidate_bucket = None
    plan_upgrade_reason = None
    if req.plan_id:
        with sqlite_store.get_conn() as conn:
            plan_row = conn.execute(
                "SELECT source_snapshot_id, upgrade_reason, status FROM buy_plans WHERE plan_id = ?",
                (req.plan_id,)
            ).fetchone()
        if not plan_row:
            raise HTTPException(status_code=404, detail=f"买入计划 {req.plan_id} 不存在。")
        if plan_row["status"] != "planned":
            raise HTTPException(status_code=400, detail=f"买入计划状态为 '{plan_row['status']}'，无法重复确认。")
        plan_source_snapshot_id = plan_row["source_snapshot_id"]
        plan_upgrade_reason = plan_row["upgrade_reason"]
        if plan_source_snapshot_id:
            try:
                with duck_store.get_conn(write_mode=False) as read_conn:
                    snap_row = read_conn.execute(
                        "SELECT candidate_bucket FROM strategy_snapshots WHERE snapshot_id = ?",
                        (plan_source_snapshot_id,)
                    ).fetchone()
                if snap_row:
                    plan_candidate_bucket = snap_row[0]
            except Exception:
                pass

    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()

        # 1. 插入成交记录（携带 plan_id）
        cursor.execute("""
            INSERT INTO trades (trade_id, position_id, plan_id, code, name, side, price, quantity, trade_time, amount)
            VALUES (?, ?, ?, ?, ?, 'buy', ?, ?, ?, ?)
        """, (trade_id, position_id, req.plan_id, req.code, req.name, req.price, req.quantity, trade_time, amount))

        # 2. 如果有关联计划，更新其状态
        if req.plan_id:
            cursor.execute("UPDATE buy_plans SET status = 'confirmed' WHERE plan_id = ?", (req.plan_id,))

        # 3. 插入持仓记录（携带来源追溯字段）
        cursor.execute("""
            INSERT INTO positions (
                position_id, code, name, quantity, available_quantity, cost_price,
                current_price, status, adj_factor_at_open, adj_factor_basis_date, opened_at,
                source_snapshot_id, candidate_bucket, upgrade_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?)
        """, (
            position_id, req.code, req.name, req.quantity, req.quantity, req.price,
            req.price, adj_factor, adj_basis_date, trade_time,
            plan_source_snapshot_id, plan_candidate_bucket, plan_upgrade_reason,
        ))

        # 4. 为持仓创建离场策略（幂等）
        ensure_exit_strategy_for_position(conn, position_id)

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
    duck_store: DuckDBStore = app.state.duck_store
    service = TradeCloseService(sqlite_store, duck_store)
    try:
        return service.record_sell(
            position_id=position_id,
            price=req.price,
            quantity=req.quantity,
            trade_time=req.trade_time,
            reason=req.reason,
            discipline_tag=req.discipline_tag,
            source_alert_id=req.source_alert_id,
            notes=req.notes,
            fee=req.fee,
            tax=req.tax,
        )
    except TradeCloseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

# 4.7 真实交易复盘接口
@app.get("/api/v1/trading/trade-review")
def get_trade_review(window: str = "1m"):
    if window not in ("1w", "1m", "1y", "all"):
        raise HTTPException(status_code=400, detail="无效的 window 参数，可选: 1w, 1m, 1y, all")
    service = TradeReviewService(app.state.sqlite_store)
    return service.get_review_dashboard(window=window)

# 4.8 警报接口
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

# 4.8 持仓仪表盘接口
@app.get("/api/v1/trading/position-dashboard")
def get_position_dashboard():
    sqlite_store: SQLiteStore = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT p.*,
                   es.stop_loss_pct, es.target_profit_pct, es.trailing_trigger_pct,
                   es.trailing_drawdown_pct, es.is_trailing_active, es.highest_price_since_open,
                   es.highest_profit_pct, es.trigger_status, es.triggered_at,
                   es.hard_exit_conditions,
                   (SELECT alert_type FROM alerts WHERE position_id = p.position_id ORDER BY trigger_time DESC LIMIT 1) as latest_alert_type,
                   (SELECT message FROM alerts WHERE position_id = p.position_id ORDER BY trigger_time DESC LIMIT 1) as latest_alert_message,
                   (SELECT trigger_time FROM alerts WHERE position_id = p.position_id ORDER BY trigger_time DESC LIMIT 1) as latest_alert_time,
                   (SELECT COUNT(*) FROM alerts WHERE position_id = p.position_id AND is_read = 0) as unread_alert_count
            FROM positions p
            LEFT JOIN exit_strategies es ON p.position_id = es.position_id
            ORDER BY p.opened_at DESC
        """)
        rows = cursor.fetchall()

    dashboard = []
    for row in rows:
        d = dict(row)
        if d.get("current_price") and d.get("cost_price") and d.get("quantity"):
            d["current_value"] = d["current_price"] * d["quantity"]
            d["unrealized_pnl"] = (d["current_price"] - d["cost_price"]) * d["quantity"]
            d["return_pct"] = round((d["current_price"] - d["cost_price"]) / d["cost_price"] * 100, 2)
        else:
            d["current_value"] = 0.0
            d["unrealized_pnl"] = 0.0
            d["return_pct"] = 0.0
        dashboard.append(d)

    return {"positions": dashboard, "total_count": len(dashboard)}

# 4.9 更新持仓离场策略
@app.post("/api/v1/trading/positions/{position_id}/exit-strategy")
def update_position_exit_strategy(position_id: str, req: ExitStrategyUpdate):
    sqlite_store: SQLiteStore = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT position_id, status FROM positions WHERE position_id = ?", (position_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="持仓不存在")
        if row["status"] != "open":
            raise HTTPException(status_code=400, detail="已关闭持仓不允许修改离场策略")

        payload = {}
        if req.stop_loss_pct is not None:
            if req.stop_loss_pct >= 0:
                raise HTTPException(status_code=400, detail="止损百分比必须为负数")
            payload["stop_loss_pct"] = req.stop_loss_pct
        if req.target_profit_pct is not None:
            if req.target_profit_pct <= 0:
                raise HTTPException(status_code=400, detail="目标止盈百分比必须为正数")
            payload["target_profit_pct"] = req.target_profit_pct
        if req.trailing_trigger_pct is not None:
            if req.trailing_trigger_pct <= 0:
                raise HTTPException(status_code=400, detail="移动止盈触发百分比必须为正数")
            payload["trailing_trigger_pct"] = req.trailing_trigger_pct
        if req.trailing_drawdown_pct is not None:
            if req.trailing_drawdown_pct <= 0:
                raise HTTPException(status_code=400, detail="移动止盈回撤百分比必须为正数")
            payload["trailing_drawdown_pct"] = req.trailing_drawdown_pct
        if req.hard_exit_conditions is not None:
            payload["hard_exit_conditions"] = req.hard_exit_conditions

        ensure_exit_strategy_for_position(conn, position_id)
        update_exit_strategy(conn, position_id, payload)

    return {"status": "success", "message": "离场策略已更新"}

# 4.10 手动触发盯盘运行
@app.post("/api/v1/trading/monitor/run-once")
def run_monitor_once():
    monitor_service: PositionMonitorService = app.state.monitor_service
    try:
        result = monitor_service.monitor_positions()
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"盯盘执行异常: {str(e)}")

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
    # 前端 Token 字段已脱敏展示为 ******，此时应从数据库读取真实 Token
    token_to_test = req.token
    if token_to_test == "******":
        token_to_test = sync_service._get_token_from_settings()
    success = sync_service.test_token(token_to_test)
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
    sqlite_store = app.state.sqlite_store
    duck_store = app.state.duck_store

    memory_service = StrategyMemoryService(sqlite_store, duck_store)
    outcome_service = StrategyOutcomeService(sqlite_store, duck_store)
    metrics_service = StrategyMetricsService(sqlite_store, duck_store)

    sync_result = memory_service.sync_memory_items()
    outcome_result = outcome_service.compute_due_outcomes()
    metrics_result = metrics_service.rebuild_metrics()

    return {
        "status": "success",
        "sync": sync_result,
        "outcomes": outcome_result,
        "metrics": metrics_result,
    }

@app.get("/api/v1/backtest/statistics")
def get_backtest_statistics(time_frame: str = 'all'):
    if time_frame not in ('1w', '1m', '1y', 'all'):
        raise HTTPException(status_code=400, detail="不支持的时间范围参数")
    sqlite_store = app.state.sqlite_store
    duck_store = app.state.duck_store
    metrics_service = StrategyMetricsService(sqlite_store, duck_store)
    return metrics_service.get_metrics_dashboard(window_name=time_frame, horizon_days=5)

# 7. P4: 策略记忆专用接口
class _SyncRequest(BaseModel):
    trade_date: Optional[str] = None

@app.post("/api/v1/strategy-memory/sync")
def strategy_memory_sync(body: _SyncRequest = None):
    sqlite_store = app.state.sqlite_store
    duck_store = app.state.duck_store
    service = StrategyMemoryService(sqlite_store, duck_store)
    trade_date = body.trade_date if body else None
    return service.sync_memory_items(trade_date=trade_date)

@app.post("/api/v1/strategy-memory/compute-outcomes")
def strategy_memory_compute_outcomes():
    sqlite_store = app.state.sqlite_store
    duck_store = app.state.duck_store
    service = StrategyOutcomeService(sqlite_store, duck_store)
    return service.compute_due_outcomes()

@app.post("/api/v1/strategy-memory/rebuild-metrics")
def strategy_memory_rebuild_metrics(metric_date: Optional[str] = None):
    sqlite_store = app.state.sqlite_store
    duck_store = app.state.duck_store
    service = StrategyMetricsService(sqlite_store, duck_store)
    return service.rebuild_metrics(metric_date=metric_date)

@app.get("/api/v1/strategy-memory/dashboard")
def strategy_memory_dashboard(window: str = "1m", horizon: int = 5):
    if window not in ("1w", "1m", "1y", "all"):
        raise HTTPException(status_code=400, detail="无效的 window 参数，支持: 1w, 1m, 1y, all")
    sqlite_store = app.state.sqlite_store
    duck_store = app.state.duck_store
    service = StrategyMetricsService(sqlite_store, duck_store)
    return service.get_metrics_dashboard(window_name=window, horizon_days=horizon)


@app.get("/api/v1/daily-dashboard")
def get_daily_dashboard(trade_date: Optional[str] = None):
    if trade_date is not None:
        if len(trade_date) != 8 or not trade_date.isdigit():
            raise HTTPException(status_code=400, detail="trade_date 必须使用 YYYYMMDD 格式")

    from hot_stock_agent.services.daily_dashboard_service import DailyDashboardService

    service = DailyDashboardService(app.state.sqlite_store, app.state.duck_store)
    return service.get_dashboard(trade_date=trade_date)


class PostmarketReviewGenerateRequest(BaseModel):
    trade_date: Optional[str] = None
    force: bool = False


def _validate_trade_date_or_400(trade_date: Optional[str]):
    if trade_date is not None and (len(trade_date) != 8 or not trade_date.isdigit()):
        raise HTTPException(status_code=400, detail="trade_date 必须使用 YYYYMMDD 格式")


@app.get("/api/v1/postmarket-review")
def get_postmarket_review(trade_date: Optional[str] = None):
    _validate_trade_date_or_400(trade_date)
    from hot_stock_agent.services.postmarket_review_service import PostmarketReviewService

    service = PostmarketReviewService(app.state.sqlite_store, app.state.duck_store)
    return service.get_review(trade_date=trade_date)


@app.post("/api/v1/postmarket-review/generate")
def generate_postmarket_review(req: PostmarketReviewGenerateRequest):
    _validate_trade_date_or_400(req.trade_date)
    from hot_stock_agent.services.postmarket_review_service import PostmarketReviewService

    service = PostmarketReviewService(app.state.sqlite_store, app.state.duck_store)
    try:
        return service.generate_review(trade_date=req.trade_date, force=req.force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---- P7.5 系统维护 API ----
class ClearTradingDataRequest(BaseModel):
    confirm_text: str


@app.get("/api/v1/maintenance/trading-data-preview")
def get_maintenance_trading_data_preview():
    from hot_stock_agent.services.maintenance_service import MaintenanceService

    service = MaintenanceService(app.state.sqlite_store, app.state.duck_store)
    return service.preview_clear_trading_data()


@app.post("/api/v1/maintenance/clear-test-trading-data")
def post_maintenance_clear_test_trading_data(req: ClearTradingDataRequest):
    from hot_stock_agent.services.maintenance_service import MaintenanceService

    service = MaintenanceService(app.state.sqlite_store, app.state.duck_store)
    try:
        return service.clear_test_trading_data(confirm_text=req.confirm_text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/v1/maintenance/recompute-statistics")
def post_maintenance_recompute_statistics():
    from hot_stock_agent.services.maintenance_service import MaintenanceService

    service = MaintenanceService(app.state.sqlite_store, app.state.duck_store)
    task_runner = getattr(app.state, 'task_runner', None)
    try:
        return service.recompute_statistics(task_runner=task_runner)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.get("/api/v1/maintenance/backups")
def get_maintenance_backups():
    sqlite_store = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        rows = conn.execute(
            "SELECT backup_id, trade_date, backup_path, file_size, tables_cleared, rows_deleted, created_at FROM maintenance_backups ORDER BY created_at DESC LIMIT 50"
        ).fetchall()
    return {"backups": [dict(row) for row in rows]}


# ---- P7.5-D 交易日历 API ----
class CalendarSyncRequest(BaseModel):
    start_date: str
    end_date: str


@app.get("/api/v1/calendar/today")
def get_calendar_today(date: Optional[str] = None):
    from hot_stock_agent.services.trading_calendar_service import TradingCalendarService
    service = TradingCalendarService(app.state.sqlite_store)
    return {"calendar": service.get_day_status(date)}


@app.post("/api/v1/calendar/sync")
def post_calendar_sync(req: CalendarSyncRequest):
    from hot_stock_agent.services.trading_calendar_service import TradingCalendarService
    service = TradingCalendarService(app.state.sqlite_store)
    try:
        return service.sync_calendar(req.start_date, req.end_date)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"交易日历同步失败: {exc}")


# ---- P7.5 定时任务 API ----
class SchedulerEnabledRequest(BaseModel):
    enabled: bool


class JobEnabledRequest(BaseModel):
    enabled: bool


@app.get("/api/v1/scheduler/jobs")
def get_scheduler_jobs(date: Optional[str] = None):
    from hot_stock_agent.services.scheduler_service import SchedulerService
    from hot_stock_agent.services.trading_calendar_service import TradingCalendarService

    task_runner = getattr(app.state, 'task_runner', None)
    if task_runner is None:
        from hot_stock_agent.services.task_service import TaskService, TaskRunner
        task_service = TaskService(app.state.sqlite_store)
        task_runner = TaskRunner(task_service)

    service = SchedulerService(app.state.sqlite_store, task_runner, app.state.duck_store)
    service.seed_default_jobs()
    calendar = TradingCalendarService(app.state.sqlite_store).get_day_status(date)
    return {
        "enabled": service.is_enabled(),
        "jobs": service.list_jobs(),
        "calendar": calendar,
    }


@app.post("/api/v1/scheduler/enabled")
def set_scheduler_enabled(req: SchedulerEnabledRequest):
    from hot_stock_agent.services.scheduler_service import SchedulerService
    from hot_stock_agent.services.task_service import TaskService, TaskRunner

    task_runner = getattr(app.state, 'task_runner', None)
    if task_runner is None:
        task_service = TaskService(app.state.sqlite_store)
        task_runner = TaskRunner(task_service)

    service = SchedulerService(app.state.sqlite_store, task_runner, app.state.duck_store)
    service.set_enabled(req.enabled)
    return {"enabled": service.is_enabled()}


@app.post("/api/v1/scheduler/jobs/{job_id}/enabled")
def set_scheduler_job_enabled(job_id: str, req: JobEnabledRequest):
    sqlite_store = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        existing = conn.execute(
            "SELECT job_id FROM scheduler_jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="任务不存在")
        conn.execute(
            "UPDATE scheduler_jobs SET enabled = ? WHERE job_id = ?",
            (1 if req.enabled else 0, job_id),
        )
    return {"job_id": job_id, "enabled": req.enabled}


@app.post("/api/v1/scheduler/jobs/{job_id}/run-once")
def post_scheduler_job_run_once(job_id: str, date: Optional[str] = None):
    from hot_stock_agent.services.scheduler_service import SchedulerService
    from hot_stock_agent.services.task_service import TaskService, TaskRunner

    sqlite_store = app.state.sqlite_store
    task_runner = getattr(app.state, 'task_runner', None)
    if task_runner is None:
        task_service = TaskService(sqlite_store)
        task_runner = TaskRunner(task_service)

    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT job_type FROM scheduler_jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="任务不存在")

    now = datetime.strptime(date, "%Y%m%d") if date else datetime.now()
    service = SchedulerService(sqlite_store, task_runner, app.state.duck_store)
    return service.run_job_once(row["job_type"], now=now, manual=True)


# ---- P7.5 盘中雷达 API ----
@app.get("/api/v1/intraday/checkpoints")
def get_intraday_checkpoints():
    sqlite_store = app.state.sqlite_store
    with sqlite_store.get_conn() as conn:
        rows = conn.execute(
            "SELECT checkpoint_id, trade_date, time_label, data_status, generated_at "
            "FROM intraday_checkpoints ORDER BY created_at DESC LIMIT 50"
        ).fetchall()
    return {"checkpoints": [dict(row) for row in rows]}


@app.get("/api/v1/intraday/checkpoints/latest")
def get_intraday_checkpoints_latest():
    from hot_stock_agent.services.intraday_radar_service import IntradayRadarService
    service = IntradayRadarService(app.state.sqlite_store, app.state.duck_store)
    cp = service.get_latest_checkpoint()
    if cp is None:
        return {"checkpoint": None, "data_status": "missing"}
    return {"checkpoint": cp, "data_status": cp["data_status"]}


@app.post("/api/v1/intraday/run-once")
def post_intraday_run_once(
    trade_date: Optional[str] = None,
    time_label: str = "09:30",
):
    from hot_stock_agent.services.intraday_radar_service import IntradayRadarService
    trade_date = trade_date or datetime.now().strftime("%Y%m%d")
    service = IntradayRadarService(app.state.sqlite_store, app.state.duck_store)
    return service.run_checkpoint(trade_date=trade_date, time_label=time_label)


@app.get("/api/v1/intraday/sector-radar/latest")
def get_intraday_sector_radar_latest():
    from hot_stock_agent.services.intraday_radar_service import IntradayRadarService
    service = IntradayRadarService(app.state.sqlite_store, app.state.duck_store)
    return service.get_latest_sector_radar()


@app.get("/api/v1/intraday/news-radar/latest")
def get_intraday_news_radar_latest():
    from hot_stock_agent.services.cls_news_radar_service import ClsNewsRadarService
    service = ClsNewsRadarService(app.state.sqlite_store, app.state.duck_store)
    result = service.get_latest_analysis()
    if result is None:
        return {"analysis": None, "data_status": "missing"}
    return {"analysis": result, "data_status": result["data_status"]}

def _monitor_daemon_enabled() -> bool:
    """持仓盯盘只响应自己的环境开关。"""
    return not os.environ.get("HSA_DISABLE_MONITOR")


def _scheduler_daemon_enabled() -> bool:
    """调度器使用独立环境开关，不与持仓盯盘开关耦合。"""
    return not os.environ.get("HSA_DISABLE_SCHEDULER")

