# Hot Stock Agent Web P-1 Redo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 返工 Hot Stock Agent Web P-1 数据库基线，让 Web 盘前流程可以稳定写入 SQLite/DuckDB、读取 Top20、保护 Token、前端 lint/build 通过。

**Architecture:** 先修存储契约，再修盘前持久化，再修 API/前端。SQLite 保存业务账本、任务、报告、配置；DuckDB 保存行情、策略快照、候选与盘中快照。所有写入必须可测试、可追溯，实时数据失败不得用本地历史文件伪装。

**Tech Stack:** Python 3.11, FastAPI, SQLite, DuckDB, portalocker, pytest, React, Vite, ESLint.

---

## 0. 当前返工边界

本计划只做 **P-1 数据库基线返工**，不推进 P1-P4。

必须修复上一轮审查发现的 8 个阻塞：

1. `DuckDBStore` 缺少 `get_conn()`，导致盘前写库和 API 读取必崩。
2. `strategy_snapshots.snapshot_id` 被 Top20 共用，`INSERT OR REPLACE` 只剩 1 条。
3. 盘前快照仍从 `score` 取值，导致 `total_score = 0.0`。
4. `task_runs` 表缺 `created_at/updated_at`，`TaskService.create_task_run()` 必崩。
5. 保存设置会把真实 Token 覆盖成 `"******"`。
6. 前端买入计划价格仍回退到评分或 `10.0`，违反真实价格溯源。
7. `buy_plans` 缺数据库级 `upgrade_reason` CHECK 约束。
8. `npm run lint` 失败，不能交付。

禁止事项：

- 不执行 `git reset --hard`、`git checkout --`、删除用户数据目录。
- 不修改候选池策略、评分权重、交易买卖规则。
- 不自动下单，不接入任何券商交易 API。
- 不用本地历史行情伪装实时结果。
- 不把 P1-P4 功能混进 P-1。

---

## 1. 文件职责图

### 必须修改

- `hot_stock_agent/storage/db_initializer.py`
  - 只负责建表、迁移、WAL、DuckDB 表初始化、陈旧 workflow 恢复。
  - 不访问网络。
  - 不静默重建含业务数据的数据库。

- `hot_stock_agent/storage/sqlite_store.py`
  - 只提供 SQLite 连接上下文。
  - 初始化时调用 `DBInitializer._init_sqlite()`。

- `hot_stock_agent/storage/duckdb_store.py`
  - 提供 `get_conn(write_mode: bool)` 上下文管理器。
  - 写模式使用 `portalocker` 串行化；读模式只读连接。
  - 不在初始化阶段释放锁制造并发窗口。

- `hot_stock_agent/services/premarket_persistence.py`
  - 新建纯函数模块，将盘前预测转换成 DuckDB 快照行。
  - 负责唯一 `snapshot_id`、`candidate_bucket`、`total_score`、`reference_price` 映射。

- `hot_stock_agent/services/premarket_service.py`
  - 调用 `premarket_persistence.py`。
  - 使用 workflow 状态机：`running -> success/failed`。
  - 写 SQLite report + DuckDB Top20 必须同一个 `run_id`。

- `hot_stock_agent/web/backend/app.py`
  - API 只读 `status='success'` 的最新 workflow。
  - 设置保存时忽略 `"******"` 占位符。
  - 创建买入计划时后端校验 `upgrade_reason` 和真实价格。

- `hot_stock_agent/web/frontend/src/App.jsx`
  - 移除价格回退到评分或 `10.0`。
  - 修复 React hooks lint。
  - Top1-3 可克隆，Top4-10 必须提升原因，Top11-20 不交易。

- `hot_stock_agent/pyproject.toml`
  - 保留必要依赖：`fastapi`、`uvicorn`、`duckdb`、`portalocker`。

### 必须新增/修复测试

- `hot_stock_agent/tests/test_web_p1_schema_contract.py`
- `hot_stock_agent/tests/test_duckdb_store.py`
- `hot_stock_agent/tests/test_premarket_persistence.py`
- `hot_stock_agent/tests/test_web_api_p1_contract.py`
- `hot_stock_agent/tests/test_duckdb_concurrency.py`

---

## Task 1: 修复 SQLite Schema 与 TaskService 契约

**Files:**
- Modify: `hot_stock_agent/storage/db_initializer.py`
- Modify: `hot_stock_agent/storage/sqlite_store.py`
- Test: `hot_stock_agent/tests/test_web_p1_schema_contract.py`

- [ ] **Step 1: 写失败测试**

在 `hot_stock_agent/tests/test_web_p1_schema_contract.py` 写入：

