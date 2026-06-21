# Web Trading Calendar Scheduler Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 A 股交易日历接入 Hot Stock Agent Web 本机调度器，让自动任务跳过休市日，手动任务保留调试入口并明确风险提示。

**Architecture:** 新增独立 `TradingCalendarService` 封装日历查询、同步、下一交易日计算和手动 warning。`SchedulerService` 只消费该服务的判断结果，不直接碰 Tushare；FastAPI 暴露日历状态和同步接口；前端在今日工作台展示日历状态和手动执行 warning。

**Tech Stack:** Python 3、FastAPI、SQLite、Tushare、React、pytest、npm lint/build。

---

## 0. 设计依据

- 设计文档：`hot_stock_agent/docs/superpowers/specs/2026-06-04-web-trading-calendar-scheduler-design.md`
- 现有日历表：`hot_stock_agent/storage/db_initializer.py` 中的 `trade_calendar`
- 现有调度器：`hot_stock_agent/services/scheduler_service.py`
- 现有同步服务：`hot_stock_agent/services/data_sync_service.py`
- 现有定时任务页面：`hot_stock_agent/web/frontend/src/App.jsx`

## 1. 文件结构

- Create: `hot_stock_agent/services/trading_calendar_service.py`
  - 负责日历查询、Tushare 同步、下一交易日计算、自动/手动运行判断。
- Create: `hot_stock_agent/tests/test_web_p75_trading_calendar_service.py`
  - 覆盖交易日、休市日、日历缺失、下一交易日和同步写库。
- Modify: `hot_stock_agent/services/scheduler_service.py`
  - 注入交易日历服务，自动 tick 时休市跳过，手动 run-once 返回 warning。
- Modify: `hot_stock_agent/tests/test_web_p75_scheduler_service.py`
  - 增加交易日历调度测试。
- Modify: `hot_stock_agent/services/data_sync_service.py`
  - 获取 `trade_cal` 后写入 `trade_calendar`。
- Modify: `hot_stock_agent/web/backend/app.py`
  - 新增 `/api/v1/calendar/today`、`/api/v1/calendar/sync`，调度 API 返回日历字段。
- Modify: `hot_stock_agent/tests/test_web_p75_api_contract.py`
  - 增加日历 API 和 scheduler warning 合约测试。
- Modify: `hot_stock_agent/web/frontend/src/App.jsx`
  - 展示日历状态，手动执行 warning toast。

## 2. Task 1: TradingCalendarService 服务

**Files:**
- Create: `hot_stock_agent/services/trading_calendar_service.py`
- Test: `hot_stock_agent/tests/test_web_p75_trading_calendar_service.py`

- [ ] **Step 1: 写失败测试**

在 `hot_stock_agent/tests/test_web_p75_trading_calendar_service.py` 新建测试：

