# Hot Stock Agent Web 数据库优先设计

## 0. 文档定位

本文档是 Hot Stock Agent Web 系统的新一版设计基线，供 Antigravity 后续实现使用。

它覆盖并修正此前 `2026-05-22-hot-stock-agent-web-system-design.md` 与 Antigravity `implementation_plan.md` 中关于文件读取、Markdown 报告展示和 JSON 快照依赖的设计。

核心结论：

- Web 系统必须是原 `hot_stock_agent` 功能的可视化操作台。
- 数据库必须成为业务数据的唯一主存储。
- `.md` 不再作为业务数据存储，也不再作为 Web 页面主数据源。
- `.json` 文件不再作为 Web 页面主数据源。
- `.md` / `.json` 只允许作为导出、归档、兼容旧流程的产物，由数据库内容生成或同步。
- 原 CLI 功能必须继续可用，但 CLI 运行结果也要同步写入数据库。
- 系统只做分析、提醒和风控，不自动下单。

## 1. 背景与问题

当前 Web MVP 已经能启动前后端，并有盘前展示、交易账本、数据同步和策略记忆页面。但审查发现几个根本问题：

1. 页面部分字段不是忠实来自原策略数据，例如盘前主候选和备选观察的综合评分显示为 `0.0`，原因是 Web 适配层把 `total_score` 误读成 `score`。
2. 页面存在功能壳，例如没有大模型复核入口，数据缺口分析没有真实覆盖率，交易计划价格从评分回退成固定值。
3. 设置页把 Tushare Token 明文回填到前端 DOM。
4. Antigravity 的返工计划仍然要求 Web 读取 `prediction.md`、`review.md`、`top20_report_input.json`。
5. 用户已明确要求后续业务数据全部改为数据库存储，不再使用 `.md` 作为主存储。

因此本次设计的第一任务不是继续堆页面，而是先建立数据库优先边界，让 Web 展示和业务操作都有可追溯的数据源。

## 2. 设计原则

### 2.1 数据库优先

所有业务数据必须写入数据库，并通过后端 API 提供给前端。

业务数据包括：

- 盘前运行记录。
- 候选池分层结果。
- 盘前 Top1-3 主候选、Top4-10 备选观察、Top11-20 扩展观察快照。
- 评分明细、题材、风险、新闻、资金潮汐、买入触发条件。
- 盘前报告、盘中检查结果、复盘报告。
- AI 复核报告。
- 数据同步状态、缺口扫描结果。
- 买入计划、成交、持仓、离场策略、提醒。
- 策略记忆和前向收益统计。

不允许 Web 页面直接从 `output/reports/`、`state/`、`.md`、`.json` 文件读取上述数据。

### 2.2 文件只做导出和兼容

`.md` 和 `.json` 仍可保留，但角色必须改变：

- 允许 CLI 或 Web 提供“导出 Markdown 报告”功能。
- 允许为了兼容旧流程继续生成原有文件。
- 允许一次性迁移脚本读取历史 `.md` / `.json` 并导入数据库。
- 不允许 Web 页面把 `.md` / `.json` 当作实时业务数据源。
- 不允许新功能只写文件不入库。

换句话说，未来判断一个功能是否完成，不看它是否生成了文件，而看它是否把结构化业务数据写进数据库并能被 API 查询。

### 2.3 原功能可视化

Web 第一阶段不是重写策略系统。它必须忠实包装原有功能：

- 盘前筛选调用原盘前主流程。
- 盘中检查调用原盘中主流程。
- 盘前报告结构必须保持原功能语义：Top1-3 是主候选/条件化交易策略，Top4-10 是备选观察，Top11-20 是扩展观察和策略记忆样本。
- 条件化交易策略来自 `context/top5_strategy.py` 或其等价 service 封装，但 Web 展示时必须按原报告分层呈现，不能把 Top4-10 误展示为同等级买入建议。
- 评分、题材、买点、风控、新闻和资金潮汐必须来自原流程产物或原函数返回值。
- Web 不允许前端硬编码伪造“评分、价格、买点、止盈止损”。
- AI 复核只能作为额外参考，不参与、不覆盖、不修改原策略评分与排名。

### 2.4 原盘前报告结构优先

前端页面必须围绕用户原来的盘前预测报告结构组织，而不是围绕“漂亮页面卡片”重新定义业务。