```python
import sqlite3
from pathlib import Path

import pytest

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.services.task_service import TaskService


def _columns(db_path: Path, table: str) -> set[str]:
    with sqlite3.connect(db_path) as conn:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def test_task_runs_schema_matches_task_service(tmp_path):
    db_path = tmp_path / "web_system.db"
    store = SQLiteStore(str(db_path))
    service = TaskService(store)

    service.create_task_run("task_1", "盘前测试任务")
    task = service.get_task_status("task_1")

    assert task["task_id"] == "task_1"
    assert task["status"] == "pending"
    assert "created_at" in _columns(db_path, "task_runs")
    assert "updated_at" in _columns(db_path, "task_runs")


def test_buy_plans_schema_has_real_price_and_upgrade_check(tmp_path):
    db_path = tmp_path / "web_system.db"
    SQLiteStore(str(db_path))

    cols = _columns(db_path, "buy_plans")
    assert {
        "reference_price",
        "reference_price_source",
        "reference_price_time",
        "planned_price",
        "upgrade_reason",
    }.issubset(cols)

    with sqlite3.connect(db_path) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO buy_plans (
                    plan_id, code, name, reference_price, reference_price_source,
                    reference_price_time, planned_price, quantity, status, source,
                    upgrade_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "p1",
                    "000001.SZ",
                    "平安银行",
                    10.0,
                    "close_price",
                    "20260522",
                    10.1,
                    100,
                    "planned",
                    "upgrade_backup",
                    "太短",
                ),
            )
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_p1_schema_contract.py -q
```

Expected: 当前实现应失败，至少暴露 `task_runs has no column named created_at` 或 `buy_plans` 字段/约束不匹配。

- [ ] **Step 3: 修复 SQLite 表结构**

在 `db_initializer.py` 中确保：

- `task_runs` 包含 `created_at TIMESTAMP`、`updated_at TIMESTAMP`。
- `buy_plans` 使用设计字段：
  - `reference_price`
  - `reference_price_source`
  - `reference_price_time`
  - `planned_price`
  - `source`
  - `upgrade_reason`
- 加入 CHECK：

```sql
CONSTRAINT chk_upgrade_reason
CHECK (
    source != 'upgrade_backup'
    OR (
        upgrade_reason IS NOT NULL
        AND length(trim(upgrade_reason)) >= 10
    )
)
```

迁移要求：

- 如果旧表缺列，用 `ALTER TABLE ADD COLUMN` 补列。
- SQLite 不能用 `ALTER TABLE` 添加 CHECK 约束到旧表时，不要静默重建含业务数据的库。
- 如果 `buy_plans` 已有数据且需要重建 CHECK，停止并写中文迁移报告。
- 测试库或空库可以备份后重建。

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_p1_schema_contract.py -q
```

Expected: `2 passed`。

---

## Task 2: 重写 DuckDBStore 连接与写锁契约

**Files:**
- Modify: `hot_stock_agent/storage/duckdb_store.py`
- Modify: `hot_stock_agent/storage/db_initializer.py`
- Test: `hot_stock_agent/tests/test_duckdb_store.py`
- Test: `hot_stock_agent/tests/test_duckdb_concurrency.py`

- [ ] **Step 1: 写 `get_conn()` 契约测试**

在 `hot_stock_agent/tests/test_duckdb_store.py` 写入：

```python
from hot_stock_agent.storage.duckdb_store import DuckDBStore


def test_duckdb_store_get_conn_write_then_read(tmp_path):
    db_path = tmp_path / "quotes.duckdb"
    store = DuckDBStore(str(db_path))

    with store.get_conn(write_mode=True) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS t (id INTEGER PRIMARY KEY, name VARCHAR)")
        conn.execute("INSERT INTO t VALUES (1, 'ok')")

    with store.get_conn(write_mode=False) as conn:
        row = conn.execute("SELECT name FROM t WHERE id = 1").fetchone()

    assert row[0] == "ok"
```

- [ ] **Step 2: 重写并发测试为真实写入测试**

替换 `hot_stock_agent/tests/test_duckdb_concurrency.py`，核心必须验证 2 个独立进程共写 200 行：

```python
import multiprocessing as mp

from hot_stock_agent.storage.duckdb_store import DuckDBStore


def _worker(db_path: str, worker_id: int):
    store = DuckDBStore(db_path)
    with store.get_conn(write_mode=True) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS lock_test (id INTEGER PRIMARY KEY, worker INTEGER)")
        for i in range(100):
            conn.execute(
                "INSERT INTO lock_test VALUES (?, ?)",
                (worker_id * 1000 + i, worker_id),
            )