```python
from pathlib import Path
from unittest.mock import Mock

import pandas as pd

from hot_stock_agent.storage.db_initializer import DBInitializer
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.services.trading_calendar_service import TradingCalendarService


def _store(tmp_path: Path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()
    return SQLiteStore(str(sqlite_path))


def test_open_day_allows_auto_run(tmp_path):
    store = _store(tmp_path)
    with store.get_conn() as conn:
        conn.execute(
            "INSERT INTO trade_calendar(exchange, cal_date, is_open) VALUES ('SSE', '20260604', 1)"
        )
        conn.execute(
            "INSERT INTO trade_calendar(exchange, cal_date, is_open) VALUES ('SSE', '20260605', 1)"
        )

    status = TradingCalendarService(store).get_day_status("20260604")

    assert status["status"] == "open"
    assert status["auto_run_allowed"] is True
    assert status["manual_run_allowed"] is True
    assert status["next_trade_date"] == "20260605"


def test_closed_day_blocks_auto_but_allows_manual(tmp_path):
    store = _store(tmp_path)
    with store.get_conn() as conn:
        conn.execute(
            "INSERT INTO trade_calendar(exchange, cal_date, is_open) VALUES ('SSE', '20260606', 0)"
        )
        conn.execute(
            "INSERT INTO trade_calendar(exchange, cal_date, is_open) VALUES ('SSE', '20260608', 1)"
        )

    status = TradingCalendarService(store).get_day_status("20260606")

    assert status["status"] == "closed"
    assert status["auto_run_allowed"] is False
    assert status["manual_run_allowed"] is True
    assert status["next_trade_date"] == "20260608"
    assert "仅用于调试或复盘" in status["manual_warning"]


def test_missing_calendar_blocks_auto_protectively(tmp_path):
    store = _store(tmp_path)

    status = TradingCalendarService(store).get_day_status("20260604")

    assert status["status"] == "unknown"
    assert status["data_status"] == "missing"
    assert status["auto_run_allowed"] is False
    assert status["manual_run_allowed"] is True
    assert "交易日历不可用" in status["manual_warning"]


def test_next_trade_day_skips_consecutive_closed_days(tmp_path):
    store = _store(tmp_path)
    with store.get_conn() as conn:
        conn.executemany(
            "INSERT INTO trade_calendar(exchange, cal_date, is_open) VALUES ('SSE', ?, ?)",
            [
                ("20260606", 0),
                ("20260607", 0),
                ("20260608", 1),
            ],
        )

    assert TradingCalendarService(store).next_trade_day("20260606") == "20260608"


def test_sync_calendar_writes_rows_and_metadata(tmp_path):
    store = _store(tmp_path)
    pro = Mock()
    pro.trade_cal.return_value = pd.DataFrame([
        {"exchange": "SSE", "cal_date": "20260604", "is_open": 1},
        {"exchange": "SSE", "cal_date": "20260605", "is_open": 1},
        {"exchange": "SSE", "cal_date": "20260606", "is_open": 0},
    ])

    result = TradingCalendarService(store).sync_calendar(
        start_date="20260604",
        end_date="20260606",
        pro=pro,
    )

    assert result["status"] == "success"
    assert result["rows"] == 3
    with store.get_conn() as conn:
        count = conn.execute("SELECT COUNT(*) FROM trade_calendar").fetchone()[0]
        source = conn.execute(
            "SELECT value FROM app_settings WHERE key='trade_calendar_source'"
        ).fetchone()["value"]
    assert count == 3
    assert source == "tushare"
```

- [ ] **Step 2: 运行失败测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p75_trading_calendar_service.py -q
```

Expected:

```text
FAILED ... ModuleNotFoundError: No module named 'hot_stock_agent.services.trading_calendar_service'
```

- [ ] **Step 3: 实现服务**

创建 `hot_stock_agent/services/trading_calendar_service.py`：

```python
from __future__ import annotations

from datetime import datetime
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore


