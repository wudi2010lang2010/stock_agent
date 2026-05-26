# Web P6 每日交易驾驶舱 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建 Web P6 每日交易驾驶舱，把 P1-P5 已有的候选、计划、持仓、提醒、卖出、复盘、策略记忆聚合到“今日工作台”。

**Architecture:** 新增只读聚合服务 `DailyDashboardService`，后端通过 `GET /api/v1/daily-dashboard` 输出完整页面模型，前端改造现有“今日工作台”Tab 展示 7 个业务区块。P6 不新增交易写入能力，不修改 P1-P5 业务规则。

**Tech Stack:** Python, FastAPI, SQLite, DuckDB, React/Vite, pytest, FastAPI TestClient。

---

## 前置阅读

执行前先读：

- `hot_stock_agent/CONTEXT_INDEX.md`
- `hot_stock_agent/docs/superpowers/specs/2026-05-26-p1-p5-web-acceptance-baseline.md`
- `hot_stock_agent/docs/superpowers/specs/2026-05-26-web-p6-daily-trading-dashboard-design.md`

执行期间不得默认通读 `hot_stock_agent/data/`、`hot_stock_agent/output/`、`hot_stock_agent/logs/`。

---

## 成功标准

- 新增服务测试通过。
- 新增 API 测试通过。
- 今日工作台展示 P6 驾驶舱。
- P1-P5 关键回归不被破坏。
- `npm run lint` 通过。
- `npm run build` 通过。
- 完成中文报告。

---

## Task 1: DailyDashboardService 空结构与数据状态

**Files:**

- Create: `hot_stock_agent/services/daily_dashboard_service.py`
- Create: `hot_stock_agent/tests/test_daily_dashboard_service.py`

- [ ] **Step 1: 写失败测试**

在 `hot_stock_agent/tests/test_daily_dashboard_service.py` 写入：

```python
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.daily_dashboard_service import DailyDashboardService


def test_daily_dashboard_empty_shape(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duckdb_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    service = DailyDashboardService(sqlite_store, duckdb_store)

    result = service.get_dashboard(trade_date="20260526")

    assert result["trade_date"] == "20260526"
    assert result["data_status"] in ("success", "partial")
    for key in [
        "status_bar",
        "premarket",
        "plans",
        "positions",
        "sells",
        "strategy_memory",
        "discipline",
        "next_actions",
    ]:
        assert key in result

    assert result["premarket"]["data_status"] in ("missing", "empty", "error")
    assert result["plans"]["data_status"] == "empty"
    assert result["positions"]["data_status"] == "empty"
    assert result["sells"]["data_status"] == "empty"
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; pytest hot_stock_agent/tests/test_daily_dashboard_service.py::test_daily_dashboard_empty_shape -q
```

Expected:

- 因 `DailyDashboardService` 不存在而失败。

- [ ] **Step 3: 实现最小服务**

创建 `hot_stock_agent/services/daily_dashboard_service.py`：

