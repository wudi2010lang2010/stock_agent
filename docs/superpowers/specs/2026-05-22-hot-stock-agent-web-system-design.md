# Hot Stock Agent Web 本机系统设计

> **文档状态：历史设计，仅作背景参考。**
>
> 本文档保留本机单用户、React + Vite、FastAPI、SQLite + DuckDB、不自动下单、手动触发与本地任务等高层决策。
> 但本文档不再作为 Web 系统实现的执行基线。
>
> 当前唯一设计基线是：
> `docs/superpowers/specs/2026-05-22-hot-stock-agent-web-db-first-design.md`
>
> 当前 P-1 返工执行计划是：
> `docs/superpowers/plans/2026-05-23-hot-stock-agent-web-p1-redo-claude-code-plan.md`
>
> 如本文档与 DB-first 设计或 P-1 返工计划冲突，一律以后两者为准。
> 特别是：Web 不得以 `.md` / `.json` 作为主数据源，数据库必须作为业务唯一主存储，Top1-3 / Top4-10 / Top11-20 的原报告语义必须按 DB-first 设计执行。

## 0. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1 | 2026-05-22 | 初版 Web 本机系统设计 |
| v2 | 2026-05-22 | 吸收 Antigravity 设计审查意见，收缩 MVP 范围，补充 DuckDB 写锁、Tushare 限流、复权因子、异步任务和提醒降级策略 |
| v3 | 2026-05-23 | 标记本文档为历史设计；当前执行基线切换到 DB-first 设计与 P-1 返工计划 |

## 1. 背景

当前 `hot_stock_agent` 已经具备盘前筛选、盘中检查、盘后复盘、Top5 交易策略、策略记忆和初步回测能力，但主要以命令行、Markdown 报告、JSON 输出和人工对话方式使用。用户反馈以 agent 查看和操作不方便，希望升级为一个本机网页系统：

- 用网页查看盘前筛选、Top5 策略、持仓盯盘和回测结果。
- 用后台服务承接现有流程，减少手工命令和文件查找。
- 用数据库保存业务记录、历史行情、策略快照和回测结果。
- 用页面记录真实买入和卖出，系统负责后续盯盘和离场提醒。

本设计用于交给 Antigravity 接手实现。第一版重点是把主链路跑通，不重写既有策略权重，不接自动下单。

## 2. 已确认决策

| 项目 | 决策 |
|---|---|
| 部署形态 | 本机单用户系统，浏览器访问 `localhost` |
| 登录 | 第一版不做登录 |
| 前端 | React + Vite |
| 后端 | FastAPI |
| 业务数据库 | SQLite |
| 行情和回测仓库 | DuckDB |
| 接入方式 | 服务适配型：保留现有脚本，新增 service 层 |
| 交易执行 | 系统生成买入计划，用户真实买入后手动确认成交，不自动下单 |
| 任务方式 | 手动触发 + 本地定时任务 |
| 提醒方式 | 网页 Toast + 声音提醒为主，Windows 桌面通知作为可选降级配置 |
| 历史数据 | 近 3 年全 A 股日线、复权因子、daily_basic 等 |
| 分钟线 | MVP 不做分钟线入库；第二阶段再考虑重点池、Top10、持仓、自选重点股近 30-60 个交易日 |
| 回测路线 | MVP 只做策略记忆统计；历史重放回测物理延期到第二阶段 |

## 3. 目标

### 3.1 第一版目标

第一版要实现一个可日常使用的本机交易辅助系统：

1. 在网页里运行盘前筛选，查看候选池、Top10、Top5 和交易策略。
2. 将 Top5 或自选股票加入买入计划。
3. 用户在券商软件真实买入后，在网页中手动确认成交。
4. 系统根据成交记录生成持仓，并进入盯盘状态。
5. 交易时段内系统定时检查持仓，触发止盈、止损、移动止盈和风险提醒。
6. 支持手动记录卖出，形成完整交易闭环。
7. 保存每天 Top5 策略快照，用于最近 1 周、1 个月、1 年胜率统计。
8. 提供数据管理页面，手动分批同步 Tushare 历史数据，并展示数据缺口、限流状态和任务状态。

### 3.2 非目标

第一版不做以下内容：