原盘前报告的核心语义：

- Top1-3：主候选，允许展示完整条件化交易策略，并允许用户在确认条件后克隆为买入计划。
- Top4-10：备选观察，不等于买入清单，默认只展示观察条件、提升条件和放弃条件。
- Top11-20：扩展观察池，主要用于快照留存、策略记忆、复盘和后续回测统计。

Web 页面必须明确区分这三层：

- 主候选区不能混入备选观察。
- 备选观察不能默认显示“立即克隆买入计划”。
- 若用户想把 Top4-10 提升为买入计划，必须有明确的“手动提升/转为计划”动作，并保留提升原因。
- 数据库必须保存 `candidate_bucket`，用于区分 `core_1_3`、`backup_4_10`、`watch_11_20`。

### 2.5 实时数据边界

实时数据接口失败时，不能用本地历史库伪装实时行情。

允许：

- 实时接口失败时写入降级提醒。
- 页面显示“实时数据不可用，盯盘暂停或降级”。
- 使用数据库历史数据做回测、策略记忆和历史统计。

不允许：

- 盘中实时价格失败后读取 DuckDB 历史收盘价当作最新价。
- 持仓盯盘失败后用历史数据继续计算离场提醒。
- 把历史缓存结果伪装成实时接口成功。

## 3. 存储架构

系统仍采用 SQLite + DuckDB，但两者职责必须清晰。

### 3.1 SQLite 业务库

SQLite 存储低频业务账本、任务、报告正文、配置和用户交互记录。

建议默认文件：

`hot_stock_agent/data/web_system.db`

SQLite 负责：

- 系统设置。
- 任务运行与任务锁。
- 盘前/盘中/复盘运行记录。
- 报告正文和报告索引。
- AI 复核结果。
- 买入计划、成交、持仓、离场策略、提醒。
- 用户手动操作记录。
- 同步断点与缺口分析摘要。

### 3.2 DuckDB 行情与分析仓库

DuckDB 存储高频查询、批量分析和历史行情类数据。

建议默认文件：

`hot_stock_agent/data/quotes.duckdb`

DuckDB 负责：

- 股票基础信息。
- 近 3 年日线行情。
- 复权因子。
- daily_basic。
- 涨跌停数据。
- 概念和股票概念映射。
- 候选池快照。
- 盘前 Top1-3 主候选、Top4-10 备选观察、Top11-20 扩展观察快照。
- 策略前向收益 outcomes。
- 可批量聚合的市场和题材指标。

### 3.3 写锁与进程边界

DuckDB 写入必须由 Web 后端主进程统一管理。

要求：

- 所有 DuckDB 写入通过 `DuckDBStore`。
- Web 服务运行时，外部 CLI 不允许并发写 DuckDB。
- 如 CLI 需要写数据库，必须检测 Web 写锁，或通过 Web API / 统一 service 入口写入。
- 旁路锁必须使用原子创建或可靠文件锁，不能只用“先判断文件存在再写 PID”的非原子方案。
- 多进程写冲突必须有 subprocess 级测试。

## 4. 数据模型设计

以下表结构是设计基线。Antigravity 实现时可按现有代码适度命名调整，但字段语义不能丢。

### 4.1 SQLite 表

#### app_settings

用途：保存本机配置。

关键字段：

- `key`
- `value`
- `value_type`
- `is_secret`
- `updated_at`

约束：

- `tushare_token`、LLM Token 等敏感字段 `is_secret = 1`。
- GET settings 只能返回脱敏状态，例如 `has_tushare_token = true`。
- 不允许把真实 Token 返回给前端。

#### task_runs

用途：记录所有后台任务。

关键字段：

- `task_id`
- `task_type`
- `task_name`
- `status`
- `progress`
- `started_at`
- `finished_at`
- `error_message`
- `logs`

#### task_locks

用途：任务互斥和崩溃恢复。

关键字段：

- `lock_name`
- `task_id`
- `acquired_at`
- `expires_at`
- `last_heartbeat_at`

#### workflow_runs

用途：记录盘前、开盘、盘中、复盘等一次完整运行。

关键字段：

- `run_id`
- `workflow_type`
- `trade_date`
- `session_time`
- `task_id`
- `status`
- `data_quality`
- `started_at`
- `finished_at`
- `source_version`
- `summary`

