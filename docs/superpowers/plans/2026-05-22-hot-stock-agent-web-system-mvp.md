> **给执行代理：** 必须使用 `superpowers:subagent-driven-development`（推荐）或 `superpowers:executing-plans` 按任务执行此计划。步骤使用 checkbox（`- [ ]`）跟踪状态。任何功能修改或偏离必须先提交设计审核。

# Hot Stock Agent Web MVP 落地实施计划 (2026-05-22) - v3修订版

本计划旨在从零构建一个安全、稳健的本机个人交易辅助系统，在不破坏现有 `hot_stock_agent` 策略精度的前提下，实现从盘前筛选、买入计划、成交入库、持仓盯盘到前向表现复盘的交易辅助全闭环。

---

## 任务状态图

```mermaid
stateDiagram-v2
    [*] --> PremarketRun: 盘前筛选
    PremarketRun --> CreateBuyPlan: 挑选 Top5 生成买入计划
    CreateBuyPlan --> ConfirmBuy: 真实买入手动确认成交
    ConfirmBuy --> PositionMonitor: 生成持仓并高频盯盘
    PositionMonitor --> ExitAlert: 触发止盈止损/跳水等离场提醒
    PositionMonitor --> ManualSell: 手动记录卖出
    ManualSell --> ClosedPosition: 关仓并记录实盈亏
    ClosedPosition --> StrategyMemory: 存入快照进行策略前向统计
```

---

## 阶段 0: 前置风险点修复

在开启 Web 工程前，优先解决现有系统 V3.19/V3.19.1 中已知的成交额核心承接分桶计算隐患。

- [x] **Task 0.1: 验证并固化成交额核心 rank 分桶修复**
  - **描述：** 当盘中实时个股数据缺失 rank 1-5 而只包含 rank 6-10 时，现有逻辑可能把 6-10 压缩到 1-5 汇总。
  - **定位：** 核心计算逻辑在 `hot_stock_agent/analysis/turnover_leaders.py`，盘中组装在 `hot_stock_agent/scripts/run_intraday_check.py`。
  - **实现：** 验证已有的 rank 分桶修复逻辑是否完美覆盖该边界，不改动无关联的 `signal_processor` 模块。
  - **验证：** 运行 `pytest hot_stock_agent/tests/test_v319_turnover_leaders.py` 并增加断言，确保在此类 rank 缺失场景下分桶数据不被错误压缩。

---

## 阶段 1: 前后端骨架与双数据库初始化

建立 FastAPI 与 React 前后端脚手架，以及基于 SQLite 与 DuckDB 的双本地存储引擎。

- [x] **Task 1.1: 统一前后端目录与单实例启动与崩溃恢复机制**
  - **目标：** 创建 `hot_stock_agent/web/backend` 和 `hot_stock_agent/web/frontend` 目录。
  - **要求：**
    - 后端使用 FastAPI，配置 `app.py`、路由包和 CORS 中间件（允许 localhost 访问）。
    - 前端使用 React + Vite 并在 `hot_stock_agent/web/frontend` 下初始化。
    - 启动脚本统一放置在 `hot_stock_agent/web/run_system.py`，支持一键拉起前后端。
    - **单实例保护：** 后端在启动时必须检查 `web_server.pid` 并尝试绑定专属端口。如果端口被占用或 PID 进程存活，直接拒绝启动并给出友好提示。
    - **崩溃恢复垃圾回收 (Startup GC)：** 后端服务在启动初始化（lifespan/startup）时，**必须执行垃圾清理**：扫描 `task_locks` 表，强制清除所有遗留的历史锁（stale locks）；同时将 `task_runs` 表中状态仍为 `running` / `pending` 的所有僵尸任务，其状态强制标记为 `failed/interrupted`，彻底防止进程异常退出后系统永久卡死。

- [x] **Task 1.2: SQLite 业务账本表结构与迁移脚本**
  - **目标：** 创建 `hot_stock_agent/storage/sqlite_store.py` 并自动执行表初始化。
  - **要求：**
    - 创建表：`app_settings`（配置）、`task_runs`（任务运行日志）、`task_locks`（任务互斥锁）、`buy_plans`（买入计划）、`trades`（成交明细）、`positions`（持仓表）、`exit_strategies`（离场策略）、`alerts`（警报表）、`scheduler_jobs` (定时配置)、`sync_progress`（同步断点）。
    - SQLite 持仓表 `positions` 必须包含 `adj_factor_at_open`（开仓复权因子）字段。
  - **验证：** 编写单元测试，验证各表的创建与数据插入正确性。

