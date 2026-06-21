# Web P7 盘后复盘助手 Implementation Plan（实现计划）

> **给执行代理:** 必须使用 `superpowers:subagent-driven-development`（推荐）或 `superpowers:executing-plans` 按任务逐项执行。所有步骤使用 checkbox（`- [ ]`）追踪。

**目标:** 实现一个可手动生成、可持久化、可在 Web 页面查看的盘后复盘助手，把当天盘前、计划、持仓、提醒、卖出、真实盈亏、纪律执行和明日关注沉淀为可追溯记录。

**架构:** P7 在 P6 `DailyDashboardService` 之上新增只读聚合与复盘持久化层。后端新增 `PostmarketReviewService` 和两个 API，前端只新增盘后复盘展示与手动生成入口，不改变 P1-P6 已验收的交易链路。

**技术栈:** Python、FastAPI、SQLite、DuckDB、React、Vite、pytest、npm lint/build。

---

## 文件结构

需要创建或修改的文件：

- 修改: `hot_stock_agent/storage/db_initializer.py`
  - 新增 SQLite 表 `postmarket_reviews` 和日期索引。
- 新增: `hot_stock_agent/services/postmarket_review_service.py`
  - 生成、读取、持久化盘后复盘。
- 修改: `hot_stock_agent/web/backend/app.py`
  - 新增请求模型和两个 API。
- 修改: `hot_stock_agent/web/frontend/src/App.jsx`
  - 在今日工作台或独立 Tab 中展示盘后复盘。
- 新增: `hot_stock_agent/tests/test_web_p7_schema_contract.py`
  - 验证 schema。
- 新增: `hot_stock_agent/tests/test_web_p7_postmarket_review_service.py`
  - 验证服务规则。
- 新增: `hot_stock_agent/tests/test_web_p7_postmarket_review_api.py`
  - 验证 API 合同。
- 新增: `hot_stock_agent/docs/superpowers/reports/2026-05-26-P7-postmarket-review-completion.md`
  - 完成报告，中文输出。

---

## 数据合同

`postmarket_reviews` 表必须按下面结构创建：

```sql
CREATE TABLE IF NOT EXISTS postmarket_reviews (
    review_id TEXT PRIMARY KEY,
    trade_date TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL,
    data_status TEXT NOT NULL,
    source_dashboard_json TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    discipline_json TEXT NOT NULL,
    next_day_focus_json TEXT NOT NULL,
    review_markdown TEXT NOT NULL,
    generated_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

```sql
CREATE INDEX IF NOT EXISTS idx_postmarket_reviews_date
ON postmarket_reviews(trade_date);
```

API 顶层返回合同：

```json
{
  "trade_date": "20260526",
  "status": "success",
  "created": true,
  "message": "盘后复盘已生成",
  "review": {
    "review_id": "pmr_20260526_abcd1234",
    "trade_date": "20260526",
    "data_status": "success",
    "summary": {},
    "discipline": [],
    "next_day_focus": [],
    "review_markdown": "## 20260526 盘后复盘\n..."
  }
}
```

未生成时返回：

```json
{
  "trade_date": "20260526",
  "status": "missing",
  "review": null
}
```

---

### 任务 1：P7 Schema

**文件:**
- 修改: `hot_stock_agent/storage/db_initializer.py`
- 新增: `hot_stock_agent/tests/test_web_p7_schema_contract.py`

- [ ] **步骤 1：写 schema 失败测试**

创建 `hot_stock_agent/tests/test_web_p7_schema_contract.py`：

```python
import sqlite3

from hot_stock_agent.storage.db_initializer import DBInitializer


def test_postmarket_reviews_table_created(tmp_path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"

    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()

    with sqlite3.connect(sqlite_path) as conn:
        conn.row_factory = sqlite3.Row
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(postmarket_reviews)").fetchall()
        }
        indexes = {
            row["name"]
            for row in conn.execute("PRAGMA index_list(postmarket_reviews)").fetchall()
        }

    assert {
        "review_id",
        "trade_date",
        "status",
        "data_status",
        "source_dashboard_json",
        "summary_json",
        "discipline_json",
        "next_day_focus_json",
        "review_markdown",
        "generated_at",
        "created_at",
        "updated_at",
    }.issubset(columns)
    assert "idx_postmarket_reviews_date" in indexes
