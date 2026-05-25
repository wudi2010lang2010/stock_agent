# Hot Stock Agent Web P-2 验收记录

## 1. 验收结论

P-2 盘前决策页闭环当前可以收口验收。

本轮验收确认：Web 端盘前决策数据已经以数据库为主线组织，后端能够按同一个成功 `run_id` 聚合盘前工作流、策略快照、报告正文、AI 评审和买入计划索引；买入计划创建已具备 P-2 所需的后端强约束；前端 lint 与 build 通过。

P-2 的目标不是重写候选池策略、评分权重或交易规则，而是把原有盘前预测报告语义可视化，并形成“看候选、看策略、AI 复核、克隆/提升为买入计划”的 Web 闭环。该目标在代码和接口层面已经达到。

## 2. 验收范围

本次验收覆盖：

- `/api/v1/premarket/decision` 盘前决策聚合接口。
- `/api/v1/premarket/ai-review` AI 评审入口与入库行为。
- `/api/v1/trading/plans` 从候选快照创建买入计划的后端约束。
- Top1-3、Top4-10、Top11-20 三层候选边界。
- 买入计划与 `source_snapshot_id`、`run_id`、参考价的追溯关系。
- 前端 P-2 页面构建与静态检查。

本次验收不覆盖：

- 真实 Tushare 长周期数据同步。
- 真实大模型服务调用质量，只验证了 mock 成功、未配置、失败入库和失败展示路径。
- 真实浏览器页面人工点击验收。该项建议作为 P-2 后续确认步骤单独执行。
- P3 持仓盯盘、P4 复盘、P5 历史回测页面。

## 3. 已确认能力

### 3.1 盘前决策 DTO

`PremarketDecisionService` 已能从 SQLite 与 DuckDB 聚合页面级 DTO：

- SQLite `workflow_runs`：读取指定交易日最新成功盘前工作流。
- SQLite `reports`：读取同一 `run_id` 的盘前报告正文和结构化数据。
- DuckDB `strategy_snapshots`：读取同一 `run_id` 与 `trade_date` 的 Top20 策略快照。
- SQLite `ai_reviews`：读取同一 `run_id` 的最新 AI 评审记录。
- SQLite `buy_plans`：生成当天买入计划索引。

候选分层已经按 `candidate_bucket` 返回：

- `core_1_3`：主候选 Top1-3。
- `backup_4_10`：备选观察 Top4-10。
- `watch_11_20`：扩展观察 Top11-20。

### 3.2 买入计划后端强约束

`POST /api/v1/trading/plans` 已具备以下约束：

- Top1-3 快照会被后端推导为 `core_candidate`，不信任前端传入的 source。
- Top4-10 快照会被后端推导为 `upgrade_backup`，必须填写不少于 10 个字的提升理由。
- Top11-20 快照一律拒绝创建买入计划。
- `core_candidate` 与 `upgrade_backup` 必须提供有效 `source_snapshot_id`。
- 同一个 `source_snapshot_id` 已存在未确认买入计划时，拒绝重复创建。
- P-2 候选池计划必须使用数据库快照中的有效参考价；快照参考价为空或小于等于 0 时，直接拒绝创建计划。
- 入库买入计划会写入 `run_id`、`source_snapshot_id`、`reference_price`、`reference_price_source`、`reference_price_time`。

这解决了上一轮审查中的两个阻塞问题：

- 观察池 Top11-20 不能再通过伪装 source 创建买入计划。
- 快照参考价缺失时不能再回退使用前端传入价格。

### 3.3 AI 评审闭环

AI 评审当前满足 P-2 第一阶段要求：

- 未配置 LLM 时返回 `not_configured`，不伪造 AI 结果。
- mock 成功时写入 `ai_reviews.status = success`。
- 调用失败时写入 `ai_reviews.status = failed` 与 `error_message`。
- `/api/v1/premarket/decision` 能返回最新 failed 记录，前端可展示失败原因。
- AI 评审不改写候选池排名、评分和策略结果。

