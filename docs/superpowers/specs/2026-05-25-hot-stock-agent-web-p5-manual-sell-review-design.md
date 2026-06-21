# Hot Stock Agent Web P5 手动卖出记录与真实交易复盘闭环设计

## 1. 背景

P3 已完成“确认买入 → 持仓 → 盯盘 → 离场提醒”的闭环，P4 已完成“策略推荐样本 → 未来 1/3/5/10/20 日表现 → 策略记忆统计”的闭环。

现在系统还缺最后一段真实交易闭环：用户实际卖出以后，需要把卖出价格、卖出时间、卖出数量、卖出原因、纪律执行情况和真实盈亏写回数据库，并让策略记忆能区分“系统推荐表现”和“用户真实交易表现”。

当前代码里已经存在一个基础卖出接口和前端弹窗：

- `POST /api/v1/trading/positions/{position_id}/sell`
- 持仓页“卖出平仓”按钮
- `trades` 表已有 `side='sell'` 记录能力
- `positions` 表已有 `closed_at`、`realized_pnl` 字段

但这只是雏形，还不足以验收为真实交易复盘闭环。P5 要做的是在此基础上加固，而不是重做整套交易系统。

## 2. 目标

P5 要实现：

1. 用户在 Web 持仓页手动录入真实卖出成交。
2. 系统校验卖出价格、数量、时间和持仓状态，防止重复卖出、超量卖出和非法卖出。
3. 系统记录卖出原因和纪律归因，例如止损执行、止盈执行、移动止盈、手动换仓、误操作修正。
4. 系统计算真实交易结果：本次盈亏、累计已实现盈亏、收益率、持仓天数、是否完整平仓。
5. 系统把真实交易结果回填到策略记忆，使 P4 能统计“真实交易样本表现”。
6. Web 页面能展示已关闭持仓和真实交易复盘数据。

## 3. 非目标

P5 不做：

- 不接券商。
- 不自动下单。
- 不自动卖出。
- 不做分钟线历史撮合。
- 不改盘前候选池策略、评分权重、买入规则、卖出规则。
- 不把真实交易统计用于当天盘前/盘中预测。
- 不用本地历史文件伪装实时行情。

P5 只记录用户已经完成的真实卖出，并做复盘统计。

## 4. 用户流程

### 4.1 完整平仓

1. 用户在持仓盯盘页看到一个 open 持仓。
2. 用户点击“记录卖出”。
3. 页面弹出卖出表单，默认带出：
   - 股票名称和代码
   - 当前可用数量
   - 当前价或成本价作为默认卖出价
   - 当前时间作为默认卖出时间
4. 用户填写：
   - 实际卖出价
   - 卖出数量
   - 实际卖出时间
   - 卖出原因
   - 纪律标签
   - 备注
5. 系统写入 sell trade。
6. 系统更新 position：
   - 数量归零时 status 改为 closed
   - 写入 closed_at
   - 累加 realized_pnl
   - 写入真实收益率、持仓天数、闭仓原因摘要
7. 系统刷新策略记忆链接，使该 snapshot 的 `has_closed_trade=1`。
8. 页面刷新持仓仪表盘和真实交易复盘区。

### 4.2 部分卖出

P5 支持部分卖出，但页面必须清楚显示：

- 当前仍有剩余持仓。
- `positions.status` 仍为 `open`。
- `positions.quantity` 和 `positions.available_quantity` 扣减。
- `realized_pnl` 只累计已卖出部分。
- 策略记忆中的 `has_closed_trade` 仍为 0，直到该 position 完全 closed。

### 4.3 关闭持仓后

持仓关闭后：

- 不允许再编辑离场策略。
- 不允许再次卖出。
- 盯盘服务不再监控该持仓。
- 已关闭持仓仍可在“交易复盘”视图中查看。

## 5. 数据设计

### 5.1 复用现有表

P5 继续使用现有 SQLite 表：

- `positions`
- `trades`
- `exit_strategies`
- `alerts`
- `strategy_memory_items`
- `strategy_memory_metrics`

不新建独立成交数据库，也不恢复 JSON 账本作为主数据源。

### 5.2 `trades` 表补列

当前 `trades` 表已有：

- `trade_id`
- `position_id`
- `plan_id`
- `code`
- `name`
- `side`
- `price`
- `quantity`
- `trade_time`
- `amount`
- `fee`
- `tax`
- `notes`