```

- [ ] **步骤 2：运行测试确认失败**

运行:

```bash
python -m pytest hot_stock_agent/tests/test_web_p7_schema_contract.py -q
```

预期: 失败，原因是 `postmarket_reviews` 表不存在。

- [ ] **步骤 3：实现 schema**

在 `DBInitializer._init_sqlite()` 中，放在 P4 strategy memory 表之后、默认配置之前，新增：

```python
            # 19. P7: postmarket_reviews
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS postmarket_reviews (
                review_id TEXT PRIMARY KEY,
                trade_date TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL,
                data_status TEXT NOT NULL,
                source_dashboard_json TEXT NOT NULL,
                summary_json TEXT NOT NULL,
                discipline_json TEXT NOT NULL,
                next_day_focus_json TEXT NOT NULL,
                review_markdown TEXT NOT NULL,
                generated_at TIMESTAMP NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_postmarket_reviews_date "
                "ON postmarket_reviews(trade_date)"
            )
```

- [ ] **步骤 4：运行测试确认通过**

运行:

```bash
python -m pytest hot_stock_agent/tests/test_web_p7_schema_contract.py -q
```

预期: `1 passed`。

---

### 任务 2：PostmarketReviewService

**文件:**
- 新增: `hot_stock_agent/services/postmarket_review_service.py`
- 新增: `hot_stock_agent/tests/test_web_p7_postmarket_review_service.py`

- [ ] **步骤 1：写服务失败测试**

创建 `hot_stock_agent/tests/test_web_p7_postmarket_review_service.py`：

```python
import json
import sqlite3
from pathlib import Path

from hot_stock_agent.storage.db_initializer import DBInitializer
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.postmarket_review_service import PostmarketReviewService


def _stores(tmp_path: Path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()
    return SQLiteStore(str(sqlite_path)), DuckDBStore(str(duckdb_path))


def _seed_day(sqlite_store: SQLiteStore):
    with sqlite_store.get_conn() as conn:
        conn.execute(
            """
            INSERT INTO workflow_runs(run_id, workflow_type, trade_date, status, finished_at)
            VALUES('run_p7', 'premarket', '20260526', 'success', '2026-05-26 09:20:00')
            """
        )
        conn.execute(
            """
            INSERT INTO buy_plans(
                plan_id, run_id, code, name, price, quantity, status, source,
                planned_at, source_snapshot_id
            )
            VALUES(
                'plan_pending', 'run_p7', '000001.SZ', '平安银行', 10.0, 100,
                'planned', 'core_candidate', '2026-05-26 09:31:00', 'snap_1'
            )
            """
        )
        conn.execute(
            """
            INSERT INTO positions(
                position_id, code, name, quantity, available_quantity,
                cost_price, current_price, status, opened_at
            )
            VALUES(
                'pos_1', '000002.SZ', '万科A', 100, 100,
                10.0, 9.4, 'open', '2026-05-26 09:40:00'
            )
            """
        )
        conn.execute(
            """
            INSERT INTO alerts(
                alert_id, position_id, code, name, alert_type, severity,
                trigger_price, trigger_time, message, is_read
            )
            VALUES(
                'alert_1', 'pos_1', '000002.SZ', '万科A', 'stop_loss',
                'high', 9.4, '2026-05-26 10:30:00', '触发止损提醒', 0
            )
            """
        )
        conn.execute(
            """
            INSERT INTO trades(
                trade_id, position_id, code, name, side, price, quantity,
                trade_time, amount, realized_pnl, return_pct, reason,
                discipline_tag, is_t1_compliant, holding_days
            )
            VALUES(
                'sell_1', 'pos_1', '000002.SZ', '万科A', 'sell', 9.4, 50,
                '2026-05-26 14:30:00', 470.0, -30.0, -6.0, '',
                '', 0, 0
            )
            """
        )


def test_get_review_missing(tmp_path):
    sqlite_store, duck_store = _stores(tmp_path)
    service = PostmarketReviewService(sqlite_store, duck_store)

    result = service.get_review("20260526")

    assert result["status"] == "missing"
    assert result["review"] is None


def test_generate_review_persists_discipline_and_focus(tmp_path):
    sqlite_store, duck_store = _stores(tmp_path)
    _seed_day(sqlite_store)
    service = PostmarketReviewService(sqlite_store, duck_store)

    result = service.generate_review("20260526", force=True)

    assert result["status"] in ("success", "partial")
    assert result["created"] is True
    review = result["review"]
    assert review["trade_date"] == "20260526"
    assert review["summary"]["planned_count"] == 1
    assert review["summary"]["sell_trade_count"] == 1
    assert review["summary"]["t1_violation_count"] == 1
    discipline_types = {item["type"] for item in review["discipline"]}
    assert "pending_buy_plan" in discipline_types
    assert "unread_alert" in discipline_types
    assert "t1_violation" in discipline_types
    focus_types = {item["focus_type"] for item in review["next_day_focus"]}
    assert "position_watch" in focus_types
    assert "risk_follow_up" in focus_types
    assert "20260526 盘后复盘" in review["review_markdown"]

    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM postmarket_reviews WHERE trade_date = ?",
            ("20260526",),
        ).fetchone()
    assert row is not None
    assert json.loads(row["summary_json"])["t1_violation_count"] == 1