- 不自动下单，不连接券商交易接口。
- 不部署云服务器。
- 不做账号、角色、权限体系。
- 不全量保存全 A 股分钟线。
- 不重写候选池策略、评分权重和买卖规则。
- 不把实时接口失败结果用历史数据库伪装。
- 不做历史重放回测和完整机构级回测平台。
- 不在 MVP 中保存历史分钟线。
- 不把 Windows 原生通知作为唯一提醒通道。

## 4. 总体架构

采用“前端页面 + FastAPI 后台 + service 适配层 + 双本地数据库”的架构。

```mermaid
flowchart LR
    UI["React/Vite 前端"]
    API["FastAPI 后台"]
    SVC["hot_stock_agent/services 服务层"]
    CORE["现有 hot_stock_agent 流程"]
    SQLITE["SQLite 业务账本"]
    DUCK["DuckDB 行情仓库"]
    TASK["本地任务调度"]
    NOTICE["网页 Toast / 声音 / 可选 Windows 通知"]

    UI --> API
    API --> SVC
    API --> SQLITE
    API --> DUCK
    API --> TASK
    TASK --> SVC
    SVC --> CORE
    SVC --> SQLITE
    SVC --> DUCK
    SVC --> NOTICE
```

### 4.1 前端职责

前端只负责展示、交互和用户确认，不直接读取本地文件，不直接调用现有脚本。

前端通过 API 获取：

- 今日市场状态。
- 盘前筛选结果。
- Top5 策略。
- 买入计划。
- 持仓和提醒。
- 回测统计。
- 数据同步状态。
- 任务日志。

### 4.2 后端职责

FastAPI 负责：

- 提供 REST API。
- 调用 service 层。
- 管理本地任务调度。
- 读写 SQLite 和 DuckDB。
- 返回结构化数据给前端。
- 记录任务状态和错误信息。

FastAPI 不应直接散落调用 `scripts/*.py`，也不应把 `output/reports` 当作主要数据接口。

长耗时接口必须使用异步任务模式。页面发起盘前筛选、历史数据同步、策略统计等操作时，API 立即返回 `task_id`，由后台任务执行，前端轮询任务状态。禁止让 HTTP 请求一直阻塞等待长流程结束。

### 4.3 service 层职责

新增 `hot_stock_agent/services/`，把现有能力封装成稳定 Python 接口：

- `PremarketService`：运行盘前流程，解析并保存筛选结果。
- `IntradayService`：运行盘中检查，生成盯盘结果。
- `TradingPlanService`：生成买入计划、确认成交、记录卖出。
- `PositionMonitorService`：检查持仓风险和离场条件。
- `DataSyncService`：同步 Tushare 历史数据到 DuckDB。
- `BacktestService`：MVP 只做策略记忆统计；历史重放回测只保留第二阶段设计，不在第一版实现。
- `NotificationService`：网页 Toast 和声音提醒为主，Windows 桌面通知为可选降级通道。
- `TaskService`：任务状态、定时任务、失败重试和运行日志。

service 层是 Antigravity 实现时最重要的边界。页面和 API 不应该知道现有脚本内部路径。

### 4.4 现有脚本兼容

第一版保留现有命令行入口，例如：

- `hot_stock_agent/scripts/run_premarket.py`
- `hot_stock_agent/scripts/run_intraday_check.py`
- 现有回测脚本和报告生成逻辑

service 层可以先调用现有 Python 函数，读取其结构化结果并入库。若现有脚本只有命令行入口，应优先做无损函数式提取，让核心逻辑能被 service 直接 import 调用。除临时兼容外，不建议长期通过 `subprocess` 调脚本。

### 4.5 存储和任务并发约束

DuckDB 是本机嵌入式分析库，适合行情仓库，但同一时间只有一个写入所有者。Web 化后必须避免多个 Python 进程同时写入 DuckDB。

强制约束：

- 所有 DuckDB 写入统一通过 `DuckDBStore` 或等价的存储封装执行。
- FastAPI 主进程内维护 DuckDB 连接和进程级写互斥锁。
- 历史数据同步、策略快照写入、回测统计写入都必须进入后台任务队列，不允许外部独立进程并发写 DuckDB。
- 页面重复点击同一类任务时，后端必须通过任务锁拒绝或复用已有任务。
- 命令行脚本如需保留，只能作为人工调试入口；Web 服务运行时不应让外部脚本并发写行情仓库。

