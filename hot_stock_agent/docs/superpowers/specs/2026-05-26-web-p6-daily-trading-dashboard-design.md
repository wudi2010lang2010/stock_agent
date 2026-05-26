# Web P6 每日交易驾驶舱设计文档

**日期**: 2026-05-26  
**阶段**: Web P6  
**目标页面**: 今日工作台  
**前置基线**: P1-P5 Web 主链路已通过真实页面验收  
**核心定位**: 把每天“推荐、计划、持仓、提醒、卖出、复盘、策略记忆”集中到一个可操作驾驶舱

---

## 1. 设计目标

P6 要解决的问题不是新增一个孤立功能，而是把 P1-P5 已有能力串成用户每天能看的总控台。

用户打开 Web 后，应该能在一个页面回答：

1. 今天盘前推荐了哪些股票？
2. 哪些推荐已经克隆为买入计划？
3. 哪些计划已经确认买入？
4. 当前持仓有没有风险或离场提醒？
5. 今天卖出了什么，真实盈亏如何？
6. 有没有违反纪律，例如同日卖出、无理由升级、观察池误交易？
7. 策略记忆有没有更新，真实交易统计有没有变化？
8. 下一步我应该手动看什么、确认什么、复盘什么？

P6 只做聚合、展示、提醒和入口跳转，不做自动交易。

---

## 2. 不做范围

P6 明确不做以下事项：

- 不接券商接口。
- 不自动下单。
- 不自动买入。
- 不自动卖出。
- 不修改候选池策略。
- 不修改评分权重。
- 不修改买入、卖出、止盈、止损规则。
- 不新增复杂历史撮合回测引擎。
- 不在实时数据失败时用本地历史文件伪装实时结果。

---

## 3. 页面形态

P6 建议直接改造现有“今日工作台”Tab，不新增重复入口。

页面名称：

`📈 今日工作台`

页面结构从上到下分为 7 个区块：

1. 今日状态条
2. 盘前推荐总览
3. 买入计划执行
4. 持仓风险与离场提醒
5. 今日卖出与真实盈亏
6. 策略记忆更新
7. 今日纪律与下一步动作

---

## 4. 数据来源

P6 聚合现有数据，不优先新增数据库表。

| 区块 | 数据来源 | 说明 |
|---|---|---|
| 今日状态条 | `workflow_runs`, `sync_progress`, 系统时间 | 展示今日交易日、盘前流程状态、数据同步状态 |
| 盘前推荐总览 | `strategy_snapshots`, `/api/v1/premarket/results` | 展示 Top1-3、4-10、11-20 计数和核心候选 |
| 买入计划执行 | `buy_plans`, `trades`, `positions` | 展示计划数、确认数、取消数、计划到持仓的追溯 |
| 持仓风险与离场提醒 | `positions`, `exit_strategies`, `alerts` | 展示 open 持仓、未读提醒、最新风险 |
| 今日卖出与真实盈亏 | `positions`, `trades`, `TradeReviewService` | 展示今日平仓、累计盈亏、T+1 标记 |
| 策略记忆更新 | `StrategyMetricsService` | 展示真实交易统计和前向统计状态 |
| 今日纪律与下一步动作 | 聚合计算 | 根据已有记录给出人工检查项 |

---

## 5. 后端设计

### 5.1 新增服务

新增文件：

`hot_stock_agent/services/daily_dashboard_service.py`

职责：

- 聚合 P1-P5 已有服务和表。
- 返回一个面向页面的完整 JSON。
- 所有缺失数据都以 `data_status` 标记，不抛出误导性成功。
- 不写交易数据。
- 不触发实时行情补偿。

服务类：

```python
class DailyDashboardService:
    def __init__(self, sqlite_store, duckdb_store):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def get_dashboard(self, trade_date: str | None = None) -> dict:
        ...
```

### 5.2 新增 API

新增接口：

`GET /api/v1/daily-dashboard?trade_date=YYYYMMDD`

参数：

- `trade_date`: 可选，默认当前日期，格式 `YYYYMMDD`。

返回顶层结构：

```json
{
  "trade_date": "20260526",
  "generated_at": "2026-05-26T10:30:00",
  "data_status": "success",
  "status_bar": {},
  "premarket": {},
  "plans": {},
  "positions": {},
  "sells": {},
  "strategy_memory": {},
  "discipline": {},
  "next_actions": []
}
```

### 5.3 数据状态约定

