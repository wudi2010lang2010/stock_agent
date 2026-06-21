# Hot Stock Agent Web P7.5-D A 股交易日历接入设计

**日期**: 2026-06-04  
**阶段**: P7.5-D  
**范围**: 本机定时任务与 A 股交易日历联动  
**定位**: 防止休市日自动跑盘前、盘中和盘后任务，提升页面可解释性

## 1. 背景

P7.5-B/C 已经完成本机定时任务、盘中雷达和财联社雷达，但当前调度器只按自然日和固定时间点运行。这样会在周末、节假日、交易日历缺失时产生误导性自动任务。

系统里已经存在 SQLite 表 `trade_calendar(exchange, cal_date, is_open)`，数据同步流程也会调用 Tushare `trade_cal`，但目前交易日历没有持久化写入，也没有接入调度决策。

## 2. 目标

1. 自动定时任务只在 A 股开市日运行。
2. 周末、节假日、交易日历缺失或过期时，自动任务保护性跳过。
3. 手动“执行一次”允许运行，但必须明确标记“仅用于调试或复盘，不代表盘中实时决策”。
4. 页面显示今日是否交易日、休市原因、下一交易日和日历数据状态。
5. 不用本地历史文件伪装实时结果；交易日历只判断调度可否运行，不替代实时行情。

## 3. 非目标

- 不做复杂节假日编辑器。
- 不接入多交易所多市场策略；第一版只按 A 股通用交易日判断。
- 不改变 P7.6 候选来源、疑似龙头、交易位逻辑。
- 不改变盘前、盘中、盘后任务的业务计算细节。
- 不自动买入、不自动卖出。

## 4. 核心规则

### 4.1 自动任务

自动调度器 tick 时先判断目标日期：

- `is_open = 1`: 允许自动运行。
- `is_open = 0`: 跳过自动运行，记录跳过原因。
- 本地没有该日期日历: 跳过自动运行，状态为 `unknown`。
- 日历表为空或无法判断下一交易日: 跳过自动运行，状态为 `unavailable`。

保护原则是“宁可少跑，不误跑”。未知状态不猜测开市。

### 4.2 手动任务

用户点击“执行一次”时允许运行：

- 如果今日是交易日: 正常执行。
- 如果今日休市或日历未知: 仍允许执行，但返回 `manual_warning`。
- 前端必须展示中文提示：`今日休市/交易日历未知，本次仅用于调试或复盘，不代表盘中实时决策。`

### 4.3 休市日 next_run

自动调度在休市日不应生成当天任务。下一次运行时间要滚动到下一个开市日的对应时间点：

- 固定任务：滚动到下一交易日的固定时间。
- 盘中 15 分钟任务：滚动到下一交易日 `09:30`。
- 财联社雷达：滚动到下一交易日 `10:00`。

### 4.4 日历缺失降级

当本地交易日历缺失或过期，并且 Tushare 暂时不可用：

- 自动任务全部暂停。
- 页面显示：`交易日历不可用，自动调度已保护性暂停。`
- 手动任务仍可执行，并带调试/复盘提示。
- 不用周一到周五的简单规则代替真实交易日历。

## 5. 数据设计

沿用现有表：

```sql
CREATE TABLE IF NOT EXISTS trade_calendar (
    exchange TEXT NOT NULL,
    cal_date TEXT NOT NULL,
    is_open INTEGER NOT NULL,
    PRIMARY KEY (exchange, cal_date)
);
```

新增或复用 `app_settings` 记录日历同步元数据：

```text
trade_calendar_last_sync_at
trade_calendar_start_date
trade_calendar_end_date
trade_calendar_source
```

不新增独立元数据表，避免 P7.5-D 过度扩张。

## 6. 服务设计

新增 `hot_stock_agent/services/trading_calendar_service.py`。

核心方法：

- `sync_calendar(start_date, end_date, source="tushare")`: 从 Tushare 拉取 `trade_cal` 并写入 `trade_calendar`。
- `get_day_status(cal_date)`: 返回今日状态、下一交易日和数据状态。
- `is_auto_run_allowed(cal_date)`: 返回自动任务是否允许运行。
- `next_trade_day(cal_date)`: 查询下一开市日。
- `build_manual_warning(cal_date)`: 为手动执行生成中文提示。