SQLite 业务账本同样需要避免重复任务导致的业务状态冲突。`TaskService` 应提供任务级互斥能力，例如同一时间只允许一个 `premarket_run`、一个 `data_sync` 或一个 `strategy_memory_recompute` 运行。

## 5. 页面设计

### 5.1 今日工作台

用途：打开系统后的默认页面。

展示内容：

- 当前交易日。
- 大盘状态和市场权限。
- 最近一次盘前筛选状态。
- Top5 股票卡片。
- 当前持仓状态。
- 最新提醒。
- 今日任务运行情况。
- 数据缺口摘要。

关键操作：

- 运行盘前筛选。
- 运行盘中检查。
- 进入买入计划。
- 进入持仓盯盘。
- 查看任务失败原因。

### 5.2 盘前筛选页

用途：替代命令行盘前流程和 Markdown 报告查阅。

展示内容：

- 盘前流程运行状态。
- 候选池分层结果。
- Top10 和 Top5。
- 每只股票的评分维度、题材、风险、买入条件。
- 大盘和板块背景。
- 新闻和昨晚复盘摘要。
- 数据质量提示。

关键操作：

- 手动运行盘前流程。
- 查看单只股票详情。
- 将股票加入买入计划。
- 保存当天 Top5 策略快照。

### 5.3 买入计划页

用途：承接“系统建议怎么买”和“用户真实买入后确认”。

展示内容：

- 待执行买入计划。
- 建议买入区间。
- 触发条件。
- 止盈策略。
- 止损策略。
- 仓位建议。
- 计划失效条件。

关键操作：

- 从 Top5 创建买入计划。
- 手动新增买入计划。
- 标记计划放弃。
- 确认真实成交，录入成交价、数量、成交时间、备注。

确认成交后：

- 写入 `trades`。
- 生成或更新 `positions`。
- 启用持仓盯盘。
- 生成初始离场策略。

### 5.4 持仓盯盘页

用途：买入后告诉用户怎么离场。

展示内容：

- 当前持仓列表。
- 成本价、当前价、盈亏、持仓数量。
- 止损线、止盈线、移动止盈线。
- 风险状态：正常、关注、警戒、离场。
- 最新盘中检查结果。
- 触发过的提醒。
- 个股新闻和风险事件摘要。

关键操作：

- 手动运行持仓检查。
- 标记提醒已读。
- 手动记录卖出。
- 调整备注，但第一版不直接改策略权重。

### 5.5 回测中心

第一阶段：策略记忆统计。

展示内容：

- 每天 Top5 策略快照。
- 最近 1 周、1 个月、1 年胜率。
- 平均收益。
- 最大回撤。
- 1 日、3 日、5 日、10 日表现。
- 按主题、板块、市场环境、策略标签拆分统计。

第二阶段预留：历史重放回测。

该能力不进入 MVP 页面，只在文档和数据结构中预留。第二阶段展示内容：

- 指定历史区间。
- 指定策略版本。
- 模拟买入规则。
- 模拟卖出规则。
- Top5 / Top10 对比。
- 避免未来函数的数据可用性说明。

### 5.6 数据管理页

用途：让用户知道本地数据是否可靠。

展示内容：

- Tushare token 配置状态，不展示明文 token。
- 股票基础信息同步状态。
- 日线行情同步状态。
- 复权因子同步状态。
- daily_basic 同步状态。
- 重点池分钟线同步状态，第二阶段展示，MVP 仅显示“未启用”。
- 数据缺口报告。
- 接口失败记录。
- 最近同步时间。

关键操作：

- 手动启动首次同步。
- 手动补齐指定日期区间。
- 查看失败股票或失败日期。
- 重新运行失败任务。

## 6. 数据库设计

### 6.1 数据库分工

SQLite 用作业务账本，强调事务和操作记录：

- 买入计划。
- 成交记录。
- 持仓。
- 提醒。
- 任务日志。
- 系统配置。
- 策略快照索引。

DuckDB 用作行情和回测仓库，强调大表分析：

- 股票基础信息。
- 日线行情。
- 复权因子。
- daily_basic。
- 涨跌停。
- 资金流。
- 新闻摘要。
- 策略快照明细。
- 回测统计结果。

分钟线重点池属于第二阶段能力，MVP 不要求入库。MVP 的持仓盯盘优先使用实时行情接口，不用历史分钟线做实时替代。

### 6.2 SQLite 表建议

#### app_settings

