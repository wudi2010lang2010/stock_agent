# Hot Stock Agent Web P5 手动卖出复盘闭环 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在现有 Web 持仓卖出雏形基础上，补齐手动卖出记录、纪律归因、真实交易复盘统计和策略记忆真实交易回填。

**Architecture:** SQLite 继续作为 Web 交易与复盘主存储；新增 `TradeCloseService` 负责卖出事务和 position/trades 更新，新增 `TradeReviewService` 负责真实交易复盘查询；扩展现有 `StrategyMemoryService` 与 `StrategyMetricsService`，让 P4 仪表盘同时展示“系统推荐表现”和“用户真实交易表现”，但两套口径严格分离。

**Tech Stack:** Python, FastAPI, SQLite, pytest, React, Vite, ESLint.

---

## 执行硬边界

- 不接券商。
- 不自动下单。
- 不自动卖出。
- 不修改候选池策略、评分权重、买入规则和卖出规则。
- 不启用分钟线历史撮合引擎。
- 不把真实交易统计用于当天盘前/盘中预测。
- 不用本地历史文件伪装实时行情。
- 不删除 P2/P3/P4 已验收功能。

实现前必须读取：

- `D:\claude_project\hot_stock_agent\CONTEXT_INDEX.md`
- `D:\claude_project\docs\superpowers\specs\2026-05-25-hot-stock-agent-web-p5-manual-sell-review-design.md`
- `D:\claude_project\hot_stock_agent\docs\superpowers\reports\2026-05-25-P4-strategy-memory-completion.md`

---

## 文件结构

### 新建

- `D:\claude_project\hot_stock_agent\services\trade_close_service.py`  
  负责手动卖出事务：校验、写入 sell trade、更新 position、刷新策略记忆链接。

- `D:\claude_project\hot_stock_agent\services\trade_review_service.py`  
  负责真实交易复盘查询和统计。

- `D:\claude_project\hot_stock_agent\tests\test_web_p5_schema_contract.py`
- `D:\claude_project\hot_stock_agent\tests\test_trade_close_service.py`
- `D:\claude_project\hot_stock_agent\tests\test_trade_review_service.py`
- `D:\claude_project\hot_stock_agent\tests\test_web_p5_manual_sell_api.py`
- `D:\claude_project\hot_stock_agent\docs\superpowers\reports\2026-05-25-P5-manual-sell-review-completion.md`

### 修改

- `D:\claude_project\hot_stock_agent\storage\db_initializer.py`  
  给 `trades` 和 `positions` 增量补列。

- `D:\claude_project\hot_stock_agent\web\backend\app.py`  
  将现有卖出接口改为调用 `TradeCloseService`，新增真实交易复盘接口，扩展请求模型。

- `D:\claude_project\hot_stock_agent\services\strategy_memory_service.py`  
  关闭持仓后刷新交易链接，保持 `has_closed_trade` 准确。

- `D:\claude_project\hot_stock_agent\services\strategy_metrics_service.py`  
  在 dashboard 响应中新增真实交易统计区，不混入推荐表现。

- `D:\claude_project\hot_stock_agent\web\frontend\src\App.jsx`  
  完善卖出弹窗、交易复盘展示、策略记忆页真实交易区块。

---

## Task 1: 数据库补列契约

**Files:**

- Modify: `D:\claude_project\hot_stock_agent\storage\db_initializer.py`
- Test: `D:\claude_project\hot_stock_agent\tests\test_web_p5_schema_contract.py`

- [ ] **Step 1: 写失败测试**

创建 `hot_stock_agent/tests/test_web_p5_schema_contract.py`：

```python
from hot_stock_agent.storage.sqlite_store import SQLiteStore


def _columns(conn, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def test_trades_has_manual_sell_review_columns(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))
    with store.get_conn() as conn:
        cols = _columns(conn, "trades")

    required = {
        "realized_pnl",
        "return_pct",
        "reason",
        "discipline_tag",
        "source_alert_id",
        "is_t1_compliant",
        "holding_days",
        "updated_at",
    }
    assert required <= cols


def test_positions_has_closed_review_columns(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))
    with store.get_conn() as conn:
        cols = _columns(conn, "positions")

    required = {
        "closed_reason",
        "closed_trade_id",
        "realized_return_pct",
        "holding_days",
        "discipline_summary",
        "last_sell_price",
    }
    assert required <= cols
```