`workflow_type` 可取：

- `premarket`
- `opening`
- `intraday`
- `review`
- `ai_review`

#### reports

用途：存储报告正文。注意这是数据库中的文本字段，不是 `.md` 文件。

关键字段：

- `report_id`
- `run_id`
- `trade_date`
- `report_type`
- `title`
- `content_markdown`
- `content_json`
- `created_at`
- `source`

`report_type` 可取：

- `premarket_prediction`
- `intraday_check`
- `daily_review`
- `ai_review`
- `quality_report`

约束：

- Web 页面展示报告时从此表读取。
- 导出 `.md` 时由此表生成文件。
- 不允许 Web 读取 `prediction.md` / `review.md` 作为主数据源。

#### buy_plans

用途：买入计划。

关键字段：

- `plan_id`
- `source_snapshot_id`
- `code`
- `name`
- `reference_price`
- `reference_price_source`
- `reference_price_time`
- `planned_price`
- `quantity`
- `status`
- `source`
- `trigger_condition`
- `notes`
- `created_at`
- `updated_at`

约束：

- `reference_price` 必须来自真实行情、昨收价或用户手动输入。
- 不允许用评分字段当价格。

#### trades

用途：真实成交记录，由用户手动录入。

关键字段：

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

#### positions

用途：持仓账本。

关键字段：

- `position_id`
- `code`
- `name`
- `quantity`
- `available_quantity`
- `cost_price`
- `current_price`
- `status`
- `adj_factor_at_open`
- `adj_factor_basis_date`
- `opened_at`
- `closed_at`
- `realized_pnl`

#### exit_strategies

用途：每笔持仓的离场规则。

关键字段：

- `strategy_id`
- `position_id`
- `stop_loss_pct`
- `target_profit_pct`
- `trailing_trigger_pct`
- `trailing_drawdown_pct`
- `hard_exit_conditions`
- `created_at`
- `updated_at`

约束：

- 持仓盯盘必须读取此表，不允许只用硬编码止损线。
- 第一版可以使用默认参数，但必须落库并可追溯。

#### alerts

用途：提醒记录。

关键字段：

- `alert_id`
- `position_id`
- `code`
- `name`
- `alert_type`
- `severity`
- `trigger_price`
- `trigger_time`
- `message`
- `is_read`
- `data_status`

#### ai_reviews

用途：AI 或本地对抗性规则复核报告。

关键字段：

- `review_id`
- `run_id`
- `trade_date`
- `scope`
- `model_provider`
- `model_name`
- `status`
- `input_snapshot_id`
- `content_markdown`
- `content_json`
- `risk_summary`
- `created_at`

约束：

- AI 复核只读数据库数据。
- AI 结果不回写策略评分，不改变排名。
- 未配置 LLM Token 时允许使用本地规则复核，但必须标明 `model_provider = local_rules`。

#### sync_progress

用途：同步断点。

关键字段：

- `sync_key`
- `start_date`
- `end_date`
- `last_sync_date`
- `status`
- `updated_at`

#### data_gap_summaries

用途：历史行情缺口分析摘要。

关键字段：

- `gap_id`
- `dataset`
- `start_date`
- `end_date`
- `expected_days`
- `synced_days`
- `missing_days`
- `coverage_pct`
- `sample_missing_dates`
- `created_at`

### 4.2 DuckDB 表

#### stock_basic

股票基础信息。

关键字段：

- `code`
- `name`
- `market`
- `industry`
- `list_date`
- `is_active`

#### daily_quotes

日线行情。

关键字段：

- `code`
- `trade_date`
- `open`
- `high`
- `low`
- `close`
- `pre_close`
- `change`
- `pct_chg`
- `vol`
- `amount`
- `open_qfq`
- `high_qfq`
- `low_qfq`
- `close_qfq`

#### adj_factors

复权因子。

关键字段：

- `code`
- `trade_date`
- `adj_factor`

#### daily_basic

每日基础指标。

关键字段：

- `code`
- `trade_date`
- `turnover_rate`
- `pe`
- `pb`
- `total_share`
- `float_share`
- `total_mv`
- `circ_mv`

#### candidate_snapshots

候选池分层快照。

关键字段：