class TradingCalendarService:
    DEFAULT_EXCHANGE = "SSE"

    def __init__(self, sqlite_store: SQLiteStore):
        self.sqlite_store = sqlite_store

    @staticmethod
    def _normalize_date(cal_date: str) -> str:
        text = str(cal_date).strip()
        if len(text) == 10 and "-" in text:
            return text.replace("-", "")
        if len(text) != 8 or not text.isdigit():
            raise ValueError(f"交易日期格式错误: {cal_date}")
        return text

    @staticmethod
    def _display_date(cal_date: Optional[str]) -> Optional[str]:
        if not cal_date:
            return None
        return f"{cal_date[:4]}-{cal_date[4:6]}-{cal_date[6:]}"

    def next_trade_day(self, cal_date: str) -> Optional[str]:
        cal_date = self._normalize_date(cal_date)
        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(
                """
                SELECT cal_date
                FROM trade_calendar
                WHERE cal_date > ? AND is_open = 1
                ORDER BY cal_date ASC
                LIMIT 1
                """,
                (cal_date,),
            ).fetchone()
        return row["cal_date"] if row else None

    def get_day_status(self, cal_date: Optional[str] = None) -> dict:
        cal_date = self._normalize_date(cal_date or datetime.now().strftime("%Y%m%d"))
        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(
                """
                SELECT is_open
                FROM trade_calendar
                WHERE cal_date = ?
                ORDER BY CASE WHEN exchange = ? THEN 0 ELSE 1 END
                LIMIT 1
                """,
                (cal_date, self.DEFAULT_EXCHANGE),
            ).fetchone()
            total = conn.execute("SELECT COUNT(*) FROM trade_calendar").fetchone()[0]

        next_day = self.next_trade_day(cal_date)
        if row is None:
            reason = "交易日历不可用，自动调度已保护性暂停。"
            return {
                "cal_date": cal_date,
                "cal_date_display": self._display_date(cal_date),
                "is_open": None,
                "status": "unknown",
                "reason": reason,
                "next_trade_date": next_day,
                "next_trade_date_display": self._display_date(next_day),
                "data_status": "empty" if total == 0 else "missing",
                "auto_run_allowed": False,
                "manual_run_allowed": True,
                "manual_warning": "交易日历不可用，本次仅用于调试或复盘，不代表盘中实时决策。",
            }

        is_open = int(row["is_open"]) == 1
        if is_open:
            return {
                "cal_date": cal_date,
                "cal_date_display": self._display_date(cal_date),
                "is_open": True,
                "status": "open",
                "reason": "今日开市",
                "next_trade_date": next_day,
                "next_trade_date_display": self._display_date(next_day),
                "data_status": "success",
                "auto_run_allowed": True,
                "manual_run_allowed": True,
                "manual_warning": None,
            }

        return {
            "cal_date": cal_date,
            "cal_date_display": self._display_date(cal_date),
            "is_open": False,
            "status": "closed",
            "reason": "今日休市",
            "next_trade_date": next_day,
            "next_trade_date_display": self._display_date(next_day),
            "data_status": "success",
            "auto_run_allowed": False,
            "manual_run_allowed": True,
            "manual_warning": "今日休市，本次仅用于调试或复盘，不代表盘中实时决策。",
        }

    def is_auto_run_allowed(self, cal_date: Optional[str] = None) -> bool:
        return self.get_day_status(cal_date)["auto_run_allowed"] is True

    def build_manual_warning(self, cal_date: Optional[str] = None) -> Optional[str]:
        return self.get_day_status(cal_date)["manual_warning"]

    def sync_calendar(self, start_date: str, end_date: str, pro=None, source: str = "tushare") -> dict:
        start_date = self._normalize_date(start_date)
        end_date = self._normalize_date(end_date)
        if start_date > end_date:
            raise ValueError("开始日期不能晚于结束日期")
        if pro is None:
            from hot_stock_agent.utils.tushare_client import get_pro
            pro = get_pro()

        df = pro.trade_cal(exchange="", start_date=start_date, end_date=end_date)
        rows = []
        if df is not None and not df.empty:
            for item in df.to_dict(orient="records"):
                rows.append((
                    str(item.get("exchange") or self.DEFAULT_EXCHANGE),
                    self._normalize_date(str(item["cal_date"])),
                    int(item["is_open"]),
                ))

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.sqlite_store.get_conn() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO trade_calendar(exchange, cal_date, is_open)
                VALUES (?, ?, ?)
                """,
                rows,
            )
            settings = {
                "trade_calendar_last_sync_at": now_str,
                "trade_calendar_start_date": start_date,
                "trade_calendar_end_date": end_date,
                "trade_calendar_source": source,
            }
            conn.executemany(
                "INSERT OR REPLACE INTO app_settings(key, value) VALUES (?, ?)",
                list(settings.items()),
            )

        return {
            "status": "success",
            "rows": len(rows),
            "start_date": start_date,
            "end_date": end_date,
            "source": source,
            "updated_at": now_str,
        }
```

- [ ] **Step 4: 运行服务测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p75_trading_calendar_service.py -q
```

Expected:

```text
5 passed
```

## 3. Task 2: DataSyncService 写入交易日历

**Files:**
- Modify: `hot_stock_agent/services/data_sync_service.py`
- Test: `hot_stock_agent/tests/test_web_p75_trading_calendar_service.py`

- [ ] **Step 1: 增加失败测试**

在 `test_web_p75_trading_calendar_service.py` 追加：

```python
def test_sync_calendar_keeps_closed_days_for_scheduler(tmp_path):
    store = _store(tmp_path)
    pro = Mock()
    pro.trade_cal.return_value = pd.DataFrame([
        {"exchange": "SSE", "cal_date": "20260606", "is_open": 0},
        {"exchange": "SSE", "cal_date": "20260608", "is_open": 1},
    ])

    TradingCalendarService(store).sync_calendar("20260606", "20260608", pro=pro)

    with store.get_conn() as conn:
        rows = conn.execute(
            "SELECT cal_date, is_open FROM trade_calendar ORDER BY cal_date"
        ).fetchall()
    assert [(row["cal_date"], row["is_open"]) for row in rows] == [
        ("20260606", 0),
        ("20260608", 1),
    ]
```

- [ ] **Step 2: 运行测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p75_trading_calendar_service.py::test_sync_calendar_keeps_closed_days_for_scheduler -q
```

Expected:

```text
1 passed
```

- [ ] **Step 3: 修改 DataSyncService**

在 `hot_stock_agent/services/data_sync_service.py` 获取 `cal_df` 后写入交易日历：

```python
from hot_stock_agent.services.trading_calendar_service import TradingCalendarService

...

cal_df = pro.trade_cal(exchange='', start_date=start_date, end_date=end_date)
TradingCalendarService(self.sqlite_store).sync_calendar(
    start_date=start_date,
    end_date=end_date,
    pro=pro,
)
open_days_df = cal_df[cal_df["is_open"] == 1]
trade_days = sorted(open_days_df["cal_date"].tolist())
```

说明：这里会调用两次 `trade_cal`。若要避免重复请求，可在 `TradingCalendarService` 增加 `upsert_calendar_df(df, start_date, end_date)`。推荐实现 `upsert_calendar_df`，让 DataSyncService 复用已经拿到的 `cal_df`。

- [ ] **Step 4: 若实现 upsert_calendar_df，补最小测试**

在服务测试里新增：

```python
def test_upsert_calendar_df_writes_existing_trade_cal_response(tmp_path):
    store = _store(tmp_path)
    df = pd.DataFrame([
        {"exchange": "SSE", "cal_date": "20260604", "is_open": 1},
        {"exchange": "SSE", "cal_date": "20260606", "is_open": 0},
    ])

    result = TradingCalendarService(store).upsert_calendar_df(
        df,
        start_date="20260604",
        end_date="20260606",
    )

    assert result["rows"] == 2
```

Expected:

```text
1 passed
```

## 4. Task 3: SchedulerService 接入日历

**Files:**
- Modify: `hot_stock_agent/services/scheduler_service.py`
- Test: `hot_stock_agent/tests/test_web_p75_scheduler_service.py`

- [ ] **Step 1: 写失败测试：休市日自动跳过**

在 `test_web_p75_scheduler_service.py` 追加：

```python
def test_tick_skips_closed_day_and_rolls_to_next_trade_day(tmp_path):
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()
    service.set_enabled(True)
    with sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260606', 0)")
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260608', 1)")
        conn.execute(
            "UPDATE scheduler_jobs SET enabled=1, next_run='2026-06-06 09:30' "
            "WHERE job_type='intraday_check'"
        )

    triggered = service.tick(now=_at(2026, 6, 6, 9, 30))

    assert triggered == []
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT next_run, status FROM scheduler_jobs WHERE job_type='intraday_check'"
        ).fetchone()
    assert row["next_run"] == "2026-06-08 09:30"
    assert row["status"] == "idle"
```

- [ ] **Step 2: 写失败测试：日历缺失自动保护性暂停**

```python
def test_tick_skips_when_calendar_missing(tmp_path):
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()
    service.set_enabled(True)
    with sqlite_store.get_conn() as conn:
        conn.execute(
            "UPDATE scheduler_jobs SET enabled=1, next_run='2026-06-06 09:30' "
            "WHERE job_type='intraday_check'"
        )

    triggered = service.tick(now=_at(2026, 6, 6, 9, 30))

    assert triggered == []
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT status FROM scheduler_jobs WHERE job_type='intraday_check'"
        ).fetchone()
    assert row["status"] == "idle"
```

- [ ] **Step 3: 写失败测试：手动休市执行返回 warning**

```python
def test_manual_run_once_closed_day_returns_warning_and_starts(tmp_path):
    service, sqlite_store = _make_service(tmp_path)
    service.seed_default_jobs()
    with sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260606', 0)")

    result = service.run_job_once("intraday_check", now=_at(2026, 6, 6, 9, 30), manual=True)

    assert result["status"] == "started"
    assert "仅用于调试或复盘" in result["manual_warning"]
```

- [ ] **Step 4: 运行失败测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p75_scheduler_service.py::test_tick_skips_closed_day_and_rolls_to_next_trade_day hot_stock_agent/tests/test_web_p75_scheduler_service.py::test_tick_skips_when_calendar_missing hot_stock_agent/tests/test_web_p75_scheduler_service.py::test_manual_run_once_closed_day_returns_warning_and_starts -q
```

Expected:

```text
failed
```

- [ ] **Step 5: 实现 SchedulerService 变更**

修改构造函数：

```python
from hot_stock_agent.services.trading_calendar_service import TradingCalendarService

class SchedulerService:
    def __init__(self, sqlite_store: SQLiteStore, task_runner, duckdb_store=None, calendar_service=None):
        self.sqlite_store = sqlite_store
        self.task_runner = task_runner
        self.duckdb_store = duckdb_store
        self.calendar_service = calendar_service or TradingCalendarService(sqlite_store)
```

新增按交易日计算下一次运行：

```python
    def compute_next_trade_run_at(self, job_type: str, now: datetime) -> Optional[str]:
        next_day = self.calendar_service.next_trade_day(now.strftime("%Y%m%d"))
        if not next_day:
            return None
        if job_type == "intraday_check":
            first_time = INTRA_CHECKPOINTS[0]
        elif job_type == "cls_news_radar":
            first_time = CLS_NEWS_TIMEPOINTS[0]
        else:
            with self.sqlite_store.get_conn() as conn:
                row = conn.execute(
                    "SELECT schedule_value FROM scheduler_jobs WHERE job_type = ?",
                    (job_type,),
                ).fetchone()
            first_time = row["schedule_value"] if row else None
        if not first_time:
            return None
        return f"{next_day[:4]}-{next_day[4:6]}-{next_day[6:]} {first_time}"
```

在 `tick()` 到点触发前加入：

```python
                day_status = self.calendar_service.get_day_status(now.strftime("%Y%m%d"))
                if not day_status["auto_run_allowed"]:
                    self._update_next_run(
                        job["job_id"],
                        self.compute_next_trade_run_at(job["job_type"], now),
                    )
                    with self.sqlite_store.get_conn() as conn:
                        conn.execute(
                            "UPDATE scheduler_jobs SET status='idle' WHERE job_id=?",
                            (job["job_id"],),
                        )
                    continue
```

修改 `run_job_once` 签名和返回：

```python
    def run_job_once(self, job_type: str, now: Optional[datetime] = None, manual: bool = True) -> dict:
        ...
        manual_warning = None
        if manual:
            manual_warning = self.calendar_service.build_manual_warning(now.strftime("%Y%m%d"))
        ...
        result = {"status": "started", "task_id": task_id}
        if manual_warning:
            result["manual_warning"] = manual_warning
        return result
```

调度器内部自动触发改为：

```python
result = self.run_job_once(job["job_type"], now=now, manual=False)
```

- [ ] **Step 6: 运行调度测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p75_scheduler_service.py -q
```

Expected:

```text
passed
```

## 5. Task 4: FastAPI 日历接口与调度合约

**Files:**
- Modify: `hot_stock_agent/web/backend/app.py`
- Test: `hot_stock_agent/tests/test_web_p75_api_contract.py`

- [ ] **Step 1: 写 API 失败测试**

在 `test_web_p75_api_contract.py` 追加：

```python
def test_calendar_today_endpoint_returns_status(client):
    with client.app.state.sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260604', 1)")

    res = client.get("/api/v1/calendar/today?date=20260604")

    assert res.status_code == 200
    data = res.json()
    assert data["calendar"]["status"] == "open"
    assert data["calendar"]["auto_run_allowed"] is True


def test_scheduler_jobs_includes_calendar_status(client):
    with client.app.state.sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260604', 1)")

    res = client.get("/api/v1/scheduler/jobs?date=20260604")

    assert res.status_code == 200
    assert res.json()["calendar"]["status"] == "open"


def test_manual_run_once_closed_day_returns_warning(client):
    with client.app.state.sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260606', 0)")

    res = client.post("/api/v1/scheduler/jobs/job_intraday/run-once?date=20260606")

    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "started"
    assert "仅用于调试或复盘" in data["manual_warning"]
```

- [ ] **Step 2: 运行失败测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p75_api_contract.py::test_calendar_today_endpoint_returns_status hot_stock_agent/tests/test_web_p75_api_contract.py::test_scheduler_jobs_includes_calendar_status hot_stock_agent/tests/test_web_p75_api_contract.py::test_manual_run_once_closed_day_returns_warning -q
```

Expected:

```text
failed
```

- [ ] **Step 3: 实现 API**

在 `app.py` 增加：

```python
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
```

修改 scheduler jobs：

```python
@app.get("/api/v1/scheduler/jobs")
def get_scheduler_jobs(date: Optional[str] = None):
    ...
    from hot_stock_agent.services.trading_calendar_service import TradingCalendarService
    calendar = TradingCalendarService(app.state.sqlite_store).get_day_status(date)
    return {
        "enabled": service.is_enabled(),
        "jobs": service.list_jobs(),
        "calendar": calendar,
    }
```

修改 run-once：

```python
@app.post("/api/v1/scheduler/jobs/{job_id}/run-once")
def post_scheduler_job_run_once(job_id: str, date: Optional[str] = None):
    ...
    now = datetime.strptime(date, "%Y%m%d") if date else datetime.now()
    return service.run_job_once(row["job_type"], now=now, manual=True)
```

- [ ] **Step 4: 运行 API 测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p75_api_contract.py -q
```

Expected:

```text
passed
```

## 6. Task 5: 前端展示日历状态和 warning

**Files:**
- Modify: `hot_stock_agent/web/frontend/src/App.jsx`

- [ ] **Step 1: 修改 fetchSchedulerJobs 状态消费**

确保 `schedulerData.calendar` 被保存，现有 `setSchedulerData(await res.json())` 可以直接保留。

- [ ] **Step 2: 在定时任务区块展示日历状态**

在 “定时任务”标题下方、任务列表上方增加：

```jsx
{schedulerData?.calendar && (
  <div style={{
    marginBottom: '10px',
    padding: '8px 10px',
    borderRadius: '8px',
    background: schedulerData.calendar.auto_run_allowed ? 'rgba(27, 191, 161, 0.08)' : 'rgba(248, 113, 113, 0.08)',
    border: `1px solid ${schedulerData.calendar.auto_run_allowed ? 'rgba(27, 191, 161, 0.35)' : 'rgba(248, 113, 113, 0.35)'}`,
    color: schedulerData.calendar.auto_run_allowed ? 'var(--green-primary)' : '#f87171',
    fontSize: '12px'
  }}>
    {schedulerData.calendar.status === 'open'
      ? `今日开市，下一交易日 ${schedulerData.calendar.next_trade_date_display || '--'}`
      : schedulerData.calendar.status === 'closed'
        ? `今日休市，自动调度已跳过，下一交易日 ${schedulerData.calendar.next_trade_date_display || '--'}`
        : '交易日历不可用，自动调度已保护性暂停'}
  </div>
)}
```

- [ ] **Step 3: 手动执行 warning toast**

修改 `handleSchedulerRunOnce`：

```jsx
if (res.ok && data.status === 'started') {
  if (data.manual_warning) {
    addToast('warning', data.manual_warning);
  } else {
    addToast('success', '任务已提交执行');
  }
  await fetchSchedulerJobs();
  startSchedulerTaskPoller(data.task_id, jobId);
}
```

如果 `addToast` 不支持 `warning` 样式，就用 `error` 颜色会过重；推荐在 toast 渲染处增加 warning 分支，使用金色边框或当前已有的提示色。

- [ ] **Step 4: 前端静态验证**

Run:

```powershell
cd hot_stock_agent/web/frontend
npm run lint
npm run build
```

Expected:

```text
lint 0 errors
build successful
```

## 7. Task 6: 回归与真实页面验收

**Files:**
- No code changes unless verification fails.

- [ ] **Step 1: 定向回归**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_web_p75_trading_calendar_service.py hot_stock_agent/tests/test_web_p75_scheduler_service.py hot_stock_agent/tests/test_web_p75_api_contract.py hot_stock_agent/tests/test_web_p75_scheduler_dispatcher.py -q
```

Expected:

```text
passed
```

- [ ] **Step 2: 前端回归**

Run:

```powershell
cd hot_stock_agent/web/frontend
npm run lint
npm run build
```

Expected:

```text
lint 0 errors
build successful
```

- [ ] **Step 3: 启动本机服务**

如果服务未运行，使用项目批处理：

```powershell
$env:HSA_NO_ELEVATE='1'
$env:HSA_NO_PAUSE='1'
cmd /c start_backend.bat
cmd /c start_frontend.bat
```

Expected:

```text
http://127.0.0.1:8000/api/v1/health 返回 healthy
http://localhost:5174/ 可打开
```

- [ ] **Step 4: 页面验收**

在今日工作台检查：

1. 定时任务区显示交易日历状态。
2. 若今日休市或日历未知，总开关开启后不会自动触发业务任务。
3. 点击“执行一次”时出现中文 warning。
4. 手动任务完成后仍能自动刷新对应页面区块。
5. 浏览器控制台无 `error`。

- [ ] **Step 5: 更新上下文索引和完成报告**

修改：

- `hot_stock_agent/CONTEXT_INDEX.md`
- 新建 `hot_stock_agent/docs/superpowers/reports/YYYY-MM-DD-P75-D-trading-calendar-completion.md`

报告必须包含：

```text
测试结果
页面验收结果
休市日自动跳过规则
手动执行 warning 行为
仍未解决的边界
```

## 8. Claude Code 执行提示

请 Claude Code 严格按以下约束执行：

1. 全程中文报告。
2. 不自动交易，不接券商账户。
3. 不把历史行情伪装成实时行情。
4. 自动任务在交易日历 unknown/unavailable 时必须保护性暂停。
5. 手动执行休市任务必须返回并展示 warning。
6. 不提交 `.env`，不读取或输出密钥。
7. 先写失败测试，再改实现。
8. 每个任务完成后运行对应测试，不要把失败留到最后。

## 9. 自检清单

- 覆盖设计文档所有目标。
- 不新增复杂节假日编辑器。
- 不修改候选池策略。
- 不改自动交易边界。
- 所有用户可见状态均为中文。
- 交易日历缺失时不猜测开市。