- [ ] **Step 2: 确认测试失败**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_p5_schema_contract.py -q
```

Expected:

```text
FAILED ... required columns are missing
```

- [ ] **Step 3: 修改 `db_initializer.py`**

在 `trades` 建表 SQL 中增加：

```sql
realized_pnl REAL,
return_pct REAL,
reason TEXT,
discipline_tag TEXT,
source_alert_id TEXT,
is_t1_compliant INTEGER,
holding_days INTEGER,
updated_at TIMESTAMP
```

在 `positions` 建表 SQL 中增加：

```sql
closed_reason TEXT,
closed_trade_id TEXT,
realized_return_pct REAL,
holding_days INTEGER,
discipline_summary TEXT,
last_sell_price REAL
```

在 `_migrate_sqlite_columns()` 的 `expected_columns` 中补同名列：

```python
'trades': {
    'realized_pnl': 'REAL',
    'return_pct': 'REAL',
    'reason': 'TEXT',
    'discipline_tag': 'TEXT',
    'source_alert_id': 'TEXT',
    'is_t1_compliant': 'INTEGER',
    'holding_days': 'INTEGER',
    'updated_at': 'TIMESTAMP',
},
'positions': {
    'closed_reason': 'TEXT',
    'closed_trade_id': 'TEXT',
    'realized_return_pct': 'REAL',
    'holding_days': 'INTEGER',
    'discipline_summary': 'TEXT',
    'last_sell_price': 'REAL',
},
```

- [ ] **Step 4: 确认测试通过**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_p5_schema_contract.py -q
```

Expected:

```text
2 passed
```

---

## Task 2: TradeCloseService

**Files:**

- Create: `D:\claude_project\hot_stock_agent\services\trade_close_service.py`
- Test: `D:\claude_project\hot_stock_agent\tests\test_trade_close_service.py`

- [ ] **Step 1: 写服务测试**

创建 `hot_stock_agent/tests/test_trade_close_service.py`：

