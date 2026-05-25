# Hot Stock Agent Web P3 持仓盯盘闭环 Implementation Plan

> For agentic workers: REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` or `superpowers:executing-plans` to implement this plan task-by-task. 每完成一个任务都要更新本文件的复选框，并在最终报告中列出修改文件、验证命令和未完成风险。

## Goal

实现 P3 持仓盯盘闭环：用户从 P2 买入计划确认买入后，系统生成持仓和离场策略；盯盘服务使用实时行情评估止损、止盈、移动止盈和行情失联；Web 页面展示持仓、离场纪律和提醒；用户手动记录卖出。系统只做分析、提醒和风控，不自动下单。

## Architecture

P3 在现有 Web 系统上增量实现：

1. 后端继续使用 FastAPI。
2. 业务状态继续写 SQLite。
3. 日线、历史行情等仍按现有 DuckDB 设计处理。
4. P3 MVP 优先不新增表，复用 `positions`、`trades`、`buy_plans`、`exit_strategies`、`alerts`。
5. 新增纯逻辑规则引擎 `ExitSignalEngine`，避免把止损止盈规则散落在 API 和页面中。
6. `PositionMonitorService` 改为读取 `exit_strategies`，不再只依赖硬编码阈值。

## Hard Boundaries

1. 不自动下单，不接券商交易 API。
2. 不改变候选池策略、评分权重、Top3/备选4-10/观察11-20 交易边界。
3. 不在实时行情失败时使用本地历史行情伪装实时价格。
4. 不把自然语言策略自动解析成交易指令。
5. 不删除或回滚用户已有改动。
6. 不把业务状态写回 Markdown。

## Reference Documents

实现前必须读取：

1. `D:\claude_project\hot_stock_agent\CONTEXT_INDEX.md`
2. `D:\claude_project\docs\superpowers\specs\2026-05-25-hot-stock-agent-web-p3-position-monitor-design.md`
3. `D:\claude_project\docs\superpowers\specs\2026-05-22-hot-stock-agent-web-db-first-design.md`
4. `D:\claude_project\docs\superpowers\reports\2026-05-24-hot-stock-agent-web-p2-acceptance.md`

不要默认通读 `hot_stock_agent\data`、`hot_stock_agent\output`、`hot_stock_agent\logs`。

## Success Criteria

1. 确认买入后同时生成 `positions` 和 `exit_strategies`。
2. `ExitSignalEngine` 有独立单元测试覆盖止损、目标止盈、移动止盈启动、移动止盈回撤。
3. 盯盘服务实时行情成功时更新持仓价格和浮盈浮亏。
4. 盯盘服务实时行情失败时只写降级提醒，不使用本地历史行情替代。
5. 新增持仓仪表盘 API，能返回持仓、离场策略、最新提醒和未读提醒数。
6. Web 页面能展示持仓盯盘、离场纪律、提醒状态，并支持编辑离场策略。
7. 用户仍然只能手动确认买入和记录卖出。
8. P2 相关测试不回退。
9. 前端 `npm run lint` 和 `npm run build` 通过。

## Tasks

### P3-0 读取上下文并冻结范围

- [ ] 读取 `CONTEXT_INDEX.md` 和 P3 设计文档。
- [ ] 确认本次只做 P3 持仓盯盘闭环。
- [ ] 运行一次 `git status --short`，记录工作区已有改动，不回滚无关文件。

### P3-1 为确认买入创建离场策略写失败测试

- [ ] 新增测试文件：

```text
D:\claude_project\hot_stock_agent\tests\test_web_p3_exit_strategy.py
```

- [ ] 测试场景：
  1. 准备一个 `planned` 状态的 `buy_plans`。
  2. 调用 `POST /api/v1/trading/confirm_buy`。
  3. 断言返回成功。
  4. 查询 `positions`，确认持仓创建。
  5. 查询 `exit_strategies`，确认同一 `position_id` 策略创建。
  6. 再次调用策略补齐逻辑，确认幂等，不重复创建。

- [ ] 先运行测试，确认失败来自“尚未创建 exit_strategies”，而不是测试夹具错误。

验证命令：

```powershell
python -m pytest hot_stock_agent/tests/test_web_p3_exit_strategy.py -q
```

### P3-2 实现 ExitStrategyService

- [ ] 新增文件：

```text
D:\claude_project\hot_stock_agent\services\exit_strategy_service.py
```

- [ ] 实现函数：
  1. `ensure_exit_strategy_for_position(conn, position_id, defaults=None)`
  2. `get_exit_strategy(conn, position_id)`
  3. `update_exit_strategy(conn, position_id, payload)`
  4. `update_exit_strategy_runtime_state(conn, position_id, updates)`

- [ ] 修改：

```text
D:\claude_project\hot_stock_agent\web\backend\app.py
```

在 `confirm_buy` 成功创建 `positions` 后调用 `ensure_exit_strategy_for_position`。

- [ ] 注意：
  1. 函数必须幂等。
  2. 不要解析自然语言买卖策略。
  3. 如果买入计划没有结构化止损止盈字段，使用数据库默认值。

验证命令：

```powershell
python -m pytest hot_stock_agent/tests/test_web_p3_exit_strategy.py -q
```

### P3-3 实现 ExitSignalEngine 并写纯逻辑测试

- [ ] 新增文件：

```text
D:\claude_project\hot_stock_agent\services\exit_signal_engine.py
```

- [ ] 新增测试文件：

```text
D:\claude_project\hot_stock_agent\tests\test_exit_signal_engine.py
```

- [ ] 引擎接口建议：

```python
def evaluate_exit_signals(position: dict, strategy: dict, current_price: float, now=None) -> tuple[list[dict], dict]:
    ...
