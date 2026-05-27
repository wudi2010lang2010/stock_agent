# P7.5-A 系统维护与日志治理 — 阶段报告

**日期**: 2026-05-26
**状态**: 第一交付批次完成，待 Codex 审查

## 实现范围

P7.5-A 完成了系统维护和日志治理的基础设施：

1. 新增 7 张 SQLite 表 + scheduler_jobs 扩展
2. TaskEventService 结构化任务日志
3. MaintenanceService 清空测试交易数据 + 备份 + 重算统计
4. 维护 API（预览/清空/重算/备份列表）

## 新增表

| 表名 | 用途 |
|------|------|
| `task_events` | 结构化任务日志（阶段/级别/标题/摘要/指标JSON） |
| `maintenance_backups` | 清空操作前的 SQLite 备份记录（无论清空成败均写入，可追溯） |
| `intraday_checkpoints` | 盘中检查点摘要 |
| `intraday_sector_flows` | 板块资金流向 |
| `intraday_sector_leaders` | 板块龙头、容量龙头、补涨候选 |
| `intraday_news_events` | 财联社新闻去重事件 |
| `intraday_news_analysis` | 新闻窗口分析结果 |

`scheduler_jobs` 新增列: job_name, enabled, schedule_type, schedule_value, last_run_at, last_task_id

## 新增 API

- `GET /api/v1/maintenance/trading-data-preview` — 预览各表将删除的数据条数
- `POST /api/v1/maintenance/clear-test-trading-data` — 清空测试交易数据（需确认文字"清空测试交易数据"；confirm_text 错误返回 400；删除失败回滚返回 500）
- `POST /api/v1/maintenance/recompute-statistics` — 重算统计（强制通过 TaskRunner 异步执行，立即返回 status=started + task_id；无 TaskRunner 时返回 503）
- `GET /api/v1/maintenance/backups` — 列出维护备份记录

## 关键设计决策

- **清空全成全败**: 所有 DELETE 在同一事务中执行，任一表失败则 ROLLBACK，杜绝部分删除。备份记录写入独立连接，无论成败均可追溯。
- **重算强制异步**: `recompute_statistics` 不再支持同步降级，无 TaskRunner 时服务层抛 RuntimeError，API 层返回 503。重算逻辑通过 `TaskRunner.run_async` 后台线程执行，`_run_recompute_logic` 写入 3 条结构化 task_events。
- **TaskService 集成**: `TaskService.append_task_event()` 封装委托 `TaskEventService`，使 task_events 不是孤立服务。

## 测试结果

| 测试组 | 通过 |
|--------|------|
| P7.5 schema | 5 passed |
| TaskEventService | 4 passed |
| MaintenanceService | 6 passed（含 RuntimeError / async-started） |
| API contract | 5 passed（含 400 拒绝 / started 状态断言） |

回归: P6/P5/P4 关键测试 13 passed
前端: lint 0 errors, build 254ms

## 下一批次

P7.5-B：本机定时任务（SchedulerService + 定时任务 API + 前端定时任务区块）
