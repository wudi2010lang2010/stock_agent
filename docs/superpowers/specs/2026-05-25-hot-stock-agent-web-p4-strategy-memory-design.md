# Hot Stock Agent Web P4 策略记忆统计设计

## 1. 设计结论

P4 做“策略记忆统计”，不做复杂历史重放回测引擎。

它的目标是把每天系统给出的候选、Top 策略、用户是否生成买入计划、用户是否确认买入、最终是否卖出、后续 1/3/5/10/20 个交易日表现都沉淀进数据库，然后在 Web 页面统计最近一周、一个月、一年以及全量样本的胜率、收益、回撤和策略稳定性。

这一步是为了回答三个问题：

1. 系统每天选出的 Top 候选，后面到底表现怎么样。
2. 用户真正买过的票，胜率和收益怎么样。
3. 哪些来源、分层、题材、策略条件更可靠，哪些只是看起来热闹。

## 2. 范围边界

### 2.1 本阶段做什么

1. 保存每日候选快照的“策略记忆样本”。
2. 为每个样本补齐未来多个交易日的表现。
3. 统计最近一周、一个月、一年胜率。
4. 区分“系统推荐样本”和“用户真实交易样本”。
5. 在 Web 页面展示策略记忆仪表盘。
6. 所有结果写数据库，不再依赖 Markdown 作为业务状态。

### 2.2 本阶段不做什么

1. 不做分钟级撮合引擎。
2. 不模拟盘口、滑点、排队成交。
3. 不自动下单。
4. 不改变候选池策略、评分权重、买卖规则。
5. 不把未来数据用于当天盘前/盘中预测。
6. 不在实时接口失败时用历史行情伪装实时数据。

## 3. 核心概念

### 3.1 策略记忆样本

策略记忆样本是一次候选输出的可追溯记录。它来自 P2/P3 已经入库的 `strategy_snapshots`、`buy_plans`、`positions`、`trades`。

一个样本至少包含：

1. 交易日。
2. 工作流类型：盘前、盘中、盘后回放。
3. 股票代码和名称。
4. 排名。
5. 候选分层：核心 Top1-3、备选4-10、观察11-20。
6. 总分、初排/粗排评分。
7. 题材、触发条件、交易策略文本。
8. 参考价。
9. 是否生成买入计划。
10. 是否确认买入。
11. 是否最终卖出。

### 3.2 系统推荐胜率

系统推荐胜率不等同于真实交易胜率。它回答的是：

“如果当时关注这个候选，后续是否给过合理机会？”

推荐胜率按未来表现计算，建议默认使用以下口径：

| 指标 | 含义 |
| --- | --- |
| `close_return_pct` | 从参考价到未来第 N 个交易日收盘价的收益率 |
| `max_return_pct` | 未来 N 个交易日最高价相对参考价的最大收益率 |
| `max_drawdown_pct` | 未来 N 个交易日最低价相对参考价的最大回撤 |
| `hit_profit` | `max_return_pct` 达到目标阈值 |
| `hit_stop` | `max_drawdown_pct` 触及止损阈值 |
| `opportunity_win` | 先达到目标阈值，且没有先触及止损阈值 |

默认阈值建议：

1. 目标收益：`+3%`、`+5%` 两档都统计。
2. 风险回撤：`-3%`、`-5%` 两档都统计。
3. 页面默认展示 `+5% / -3%` 的稳健口径，同时允许切换口径。

这些阈值只用于统计展示，不改变 P2/P3 的交易规则。

### 3.3 用户真实交易胜率

真实交易胜率只看用户确认买入和记录卖出的事实。

统计口径：

1. 已卖出持仓：按 `trades` 和 `positions.realized_pnl` 计算真实盈亏。
2. 未卖出持仓：只进入浮盈浮亏统计，不计入已实现胜率。
3. 部分卖出：按已卖出部分计算已实现收益，剩余部分进入浮盈浮亏。

真实交易胜率回答的是：

“用户按照系统辅助决策买入后，实际交易结果怎么样？”

## 4. 数据设计

P4 可以继续使用 SQLite + DuckDB 双库。

1. SQLite 保存策略记忆样本、补齐状态、统计结果和用户交易事实。
2. DuckDB 保存历史行情、日线、复权因子、基础指标等大体量历史数据。

