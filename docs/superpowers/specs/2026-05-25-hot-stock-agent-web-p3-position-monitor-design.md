# Hot Stock Agent Web P3 持仓盯盘闭环设计

## 1. 设计结论

P3 不重做 P2 的盘前决策页面，也不改变候选池、评分权重、Top3/备选4-10/观察11-20 的交易边界。P3 只补齐一个闭环：

用户根据 P2 页面生成买入计划，并在线下手动买入成功后，在 Web 页面确认买入；系统把买入记录转成持仓，生成该持仓的离场纪律，随后用实时行情盯盘，触发止损、止盈、移动止盈、行情失联等提醒；用户仍然手动卖出，系统只记录和提醒，不自动下单。

## 2. 目标与非目标

### 2.1 目标

1. 确认买入后，系统自动为持仓创建 `exit_strategies` 离场策略记录。
2. 持仓盯盘使用实时行情接口，刷新当前价、浮盈浮亏和风险状态。
3. 触发风险或离场条件时写入 `alerts`，并在 Web 页面明显展示。
4. 支持用户在页面手动调整单个持仓的止损、止盈、移动止盈参数。
5. 支持用户在页面记录手动卖出结果，形成买入、持仓、卖出、收益的完整链路。
6. 所有状态写入数据库，不再依赖 Markdown 作为业务状态存储。

### 2.2 非目标

1. 不自动下单，不接券商交易 API。
2. 不改候选池策略、评分权重、预测逻辑。
3. 不做历史重放回测。回测属于后续 P4。
4. 不在实时行情失败时使用本地历史行情伪装实时价格。
5. 不把自然语言策略强行解析成交易指令。没有结构化字段时，只作为展示和人工纪律参考。

## 3. 用户流程

1. 用户运行盘前或盘中决策流。
2. Web 页面展示核心 Top3、备选4-10、观察11-20。
3. 用户为核心候选直接克隆买入计划，或为备选候选填写升级理由后克隆买入计划。
4. 用户在线下真实交易软件完成买入。
5. 用户回到 Web 页面点击“确认买入”，填写成交价、数量、成交时间。
6. 后端写入：
   - `trades` 买入成交记录
   - `positions` 开仓持仓记录
   - `exit_strategies` 持仓离场策略记录
7. 盯盘服务定时或手动运行一次：
   - 拉取实时行情
   - 更新持仓当前价和浮盈浮亏
   - 评估止损、止盈、移动止盈和行情失联
   - 写入 `alerts`
8. 页面展示持仓、离场纪律、最新提醒、未读提醒数。
9. 用户手动卖出后，在页面记录卖出成交。
10. 系统更新持仓数量、状态和已实现收益。

## 4. 现有基础

当前系统已经具备以下基础，P3 应复用，不另起炉灶：

1. `buy_plans`：买入计划，已记录来源快照、候选分层、参考价等字段。
2. `trades`：交易记录，已支持买入和卖出。
3. `positions`：持仓记录，已包含来源快照、候选分层、复权因子、当前价、已实现收益等字段。
4. `exit_strategies`：离场策略表，已包含止损、目标止盈、移动止盈触发、回撤阈值、最高价、最高收益等字段。
5. `alerts`：提醒表，已支持严重级别、数据状态、已读状态。
6. `PositionMonitorService`：已有持仓盯盘服务，但当前规则偏硬编码，需要升级为基于 `exit_strategies` 的规则引擎。
7. Web API 已有：
   - `POST /api/v1/trading/confirm_buy`
   - `POST /api/v1/trading/confirm_sell`
   - `GET /api/v1/trading/positions`
   - `GET /api/v1/trading/alerts`
   - `POST /api/v1/trading/alerts/mark-read`

## 5. 数据设计

### 5.1 P3 MVP 优先不新增表

P3 MVP 使用现有 SQLite 表完成闭环。只有在测试证明字段不足时，才允许做最小 Schema 迁移。

核心表关系：

```text
buy_plans 1 -> 1 positions.source_snapshot_id/source_plan
positions 1 -> N trades
positions 1 -> 1 exit_strategies
positions 1 -> N alerts
```

### 5.2 exit_strategies 使用规则

`exit_strategies` 是 P3 的核心策略状态表。

字段使用约定：

| 字段 | 用途 |
| --- | --- |
| `position_id` | 关联持仓，必须唯一 |
| `stop_loss_pct` | 固定止损百分比，默认沿用数据库默认值 |
| `target_profit_pct` | 目标止盈百分比，默认沿用数据库默认值 |
| `trailing_trigger_pct` | 移动止盈启动阈值 |
| `trailing_drawdown_pct` | 从最高收益回撤多少触发移动止盈提醒 |
| `is_trailing_active` | 是否已进入移动止盈观察 |
| `highest_price_since_open` | 开仓后最高价 |
| `highest_profit_pct` | 开仓后最高收益百分比 |
| `trigger_status` | 当前策略状态，例如 `normal`、`take_profit`、`trailing_watch`、`exit_warning` |
| `hard_exit_conditions` | 人工纪律文本，只展示，不自动解析为交易指令 |

