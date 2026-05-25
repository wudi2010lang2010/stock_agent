# Hot Stock Agent Web P4 Strategy Memory Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build P4 策略记忆统计：把候选快照、买入计划、持仓和卖出结果沉淀为数据库样本，补齐未来 1/3/5/10/20 个交易日表现，并在 Web 中展示最近一周、一个月、一年胜率与收益。

**Architecture:** SQLite 保存策略记忆样本、outcomes 和聚合 metrics；DuckDB 只作为历史行情与候选快照来源。新增三个服务 `StrategyMemoryService`、`StrategyOutcomeService`、`StrategyMetricsService`，新增 `/api/v1/strategy-memory/*` API，前端复用现有“策略记忆回测”Tab 改造成 P4 仪表盘。旧 `/api/v1/backtest/*` 接口保留为兼容桥接，不再作为主实现。

**Tech Stack:** Python, FastAPI, SQLite, DuckDB, pytest, React, Vite, ESLint.

---

## Hard Boundaries

- 不自动下单。
- 不改变候选池策略、评分权重、买卖规则。
- 不做分钟线撮合、滑点、排队成交和历史重放回测引擎。
- 不把 `strategy_memory_outcomes` 用于当天盘前/盘中预测。
- 实时数据失败不能用历史行情伪装；P4 历史行情只用于复盘统计。
- 不删除 P2/P3 已验收功能。
- 不读取 `hot_stock_agent/data/`、`output/`、`logs/` 大目录，除非测试明确需要临时库。

## Reference Documents

实现前必须读取：

- `D:\claude_project\hot_stock_agent\CONTEXT_INDEX.md`
- `D:\claude_project\docs\superpowers\specs\2026-05-25-hot-stock-agent-web-p4-strategy-memory-design.md`
- `D:\claude_project\docs\superpowers\reports\2026-05-25-hot-stock-agent-web-p3-review.md`

## File Structure

### Create

- `D:\claude_project\hot_stock_agent\services\strategy_memory_service.py`  
  负责从 DuckDB `strategy_snapshots` 同步 SQLite `strategy_memory_items`，并关联 `buy_plans`、`positions`、`trades`。

- `D:\claude_project\hot_stock_agent\services\strategy_outcome_service.py`  
  负责读取 DuckDB `daily_quotes` 和 SQLite 样本，计算未来 1/3/5/10/20 交易日表现。

- `D:\claude_project\hot_stock_agent\services\strategy_metrics_service.py`  
  负责从 `strategy_memory_items` + `strategy_memory_outcomes` 聚合最近一周、一个月、一年、全量统计。

- `D:\claude_project\hot_stock_agent\tests\test_web_p4_schema_contract.py`
- `D:\claude_project\hot_stock_agent\tests\test_strategy_memory_service.py`
- `D:\claude_project\hot_stock_agent\tests\test_strategy_outcome_service.py`
- `D:\claude_project\hot_stock_agent\tests\test_strategy_metrics_service.py`
- `D:\claude_project\hot_stock_agent\tests\test_web_p4_strategy_memory_api.py`

### Modify

- `D:\claude_project\hot_stock_agent\storage\db_initializer.py`  
  新增 SQLite 三张表和迁移补列。

- `D:\claude_project\hot_stock_agent\web\backend\app.py`  
  新增 Strategy Memory API，并将旧 `/api/v1/backtest/*` 桥接到新服务。

- `D:\claude_project\hot_stock_agent\services\backtest_service.py`  
  保留类名，内部委托新服务或标记兼容层，避免前端旧调用断裂。

- `D:\claude_project\hot_stock_agent\web\frontend\src\App.jsx`  
  把现有“策略记忆回测”Tab 改造成 P4 策略记忆统计仪表盘。

---

## Task 1: SQLite Schema Baseline

**Files:**

- Modify: `D:\claude_project\hot_stock_agent\storage\db_initializer.py`
- Test: `D:\claude_project\hot_stock_agent\tests\test_web_p4_schema_contract.py`

- [ ] **Step 1: Write schema contract tests**

Create `hot_stock_agent/tests/test_web_p4_schema_contract.py`:

```python
from hot_stock_agent.storage.sqlite_store import SQLiteStore


def _columns(conn, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def test_strategy_memory_tables_are_created(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))

    with store.get_conn() as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

    assert "strategy_memory_items" in tables
    assert "strategy_memory_outcomes" in tables
    assert "strategy_memory_metrics" in tables


def test_strategy_memory_items_columns(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))
    with store.get_conn() as conn:
        cols = _columns(conn, "strategy_memory_items")

    required = {
        "memory_id", "snapshot_id", "run_id", "trade_date", "workflow_type",
        "code", "name", "rank", "candidate_bucket", "layer",
        "total_score", "first_score", "theme", "buy_trigger_condition",
        "trading_strategy_json", "reference_price", "reference_price_source",
        "reference_price_time", "has_buy_plan", "has_confirmed_buy",
        "has_closed_trade", "source_plan_id", "source_position_id",
        "created_at", "updated_at",
    }
    assert required <= cols


def test_strategy_memory_outcomes_columns(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))
    with store.get_conn() as conn:
        cols = _columns(conn, "strategy_memory_outcomes")

    required = {
        "outcome_id", "memory_id", "horizon_days", "start_date", "end_date",
        "reference_price", "end_close_price", "max_high_price", "min_low_price",
        "close_return_pct", "max_return_pct", "max_drawdown_pct",
        "hit_profit_3", "hit_profit_5", "hit_stop_3", "hit_stop_5",
        "data_status", "error_message", "computed_at", "created_at", "updated_at",
    }
    assert required <= cols


def test_strategy_memory_metrics_columns(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))
    with store.get_conn() as conn:
        cols = _columns(conn, "strategy_memory_metrics")

    required = {
        "metric_id", "metric_date", "window_name", "window_start", "window_end",
        "group_type", "group_value", "horizon_days", "sample_count",
        "success_count", "avg_close_return_pct", "avg_max_return_pct",
        "avg_max_drawdown_pct", "win_rate_profit_3", "win_rate_profit_5",
        "stop_rate_3", "stop_rate_5", "computed_at",
    }
    assert required <= cols
```

