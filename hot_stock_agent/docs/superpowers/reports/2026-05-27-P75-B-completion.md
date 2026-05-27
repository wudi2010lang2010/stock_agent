# P7.5-B 本机定时任务 — 阶段报告

**日期**: 2026-05-27
**状态**: 第二交付批次完成，待 Codex 审查

## 实现范围

P7.5-B 完成了本机定时任务的基础设施：

1. SchedulerService — 7 个默认任务、默认关闭、时间点计算、Tick 触发器
2. FastAPI lifespan 后台调度线程 — seed + 每 30 秒 tick
3. 调度 API — GET jobs / POST enabled / POST job enabled / POST run-once
4. 前端"定时任务"区块 — 总开关、任务列表、下次运行、上次状态、手动执行

## 修改文件

| 文件 | 操作 | 说明 |
|------|------|------|
| `services/scheduler_service.py` | 新建 | 调度服务：seed/状态/时间点/run/tick |
| `tests/test_web_p75_scheduler_service.py` | 新建 | 17 个测试用例 |
| `tests/test_web_p75_api_contract.py` | 修改 | +5 个调度 API 测试 |
| `web/backend/app.py` | 修改 | 调度后台线程 + 4 个调度 API |
| `web/frontend/src/App.jsx` | 修改 | 今日工作台第 9 区块"定时任务" |

## 后台调度线程

在 FastAPI lifespan 中接入（与现有 PositionMonitorDaemon 同理）：

- `startup`: `SchedulerService.seed_default_jobs()` → 启动 `SchedulerDaemon` 守护线程，每 30 秒调用 `scheduler_service.tick()`
- 默认全局开关关闭时 `tick()` 立即返回，不触发任何任务
- `shutdown`: `stop_event.set()` + `join(timeout=3.0)` 安全退出
- 测试环境通过 `HSA_DISABLE_MONITOR=1` 跳过线程启动

## 首次到点修复

`tick()` 处理 next_run=NULL 的场景：使用 `compute_next_run(include_current=True)` 查找当前时刻对应的候选时间点（含当前）。如果当前时间正好是某个到点时间，触发任务并更新 next_run 为下一个时间点。

## 默认任务

| job_type | 名称 | 时间 |
|----------|------|------|
| data_gap_check | 数据缺口轻检查 | 08:50 |
| sync_check | 盘前数据同步检查 | 09:00 |
| premarket | 盘前筛选 | 09:20 |
| intraday_check | 盘中检查（每15分钟） | 09:30-11:30, 13:00-14:45 |
| cls_news_radar | 财联社新闻雷达（每30分钟） | 10:00-11:30, 13:00-14:30 |
| strategy_memory_sync | 策略记忆补齐 | 15:15 |
| postmarket_review | 盘后复盘 | 15:30 |

## 新增 API

- `GET /api/v1/scheduler/jobs` — 返回全局开关状态 + 所有任务列表
- `POST /api/v1/scheduler/enabled` — 设置全局总开关
- `POST /api/v1/scheduler/jobs/{job_id}/enabled` — 启停单个任务
- `POST /api/v1/scheduler/jobs/{job_id}/run-once` — 手动执行一次（TaskRunner 异步；不存在的 job_id 返回 404）

## 验收要点

| 验收项 | 结果 |
|--------|------|
| 默认全局调度关闭 | `is_enabled()` returns False |
| 调度后台线程在 lifespan 启动 | SchedulerDaemon 线程自动 seed + tick |
| tick 关闭时不触发任何任务 | triggered = [] |
| 首次到点 (next_run=NULL 且 current=09:30) 触发任务 | 新增 `test_first_tick_triggers_when_at_timepoint` |
| 首次不在时间点只设 next_run 不触发 | 新增 `test_first_tick_not_at_timepoint_only_sets_next` |
| 盘中检查时间点 = 设计文档 17 个点 | `_get_intraday_checkpoints()` 精确匹配 |
| 09:30 不在 CLS_NEWS_TIMEPOINTS | 最早为 10:00 |
| 午休 next_run = 13:00 | `compute_next_run` 验证 |
| 14:45 后 intraday next_run = None | `compute_next_run` 验证 |
| 前端总开关/任务列表/手动执行 | lint 0, build 386ms |

## 测试结果

| 测试组 | 通过 |
|--------|------|
| SchedulerService | 17 passed |
| API contract (含调度 API) | 10 passed |
| Schema / Event / Maintenance | 15 passed |
| P6/P5/P4 关键回归 | 13 passed |

前端: lint 0 errors, build 386ms

## 不变边界

- 不自动下单
- 调度默认关闭，后台线程 tick 只在启用后才触发任务
- 09:30 不跑财联社新闻
- 午休不盘中检查
- 14:45 后不盘中检查
- 所有任务通过 TaskRunner 异步执行