- `snapshot_id`
- `run_id`
- `trade_date`
- `code`
- `name`
- `layer`
- `source`
- `reason`
- `raw_json`
- `created_at`

#### strategy_snapshots

盘前 Top1-3 主候选、Top4-10 备选观察、Top11-20 扩展观察快照。

关键字段：

- `snapshot_id`
- `run_id`
- `trade_date`
- `rank`
- `candidate_bucket`
- `code`
- `name`
- `layer`
- `total_score`
- `first_score`
- `score_details_json`
- `theme`
- `sector`
- `buy_trigger_condition`
- `trading_strategy_json`
- `reference_price`
- `reference_price_source`
- `reference_price_time`
- `created_at`

约束：

- `total_score` 必须来自原策略的 `total_score`。
- 不允许把 `total_score` 写成 `score` 后丢失。
- `reference_price` 是交易参考价，不放在 `score_details_json` 深层字段里。
- `candidate_bucket` 必须按排名和原报告语义写入：`core_1_3`、`backup_4_10`、`watch_11_20`。
- `trading_strategy_json` 只对 `core_1_3` 必须完整；`backup_4_10` 可以保存观察策略和提升条件；`watch_11_20` 可以只保存快照和复盘字段。
- Web 默认只允许 `core_1_3` 直接克隆买入计划；`backup_4_10` 需要用户手动提升并记录原因。

#### intraday_snapshots

盘中检查结果。

关键字段：

- `snapshot_id`
- `run_id`
- `trade_date`
- `session_time`
- `market_status_json`
- `theme_rotation_json`
- `turnover_leaders_json`
- `alerts_json`
- `created_at`

#### strategy_outcomes

策略记忆前向表现。

关键字段：

- `snapshot_id`
- `code`
- `pnl_1d`
- `pnl_3d`
- `pnl_5d`
- `pnl_10d`
- `status_1d`
- `status_3d`
- `status_5d`
- `status_10d`
- `updated_at`

约束：

- 未走完观察窗口必须为 `pending`。
- 统计胜率时必须排除 `pending`。

## 5. 数据流设计

### 5.1 盘前流程

目标：原盘前能力可视化，结果数据库化。

流程：

1. 前端调用 `POST /api/v1/premarket/run`。
2. 后端创建 `task_runs` 和 `workflow_runs`。
3. `PremarketService` 调用原盘前流程。
4. 原流程返回候选池、评分、题材、新闻、资金潮汐、Top1-3 条件化交易策略、Top4-10 备选观察策略和质量信息。
5. Service 写入：
   - `candidate_snapshots`
   - `strategy_snapshots`
   - `reports`
   - `workflow_runs`
6. 前端通过 API 查询数据库展示结果。

禁止：

- 前端读取 `top20_full.json`。
- 前端读取 `prediction.md`。
- 后端只写文件不写数据库。

允许：

- 流程结束后从 `reports` 表导出 `prediction.md` 供用户归档。

### 5.2 盘中流程

流程：

1. 前端调用 `POST /api/v1/intraday/run`，可传入 `session_time`，例如 `1000`、`1030`、`1400`。
2. 后端调用原盘中检查流程。
3. 写入 `workflow_runs` 和 `intraday_snapshots`。
4. 页面读取数据库展示主线承接、龙头异动、板块切换、风险提示。

实时行情失败时：

- 写入 `alerts` 或运行错误状态。
- 页面显示降级。
- 不使用历史库伪装实时结果。

### 5.3 复盘流程

流程：

1. 前端调用 `POST /api/v1/review/run`。
2. 后端调用原复盘逻辑。
3. 结构化结果和正文写入 `reports`。
4. 页面通过 `GET /api/v1/reports?trade_date=...&report_type=daily_review` 展示。
5. 如需 `.md`，由 `GET /api/v1/reports/{report_id}/export?format=md` 生成。

### 5.4 AI 复核流程

流程：

1. 前端点击 AI 复核。
2. 后端读取 `strategy_snapshots`、`candidate_snapshots`、`reports`、行情和风险相关表。
3. 如果配置了 LLM Token，调用真实模型。
4. 如果没有配置 Token，使用本地对抗性规则复核。
5. 写入 `ai_reviews` 和 `reports`。
6. 前端展示 AI 复核结果。

约束：