保存本机系统配置。

字段建议：

- `key`
- `value`
- `updated_at`

敏感字段只保存状态或加密值，不在页面展示明文。

#### task_runs

记录所有后台任务。

字段建议：

- `id`
- `task_type`
- `task_name`
- `status`
- `started_at`
- `finished_at`
- `duration_ms`
- `progress_percent`
- `message`
- `locked_resource`
- `trigger_type`
- `error_message`
- `artifact_path`
- `created_at`

`status` 可取：

- `pending`
- `running`
- `success`
- `failed`
- `cancelled`

#### buy_plans

保存买入计划。

字段建议：

- `id`
- `trade_date`
- `ts_code`
- `name`
- `source`
- `source_snapshot_id`
- `plan_status`
- `entry_low`
- `entry_high`
- `entry_trigger`
- `take_profit_rule`
- `stop_loss_rule`
- `position_sizing`
- `risk_level`
- `strategy_reason`
- `invalid_condition`
- `expire_date`
- `created_at`
- `updated_at`

`plan_status` 可取：

- `planned`
- `confirmed`
- `cancelled`
- `expired`

#### trades

保存真实成交记录。

字段建议：

- `id`
- `plan_id`
- `ts_code`
- `name`
- `trade_date`
- `side`
- `price`
- `quantity`
- `amount`
- `trade_time`
- `fee`
- `note`
- `created_at`

`side` 可取：

- `buy`
- `sell`

#### positions

保存当前持仓状态。

字段建议：

- `id`
- `ts_code`
- `name`
- `status`
- `avg_cost`
- `cumulative_cost`
- `quantity`
- `remaining_quantity`
- `adj_factor_at_open`
- `latest_adj_factor`
- `opened_at`
- `closed_at`
- `realized_pnl`
- `unrealized_pnl`
- `latest_price`
- `latest_check_at`
- `exit_strategy_id`
- `created_at`
- `updated_at`

`status` 可取：

- `open`
- `partial_closed`
- `closed`

复权处理要求：

- 用户确认买入时，系统应记录开仓当日或成交时点可获得的 `adj_factor_at_open`。
- 持仓盯盘计算盈亏、止盈和止损时，若股票发生除权除息，应使用当前复权因子和开仓复权因子进行折算，避免把正常除权误判为跳水或跌破止损。
- 如果无法取得当前复权因子，系统应提示“复权数据缺失，离场提醒降级”，而不是直接触发强制离场提醒。

#### exit_strategies

保存离场策略。

字段建议：

- `id`
- `position_id`
- `stop_loss_price`
- `take_profit_price`
- `trailing_stop_rule`
- `time_stop_rule`
- `risk_notes`
- `created_at`
- `updated_at`

#### alerts

保存提醒记录。

字段建议：

- `id`
- `position_id`
- `ts_code`
- `alert_level`
- `alert_type`
- `message`
- `suggested_action`
- `trigger_price`
- `triggered_at`
- `is_read`
- `is_handled`
- `handled_at`

`alert_level` 可取：

- `info`
- `watch`
- `warning`
- `exit`

#### scheduler_jobs

保存本地定时任务配置。

字段建议：

- `id`
- `job_type`
- `cron_expr`
- `enabled`
- `last_run_at`
- `next_run_at`
- `created_at`
- `updated_at`

#### task_locks

保存后台任务互斥锁状态，防止重复提交和并发写库。

字段建议：

- `lock_name`
- `task_id`
- `status`
- `acquired_at`
- `expires_at`
- `released_at`

典型锁：

- `duckdb_write`
- `premarket_run`
- `data_sync`
- `strategy_memory_recompute`
- `position_monitor`

#### sync_progress

保存 Tushare 和其他历史数据源的同步断点。

字段建议：

- `id`
- `dataset`
- `ts_code`
- `start_date`
- `end_date`
- `last_success_date`
- `last_success_key`
- `status`
- `request_count`
- `last_error`
- `retry_after`
- `updated_at`

同步任务必须优先读取 `sync_progress`，支持用户中断后续跑。

### 6.3 DuckDB 表建议

#### stock_basic

股票基础信息。

字段建议：

- `ts_code`
- `symbol`
- `name`
- `area`
- `industry`
- `market`
- `list_date`
- `delist_date`
- `is_hs`
- `updated_at`

#### daily_quotes

日线行情。

字段建议：