- [ ] **Step 2: Run failing schema tests**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p4_schema_contract.py -q
```

Expected before implementation: fails because P4 tables do not exist.

- [ ] **Step 3: Add SQLite tables**

In `DBInitializer._init_sqlite()`, after existing business tables, add:

```python
            # P4. strategy_memory_items
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS strategy_memory_items (
                memory_id TEXT PRIMARY KEY,
                snapshot_id TEXT UNIQUE NOT NULL,
                run_id TEXT,
                trade_date TEXT NOT NULL,
                workflow_type TEXT NOT NULL,
                code TEXT NOT NULL,
                name TEXT NOT NULL,
                rank INTEGER,
                candidate_bucket TEXT,
                layer TEXT,
                total_score REAL,
                first_score REAL,
                theme TEXT,
                buy_trigger_condition TEXT,
                trading_strategy_json TEXT,
                reference_price REAL,
                reference_price_source TEXT,
                reference_price_time TEXT,
                has_buy_plan INTEGER NOT NULL DEFAULT 0,
                has_confirmed_buy INTEGER NOT NULL DEFAULT 0,
                has_closed_trade INTEGER NOT NULL DEFAULT 0,
                source_plan_id TEXT,
                source_position_id TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_strategy_memory_items_date "
                "ON strategy_memory_items(trade_date)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_strategy_memory_items_code "
                "ON strategy_memory_items(code)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_strategy_memory_items_bucket "
                "ON strategy_memory_items(candidate_bucket)"
            )

            # P4. strategy_memory_outcomes
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS strategy_memory_outcomes (
                outcome_id TEXT PRIMARY KEY,
                memory_id TEXT NOT NULL,
                horizon_days INTEGER NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT,
                reference_price REAL,
                end_close_price REAL,
                max_high_price REAL,
                min_low_price REAL,
                close_return_pct REAL,
                max_return_pct REAL,
                max_drawdown_pct REAL,
                hit_profit_3 INTEGER NOT NULL DEFAULT 0,
                hit_profit_5 INTEGER NOT NULL DEFAULT 0,
                hit_stop_3 INTEGER NOT NULL DEFAULT 0,
                hit_stop_5 INTEGER NOT NULL DEFAULT 0,
                data_status TEXT NOT NULL DEFAULT 'pending',
                error_message TEXT,
                computed_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(memory_id, horizon_days),
                FOREIGN KEY(memory_id) REFERENCES strategy_memory_items(memory_id)
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_strategy_memory_outcomes_memory "
                "ON strategy_memory_outcomes(memory_id)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_strategy_memory_outcomes_status "
                "ON strategy_memory_outcomes(data_status)"
            )

            # P4. strategy_memory_metrics
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS strategy_memory_metrics (
                metric_id TEXT PRIMARY KEY,
                metric_date TEXT NOT NULL,
                window_name TEXT NOT NULL,
                window_start TEXT NOT NULL,
                window_end TEXT NOT NULL,
                group_type TEXT NOT NULL,
                group_value TEXT NOT NULL,
                horizon_days INTEGER NOT NULL,
                sample_count INTEGER NOT NULL,
                success_count INTEGER NOT NULL,
                avg_close_return_pct REAL,
                avg_max_return_pct REAL,
                avg_max_drawdown_pct REAL,
                win_rate_profit_3 REAL,
                win_rate_profit_5 REAL,
                stop_rate_3 REAL,
                stop_rate_5 REAL,
                computed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(metric_date, window_name, group_type, group_value, horizon_days)
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_strategy_memory_metrics_lookup "
                "ON strategy_memory_metrics(window_name, horizon_days, group_type)"
            )
```

- [ ] **Step 4: Add migration columns**

In `_migrate_sqlite_columns()`, add expected columns for the three P4 tables. Use the same safe migration pattern already used for `exit_strategies`.

- [ ] **Step 5: Verify schema tests**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p4_schema_contract.py -q
```

Expected: `4 passed`.

---

## Task 2: StrategyMemoryService

**Files:**

- Create: `D:\claude_project\hot_stock_agent\services\strategy_memory_service.py`
- Test: `D:\claude_project\hot_stock_agent\tests\test_strategy_memory_service.py`

- [ ] **Step 1: Write memory sync tests**

Create `hot_stock_agent/tests/test_strategy_memory_service.py`:

```python
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.strategy_memory_service import StrategyMemoryService


def _seed_snapshot(duck_store, snapshot_id="snap_p4_1", run_id="run_p4", trade_date="20260520"):
    with duck_store.get_conn(write_mode=True) as conn:
        conn.execute("""
            INSERT OR REPLACE INTO strategy_snapshots (
                snapshot_id, run_id, trade_date, rank, candidate_bucket,
                code, name, layer, total_score, first_score,
                score_details_json, theme, sector, buy_trigger_condition,
                trading_strategy_json, reference_price, reference_price_source,
                reference_price_time
            ) VALUES (?, ?, ?, 1, 'core_1_3', '600001.SH', 'P4测试股', 'A',
                      88.0, 70.0, '{}', '机器人', '机器人',
                      '放量突破', '{"take_profit":"分批止盈"}',
                      10.0, 'close_price', ?)
        """, (snapshot_id, run_id, trade_date, trade_date))


def test_sync_memory_items_from_strategy_snapshots(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_snapshot(duck_store)

    service = StrategyMemoryService(sqlite_store, duck_store)
    result = service.sync_memory_items(trade_date="20260520")

    assert result["items_created"] == 1
    assert result["items_updated"] == 0

    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM strategy_memory_items WHERE snapshot_id = 'snap_p4_1'"
        ).fetchone()

    assert row is not None
    assert row["trade_date"] == "20260520"
    assert row["workflow_type"] == "premarket"
    assert row["candidate_bucket"] == "core_1_3"
    assert row["reference_price"] == 10.0


def test_sync_memory_items_is_idempotent(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_snapshot(duck_store)

    service = StrategyMemoryService(sqlite_store, duck_store)
    first = service.sync_memory_items(trade_date="20260520")
    second = service.sync_memory_items(trade_date="20260520")

    assert first["items_created"] == 1
    assert second["items_created"] == 0
    assert second["items_updated"] == 1

    with sqlite_store.get_conn() as conn:
        count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM strategy_memory_items WHERE snapshot_id = 'snap_p4_1'"
        ).fetchone()["cnt"]
    assert count == 1


def test_refresh_trade_links_marks_plan_position_and_closed_trade(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_snapshot(duck_store)
    service = StrategyMemoryService(sqlite_store, duck_store)
    service.sync_memory_items(trade_date="20260520")

    with sqlite_store.get_conn() as conn:
        conn.execute("""
            INSERT INTO buy_plans (
                plan_id, run_id, code, name, price, quantity, status, source,
                source_snapshot_id, planned_at
            ) VALUES ('plan_p4_1', 'run_p4', '600001.SH', 'P4测试股', 10.0, 1000,
                      'confirmed', 'core_selection', 'snap_p4_1', '2026-05-20 09:20:00')
        """)
        conn.execute("""
            INSERT INTO positions (
                position_id, code, name, quantity, available_quantity, cost_price,
                current_price, status, opened_at, closed_at, realized_pnl,
                source_snapshot_id
            ) VALUES ('pos_p4_1', '600001.SH', 'P4测试股', 0, 0, 10.0, 11.0,
                      'closed', '2026-05-20 09:31:00', '2026-05-23 10:00:00',
                      1000.0, 'snap_p4_1')
        """)

    result = service.refresh_trade_links(trade_date="20260520")

    assert result["items_updated"] == 1
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT has_buy_plan, has_confirmed_buy, has_closed_trade, source_plan_id, source_position_id "
            "FROM strategy_memory_items WHERE snapshot_id = 'snap_p4_1'"
        ).fetchone()

    assert row["has_buy_plan"] == 1
    assert row["has_confirmed_buy"] == 1
    assert row["has_closed_trade"] == 1
    assert row["source_plan_id"] == "plan_p4_1"
    assert row["source_position_id"] == "pos_p4_1"
```