- AI 复核不读 `top20_report_input.json` 作为主数据源。
- AI 复核不修改 `strategy_snapshots.total_score`。
- AI 复核不改变排名。

### 5.5 交易闭环

流程：

1. 用户从 Top1-3 主候选克隆，或手动创建买入计划；Top4-10 备选观察必须先手动提升后才能生成计划。
2. 买入计划写入 `buy_plans`。
3. 用户真实买入后，在页面手动确认成交。
4. 后端写入 `trades` 和 `positions`。
5. 后端初始化 `exit_strategies`。
6. 盯盘线程只用实时行情检查持仓。
7. 触发提醒时写入 `alerts`。
8. 用户手动卖出后写入卖出 `trades`，更新 `positions`。

约束：

- 买入计划价格必须来自真实行情参考价或用户输入。
- 不允许用评分字段作为价格。
- 不自动下单。

### 5.6 历史数据同步和缺口分析

流程：

1. 前端调用 `POST /api/v1/sync/run`。
2. 后端读取 `sync_progress`。
3. 无断点时默认从近 3 年起点开始，建议取三年前年份的年初。
4. 按交易日同步 Tushare 数据。
5. 写入 DuckDB。
6. 更新 `sync_progress`。
7. 缺口分析写入 `data_gap_summaries`。

约束：

- 页面显示的覆盖率必须来自数据库与官方交易日历比对。
- 不允许写死“近 3 年已完成”。

## 6. API 设计基线

Antigravity 可以按现有 `app.py` 拆分路由，但 API 能力至少覆盖以下内容。

### 6.1 设置

- `GET /api/v1/settings`
  - 返回非敏感配置和 secret 是否已配置。
  - 不返回真实 Token。

- `POST /api/v1/settings`
  - 只在用户提交新 Token 时覆盖。
  - 空值或脱敏占位值不覆盖原 Token。

### 6.2 任务

- `GET /api/v1/tasks/{task_id}`
- `POST /api/v1/tasks/{task_id}/cancel`
- `GET /api/v1/tasks/active-lock`

### 6.3 盘前

- `POST /api/v1/premarket/run`
- `GET /api/v1/premarket/results`
- `GET /api/v1/premarket/detail/{snapshot_id}`

数据必须来自数据库。

### 6.4 盘中

- `POST /api/v1/intraday/run`
- `GET /api/v1/intraday/results`

### 6.5 报告

- `GET /api/v1/reports`
- `GET /api/v1/reports/{report_id}`
- `GET /api/v1/reports/{report_id}/export`

导出接口可生成 `.md`，但查询接口必须读数据库。

### 6.6 AI 复核

- `POST /api/v1/ai-review/run`
- `GET /api/v1/ai-review/{review_id}`
- `GET /api/v1/ai-review/latest`

### 6.7 交易

- `GET /api/v1/trading/plans`
- `POST /api/v1/trading/plans`
- `POST /api/v1/trading/plans/{plan_id}/cancel`
- `POST /api/v1/trading/confirm_buy`
- `GET /api/v1/trading/positions`
- `POST /api/v1/trading/positions/{position_id}/sell`
- `GET /api/v1/trading/alerts`
- `POST /api/v1/trading/alerts/mark-read`

### 6.8 数据同步

- `POST /api/v1/sync/test`
- `POST /api/v1/sync/run`
- `GET /api/v1/sync/status`
- `GET /api/v1/sync/gap-analysis`

### 6.9 策略记忆

- `POST /api/v1/backtest/recompute`
- `GET /api/v1/backtest/statistics`

MVP 只做前向表现统计，不做历史重放撮合回测。

## 7. 前端页面设计基线

前端页面必须围绕“数据库中的真实数据”组织。

前端页面还必须围绕用户原有功能需求组织，不允许先做一套通用股票管理后台再把原功能塞进去。

页面主导航应优先对应原系统闭环：

- 盘前预测：展示主候选 1-3、备选观察 4-10、扩展观察 11-20。
- 盘中确认：展示 10:00、10:30 等盘中检查、主线承接、备选提升条件。
- 买入计划：承接主候选或用户手动提升的备选观察。
- 持仓盯盘：买入后负责离场提醒。
- 盘后复盘：沉淀当日结论和策略记忆。
- 数据管理：历史行情、缺口、同步和质量状态。
- AI 复核：只做额外对抗性研判，不改变原策略。