- `trade_date`
- `ts_code`
- `open`
- `high`
- `low`
- `close`
- `open_qfq`
- `high_qfq`
- `low_qfq`
- `close_qfq`
- `pre_close`
- `change`
- `pct_chg`
- `vol`
- `amount`
- `source`
- `updated_at`

主键建议：`trade_date + ts_code`。

价格口径要求：

- 原始 OHLC 字段保留接口返回值。
- `_qfq` 字段保存前复权价格，用于策略记忆统计、图表和回测分析。
- `DataSyncService` 在同步日线和复权因子后应计算并写入 `_qfq` 字段，避免每次查询都动态关联复权因子。

#### adj_factors

复权因子。

字段建议：

- `trade_date`
- `ts_code`
- `adj_factor`
- `source`
- `updated_at`

#### daily_basic

每日基础指标。

字段建议：

- `trade_date`
- `ts_code`
- `turnover_rate`
- `turnover_rate_f`
- `volume_ratio`
- `pe`
- `pe_ttm`
- `pb`
- `ps`
- `ps_ttm`
- `dv_ratio`
- `dv_ttm`
- `total_share`
- `float_share`
- `free_share`
- `total_mv`
- `circ_mv`
- `source`
- `updated_at`

#### limit_prices

涨跌停和极值约束。

字段建议：

- `trade_date`
- `ts_code`
- `up_limit`
- `down_limit`
- `pre_close`
- `source`
- `updated_at`

#### minute_quotes_focus

重点池分钟线，第二阶段使用。MVP 不要求创建或填充该表。

字段建议：

- `trade_date`
- `trade_time`
- `ts_code`
- `open`
- `high`
- `low`
- `close`
- `vol`
- `amount`
- `source`
- `updated_at`

第二阶段只保存候选池、Top10、持仓、自选重点股的近 30-60 个交易日。MVP 的持仓盯盘只使用实时行情接口，不依赖该表。

#### concept_basic

板块和概念基础信息，供题材、板块和本地分析使用。

字段建议：

- `concept_code`
- `concept_name`
- `source`
- `concept_type`
- `updated_at`

#### stock_concept_map

股票和板块、概念映射。

字段建议：

- `ts_code`
- `concept_code`
- `concept_name`
- `source`
- `trade_date`
- `updated_at`

#### strategy_snapshots

每日策略快照。

字段建议：

- `snapshot_id`
- `trade_date`
- `strategy_version`
- `rank`
- `ts_code`
- `name`
- `total_score`
- `theme`
- `sector`
- `entry_plan`
- `take_profit_rule`
- `stop_loss_rule`
- `risk_flags`
- `market_context_json`
- `reason_json`
- `created_at`

#### strategy_outcomes

策略后续表现。

字段建议：

- `snapshot_id`
- `trade_date`
- `ts_code`
- `rank`
- `ret_1d`
- `ret_3d`
- `ret_5d`
- `ret_10d`
- `max_gain_10d`
- `max_drawdown_10d`
- `hit_take_profit`
- `hit_stop_loss`
- `computed_at`

#### backtest_runs

回测运行记录。

字段建议：

- `run_id`
- `run_type`
- `strategy_version`
- `start_date`
- `end_date`
- `status`
- `params_json`
- `summary_json`
- `created_at`
- `finished_at`

## 7. API 设计

API 路径建议以 `/api/v1` 开头。

### 7.1 系统和工作台

- `GET /api/v1/health`
- `GET /api/v1/dashboard/today`
- `GET /api/v1/tasks/recent`
- `GET /api/v1/tasks/{task_id}`
- `GET /api/v1/tasks/active-lock`

长耗时任务类 API 返回格式建议统一为：

```json
{
  "task_id": "string",
  "status": "pending",
  "message": "任务已提交"
}
```

前端根据 `task_id` 轮询 `GET /api/v1/tasks/{task_id}`，不得依赖长 HTTP 请求阻塞等待。

### 7.2 盘前筛选

- `POST /api/v1/premarket/run`
- `GET /api/v1/premarket/latest`
- `GET /api/v1/premarket/{trade_date}`
- `GET /api/v1/premarket/{trade_date}/top5`
- `POST /api/v1/premarket/{trade_date}/save-snapshot`

### 7.3 买入计划和成交