```

- [ ] 覆盖测试：
  1. 成本价 10，当前价 9.5，`stop_loss_pct=-5`，触发 `stop_loss`。
  2. 成本价 10，当前价 11，`target_profit_pct=10`，触发 `take_profit`。
  3. 成本价 10，当前价 10.6，`trailing_trigger_pct=5`，首次触发 `trailing_activated`，并更新最高价和最高收益。
  4. 已激活移动止盈，最高收益 8%，当前收益 6%，`trailing_drawdown_pct=1.5`，触发 `trailing_exit_warning`。
  5. 当前价小幅波动但未触发任何规则，返回空信号。

- [ ] 输出信号字段至少包含：
  1. `alert_type`
  2. `severity`
  3. `message`
  4. `return_pct`

验证命令：

```powershell
python -m pytest hot_stock_agent/tests/test_exit_signal_engine.py -q
```

### P3-4 改造 PositionMonitorService

- [ ] 修改文件：

```text
D:\claude_project\hot_stock_agent\services\position_monitor_service.py
```

- [ ] 改造要点：
  1. 查询打开中持仓。
  2. 拉取实时行情。
  3. 实时行情失败时写入 `connection_lost` 提醒并返回，不读取本地历史行情。
  4. 为每个持仓读取或补齐 `exit_strategies`。
  5. 调用 `evaluate_exit_signals`。
  6. 更新 `positions.current_price`、`current_value`、`unrealized_pnl`。
  7. 更新 `exit_strategies` 运行态字段。
  8. 写入 `alerts`，复用现有去重节流。

- [ ] 新增测试文件：

```text
D:\claude_project\hot_stock_agent\tests\test_web_p3_position_monitor.py
```

- [ ] 测试场景：
  1. monkeypatch 实时行情为确定价格，验证止盈提醒写入。
  2. monkeypatch 实时行情失败，验证只写 `connection_lost`，不更新当前价。
  3. 验证移动止盈运行态字段被更新。

验证命令：

```powershell
python -m pytest hot_stock_agent/tests/test_web_p3_position_monitor.py -q
```

### P3-5 新增持仓仪表盘 API 和策略编辑 API

- [ ] 修改文件：

```text
D:\claude_project\hot_stock_agent\web\backend\app.py
```

- [ ] 新增接口：

```http
GET /api/v1/trading/position-dashboard?status=open
POST /api/v1/trading/positions/{position_id}/exit-strategy
POST /api/v1/trading/monitor/run-once
```

- [ ] `position-dashboard` 返回：
  1. `data_status`
  2. `generated_at`
  3. `positions[]`
  4. 每个元素包含 `position`、`source`、`exit_strategy`、`latest_alert`、`unread_alert_count`

- [ ] `exit-strategy` 校验：
  1. `position_id` 存在且未关闭。
  2. `stop_loss_pct < 0`
  3. `target_profit_pct > 0`
  4. `trailing_trigger_pct > 0`
  5. `trailing_drawdown_pct > 0`

- [ ] `monitor/run-once`：
  1. 调用 `PositionMonitorService.monitor_positions()`。
  2. 返回本次检查数量、行情数量、提醒数量和错误列表。
  3. 实时失败时返回 `data_status=degraded`。

- [ ] 新增测试文件：

```text
D:\claude_project\hot_stock_agent\tests\test_web_p3_position_dashboard.py
```

验证命令：

```powershell
python -m pytest hot_stock_agent/tests/test_web_p3_position_dashboard.py -q
```

### P3-6 前端接入持仓盯盘页面

- [ ] 修改文件：

```text
D:\claude_project\hot_stock_agent\web\frontend\src\App.jsx
```

- [ ] 页面要求：
  1. 在现有交易台或持仓区域展示持仓盯盘，不新建无关首页。
  2. 展示持仓数量、总浮盈浮亏、最新盯盘时间、数据状态。
  3. 每个持仓展示成本价、当前价、浮盈浮亏、来源分层、最新提醒。
  4. 展示离场纪律：固定止损、目标止盈、移动止盈启动、移动止盈回撤、最高收益、人工纪律文本。
  5. 支持编辑单个持仓的离场策略。
  6. 支持点击“刷新盯盘”调用 `monitor/run-once`。
  7. 保留已有确认买入、记录卖出、提醒已读逻辑。

- [ ] 不允许：
  1. 页面出现自动下单入口。
  2. 观察池股票出现可交易按钮。
  3. 实时失败时显示旧价为“实时正常”。

验证命令：

```powershell
Set-Location hot_stock_agent/web/frontend
npm run lint
npm run build
```

### P3-7 回归验证

- [ ] 运行 P3 新增测试：

```powershell
python -m pytest hot_stock_agent/tests/test_web_p3_exit_strategy.py hot_stock_agent/tests/test_exit_signal_engine.py hot_stock_agent/tests/test_web_p3_position_monitor.py hot_stock_agent/tests/test_web_p3_position_dashboard.py -q
```

- [ ] 运行 P2 关键回归：

```powershell
python -m pytest hot_stock_agent/tests/test_web_p2_premarket_decision.py hot_stock_agent/tests/test_web_p2_trading_confirm.py hot_stock_agent/tests/test_duckdb_store.py -q
```

- [ ] 如果时间允许，运行全量测试：

```powershell
python -m pytest hot_stock_agent/tests -q
```

- [ ] 前端验证：

```powershell
Set-Location hot_stock_agent/web/frontend
npm run lint
npm run build
```

### P3-8 浏览器验收

用户会启动前后端服务。不要另开服务，除非用户明确要求。

验收页面：

```text
http://localhost:5174
```

浏览器验收项：

1. 能看到 P2 盘前/盘后决策结果，P2 页面未回退。
2. 买入计划确认买入后，持仓区出现新持仓。
3. 新持仓展示离场纪律。
4. 点击刷新盯盘后，数据状态和最新提醒更新。
5. 修改离场策略后，刷新页面仍保留。
6. 记录卖出后，持仓数量和状态正确变化。
7. 观察池仍然不能交易。
8. 浏览器控制台无明显错误。

### P3-9 输出中文完成报告

- [ ] 新增完成报告：

```text
D:\claude_project\docs\superpowers\reports\2026-05-25-hot-stock-agent-web-p3-position-monitor-completion.md
```

报告必须包含：

1. 修改文件清单。
2. 新增接口清单。
3. 数据库表和字段使用说明。
4. 已运行验证命令和结果。
5. 未验证风险。
6. 是否影响 P2 盘前预测页面。
7. 是否存在自动下单能力，答案必须为“否”。

## Final Verification Checklist

- [ ] P3 新增测试通过。
- [ ] P2 关键回归通过。
- [ ] 前端 lint/build 通过。
- [ ] 浏览器验收完成。
- [ ] 完成报告为中文。
- [ ] 没有把实时失败行情替换为本地历史行情。
- [ ] 没有自动下单入口。
- [ ] 没有修改候选池策略、评分权重、交易分层规则。