def test_duckdb_concurrent_writers_are_serialized(tmp_path):
    db_path = str(tmp_path / "quotes.duckdb")
    processes = [mp.Process(target=_worker, args=(db_path, idx)) for idx in (1, 2)]

    for process in processes:
        process.start()
    for process in processes:
        process.join(timeout=30)

    assert all(process.exitcode == 0 for process in processes)

    store = DuckDBStore(db_path)
    with store.get_conn(write_mode=False) as conn:
        count = conn.execute("SELECT COUNT(*) FROM lock_test").fetchone()[0]

    assert count == 200
```

- [ ] **Step 3: 运行测试确认失败**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_duckdb_store.py hot_stock_agent/tests/test_duckdb_concurrency.py -q
```

Expected: 当前实现应因 `get_conn` 缺失失败。

- [ ] **Step 4: 实现 `DuckDBStore.get_conn()`**

`duckdb_store.py` 使用 `contextmanager` 实现：

```python
from contextlib import contextmanager
import duckdb
import portalocker


class DuckDBStore:
    def __init__(self, db_path: str | None = None):
        ...

    @contextmanager
    def get_conn(self, write_mode: bool = False):
        lock = None
        conn = None
        try:
            if write_mode:
                lock = portalocker.Lock(self.lock_path, timeout=30)
                lock.acquire()
            conn = duckdb.connect(self.db_path, read_only=not write_mode)
            yield conn
        finally:
            if conn is not None:
                conn.close()
            if lock is not None:
                lock.release()
```

要求：

- 不在 `__init__` 中长期持有 DuckDB 写连接。
- 不在 `init_tables()` 中先释放锁再建表。
- `DBInitializer._init_duckdb()` 可以自己拿写锁建表。
- Web `app.state.duck_store` 可以保存 store 对象，但写锁只在 `get_conn(write_mode=True)` 内持有。

- [ ] **Step 5: 运行 DuckDB 测试确认通过**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_duckdb_store.py hot_stock_agent/tests/test_duckdb_concurrency.py -q
```

Expected: `2 passed`。

---

## Task 3: 修复盘前 Top20 快照映射

**Files:**
- Create: `hot_stock_agent/services/premarket_persistence.py`
- Modify: `hot_stock_agent/services/premarket_service.py`
- Test: `hot_stock_agent/tests/test_premarket_persistence.py`

- [ ] **Step 1: 写纯函数测试**

在 `hot_stock_agent/tests/test_premarket_persistence.py` 写入：

```python
from hot_stock_agent.services.premarket_persistence import build_strategy_snapshot_rows


def test_build_strategy_snapshot_rows_keeps_unique_top20_and_scores():
    predictions = [
        {
            "ts_code": f"0000{i:02d}.SZ",
            "name": f"股票{i}",
            "rank": i,
            "total_score": 100 - i,
            "reason_short": "涨停，板块龙头",
            "sector_name": "机器人",
            "concept_tags": ["机器人"],
            "dimensions": {"technical": 88.0},
        }
        for i in range(1, 21)
    ]
    technical = {
        item["ts_code"]: {"close_price": 10.0 + idx}
        for idx, item in enumerate(predictions, start=1)
    }

    rows = build_strategy_snapshot_rows(
        predictions=predictions,
        run_id="run_1",
        trade_date="20260522",
        collector_results={"technical": technical},
    )

    assert len(rows) == 20
    assert len({row["snapshot_id"] for row in rows}) == 20
    assert rows[0]["candidate_bucket"] == "core_1_3"
    assert rows[2]["candidate_bucket"] == "core_1_3"
    assert rows[3]["candidate_bucket"] == "backup_4_10"
    assert rows[9]["candidate_bucket"] == "backup_4_10"
    assert rows[10]["candidate_bucket"] == "watch_11_20"
    assert rows[0]["total_score"] == 99
    assert rows[0]["reference_price"] == 11.0
    assert rows[0]["reference_price_source"] == "close_price"


def test_build_strategy_snapshot_rows_does_not_use_score_as_price():
    predictions = [
        {
            "ts_code": "000001.SZ",
            "name": "平安银行",
            "total_score": 88.8,
            "score": 88.8,
            "reason_short": "多维度领先",
        }
    ]

    rows = build_strategy_snapshot_rows(
        predictions=predictions,
        run_id="run_2",
        trade_date="20260522",
        collector_results={"technical": {}},
    )

    assert rows[0]["total_score"] == 88.8
    assert rows[0]["reference_price"] is None
    assert rows[0]["reference_price_source"] == "missing"
