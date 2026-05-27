# Web P7.5 系统维护、日志治理、本机定时任务与盘中雷达 Implementation Plan（实现计划）

> **给执行代理:** 必须使用 `superpowers:subagent-driven-development`（推荐）或 `superpowers:executing-plans` 按任务逐项执行。所有步骤使用 checkbox（`- [ ]`）追踪。

**目标:** 实现 P7.5 的系统维护、日志治理、本机定时任务、15 分钟盘中检查、板块热钱雷达和财联社新闻雷达，让系统进入可日常使用状态。

**架构:** 在现有 FastAPI、SQLite、DuckDB、TaskRunner 基础上新增维护服务、结构化任务事件、调度服务和盘中雷达服务。所有长任务通过 `task_runs` 追踪，所有实时失败显式标记不可用，不使用历史数据伪装实时结果。

**技术栈:** Python、FastAPI、SQLite、DuckDB、React、Vite、AKShare、pytest、npm lint/build。

---

## 执行前必须阅读

- `hot_stock_agent/CONTEXT_INDEX.md`
- `hot_stock_agent/docs/superpowers/specs/2026-05-26-hot-stock-agent-overall-requirements.md`
- `hot_stock_agent/docs/superpowers/specs/2026-05-26-web-p75-maintenance-scheduler-intraday-radar-design.md`
- `hot_stock_agent/services/task_service.py`
- `hot_stock_agent/services/daily_dashboard_service.py`
- `hot_stock_agent/services/postmarket_review_service.py`
- `hot_stock_agent/scripts/run_intraday_check.py`

---

## 分批交付要求

P7.5 必须按三批交付，不允许一次性混改：

1. P7.5-A：系统维护与日志治理。
2. P7.5-B：本机定时任务。
3. P7.5-C：盘中雷达与财联社新闻雷达。

每批完成后写中文阶段报告，并给 Codex 审查。

---

## 文件结构

预计新增或修改：

- 修改: `hot_stock_agent/storage/db_initializer.py`
- 新增: `hot_stock_agent/services/task_event_service.py`
- 新增: `hot_stock_agent/services/maintenance_service.py`
- 新增: `hot_stock_agent/services/scheduler_service.py`
- 新增: `hot_stock_agent/services/intraday_radar_service.py`
- 新增: `hot_stock_agent/services/cls_news_radar_service.py`
- 修改: `hot_stock_agent/web/backend/app.py`
- 修改: `hot_stock_agent/web/frontend/src/App.jsx`
- 新增测试:
  - `hot_stock_agent/tests/test_web_p75_schema_contract.py`
  - `hot_stock_agent/tests/test_web_p75_maintenance_service.py`
  - `hot_stock_agent/tests/test_web_p75_scheduler_service.py`
  - `hot_stock_agent/tests/test_web_p75_intraday_radar_service.py`
  - `hot_stock_agent/tests/test_web_p75_api_contract.py`
- 新增报告:
  - `hot_stock_agent/docs/superpowers/reports/2026-05-26-P75-completion.md`

---

## 任务 1：Schema 基线

**文件:**
- 修改: `hot_stock_agent/storage/db_initializer.py`
- 新增: `hot_stock_agent/tests/test_web_p75_schema_contract.py`

- [ ] **步骤 1：写失败测试**

测试必须验证以下表存在：

```text
task_events
maintenance_backups
intraday_checkpoints
intraday_sector_flows
intraday_sector_leaders
intraday_news_events
intraday_news_analysis
```

并验证 `scheduler_jobs` 至少包含：

```text
job_id
job_type
job_name
enabled
status
schedule_type
schedule_value
last_run_at
next_run
last_task_id
created_at
updated_at
```

运行：

```bash
python -m pytest hot_stock_agent/tests/test_web_p75_schema_contract.py -q
```

预期：失败，因为表或列尚未创建。

- [ ] **步骤 2：实现 schema**

在 `DBInitializer._init_sqlite()` 中创建表，并在 `_migrate_sqlite_columns()` 中补齐 `scheduler_jobs` 的新列。不得删除已有表。

- [ ] **步骤 3：验证通过**

运行：

```bash
python -m pytest hot_stock_agent/tests/test_web_p75_schema_contract.py -q
```

预期：通过。

---

## 任务 2：结构化任务日志

**文件:**
- 新增: `hot_stock_agent/services/task_event_service.py`
- 修改: `hot_stock_agent/services/task_service.py`
- 新增测试: `hot_stock_agent/tests/test_web_p75_task_event_service.py`

- [ ] **步骤 1：写失败测试**

覆盖：

- `append_event()` 能写入 `task_events`。
- `list_events(task_id)` 按时间返回。
- 旧 `append_task_log()` 仍可用。

- [ ] **步骤 2：实现服务**

新增 `TaskEventService`：

```python
class TaskEventService:
    def __init__(self, sqlite_store):
        self.store = sqlite_store

    def append_event(self, task_id, stage, level, title, summary, metrics=None, raw_ref=None):
        ...

    def list_events(self, task_id):
        ...
```