每个区块必须有自己的 `data_status`：

- `success`: 数据完整可展示。
- `empty`: 没有数据，但属于正常状态。
- `missing`: 预期应该有数据，但当前没找到。
- `partial`: 部分来源成功，部分来源失败。
- `error`: 聚合失败，需要展示错误摘要。

顶层 `data_status` 规则：

- 所有区块 `success` 或 `empty` -> `success`
- 任一区块 `partial` -> `partial`
- 任一区块 `error` -> `partial`，除非完全无法生成页面
- 完全无法读取 SQLite -> `error`

---

## 6. 响应结构

### 6.1 今日状态条

```json
{
  "status_bar": {
    "trade_date": "20260526",
    "premarket_status": "success",
    "latest_premarket_run_id": "run_xxx",
    "sync_status": "success",
    "last_sync_date": "20260525",
    "open_position_count": 3,
    "unread_alert_count": 2,
    "closed_today_count": 1,
    "data_status": "success"
  }
}
```

### 6.2 盘前推荐总览

```json
{
  "premarket": {
    "run_id": "run_xxx",
    "total_candidates": 20,
    "core_count": 3,
    "backup_count": 7,
    "watch_count": 10,
    "top_core": [
      {
        "code": "000564.SZ",
        "name": "供销大集",
        "rank": 1,
        "score": 57.8,
        "candidate_bucket": "core_1_3",
        "has_buy_plan": true,
        "has_confirmed_buy": true,
        "snapshot_id": "snap_xxx"
      }
    ],
    "data_status": "success"
  }
}
```

### 6.3 买入计划执行

```json
{
  "plans": {
    "planned_count": 2,
    "confirmed_count": 1,
    "cancelled_count": 0,
    "core_plan_count": 1,
    "backup_plan_count": 0,
    "items": [
      {
        "plan_id": "plan_xxx",
        "code": "000564.SZ",
        "name": "供销大集",
        "status": "confirmed",
        "source": "core_candidate",
        "candidate_bucket": "core_1_3",
        "planned_price": 1.8,
        "reference_price": 1.8,
        "has_position": true,
        "position_id": "pos_xxx"
      }
    ],
    "data_status": "success"
  }
}
```

### 6.4 持仓风险与离场提醒

```json
{
  "positions": {
    "open_count": 3,
    "total_unrealized_pnl": 120.5,
    "unread_alert_count": 2,
    "risk_count": 1,
    "items": [
      {
        "position_id": "pos_xxx",
        "code": "000564.SZ",
        "name": "供销大集",
        "quantity": 100,
        "cost_price": 1.8,
        "current_price": 1.9,
        "return_pct": 5.56,
        "stop_loss_pct": -5.0,
        "target_profit_pct": 10.0,
        "latest_alert_type": "take_profit",
        "latest_alert_message": "接近止盈",
        "unread_alert_count": 1
      }
    ],
    "data_status": "success"
  }
}
```

### 6.5 今日卖出与真实盈亏

```json
{
  "sells": {
    "closed_today_count": 1,
    "realized_pnl_today": 5.0,
    "t1_violation_count": 1,
    "items": [
      {
        "position_id": "pos_xxx",
        "code": "000564.SZ",
        "name": "供销大集",
        "realized_pnl": 5.0,
        "realized_return_pct": 2.78,
        "holding_days": 0,
        "closed_at": "2026-05-25 22:29:20",
        "discipline_tag": "manual_other",
        "is_t1_compliant": 0
      }
    ],
    "data_status": "success"
  }
}
```

### 6.6 策略记忆更新

```json
{
  "strategy_memory": {
    "window": "1m",
    "horizon_days": 5,
    "real_trade_summary": {
      "closed_count": 4,
      "win_count": 2,
      "loss_count": 2,
      "win_rate": 0.5,
      "avg_return_pct": -2.91,
      "cumulative_pnl": 105.3
    },
    "sample_count": 0,
    "success_count": 0,
    "data_status": "success"
  }
}
```

### 6.7 今日纪律与下一步动作

纪律检查只做提示，不自动执行：

```json
{
  "discipline": {
    "items": [
      {
        "level": "warning",
        "type": "t1_violation",
        "message": "今日存在同日卖出记录，请确认是否为测试或纪律外操作。",
        "related_id": "tr_sell_xxx"
      }
    ],
    "data_status": "success"
  },
  "next_actions": [
    {
      "priority": "high",
      "action_type": "review_alerts",
      "title": "查看 2 条未读持仓提醒",
      "target_tab": "position_monitor"
    }
  ]
}
```