def test_generate_review_without_force_returns_existing(tmp_path):
    sqlite_store, duck_store = _stores(tmp_path)
    _seed_day(sqlite_store)
    service = PostmarketReviewService(sqlite_store, duck_store)

    first = service.generate_review("20260526", force=True)
    second = service.generate_review("20260526", force=False)

    assert second["created"] is False
    assert second["review"]["review_id"] == first["review"]["review_id"]
```

- [ ] **步骤 2：运行测试确认失败**

运行:

```bash
python -m pytest hot_stock_agent/tests/test_web_p7_postmarket_review_service.py -q
```

预期: 失败，原因是 `PostmarketReviewService` 不存在。

- [ ] **步骤 3：实现服务文件**

创建 `hot_stock_agent/services/postmarket_review_service.py`：

```python
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Optional

from hot_stock_agent.services.daily_dashboard_service import DailyDashboardService
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.storage.sqlite_store import SQLiteStore


class PostmarketReviewService:
    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def get_review(self, trade_date: Optional[str] = None) -> dict:
        trade_date = self._normalize_trade_date(trade_date)
        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(
                """
                SELECT *
                FROM postmarket_reviews
                WHERE trade_date = ?
                """,
                (trade_date,),
            ).fetchone()
        if not row:
            return {"trade_date": trade_date, "status": "missing", "review": None}
        return {"trade_date": trade_date, "status": row["status"], "review": self._row_to_review(row)}

    def generate_review(self, trade_date: Optional[str] = None, force: bool = False) -> dict:
        trade_date = self._normalize_trade_date(trade_date)
        existing = self.get_review(trade_date)
        if existing["review"] and not force:
            return {
                "trade_date": trade_date,
                "status": existing["status"],
                "created": False,
                "message": "已存在盘后复盘",
                "review": existing["review"],
            }

        dashboard = DailyDashboardService(self.sqlite_store, self.duckdb_store).get_dashboard(trade_date)
        summary = self._build_summary(dashboard)
        discipline = self._build_discipline(dashboard)
        next_day_focus = self._build_next_day_focus(dashboard)
        markdown = self._build_markdown(trade_date, summary, discipline, next_day_focus)
        data_status = dashboard.get("data_status", "partial")
        status = "success" if data_status == "success" else "partial"
        review_id = f"pmr_{trade_date}_{uuid.uuid4().hex[:8]}"
        generated_at = datetime.now().isoformat(timespec="seconds")

        with self.sqlite_store.get_conn() as conn:
            conn.execute(
                """
                INSERT INTO postmarket_reviews(
                    review_id, trade_date, status, data_status, source_dashboard_json,
                    summary_json, discipline_json, next_day_focus_json,
                    review_markdown, generated_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(trade_date) DO UPDATE SET
                    review_id = excluded.review_id,
                    status = excluded.status,
                    data_status = excluded.data_status,
                    source_dashboard_json = excluded.source_dashboard_json,
                    summary_json = excluded.summary_json,
                    discipline_json = excluded.discipline_json,
                    next_day_focus_json = excluded.next_day_focus_json,
                    review_markdown = excluded.review_markdown,
                    generated_at = excluded.generated_at,
                    updated_at = excluded.updated_at
                """,
                (
                    review_id,
                    trade_date,
                    status,
                    data_status,
                    json.dumps(dashboard, ensure_ascii=False),
                    json.dumps(summary, ensure_ascii=False),
                    json.dumps(discipline, ensure_ascii=False),
                    json.dumps(next_day_focus, ensure_ascii=False),
                    markdown,
                    generated_at,
                    generated_at,
                ),
            )

        review = self.get_review(trade_date)["review"]
        return {
            "trade_date": trade_date,
            "status": status,
            "created": True,
            "message": "盘后复盘已生成",
            "review": review,
        }

    def _build_summary(self, dashboard: dict) -> dict:
        premarket = dashboard.get("premarket") or {}
        plans = dashboard.get("plans") or {}
        positions = dashboard.get("positions") or {}
        sells = dashboard.get("sells") or {}
        strategy_memory = dashboard.get("strategy_memory") or {}
        return {
            "premarket_status": (dashboard.get("status_bar") or {}).get("premarket_status", "missing"),
            "total_candidates": premarket.get("total_candidates", 0),
            "core_count": premarket.get("core_count", 0),
            "backup_count": premarket.get("backup_count", 0),
            "watch_count": premarket.get("watch_count", 0),
            "planned_count": plans.get("planned_count", 0),
            "confirmed_count": plans.get("confirmed_count", 0),
            "cancelled_count": plans.get("cancelled_count", 0),
            "open_position_count": positions.get("open_count", 0),
            "unread_alert_count": positions.get("unread_alert_count", 0),
            "sell_trade_count": len(sells.get("items") or []),
            "closed_today_count": sells.get("closed_today_count", 0),
            "realized_pnl_today": sells.get("realized_pnl_today", 0.0),
            "t1_violation_count": sells.get("t1_violation_count", 0),
            "strategy_memory_status": strategy_memory.get("data_status", "missing"),
        }

    def _build_discipline(self, dashboard: dict) -> list[dict]:
        items: list[dict] = []
        premarket = dashboard.get("premarket") or {}
        plans = dashboard.get("plans") or {}
        positions = dashboard.get("positions") or {}
        sells = dashboard.get("sells") or {}
        strategy_memory = dashboard.get("strategy_memory") or {}

        if premarket.get("data_status") == "missing":
            items.append(self._discipline("high", "missing_premarket", "今日没有成功盘前流程，复盘可信度不足。"))
        if plans.get("planned_count", 0) > 0:
            items.append(self._discipline("high", "pending_buy_plan", f"还有 {plans['planned_count']} 个买入计划未确认或取消。"))
        if positions.get("unread_alert_count", 0) > 0:
            items.append(self._discipline("high", "unread_alert", f"还有 {positions['unread_alert_count']} 条未读持仓提醒。"))
        if sells.get("t1_violation_count", 0) > 0:
            items.append(self._discipline("high", "t1_violation", f"今日存在 {sells['t1_violation_count']} 条 T+1 风险卖出记录。"))
        for plan in plans.get("items") or []:
            if plan.get("source") == "upgrade_backup" and not plan.get("upgrade_reason"):
                items.append(self._discipline("medium", "backup_upgrade_without_reason", f"{plan.get('name')} 备选升级缺少理由。", plan.get("plan_id")))
        for sell in sells.get("items") or []:
            if not sell.get("reason") or not sell.get("discipline_tag"):
                items.append(self._discipline("medium", "sell_without_review_reason", f"{sell.get('name')} 卖出记录缺少原因或纪律标签。", sell.get("trade_id")))
        if strategy_memory.get("data_status") in ("partial", "error", "missing"):
            items.append(self._discipline("medium", "strategy_memory_not_ready", "策略记忆统计未处于完整成功状态。"))
        if not items and not sells.get("items") and not positions.get("unread_alert_count", 0):
            items.append(self._discipline("info", "quiet_day", "今日无明显纪律问题，以观察和复盘为主。"))
        return items

    def _build_next_day_focus(self, dashboard: dict) -> list[dict]:
        focus: list[dict] = []
        positions = dashboard.get("positions") or {}
        premarket = dashboard.get("premarket") or {}
        sells = dashboard.get("sells") or {}
        strategy_memory = dashboard.get("strategy_memory") or {}

        for position in positions.get("items") or []:
            focus.append({
                "focus_type": "position_watch",
                "priority": "high",
                "code": position.get("code"),
                "name": position.get("name"),
                "reason": "仍为 open 持仓，明天需继续按离场策略盯盘。",
            })
            if position.get("unread_alert_count", 0) > 0:
                focus.append({
                    "focus_type": "risk_follow_up",
                    "priority": "high",
                    "code": position.get("code"),
                    "name": position.get("name"),
                    "reason": "存在未读持仓提醒，明天开盘前需要先处理。",
                })
        for candidate in premarket.get("top_core") or []:
            if not candidate.get("has_buy_plan"):
                focus.append({
                    "focus_type": "core_candidate_review",
                    "priority": "medium",
                    "code": candidate.get("code"),
                    "name": candidate.get("name"),
                    "reason": "今日核心候选未生成买入计划，明天仅作复看，不构成买入建议。",
                })
        for sell in sells.get("items") or []:
            if (sell.get("realized_pnl") or 0) < 0:
                focus.append({
                    "focus_type": "loss_review",
                    "priority": "medium",
                    "code": sell.get("code"),
                    "name": sell.get("name"),
                    "reason": "今日卖出为亏损，需要复盘买入触发和离场纪律。",
                })
        if strategy_memory.get("data_status") in ("partial", "error", "missing"):
            focus.append({
                "focus_type": "strategy_memory_refresh",
                "priority": "medium",
                "code": None,
                "name": None,
                "reason": "策略记忆统计不完整，明天决策前建议先刷新统计。",
            })
        return focus

    def _build_markdown(self, trade_date: str, summary: dict, discipline: list[dict], focus: list[dict]) -> str:
        lines = [
            f"## {trade_date} 盘后复盘",
            "",
            "### 今日摘要",
            f"- 盘前状态：{summary['premarket_status']}，候选总数：{summary['total_candidates']}。",
            f"- 买入计划：待确认 {summary['planned_count']}，已确认 {summary['confirmed_count']}，已取消 {summary['cancelled_count']}。",
            f"- 当前持仓：{summary['open_position_count']}，未读提醒：{summary['unread_alert_count']}。",
            f"- 今日卖出：{summary['sell_trade_count']} 笔，已平仓：{summary['closed_today_count']}，真实盈亏：{summary['realized_pnl_today']}。",
            f"- T+1 风险记录：{summary['t1_violation_count']}。",
            "",
            "### 纪律提醒",
        ]
        lines.extend([f"- [{item['level']}] {item['message']}" for item in discipline])
        lines.extend(["", "### 明日关注"])
        if focus:
            lines.extend([f"- [{item['priority']}] {item['name'] or '系统'}：{item['reason']}" for item in focus])
        else:
            lines.append("- 暂无明确关注项。")
        lines.extend(["", "本复盘仅用于交易辅助和纪律追踪，不构成自动买卖指令。"])
        return "\n".join(lines)

    @staticmethod
    def _discipline(level: str, item_type: str, message: str, related_id: str | None = None) -> dict:
        return {"level": level, "type": item_type, "message": message, "related_id": related_id}

    @staticmethod
    def _normalize_trade_date(trade_date: Optional[str]) -> str:
        value = trade_date or datetime.now().strftime("%Y%m%d")
        if len(value) != 8 or not value.isdigit():
            raise ValueError("trade_date 必须使用 YYYYMMDD 格式")
        return value

    @staticmethod
    def _row_to_review(row) -> dict:
        return {
            "review_id": row["review_id"],
            "trade_date": row["trade_date"],
            "status": row["status"],
            "data_status": row["data_status"],
            "summary": json.loads(row["summary_json"]),
            "discipline": json.loads(row["discipline_json"]),
            "next_day_focus": json.loads(row["next_day_focus_json"]),
            "review_markdown": row["review_markdown"],
            "generated_at": row["generated_at"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
```

- [ ] **步骤 4：运行服务测试**

运行:

```bash
python -m pytest hot_stock_agent/tests/test_web_p7_postmarket_review_service.py -q
```

预期: `3 passed`。

---

### 任务 3：P7 API

**文件:**
- 修改: `hot_stock_agent/web/backend/app.py`
- 新增: `hot_stock_agent/tests/test_web_p7_postmarket_review_api.py`

- [ ] **步骤 1：写 API 失败测试**

创建 `hot_stock_agent/tests/test_web_p7_postmarket_review_api.py`：

```python
from fastapi.testclient import TestClient

from hot_stock_agent.storage.db_initializer import DBInitializer
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.web.backend.app import app


def _client(tmp_path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()
    app.state.sqlite_store = SQLiteStore(str(sqlite_path))
    app.state.duck_store = DuckDBStore(str(duckdb_path))
    return TestClient(app)


def test_get_postmarket_review_missing(tmp_path):
    client = _client(tmp_path)

    resp = client.get("/api/v1/postmarket-review?trade_date=20260526")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "missing"
    assert body["review"] is None


def test_generate_postmarket_review(tmp_path):
    client = _client(tmp_path)

    resp = client.post(
        "/api/v1/postmarket-review/generate",
        json={"trade_date": "20260526", "force": True},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in ("success", "partial")
    assert body["created"] is True
    assert body["review"]["trade_date"] == "20260526"
    assert "summary" in body["review"]
    assert "discipline" in body["review"]
    assert "next_day_focus" in body["review"]
    assert "盘后复盘" in body["review"]["review_markdown"]


def test_postmarket_review_rejects_invalid_trade_date(tmp_path):
    client = _client(tmp_path)

    get_resp = client.get("/api/v1/postmarket-review?trade_date=2026-05-26")
    post_resp = client.post(
        "/api/v1/postmarket-review/generate",
        json={"trade_date": "2026-05-26", "force": True},
    )

    assert get_resp.status_code == 400
    assert post_resp.status_code == 400
```

- [ ] **步骤 2：运行测试确认失败**

运行:

```bash
python -m pytest hot_stock_agent/tests/test_web_p7_postmarket_review_api.py -q
```

预期: 失败，原因是接口不存在。

- [ ] **步骤 3：实现 API**

在 `app.py` imports 区域确认已有 `BaseModel` 和 `Optional`。在 `GET /api/v1/daily-dashboard` 附近新增：

```python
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
```

如果 `app.py` 已有同名日期校验函数，复用现有函数，不重复定义。

- [ ] **步骤 4：运行 API 测试**

运行:

```bash
python -m pytest hot_stock_agent/tests/test_web_p7_postmarket_review_api.py -q
```

预期: `3 passed`。

---

### 任务 4：前端盘后复盘区块

**文件:**
- 修改: `hot_stock_agent/web/frontend/src/App.jsx`

- [ ] **步骤 1：定位今日工作台状态**

在 `App.jsx` 中查找 P6 今日工作台相关状态和函数，例如：

```javascript
dailyDashboard
fetchDailyDashboard
```

新增 P7 状态：

```javascript
const [postmarketReview, setPostmarketReview] = useState(null);
const [postmarketLoading, setPostmarketLoading] = useState(false);
const [postmarketError, setPostmarketError] = useState('');
```

- [ ] **步骤 2：新增查询函数**

在 API helper 附近新增：

```javascript
const fetchPostmarketReview = async () => {
  try {
    setPostmarketError('');
    const response = await fetch(`${API_BASE}/api/v1/postmarket-review`);
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || '读取盘后复盘失败');
    }
    setPostmarketReview(data);
  } catch (error) {
    setPostmarketError(error.message);
  }
};
```

在今日工作台加载时调用它，但只读不写：

```javascript
useEffect(() => {
  fetchDailyDashboard();
  fetchPostmarketReview();
}, []);
```

如果现有代码已有总初始化 `useEffect`，把 `fetchPostmarketReview()` 加进去即可，不重复创建无限循环。

- [ ] **步骤 3：新增生成函数**

```javascript
const handleGeneratePostmarketReview = async (force = false) => {
  try {
    setPostmarketLoading(true);
    setPostmarketError('');
    const response = await fetch(`${API_BASE}/api/v1/postmarket-review/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ force }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || '生成盘后复盘失败');
    }
    setPostmarketReview(data);
    await fetchDailyDashboard();
  } catch (error) {
    setPostmarketError(error.message);
  } finally {
    setPostmarketLoading(false);
  }
};
```

- [ ] **步骤 4：新增页面展示**

在今日工作台 7 个区块之后增加“盘后复盘”区块。具体 JSX 可按项目现有 className 风格调整，但必须包含这些信息：

```jsx
<section className="dashboard-section">
  <div className="section-header">
    <div>
      <h2>盘后复盘</h2>
      <p>{postmarketReview?.review?.generated_at || '尚未生成今日复盘'}</p>
    </div>
    <div className="section-actions">
      <button
        type="button"
        onClick={() => handleGeneratePostmarketReview(false)}
        disabled={postmarketLoading}
      >
        {postmarketLoading ? '生成中...' : '生成盘后复盘'}
      </button>
      <button
        type="button"
        onClick={() => handleGeneratePostmarketReview(true)}
        disabled={postmarketLoading}
      >
        重新生成
      </button>
      <button type="button" onClick={fetchPostmarketReview}>
        刷新
      </button>
    </div>
  </div>

  {postmarketError && <div className="error-banner">{postmarketError}</div>}

  {postmarketReview?.review ? (
    <div className="postmarket-review">
      <div className="metric-grid">
        <div>候选总数：{postmarketReview.review.summary.total_candidates}</div>
        <div>待确认计划：{postmarketReview.review.summary.planned_count}</div>
        <div>未读提醒：{postmarketReview.review.summary.unread_alert_count}</div>
        <div>今日卖出：{postmarketReview.review.summary.sell_trade_count}</div>
        <div>真实盈亏：{postmarketReview.review.summary.realized_pnl_today}</div>
        <div>T+1 风险：{postmarketReview.review.summary.t1_violation_count}</div>
      </div>

      <h3>纪律提醒</h3>
      <div className="review-list">
        {postmarketReview.review.discipline.map((item, index) => (
          <div key={`${item.type}-${index}`} className={`review-item ${item.level}`}>
            <strong>{item.level}</strong>
            <span>{item.message}</span>
          </div>
        ))}
      </div>

      <h3>明日关注</h3>
      <div className="review-list">
        {postmarketReview.review.next_day_focus.map((item, index) => (
          <div key={`${item.focus_type}-${index}`} className={`review-item ${item.priority}`}>
            <strong>{item.name || '系统'}</strong>
            <span>{item.reason}</span>
          </div>
        ))}
      </div>

      <pre className="review-markdown">{postmarketReview.review.review_markdown}</pre>
    </div>
  ) : (
    <div className="empty-state">尚未生成盘后复盘</div>
  )}
</section>
```

- [ ] **步骤 5：样式约束**

复用现有 dashboard/card/button/list class。如果必须新增 CSS，保持克制：

```css
.review-markdown {
  white-space: pre-wrap;
  line-height: 1.6;
}
```

不要做新的营销式页面，不要新增自动交易按钮。

- [ ] **步骤 6：前端验证**

运行:

```bash
cd hot_stock_agent/web/frontend
npm run lint
npm run build
```

预期:

- `npm run lint` 无 error。
- `npm run build` 成功。

---

### 任务 5：回归验证和完成报告

**文件:**
- 新增: `hot_stock_agent/docs/superpowers/reports/2026-05-26-P7-postmarket-review-completion.md`

- [ ] **步骤 1：运行 P7 定向测试**

运行:

```bash
python -m pytest hot_stock_agent/tests/test_web_p7_schema_contract.py hot_stock_agent/tests/test_web_p7_postmarket_review_service.py hot_stock_agent/tests/test_web_p7_postmarket_review_api.py -q
```

预期: `7 passed`。

- [ ] **步骤 2：运行关键回归**

运行:

```bash
python -m pytest hot_stock_agent/tests/test_web_p6_daily_dashboard_api.py hot_stock_agent/tests/test_daily_dashboard_service.py hot_stock_agent/tests/test_trade_close_service.py hot_stock_agent/tests/test_web_p5_manual_sell_api.py hot_stock_agent/tests/test_strategy_memory_service.py hot_stock_agent/tests/test_web_p4_strategy_memory_api.py -q
```

预期: P6/P5/P4 关键测试通过。

- [ ] **步骤 3：运行前端验证**

运行:

```bash
cd hot_stock_agent/web/frontend
npm run lint
npm run build
```

预期: lint/build 通过。

- [ ] **步骤 4：浏览器验收**

在用户已启动后端和前端的前提下，打开 Web 页面，验收：

1. 今日工作台仍能看到 P6 关键区块。
2. “运行盘前筛选”按钮仍可见。
3. 盘后复盘区块可见。
4. 未生成时显示“尚未生成盘后复盘”。
5. 点击“生成盘后复盘”后出现摘要、纪律提醒、明日关注和中文正文。
6. 点击“重新生成”不会报错。
7. 浏览器 console 无 error/warn。

- [ ] **步骤 5：编写中文完成报告**

创建 `hot_stock_agent/docs/superpowers/reports/2026-05-26-P7-postmarket-review-completion.md`：

```markdown
# P7 盘后复盘助手完成报告

## 实现范围

P7 完成了手动生成、数据库持久化、Web 展示的盘后复盘助手。系统只做复盘、归因、纪律提醒和明日关注，不自动交易。

## 修改文件

- `hot_stock_agent/storage/db_initializer.py`
- `hot_stock_agent/services/postmarket_review_service.py`
- `hot_stock_agent/web/backend/app.py`
- `hot_stock_agent/web/frontend/src/App.jsx`
- `hot_stock_agent/tests/test_web_p7_schema_contract.py`
- `hot_stock_agent/tests/test_web_p7_postmarket_review_service.py`
- `hot_stock_agent/tests/test_web_p7_postmarket_review_api.py`

## 验证结果

- P7 定向测试：
- P6/P5/P4 关键回归：
- `npm run lint`：
- `npm run build`：
- 浏览器验收：

## 风险和边界

- 不自动买入。
- 不自动卖出。
- 不接券商。
- 不改候选池策略、评分权重和交易规则。
- 页面加载只查询，不自动写库。
```

---

## 最终验收清单

实现方交付前必须确认：

- [ ] `postmarket_reviews` 表存在。
- [ ] `GET /api/v1/postmarket-review` 未生成时返回 `missing`。
- [ ] `POST /api/v1/postmarket-review/generate` 可生成并持久化复盘。
- [ ] `force=False` 不重复覆盖，`force=True` 可重新生成。
- [ ] 纪律提醒覆盖待处理计划、未读提醒、T+1 风险、卖出原因缺失。
- [ ] 明日关注覆盖 open 持仓、未读提醒、未计划核心候选、亏损卖出、策略记忆异常。
- [ ] 今日卖出口径仍基于 `trades WHERE side='sell'`。
- [ ] 前端有盘后复盘区块，且不破坏 P6 今日工作台。
- [ ] `npm run lint` 通过。
- [ ] `npm run build` 通过。
- [ ] 中文完成报告已写。
