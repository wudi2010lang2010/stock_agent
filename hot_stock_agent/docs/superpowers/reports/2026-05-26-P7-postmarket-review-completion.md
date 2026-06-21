# P7 盘后复盘助手完成报告

**日期**: 2026-05-26
**状态**: 待 Codex 审查

## 实现范围

P7 完成了手动生成、数据库持久化、Web 展示的盘后复盘助手。系统基于 P6 DailyDashboardService 聚合当天盘前、计划、持仓、提醒、卖出、真实盈亏、纪律执行和明日关注，沉淀为可追溯的复盘记录。

## 修改文件

| 文件 | 操作 | 说明 |
|------|------|------|
| `storage/db_initializer.py` | 修改 | 新增 `postmarket_reviews` 表 + 日期索引 |
| `services/postmarket_review_service.py` | 新建 | 生成、读取、持久化盘后复盘 |
| `web/backend/app.py` | 修改 | 新增 `GET /api/v1/postmarket-review` + `POST /api/v1/postmarket-review/generate` |
| `web/frontend/src/App.jsx` | 修改 | 今日工作台新增"盘后复盘"区块（第 8 区块） |
| `tests/test_web_p7_schema_contract.py` | 新建 | schema 合约验证 |
| `tests/test_web_p7_postmarket_review_service.py` | 新建 | 服务规则验证 |
| `tests/test_web_p7_postmarket_review_api.py` | 新建 | API 合同验证 |

## 新增 API

- `GET /api/v1/postmarket-review?trade_date=YYYYMMDD` — 读取已生成的复盘，未生成时返回 `{"status": "missing", "review": null}`
- `POST /api/v1/postmarket-review/generate` — 生成或重新生成复盘，`force=false` 不覆盖已存在复盘，`force=true` 强制重新生成

## 页面变化

今日工作台新增第 8 个区块"盘后复盘"，包含：
- 摘要指标（候选总数、待确认计划、未读提醒、今日卖出、真实盈亏、T+1 风险）
- 纪律提醒列表（待处理计划、未读提醒、T+1 风险、卖出原因缺失、策略记忆异常）
- 明日关注（open 持仓盯盘、未读提醒处理、亏损复盘、策略记忆刷新）
- 复盘正文（Markdown，可折叠展开）
- 三个按钮：生成盘后复盘、重新生成、刷新

无盘前流程时不显示"生成中"干扰——按钮只有在用户点击后才发起请求。

## 测试结果

| 测试组 | 文件 | 通过 |
|--------|------|------|
| P7 schema | `test_web_p7_schema_contract.py` | 1 passed |
| P7 服务 | `test_web_p7_postmarket_review_service.py` | 3 passed |
| P7 API | `test_web_p7_postmarket_review_api.py` | 3 passed |
| P6/P5 回归 | `test_web_p6_daily_dashboard_api.py`, `test_daily_dashboard_service.py`, `test_trade_close_service.py`, `test_web_p5_manual_sell_api.py` | 12 passed |

前端:

- `npm run lint` — 0 errors
- `npm run build` — 成功 (302ms)

## 浏览器验收

- 后端 API 测试通过（FastAPI TestClient，3 passed）
- 运行中后端因 Windows 进程管理限制未重启（PID 25980 为 P6 旧进程），需用户手动重启后验证页面
- 前端 lint/build 通过

## 纪律检查覆盖

- `high`: 无盘前流程 / 待处理买入计划 / 未读持仓提醒 / T+1 风险卖出
- `medium`: 备选升级缺理由 / 卖出记录缺原因或纪律标签 / 策略记忆未就绪
- `info`: 无异常时的 quiet_day 提示

## 明日关注覆盖

- open 持仓继续盯盘（`position_watch`）
- 未读提醒开盘前处理（`risk_follow_up`）
- 核心候选未生成计划（`core_candidate_review`）
- 亏损卖出复盘（`loss_review`）
- 策略记忆统计异常（`strategy_memory_refresh`）

## 不变边界

- 不自动下单
- 不自动买入
- 不自动卖出
- 不接券商
- 不改候选池策略、评分权重和交易规则
- P7 只做聚合和持久化，不写交易数据
- 页面加载只查询，不自动生成复盘
- 今日卖出口径仍基于 `trades WHERE side='sell'`