`TaskService` 可增加轻量包装方法 `append_task_event()`，但不能破坏原 `logs` 字段。

- [ ] **步骤 3：验证**

运行：

```bash
python -m pytest hot_stock_agent/tests/test_web_p75_task_event_service.py -q
```

---

## 任务 3：系统维护服务

**文件:**
- 新增: `hot_stock_agent/services/maintenance_service.py`
- 新增测试: `hot_stock_agent/tests/test_web_p75_maintenance_service.py`

- [ ] **步骤 1：写失败测试**

覆盖：

- `preview_clear_trading_data()` 返回各表将删除数量。
- `clear_test_trading_data(confirm_text)` 确认文字错误时拒绝。
- 清空前生成 SQLite 备份记录。
- 清空只删除允许表。
- 清空后不删除 `workflow_runs`、`reports`、`strategy_snapshots`。

- [ ] **步骤 2：实现维护服务**

服务方法：

```python
class MaintenanceService:
    CONFIRM_TEXT = "清空测试交易数据"

    def preview_clear_trading_data(self) -> dict:
        ...

    def clear_test_trading_data(self, confirm_text: str) -> dict:
        ...

    def recompute_statistics(self) -> dict:
        ...
```

清空表白名单：

```python
[
    "buy_plans",
    "trades",
    "positions",
    "exit_strategies",
    "alerts",
    "postmarket_reviews",
    "ai_reviews",
]
```

备份目录：

```text
hot_stock_agent/data/backups/
```

- [ ] **步骤 3：验证**

运行：

```bash
python -m pytest hot_stock_agent/tests/test_web_p75_maintenance_service.py -q
```

---

## 任务 4：维护 API

**文件:**
- 修改: `hot_stock_agent/web/backend/app.py`
- 新增测试: `hot_stock_agent/tests/test_web_p75_api_contract.py`

- [ ] **步骤 1：写 API 测试**

覆盖：

```text
GET  /api/v1/maintenance/trading-data-preview
POST /api/v1/maintenance/clear-test-trading-data
POST /api/v1/maintenance/recompute-statistics
GET  /api/v1/maintenance/backups
```

确认文字错误返回 400。

- [ ] **步骤 2：实现 API**

危险清空请求模型：

```python
class ClearTradingDataRequest(BaseModel):
    confirm_text: str
```

重算统计必须通过 `TaskRunner` 后台执行，不要同步阻塞页面。

- [ ] **步骤 3：验证**

运行：

```bash
python -m pytest hot_stock_agent/tests/test_web_p75_api_contract.py -q
```

---

## 任务 5：本机定时任务服务

**文件:**
- 新增: `hot_stock_agent/services/scheduler_service.py`
- 新增测试: `hot_stock_agent/tests/test_web_p75_scheduler_service.py`

- [ ] **步骤 1：写失败测试**

覆盖：

- 默认全局调度关闭。
- 盘中检查时间点生成正确。
- 09:30 不生成财联社新闻任务。
- 午休时间不生成盘中任务。
- 14:45 后不生成盘中任务。
- 15:30 生成盘后复盘任务。

- [ ] **步骤 2：实现调度服务**

实现：

```python
class SchedulerService:
    def __init__(self, sqlite_store, task_runner):
        ...

    def seed_default_jobs(self):
        ...

    def is_enabled(self) -> bool:
        ...

    def set_enabled(self, enabled: bool):
        ...

    def list_jobs(self) -> list[dict]:
        ...

    def compute_next_run(self, job_type: str, now=None) -> str | None:
        ...

    def tick(self, now=None) -> list[dict]:
        ...
```

盘中检查时间点必须使用设计文档中的固定列表。

财联社新闻时间点必须使用：

```text
10:00, 10:30, 11:00, 11:30, 13:00, 13:30, 14:00, 14:30
```

- [ ] **步骤 3：验证**

运行：

```bash
python -m pytest hot_stock_agent/tests/test_web_p75_scheduler_service.py -q
```

---

## 任务 6：调度 API 和前端定时任务区块

**文件:**
- 修改: `hot_stock_agent/web/backend/app.py`
- 修改: `hot_stock_agent/web/frontend/src/App.jsx`

- [ ] **步骤 1：实现 API**

新增：

```text
GET  /api/v1/scheduler/jobs
POST /api/v1/scheduler/enabled
POST /api/v1/scheduler/jobs/{job_id}/enabled
POST /api/v1/scheduler/jobs/{job_id}/run-once
```

- [ ] **步骤 2：前端展示**

页面新增“定时任务”区块：

- 总开关。
- 任务列表。
- 下次运行时间。
- 上次状态。
- 手动执行一次。

- [ ] **步骤 3：验证**

运行：

```bash
cd hot_stock_agent/web/frontend
npm run lint
npm run build
```

---

## 任务 7：盘中雷达服务

**文件:**
- 新增: `hot_stock_agent/services/intraday_radar_service.py`
- 新增测试: `hot_stock_agent/tests/test_web_p75_intraday_radar_service.py`

- [ ] **步骤 1：写失败测试**

覆盖：