```python
from __future__ import annotations

from datetime import datetime
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


class DailyDashboardService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def get_dashboard(self, trade_date: Optional[str] = None) -> dict:
        trade_date = trade_date or datetime.now().strftime("%Y%m%d")
        generated_at = datetime.now().isoformat(timespec="seconds")

        status_bar = self._build_status_bar(trade_date)
        premarket = self._build_premarket(trade_date)
        plans = self._build_plans(trade_date)
        positions = self._build_positions()
        sells = self._build_sells(trade_date)
        strategy_memory = self._build_strategy_memory()
        discipline = self._build_discipline(sells=sells, plans=plans)
        next_actions = self._build_next_actions(
            premarket=premarket,
            plans=plans,
            positions=positions,
            sells=sells,
            discipline=discipline,
        )

        section_statuses = [
            status_bar.get("data_status"),
            premarket.get("data_status"),
            plans.get("data_status"),
            positions.get("data_status"),
            sells.get("data_status"),
            strategy_memory.get("data_status"),
            discipline.get("data_status"),
        ]
        data_status = "partial" if any(s in ("partial", "error", "missing") for s in section_statuses) else "success"

        return {
            "trade_date": trade_date,
            "generated_at": generated_at,
            "data_status": data_status,
            "status_bar": status_bar,
            "premarket": premarket,
            "plans": plans,
            "positions": positions,
            "sells": sells,
            "strategy_memory": strategy_memory,
            "discipline": discipline,
            "next_actions": next_actions,
        }

    def _build_status_bar(self, trade_date: str) -> dict:
        with self.sqlite_store.get_conn() as conn:
            run = conn.execute("""
                SELECT run_id, status, finished_at
                FROM workflow_runs
                WHERE trade_date = ? AND workflow_type = 'premarket'
                ORDER BY finished_at DESC, started_at DESC
                LIMIT 1
            """, (trade_date,)).fetchone()
            sync = conn.execute("""
                SELECT last_sync_date, status, updated_at
                FROM sync_progress
                WHERE sync_key = 'daily_quotes_sync'
            """).fetchone()
            open_count = conn.execute("SELECT COUNT(*) AS n FROM positions WHERE status = 'open'").fetchone()["n"]
            unread_count = conn.execute("SELECT COUNT(*) AS n FROM alerts WHERE is_read = 0").fetchone()["n"]
            closed_today = conn.execute("""
                SELECT COUNT(*) AS n
                FROM positions
                WHERE status = 'closed' AND substr(closed_at, 1, 10) = ?
            """, (self._date_dash(trade_date),)).fetchone()["n"]

        return {
            "trade_date": trade_date,
            "premarket_status": run["status"] if run else "missing",
            "latest_premarket_run_id": run["run_id"] if run else None,
            "sync_status": sync["status"] if sync else "missing",
            "last_sync_date": sync["last_sync_date"] if sync else None,
            "open_position_count": open_count,
            "unread_alert_count": unread_count,
            "closed_today_count": closed_today,
            "data_status": "success" if run else "missing",
        }

    def _build_premarket(self, trade_date: str) -> dict:
        try:
            with self.sqlite_store.get_conn() as conn:
                run = conn.execute("""
                    SELECT run_id
                    FROM workflow_runs
                    WHERE trade_date = ? AND workflow_type = 'premarket' AND status = 'success'
                    ORDER BY finished_at DESC
                    LIMIT 1
                """, (trade_date,)).fetchone()
            if not run:
                return {
                    "run_id": None,
                    "total_candidates": 0,
                    "core_count": 0,
                    "backup_count": 0,
                    "watch_count": 0,
                    "top_core": [],
                    "data_status": "missing",
                    "message": "尚未找到成功的盘前流程",
                }

            with self.duckdb_store.get_conn(write_mode=False) as duck_conn:
                rows = duck_conn.execute("""
                    SELECT code, name, total_score, candidate_bucket, snapshot_id
                    FROM strategy_snapshots
                    WHERE trade_date = ? AND run_id = ?
                    ORDER BY total_score DESC
                """, (trade_date, run["run_id"])).fetchall()

            top_core = []
            counts = {"core_1_3": 0, "backup_4_10": 0, "watch_11_20": 0}
            plan_map = self._plan_map_by_snapshot()
            for idx, row in enumerate(rows, start=1):
                bucket = row[3] or "unknown"
                if bucket in counts:
                    counts[bucket] += 1
                if bucket == "core_1_3":
                    plan = plan_map.get(row[4])
                    top_core.append({
                        "rank": idx,
                        "code": row[0],
                        "name": row[1],
                        "score": row[2],
                        "candidate_bucket": bucket,
                        "snapshot_id": row[4],
                        "has_buy_plan": plan is not None,
                        "has_confirmed_buy": bool(plan and plan.get("status") == "confirmed"),
                    })

            return {
                "run_id": run["run_id"],
                "total_candidates": len(rows),
                "core_count": counts["core_1_3"],
                "backup_count": counts["backup_4_10"],
                "watch_count": counts["watch_11_20"],
                "top_core": top_core,
                "data_status": "success" if rows else "empty",
            }
        except Exception as exc:
            return {
                "run_id": None,
                "total_candidates": 0,
                "core_count": 0,
                "backup_count": 0,
                "watch_count": 0,
                "top_core": [],
                "data_status": "error",
                "message": f"盘前数据读取失败: {exc}",
            }

    def _build_plans(self, trade_date: str) -> dict:
        with self.sqlite_store.get_conn() as conn:
            rows = [dict(row) for row in conn.execute("""
                SELECT bp.*,
                       p.position_id AS position_id
                FROM buy_plans bp
                LEFT JOIN positions p ON bp.source_snapshot_id = p.source_snapshot_id
                WHERE substr(bp.planned_at, 1, 10) = ?
                ORDER BY bp.planned_at DESC
            """, (self._date_dash(trade_date),)).fetchall()]

        return {
            "planned_count": sum(1 for r in rows if r.get("status") == "planned"),
            "confirmed_count": sum(1 for r in rows if r.get("status") == "confirmed"),
            "cancelled_count": sum(1 for r in rows if r.get("status") == "cancelled"),
            "core_plan_count": sum(1 for r in rows if r.get("source") == "core_candidate"),
            "backup_plan_count": sum(1 for r in rows if r.get("source") == "upgrade_backup"),
            "items": rows,
            "data_status": "success" if rows else "empty",
        }

    def _build_positions(self) -> dict:
        with self.sqlite_store.get_conn() as conn:
            rows = [dict(row) for row in conn.execute("""
                SELECT p.*,
                       es.stop_loss_pct, es.target_profit_pct, es.trailing_trigger_pct,
                       es.trailing_drawdown_pct,
                       (SELECT alert_type FROM alerts WHERE position_id = p.position_id ORDER BY trigger_time DESC LIMIT 1) AS latest_alert_type,
                       (SELECT message FROM alerts WHERE position_id = p.position_id ORDER BY trigger_time DESC LIMIT 1) AS latest_alert_message,
                       (SELECT COUNT(*) FROM alerts WHERE position_id = p.position_id AND is_read = 0) AS unread_alert_count
                FROM positions p
                LEFT JOIN exit_strategies es ON p.position_id = es.position_id
                WHERE p.status = 'open'
                ORDER BY p.opened_at DESC
            """).fetchall()]

        total_unrealized = 0.0
        unread = 0
        risk_count = 0
        for row in rows:
            cost = row.get("cost_price") or 0
            current = row.get("current_price") or 0
            qty = row.get("quantity") or 0
            row["return_pct"] = round((current - cost) / cost * 100, 2) if cost else 0.0
            row["unrealized_pnl"] = round((current - cost) * qty, 2)
            total_unrealized += row["unrealized_pnl"]
            unread += row.get("unread_alert_count") or 0
            if row.get("latest_alert_type"):
                risk_count += 1

        return {
            "open_count": len(rows),
            "total_unrealized_pnl": round(total_unrealized, 2),
            "unread_alert_count": unread,
            "risk_count": risk_count,
            "items": rows,
            "data_status": "success" if rows else "empty",
        }

    def _build_sells(self, trade_date: str) -> dict:
        with self.sqlite_store.get_conn() as conn:
            rows = [dict(row) for row in conn.execute("""
                SELECT p.position_id, p.code, p.name, p.realized_pnl, p.realized_return_pct,
                       p.holding_days, p.closed_at, p.discipline_summary,
                       t.trade_id, t.discipline_tag, t.is_t1_compliant
                FROM positions p
                LEFT JOIN trades t ON p.closed_trade_id = t.trade_id
                WHERE p.status = 'closed' AND substr(p.closed_at, 1, 10) = ?
                ORDER BY p.closed_at DESC
            """, (self._date_dash(trade_date),)).fetchall()]

        return {
            "closed_today_count": len(rows),
            "realized_pnl_today": round(sum(r.get("realized_pnl") or 0 for r in rows), 2),
            "t1_violation_count": sum(1 for r in rows if r.get("is_t1_compliant") == 0),
            "items": rows,
            "data_status": "success" if rows else "empty",
        }

    def _build_strategy_memory(self) -> dict:
        try:
            from hot_stock_agent.services.strategy_metrics_service import StrategyMetricsService

            data = StrategyMetricsService(self.sqlite_store, self.duckdb_store).get_metrics_dashboard(
                window_name="1m",
                horizon_days=5,
            )
            summary = data.get("summary") or {}
            return {
                "window": data.get("window", "1m"),
                "horizon_days": data.get("horizon_days", 5),
                "real_trade_summary": data.get("real_trade_summary") or {},
                "real_trade_groups": data.get("real_trade_groups") or [],
                "sample_count": summary.get("sample_count", 0),
                "success_count": summary.get("success_count", 0),
                "data_status": data.get("data_status", "success"),
            }
        except Exception as exc:
            return {
                "window": "1m",
                "horizon_days": 5,
                "real_trade_summary": {},
                "real_trade_groups": [],
                "sample_count": 0,
                "success_count": 0,
                "data_status": "error",
                "message": f"策略记忆读取失败: {exc}",
            }

    def _build_discipline(self, sells: dict, plans: dict) -> dict:
        items = []
        if sells.get("t1_violation_count", 0) > 0:
            items.append({
                "level": "warning",
                "type": "t1_violation",
                "message": f"今日存在 {sells['t1_violation_count']} 条同日卖出记录，请确认是否为测试或纪律外操作。",
                "related_id": None,
            })
        for plan in plans.get("items", []):
            if plan.get("source") == "upgrade_backup" and not plan.get("upgrade_reason"):
                items.append({
                    "level": "warning",
                    "type": "backup_upgrade_without_reason",
                    "message": f"{plan.get('name')} 备选升级缺少理由，请补充复盘。",
                    "related_id": plan.get("plan_id"),
                })
        return {"items": items, "data_status": "success"}

    def _build_next_actions(self, premarket: dict, plans: dict, positions: dict, sells: dict, discipline: dict) -> list[dict]:
        actions = []
        if premarket.get("data_status") == "missing":
            actions.append({
                "priority": "high",
                "action_type": "run_premarket",
                "title": "今日尚无成功盘前流程，请先运行盘前决策。",
                "target_tab": "premarket",
            })
        if plans.get("planned_count", 0) > 0:
            actions.append({
                "priority": "high",
                "action_type": "confirm_or_cancel_plans",
                "title": f"还有 {plans['planned_count']} 个买入计划待确认或取消。",
                "target_tab": "ledger",
            })
        if positions.get("unread_alert_count", 0) > 0:
            actions.append({
                "priority": "high",
                "action_type": "review_alerts",
                "title": f"查看 {positions['unread_alert_count']} 条未读持仓提醒。",
                "target_tab": "position_monitor",
            })
        if sells.get("closed_today_count", 0) > 0:
            actions.append({
                "priority": "medium",
                "action_type": "review_closed_trades",
                "title": f"复盘今日 {sells['closed_today_count']} 笔已平仓交易。",
                "target_tab": "trade_review",
            })
        if discipline.get("items"):
            actions.append({
                "priority": "medium",
                "action_type": "review_discipline",
                "title": "检查今日纪律提醒。",
                "target_tab": "daily_dashboard",
            })
        return actions

    def _plan_map_by_snapshot(self) -> dict:
        with self.sqlite_store.get_conn() as conn:
            rows = conn.execute("""
                SELECT source_snapshot_id, plan_id, status
                FROM buy_plans
                WHERE source_snapshot_id IS NOT NULL
            """).fetchall()
        return {row["source_snapshot_id"]: dict(row) for row in rows}

    @staticmethod
    def _date_dash(trade_date: str) -> str:
        return f"{trade_date[:4]}-{trade_date[4:6]}-{trade_date[6:8]}"
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; pytest hot_stock_agent/tests/test_daily_dashboard_service.py::test_daily_dashboard_empty_shape -q
```