这解决了上一轮审查中的 AI 失败不可见问题。

### 3.4 前端 P-2 页面

前端已具备 P-2 页面结构：

- 盘前决策 tab。
- 决策摘要区。
- AI 评审入口与结果区。
- Top1-3、Top4-10、Top11-20 分层候选展示。
- 主候选克隆为买入计划。
- 备选候选强制提升为买入计划。
- 观察池不提供交易按钮。
- 原始盘前报告正文折叠展示。

前端构建和 lint 已通过。

## 4. 验证记录

已运行并通过：

```powershell
$env:PYTHONPATH='D:\claude_project'; python -m pytest hot_stock_agent/tests/test_web_p2_premarket_decision.py hot_stock_agent/tests/test_web_p2_trading_confirm.py hot_stock_agent/tests/test_duckdb_store.py -q
```

结果：

```text
20 passed
```

已运行并通过：

```powershell
cd D:\claude_project\hot_stock_agent\web\frontend
npm run lint
npm run build
```

结果：

```text
lint passed
build passed
```

已运行并通过：

```powershell
$env:PYTHONPATH='D:\claude_project'; python -m pytest hot_stock_agent/tests -q
```

结果：

```text
368 passed, 312 warnings
```

312 个 warnings 来自既有依赖和历史测试中的 pandas/numpy 弃用警告，本轮 P-2 验收未发现由这些 warnings 导致的失败。

## 5. 手工反例验证

### 5.1 快照参考价为空

构造：

- `candidate_bucket = core_1_3`
- `source_snapshot_id` 有效
- `reference_price = NULL`
- 前端请求体传入 `price = 88.8`

实际结果：

```text
POST /api/v1/trading/plans
status = 400
```

结论：系统不会再用前端价格伪装为可追溯参考价。

### 5.2 AI 评审失败记录

构造：

- 同一 `run_id` 下写入 `ai_reviews.status = failed`
- `error_message = Connection refused`

实际结果：

```text
GET /api/v1/premarket/decision
ai_review.status = failed
ai_review.error_message = Connection refused
```

结论：AI 失败记录已经能被决策页 DTO 返回。

## 6. 非阻塞风险

### 6.1 AI 评审查询暂未过滤 scope

当前 `PremarketDecisionService` 读取 AI 评审时按 `run_id` 取最新记录，没有额外过滤 `scope`。

P-2 当前只有 `premarket_decision` 一个 scope，风险可接受。后续进入 P3/P4 后，如果同一个 `run_id` 写入持仓盯盘、复盘等不同 AI 评审，应补充 `scope = 'premarket_decision'` 过滤。

### 6.2 浏览器人工验收尚未执行

代码、接口、测试和构建已经通过，但还需要在真实页面上确认：

- `localhost:5174` 能加载盘前决策页。
- Top1-3 克隆为买入计划可用。
- Top4-10 提升弹窗和理由校验可用。
- Top11-20 页面上没有交易入口。
- AI 未配置、失败、成功三种状态能正确显示。
- 买入计划列表能看到从候选快照生成的计划。

该项建议作为 P-2 收尾后的下一步执行。

### 6.3 真实大模型质量未评估

本轮只验证了 AI 评审链路，不评价真实模型输出是否足够专业。后续需要接入实际 LLM 配置后，用真实盘前数据检查：

- 是否能识别候选池风险。
- 是否能指出数据缺口。
- 是否严格遵守“不改排名、不自动下单”的边界。

## 7. 验收判断

P-2 可以进入验收通过状态。

建议下一步执行真实页面验收。如果页面人工验收通过，再进入 P3：买入后持仓盯盘闭环。

P3 应优先做后端纪律闭环，包括持仓来源追溯、盯盘规则、告警记录、离场建议与页面展示，而不是先做纯展示页面。