- `GET /api/v1/buy-plans`
- `POST /api/v1/buy-plans`
- `POST /api/v1/buy-plans/from-top5`
- `PATCH /api/v1/buy-plans/{plan_id}`
- `POST /api/v1/buy-plans/{plan_id}/confirm-buy`
- `POST /api/v1/buy-plans/{plan_id}/cancel`

### 7.4 持仓和提醒

- `GET /api/v1/positions`
- `GET /api/v1/positions/{position_id}`
- `POST /api/v1/positions/{position_id}/check`
- `POST /api/v1/positions/{position_id}/sell`
- `GET /api/v1/alerts`
- `POST /api/v1/alerts/{alert_id}/read`
- `POST /api/v1/alerts/{alert_id}/handled`
- `GET /api/v1/quotes/{ts_code}/klines?limit=30`

### 7.5 数据管理

- `GET /api/v1/data/status`
- `GET /api/v1/data/gaps`
- `POST /api/v1/data/test-connection`
- `POST /api/v1/data/sync/stock-basic`
- `POST /api/v1/data/sync/daily`
- `POST /api/v1/data/sync/daily-basic`
- `POST /api/v1/data/sync/adj-factor`
- `POST /api/v1/data/sync/minute-focus`，第二阶段接口，MVP 不实现真实同步

### 7.6 回测

- `GET /api/v1/backtest/strategy-memory/summary`
- `GET /api/v1/backtest/strategy-memory/daily`
- `POST /api/v1/backtest/strategy-memory/recompute`
- `GET /api/v1/backtest/runs`
- `GET /api/v1/backtest/runs/{run_id}`

第二阶段预留：

- `POST /api/v1/backtest/replay/run`

MVP 中不实现历史重放回测的真实执行，也不在页面暴露该入口。

## 8. 后台任务设计

第一版采用手动触发为主 + 本地定时任务为辅。

建议任务：

| 任务 | 触发方式 | 说明 |
|---|---|---|
| 历史数据同步 | 手动 | 首次大同步必须用户主动点击，支持暂停和续跑 |
| 数据缺口检查 | 定时 + 手动 | 轻量检查，不自动跑大同步 |
| 盘前筛选 | 手动 + 可选定时 | 默认可配置 9:20，但页面手动触发优先 |
| 盘中检查 | 手动 + 可选定时 | 默认可配置 10:00、10:30、13:30 |
| 持仓盯盘 | 定时 + 手动 | 交易时段每 1-3 分钟，实时接口失败时提醒降级 |
| 盘后复盘 | 手动 + 可选定时 | 默认可配置 15:30 |
| 策略表现计算 | 手动 | 可在收盘后或夜间运行 |

所有任务必须写入 `task_runs`，页面要能看到：

- 是否正在运行。
- 上次运行时间。
- 是否成功。
- 错误原因。
- 产物位置。
- 运行耗时。

任务执行规则：

- 盘前筛选、历史数据同步、策略统计、盘中检查等长任务必须异步执行。
- API 提交任务后立即返回 `task_id`。
- 同一资源的写任务必须通过 `task_locks` 串行化。
- 本地定时任务建议使用 APScheduler 或等价方案，但必须运行在 FastAPI 主进程内。
- 如果用户电脑休眠、关机或服务未启动，错过的定时任务不自动补跑大任务，只在页面显示“已错过/未执行”。
- 所有任务失败都必须保留 `error_message`，方便页面展示和后续追溯。

## 9. 数据同步规则

### 9.1 历史数据

历史数据可以优先使用本地数据库：

- 股票基础信息。
- 日线行情。
- 复权因子。
- daily_basic。
- 涨跌停价格。
- 历史资金流。
- 历史新闻摘要。

同步要求：

- 支持断点续跑。
- 记录同步进度。
- 记录失败日期和失败股票。
- 尊重 Tushare 接口额度。
- 不在页面展示 Tushare token 明文。

限流和断点要求：

- `DataSyncService` 必须内置速率限制器，按当前 Tushare token 的额度配置每分钟最大请求数。
- 遇到限频、网络错误、接口异常时，必须记录到 `sync_progress`，并采用可配置退避策略。
- 同步粒度建议按数据集、股票代码、日期区间切片，例如按月或按季度补齐。
- 首次近 3 年全 A 股同步必须由用户在页面手动启动，不允许服务启动后自动跑大任务。
- 后台轻量检查只生成数据缺口报告，不自动补齐大范围历史数据。
- 同步任务写 DuckDB 时必须持有 `duckdb_write` 锁。
- 页面应展示当前请求进度、已完成数量、失败数量、限流等待状态和下一次可重试时间。