Expected:

- `1 passed`

---

## Task 2: DailyDashboardService 聚合有数据场景

**Files:**

- Modify: `hot_stock_agent/tests/test_daily_dashboard_service.py`
- Modify: `hot_stock_agent/services/daily_dashboard_service.py`

- [ ] **Step 1: 增加有数据聚合测试**

追加到 `hot_stock_agent/tests/test_daily_dashboard_service.py`：

```python
def _seed_daily_dashboard_data(sqlite_store):
    with sqlite_store.get_conn() as conn:
        conn.execute("""
            INSERT INTO workflow_runs (
                run_id, workflow_type, trade_date, status, started_at, finished_at, summary
            ) VALUES (
                'run_p6', 'premarket', '20260526', 'success',
                '2026-05-26 08:50:00', '2026-05-26 09:05:00', '{}'
            )
        """)
        conn.execute("""
            INSERT INTO buy_plans (
                plan_id, run_id, code, name, price, reference_price, planned_price,
                quantity, status, source, source_snapshot_id, planned_at, notes
            ) VALUES (
                'plan_p6', 'run_p6', '000001.SZ', '平安银行', 10.0, 10.0, 10.0,
                100, 'confirmed', 'core_candidate', 'snap_p6_1',
                '2026-05-26 09:10:00', 'P6测试计划'
            )
        """)
        conn.execute("""
            INSERT INTO positions (
                position_id, code, name, quantity, available_quantity, cost_price,
                current_price, status, opened_at, source_snapshot_id, candidate_bucket
            ) VALUES (
                'pos_p6_open', '000001.SZ', '平安银行', 100, 100, 10.0,
                10.5, 'open', '2026-05-26 09:35:00', 'snap_p6_1', 'core_1_3'
            )
        """)
        conn.execute("""
            INSERT INTO exit_strategies (
                position_id, stop_loss_pct, target_profit_pct, trailing_trigger_pct,
                trailing_drawdown_pct, created_at, updated_at
            ) VALUES (
                'pos_p6_open', -5.0, 10.0, 5.0, 1.5,
                '2026-05-26 09:35:00', '2026-05-26 09:35:00'
            )
        """)
        conn.execute("""
            INSERT INTO alerts (
                alert_id, position_id, code, name, alert_type, trigger_price,
                trigger_time, message, is_read, severity, data_status
            ) VALUES (
                'alt_p6_1', 'pos_p6_open', '000001.SZ', '平安银行',
                'take_profit', 10.5, '2026-05-26 10:00:00',
                '接近止盈', 0, 'info', 'normal'
            )
        """)
        conn.execute("""
            INSERT INTO positions (
                position_id, code, name, quantity, available_quantity, cost_price,
                current_price, status, opened_at, closed_at, realized_pnl,
                realized_return_pct, holding_days, closed_trade_id, candidate_bucket
            ) VALUES (
                'pos_p6_closed', '000002.SZ', '万科A', 0, 0, 10.0,
                10.0, 'closed', '2026-05-26 09:35:00',
                '2026-05-26 14:30:00', 50.0, 5.0, 0,
                'tr_sell_p6', 'core_1_3'
            )
        """)
        conn.execute("""
            INSERT INTO trades (
                trade_id, position_id, code, name, side, price, quantity,
                trade_time, amount, realized_pnl, return_pct, discipline_tag,
                is_t1_compliant, holding_days
            ) VALUES (
                'tr_sell_p6', 'pos_p6_closed', '000002.SZ', '万科A',
                'sell', 10.5, 100, '2026-05-26 14:30:00',
                1050.0, 50.0, 5.0, 'take_profit', 0, 0
            )
        """)


def test_daily_dashboard_aggregates_existing_p1_p5_data(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duckdb_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_daily_dashboard_data(sqlite_store)

    service = DailyDashboardService(sqlite_store, duckdb_store)
    result = service.get_dashboard(trade_date="20260526")

    assert result["status_bar"]["premarket_status"] == "success"
    assert result["plans"]["confirmed_count"] == 1
    assert result["positions"]["open_count"] == 1
    assert result["positions"]["unread_alert_count"] == 1
    assert result["sells"]["closed_today_count"] == 1
    assert result["sells"]["realized_pnl_today"] == 50.0
    assert result["sells"]["t1_violation_count"] == 1
    assert any(item["type"] == "t1_violation" for item in result["discipline"]["items"])
    assert any(action["action_type"] == "review_alerts" for action in result["next_actions"])
```

