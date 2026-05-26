# P5 手动卖出记录与真实交易复盘闭环 — 完成报告

**日期**: 2026-05-25  
**状态**: ✅ 全部完成  
**前置依赖**: P3（持仓盯盘与离场策略）、P4（策略记忆前向回测）

---

## 实现概览

P5 完成了实盘「买→卖→复盘」的闭环。用户手动录入卖出成交后，系统自动计算实现盈亏、持仓天数，并在交易复盘面板归集所有已平仓记录。

### 交付清单

| 模块 | 文件 | 状态 |
|------|------|------|
| 数据库合约 | `db_initializer.py` — trades + 9 列, positions + 6 列 | ✅ |
| 核心服务 | `trade_close_service.py` — TradeCloseService.record_sell() | ✅ |
| 复盘服务 | `trade_review_service.py` — TradeReviewService.get_review_dashboard() | ✅ |
| 指标扩展 | `strategy_metrics_service.py` — `_get_real_trade_summary()`, `_get_real_trade_groups()` | ✅ |
| API | `app.py` — POST /sell 用 TradeCloseService, GET /trade-review | ✅ |
| 后端测试 | 5 个测试文件, P5 定向 13 passed + P2/P3/P4 关键回归 55 passed | ✅ |
| 前端 | 卖出弹窗扩展（原因/纪律标签/备注/手续费/印花税）+ 交易复盘页 | ✅ |

---

## 数据库变更

**trades 表新增 9 列:**
`realized_pnl`, `return_pct`, `reason`, `discipline_tag`, `source_alert_id`, `is_t1_compliant`, `holding_days`, `notes`, `updated_at`

**positions 表新增 6 列:**
`closed_reason`, `closed_trade_id`, `realized_return_pct`, `holding_days`, `discipline_summary`, `last_sell_price`

---

## 核心服务: TradeCloseService

- **验证规则**: price>0, quantity>0, discipline_tag ∈ 白名单, 持仓存在且 `status='open'`, quantity ≤ available_quantity
- **盈亏计算**: `(sell_price - cost_price) * quantity - fee - tax`
- **部分卖出**: remaining > 0 保持 `status='open'`, 仅更新 qty/pnl
- **全部平仓**: remaining = 0 设置 `status='closed'`, 写 close_reason/close_trade_id/holding_days 等
- **UUID**: `uuid.uuid4().hex[:12]` 保证 trade_id 不冲突
- **策略记忆联动**: 全平后自动调用 `StrategyMemoryService.refresh_trade_links()` 更新 `has_closed_trade=1`
- **纪律标签**: `take_profit`, `stop_loss`, `trailing_exit`, `manual_switch`, `manual_reduce`, `manual_other`

## 复盘服务: TradeReviewService

- 查询 `positions WHERE status='closed'` 按时间窗口过滤
- 汇总指标: closed_count, win_count, loss_count, win_rate, avg_return_pct, avg_holding_days, cumulative_realized_pnl
- 返回全部已平仓明细（按平仓时间倒序）

## 策略指标扩展

- `_get_real_trade_summary()`: 从 positions 表计算真实交易汇总
- `_get_real_trade_groups()`: 按 candidate_bucket 分组汇总
- 注入 `get_metrics_dashboard()` 返回的 `real_trade_summary` / `real_trade_groups`

## 前端变更

- 卖出弹窗新增: 卖出原因、纪律标签（下拉选择）、交易备注、手续费、印花税
- 新增「交易复盘」Tab: 时间窗口选择器、4 张汇总指标卡（总数/胜率/盈亏/持仓天数）、已平仓明细表
- 平仓成功后自动刷新复盘数据

## 测试覆盖

| 测试文件 | 用例数 | 说明 |
|----------|--------|------|
| `test_trade_close_service.py` | 6 | 全平、部分平、超量拒绝、已关闭拒绝、分批平仓累计收益率、同日 T+1 标记 |
| `test_web_p5_manual_sell_api.py` | 2 | API 全平、超量 400 |
| `test_web_p5_schema_contract.py` | 2 | trades/positions P5 列合约 |
| `test_trade_review_service.py` | 1 | 复盘汇总统计 |
| `test_strategy_metrics_real_trade.py` | 2 | 指标 dashboard 注入 |

P5 定向测试 13 passed；P2/P3/P4 关键回归 55 passed。遗留 14 个 v3 旧测试因缺失 `baostock`/`rich` 等依赖无法收集（预存问题）。

## 审查修复记录

P5 提审后用户发现 2 个 must-fix 问题 + 1 个前端刷新范围问题，均已修复并获用户确认"真正修住"。

### 修复 1：累计收益率计算时序（must-fix）

**问题**: `realized_return_pct` 的 `prev_sold` SQL 查询在 `INSERT INTO trades` 之后执行，导致 `SUM(quantity)` 重复计入了本次卖出数量，`total_shares` 翻倍、收益率减半。

**修复**: 将 cumulative_return_pct 计算块移到 trades INSERT 之前。

### 修复 2：T+1 合规硬编码（must-fix）

**问题**: `is_t1_compliant` 硬编码为 `1`，同日卖出无法正确标记为 0。

**修复**: `is_t1_compliant = 1 if parsed_time.date() > opened_at.date() else 0`

### 修复 3：前端卖出后刷新范围不足

**问题**: 平仓后仅刷新持仓和复盘明细，未刷新汇总 dashboard 和回测统计。

**修复**: Sell success handler 追加 `fetchPositions()` + `fetchDashboard()` + `fetchReviewData(reviewWindow)` + `fetchBacktestStats(backtestTimeFrame, backtestHorizon)`

### 验证结果

| 检查项 | 结果 |
|--------|------|
| P5 单元测试 (6) | 全部通过 |
| P5 API 测试 (2) | 全部通过 |
| P5 合约测试 (2) | 全部通过 |
| P2/P3/P4 关键回归 (55) | 全部通过 |
| 前端 lint | 无报错 |
| 前端 build | 无报错 |
| 用户确认 | 两个 must-fix "已经真正修住" |

## 边界清单

| 场景 | 处理 |
|------|------|
| 重复卖出已关闭持仓 | 400 错误 |
| 卖出数量超过可用数量 | 400 错误 |
| 无效纪律标签 | 400 错误 |
| 价格 ≤ 0 | 400 错误 |
| 时间格式错误 | 400 错误 |
| 持仓记录不存在 | 404 错误 |
| 部分卖出保持 open | 正确 |
| 全部平仓联动 refresh_trade_links | 正确 |
| 空复盘数据（无已平仓） | 返回汇总为 0 |
| 前端 build | 无报错 |