### 5.3 策略默认值来源

确认买入时创建 `exit_strategies`，默认值按以下顺序取：

1. 如果买入计划已有结构化止损、止盈字段，则使用结构化字段。
2. 如果买入计划只有自然语言策略，例如“跌破五日线离场”，不自动解析成数值，只写入 `hard_exit_conditions` 展示。
3. 如果没有可用字段，使用数据库默认值：
   - 固定止损：`-5%`
   - 目标止盈：`10%`
   - 移动止盈启动：`5%`
   - 移动止盈回撤：`1.5%`

说明：这些默认值只用于持仓风险提醒，不改变盘前候选池和评分规则。

## 6. 后端服务设计

### 6.1 新增 ExitStrategyService

建议新增：

```text
hot_stock_agent/services/exit_strategy_service.py
```

职责：

1. `ensure_exit_strategy_for_position(position_id, defaults=None)`  
   持仓创建后确保策略存在。重复调用必须幂等。
2. `get_strategy_by_position(position_id)`  
   查询持仓策略。
3. `update_strategy(position_id, payload)`  
   更新用户手动调整的止损、止盈、移动止盈字段。
4. `update_strategy_runtime_state(position_id, state)`  
   更新最高价、最高收益、移动止盈状态等运行态字段。

### 6.2 新增 ExitSignalEngine

建议新增：

```text
hot_stock_agent/services/exit_signal_engine.py
```

职责：把持仓、策略和实时价格转换为提醒信号。该模块必须是纯逻辑，便于单元测试。

输入：

```text
position
exit_strategy
current_price
now
```

输出：

```text
signals: list[dict]
runtime_updates: dict
```

信号类型建议：

| signal_type | 触发条件 | 严重级别 |
| --- | --- | --- |
| `stop_loss` | 收益率小于等于 `stop_loss_pct` | `critical` |
| `risk_drawdown_3` | 收益率小于等于 `-3%` | `warning` |
| `risk_drawdown_4` | 收益率小于等于 `-4%` | `high` |
| `risk_drawdown_5` | 收益率小于等于 `-5%` | `critical` |
| `take_profit` | 收益率大于等于 `target_profit_pct` | `info` |
| `trailing_activated` | 收益率首次大于等于 `trailing_trigger_pct` | `info` |
| `trailing_exit_warning` | 移动止盈激活后，从最高收益回撤超过 `trailing_drawdown_pct` | `high` |
| `connection_lost` | 实时行情获取失败 | `warning` |

注意：`risk_drawdown_3/4/5` 是安全护栏，`stop_loss` 是用户策略规则。两者可能同时触发，需要由告警去重逻辑避免刷屏。

### 6.3 改造 PositionMonitorService

`PositionMonitorService` 保留现有职责，但规则来源改为：

1. 查询打开中的持仓。
2. 拉取实时行情。
3. 行情失败时，只写入 `connection_lost` 提醒，不更新当前价，不读取本地历史行情伪装实时结果。
4. 查询或补齐 `exit_strategies`。
5. 调用 `ExitSignalEngine`。
6. 更新 `positions.current_price`、`positions.current_value`、`positions.unrealized_pnl`。
7. 更新 `exit_strategies` 运行态字段。
8. 写入 `alerts`，沿用现有 5 分钟去重节流。

## 7. API 设计

### 7.1 新增持仓仪表盘接口

```http
GET /api/v1/trading/position-dashboard?status=open
```

返回建议：

```json
{
  "data_status": "realtime",
  "generated_at": "2026-05-25T10:30:00+08:00",
  "positions": [
    {
      "position": {
        "position_id": "pos_xxx",
        "symbol": "600000.SH",
        "name": "示例股票",
        "quantity": 1000,
        "avg_cost": 10.0,
        "current_price": 10.5,
        "unrealized_pnl_pct": 5.0,
        "status": "open"
      },
      "source": {
        "plan_id": "plan_xxx",
        "source_snapshot_id": "snap_xxx",
        "candidate_bucket": "core_1_3",
        "upgrade_reason": null
      },
      "exit_strategy": {
        "stop_loss_pct": -5.0,
        "target_profit_pct": 10.0,
        "trailing_trigger_pct": 5.0,
        "trailing_drawdown_pct": 1.5,
        "is_trailing_active": true,
        "highest_profit_pct": 6.2,
        "trigger_status": "trailing_watch",
        "hard_exit_conditions": "跌破五日线谨慎离场"
      },
      "latest_alert": {
        "alert_type": "trailing_activated",
        "severity": "info",
        "message": "已进入移动止盈观察",
        "created_at": "2026-05-25T10:25:00+08:00"
      },
      "unread_alert_count": 1
    }
  ]
}
```

### 7.2 新增修改离场策略接口

```http
POST /api/v1/trading/positions/{position_id}/exit-strategy
```

允许更新字段：

```json
{
  "stop_loss_pct": -4.5,
  "target_profit_pct": 8.0,
  "trailing_trigger_pct": 4.0,
  "trailing_drawdown_pct": 1.2,
  "hard_exit_conditions": "跌破五日线或板块退潮时减仓"
}
```