- [ ] **Step 2: 运行测试**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; pytest hot_stock_agent/tests/test_daily_dashboard_service.py -q
```

Expected:

- 如果因表列不匹配失败，先检查 `db_initializer.py` 当前 schema，再只修 P6 服务或测试，不改 P1-P5 业务规则。

- [ ] **Step 3: 修正实现直到测试通过**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; pytest hot_stock_agent/tests/test_daily_dashboard_service.py -q
```

Expected:

- `2 passed`

---

## Task 3: 新增 daily-dashboard API

**Files:**

- Modify: `hot_stock_agent/web/backend/app.py`
- Create: `hot_stock_agent/tests/test_web_p6_daily_dashboard_api.py`

- [ ] **Step 1: 写 API 测试**

创建 `hot_stock_agent/tests/test_web_p6_daily_dashboard_api.py`：

```python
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


def test_daily_dashboard_api_returns_full_shape(client):
    resp = client.get("/api/v1/daily-dashboard?trade_date=20260526")

    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["trade_date"] == "20260526"
    for key in [
        "status_bar",
        "premarket",
        "plans",
        "positions",
        "sells",
        "strategy_memory",
        "discipline",
        "next_actions",
    ]:
        assert key in data


def test_daily_dashboard_api_rejects_bad_trade_date(client):
    resp = client.get("/api/v1/daily-dashboard?trade_date=2026-05-26")

    assert resp.status_code == 400
    assert "YYYYMMDD" in resp.text
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; pytest hot_stock_agent/tests/test_web_p6_daily_dashboard_api.py -q
```