### 4.1 新增 SQLite 表：strategy_memory_items

用途：保存每个候选样本的稳定记忆入口。

建议字段：

```sql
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
);
```

### 4.2 新增 SQLite 表：strategy_memory_outcomes

用途：保存未来表现补齐结果。

建议字段：

```sql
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
);
```

`data_status` 建议值：

| 状态 | 含义 |
| --- | --- |
| `pending` | 尚未到可计算日期 |
| `success` | 已成功补齐 |
| `missing_data` | 历史行情缺失 |
| `failed` | 计算异常 |

### 4.3 新增 SQLite 表：strategy_memory_metrics

用途：保存聚合统计快照，避免每次页面打开都全量扫描。

建议字段：

```sql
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
);
```

`group_type` 建议：

1. `all`：全部样本。
2. `candidate_bucket`：核心/备选/观察。
3. `rank_range`：Top1-3、Top4-10、Top11-20。
4. `theme`：题材。
5. `has_buy_plan`：是否生成买入计划。
6. `has_confirmed_buy`：是否真实买入。

## 5. 服务设计

### 5.1 StrategyMemoryService

建议新增：

```text
hot_stock_agent/services/strategy_memory_service.py
```

职责：

1. 从 `strategy_snapshots` 同步或补齐 `strategy_memory_items`。
2. 关联 `buy_plans`、`positions`、`trades` 更新真实交易状态。
3. 为已到期样本创建 outcome 计算任务。
4. 提供仪表盘查询数据。

关键方法：

```python
sync_memory_items(trade_date: str | None = None) -> dict
refresh_trade_links(trade_date: str | None = None) -> dict
list_memory_items(filters: dict) -> list[dict]
```

### 5.2 StrategyOutcomeService

建议新增：

```text
hot_stock_agent/services/strategy_outcome_service.py
```

职责：

1. 根据交易日和 horizon 计算未来表现。
2. 从 DuckDB 历史行情读取日线和复权数据。
3. 不读取实时行情，不参与当天预测。
4. 对数据不足的样本标记 `pending` 或 `missing_data`。

关键方法：

```python
compute_due_outcomes(as_of_date: str | None = None) -> dict
compute_outcome(memory_id: str, horizon_days: int) -> dict
```

### 5.3 StrategyMetricsService

建议新增：

```text
hot_stock_agent/services/strategy_metrics_service.py
```

职责：

1. 聚合最近一周、一个月、一年、全量表现。
2. 按候选分层、排名区间、题材、是否买入分组。
3. 写入 `strategy_memory_metrics`。
4. 给 API 提供已聚合视图。

关键方法：

```python
rebuild_metrics(metric_date: str | None = None) -> dict
get_metrics_dashboard(window_name: str = "1m") -> dict
```

## 6. API 设计

### 6.1 手动同步策略记忆

```http
POST /api/v1/strategy-memory/sync
```

请求：

```json
{
  "trade_date": "20260525"
}
```

返回：

```json
{
  "status": "success",
  "items_created": 20,
  "items_updated": 3,
  "trade_links_updated": 2
}
```

### 6.2 手动补齐未来表现

```http
POST /api/v1/strategy-memory/compute-outcomes
```

请求：

```json
{
  "as_of_date": "20260610",
  "horizons": [1, 3, 5, 10, 20]
}
```

返回：

```json
{
  "status": "success",
  "computed": 120,
  "pending": 30,
  "missing_data": 2,
  "failed": 0
}
```

### 6.3 重建统计指标

```http
POST /api/v1/strategy-memory/rebuild-metrics
```

返回：

```json
{
  "status": "success",
  "metrics_written": 96
}
```

### 6.4 策略记忆仪表盘

```http
GET /api/v1/strategy-memory/dashboard?window=1m&horizon=5
```

返回：

```json
{
  "window": "1m",
  "horizon_days": 5,
  "summary": {
    "sample_count": 120,
    "win_rate_profit_3": 0.58,
    "win_rate_profit_5": 0.36,
    "avg_close_return_pct": 1.8,
    "avg_max_drawdown_pct": -2.7
  },
  "groups": [
    {
      "group_type": "candidate_bucket",
      "group_value": "core_1_3",
      "sample_count": 24,
      "win_rate_profit_5": 0.46,
      "avg_close_return_pct": 2.4
    }
  ],
  "data_status": "success",
  "generated_at": "2026-05-25T13:00:00+08:00"
}
```