- [x] **Task 1.3: DuckDB 行情仓库初始化与多进程写锁保护**
  - **目标：** 创建 `hot_stock_agent/storage/duckdb_store.py`。
  - **要求：**
    - **单进程写锁：** 采用单例模式维护全局唯一的 DuckDB 连接，并使用 `threading.Lock` 保护多线程写操作。
    - **多进程保护：** 在 `duckdb_store.py` 中引入基于旁路锁文件（如 `.duckdb.lock`）或 PID 检测的锁机制。当 Web 服务运行时，写入操作获取旁路锁文件锁。同时，修改现有的外部命令行同步脚本：若检测到 Web 服务正在运行（或旁路锁被占用），外部脚本写入操作必须被拦截并安全拒绝（或转为只读），严禁多进程并发争写行情仓库。
    - 初始化表：`stock_basic`（基本信息）、`daily_quotes`（日线价格，含 `_qfq` 前复权价格字段）、`adj_factors`（复权因子）、`daily_basic`（每日指标）、`limit_prices`（涨跌停）、`concept_basic`（概念）、`stock_concept_map`（概念映射）、`strategy_snapshots`（快照表）、`strategy_outcomes`（收益表现表）。
  - **验证：** 编写测试用例，模拟另一个独立进程在 Web 启动时强行写入 DuckDB，验证系统能安全拦截并触发锁报错。

---

## 阶段 2: 任务中心与后台 TaskRunner 框架 (TaskRunner & SQLite State)

实现健壮的进程内任务队列（TaskRunner）、暂停/恢复、含有过期时间与心跳的崩溃自愈任务锁。

- [x] **Task 2.1: 过期自愈锁与并发控制**
  - **目标：** 在 `TaskService` 中完成带自愈能力的任务锁控制。
  - **要求：**
    - `task_locks` 表必须包含 `lock_name`、`task_id`、`acquired_at`、`expires_at` (过期时间戳) 以及 `last_heartbeat_at`。
    - 提供 `acquire_lock(lock_name, task_id, ttl_seconds)`。如果锁已被占用，但当前系统时间已超过锁的 `expires_at` 且已持续 3 个心跳周期无活跃 `last_heartbeat_at` 更新，则**视为 Stale 锁并自动执行抢占清除**，确保系统在运行时具备极佳的自我恢复能力。
    - 运行中的长任务（如数据同步）必须每隔 10-30 秒由执行线程/协程定期发送心跳更新 `last_heartbeat_at` 和延长 `expires_at`。
    - 在 API 中实现 `GET /api/v1/tasks/active-lock` 供前端查询。

- [x] **Task 2.2: 进程内 TaskRunner 与暂停/恢复控制**
  - **目标：** 实现非阻塞且可控的任务运行核心。
  - **要求：**
    - **TaskRunner 机制：** 自研轻量级 `TaskRunner`（基于协程或线程池），不单独使用无法停止的 `BackgroundTasks`。
    - **暂停与恢复：** `DataSyncService` 等长同步任务必须分批次（如按批/按股票代码）分段执行。在每一批数据同步前，必须检测 SQLite 中该任务的 `status` 是否被更新为 `cancelled`。若是，则立即安全退出，实现优雅的“暂停”；通过 `sync_progress` 保存的同步断点，再次启动时自动在断点处恢复运行。
    - **轮询日志机制：** 后台任务将实时日志逐行写入 SQLite `task_runs` 的日志字段中。前端通过每隔 1-2 秒轮询 `GET /api/v1/tasks/{task_id}` 获取任务最新状态、百分比进度（0-100%）与追加日志。 MVP 阶段不使用 SSE 或 WebSocket。

---

## 阶段 3: 盘前筛选服务适配与页面展示

将现有盘前命令行工具彻底打包为 Web 化的 Service 适配层，并在网页端优雅呈现。

- [x] **Task 3.1: 盘前筛选适配器 `PremarketService` 开发**
  - **要求：**
    - 对 `run_premarket.py` 进行无损函数式提取，将业务计算逻辑和 CLI 交互分离，保证可被 Web 服务稳定 import。
    - `PremarketService.run()` 执行完成后，将当天的候选池分层结果、Top10、Top5 评分明细、个股题材及买入触发条件完整写入 DuckDB 的 `strategy_snapshots` 表，并在 SQLite 中记录快照索引。
    - 在实时行情拉取失败时，不允许从本地历史中读取昨日快照冒充今日盘前，须抛出明确异常。