Expected:

- 因 API 不存在返回 404，至少 1 个失败。

- [ ] **Step 3: 在 app.py 增加路由**

在 `hot_stock_agent/web/backend/app.py` 的策略记忆接口附近增加：

```python
@app.get("/api/v1/daily-dashboard")
def get_daily_dashboard(trade_date: Optional[str] = None):
    if trade_date is not None:
        if len(trade_date) != 8 or not trade_date.isdigit():
            raise HTTPException(status_code=400, detail="trade_date 必须使用 YYYYMMDD 格式")

    from hot_stock_agent.services.daily_dashboard_service import DailyDashboardService

    service = DailyDashboardService(app.state.sqlite_store, app.state.duck_store)
    return service.get_dashboard(trade_date=trade_date)
```

- [ ] **Step 4: 运行 API 测试确认通过**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; pytest hot_stock_agent/tests/test_web_p6_daily_dashboard_api.py -q
```

Expected:

- `2 passed`

---

## Task 4: 前端今日工作台接入 daily-dashboard

**Files:**

- Modify: `hot_stock_agent/web/frontend/src/App.jsx`

- [ ] **Step 1: 增加前端状态和拉取函数**

在 `App.jsx` 中新增状态：

```jsx
const [dailyDashboard, setDailyDashboard] = useState(null);
const [dailyDashboardLoading, setDailyDashboardLoading] = useState(false);
const [dailyDashboardError, setDailyDashboardError] = useState(null);
```

新增拉取函数：

```jsx
const fetchDailyDashboard = async () => {
  setDailyDashboardLoading(true);
  setDailyDashboardError(null);
  try {
    const res = await fetch(`${API_BASE}/api/v1/daily-dashboard`);
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || '每日驾驶舱加载失败');
    }
    setDailyDashboard(data);
  } catch (err) {
    setDailyDashboardError(err.message || '每日驾驶舱加载失败');
  } finally {
    setDailyDashboardLoading(false);
  }
};
```

在组件初始化或切换到今日工作台时调用 `fetchDailyDashboard()`。不要让刷新按钮触发盘前流程或数据同步。

- [ ] **Step 2: 实现今日工作台区块**

在今日工作台渲染区域替换为 7 个区块：

```jsx
const renderDailyDashboard = () => {
  if (dailyDashboardLoading) {
    return <div className="panel muted">每日驾驶舱加载中...</div>;
  }
  if (dailyDashboardError) {
    return (
      <div className="panel warning">
        <div>每日驾驶舱加载失败</div>
        <div>{dailyDashboardError}</div>
        <button onClick={fetchDailyDashboard}>重新加载</button>
      </div>
    );
  }
  if (!dailyDashboard) {
    return (
      <div className="panel muted">
        <button onClick={fetchDailyDashboard}>加载每日驾驶舱</button>
      </div>
    );
  }

  const {
    status_bar,
    premarket,
    plans,
    positions,
    sells,
    strategy_memory,
    discipline,
    next_actions,
  } = dailyDashboard;

  return (
    <div className="daily-dashboard">
      <section className="panel">
        <div className="section-title">今日状态</div>
        <div className="metric-grid">
          <div>交易日: {dailyDashboard.trade_date}</div>
          <div>盘前: {status_bar?.premarket_status || '--'}</div>
          <div>持仓: {status_bar?.open_position_count ?? 0}</div>
          <div>未读提醒: {status_bar?.unread_alert_count ?? 0}</div>
          <div>今日平仓: {status_bar?.closed_today_count ?? 0}</div>
        </div>
      </section>

      <section className="panel">
        <div className="section-title">盘前推荐</div>
        <div>核心 {premarket?.core_count ?? 0} / 备选 {premarket?.backup_count ?? 0} / 观察 {premarket?.watch_count ?? 0}</div>
        {(premarket?.top_core || []).map(item => (
          <div key={item.snapshot_id || item.code} className="compact-row">
            <strong>{item.rank}. {item.name}</strong>
            <span>{item.code}</span>
            <span>{item.score}</span>
            <span>{item.has_confirmed_buy ? '已买入' : item.has_buy_plan ? '有计划' : '未计划'}</span>
          </div>
        ))}
      </section>

      <section className="panel">
        <div className="section-title">买入计划执行</div>
        <div>待确认 {plans?.planned_count ?? 0} / 已确认 {plans?.confirmed_count ?? 0} / 已取消 {plans?.cancelled_count ?? 0}</div>
      </section>

      <section className="panel">
        <div className="section-title">持仓风险与提醒</div>
        <div>open 持仓 {positions?.open_count ?? 0} / 未读提醒 {positions?.unread_alert_count ?? 0} / 风险项 {positions?.risk_count ?? 0}</div>
        {(positions?.items || []).slice(0, 5).map(pos => (
          <div key={pos.position_id} className="compact-row">
            <strong>{pos.name}</strong>
            <span>{pos.code}</span>
            <span>{pos.return_pct ?? 0}%</span>
            <span>{pos.latest_alert_type || '无提醒'}</span>
          </div>
        ))}
      </section>

      <section className="panel">
        <div className="section-title">今日卖出与真实盈亏</div>
        <div>今日平仓 {sells?.closed_today_count ?? 0} / 盈亏 {sells?.realized_pnl_today ?? 0} / T+1 风险 {sells?.t1_violation_count ?? 0}</div>
      </section>

      <section className="panel">
        <div className="section-title">策略记忆</div>
        <div>真实交易: {strategy_memory?.real_trade_summary?.closed_count ?? 0} 笔</div>
        <div>胜率: {((strategy_memory?.real_trade_summary?.win_rate || 0) * 100).toFixed(1)}%</div>
        <div>累计盈亏: {strategy_memory?.real_trade_summary?.cumulative_pnl ?? 0}</div>
      </section>

      <section className="panel">
        <div className="section-title">今日纪律与下一步</div>
        {(discipline?.items || []).length === 0 ? <div>暂无纪律提醒</div> : discipline.items.map((item, idx) => (
          <div key={`${item.type}-${idx}`} className="warning-line">{item.message}</div>
        ))}
        {(next_actions || []).map((action, idx) => (
          <div key={`${action.action_type}-${idx}`} className="compact-row">
            <strong>{action.priority}</strong>
            <span>{action.title}</span>
          </div>
        ))}
      </section>
    </div>
  );
};
```

如果项目已有样式类名和布局组件，优先使用现有模式，不额外引入 UI 库。

- [ ] **Step 3: 运行前端 lint/build**

Run:

```powershell
cd hot_stock_agent/web/frontend
npm run lint
npm run build
```

Expected:

- lint 0 errors。
- build 成功。

---

## Task 5: P1-P6 回归验证

**Files:**

- No production change.

- [ ] **Step 1: 运行 P6 后端测试**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; pytest hot_stock_agent/tests/test_daily_dashboard_service.py hot_stock_agent/tests/test_web_p6_daily_dashboard_api.py -q
```

