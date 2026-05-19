# Hot Stock Agent V3.15 Report Semantics Patch Plan

## 目标

修复 V3.15 报告执行层残留的语义不一致问题：降级报告不再出现“核心候选”和完整交易计划；题材触发条件优先使用个股真实题材；`top20_full.json` 增加执行视图；继续减少兜底“换手异常”。

## 范围边界

- 不改变原始评分权重。
- 不改变原始排名。
- 不删除候选股。
- 不改候选池来源。
- `execution_view` 只新增执行层复盘视图，不覆盖原始模型字段。

## 实施步骤

- [x] 新增/更新测试，覆盖降级报告全文不出现“核心候选”和“Top3 条件化交易策略”。
- [x] 降级时 Markdown 改为“Top3 条件化观察策略”，只展示观察条件、放弃观察条件、风险提醒。
- [x] 修改候选池漏斗第八层，降级时使用“优先观察候选”。
- [x] 给 `top20_full.json` 每只股票增加 `execution_view`，包含 `personal_filter`、`trading_strategy_for_report`、`execution_downgrade_reasons`。
- [x] 修改 `top5_strategy` 题材选择优先级：`sector_name`、与 `top_sector_name` 有交集的 `concept_tags`、`ths_reason_tags`、`context_theme_name`。
- [x] 无强确认题材时，触发条件写“所属题材未强确认，需等待盘中板块共振。”
- [x] 调整换手风险阈值，优先减少兜底“换手异常”，加强“冲高回落”和“高位爆量分歧”识别。
- [x] 运行 V3.15 聚焦测试、全量测试和 20260519 真实流程验证。

## 验收

- 降级报告全文不再出现“核心候选”。
- 降级报告标题为“Top3 条件化观察策略”。
- Top3 Markdown 不展示完整“买入/止盈/止损”交易计划。
- Top3 触发题材与 `sector_name` 或 `top_sector_name` 更一致。
- `top20_full.json` 保留原始字段并新增 `execution_view`。
- 换手风险细分统计中 `换手异常` 数量下降，并出现“冲高回落”或“高位爆量分歧”之一。