- [x] **Task 3.2: 首页今日工作台与盘前筛选前端页面**
  - **目标：** 使用 React + Vanilla CSS 实现精美的 UI。
  - **要求：**
    - 首页（工作台）：展示今日交易日历、大盘权限状态、最近一次盘前筛选状态以及持仓概览。
    - 盘前筛选页：提供“一键运行盘前筛选”按钮，运行中轮询展示百分比进度和日志输出；运行完成后，以表格与卡片方式展示 A/B/C 层候选池及 Top5，展示题材优势与买入区间。

---

## 阶段 4: 交易闭环 (买入计划、成交确认与持仓盯盘)

实现从计划生成、手动成交录入到交易时段高频盯盘、除权平滑折算的业务闭环。

- [x] **Task 4.1: 买入计划与成交确认 API & 弹性复权基准获取**
  - **要求：**
    - `TradingPlanService` 支持从盘前 Top5 一键克隆为 `buy_plans`（初始状态为 `planned`），或手动创建计划。
    - 实现 `confirm_buy` API：用户录入成交价格、数量、成交时间后，将计划流转为 `confirmed`，同时在 SQLite `trades` 写入买入成交明细，并在 `positions` 中创建开仓记录。
    - **弹性复权因子获取：** 开仓确认时，Service 尝试获取**成交当日及以前（`trade_date <= 成交日`）最新可用**的复权因子作为基准，记录到 `adj_factor_at_open` 中，并冗余记录其计算基准日期 `adj_factor_basis_date`。不强求“必须取成交当日”，防范当日因子缺失导致不可录入。如果该股历史无任何因子，才标记“复权基准缺失”，提醒降级。

- [ ] **Task 4.2: 盘中盯盘 `PositionMonitorService` 与除权平滑**
  - **要求：**
    - 盯盘逻辑必须使用**实时股票行情接口**。
    - 每次盯盘获取个股最新价后，比对当前复权因子与 `adj_factor_at_open`。如果发生除权，**必须对股价和止盈止损条件进行同等比例折算**。
    - 判定条件：固定止损、固定止盈、移动止盈、盘中放量跳水判定。
    - 触发后，将警报写入 SQLite `alerts` 表。

- [ ] **Task 4.3: 提醒降级与多通道发送**
  - **要求：**
    - `NotificationService` 提供网页内 Toast 强提醒（前端 React-Toastify）、声音警报（前端播放 Audio 警报声）以及可选的 Windows 桌面通知。
    - 采用“网页弹窗 + 声音为主，桌面通知为辅”的策略。若桌面通知模块（win10toast）报错或被系统拦截，必须通过 `try-except` 捕获异常，决不能中断持仓盯盘的主循环。
    - 如果复权数据缺失，或者实时行情接口由于限频中断，持仓页应显示明显的“提醒降级”警报。

- [x] **Task 4.4: 卖出确认与持仓关闭**
  - **要求：**
    - 提供手动录入卖出成交（`side = sell`）功能，支持部分平仓与全平仓。
    - 全平仓后，计算实际盈亏写入持仓记录的 `realized_pnl` 并更新 `status = closed`。

---

## 阶段 5: Tushare 历史数据同步管理

提供高可用的断点续传历史同步页面，支持手动灵活配置限流参数。

- [ ] **Task 5.1: 增量同步断点续跑开发 (`DataSyncService`)**
  - **要求：**
    - **限流可配置：** 不假设能从接口自动读取额度，改为支持用户在数据管理页面手动配置**速率上限（QPM / 每分钟最大请求次数）**以保护账户。
    - 每次开始同步前，读取 `sync_progress` 检查未完成切片。
    - 接口连通性测试（`POST /api/v1/data/test-connection`）仅验证 token 的连通性和 API 状态是否正常。
    - 同步完成后，由 DuckDB 主进程写锁自动将数据计算为前复权格式写入 `daily_quotes`。

- [ ] **Task 5.2: 数据管理前端页面**
  - **要求：**
    - 展示近 3 年全 A 股日线、复权因子、daily_basic 的缺失天数（缺口图表）。
    - 提供“一键补齐缺口”与“暂停/恢复同步”按钮。
    - 以轮询方式展示同步速度、已完成百分比、失败股票和限流等待状态。