---

## 7. 前端设计

改造文件：

`hot_stock_agent/web/frontend/src/App.jsx`

建议把现有“今日工作台”升级为驾驶舱，不新建重复 Tab。

页面区块：

1. 顶部状态条：交易日、盘前状态、同步状态、持仓数、未读提醒、今日已平仓。
2. 盘前推荐总览：核心候选三张小卡，附买入计划/已买入状态。
3. 买入计划执行：计划数、已确认数、待确认数、取消数，展示最近计划。
4. 持仓风险：open 持仓、收益率、止损止盈参数、最新提醒。
5. 今日卖出：今日平仓明细、真实盈亏、T+1 标记。
6. 策略记忆：真实交易统计摘要和数据状态。
7. 下一步动作：以人工动作卡片展示，不自动执行。

交互规则：

- 点击候选或计划，可切换到对应 Tab，不在 P6 页面重复实现复杂表单。
- “执行盯盘”可以复用 P3 现有按钮逻辑。
- “刷新”只重新拉取 dashboard，不触发盘前流程、不触发数据同步。
- 若某区块 `data_status = missing/partial/error`，页面展示原因和可人工跳转入口。

---

## 8. 后端查询原则

### 8.1 不写交易数据

`DailyDashboardService.get_dashboard()` 默认只读。

允许读取：

- SQLite `workflow_runs`
- SQLite `buy_plans`
- SQLite `positions`
- SQLite `trades`
- SQLite `alerts`
- SQLite `sync_progress`
- DuckDB `strategy_snapshots`
- 现有服务 `TradeReviewService`
- 现有服务 `StrategyMetricsService`

不允许写入：

- `buy_plans`
- `positions`
- `trades`
- `alerts`
- `strategy_memory_*`

### 8.2 数据缺失不能伪装成功

示例：

- 当天没有成功盘前流程：`premarket.data_status = "missing"`。
- 没有买入计划：`plans.data_status = "empty"`。
- 没有持仓：`positions.data_status = "empty"`。
- 策略记忆表为空：`strategy_memory.data_status = "success"`，但 `sample_count = 0`。
- DuckDB 读取失败：`premarket.data_status = "error"`，顶层 `data_status = "partial"`。

---

## 9. 测试设计

### 9.1 服务层测试

新增：

`hot_stock_agent/tests/test_daily_dashboard_service.py`

覆盖：

- 空数据时返回完整结构，区块状态为 `empty/missing`。
- 有盘前快照、买入计划、持仓、提醒、平仓记录时能聚合。
- 同日卖出能在纪律区显示 warning。
- DuckDB 盘前数据缺失时不影响持仓、复盘、策略记忆区块。

### 9.2 API 测试

新增：

`hot_stock_agent/tests/test_web_p6_daily_dashboard_api.py`

覆盖：

- `GET /api/v1/daily-dashboard` 返回 200。
- 非法 `trade_date` 返回 400。
- 响应包含 7 个区块。
- 不触发交易写入。

### 9.3 前端验收

至少验证：

- 今日工作台能加载驾驶舱。
- 空数据时页面不崩溃。
- 有测试数据时能展示候选、计划、持仓、卖出、策略记忆。
- console 无 error/warn。

---

## 10. 验收标准

P6 完成后必须满足：

1. P1-P5 真实页面主链路仍可走通。
2. `GET /api/v1/daily-dashboard` 返回完整结构。
3. 今日工作台展示 7 个区块。
4. 每个区块都有明确数据状态。
5. 数据缺失时不伪装成实时成功。
6. 页面不出现空白、不崩溃、不 console 报错。
7. 不新增自动交易能力。
8. 不改候选池策略、评分权重、买卖规则。
9. P6 服务/API 测试通过。
10. 前端 `npm run lint` 和 `npm run build` 通过。

---

## 11. 实施建议

建议 Claude Code 按以下顺序实现：

1. 先写 `DailyDashboardService` 的失败测试。
2. 实现只读聚合服务。
3. 增加 `/api/v1/daily-dashboard` API。
4. 写 API 测试。
5. 改造今日工作台前端。
6. 做浏览器真实页面验收。
7. 更新中文完成报告。

不要在 P6 中顺手重构 P1-P5 服务，也不要移动已有表结构。