```python
import pytest

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.trade_close_service import TradeCloseService, TradeCloseError


def _seed_open_position(sqlite_store, quantity=1000, available_quantity=1000):
    with sqlite_store.get_conn() as conn:
        conn.execute("""
            INSERT INTO buy_plans (
                plan_id, code, name, price, quantity, status, source,
                source_snapshot_id, planned_at
            ) VALUES (
                'plan_p5_1', '600001.SH', 'P5测试股', 10.0, 1000,
                'confirmed', 'core', 'snap_p5_1', '2026-05-20 09:20:00'
            )
        """)
        conn.execute("""
            INSERT INTO positions (
                position_id, code, name, quantity, available_quantity,
                cost_price, current_price, status, opened_at,
                source_snapshot_id, candidate_bucket
            ) VALUES (
                'pos_p5_1', '600001.SH', 'P5测试股', ?, ?, 10.0, 10.5,
                'open', '2026-05-20 09:35:00', 'snap_p5_1', 'core_1_3'
            )
        """, (quantity, available_quantity))


def test_close_full_position_records_sell_trade_and_closes_position(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_open_position(sqlite_store)

    service = TradeCloseService(sqlite_store, duck_store)
    result = service.record_sell(
        position_id="pos_p5_1",
        price=11.0,
        quantity=1000,
        trade_time="2026-05-22 10:30:00",
        reason="达到止盈目标",
        discipline_tag="take_profit",
        source_alert_id=None,
        notes="按计划止盈",
    )

    assert result["position_status"] == "closed"
    assert result["remaining_quantity"] == 0
    assert result["realized_pnl"] == 1000.0
    assert result["realized_return_pct"] == 10.0

    with sqlite_store.get_conn() as conn:
        pos = conn.execute("SELECT * FROM positions WHERE position_id = 'pos_p5_1'").fetchone()
        trade = conn.execute("SELECT * FROM trades WHERE trade_id = ?", (result["trade_id"],)).fetchone()

    assert pos["status"] == "closed"
    assert pos["closed_trade_id"] == result["trade_id"]
    assert pos["closed_reason"] == "达到止盈目标"
    assert pos["last_sell_price"] == 11.0
    assert trade["side"] == "sell"
    assert trade["reason"] == "达到止盈目标"
    assert trade["discipline_tag"] == "take_profit"


def test_partial_sell_keeps_position_open(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_open_position(sqlite_store)

    service = TradeCloseService(sqlite_store, duck_store)
    result = service.record_sell(
        position_id="pos_p5_1",
        price=10.5,
        quantity=400,
        trade_time="2026-05-22 10:30:00",
        reason="降低仓位",
        discipline_tag="manual_reduce",
    )

    assert result["position_status"] == "open"
    assert result["remaining_quantity"] == 600

    with sqlite_store.get_conn() as conn:
        pos = conn.execute("SELECT * FROM positions WHERE position_id = 'pos_p5_1'").fetchone()
    assert pos["status"] == "open"
    assert pos["quantity"] == 600
    assert pos["available_quantity"] == 600
    assert pos["realized_pnl"] == 200.0


def test_rejects_oversell(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_open_position(sqlite_store, quantity=1000, available_quantity=300)

    service = TradeCloseService(sqlite_store, duck_store)
    with pytest.raises(TradeCloseError) as exc:
        service.record_sell(
            position_id="pos_p5_1",
            price=10.5,
            quantity=400,
            trade_time="2026-05-22 10:30:00",
            reason="超量测试",
            discipline_tag="manual_other",
        )

    assert exc.value.status_code == 400
    assert "超过可用数量" in exc.value.message


def test_rejects_closed_position(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_open_position(sqlite_store)
    service = TradeCloseService(sqlite_store, duck_store)
    service.record_sell(
        position_id="pos_p5_1",
        price=11.0,
        quantity=1000,
        trade_time="2026-05-22 10:30:00",
        reason="先关闭",
        discipline_tag="take_profit",
    )

    with pytest.raises(TradeCloseError) as exc:
        service.record_sell(
            position_id="pos_p5_1",
            price=11.2,
            quantity=100,
            trade_time="2026-05-23 10:30:00",
            reason="重复卖出",
            discipline_tag="manual_other",
        )

    assert exc.value.status_code == 400
    assert "已关闭" in exc.value.message
```

- [ ] **Step 2: 确认测试失败**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_trade_close_service.py -q
```

Expected:

```text
ModuleNotFoundError: No module named 'hot_stock_agent.services.trade_close_service'
```

- [ ] **Step 3: 实现 `trade_close_service.py`**

实现要点：

```python
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.strategy_memory_service import StrategyMemoryService


ALLOWED_DISCIPLINE_TAGS = {
    "take_profit",
    "stop_loss",
    "trailing_exit",
    "manual_switch",
    "manual_reduce",
    "manual_other",
}


@dataclass
class TradeCloseError(Exception):
    status_code: int
    message: str


def _uuid_short() -> str:
    return uuid.uuid4().hex[:12]


def _parse_dt(value: Optional[str]) -> datetime:
    if not value:
        return datetime.now()
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except ValueError as exc:
        raise TradeCloseError(400, "卖出时间格式必须为 YYYY-MM-DD HH:MM:SS") from exc


def _round2(value: float) -> float:
    return round(value, 2)