---

## 阶段 6: 策略记忆统计 (前向表现回测与时间窗口判定)

计算历史 Top5 快照在未来 1、3、5、10 日的收益表现，呈现多维度胜率分析。

- [ ] **Task 6.1: 快照收益统计与未走完观察窗口的动态处理**
  - **要求：**
    - 夜间或盘后手动触发 `BacktestService.recompute_strategy_memory()`。
    - 服务自动读取历史 `strategy_snapshots` 记录。
    - **时间窗口弹性处理：** 比对历史快照日期距离当前可用的最大行情日。若**未来交易日不足 10 日**（即 10d 观察窗口尚未走完），将对应的 10d 表现字段记录为 `pending`（或未定状态）。
    - **严禁数据污染：** 严禁将未走完的窗口收益率默认为 0% 或计为失败。在计算历史胜率与最大回撤统计时，**必须动态排除尚处于 pending 状态的记录**，确保综合表现数据的真实有效性。
    - 只有当窗口完全走完时，才将其转为真实核算状态。
    - 计算未来表现并完整写入 `strategy_outcomes` 表。

- [ ] **Task 6.2: 回测中心前端统计展示**
  - **要求：**
    - 展示策略最近 1 周、1 个月、1 年的综合胜率与平均收益。
    - 支持按题材（Theme）、板块（Sector）、市场环境（大盘权限偏好）、以及策略参数标签进行归因分析。
    - MVP 回测中心物理屏蔽“历史重放回测”按钮。

---

## 阶段 7: 端到端联合验证与测试基线

确保系统各项功能在极限数据环境与并发环境下完全正确。

- [ ] **Task 7.1: 双库并发、崩溃锁自愈与并发写锁测试**
  - **目标：** 模拟 10 个线程同时向 DuckDB 写入，验证写锁正常竞争，不报错。
  - **目标：** 模拟第二个独立进程尝试写 DuckDB，验证系统能成功拦截并抛出多进程写锁冲突异常。
  - **目标：** 模拟任务崩溃后僵尸锁遗留，人工触发 `Startup GC` 或等待 TTL 过期后，验证系统是否能自动抢占并清除 Stale 锁完成自愈。
  - **目标：** 模拟用户连续点击盘前筛选 5 次，验证后 4 次请求被 `premarket_run` 任务锁拒绝（返回 409）。

- [ ] **Task 7.2: 离场提醒除权折算与提醒降级测试**
  - **目标：** 模拟一只股票以 10 元买入，设定 9 元止损（10%）。盘中同步发生“10送10”复权因子翻倍，股价除权变为 5 元。验证盯盘服务能自动折算止损线为 4.5 元，不误报。
  - **目标：** 模拟实时行情网关闪断，验证系统能平滑降级并在前端显示“数据中断，提醒挂起”，不抛异常崩溃。

---

## 验收清单 (Acceptance Checklist)

1. [ ] **一键双开测试**：运行 `python hot_stock_agent/web/run_system.py` 可一键拉起前后端，并在浏览器正常访问。
2. [ ] **崩溃锁自愈与单实例保护**：强杀服务后，在 `task_locks` 中故意伪造未释放的历史锁，再次拉起服务时验证 `Startup GC` 能将其自动清理，状态标记为失败且系统不发生挂起卡死；多实例启动冲突可优雅拦截。
3. [ ] **弹性复权因子获取**：用户确认买入时，若当日复权因子未同步，系统可无感使用 `成交日之前最新可用` 因子录入并保存 `adj_factor_basis_date`，不发生卡死中断。
4. [ ] **观察窗口 pending 排除**：最近 3 天生成的 Top5 记录在进行策略记忆统计时，未来 5d/10d 字段被正确保存为 `pending`。在前端大盘胜率统计中，该部分数据被成功动态排除，综合胜率未受到 0% 污染。
5. [ ] **限流与断点同步控制**：数据同步中途点击“暂停”，验证当前批次执行完后系统能安全停止；点击“继续”时能够从 SQLite `sync_progress` 记录的断点续跑。同时，QPM 能精准遵守用户在页面上配置的限速阈值。
6. [ ] **轮询日志流**：在同步或运行盘前流程时，前端能通过 1-2 秒的高频轮询实时追加日志显示。
7. [ ] **双数据库并发读写**：双库并发多线程读写无任何崩溃与锁死。