P5 需要补充：

- `realized_pnl REAL`
- `return_pct REAL`
- `reason TEXT`
- `discipline_tag TEXT`
- `source_alert_id TEXT`
- `is_t1_compliant INTEGER`
- `holding_days INTEGER`
- `updated_at TIMESTAMP`

说明：

- `reason` 是用户可读原因，例如“达到止盈目标”“跌破纪律线”“主线切换”“手动换仓”。
- `discipline_tag` 是可统计枚举，例如 `take_profit`、`stop_loss`、`trailing_exit`、`manual_switch`、`manual_other`。
- `source_alert_id` 可为空，用于把卖出和 P3 离场提醒关联起来。
- `return_pct` 是本次卖出相对成本价的收益率。
- `holding_days` 以自然日计算即可，后续如果要按交易日计算必须另有设计。

### 5.3 `positions` 表补列

P5 需要在 `positions` 表补充真实闭仓摘要字段：

- `closed_reason TEXT`
- `closed_trade_id TEXT`
- `realized_return_pct REAL`
- `holding_days INTEGER`
- `discipline_summary TEXT`
- `last_sell_price REAL`

说明：

- `closed_trade_id` 指向最后一次使 position 关闭的 sell trade。
- `discipline_summary` 保存 JSON 字符串，例如：

```json
{
  "tag": "stop_loss",
  "label": "纪律止损",
  "followed_alert": true,
  "source_alert_id": "alt_xxx"
}
```

### 5.4 策略记忆回填

P5 不需要新建策略记忆表。关闭持仓后调用：

```python
StrategyMemoryService.refresh_trade_links()
```

使 `strategy_memory_items` 更新：

- `has_buy_plan`
- `has_confirmed_buy`
- `has_closed_trade`
- `source_plan_id`
- `source_position_id`

P5 还需要让 `StrategyMetricsService` 增加真实交易统计区，建议返回：

```json
{
  "real_trade_summary": {
    "closed_count": 12,
    "win_count": 7,
    "loss_count": 5,
    "win_rate": 0.5833,
    "avg_return_pct": 2.4,
    "avg_holding_days": 3.1,
    "cumulative_realized_pnl": 3200.0
  },
  "real_trade_groups": [
    {
      "group_type": "discipline_tag",
      "group_value": "stop_loss",
      "closed_count": 3,
      "win_rate": 0.0,
      "avg_return_pct": -4.8
    }
  ]
}
```

这里的真实交易统计只来自 `positions.status='closed'` 和 `trades.side='sell'`，不能混入推荐后未来表现。

## 6. 服务设计

### 6.1 `TradeCloseService`

新增服务：

```text
hot_stock_agent/services/trade_close_service.py
```

职责：

- 校验持仓是否存在。
- 校验持仓是否 open。
- 校验卖出数量为正数且不超过 `available_quantity`。
- 校验卖出价格为正数。
- 写入 sell trade。
- 更新 position 数量、状态、已实现盈亏和闭仓摘要。
- 关闭时刷新策略记忆链接。
- 返回前端所需的结果摘要。

### 6.2 `TradeReviewService`

新增服务：

```text
hot_stock_agent/services/trade_review_service.py
```

职责：

- 查询已关闭持仓。
- 查询 position 对应的 buy/sell trades。
- 汇总真实交易复盘统计。
- 输出 Web 复盘视图需要的数据。

### 6.3 `StrategyMetricsService` 扩展

P5 可以扩展现有：

```text
hot_stock_agent/services/strategy_metrics_service.py
```

新增真实交易统计查询，但不要把真实交易收益混进已有推荐表现字段。

已有字段继续表示“系统推荐后的未来行情表现”。新增字段表示“用户真实交易表现”。

## 7. API 设计

### 7.1 增强卖出接口

沿用现有接口：

```http
POST /api/v1/trading/positions/{position_id}/sell
```

请求体：

```json
{
  "price": 10.88,
  "quantity": 1000,
  "trade_time": "2026-05-25 14:31:00",
  "reason": "跌破纪律止损线",
  "discipline_tag": "stop_loss",
  "source_alert_id": "alt_xxx",
  "notes": "尾盘未能收回均线，按计划离场"
}
```

响应：