任何页面、按钮、卡片或图表都必须回答两个问题：

1. 它对应原系统哪个功能或用户哪一步交易辅助动作。
2. 它读取数据库哪张表或调用哪个 API。

回答不了这两个问题的页面元素，不进入 MVP。

### 7.1 今日工作台

展示：

- 今日交易日。
- 最近一次盘前运行状态。
- Top1-3 主候选卡片与 Top4-10 备选观察列表。
- 数据质量摘要。
- 最新 AI 复核摘要。
- 最新提醒。
- 数据缺口摘要。

操作：

- 运行盘前。
- 刷新数据库快照。
- 进入 AI 复核。
- 进入买入计划。

### 7.2 盘前结果

展示：

- A/B/C 候选层。
- Top1-3 主候选、Top4-10 备选观察、Top11-20 扩展观察。
- `total_score`、`first_score`、评分维度。
- 题材、新闻风险、资金潮汐、冲突判定。
- Top1-3 条件化交易策略。
- Top4-10 备选观察策略、提升条件和放弃条件。
- 数据质量。

约束：

- 评分不允许显示为默认 `0.0`，除非数据库真实值为 0 且有解释。
- 页面字段必须能追溯到数据库字段。

### 7.3 AI 复核

展示：

- 复核范围。
- 使用模型或本地规则。
- 重点风险。
- 反向证伪点。
- 买入前确认清单。
- 不能买或必须放弃的条件。

约束：

- 明确标注“仅作复核，不改变策略评分”。

### 7.4 交易账本

展示：

- 买入计划。
- 成交记录。
- 持仓。
- 离场策略。
- 提醒。

操作：

- 手动新增买入计划。
- 从 Top1-3 主候选克隆买入计划。
- 将 Top4-10 备选观察手动提升为买入计划，并记录提升原因。
- 录入真实买入。
- 录入卖出。
- 标记提醒已读。

### 7.5 数据管理

展示：

- Tushare Token 是否已配置。
- 同步状态。
- 近 3 年覆盖率。
- 缺失交易日。
- 当前任务日志。

操作：

- 连通性测试。
- 一键补齐缺口。
- 暂停/恢复同步。

## 8. 迁移和兼容策略

### 8.1 新数据写入

从本设计批准后，所有新增 Web 功能必须先写数据库。

任何新功能如果只生成 `.md` 或 `.json`，不算完成。

### 8.2 旧文件导入

可以提供一次性导入脚本，把历史文件迁入数据库。

导入范围：

- 历史 `top20_full.json`
- 历史 `top20_report_input.json`
- 历史 `prediction.md`
- 历史 `review.md`
- 历史 `state/reviews/*.json`

导入后：

- Web 页面读数据库。
- 原文件保留为归档，不再参与主流程查询。

### 8.3 CLI 兼容

原 CLI 仍可继续生成 `.md` 报告，但必须新增数据库写入适配：

- 盘前 CLI 运行后写入候选池、策略快照和报告表。
- 盘中 CLI 运行后写入盘中快照表。
- 复盘 CLI 运行后写入报告表。

如果短期内无法一次性改完 CLI，必须在计划中明确兼容过渡期：

- 允许短期 CLI 保留旧输出。
- Web 新功能不读取旧输出作为主数据。
- 迁移脚本或 service 适配层负责入库。

## 9. 分阶段实施计划

### P-1 数据库化基线

目标：先把数据边界打牢。

交付：

1. 更新 SQLite 和 DuckDB 表结构。
2. 新增报告表、运行记录表、AI 复核表、候选池快照表、盘中快照表和缺口摘要表。
3. 修改盘前 service，使盘前结果完整写入数据库。
4. 修改 Web 查询，使页面不再读取 `.md` / `.json`。
5. 增加数据库写入和读取测试。

验收：

- 运行盘前后，数据库里能查到 run、candidate、strategy、report。
- 删除或忽略 `.md` 文件后，Web 仍能展示盘前结果。
- Web 不读取 `prediction.md`、`review.md`、`top20_report_input.json` 作为主数据。

### P0 显示失真与安全修复

目标：修复当前 Web 最危险的问题。

交付：