返回结构示例：

```json
{
  "cal_date": "20260606",
  "is_open": false,
  "status": "closed",
  "reason": "休市日",
  "next_trade_date": "20260608",
  "data_status": "success",
  "auto_run_allowed": false,
  "manual_run_allowed": true,
  "manual_warning": "今日休市，本次仅用于调试或复盘，不代表盘中实时决策。"
}
```

## 7. 调度器接入

`SchedulerService` 注入 `TradingCalendarService`。

tick 流程：

1. 检查全局定时任务是否开启。
2. 对每个启用任务读取 `next_run`。
3. 如果到点，先用 `TradingCalendarService` 判断日期。
4. 自动任务不允许运行时，不调用 `run_job_once`。
5. 将 `next_run` 推进到下一交易日对应时间点。
6. 写入结构化任务事件或日志，说明跳过原因。

`run_job_once` 增加手动执行语义：

- 默认参数 `manual=True` 用于 API 手动触发。
- 调度器内部调用使用 `manual=False`。
- 手动执行即使休市也允许启动任务，但返回 `manual_warning`。

## 8. API 设计

新增：

```text
GET /api/v1/calendar/today
POST /api/v1/calendar/sync
```

`GET /api/v1/scheduler/jobs` 增加字段：

```json
{
  "calendar": {
    "cal_date": "20260604",
    "status": "open",
    "next_trade_date": "20260605",
    "data_status": "success",
    "auto_run_allowed": true,
    "manual_run_allowed": true
  }
}
```

`POST /api/v1/scheduler/jobs/{job_id}/run-once` 增加返回字段：

```json
{
  "status": "started",
  "task_id": "task_intraday_check_xxxxxxxx",
  "manual_warning": "今日休市，本次仅用于调试或复盘，不代表盘中实时决策。"
}
```

## 9. 前端设计

今日工作台“定时任务”区块增加一行日历状态：

- 交易日：`今日开市，下一交易日 2026-06-05`
- 休市日：`今日休市，自动调度已跳过，下一交易日 2026-06-08`
- 日历未知：`交易日历不可用，自动调度已保护性暂停`

点击手动执行休市任务时：

- 后端返回 `manual_warning`。
- 前端用 toast 展示该 warning。
- 任务仍按现有轮询流程刷新状态和页面数据。

## 10. 测试策略

### 10.1 服务测试

- 有 `is_open=1` 时自动任务允许运行。
- 有 `is_open=0` 时自动任务禁止运行，手动允许。
- 日历缺失时自动任务禁止运行，手动允许。
- 下一交易日查询跳过连续休市日。
- 日历同步会写入 `trade_calendar` 和 `app_settings` 元数据。

### 10.2 调度测试

- 周六到点不触发任务，`next_run` 推进到下一交易日。
- 交易日到点正常触发任务。
- 日历缺失到点不触发任务。
- 手动执行休市任务返回 warning 且启动任务。

### 10.3 API 测试

- `GET /calendar/today` 返回状态结构。
- `POST /calendar/sync` 能写入模拟日历。
- `GET /scheduler/jobs` 带 calendar 字段。
- `POST /scheduler/jobs/{job_id}/run-once` 休市日带 warning。

### 10.4 页面验收

- 页面显示交易日历状态。
- 休市日启用自动任务后不会自动触发。
- 手动执行休市任务出现中文 warning。
- 控制台无 error。

## 11. 风险与边界

- Tushare 不可用时不能自动猜测交易日，只能保护性暂停。
- 交易日历表为空时，用户需要先点击同步日历或运行数据同步。
- 手动执行休市任务可能产生调试性盘中记录，页面必须明确风险提示。
- 后续可以加入定时任务“日历自动补齐”，但本阶段只做手动同步和同步流程写库。

## 12. 验收标准

1. 定向测试通过。
2. `npm run lint` 与 `npm run build` 通过。
3. 真实页面显示日历状态。
4. 休市日自动调度跳过，不启动业务任务。
5. 休市日手动执行可以启动，但必须展示调试/复盘 warning。
6. 文档、页面和接口均使用中文说明关键状态。