## 7. 前端页面设计

P4 应使用现有“策略记忆回测”Tab，不新建营销页。

### 7.1 顶部总览

展示：

1. 样本总数。
2. 最近一周胜率。
3. 最近一个月胜率。
4. 最近一年胜率。
5. 平均收益。
6. 平均最大回撤。

### 7.2 维度对比

默认展示：

1. 核心 Top1-3。
2. 备选4-10。
3. 观察11-20。
4. 已生成买入计划。
5. 已确认买入。
6. 已平仓真实交易。

每个维度展示：

1. 样本数。
2. `+3%` 达成率。
3. `+5%` 达成率。
4. `-3%` 触及率。
5. `-5%` 触及率。
6. 平均收盘收益。
7. 平均最大回撤。

### 7.3 样本列表

支持筛选：

1. 日期范围。
2. 候选分层。
3. 题材。
4. 是否生成买入计划。
5. 是否确认买入。
6. outcome 状态。

列表展示：

1. 日期、排名、代码、名称。
2. 候选分层。
3. 题材。
4. 参考价。
5. 未来 1/3/5/10/20 日表现。
6. 是否买入、是否卖出、真实盈亏。

## 8. 数据流

### 8.1 每日流程

1. 盘前/盘中决策流写入 `strategy_snapshots`。
2. 用户在 Web 中生成买入计划，写入 `buy_plans`。
3. 用户确认买入，写入 `positions` 和 `trades`。
4. P4 同步任务把 `strategy_snapshots` 转成 `strategy_memory_items`。
5. P4 刷新任务关联计划、持仓、卖出结果。
6. 每天收盘后或次日，P4 补齐已到期样本 outcome。
7. P4 重建聚合指标，页面展示。

### 8.2 不同数据状态处理

1. 未来日期未到：`pending`。
2. 历史行情缺失：`missing_data`。
3. 计算异常：`failed`，记录错误信息。
4. 成功计算：`success`。

页面必须显示数据状态，不能把未补齐样本算进成功胜率。

## 9. 验收标准

P4 完成后必须满足：

1. 能从已有 `strategy_snapshots` 生成策略记忆样本。
2. 同一 `snapshot_id` 重复同步不会生成重复样本。
3. 能关联 `buy_plans`、`positions`、`trades` 的真实状态。
4. 能计算未来 1/3/5/10/20 个交易日表现。
5. 数据不足时标记 `pending` 或 `missing_data`，不伪造结果。
6. 能重建最近一周、一个月、一年统计指标。
7. Web 页面能展示总体胜率、分层胜率、样本列表。
8. 不改变 P2/P3 已验收功能。
9. 不自动下单。
10. 新增测试覆盖服务、API 和关键页面状态。

## 10. 风险与控制

### 10.1 样本数量太少导致胜率误导

控制：

1. 样本数小于 20 时页面显示“样本不足，仅供观察”。
2. 排名/题材等细分维度样本数不足时不做强结论。

### 10.2 未来数据泄漏

控制：

1. outcome 只用于复盘统计页面。
2. 盘前/盘中预测流程不得读取 `strategy_memory_outcomes` 做当天决策。
3. API 名称和页面文案明确“复盘统计”。

### 10.3 历史行情缺失

控制：

1. 标记 `missing_data`。
2. 页面展示缺口数量。
3. 允许用户手动触发历史数据同步后重算。

### 10.4 把推荐胜率误当真实交易胜率

控制：

1. 页面分开显示“系统推荐表现”和“真实交易表现”。
2. 推荐表现按参考价和未来行情统计。
3. 真实交易表现只按用户确认买入和卖出记录统计。

## 11. 后续扩展

P4 完成后，后续可以进入：

1. P5：历史重放回测引擎。
2. P6：资金曲线和仓位管理复盘。
3. P7：策略参数版本化和 A/B 对比。

这些都必须另写中文设计文档后再实现。