MVP 不做历史分钟线同步。第二阶段如开启 `minute_quotes_focus`，也必须限制为候选池、Top10、持仓和自选重点股的近 30-60 个交易日。

### 9.2 实时数据

实时行情、盘中盯盘、持仓离场提醒必须使用实时接口或明确标记失败。

禁止：

- 实时接口失败后，用历史日线或历史分钟线冒充实时价格。
- 用昨日涨跌幅填充今日盘中承接。
- 用缓存数据生成“实时”离场提醒。

允许：

- 在实时接口失败时展示最近一次成功更新时间。
- 在页面提示“实时数据不可用，当前提醒暂停”。
- 使用历史库作为参考背景，但必须明确标记为历史背景。

实时盯盘使用实时行情接口。若实时价格不可用，持仓页应显示“实时数据不可用，盯盘提醒暂停或降级”，不能用 DuckDB 的历史日线、历史分钟线或昨日收盘价生成实时离场提醒。

## 10. 交易闭环设计

### 10.1 买入计划

买入计划来源：

- 盘前 Top5。
- 用户手动添加。
- 后续可来自回测或自选池。

买入计划必须包含：

- 股票代码和名称。
- 推荐买入区间。
- 触发条件。
- 止盈策略。
- 止损策略。
- 仓位建议。
- 风险说明。
- 计划失效条件。

### 10.2 成交确认

用户真实买入后，在页面点击“确认买入”，录入：

- 成交价格。
- 成交数量。
- 成交时间。
- 费用，可选。
- 备注，可选。

系统随后：

- 写入成交记录。
- 创建或更新持仓。
- 生成离场策略。
- 开始盯盘。
- 记录开仓复权因子 `adj_factor_at_open`，用于后续除权除息后的盈亏和止损折算。

如果成交确认时无法取得复权因子，系统仍可记录成交，但必须在持仓上标记“复权基准缺失”，后续离场提醒需要降级，并在页面显示数据风险。

### 10.3 离场提醒

提醒类型：

- 固定止损。
- 固定止盈。
- 移动止盈。
- 跌破关键价位。
- 放量跳水。
- 新闻风险。
- 市场环境恶化。
- 策略失效。

提醒动作：

- 网页 Toast 弹出。
- 声音提醒。
- 首页和持仓页展示。
- Windows 桌面通知，可选配置。
- 写入 `alerts`。

提醒不自动卖出。用户卖出后需要手动记录成交。

提醒优先级：

- 网页 Toast 和声音提醒是主通道。
- Windows 原生通知是辅助通道，默认可关闭。
- Windows 通知失败、被系统专注模式拦截或通知库异常时，不能影响持仓检查主流程。
- 所有提醒必须先入库，再尝试发送通知，确保事后可追溯。

## 11. 回测路线

### 11.1 第一阶段：策略记忆统计

每天保存 Top5 策略快照，后续计算：

- 1 日收益。
- 3 日收益。
- 5 日收益。
- 10 日收益。
- 最大上涨。
- 最大回撤。
- 是否触发止盈。
- 是否触发止损。

统计维度：

- 最近 1 周。
- 最近 1 个月。
- 最近 1 年。
- 按板块。
- 按题材。
- 按市场环境。
- 按策略标签。
- Top5 和 Top10 对比。

### 11.2 第二阶段：历史重放回测

历史重放必须严格避免未来函数：

- 只能使用当时已经可获得的数据。
- 新闻和复盘数据要按发布时间过滤。
- 日线回测和分钟线回测分开。
- 买入和卖出规则要版本化。
- 策略版本和参数要写入 `backtest_runs`。

MVP 物理切除历史重放回测，不实现真实运行入口，不在前端展示“历史重放”按钮。第一版只保留文档级设计和必要的数据表扩展空间。

## 12. Antigravity 实现建议

### 12.1 推荐目录结构

建议新增：

```text
hot_stock_agent/
  web/
    backend/
      app.py
      api/
      schemas/
      dependencies.py
    frontend/
      package.json
      src/
        pages/
        components/
        api/
        stores/
  services/
    premarket_service.py
    intraday_service.py
    trading_plan_service.py
    position_monitor_service.py
    data_sync_service.py
    backtest_service.py
    notification_service.py
    task_service.py
  storage/
    sqlite_store.py
    duckdb_store.py
    migrations/
```