Expected:

- 全部通过。

- [ ] **Step 2: 运行 P2-P5 关键回归**

Run:

```powershell
$env:PYTHONPATH="D:\claude_project"; pytest hot_stock_agent/tests/test_web_p3_position_dashboard.py hot_stock_agent/tests/test_trade_review_service.py hot_stock_agent/tests/test_web_p5_manual_sell_api.py hot_stock_agent/tests/test_strategy_metrics_real_trade.py -q
```

Expected:

- 全部通过。
- 如果某个旧测试因为 `rich` 或 `baostock` 这类缺失依赖无法收集，不要把它算作 P6 回归失败；需要在完成报告中明确说明。

- [ ] **Step 3: 浏览器真实页面验收**

启动用户现有前后端服务后，打开：

```text
http://127.0.0.1:5174/
```

验收：

- 今日工作台显示 P6 驾驶舱。
- 页面能看到“今日状态”“盘前推荐”“买入计划执行”“持仓风险与提醒”“今日卖出与真实盈亏”“策略记忆”“今日纪律与下一步”。
- 浏览器 console 无 error/warn。
- 不触发自动买入或自动卖出。

---

## Task 6: 中文完成报告

**Files:**

- Create: `hot_stock_agent/docs/superpowers/reports/2026-05-26-P6-daily-trading-dashboard-completion.md`

- [ ] **Step 1: 写完成报告**

报告必须包含：

```markdown
# P6 每日交易驾驶舱完成报告

**日期**: 2026-05-26
**状态**: 待 Codex 审查

## 实现范围

## 修改文件

## 新增 API

## 页面变化

## 测试结果

## 浏览器验收

## 未覆盖风险

## 不变边界

- 不自动下单
- 不自动买入
- 不自动卖出
- 不改候选池策略
- 不改评分权重
- 不改买卖规则
- 不用本地历史文件伪装实时结果
```

- [ ] **Step 2: 自检**

确认报告没有写“全部完成”这类未被验证的结论；如果浏览器未验收，只能写“待验收”。

---

## Claude Code 执行约束

1. 全部说明、报告、注释中面向用户的内容用中文。
2. 只实现 P6，不顺手重构 P1-P5。
3. 不修改候选池策略、评分权重、买卖规则。
4. 不新增自动交易能力。
5. 不读取或批量处理 `hot_stock_agent/data/` 大目录。
6. 修改前端时保持现有视觉风格，不做营销页。
7. 每个阶段完成后先跑对应测试，再写报告。
8. 完成后把报告发给 Codex 审查，不自行宣布最终验收。