- [ ] **Step 2: Run failing memory service tests**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_strategy_memory_service.py -q
```

Expected: import failure because service does not exist.

- [ ] **Step 3: Implement service**

Create `hot_stock_agent/services/strategy_memory_service.py`:

```python
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


def _memory_id(snapshot_id: str) -> str:
    return f"mem_{snapshot_id}" if snapshot_id else f"mem_{uuid.uuid4().hex[:12]}"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class StrategyMemoryService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def sync_memory_items(self, trade_date: Optional[str] = None) -> dict:
        where = "WHERE trade_date = ?" if trade_date else ""
        params = (trade_date,) if trade_date else ()

        with self.duckdb_store.get_conn(write_mode=False) as duck:
            rows = duck.execute(f"""
                SELECT snapshot_id, run_id, trade_date, rank, candidate_bucket,
                       code, name, layer, total_score, first_score, theme,
                       buy_trigger_condition, trading_strategy_json,
                       reference_price, reference_price_source, reference_price_time
                FROM strategy_snapshots
                {where}
                ORDER BY trade_date, rank
            """, params).fetchall()

        created = 0
        updated = 0
        now = _now()

        with self.sqlite_store.get_conn() as conn:
            for row in rows:
                snapshot_id = row[0]
                existing = conn.execute(
                    "SELECT memory_id FROM strategy_memory_items WHERE snapshot_id = ?",
                    (snapshot_id,),
                ).fetchone()

                values = (
                    _memory_id(snapshot_id), snapshot_id, row[1], row[2], "premarket",
                    row[5], row[6], row[3], row[4], row[7], row[8], row[9],
                    row[10], row[11], row[12], row[13], row[14], row[15], now,
                )

                if existing:
                    conn.execute("""
                        UPDATE strategy_memory_items
                        SET run_id = ?, trade_date = ?, workflow_type = ?,
                            code = ?, name = ?, rank = ?, candidate_bucket = ?,
                            layer = ?, total_score = ?, first_score = ?, theme = ?,
                            buy_trigger_condition = ?, trading_strategy_json = ?,
                            reference_price = ?, reference_price_source = ?,
                            reference_price_time = ?, updated_at = ?
                        WHERE snapshot_id = ?
                    """, (
                        row[1], row[2], "premarket", row[5], row[6], row[3], row[4],
                        row[7], row[8], row[9], row[10], row[11], row[12],
                        row[13], row[14], row[15], now, snapshot_id,
                    ))
                    updated += 1
                else:
                    conn.execute("""
                        INSERT INTO strategy_memory_items (
                            memory_id, snapshot_id, run_id, trade_date, workflow_type,
                            code, name, rank, candidate_bucket, layer, total_score,
                            first_score, theme, buy_trigger_condition,
                            trading_strategy_json, reference_price,
                            reference_price_source, reference_price_time, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, values)
                    created += 1

        link_result = self.refresh_trade_links(trade_date=trade_date)
        return {
            "status": "success",
            "items_created": created,
            "items_updated": updated,
            "trade_links_updated": link_result["items_updated"],
        }

    def refresh_trade_links(self, trade_date: Optional[str] = None) -> dict:
        sql = "SELECT memory_id, snapshot_id FROM strategy_memory_items"
        params: tuple = ()
        if trade_date:
            sql += " WHERE trade_date = ?"
            params = (trade_date,)

        updated = 0
        now = _now()

        with self.sqlite_store.get_conn() as conn:
            rows = conn.execute(sql, params).fetchall()
            for item in rows:
                snapshot_id = item["snapshot_id"]
                plan = conn.execute("""
                    SELECT plan_id, status
                    FROM buy_plans
                    WHERE source_snapshot_id = ?
                    ORDER BY planned_at DESC
                    LIMIT 1
                """, (snapshot_id,)).fetchone()

                position = conn.execute("""
                    SELECT position_id, status
                    FROM positions
                    WHERE source_snapshot_id = ?
                    ORDER BY opened_at DESC
                    LIMIT 1
                """, (snapshot_id,)).fetchone()

                has_buy_plan = 1 if plan else 0
                has_confirmed_buy = 1 if position or (plan and plan["status"] == "confirmed") else 0
                has_closed_trade = 1 if position and position["status"] == "closed" else 0

                conn.execute("""
                    UPDATE strategy_memory_items
                    SET has_buy_plan = ?, has_confirmed_buy = ?, has_closed_trade = ?,
                        source_plan_id = ?, source_position_id = ?, updated_at = ?
                    WHERE memory_id = ?
                """, (
                    has_buy_plan, has_confirmed_buy, has_closed_trade,
                    plan["plan_id"] if plan else None,
                    position["position_id"] if position else None,
                    now, item["memory_id"],
                ))
                updated += 1

        return {"status": "success", "items_updated": updated}

    def list_memory_items(self, trade_date: Optional[str] = None, limit: int = 200) -> list[dict]:
        sql = "SELECT * FROM strategy_memory_items"
        params: list = []
        if trade_date:
            sql += " WHERE trade_date = ?"
            params.append(trade_date)
        sql += " ORDER BY trade_date DESC, rank ASC LIMIT ?"
        params.append(limit)

        with self.sqlite_store.get_conn() as conn:
            return [dict(row) for row in conn.execute(sql, tuple(params)).fetchall()]
```

- [ ] **Step 4: Verify memory service tests**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_strategy_memory_service.py -q
```

Expected: `3 passed`.

---

## Task 3: StrategyOutcomeService

**Files:**

- Create: `D:\claude_project\hot_stock_agent\services\strategy_outcome_service.py`
- Test: `D:\claude_project\hot_stock_agent\tests\test_strategy_outcome_service.py`

- [ ] **Step 1: Write outcome tests**

Create `hot_stock_agent/tests/test_strategy_outcome_service.py`:

```python
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.strategy_outcome_service import StrategyOutcomeService


def _seed_memory(sqlite_store):
    with sqlite_store.get_conn() as conn:
        conn.execute("""
            INSERT INTO strategy_memory_items (
                memory_id, snapshot_id, run_id, trade_date, workflow_type,
                code, name, rank, candidate_bucket, layer, reference_price
            ) VALUES (
                'mem_snap_p4_1', 'snap_p4_1', 'run_p4', '20260520', 'premarket',
                '600001.SH', 'P4测试股', 1, 'core_1_3', 'A', 10.0
            )
        """)


def _seed_quotes(duck_store, code="600001.SH"):
    rows = [
        ("20260520", 10.0, 10.2, 9.8, 10.0),
        ("20260521", 10.5, 10.8, 10.1, 10.6),
        ("20260522", 10.7, 11.0, 10.4, 10.9),
        ("20260525", 10.9, 11.5, 10.8, 11.2),
        ("20260526", 11.1, 11.4, 10.7, 10.8),
        ("20260527", 10.8, 10.9, 9.4, 9.8),
    ]
    with duck_store.get_conn(write_mode=True) as conn:
        for trade_date, open_p, high, low, close in rows:
            conn.execute("""
                INSERT OR REPLACE INTO daily_quotes (
                    code, trade_date, open, high, low, close,
                    open_qfq, high_qfq, low_qfq, close_qfq
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (code, trade_date, open_p, high, low, close, open_p, high, low, close))


def test_compute_success_outcome_for_horizon(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_memory(sqlite_store)
    _seed_quotes(duck_store)

    service = StrategyOutcomeService(sqlite_store, duck_store)
    result = service.compute_outcome("mem_snap_p4_1", horizon_days=3)

    assert result["data_status"] == "success"
    assert result["end_date"] == "20260525"
    assert result["close_return_pct"] == 12.0
    assert result["max_return_pct"] == 15.0
    assert result["max_drawdown_pct"] == 1.0
    assert result["hit_profit_3"] == 1
    assert result["hit_profit_5"] == 1
    assert result["hit_stop_3"] == 0


def test_compute_pending_when_not_enough_future_trading_days(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_memory(sqlite_store)
    _seed_quotes(duck_store)

    service = StrategyOutcomeService(sqlite_store, duck_store)
    result = service.compute_outcome("mem_snap_p4_1", horizon_days=20)

    assert result["data_status"] == "pending"
    assert result["error_message"] == "未来交易日不足"


def test_compute_missing_data_when_no_quotes(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_memory(sqlite_store)

    service = StrategyOutcomeService(sqlite_store, duck_store)
    result = service.compute_outcome("mem_snap_p4_1", horizon_days=1)

    assert result["data_status"] == "missing_data"
```

- [ ] **Step 2: Run failing outcome tests**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_strategy_outcome_service.py -q
```

Expected: import failure.

- [ ] **Step 3: Implement outcome service**

Create `hot_stock_agent/services/strategy_outcome_service.py`:

```python
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


DEFAULT_HORIZONS = [1, 3, 5, 10, 20]


def _outcome_id(memory_id: str, horizon_days: int) -> str:
    return f"out_{memory_id}_{horizon_days}d"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _pct(value: float) -> float:
    return round(value * 100, 2)


class StrategyOutcomeService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def compute_outcome(self, memory_id: str, horizon_days: int) -> dict:
        with self.sqlite_store.get_conn() as conn:
            item = conn.execute(
                "SELECT * FROM strategy_memory_items WHERE memory_id = ?",
                (memory_id,),
            ).fetchone()

        if not item:
            return {"status": "error", "data_status": "failed", "error_message": "memory_id 不存在"}

        reference_price = item["reference_price"]
        if not reference_price or reference_price <= 0:
            reference_price = None

        with self.duckdb_store.get_conn(write_mode=False) as duck:
            quotes = duck.execute("""
                SELECT trade_date, high_qfq, low_qfq, close_qfq, high, low, close
                FROM daily_quotes
                WHERE code = ? AND trade_date >= ?
                ORDER BY trade_date ASC
            """, (item["code"], item["trade_date"])).fetchall()

        if not quotes:
            return self._write_outcome(
                dict(item), horizon_days, None, None, None, None, None, None,
                data_status="missing_data",
                error_message="历史行情缺失",
            )

        if reference_price is None:
            first_close = quotes[0][3] if quotes[0][3] is not None else quotes[0][6]
            reference_price = float(first_close) if first_close else None

        if not reference_price or reference_price <= 0:
            return self._write_outcome(
                dict(item), horizon_days, None, None, None, None, None, None,
                data_status="missing_data",
                error_message="参考价缺失",
            )

        if len(quotes) <= horizon_days:
            return self._write_outcome(
                dict(item), horizon_days, None, None, None, None, None, None,
                data_status="pending",
                error_message="未来交易日不足",
            )

        window = quotes[1:horizon_days + 1]
        end_row = window[-1]
        end_date = end_row[0]
        end_close = float(end_row[3] if end_row[3] is not None else end_row[6])
        highs = [float(r[1] if r[1] is not None else r[4]) for r in window if (r[1] is not None or r[4] is not None)]
        lows = [float(r[2] if r[2] is not None else r[5]) for r in window if (r[2] is not None or r[5] is not None)]

        if not highs or not lows:
            return self._write_outcome(
                dict(item), horizon_days, None, None, None, None, None, None,
                data_status="missing_data",
                error_message="高低价缺失",
            )

        max_high = max(highs)
        min_low = min(lows)
        close_return_pct = _pct((end_close - reference_price) / reference_price)
        max_return_pct = _pct((max_high - reference_price) / reference_price)
        max_drawdown_pct = _pct((reference_price - min_low) / reference_price)

        return self._write_outcome(
            dict(item), horizon_days, end_date, reference_price, end_close,
            max_high, min_low, close_return_pct, max_return_pct, max_drawdown_pct,
            "success", None,
        )

    def compute_due_outcomes(
        self,
        as_of_date: Optional[str] = None,
        horizons: Optional[list[int]] = None,
    ) -> dict:
        horizons = horizons or DEFAULT_HORIZONS
        with self.sqlite_store.get_conn() as conn:
            items = [dict(row) for row in conn.execute(
                "SELECT memory_id FROM strategy_memory_items ORDER BY trade_date DESC"
            ).fetchall()]

        counters = {"computed": 0, "pending": 0, "missing_data": 0, "failed": 0}
        for item in items:
            for horizon in horizons:
                result = self.compute_outcome(item["memory_id"], horizon)
                status = result.get("data_status")
                if status == "success":
                    counters["computed"] += 1
                elif status == "pending":
                    counters["pending"] += 1
                elif status == "missing_data":
                    counters["missing_data"] += 1
                else:
                    counters["failed"] += 1

        return {"status": "success", **counters}

    def _write_outcome(
        self,
        item: dict,
        horizon_days: int,
        end_date,
        reference_price,
        end_close,
        max_high,
        min_low,
        close_return_pct,
        max_return_pct=None,
        max_drawdown_pct=None,
        data_status="success",
        error_message=None,
    ) -> dict:
        if data_status == "success":
            hit_profit_3 = 1 if max_return_pct is not None and max_return_pct >= 3 else 0
            hit_profit_5 = 1 if max_return_pct is not None and max_return_pct >= 5 else 0
            hit_stop_3 = 1 if max_drawdown_pct is not None and max_drawdown_pct >= 3 else 0
            hit_stop_5 = 1 if max_drawdown_pct is not None and max_drawdown_pct >= 5 else 0
        else:
            hit_profit_3 = hit_profit_5 = hit_stop_3 = hit_stop_5 = 0

        now = _now()
        payload = {
            "outcome_id": _outcome_id(item["memory_id"], horizon_days),
            "memory_id": item["memory_id"],
            "horizon_days": horizon_days,
            "start_date": item["trade_date"],
            "end_date": end_date,
            "reference_price": reference_price,
            "end_close_price": end_close,
            "max_high_price": max_high,
            "min_low_price": min_low,
            "close_return_pct": close_return_pct,
            "max_return_pct": max_return_pct,
            "max_drawdown_pct": max_drawdown_pct,
            "hit_profit_3": hit_profit_3,
            "hit_profit_5": hit_profit_5,
            "hit_stop_3": hit_stop_3,
            "hit_stop_5": hit_stop_5,
            "data_status": data_status,
            "error_message": error_message,
            "computed_at": now if data_status == "success" else None,
            "updated_at": now,
        }

        with self.sqlite_store.get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO strategy_memory_outcomes (
                    outcome_id, memory_id, horizon_days, start_date, end_date,
                    reference_price, end_close_price, max_high_price, min_low_price,
                    close_return_pct, max_return_pct, max_drawdown_pct,
                    hit_profit_3, hit_profit_5, hit_stop_3, hit_stop_5,
                    data_status, error_message, computed_at, updated_at
                ) VALUES (
                    :outcome_id, :memory_id, :horizon_days, :start_date, :end_date,
                    :reference_price, :end_close_price, :max_high_price, :min_low_price,
                    :close_return_pct, :max_return_pct, :max_drawdown_pct,
                    :hit_profit_3, :hit_profit_5, :hit_stop_3, :hit_stop_5,
                    :data_status, :error_message, :computed_at, :updated_at
                )
            """, payload)

        return {"status": "success", **payload}
```

- [ ] **Step 4: Verify outcome tests**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_strategy_outcome_service.py -q
```

Expected: `3 passed`.

---

## Task 4: StrategyMetricsService

**Files:**

- Create: `D:\claude_project\hot_stock_agent\services\strategy_metrics_service.py`
- Test: `D:\claude_project\hot_stock_agent\tests\test_strategy_metrics_service.py`

- [ ] **Step 1: Write metrics tests**

Create `hot_stock_agent/tests/test_strategy_metrics_service.py`:

```python
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.strategy_metrics_service import StrategyMetricsService


def _seed_success_rows(sqlite_store):
    with sqlite_store.get_conn() as conn:
        for idx, bucket in enumerate(["core_1_3", "backup_4_10"], start=1):
            memory_id = f"mem_metric_{idx}"
            conn.execute("""
                INSERT INTO strategy_memory_items (
                    memory_id, snapshot_id, trade_date, workflow_type, code, name,
                    rank, candidate_bucket, layer, theme, reference_price,
                    has_buy_plan, has_confirmed_buy
                ) VALUES (?, ?, '20260520', 'premarket', ?, ?, ?, ?, 'A',
                          '机器人', 10.0, ?, ?)
            """, (
                memory_id, f"snap_metric_{idx}", f"60000{idx}.SH", f"样本{idx}",
                idx, bucket, 1 if idx == 1 else 0, 1 if idx == 1 else 0,
            ))
            conn.execute("""
                INSERT INTO strategy_memory_outcomes (
                    outcome_id, memory_id, horizon_days, start_date, end_date,
                    reference_price, end_close_price, max_high_price, min_low_price,
                    close_return_pct, max_return_pct, max_drawdown_pct,
                    hit_profit_3, hit_profit_5, hit_stop_3, hit_stop_5, data_status
                ) VALUES (?, ?, 5, '20260520', '20260527', 10.0, ?, ?, ?,
                          ?, ?, ?, ?, ?, 0, 0, 'success')
            """, (
                f"out_{memory_id}_5d", memory_id,
                10.6 if idx == 1 else 9.8,
                10.8 if idx == 1 else 10.2,
                9.9 if idx == 1 else 9.7,
                6.0 if idx == 1 else -2.0,
                8.0 if idx == 1 else 2.0,
                1.0 if idx == 1 else 3.0,
                1 if idx == 1 else 0,
                1 if idx == 1 else 0,
            ))


def test_rebuild_metrics_writes_summary_and_bucket_groups(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_success_rows(sqlite_store)

    service = StrategyMetricsService(sqlite_store, duck_store)
    result = service.rebuild_metrics(metric_date="20260528")

    assert result["metrics_written"] > 0
    with sqlite_store.get_conn() as conn:
        all_metric = conn.execute("""
            SELECT * FROM strategy_memory_metrics
            WHERE window_name = 'all' AND group_type = 'all'
              AND group_value = 'all' AND horizon_days = 5
        """).fetchone()
        core_metric = conn.execute("""
            SELECT * FROM strategy_memory_metrics
            WHERE window_name = 'all' AND group_type = 'candidate_bucket'
              AND group_value = 'core_1_3' AND horizon_days = 5
        """).fetchone()

    assert all_metric is not None
    assert all_metric["sample_count"] == 2
    assert all_metric["success_count"] == 2
    assert all_metric["win_rate_profit_5"] == 0.5
    assert core_metric is not None
    assert core_metric["sample_count"] == 1
    assert core_metric["win_rate_profit_5"] == 1.0


def test_dashboard_returns_summary_and_groups(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_success_rows(sqlite_store)

    service = StrategyMetricsService(sqlite_store, duck_store)
    service.rebuild_metrics(metric_date="20260528")
    dashboard = service.get_metrics_dashboard(window_name="all", horizon_days=5)

    assert dashboard["window"] == "all"
    assert dashboard["horizon_days"] == 5
    assert dashboard["summary"]["sample_count"] == 2
    assert any(g["group_type"] == "candidate_bucket" for g in dashboard["groups"])
```

- [ ] **Step 2: Run failing metrics tests**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_strategy_metrics_service.py -q
```

Expected: import failure.

- [ ] **Step 3: Implement metrics service**

Create `hot_stock_agent/services/strategy_metrics_service.py`. Keep SQL simple and testable:

```python
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


WINDOW_DAYS = {"1w": 7, "1m": 30, "1y": 365, "all": None}
HORIZONS = [1, 3, 5, 10, 20]


def _metric_id(metric_date: str, window: str, group_type: str, group_value: str, horizon: int) -> str:
    safe = f"{metric_date}_{window}_{group_type}_{group_value}_{horizon}".replace(" ", "_")
    return f"met_{safe}"


class StrategyMetricsService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def rebuild_metrics(self, metric_date: Optional[str] = None) -> dict:
        metric_date = metric_date or datetime.now().strftime("%Y%m%d")
        written = 0
        with self.sqlite_store.get_conn() as conn:
            for window_name, days in WINDOW_DAYS.items():
                window_end = metric_date
                if days is None:
                    window_start = "00000000"
                else:
                    window_start = (datetime.strptime(metric_date, "%Y%m%d") - timedelta(days=days)).strftime("%Y%m%d")

                for horizon in HORIZONS:
                    written += self._write_group(conn, metric_date, window_name, window_start, window_end, "all", "all", horizon)
                    for bucket in ["core_1_3", "backup_4_10", "watch_11_20"]:
                        written += self._write_group(conn, metric_date, window_name, window_start, window_end, "candidate_bucket", bucket, horizon)
                    for flag in ["has_buy_plan", "has_confirmed_buy", "has_closed_trade"]:
                        written += self._write_group(conn, metric_date, window_name, window_start, window_end, flag, "1", horizon)

        return {"status": "success", "metrics_written": written}

    def get_metrics_dashboard(self, window_name: str = "1m", horizon_days: int = 5) -> dict:
        with self.sqlite_store.get_conn() as conn:
            summary = conn.execute("""
                SELECT * FROM strategy_memory_metrics
                WHERE window_name = ? AND horizon_days = ?
                  AND group_type = 'all' AND group_value = 'all'
                ORDER BY computed_at DESC
                LIMIT 1
            """, (window_name, horizon_days)).fetchone()
            groups = conn.execute("""
                SELECT * FROM strategy_memory_metrics
                WHERE window_name = ? AND horizon_days = ?
                  AND NOT (group_type = 'all' AND group_value = 'all')
                ORDER BY group_type, group_value
            """, (window_name, horizon_days)).fetchall()

        return {
            "window": window_name,
            "horizon_days": horizon_days,
            "summary": dict(summary) if summary else {
                "sample_count": 0,
                "success_count": 0,
                "win_rate_profit_3": 0.0,
                "win_rate_profit_5": 0.0,
                "avg_close_return_pct": 0.0,
                "avg_max_drawdown_pct": 0.0,
            },
            "groups": [dict(row) for row in groups],
            "data_status": "success",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        }

    def _write_group(
        self,
        conn,
        metric_date: str,
        window_name: str,
        window_start: str,
        window_end: str,
        group_type: str,
        group_value: str,
        horizon_days: int,
    ) -> int:
        where = [
            "i.trade_date >= ?",
            "i.trade_date <= ?",
            "o.horizon_days = ?",
        ]
        params: list = [window_start, window_end, horizon_days]

        if group_type == "candidate_bucket":
            where.append("i.candidate_bucket = ?")
            params.append(group_value)
        elif group_type in ("has_buy_plan", "has_confirmed_buy", "has_closed_trade"):
            where.append(f"i.{group_type} = ?")
            params.append(int(group_value))

        row = conn.execute(f"""
            SELECT
                COUNT(*) AS sample_count,
                SUM(CASE WHEN o.data_status = 'success' THEN 1 ELSE 0 END) AS success_count,
                AVG(CASE WHEN o.data_status = 'success' THEN o.close_return_pct END) AS avg_close_return_pct,
                AVG(CASE WHEN o.data_status = 'success' THEN o.max_return_pct END) AS avg_max_return_pct,
                AVG(CASE WHEN o.data_status = 'success' THEN o.max_drawdown_pct END) AS avg_max_drawdown_pct,
                AVG(CASE WHEN o.data_status = 'success' THEN o.hit_profit_3 END) AS win_rate_profit_3,
                AVG(CASE WHEN o.data_status = 'success' THEN o.hit_profit_5 END) AS win_rate_profit_5,
                AVG(CASE WHEN o.data_status = 'success' THEN o.hit_stop_3 END) AS stop_rate_3,
                AVG(CASE WHEN o.data_status = 'success' THEN o.hit_stop_5 END) AS stop_rate_5
            FROM strategy_memory_items i
            JOIN strategy_memory_outcomes o ON i.memory_id = o.memory_id
            WHERE {" AND ".join(where)}
        """, tuple(params)).fetchone()

        sample_count = int(row["sample_count"] or 0)
        success_count = int(row["success_count"] or 0)

        conn.execute("""
            INSERT OR REPLACE INTO strategy_memory_metrics (
                metric_id, metric_date, window_name, window_start, window_end,
                group_type, group_value, horizon_days, sample_count, success_count,
                avg_close_return_pct, avg_max_return_pct, avg_max_drawdown_pct,
                win_rate_profit_3, win_rate_profit_5, stop_rate_3, stop_rate_5,
                computed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        """, (
            _metric_id(metric_date, window_name, group_type, group_value, horizon_days),
            metric_date, window_name, window_start, window_end, group_type, group_value,
            horizon_days, sample_count, success_count,
            row["avg_close_return_pct"], row["avg_max_return_pct"], row["avg_max_drawdown_pct"],
            row["win_rate_profit_3"] or 0.0,
            row["win_rate_profit_5"] or 0.0,
            row["stop_rate_3"] or 0.0,
            row["stop_rate_5"] or 0.0,
        ))
        return 1
```

- [ ] **Step 4: Verify metrics tests**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_strategy_metrics_service.py -q
```

Expected: `2 passed`.

---

## Task 5: Strategy Memory API

**Files:**

- Modify: `D:\claude_project\hot_stock_agent\web\backend\app.py`
- Modify: `D:\claude_project\hot_stock_agent\services\backtest_service.py`
- Test: `D:\claude_project\hot_stock_agent\tests\test_web_p4_strategy_memory_api.py`

- [ ] **Step 1: Write API tests**

Create `hot_stock_agent/tests/test_web_p4_strategy_memory_api.py`:

```python
import os
import sys

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


def _reset_app_module():
    for key in list(sys.modules.keys()):
        if key == "hot_stock_agent.web.backend.app" or key.startswith("hot_stock_agent.web.backend.app."):
            del sys.modules[key]


def _seed_snapshot(duck_store):
    with duck_store.get_conn(write_mode=True) as conn:
        conn.execute("""
            INSERT OR REPLACE INTO strategy_snapshots (
                snapshot_id, run_id, trade_date, rank, candidate_bucket,
                code, name, layer, total_score, first_score,
                score_details_json, theme, sector, buy_trigger_condition,
                trading_strategy_json, reference_price, reference_price_source,
                reference_price_time
            ) VALUES ('snap_api_1', 'run_api', '20260520', 1, 'core_1_3',
                      '600001.SH', 'API测试股', 'A', 90.0, 75.0, '{}',
                      '机器人', '机器人', '放量突破', '{}', 10.0, 'close_price', '20260520')
        """)


def _client(tmp_path, monkeypatch):
    sqlite_path = str(tmp_path / "web_system.db")
    duckdb_path = str(tmp_path / "quotes.duckdb")
    pid_file = str(tmp_path / "web_server.pid")
    sqlite_store = SQLiteStore(sqlite_path)
    duck_store = DuckDBStore(duckdb_path)
    _seed_snapshot(duck_store)

    monkeypatch.setenv("HSA_SQLITE_PATH", sqlite_path)
    monkeypatch.setenv("HSA_DUCKDB_PATH", duckdb_path)
    monkeypatch.setenv("HSA_PID_FILE", pid_file)
    monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")
    _reset_app_module()

    from fastapi.testclient import TestClient
    from hot_stock_agent.web.backend.app import app
    return TestClient(app), sqlite_store, duck_store


def test_strategy_memory_sync_api(tmp_path, monkeypatch):
    client, _, _ = _client(tmp_path, monkeypatch)
    with client:
        resp = client.post("/api/v1/strategy-memory/sync", json={"trade_date": "20260520"})

    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "success"
    assert data["items_created"] == 1


def test_strategy_memory_dashboard_api_empty_metrics(tmp_path, monkeypatch):
    client, _, _ = _client(tmp_path, monkeypatch)
    with client:
        resp = client.get("/api/v1/strategy-memory/dashboard?window=1m&horizon=5")

    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["window"] == "1m"
    assert data["horizon_days"] == 5
    assert "summary" in data


def test_strategy_memory_rejects_bad_window(tmp_path, monkeypatch):
    client, _, _ = _client(tmp_path, monkeypatch)
    with client:
        resp = client.get("/api/v1/strategy-memory/dashboard?window=bad&horizon=5")

    assert resp.status_code == 400
```

- [ ] **Step 2: Run failing API tests**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p4_strategy_memory_api.py -q
```

Expected: 404 failures because endpoints do not exist.

- [ ] **Step 3: Add request models and imports**

In `app.py`, add imports:

```python
from hot_stock_agent.services.strategy_memory_service import StrategyMemoryService
from hot_stock_agent.services.strategy_outcome_service import StrategyOutcomeService
from hot_stock_agent.services.strategy_metrics_service import StrategyMetricsService
```

Add models near other Pydantic models:

```python
class StrategyMemorySyncRequest(BaseModel):
    trade_date: Optional[str] = None


class StrategyOutcomeComputeRequest(BaseModel):
    as_of_date: Optional[str] = None
    horizons: Optional[List[int]] = None
```

- [ ] **Step 4: Add new API routes**

In `app.py`, before old backtest routes:

```python
@app.post("/api/v1/strategy-memory/sync")
def sync_strategy_memory(req: StrategyMemorySyncRequest):
    service = StrategyMemoryService(app.state.sqlite_store, app.state.duck_store)
    return service.sync_memory_items(trade_date=req.trade_date)


@app.post("/api/v1/strategy-memory/compute-outcomes")
def compute_strategy_memory_outcomes(req: StrategyOutcomeComputeRequest):
    service = StrategyOutcomeService(app.state.sqlite_store, app.state.duck_store)
    return service.compute_due_outcomes(as_of_date=req.as_of_date, horizons=req.horizons)


@app.post("/api/v1/strategy-memory/rebuild-metrics")
def rebuild_strategy_memory_metrics():
    service = StrategyMetricsService(app.state.sqlite_store, app.state.duck_store)
    return service.rebuild_metrics()


@app.get("/api/v1/strategy-memory/dashboard")
def get_strategy_memory_dashboard(window: str = "1m", horizon: int = 5):
    if window not in ("1w", "1m", "1y", "all"):
        raise HTTPException(status_code=400, detail="不支持的时间范围参数")
    if horizon not in (1, 3, 5, 10, 20):
        raise HTTPException(status_code=400, detail="不支持的观察周期")
    service = StrategyMetricsService(app.state.sqlite_store, app.state.duck_store)
    return service.get_metrics_dashboard(window_name=window, horizon_days=horizon)
```

- [ ] **Step 5: Bridge old backtest endpoints**

Modify `/api/v1/backtest/recompute` to call:

1. `StrategyMemoryService.sync_memory_items()`
2. `StrategyOutcomeService.compute_due_outcomes(horizons=[1, 3, 5, 10])`
3. `StrategyMetricsService.rebuild_metrics()`

Return a response with old-compatible `processed`:

```python
return {
    "status": "success",
    "processed": outcome_result["computed"] + outcome_result["pending"] + outcome_result["missing_data"],
    "memory": memory_result,
    "outcomes": outcome_result,
    "metrics": metrics_result,
}
```

Modify `/api/v1/backtest/statistics` to call `StrategyMetricsService.get_metrics_dashboard()`, then adapt to old frontend shape until frontend migration is complete.

- [ ] **Step 6: Verify API tests**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p4_strategy_memory_api.py -q
```

Expected: `3 passed`.

---

## Task 6: Frontend Strategy Memory Dashboard

**Files:**

- Modify: `D:\claude_project\hot_stock_agent\web\frontend\src\App.jsx`

- [ ] **Step 1: Replace old API calls**

Change `fetchBacktestStats` to use:

```javascript
async function fetchBacktestStats(tf = '1m', horizon = 5) {
  try {
    const res = await fetch(`${API_BASE}/strategy-memory/dashboard?window=${tf}&horizon=${horizon}`);
    if (res.ok) {
      const data = await res.json();
      setBacktestStats(data);
    } else {
      addToast('error', '获取策略记忆统计失败');
    }
  } catch (e) {
    console.error('获取策略记忆统计失败:', e);
    addToast('error', '连接后端失败，无法获取策略记忆统计');
  }
}
```

Add state:

```javascript
const [strategyMemoryHorizon, setStrategyMemoryHorizon] = useState(5);
```

Update `useEffect`:

```javascript
useEffect(() => {
  if (activeTab === 'backtest') {
    fetchBacktestStats(backtestTimeFrame, strategyMemoryHorizon);
  }
}, [activeTab, backtestTimeFrame, strategyMemoryHorizon]);
```

- [ ] **Step 2: Replace recompute flow**

Change `handleRecomputeBacktest` to call three P4 endpoints in order:

```javascript
const handleRecomputeBacktest = async () => {
  if (isRecomputingBacktest) return;
  setIsRecomputingBacktest(true);
  addToast('success', '策略记忆同步与统计重建已启动...');
  try {
    const syncRes = await fetch(`${API_BASE}/strategy-memory/sync`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
    if (!syncRes.ok) throw new Error('策略记忆同步失败');

    const outcomeRes = await fetch(`${API_BASE}/strategy-memory/compute-outcomes`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ horizons: [1, 3, 5, 10, 20] }),
    });
    if (!outcomeRes.ok) throw new Error('未来表现补齐失败');

    const metricsRes = await fetch(`${API_BASE}/strategy-memory/rebuild-metrics`, {
      method: 'POST',
    });
    if (!metricsRes.ok) throw new Error('统计指标重建失败');

    addToast('success', '策略记忆统计已更新');
    fetchBacktestStats(backtestTimeFrame, strategyMemoryHorizon);
  } catch (e) {
    console.error(e);
    addToast('error', e.message || '策略记忆统计更新失败');
  } finally {
    setIsRecomputingBacktest(false);
  }
};
```

- [ ] **Step 3: Update tab labels and cards**

In the backtest tab:

- Rename heading to `🔬 策略记忆统计中心`
- Add horizon selector:

```jsx
<select
  className="glow-input"
  style={{ width: '120px', padding: '6px', height: '36px' }}
  value={strategyMemoryHorizon}
  onChange={(e) => setStrategyMemoryHorizon(Number(e.target.value))}
>
  <option value={1}>未来 1 日</option>
  <option value={3}>未来 3 日</option>
  <option value={5}>未来 5 日</option>
  <option value={10}>未来 10 日</option>
  <option value={20}>未来 20 日</option>
</select>
```

Change summary cards to read from:

```javascript
const summary = backtestStats?.summary || {};
```

Cards:

- 样本数：`summary.sample_count`
- 有效样本：`summary.success_count`
- `+3%` 达成率：`summary.win_rate_profit_3`
- `+5%` 达成率：`summary.win_rate_profit_5`
- 平均收盘收益：`summary.avg_close_return_pct`
- 平均最大回撤：`summary.avg_max_drawdown_pct`

- [ ] **Step 4: Render group table**

Render `backtestStats.groups` as a compact table:

Columns:

- 维度
- 取值
- 样本数
- 有效样本
- `+3%` 达成率
- `+5%` 达成率
- 平均收益
- 平均回撤

Empty state text:

```text
暂无策略记忆统计。请先运行盘前决策，或点击“一键更新策略记忆统计”。
```

- [ ] **Step 5: Keep historical replay locked**

Keep the existing locked “历史行情回测重演沙盒” area, but update wording:

```text
P4 当前只做策略记忆统计，不启用分钟级历史重放撮合引擎。该能力必须另有中文设计后再开发。
```

- [ ] **Step 6: Verify frontend**

Run:

```powershell
Set-Location hot_stock_agent/web/frontend
npm run lint
npm run build
```

Expected: both pass.

---

## Task 7: Integration Regression

**Files:**

- Existing tests only.

- [ ] **Step 1: Run P4 tests**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p4_schema_contract.py hot_stock_agent/tests/test_strategy_memory_service.py hot_stock_agent/tests/test_strategy_outcome_service.py hot_stock_agent/tests/test_strategy_metrics_service.py hot_stock_agent/tests/test_web_p4_strategy_memory_api.py -q
```

Expected: all P4 tests pass.

- [ ] **Step 2: Run P3 regression**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p3_exit_strategy.py hot_stock_agent/tests/test_exit_signal_engine.py hot_stock_agent/tests/test_web_p3_position_monitor.py hot_stock_agent/tests/test_web_p3_position_dashboard.py -q
```

Expected: P3 remains green.

- [ ] **Step 3: Run P2 regression**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p2_premarket_decision.py hot_stock_agent/tests/test_web_p2_trading_confirm.py hot_stock_agent/tests/test_duckdb_store.py -q
```

Expected: P2 remains green.

- [ ] **Step 4: Run broader suite if time allows**

Run:

```powershell
python -m pytest hot_stock_agent/tests -q
```

Expected: no new failures introduced by P4.

- [ ] **Step 5: Frontend verification**

Run:

```powershell
Set-Location hot_stock_agent/web/frontend
npm run lint
npm run build
```

Expected: both pass.

---

## Task 8: Browser Acceptance

User will start frontend/backend unless explicitly asking Claude Code to do it.

- [ ] **Step 1: Open**

Open:

```text
http://localhost:5174
```

- [ ] **Step 2: Verify Strategy Memory tab**

Expected:

- Tab label still visible as `策略记忆回测` or updated to `策略记忆统计`.
- Main heading says `策略记忆统计中心`.
- Time window selector includes `全部历史`、`最近 1 周`、`最近 1 个月`、`最近 1 年`.
- Horizon selector includes 1/3/5/10/20.
- Empty state is understandable when no metrics exist.

- [ ] **Step 3: Click update**

Click `一键更新策略记忆统计`.

Expected:

- No console error.
- Toast shows success or a clear data-missing message.
- Backend endpoints respond 200.
- Page refreshes dashboard after recompute.

- [ ] **Step 4: Verify no forbidden behavior**

Expected:

- No automatic trading button.
- Historical replay engine remains locked.
- No copy says outcomes are realtime predictions.

---

## Task 9: Completion Report

**Files:**

- Create: `D:\claude_project\docs\superpowers\reports\2026-05-25-hot-stock-agent-web-p4-strategy-memory-completion.md`

- [ ] **Step 1: Write Chinese completion report**

Report must include:

- 修改文件清单。
- 新增表结构说明。
- 新增 API 清单。
- 统计口径说明：系统推荐表现 vs 用户真实交易表现。
- 已运行测试命令和结果。
- 浏览器验收结果。
- 未完成风险。
- 明确写：P4 不自动下单，不启用历史重放撮合引擎。

- [ ] **Step 2: Mention compatibility**

Report must say whether old `/api/v1/backtest/*` remains usable and how it maps to P4.

---

## Final Verification Checklist

- [ ] `strategy_memory_items` / `strategy_memory_outcomes` / `strategy_memory_metrics` created by SQLite initializer.
- [ ] Same `snapshot_id` sync is idempotent.
- [ ] `buy_plans` / `positions` / `trades` link flags refresh correctly.
- [ ] Outcomes support 1/3/5/10/20 horizons.
- [ ] `pending` and `missing_data` are not counted as successful samples.
- [ ] Metrics support `1w` / `1m` / `1y` / `all`.
- [ ] Web page separates recommendation statistics from real trading statistics or clearly labels current stage.
- [ ] P2/P3 tests remain green.
- [ ] Frontend lint/build pass.
- [ ] No automatic order placement.
- [ ] Historical replay remains locked.