如果 Antigravity 认为前端应放在仓库根目录，也可以使用：

```text
web/
  backend/
  frontend/
```

但需要保证 `hot_stock_agent` 核心包仍然可被后端稳定 import。

### 12.2 实现顺序

建议分阶段实现：

0. 先修复 V3.19/V3.19.1 盘中成交额核心承接分桶问题。
1. 建立 FastAPI + React/Vite 骨架。
2. 建立 SQLite 和 DuckDB 初始化，包含 DuckDB 写互斥封装。
3. 实现任务日志、任务锁、健康检查和异步任务提交。
4. 实现盘前筛选 service 适配和页面展示。
5. 实现买入计划和成交确认，包含 `adj_factor_at_open`。
6. 实现持仓盯盘和网页 Toast/声音提醒，Windows 通知作为可选项。
7. 实现 Tushare 历史数据同步状态页、连通性测试、限流和断点续跑。
8. 实现策略记忆统计回测。
9. 第二阶段再考虑分钟线入库和历史重放回测。

### 12.3 前置风险

当前 V3.19/V3.19.1 仍有一个已发现的盘中承接边界风险：

- 当盘中实时行情只返回原始 rank 6-10，而 rank 1-5 缺失时，当前逻辑可能把 rank 6-10 压缩进 Top1-5 汇总，导致“成交额核心承接”结论偏差。

Antigravity 在实现 Web 系统前，应先修复这个问题，或者在 Web 项目第一阶段把它列为前置修复任务。

## 13. 验收标准

第一版完成后，至少满足以下验收条件：

1. 本机启动后端服务和前端服务，浏览器可访问。
2. 首页能展示今日工作台和任务状态。
3. 页面可手动运行盘前筛选，并展示 Top5。
4. Top5 可以生成买入计划。
5. 用户可以手动确认买入，系统生成持仓。
6. 持仓页可以展示成本、当前价、盈亏和离场策略。
7. 持仓检查可以触发网页 Toast 和声音提醒；Windows 通知开启时可触发，关闭或失败时不影响主流程。
8. 用户可以手动记录卖出，持仓状态正确关闭。
9. 数据管理页可展示 Tushare 同步状态和数据缺口。
10. 历史数据同步支持限流、断点、续跑和错误记录。
11. 回测中心可以展示策略记忆统计。
12. 实时接口失败时，页面明确显示失败，不使用历史数据伪装实时结果。
13. 所有后台任务都能在任务日志中追溯。
14. 同类长任务重复提交时，后端能通过任务锁拒绝或复用任务。
15. DuckDB 写入只能通过后端统一存储封装执行，不能由多个进程并发写库。
16. 相关测试通过，包括 API、service、数据库和关键交易闭环测试。

## 14. 测试建议

Antigravity 实现时建议至少覆盖：

- SQLite 表初始化测试。
- DuckDB 表初始化测试。
- DuckDB 写互斥和任务锁测试。
- 盘前 service 适配测试。
- 买入计划创建测试。
- 成交确认生成持仓测试，覆盖 `adj_factor_at_open`。
- 卖出记录关闭持仓测试。
- 提醒入库测试。
- Windows 通知失败不影响网页提醒和持仓检查测试。
- 实时接口失败不回退历史伪装测试。
- Tushare 限流、断点续跑和失败恢复测试。
- 任务失败日志测试。
- 策略记忆统计测试。
- 历史重放回测入口在 MVP 不暴露测试。
- API 路由 smoke test。
- 前端关键页面 smoke test。

## 15. 交接说明

这份设计是第一版 Web 系统的边界文档。Antigravity 实现时应遵守：

- 先保持现有 `hot_stock_agent` 策略逻辑不变。
- 新 Web 层通过 service 适配现有流程。
- 数据库和 API 先服务交易闭环，不做过度平台化。
- MVP 只做策略记忆统计，不做历史重放回测。
- MVP 不做历史分钟线入库。
- DuckDB 写入必须由 FastAPI 主进程内统一调度。
- 任何策略权重、买卖规则、候选池规则修改，都需要另写中文设计文档。
- 实时数据失败必须显式失败，不允许本地历史数据伪装。
