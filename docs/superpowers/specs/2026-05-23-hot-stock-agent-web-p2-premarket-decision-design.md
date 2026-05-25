# Hot Stock Agent Web P-2 盘前决策页闭环设计

## 1. 设计定位

P-2 第一阶段只做“盘前决策页闭环”，不扩展为完整 Web 系统重做。

目标是把用户原来的盘前预测报告语义，以数据库为数据源，完整、清晰、可操作地呈现在 Web 页面中。页面不是重新发明策略，而是忠实可视化原 `hot_stock_agent` 的盘前流程结果。

P-2 不修改候选池策略、评分权重、买入卖出规则，不自动下单。

## 2. 当前问题

P-1 已经完成数据库基线，但当前页面仍存在业务表达不足：

- 盘前候选展示更像普通卡片列表，没有完整表达原报告的 Top1-3、Top4-10、Top11-20 分层语义。
- 大模型评审没有形成入口、状态、结果存储和展示闭环。
- 条件化交易策略展示不足，缺少买入时机、止盈、止损、放弃条件的完整表达。
- 数据质量、报告正文、AI 复核、买入计划之间缺少同一 `run_id` 下的串联。
- 页面应该围绕“我今天该看哪些股票、为什么、什么条件下可以买、买了之后怎么管”组织，而不是围绕技术表名组织。

## 3. 范围边界

### 3.1 本阶段必须完成

- 盘前运行入口。
- 最新成功盘前工作流读取。
- 盘前报告摘要读取。
- Top1-3 主候选展示。
- Top4-10 备选观察展示。
- Top11-20 扩展观察展示。
- 条件化交易策略展示。
- 数据质量与缺口提示展示。
- AI 评审触发、状态轮询、结果展示和入库。
- 从主候选克隆买入计划。
- 从备选观察手动提升为买入计划，并强制填写提升理由。

### 3.2 本阶段不做

- 不做完整持仓盯盘重构。
- 不做完整盘后复盘页。
- 不做完整历史重放回测页。
- 不接券商自动交易。
- 不把 AI 评审结果写回策略评分或排名。
- 不从 `.md` 或 `.json` 文件直接驱动 Web 页面。

## 4. 页面结构

盘前决策页使用单页工作台结构，分为六个区域。

### 4.1 顶部运行区

展示：

- 交易日期。
- 最新成功 `run_id`。
- 运行状态。
- 数据质量状态。
- 启动盘前决策流按钮。
- 刷新按钮。
- 最近一次完成时间。

当没有成功工作流时，页面显示明确空状态，不显示假候选。

### 4.2 决策摘要区

展示来自 `reports` 和 `workflow_runs` 的摘要：

- 今日市场状态。
- 主线判断。
- 风险模式。
- 防守/进攻状态。
- 数据缺口提示。

如果报告正文存在，提供“查看报告正文”折叠面板。正文来自数据库 `reports.content_markdown`，不是从 Markdown 文件读取。

### 4.3 主候选区 Top1-3

Top1-3 是主候选区。

每只股票必须展示：

- 排名。
- 股票代码和名称。
- 所属层级。
- 综合评分。
- 题材/概念。
- 入选理由。
- 买入触发条件。
- 预测买入时机。
- 止盈策略。
- 止损策略。
- 放弃条件。
- 参考价格及来源。

允许操作：

- 克隆为买入计划。
- 查看评分细节。
- 查看 AI 对该票的风险提示。

### 4.4 备选观察区 Top4-10

Top4-10 是备选观察，不是默认买入清单。

每只股票必须展示：

- 观察原因。
- 需要满足的提升条件。
- 放弃条件。
- 风险提示。
- 参考价格及来源。

允许操作：

- 手动提升为买入计划。

限制：

- 提升时必须填写不少于 10 个汉字的理由。
- 后端必须再次校验理由，不只靠前端校验。
- 生成的 `buy_plans.source` 必须标识为 `upgrade_backup`。

### 4.5 扩展观察区 Top11-20

Top11-20 用于观察、复盘和策略记忆样本。

允许展示：

- 排名。
- 代码和名称。
- 评分。
- 题材。
- 入选理由摘要。

不允许操作：

- 不允许直接创建买入计划。
- 不允许展示成同等交易建议。

### 4.6 AI 评审区

AI 评审是额外复核，不参与原策略评分和排名。

页面展示：

- 模型配置状态。
- 最近一次 AI 评审状态。
- 评审生成时间。
- 风险摘要。
- 对 Top1-3 的逐票风险提示。
- 对 Top4-10 的备选观察建议。
- 对整体主线和数据质量的复核结论。

用户操作：

- 点击“生成 AI 评审”。
- 生成中显示任务状态。
- 失败时显示错误原因。

没有模型配置时：

- 显示“未配置大模型服务”。
- 不生成假评审。