1. 修复 `total_score` 字段映射。
2. 修复 Token 脱敏。
3. 修复买入计划价格来源。
4. 清零前端 lint。
5. 增加测试。

验收：

- 主候选和备选观察分数与数据库 `total_score` 一致。
- 前端 DOM 中没有真实 Token。
- 克隆买入计划不使用评分当价格。
- `npm run build` 和 `npm run lint` 通过。

### P1 原功能可视化

目标：把原盘前、盘中、复盘能力通过数据库和页面可视化。

交付：

1. 盘前结果详情页。
2. 盘中检查结果页。
3. 复盘报告页。
4. 报告导出接口。

验收：

- 页面展示来自数据库。
- `.md` 仅由导出接口生成。
- 原 CLI 回归通过。

### P2 AI 复核

目标：提供数据库驱动的 AI 复核。

交付：

1. AI 复核后端服务。
2. AI 复核报告表写入。
3. 前端 AI 复核面板。
4. 本地规则降级。

验收：

- AI 复核读取数据库，不读 `top20_report_input.json`。
- AI 结果写入 `ai_reviews`。
- AI 不修改策略评分和排名。

### P3 交易闭环和盯盘

目标：让用户买入后，系统能持续盯盘并提醒离场。

交付：

1. 手动新增买入计划。
2. 成交确认初始化离场策略。
3. 持仓盯盘读取 `exit_strategies`。
4. 止盈、移动止盈、止损、实时失败降级提醒。

验收：

- 持仓提醒来自实时行情。
- 实时失败时写降级提醒，不用历史数据伪装。
- 止盈、移动止盈、止损都有测试。

### P4 历史行情和策略记忆

目标：补齐近 3 年数据同步、缺口分析和策略记忆。

交付：

1. 近 3 年默认同步起点。
2. 缺口分析 API。
3. 缺口分析页面。
4. 策略记忆统计。

验收：

- 缺口覆盖率真实可追溯。
- pending 观察窗口不污染胜率。
- 1 周、1 月、1 年统计可用。

## 10. 验收标准

### 10.1 数据库主存储验收

必须满足：

- Web 页面所有业务数据来自数据库或实时接口。
- `.md` 不作为 Web 主数据源。
- `.json` 不作为 Web 主数据源。
- 任何新运行结果都能在数据库中追溯。
- 导出 `.md` 时可以删除导出文件并重新由数据库生成。

### 10.2 原功能兼容验收

必须满足：

- 原盘前 CLI 可运行。
- 原盘中 CLI 可运行。
- 原复盘 CLI 可运行。
- 原评分和候选池逻辑未被 Web 改造改变。
- Web 展示的核心字段与原策略输出一致。

### 10.3 安全验收

必须满足：

- 不返回真实 Token。
- 不自动下单。
- 实时失败不伪装。
- DuckDB 多进程写冲突可拦截。

### 10.4 测试验收

必须运行：

- `python -m pytest hot_stock_agent/tests -q`
- Web 相关后端测试。
- 前端 `npm run build`
- 前端 `npm run lint`

关键修复必须有测试：

- 评分映射。
- Token 脱敏。
- 买入计划价格来源。
- 报告从数据库读取。
- AI 复核不改排名。
- 实时失败降级。
- pending 排除。

## 11. 给 Antigravity 的执行要求

Antigravity 在实现前必须先提交新版实施计划，且计划必须以本设计为准。

新版实施计划必须明确：

1. 哪些现有代码会被修改。
2. 哪些表会新增或迁移。
3. 哪些 Web 读取路径会从文件切到数据库。
4. 哪些旧 `.md` / `.json` 输出会保留为导出。
5. 每个阶段的测试命令。
6. 每个阶段的回滚风险。

未经确认，不允许直接进入 P0 改页面。

正确顺序是：

1. P-1 数据库化基线。
2. P0 显示失真和安全修复。
3. P1 原功能可视化。
4. P2 AI 复核。
5. P3 交易闭环。
6. P4 历史行情和策略记忆。

## 12. 明确不做

第一阶段不做：

- 自动下单。
- 券商接口接入。
- 云端部署。
- 多用户登录权限。
- 全 A 股分钟线长期存储。
- 历史重放撮合引擎。
- 改写策略权重和候选池规则。

这些内容只有在新的中文设计文档明确批准后才能进入后续阶段。