```

- [ ] **Step 2: 实现 `premarket_persistence.py`**

实现要求：

- `snapshot_id = f"{run_id}_{rank:02d}_{code}"`。
- `total_score` 只从 `item["total_score"]` 获取。
- `candidate_bucket`：
  - rank 1-3: `core_1_3`
  - rank 4-10: `backup_4_10`
  - rank 11-20: `watch_11_20`
- `reference_price` 只从真实行情字段取：
  - 优先 `collector_results["technical"][code]["close_price"]`
  - 可兼容 `collector_results["technical"][code]["close"]`
  - 缺失时为 `None`，`reference_price_source="missing"`
- 禁止使用评分或固定值作为价格。

- [ ] **Step 3: 运行测试**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_premarket_persistence.py -q
```

Expected: `2 passed`。

- [ ] **Step 4: 改 `premarket_service.py` 调用纯函数**

用 `build_strategy_snapshot_rows()` 替换当前手写映射。

DuckDB 写入时必须：

```sql
INSERT INTO strategy_snapshots (
    snapshot_id, run_id, trade_date, rank, candidate_bucket,
    code, name, layer, total_score, first_score, score_details_json,
    theme, sector, buy_trigger_condition, trading_strategy_json,
    reference_price, reference_price_source, reference_price_time, created_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
```

禁止 `INSERT OR REPLACE` 静默覆盖 Top20。测试数据重复时应该先按 `run_id` 删除旧快照，再插入新快照：

```sql
DELETE FROM strategy_snapshots WHERE run_id = ?
```

---

## Task 4: 修复 Web API P-1 契约

**Files:**
- Modify: `hot_stock_agent/web/backend/app.py`
- Test: `hot_stock_agent/tests/test_web_api_p1_contract.py`

- [ ] **Step 1: 写 API 级测试**

在 `hot_stock_agent/tests/test_web_api_p1_contract.py` 写入：

```python
import sqlite3

import pytest
from fastapi import HTTPException


def test_settings_placeholder_does_not_overwrite_token(tmp_path, monkeypatch):
    from hot_stock_agent.storage.sqlite_store import SQLiteStore
    from hot_stock_agent.web.backend import app as backend
    from hot_stock_agent.web.backend.app import SettingsUpdate, update_settings, get_settings

    db_path = tmp_path / "web.db"
    store = SQLiteStore(str(db_path))
    backend.app.state.sqlite_store = store

    update_settings(SettingsUpdate(tushare_token="REAL_TOKEN", qpm_limit=60))
    masked = get_settings()
    assert masked["tushare_token"] == "******"

    update_settings(SettingsUpdate(tushare_token="******", qpm_limit=50))
    with sqlite3.connect(db_path) as conn:
        value = conn.execute(
            "SELECT value FROM app_settings WHERE key = 'tushare_token'"
        ).fetchone()[0]
    assert value == "REAL_TOKEN"


def test_upgrade_backup_requires_reason_and_real_price(tmp_path):
    from hot_stock_agent.storage.sqlite_store import SQLiteStore
    from hot_stock_agent.web.backend import app as backend
    from hot_stock_agent.web.backend.app import BuyPlanCreate, create_buy_plan

    backend.app.state.sqlite_store = SQLiteStore(str(tmp_path / "web.db"))

    with pytest.raises(HTTPException) as exc_info:
        create_buy_plan(
            BuyPlanCreate(
                code="000001.SZ",
                name="平安银行",
                price=10.0,
                quantity=100,
                source="upgrade_backup",
                upgrade_reason="太短",
            )
        )
    assert exc_info.value.status_code == 400

    with pytest.raises(HTTPException) as exc_info:
        create_buy_plan(
            BuyPlanCreate(
                code="000001.SZ",
                name="平安银行",
                price=0.0,
                quantity=100,
                source="clone_top3",
            )
        )
    assert exc_info.value.status_code == 400
```

- [ ] **Step 2: 修 API 实现**

`update_settings()`：

- 如果 `tushare_token == "******"`，不更新 token。
- 只更新非空、非占位的新 token。

`BuyPlanCreate`：

- 保留前端兼容字段 `price`。
- 后端写入时映射到 `planned_price`。
- `price <= 0` 时拒绝。
- `source == "upgrade_backup"` 且 `upgrade_reason.strip()` 少于 10 字时拒绝。
- 返回给前端时提供 `price = planned_price` 兼容字段。

`get_premarket_results()`：