## 5. 后端接口设计

### 5.1 获取盘前决策页数据

新增：

`GET /api/v1/premarket/decision?trade_date=YYYYMMDD`

返回结构：

- `trade_date`
- `run`
- `summary`
- `data_quality`
- `candidates`
- `report`
- `ai_review`
- `buy_plan_index`

`candidates` 分为：

- `core_1_3`
- `backup_4_10`
- `watch_11_20`

候选数据来自 DuckDB `strategy_snapshots`，必须按最新成功 `workflow_runs.run_id` 过滤。

报告数据来自 SQLite `reports`，必须按同一 `run_id` 过滤。

AI 数据来自 SQLite `ai_reviews`，必须按同一 `run_id` 或同一 `trade_date` 最新记录读取。

### 5.2 触发 AI 评审

新增：

`POST /api/v1/premarket/ai-review`

请求字段：

- `trade_date`
- `run_id`
- `scope`

`scope` 第一阶段固定为 `premarket_decision`。

后端行为：

- 校验 `run_id` 是否为成功盘前工作流。
- 从数据库组装 prompt 输入。
- 调用大模型适配器。
- 将结果写入 `ai_reviews`。
- 返回任务状态或同步结果。

大模型配置：

- 使用 SQLite `app_settings` 保存。
- 支持 OpenAI 兼容 HTTP 接口。
- 关键配置包括 `llm_api_base`、`llm_api_key`、`llm_model`、`llm_provider`。
- `llm_api_key` 必须脱敏返回。

### 5.3 创建买入计划

沿用现有：

`POST /api/v1/trading/plans`

P-2 要求：

- Top1-3 克隆时 `source = core_candidate`。
- Top4-10 提升时 `source = upgrade_backup`。
- Top4-10 必须提供 `upgrade_reason`。
- `reference_price` 不允许来自评分字段。
- `source_snapshot_id` 必须写入。

## 6. 数据模型补充

### 6.1 strategy_snapshots

P-2 需要确认或补齐：

- `trading_strategy_json`
- `score_details_json`
- `reference_price`
- `reference_price_source`
- `reference_price_time`
- `candidate_bucket`

`trading_strategy_json` 用于存储：

- `entry_timing`
- `take_profit`
- `stop_loss`
- `give_up_conditions`
- `position_notes`

若原流程尚未产出完整字段，后端可以从原 `top5_strategy` 输出结构映射，不允许前端硬编码伪造。

### 6.2 reports

继续使用：

- `content_markdown`
- `structured_data_json`

Web 报告正文从数据库读取。

### 6.3 ai_reviews

继续使用：

- `review_id`
- `run_id`
- `trade_date`
- `scope`
- `model_provider`
- `model_name`
- `status`
- `input_snapshot_id`
- `content_markdown`
- `risk_summary`
- `prompt_version`
- `input_hash`
- `error_message`
- `usage_json`
- `is_degraded`

## 7. 错误与降级

### 7.1 无成功盘前工作流

返回空状态：

- `status = no_success_run`
- 页面提示用户先启动盘前决策流。

### 7.2 报告缺失

候选仍可展示，但报告区显示：

- `report_status = missing`
- 页面提示“数据库中未找到报告正文”。

### 7.3 AI 未配置

AI 区显示：

- `status = not_configured`
- 不生成评审。

### 7.4 AI 调用失败

写入 `ai_reviews.status = failed`，保存错误信息。

页面显示失败原因，不影响原盘前候选。

## 8. 测试要求

### 8.1 后端测试

必须覆盖：

- 无成功 workflow 时返回空状态。
- 成功 workflow + Top20 快照时按三层分桶返回。
- 报告正文从 SQLite `reports` 返回。
- AI 未配置时返回明确状态。
- AI mock 成功时写入 `ai_reviews`。
- Top4-10 提升买入计划必须校验理由。

### 8.2 前端验证

必须覆盖：

- `npm run lint`
- `npm run build`
- 页面不会把 Top4-10 显示成默认买入建议。
- 页面不会给 Top11-20 提供交易按钮。
- 没有 AI 配置时显示明确提示。

### 8.3 全量回归

必须运行：

`python -m pytest hot_stock_agent/tests -q`

## 9. 成功标准

P-2 第一阶段完成后，用户应该能在 Web 页面完成：

1. 启动盘前决策流。
2. 查看最新成功盘前结果。
3. 按原报告语义区分 Top1-3、Top4-10、Top11-20。
4. 查看每只主候选的买入时机、止盈、止损和放弃条件。
5. 触发 AI 评审并查看结果。
6. 将 Top1-3 克隆为买入计划。
7. 将 Top4-10 在填写理由后提升为买入计划。

所有业务数据必须来自数据库。

任何实时数据失败都不能用本地历史数据伪装成功。
