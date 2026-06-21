# P6 每日交易驾驶舱 Codex 验收报告

**日期**: 2026-05-26  
**阶段**: Web P6  
**结论**: 验收通过  
**审查方**: Codex  
**实现方**: Claude Code  

---

## 1. 验收范围

P6 的目标是把 P1-P5 已有能力聚合到“今日工作台”，形成每日交易驾驶舱。

本次验收覆盖：

- 今日状态条。
- 盘前推荐总览。
- 买入计划执行。
- 持仓风险与提醒。
- 今日卖出与真实盈亏。
- 策略记忆。
- 今日纪律与下一步动作。
- 手动运行盘前筛选入口。
- P1-P5 关键回归。

P6 只做聚合展示和人工入口，不自动买入、不自动卖出、不自动下单。

---

## 2. 本轮审查结论

P6 第一轮审查发现 2 个 must-fix，均已修复并复验通过。

### 2.1 今日卖出口径修复

第一轮问题：

- `_build_sells()` 使用 `positions WHERE status='closed' AND closed_at=今日` 统计今日卖出。
- 这会漏掉“今日部分卖出但持仓仍 open”的交易。
- 也可能在“历史部分卖出、今日清仓”场景下，把历史累计盈亏误当成今日盈亏。

修复结果：

- `_build_sells()` 改为从 `trades WHERE side='sell' AND trade_time=目标交易日` 统计今日卖出。
- `realized_pnl_today`、`t1_violation_count`、`items` 均来自今日 sell trades。
- `closed_today_count` 继续从 `positions WHERE status='closed' AND closed_at=目标交易日` 统计清仓数。

复验证据：

临时库插入一笔 open 持仓的今日部分卖出后，P6 返回：

```python
{
  "closed_today_count": 0,
  "realized_pnl_today": 50.0,
  "t1_violation_count": 1,
  "items": [
    {
      "trade_id": "tr_partial_sell",
      "position_status": "open",
      "realized_pnl": 50.0,
      "is_t1_compliant": 0
    }
  ],
  "data_status": "success"
}
```

判断：今日部分卖出已能进入驾驶舱统计。

### 2.2 运行盘前筛选入口恢复

第一轮问题：

- P6 将今日工作台替换为驾驶舱后，移除了原“运行盘前筛选”入口。
- 盘前决策页仍提示“请先在工作台运行盘前筛选”，但工作台没有对应按钮。

修复结果：

- 今日工作台顶部恢复“运行盘前筛选”按钮。
- 恢复中断按钮。
- 恢复任务进度条和日志展开。
- 任务完成后自动刷新 `daily-dashboard`。
- 普通“刷新”按钮只刷新驾驶舱，不触发盘前流程。

浏览器复验证据：

- 今日工作台可见“运行盘前筛选”或“盘前计算中”按钮状态。
- 可见“中断”按钮。
- 可见“刷新”按钮。
- 页面可展示任务进度和日志。
- 浏览器 console 无 error/warn。

---

## 3. 验证命令

### 3.1 P6 服务与 API

```powershell
$env:PYTHONPATH='D:\claude_project'; pytest hot_stock_agent/tests/test_daily_dashboard_service.py hot_stock_agent/tests/test_web_p6_daily_dashboard_api.py -q
```

结果：

```text
4 passed in 4.00s
```

### 3.2 P2-P5 关键回归

```powershell
$env:PYTHONPATH='D:\claude_project'; pytest hot_stock_agent/tests/test_web_p3_position_dashboard.py hot_stock_agent/tests/test_trade_review_service.py hot_stock_agent/tests/test_web_p5_manual_sell_api.py hot_stock_agent/tests/test_strategy_metrics_real_trade.py -q
```

结果：

```text
13 passed in 6.84s
```

### 3.3 P5 交易关闭服务

```powershell
$env:PYTHONPATH='D:\claude_project'; pytest hot_stock_agent/tests/test_trade_close_service.py -q
```

结果：

```text
6 passed in 1.00s
```

### 3.4 前端 lint

```powershell
cd hot_stock_agent/web/frontend
npm run lint
```

结果：

```text
eslint .
```

未发现 lint error。

### 3.5 前端 build

```powershell
cd hot_stock_agent/web/frontend
npm run build
```

结果：

```text
✓ built in 193ms
```

---

## 4. 运行态 API 验收

本机请求：

```powershell
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/v1/daily-dashboard'
```

结果：

- HTTP 200。
- 返回 `trade_date = 20260526`。
- 返回 `data_status = success`。
- 返回 7 个业务区块：
  - `status_bar`
  - `premarket`
  - `plans`
  - `positions`
  - `sells`
  - `strategy_memory`
  - `discipline`
  - `next_actions`
- `sells.items` 来自今日卖出成交。
- `strategy_memory.real_trade_summary` 可用。

---

## 5. 真实浏览器验收

访问：

```text
http://127.0.0.1:5174/
```

验收结果：

- 今日工作台可见。
- “运行盘前筛选”或“盘前计算中”按钮可见。
- “中断”按钮可见。
- “刷新”按钮可见。
- 今日状态条可见。
- 盘前推荐可见。
- 买入计划可见。
- 持仓风险可见。
- 今日卖出可见。
- 策略记忆可见。
- 纪律与下一步可见。
- 页面无“每日驾驶舱加载失败”。
- 浏览器 console 无 error/warn。

验收时页面已有盘前任务正在运行，工作台能显示进度和日志，说明 P6 恢复后的任务状态 UI 能接住正在运行的盘前任务。

---

## 6. 不变边界

P6 验收确认以下边界未被破坏：

- 不自动下单。
- 不自动买入。
- 不自动卖出。
- 不接券商接口。
- 不修改候选池策略。
- 不修改评分权重。
- 不修改买卖规则。
- 不用本地历史文件伪装实时行情。
- `DailyDashboardService` 只读聚合，不写交易数据。

---

## 7. 非阻塞后续建议

以下不是 P6 验收阻塞项，可放到后续阶段：

1. “下一步动作”卡片可以做成可点击跳转到对应 Tab。
2. 今日工作台可以增加盘后复盘入口，进入 P7。
3. 可以把 P6 浏览器验收固化为自动化脚本，减少后续人工验收成本。

---

## 8. 最终结论

P6 每日交易驾驶舱验收通过。

下一阶段建议进入 Web P7：盘后复盘助手 / 每日收盘闭环。