- 调用 `recover_stale_runs()`。
- 只读最新 `workflow_runs.status='success'`。
- 用 `run_id` 过滤 DuckDB。
- 排序用 `rank ASC`，不要用 `total_score DESC`，防止与原报告顺序不一致。

- [ ] **Step 3: 运行 API 测试**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_api_p1_contract.py -q
```

Expected: `2 passed`。

---

## Task 5: 修复前端 P-1 边界与 lint

**Files:**
- Modify: `hot_stock_agent/web/frontend/src/App.jsx`

- [ ] **Step 1: 修价格真实性**

在 `handleCloneToPlan(stock)`：

- `core_1_3` 若 `!stock.reference_price || stock.reference_price <= 0`，直接 toast 报错并 return。
- 请求体中 `source` 使用 `clone_top3`。
- 禁止 fallback 到 `stock.score_details.first_score`、`stock.score`、`10.0`。

在 `handleConfirmUpgrade()`：

- 若 `!selectedStockForUpgrade.reference_price || selectedStockForUpgrade.reference_price <= 0`，直接 toast 报错并 return。
- 禁止 fallback 到 `selectedStockForUpgrade.score`、`10.0`。

- [ ] **Step 2: 修 hooks 和未使用变量 lint**

把初始化 `useEffect` 移到依赖函数声明之后，或把 `fetchSettings/fetchBuyPlans/fetchPositions/fetchPremarketResults/fetchSyncStatus` 改成函数声明：

```jsx
async function fetchSettings() {
  ...
}
```

所有 `catch (e)` 如果不用变量，改成：

```jsx
catch {
  addToast('error', '连接服务器失败');
}
```

不要为了通过 lint 禁用规则。

- [ ] **Step 3: 运行前端验证**

Run:

```powershell
cd D:\claude_project\hot_stock_agent\web\frontend
npm run lint
npm run build
```

Expected:

- `npm run lint`: 0 errors
- `npm run build`: success

---

## Task 6: P-1 最小集成验证

**Files:**
- Modify tests only if必须补契约。

- [ ] **Step 1: 跑 P-1 后端测试组合**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest `
  hot_stock_agent/tests/test_web_p1_schema_contract.py `
  hot_stock_agent/tests/test_duckdb_store.py `
  hot_stock_agent/tests/test_duckdb_concurrency.py `
  hot_stock_agent/tests/test_premarket_persistence.py `
  hot_stock_agent/tests/test_web_api_p1_contract.py `
  -q
```

Expected: 全部通过。

- [ ] **Step 2: 跑已有 Web/存储相关测试**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest `
  hot_stock_agent/tests/test_sqlite_store.py `
  hot_stock_agent/tests/test_task_runner.py `
  hot_stock_agent/tests/test_v3_web_system_integration.py `
  -q
```

Expected: 全部通过；如果旧测试与新 schema 冲突，必须更新测试断言，不得降低业务约束。

- [ ] **Step 3: 启动后端 smoke**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m hot_stock_agent.web.backend.app
```

Expected:

- 启动不报 `task_runs has no column named created_at`。
- 启动不报 DuckDB lock 死锁。
- `/api/v1/health` 返回 healthy。

- [ ] **Step 4: 前端 smoke**

Run:

```powershell
cd D:\claude_project\hot_stock_agent\web\frontend
npm run lint
npm run build
```

Expected: 全部通过。

- [ ] **Step 5: 写中文执行记录**

更新或新增：

```text
C:\Users\Laptop\.gemini\antigravity\brain\8a391924-06fe-4438-a9b7-1f7b50fbf157\walkthrough.md
```

必须记录：

- 修改文件清单。
- 每条测试命令和结果。
- 是否触碰真实 `hot_stock_agent/output/reports`。
- 是否生成数据库备份或迁移报告。
- 仍未做的 P1-P4 内容。

---

## 最终交付门槛

Claude Code 完成后，必须给出以下证据：

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_p1_schema_contract.py -q
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_duckdb_store.py hot_stock_agent/tests/test_duckdb_concurrency.py -q
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_premarket_persistence.py -q
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_api_p1_contract.py -q
cd D:\claude_project\hot_stock_agent\web\frontend
npm run lint
npm run build
```

全部通过前，不允许进入 P1。

---

## 自审记录

- 覆盖上一轮 8 个阻塞点：已覆盖。
- 覆盖 DB-first 设计底线：已覆盖。
- 覆盖不伪装实时行情：P-1 不触碰实时盯盘逻辑，价格缺失直接阻断买入计划。
- 覆盖前端验收：lint/build 已列为硬门槛。
- 未保留占位式待办文本。