```json
{
  "status": "success",
  "trade_id": "tr_sell_xxx",
  "position_id": "pos_xxx",
  "position_status": "closed",
  "remaining_quantity": 0,
  "realized_pnl": -500.0,
  "realized_return_pct": -4.39,
  "holding_days": 2,
  "message": "卖出记录已保存，持仓已关闭。"
}
```

### 7.2 真实交易复盘接口

新增：

```http
GET /api/v1/trading/trade-review?window=1m
```

返回：

```json
{
  "window": "1m",
  "summary": {
    "closed_count": 10,
    "win_count": 6,
    "loss_count": 4,
    "win_rate": 0.6,
    "avg_return_pct": 1.8,
    "avg_holding_days": 2.7,
    "cumulative_realized_pnl": 1800.0
  },
  "closed_positions": []
}
```

### 7.3 策略记忆仪表盘扩展

保留：

```http
GET /api/v1/strategy-memory/dashboard?window=1m&horizon=5
```

在返回体新增：

- `real_trade_summary`
- `real_trade_groups`

## 8. 前端设计

### 8.1 持仓盯盘页

当前已有卖出弹窗。P5 要补齐：

- 卖出原因输入框。
- 纪律标签下拉框。
- 关联提醒选择，可先只支持填入最新未读提醒或留空。
- 费用和印花税输入，默认 0。
- 卖出前预估收益提示。
- 完整平仓和部分卖出提示。

### 8.2 交易复盘区

在持仓盯盘 Tab 或新增二级区域展示：

- 已关闭持仓列表。
- 每笔真实交易收益率。
- 持仓天数。
- 卖出原因。
- 是否按纪律执行。
- 来源策略快照和候选层级。

### 8.3 策略记忆统计页

在 P4 策略记忆统计页增加“真实交易表现”区块：

- 真实交易胜率。
- 平均真实收益率。
- 平均持仓天数。
- 累计已实现盈亏。
- 按纪律标签分组。

页面文案必须区分：

- 系统推荐后未来行情表现
- 用户真实交易表现

不能让用户误以为 P4 的未来行情表现就是自己的真实收益。

## 9. 校验规则

卖出接口必须校验：

- `price > 0`
- `quantity > 0`
- `quantity <= available_quantity`
- `position.status == 'open'`
- `trade_time` 格式可解析
- `discipline_tag` 属于允许枚举
- 已 closed 持仓不能再次卖出

允许的 `discipline_tag`：

- `take_profit`
- `stop_loss`
- `trailing_exit`
- `manual_switch`
- `manual_reduce`
- `manual_other`

## 10. 成功标准

P5 验收必须满足：

1. 手动卖出接口能完整平仓。
2. 手动卖出接口能部分卖出。
3. 超量卖出返回 400。
4. 已关闭持仓再次卖出返回 400。
5. 卖出后 `trades` 写入 sell 记录。
6. 卖出后 `positions` 更新数量、状态、真实盈亏和闭仓摘要。
7. 完整平仓后 `strategy_memory_items.has_closed_trade=1`。
8. 真实交易复盘接口只统计已关闭真实交易。
9. 策略记忆仪表盘能同时展示“推荐表现”和“真实交易表现”，两者口径明确分离。
10. 前端 lint/build 通过。
11. P2/P3/P4 相关测试仍然通过。
12. 浏览器验收能完成一次手动卖出流程，console 无 error/warn。

## 11. 风险和约束

### 11.1 已有卖出接口使用时间戳生成 trade_id

当前卖出接口使用 `tr_sell_{int(time.time())}`，并发或重复点击时可能冲突。P5 必须改为 UUID 短 ID。

### 11.2 部分卖出和完整平仓口径不同

部分卖出只记录真实成交，不应让策略记忆进入 `has_closed_trade=1`。只有 position 完全 closed 后才算完整真实交易样本。

### 11.3 手动录入不能替代实时行情

用户录入的是成交事实，不是实时行情源。P5 不允许用录入价格反推或伪装盘中行情。

### 11.4 费用税费默认 0

MVP 可以默认费用和税费为 0，但字段必须保留。后续可以增加费率自动计算。

## 12. 交付形态

P5 完成后需要新增完成报告：

```text
hot_stock_agent/docs/superpowers/reports/2026-05-25-P5-manual-sell-review-completion.md
```

报告必须写清：

- 修改文件清单。
- 数据库字段变化。
- API 变化。
- 测试命令和结果。
- 浏览器验收结果。
- 明确声明：系统不自动下单、不自动卖出，只记录用户已完成交易。