- `run_checkpoint(trade_date, time_label)` 写入 `intraday_checkpoints`。
- 实时行情失败时 `data_status = unavailable`。
- 不使用本地历史伪装实时行情。
- 能输出 Top20 兑现状态。
- 能输出板块流入、流出、晋级、退潮结构。

- [ ] **步骤 2：实现服务**

服务方法：

```python
class IntradayRadarService:
    def __init__(self, sqlite_store, duckdb_store):
        ...

    def run_checkpoint(self, trade_date: str, time_label: str) -> dict:
        ...

    def get_latest_checkpoint(self) -> dict:
        ...

    def get_latest_sector_radar(self) -> dict:
        ...
```

第一版可先使用现有 Top20 快照、腾讯实时行情和已有题材标签构建候选相关板块雷达；如果全市场板块资金接口不可用，必须标记 `partial` 或 `unavailable`。

- [ ] **步骤 3：验证**

运行：

```bash
python -m pytest hot_stock_agent/tests/test_web_p75_intraday_radar_service.py -q
```

---

## 任务 8：财联社新闻雷达服务

**文件:**
- 新增: `hot_stock_agent/services/cls_news_radar_service.py`
- 新增测试: `hot_stock_agent/tests/test_web_p75_cls_news_radar_service.py`

- [ ] **步骤 1：写失败测试**

覆盖：

- 09:30 不应执行新闻分析。
- 10:00 应分析 09:30-10:00 新闻窗口。
- 新闻去重。
- 接口失败返回 `data_status = unavailable`。

- [ ] **步骤 2：实现服务**

使用 AKShare：

```python
ak.stock_info_global_cls()
```

服务方法：

```python
class ClsNewsRadarService:
    NEWS_TIMEPOINTS = ["1000", "1030", "1100", "1130", "1300", "1330", "1400", "1430"]

    def run_window_analysis(self, trade_date: str, time_label: str) -> dict:
        ...

    def get_latest_analysis(self) -> dict:
        ...
```

必须：

- 过滤时间窗口。
- 标题去重。
- 标记关联板块、关联股票、利好/利空/中性。
- 结果写入 `intraday_news_events` 和 `intraday_news_analysis`。

- [ ] **步骤 3：验证**

运行：

```bash
python -m pytest hot_stock_agent/tests/test_web_p75_cls_news_radar_service.py -q
```

---

## 任务 9：盘中雷达 API 和前端区块

**文件:**
- 修改: `hot_stock_agent/web/backend/app.py`
- 修改: `hot_stock_agent/web/frontend/src/App.jsx`

- [ ] **步骤 1：API**

新增：

```text
GET  /api/v1/intraday/checkpoints
GET  /api/v1/intraday/checkpoints/latest
POST /api/v1/intraday/run-once
GET  /api/v1/intraday/sector-radar/latest
GET  /api/v1/intraday/news-radar/latest
```

- [ ] **步骤 2：前端**

今日工作台增加“盘中雷达”区块：

- 当前检查时间。
- Top20 确认、晋级、降级、失效数量。
- 板块流入 Top5。
- 板块流出 Top5。
- 晋级板块与龙头候选。
- 财联社新闻摘要。
- 数据状态提示。

- [ ] **步骤 3：验证**

运行：

```bash
cd hot_stock_agent/web/frontend
npm run lint
npm run build
```

---

## 任务 10：整体验证和完成报告

**文件:**
- 新增: `hot_stock_agent/docs/superpowers/reports/2026-05-26-P75-completion.md`

- [ ] **步骤 1：运行 P7.5 定向测试**

运行：

```bash
python -m pytest hot_stock_agent/tests/test_web_p75_schema_contract.py hot_stock_agent/tests/test_web_p75_task_event_service.py hot_stock_agent/tests/test_web_p75_maintenance_service.py hot_stock_agent/tests/test_web_p75_scheduler_service.py hot_stock_agent/tests/test_web_p75_intraday_radar_service.py hot_stock_agent/tests/test_web_p75_cls_news_radar_service.py hot_stock_agent/tests/test_web_p75_api_contract.py -q
```

- [ ] **步骤 2：运行关键回归**

运行：

```bash
python -m pytest hot_stock_agent/tests/test_web_p6_daily_dashboard_api.py hot_stock_agent/tests/test_daily_dashboard_service.py hot_stock_agent/tests/test_trade_close_service.py hot_stock_agent/tests/test_strategy_memory_service.py -q
```

- [ ] **步骤 3：前端验证**

运行：

```bash
cd hot_stock_agent/web/frontend
npm run lint
npm run build
```

- [ ] **步骤 4：浏览器验收**

验收：

- 系统维护区块可见。
- 定时任务总开关默认关闭。
- 手动执行任务可生成 task_run。
- 盘中雷达区块可显示数据状态。
- 清空测试交易数据必须二次确认。
- 页面无 console error/warn。

- [ ] **步骤 5：中文完成报告**

完成报告必须列出：

- 修改文件。
- 新增表。
- 新增 API。
- 测试命令和结果。
- 前端 lint/build 结果。
- 浏览器验收结果。
- 已知风险。