class TradeCloseService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def record_sell(
        self,
        position_id: str,
        price: float,
        quantity: int,
        trade_time: Optional[str] = None,
        reason: Optional[str] = None,
        discipline_tag: Optional[str] = None,
        source_alert_id: Optional[str] = None,
        notes: Optional[str] = None,
        fee: float = 0.0,
        tax: float = 0.0,
    ) -> dict:
        if price <= 0:
            raise TradeCloseError(400, "卖出价格必须大于 0")
        if quantity <= 0:
            raise TradeCloseError(400, "卖出数量必须大于 0")

        discipline_tag = discipline_tag or "manual_other"
        if discipline_tag not in ALLOWED_DISCIPLINE_TAGS:
            raise TradeCloseError(400, "不支持的纪律标签")

        parsed_time = _parse_dt(trade_time)
        trade_time_str = parsed_time.strftime("%Y-%m-%d %H:%M:%S")
        trade_id = f"tr_sell_{_uuid_short()}"

        with self.sqlite_store.get_conn() as conn:
            pos = conn.execute(
                "SELECT * FROM positions WHERE position_id = ?",
                (position_id,),
            ).fetchone()
            if not pos:
                raise TradeCloseError(404, "持仓记录不存在")
            if pos["status"] != "open":
                raise TradeCloseError(400, "该持仓已关闭")
            if quantity > pos["available_quantity"]:
                raise TradeCloseError(400, "卖出数量超过可用数量")

            cost_price = float(pos["cost_price"])
            realized_pnl = _round2((price - cost_price) * quantity - fee - tax)
            return_pct = _round2((price - cost_price) / cost_price * 100)
            amount = _round2(price * quantity)
            new_qty = int(pos["quantity"]) - quantity
            new_available = int(pos["available_quantity"]) - quantity
            new_status = "closed" if new_qty == 0 else "open"
            opened_at = _parse_dt(pos["opened_at"])
            holding_days = max(0, (parsed_time.date() - opened_at.date()).days)
            total_realized = _round2((pos["realized_pnl"] or 0.0) + realized_pnl)

            conn.execute("""
                INSERT INTO trades (
                    trade_id, position_id, code, name, side, price, quantity,
                    trade_time, amount, fee, tax, notes, realized_pnl,
                    return_pct, reason, discipline_tag, source_alert_id,
                    is_t1_compliant, holding_days, updated_at
                ) VALUES (?, ?, ?, ?, 'sell', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (
                trade_id, position_id, pos["code"], pos["name"], price, quantity,
                trade_time_str, amount, fee, tax, notes, realized_pnl, return_pct,
                reason, discipline_tag, source_alert_id, 1, holding_days,
            ))

            discipline_summary = json.dumps({
                "tag": discipline_tag,
                "reason": reason,
                "source_alert_id": source_alert_id,
            }, ensure_ascii=False)

            conn.execute("""
                UPDATE positions
                SET quantity = ?,
                    available_quantity = ?,
                    status = ?,
                    closed_at = ?,
                    realized_pnl = ?,
                    closed_reason = ?,
                    closed_trade_id = ?,
                    realized_return_pct = ?,
                    holding_days = ?,
                    discipline_summary = ?,
                    last_sell_price = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE position_id = ?
            """, (
                new_qty, new_available, new_status,
                trade_time_str if new_status == "closed" else None,
                total_realized, reason if new_status == "closed" else None,
                trade_id if new_status == "closed" else None,
                return_pct if new_status == "closed" else None,
                holding_days if new_status == "closed" else None,
                discipline_summary if new_status == "closed" else None,
                price, position_id,
            ))

        StrategyMemoryService(self.sqlite_store, self.duckdb_store).refresh_trade_links()

        return {
            "status": "success",
            "trade_id": trade_id,
            "position_id": position_id,
            "position_status": new_status,
            "remaining_quantity": new_qty,
            "realized_pnl": realized_pnl,
            "total_realized_pnl": total_realized,
            "realized_return_pct": return_pct,
            "holding_days": holding_days,
            "message": "卖出记录已保存，持仓已关闭。" if new_status == "closed" else "卖出记录已保存，持仓仍未完全关闭。",
        }
```

- [ ] **Step 4: 运行服务测试**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_trade_close_service.py -q
```

Expected:

```text
4 passed
```

---

## Task 3: API 接口改造

**Files:**

- Modify: `D:\claude_project\hot_stock_agent\web\backend\app.py`
- Test: `D:\claude_project\hot_stock_agent\tests\test_web_p5_manual_sell_api.py`

- [ ] **Step 1: 写 API 测试**

创建 `hot_stock_agent/tests/test_web_p5_manual_sell_api.py`，测试以下行为：

```python
import os
import sys

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("HSA_SQLITE_PATH", str(tmp_path / "web_system.db"))
    monkeypatch.setenv("HSA_DUCKDB_PATH", str(tmp_path / "quotes.duckdb"))
    monkeypatch.setenv("HSA_PID_FILE", str(tmp_path / "web_server.pid"))
    monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")
    monkeypatch.setenv("HSA_PORT", "29877")

    for key in list(sys.modules.keys()):
        if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
            del sys.modules[key]

    from hot_stock_agent.web.backend.app import app
    with TestClient(app) as c:
        yield c


def _seed_position(client):
    store = client.app.state.sqlite_store
    with store.get_conn() as conn:
        conn.execute("""
            INSERT INTO positions (
                position_id, code, name, quantity, available_quantity,
                cost_price, current_price, status, opened_at, source_snapshot_id
            ) VALUES (
                'pos_api_p5', '600001.SH', 'API测试股', 1000, 1000,
                10.0, 10.5, 'open', '2026-05-20 09:35:00', 'snap_api_p5'
            )
        """)


def test_sell_api_closes_position(client):
    _seed_position(client)
    resp = client.post("/api/v1/trading/positions/pos_api_p5/sell", json={
        "price": 11.0,
        "quantity": 1000,
        "trade_time": "2026-05-22 10:30:00",
        "reason": "达到止盈目标",
        "discipline_tag": "take_profit",
        "notes": "按计划离场",
    })

    assert resp.status_code == 200
    data = resp.json()
    assert data["position_status"] == "closed"
    assert data["realized_pnl"] == 1000.0


def test_sell_api_rejects_oversell(client):
    _seed_position(client)
    resp = client.post("/api/v1/trading/positions/pos_api_p5/sell", json={
        "price": 11.0,
        "quantity": 1100,
        "trade_time": "2026-05-22 10:30:00",
        "reason": "超量测试",
        "discipline_tag": "manual_other",
    })

    assert resp.status_code == 400
    assert "超过可用数量" in resp.text
```

- [ ] **Step 2: 修改请求模型**

在 `ConfirmSellRequest` 增加：

```python
reason: Optional[str] = None
discipline_tag: Optional[str] = None
source_alert_id: Optional[str] = None
notes: Optional[str] = None
fee: float = 0.0
tax: float = 0.0
```

- [ ] **Step 3: 替换现有 `confirm_sell` 实现**

导入：

```python
from hot_stock_agent.services.trade_close_service import TradeCloseService, TradeCloseError
```

将 `confirm_sell()` 改为：

```python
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
```

- [ ] **Step 4: 运行 API 测试**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_p5_manual_sell_api.py -q
```

Expected:

```text
2 passed
```

---

## Task 4: TradeReviewService

**Files:**

- Create: `D:\claude_project\hot_stock_agent\services\trade_review_service.py`
- Modify: `D:\claude_project\hot_stock_agent\web\backend\app.py`
- Test: `D:\claude_project\hot_stock_agent\tests\test_trade_review_service.py`

- [ ] **Step 1: 写复盘服务测试**

创建 `hot_stock_agent/tests/test_trade_review_service.py`：

```python
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.services.trade_review_service import TradeReviewService


def _seed_closed_positions(sqlite_store):
    with sqlite_store.get_conn() as conn:
        for idx, pnl, ret in [(1, 500.0, 5.0), (2, -300.0, -3.0)]:
            conn.execute("""
                INSERT INTO positions (
                    position_id, code, name, quantity, available_quantity,
                    cost_price, current_price, status, opened_at, closed_at,
                    realized_pnl, realized_return_pct, holding_days,
                    closed_reason, candidate_bucket
                ) VALUES (?, ?, ?, 0, 0, 10.0, 10.0, 'closed',
                          '2026-05-20 09:35:00', '2026-05-22 10:30:00',
                          ?, ?, 2, ?, 'core_1_3')
            """, (
                f"pos_closed_{idx}", f"60000{idx}.SH", f"复盘股{idx}",
                pnl, ret, "止盈" if pnl > 0 else "止损",
            ))


def test_trade_review_summary_counts_closed_positions_only(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))
    _seed_closed_positions(store)
    service = TradeReviewService(store)

    result = service.get_review_dashboard(window="all")

    assert result["summary"]["closed_count"] == 2
    assert result["summary"]["win_count"] == 1
    assert result["summary"]["loss_count"] == 1
    assert result["summary"]["win_rate"] == 0.5
    assert result["summary"]["cumulative_realized_pnl"] == 200.0
    assert len(result["closed_positions"]) == 2
```

- [ ] **Step 2: 实现 `trade_review_service.py`**

核心查询：

```python
class TradeReviewService:
    def __init__(self, sqlite_store: SQLiteStore):
        self.sqlite_store = sqlite_store

    def get_review_dashboard(self, window: str = "1m") -> dict:
        window_start = self._window_start(window)
        params = []
        where = ["status = 'closed'"]
        if window_start:
            where.append("closed_at >= ?")
            params.append(window_start)

        sql = f"""
            SELECT *
            FROM positions
            WHERE {" AND ".join(where)}
            ORDER BY closed_at DESC
        """
        with self.sqlite_store.get_conn() as conn:
            rows = [dict(row) for row in conn.execute(sql, tuple(params)).fetchall()]

        closed_count = len(rows)
        win_count = sum(1 for row in rows if (row.get("realized_pnl") or 0) > 0)
        loss_count = sum(1 for row in rows if (row.get("realized_pnl") or 0) < 0)
        total_pnl = round(sum(row.get("realized_pnl") or 0 for row in rows), 2)
        avg_return = round(
            sum(row.get("realized_return_pct") or 0 for row in rows) / closed_count,
            2,
        ) if closed_count else 0.0
        avg_holding = round(
            sum(row.get("holding_days") or 0 for row in rows) / closed_count,
            2,
        ) if closed_count else 0.0

        return {
            "window": window,
            "summary": {
                "closed_count": closed_count,
                "win_count": win_count,
                "loss_count": loss_count,
                "win_rate": round(win_count / closed_count, 4) if closed_count else 0.0,
                "avg_return_pct": avg_return,
                "avg_holding_days": avg_holding,
                "cumulative_realized_pnl": total_pnl,
            },
            "closed_positions": rows,
        }
```

`_window_start()` 支持：

- `1w`
- `1m`
- `1y`
- `all`

- [ ] **Step 3: 新增 API**

在 `app.py` 加：

```python
from hot_stock_agent.services.trade_review_service import TradeReviewService


@app.get("/api/v1/trading/trade-review")
def get_trade_review(window: str = "1m"):
    if window not in ("1w", "1m", "1y", "all"):
        raise HTTPException(status_code=400, detail="无效的 window 参数")
    service = TradeReviewService(app.state.sqlite_store)
    return service.get_review_dashboard(window=window)
```

- [ ] **Step 4: 运行测试**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_trade_review_service.py hot_stock_agent/tests/test_web_p5_manual_sell_api.py -q
```

Expected:

```text
all passed
```

---

## Task 5: 策略记忆真实交易统计扩展

**Files:**

- Modify: `D:\claude_project\hot_stock_agent\services\strategy_metrics_service.py`
- Test: `D:\claude_project\hot_stock_agent\tests\test_strategy_metrics_service.py`

- [ ] **Step 1: 增加测试**

在 `test_strategy_metrics_service.py` 增加：

```python
def test_dashboard_includes_real_trade_summary(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))

    with sqlite_store.get_conn() as conn:
        conn.execute("""
            INSERT INTO positions (
                position_id, code, name, quantity, available_quantity,
                cost_price, current_price, status, opened_at, closed_at,
                realized_pnl, realized_return_pct, holding_days,
                closed_reason, candidate_bucket
            ) VALUES (
                'pos_real_1', '600001.SH', '真实交易股', 0, 0,
                10.0, 11.0, 'closed', '2026-05-20 09:35:00',
                '2026-05-22 10:30:00', 1000.0, 10.0, 2,
                '达到止盈目标', 'core_1_3'
            )
        """)

    service = StrategyMetricsService(sqlite_store, duck_store)
    dashboard = service.get_metrics_dashboard(window_name="all", horizon_days=5)

    assert dashboard["real_trade_summary"]["closed_count"] == 1
    assert dashboard["real_trade_summary"]["win_count"] == 1
    assert dashboard["real_trade_summary"]["win_rate"] == 1.0
```

- [ ] **Step 2: 修改 `StrategyMetricsService`**

在 `get_metrics_dashboard()` 中加入：

```python
real_trade_summary = self._get_real_trade_summary(window_name)
real_trade_groups = self._get_real_trade_groups(window_name)
```

返回体新增：

```python
"real_trade_summary": real_trade_summary,
"real_trade_groups": real_trade_groups,
```

新增私有方法：

```python
def _get_real_trade_summary(self, window_name: str) -> dict:
    ...

def _get_real_trade_groups(self, window_name: str) -> list[dict]:
    ...
```

统计只允许读取：

```sql
FROM positions
WHERE status = 'closed'
```

不得读取 `strategy_memory_outcomes` 作为真实交易统计来源。

- [ ] **Step 3: 运行测试**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_strategy_metrics_service.py -q
```

Expected:

```text
all passed
```

---

## Task 6: 前端卖出弹窗与复盘展示

**Files:**

- Modify: `D:\claude_project\hot_stock_agent\web\frontend\src\App.jsx`

- [ ] **Step 1: 扩展卖出表单状态**

新增 state：

```jsx
const [sellReason, setSellReason] = useState('');
const [sellDisciplineTag, setSellDisciplineTag] = useState('manual_other');
const [sellNotes, setSellNotes] = useState('');
const [sellFee, setSellFee] = useState('0');
const [sellTax, setSellTax] = useState('0');
const [tradeReview, setTradeReview] = useState(null);
```

- [ ] **Step 2: 修改 `openSellDialog`**

打开弹窗时重置：

```jsx
setSellReason('');
setSellDisciplineTag('manual_other');
setSellNotes('');
setSellFee('0');
setSellTax('0');
```

- [ ] **Step 3: 修改 `handleConfirmSell` 请求体**

发送：

```jsx
body: JSON.stringify({
  price: parseFloat(sellPrice),
  quantity: parseInt(sellQty),
  trade_time: sellDate,
  reason: sellReason,
  discipline_tag: sellDisciplineTag,
  notes: sellNotes,
  fee: parseFloat(sellFee || '0'),
  tax: parseFloat(sellTax || '0'),
})
```

成功后调用：

```jsx
fetchPositions();
fetchDashboard();
fetchTradeReview();
fetchBacktestStats(backtestTimeFrame, backtestHorizon);
```

- [ ] **Step 4: 增加复盘接口调用**

新增：

```jsx
async function fetchTradeReview(window = '1m') {
  try {
    const res = await fetch(`${API_BASE}/trading/trade-review?window=${window}`);
    if (res.ok) {
      setTradeReview(await res.json());
    }
  } catch (e) {
    console.error('获取真实交易复盘失败:', e);
  }
}
```

- [ ] **Step 5: 扩展卖出弹窗字段**

弹窗中新增：

- 卖出原因输入框
- 纪律标签下拉框
- 备注输入框
- 费用输入框
- 印花税输入框
- 预估盈亏文本

纪律标签选项：

```jsx
<option value="take_profit">止盈执行</option>
<option value="stop_loss">止损执行</option>
<option value="trailing_exit">移动止盈</option>
<option value="manual_switch">手动换仓</option>
<option value="manual_reduce">手动减仓</option>
<option value="manual_other">其他手动原因</option>
```

- [ ] **Step 6: 展示真实交易复盘**

在持仓盯盘 Tab 增加真实交易复盘区：

- 已关闭交易数
- 真实胜率
- 平均收益率
- 累计已实现盈亏
- 已关闭持仓列表

在策略记忆统计 Tab 增加真实交易表现卡片：

- 使用 `backtestStats.real_trade_summary`
- 文案必须写“真实交易表现”
- 原 P4 推荐统计继续写“系统推荐后未来表现”

- [ ] **Step 7: 前端验证**

Run:

```powershell
npm run lint
npm run build
```

Expected:

```text
lint passed
build passed
```

---

## Task 7: 回归测试与浏览器验收

**Files:**

- No source change unless tests expose bugs.

- [ ] **Step 1: 跑 P5 测试**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_p5_schema_contract.py hot_stock_agent/tests/test_trade_close_service.py hot_stock_agent/tests/test_trade_review_service.py hot_stock_agent/tests/test_web_p5_manual_sell_api.py -q
```

Expected:

```text
all passed
```

- [ ] **Step 2: 跑 P2/P3/P4 回归**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_p2_premarket_decision.py hot_stock_agent/tests/test_web_p2_trading_confirm.py hot_stock_agent/tests/test_web_p3_exit_strategy.py hot_stock_agent/tests/test_exit_signal_engine.py hot_stock_agent/tests/test_web_p3_position_monitor.py hot_stock_agent/tests/test_web_p3_position_dashboard.py hot_stock_agent/tests/test_web_p4_schema_contract.py hot_stock_agent/tests/test_strategy_memory_service.py hot_stock_agent/tests/test_strategy_outcome_service.py hot_stock_agent/tests/test_strategy_metrics_service.py hot_stock_agent/tests/test_web_p4_strategy_memory_api.py -q
```

Expected:

```text
all passed
```

- [ ] **Step 3: 前端验证**

Run in `D:\claude_project\hot_stock_agent\web\frontend`:

```powershell
npm run lint
npm run build
```

Expected:

```text
0 errors
build successful
```

- [ ] **Step 4: 浏览器验收**

用户会启动前后端。打开：

```text
http://localhost:5174
```

验收：

- 持仓盯盘页能看到 open 持仓。
- 点击“卖出平仓”打开弹窗。
- 弹窗有价格、数量、时间、卖出原因、纪律标签、备注、费用、印花税。
- 完整卖出后 position 变为 closed。
- 已关闭交易出现在真实交易复盘区。
- 策略记忆页出现“真实交易表现”区块。
- console 无 error/warn。

---

## Task 8: 完成报告

**Files:**

- Create: `D:\claude_project\hot_stock_agent\docs\superpowers\reports\2026-05-25-P5-manual-sell-review-completion.md`

- [ ] **Step 1: 写中文完成报告**

报告必须包含：

- 修改文件清单。
- 数据库字段变化。
- API 变化。
- 卖出校验规则。
- 真实交易统计口径。
- 与 P4 推荐表现的口径区别。
- 已运行测试命令和结果。
- 浏览器验收结果。
- 未完成风险。
- 明确声明：系统不自动下单、不自动卖出，只记录用户已完成交易。

- [ ] **Step 2: 自检报告**

确认报告中没有：

- `TODO`
- `TBD`
- 不存在的文件路径
- 把推荐表现和真实交易表现混为一谈的表述

---

## 最终验收清单

- [ ] `trades` 补齐 P5 卖出复盘字段。
- [ ] `positions` 补齐 P5 闭仓摘要字段。
- [ ] 卖出接口使用 UUID 短 ID，不再使用秒级时间戳 ID。
- [ ] 完整卖出可关闭 position。
- [ ] 部分卖出保持 position open。
- [ ] 超量卖出返回 400。
- [ ] 已关闭持仓再次卖出返回 400。
- [ ] 卖出后写入 `trades.side='sell'`。
- [ ] 完整平仓后 `StrategyMemoryService.refresh_trade_links()` 更新 `has_closed_trade=1`。
- [ ] 真实交易复盘只统计 `positions.status='closed'`。
- [ ] 策略记忆页明确区分“系统推荐后未来表现”和“用户真实交易表现”。
- [ ] P2/P3/P4 回归测试通过。
- [ ] 前端 `npm run lint` 与 `npm run build` 通过。
- [ ] 浏览器验收通过。
- [ ] 完成报告已归档。
