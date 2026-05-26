# P6 每日交易驾驶舱完成报告

**日期**: 2026-05-26
**状态**: 待 Codex 复审

## 实现范围

Web P6 每日交易驾驶舱，把 P1-P5 已有的候选、计划、持仓、提醒、卖出、复盘、策略记忆聚合到"今日工作台"Tab，7 个业务区块。

## 修改文件

| 文件 | 操作 | 说明 |
|------|------|------|
| `services/daily_dashboard_service.py` | 新建 | 只读聚合服务，聚合 P1-P5 数据和表 |
| `tests/test_daily_dashboard_service.py` | 新建 | 空数据形状验证 + 有数据聚合验证（含部分卖出） |
| `tests/test_web_p6_daily_dashboard_api.py` | 新建 | API 完整结构 + 参数校验 |
| `web/backend/app.py` | 修改 | 新增 `GET /api/v1/daily-dashboard` 路由 |
| `web/frontend/src/App.jsx` | 修改 | 今日工作台改造为 P6 驾驶舱，新增 fetchDailyDashboard，恢复盘前筛选按钮 |

## 新增 API

`GET /api/v1/daily-dashboard?trade_date=YYYYMMDD`

- 参数 `trade_date` 可选，默认当天，必须为 8 位数字
- 返回 7 个区块 + status_bar + next_actions
- 每个区块有独立 `data_status`（success/empty/missing/error）
- 顶层 `data_status` 由区块状态推导

## 页面变化

今日工作台 Tab 从"盘前筛选启动 + 候选卡片"替换为 7 个驾驶舱区块：

1. **今日状态条**: 交易日、盘前流程状态、数据同步状态、持仓数、未读提醒数、今日平仓数
2. **盘前推荐总览**: 核心/备选/观察计数，core_1_3 候选小卡（带已买入/有计划/未计划标记）
3. **买入计划执行**: 待确认/已确认/已取消/核心计划/备选升级计数
4. **持仓风险与提醒**: open 持仓 top 5，收益率、最新提醒类型
5. **今日卖出与真实盈亏**: 今日平仓数、实现盈亏、T+1 违规计数
6. **策略记忆**: 真实交易笔数、胜率、累计盈亏、数据状态
7. **今日纪律与下一步动作**: 纪律提醒列表 + 优先级动作卡片

仪表盘顶部保留「🎯 运行盘前筛选」按钮，复用 P1-P2 已有 POST /api/v1/premarket/run 与任务轮询逻辑。刷新按钮只拉取 daily-dashboard API，不触发盘前流程。

## 审查修复记录

### Fix 1: _build_sells 改用 trades 表统计今日卖出

**问题**: 原实现查询 `positions WHERE status='closed' AND substr(closed_at, 1, 10) = ?`，open 持仓的今日部分卖出不会出现在 sells.items 中。

**修复**: 改为查询 `trades WHERE side='sell' AND substr(trade_time, 1, 10) = ?`，LEFT JOIN positions 获取当前持仓状态。closed_today_count 保留清仓数（positions 统计），realized_pnl_today、t1_violation_count、items 全部来自 trades 表。新增测试验证 open 持仓部分卖出出现在 items 中。

### Fix 2: 恢复运行盘前筛选按钮

**问题**: 替换工作台为 P6 驾驶舱后，原有的「启动盘前决策流」按钮被移除，用户无法在工作台发起盘前流程。

**修复**: 重新注入 `handleRunPremarket`、`handleCancelTask` 和 `startTaskPoller`（调用 POST /api/v1/premarket/run），在仪表盘顶部保留按钮和进度条。任务完成时自动调用 `fetchDailyDashboard()` 刷新驾驶舱。刷新按钮只刷新 dashboard，不触发盘前流程。

## 测试结果

| 测试组 | 文件 | 通过 |
|--------|------|------|
| P6 服务 | `test_daily_dashboard_service.py` | 2 passed |
| P6 API | `test_web_p6_daily_dashboard_api.py` | 2 passed |
| P5 交易关闭 | `test_trade_close_service.py` | 6 passed |
| P2-P5 回归 | `test_web_p3_position_dashboard.py`, `test_trade_review_service.py`, `test_web_p5_manual_sell_api.py`, `test_strategy_metrics_real_trade.py` | 13 passed |

前端:

- `npm run lint` — 0 errors
- `npm run build` — 成功 (242ms)

## 浏览器验收

后端 API 已验证 `GET /api/v1/daily-dashboard` 返回完整结构（200 OK, data_status=success, 7 区块齐全）。

前端页面待 Codex 审查时在真实浏览器完成验收。

## 未覆盖风险

- 前端未在浏览器端实测（lint/build 通过但 Vite 开发服务器未启动验证）
- `_build_discipline` 中备选升级缺理由检查依赖 buy_plans.upgrade_reason 列，该列在现有 schema 中已存在但未强制 NOT NULL

## 不变边界

- 不自动下单
- 不自动买入
- 不自动卖出
- 不改候选池策略
- 不改评分权重
- 不改买卖规则
- 不用本地历史文件伪装实时结果
- P6 服务只读聚合，不写交易数据