校验规则：

1. `position_id` 必须存在且未关闭。
2. `stop_loss_pct` 必须小于 0。
3. `target_profit_pct` 必须大于 0。
4. `trailing_trigger_pct` 必须大于 0。
5. `trailing_drawdown_pct` 必须大于 0。
6. 不允许通过该接口修改买入计划、候选池、评分结果。

### 7.3 新增手动运行盯盘接口

```http
POST /api/v1/trading/monitor/run-once
```

用途：

1. 页面手动点击“刷新盯盘”。
2. 测试环境验证盯盘逻辑。
3. Windows 定时任务或本地调度器轻量触发。

返回建议：

```json
{
  "success": true,
  "data_status": "realtime",
  "positions_checked": 3,
  "quotes_received": 3,
  "alerts_created": 1,
  "errors": []
}
```

如果实时行情失败：

```json
{
  "success": false,
  "data_status": "degraded",
  "positions_checked": 3,
  "quotes_received": 0,
  "alerts_created": 1,
  "errors": ["实时行情接口失败，未使用本地历史行情替代"]
}
```

## 8. 前端页面设计

P3 前端应围绕“持仓盯盘”和“离场纪律”展开，不再做新的营销式页面。

### 8.1 持仓盯盘区

展示内容：

1. 打开中持仓数量。
2. 总浮盈浮亏。
3. 最新盯盘时间。
4. 实时数据状态：正常、降级、失败。
5. 手动刷新盯盘按钮。

### 8.2 持仓卡片或表格

每个持仓展示：

1. 股票代码、名称。
2. 持仓数量、可卖数量。
3. 成本价、当前价。
4. 浮盈浮亏金额和百分比。
5. 来源：核心 Top3、备选4-10升级、观察池禁止交易。
6. 买入计划来源和升级理由。
7. 最新提醒。

### 8.3 离场纪律区

每个持仓展示：

1. 固定止损百分比。
2. 目标止盈百分比。
3. 移动止盈启动阈值。
4. 移动止盈回撤阈值。
5. 当前是否已进入移动止盈观察。
6. 开仓后最高收益。
7. 人工纪律文本。
8. 编辑策略按钮。

### 8.4 提醒区

展示：

1. 未读提醒数。
2. 严重级别。
3. 提醒类型。
4. 提醒时间。
5. 数据状态。
6. 一键标记已读。

### 8.5 卖出记录

用户点击“记录卖出”后填写：

1. 卖出价格。
2. 卖出数量。
3. 卖出时间。
4. 手续费，可选。
5. 备注，可选。

提交后只记录事实，不生成自动交易。

## 9. 验收标准

P3 完成后必须满足：

1. 从买入计划确认买入后，数据库一定存在对应 `positions` 和 `exit_strategies`。
2. 盯盘服务基于实时行情更新持仓价格和浮盈浮亏。
3. 实时行情失败时，只进入降级状态并提醒，不读取本地历史行情替代。
4. 固定止损、目标止盈、移动止盈都能用单元测试覆盖。
5. Web 页面能看到持仓、离场纪律、最新提醒和未读提醒数。
6. 用户可以编辑单个持仓的离场策略。
7. 用户可以记录手动卖出，卖出后持仓状态和已实现收益正确。
8. 现有 P2 盘前决策、买入计划、备选升级、观察池禁买逻辑不回退。
9. 全部新增数据写数据库，不使用 Markdown 作为业务状态存储。
10. 系统仍然只做分析、提醒和风控，不自动下单。

## 10. 风险与控制

### 10.1 实时行情不可用

风险：行情接口失败时，页面可能显示旧价格。

控制：

1. API 返回 `data_status = degraded`。
2. 页面显示明显警告。
3. 不更新 `positions.current_price`。
4. 写入 `connection_lost` 提醒。

### 10.2 告警刷屏

风险：每次刷新都重复写入同类告警。

控制：

1. 复用现有 5 分钟去重节流。
2. 同一持仓、同一告警类型在冷却期内不重复写。

### 10.3 自然语言策略误解析

风险：把“跌破五日线谨慎”误解析成自动卖出规则。

控制：

1. P3 不自动解析自然语言策略。
2. 自然语言只进入 `hard_exit_conditions` 展示。
3. 真实触发只依赖结构化数值字段和实时价格。

### 10.4 复权口径不一致

风险：除权除息后误判止损。

控制：

1. 保留并使用 `positions.adj_factor_at_open`。
2. 如果当前复权因子不可用，不进行复权修正推断。
3. 页面提示“复权因子缺失，风险判断按原始成本口径”。

## 11. 与后续阶段关系

P3 完成后，系统形成“预测 -> 买入计划 -> 用户确认买入 -> 持仓盯盘 -> 离场提醒 -> 用户记录卖出”的最小闭环。

后续 P4 才进入：

1. 策略记忆统计。
2. 最近一周、一个月、一年胜率统计。
3. 历史重放回测。
4. 更完整的资金曲线和交易复盘。

