# Hot Stock Agent V3.13.1 上下文和漏斗完整性修复设计

## 背景

V3.13 已经把盘前、盘中、复盘串成了“大盘 -> 板块 -> 个股”的报告框架，也加入了短线情绪快照和漏斗检查。但 2026-05-18 真实交易日验收暴露出三个问题：

1. 盘前短线情绪周期大量显示缺失字段：`limit_up_count`、`limit_down_count`、`advance_rate`、`blow_up_rate`、`high_position_feedback`、`money_loss_effect`、`theme_persistence`。
2. 板块确认字段缺失：`market_context.top_sector_name` 有值，但个股 `sector_name` 经常为空，`sector_confirmed` 无法判断。
3. 盘中漏斗大量缺 `sector_confirmed`、`technical_trigger`、`capital_confirmed`：盘中实时行情只带价格、涨跌幅、成交额、换手率、量比，没有继承盘前候选股元数据。

这些问题影响报告可用性，但不代表候选池完全缺数据。V3.13.1 的目标是把已经可追溯的数据补进报告链路，并对确实缺失的数据清楚降置信度。

## 目标

- 盘前 `MarketContext` 增加短线情绪字段，并尽量从现有数据源推导。
- 盘前候选股输出可解释的板块/题材标签，用于漏斗板块确认。
- 盘中报告合并盘前候选股元数据，再结合实时量价判断漏斗。
- 缺失字段减少，但仍保持真实透明，不伪造实时结果。

## 非目标

- 不修改候选池来源和分层策略。
- 不修改评分权重。
- 不新增自动交易或买卖指令。
- 不为了让报告好看而用历史文件伪装实时行情。
- 不大改采集器架构，只做 V3.13.1 所需的最小补强。

## 设计

### 1. 短线情绪字段

在 `MarketContext` 增加：

- `limit_up_count`: 涨停数量。
- `limit_down_count`: 跌停数量。
- `advance_rate`: 上涨家数占上涨+下跌家数比例。
- `blow_up_rate`: 炸板率，按涨跌停列表中非涨停记录占比粗略估算。
- `high_position_feedback`: 高位反馈描述。
- `money_loss_effect`: 亏钱效应描述。
- `theme_persistence`: 题材持续性描述。

推导规则：

- `limit_up_count` / `limit_down_count`：优先使用 `limit_list_d_all(trade_date)`。如果接口失败，保持 0 并由报告缺失/低置信度表达。
- `advance_rate`：用 `up_count / (up_count + down_count)` 推导；分母为 0 时保持 0。
- `blow_up_rate`：如果 `limit_list_d_all` 有 `limit` 字段，用非 `U` 记录占比；否则保持 0。
- `high_position_feedback`：根据 `max_ladder`、`ladder_healthy`、`blow_up_rate` 生成描述。
- `money_loss_effect`：根据 `advance_rate`、`limit_down_count`、`up_down_ratio` 生成“弱/中/强”。
- `theme_persistence`：根据 `top_sector_name`、`top_sector_pct` 和 `sentiment` 生成描述。

### 2. 板块/题材确认

新增 `hot_stock_agent/reports/sector_matcher.py`，负责把市场主线和个股题材做轻量匹配：

- `extract_concept_tags(stock)`：从 `sector_name`、`concept_tags`、`reason_short`、`tag` 中提取候选题材文本。
- `match_sector_theme(market, stock)`：返回 `通过/谨慎/待完善` 和原因。

匹配规则：

- `top_sector_name` 缺失：`待完善`。
- `sector_name` 等于或包含 `top_sector_name`：`通过`。
- 个股题材文本与主线关键词有交集：`谨慎`，表示相关但非直接同板块。
- 个股没有任何题材文本：`待完善`。
- 有题材但不相关：`谨慎`，不直接判死刑，因为短线题材常有名称差异。

补充：2026-05-18 V3.13.1 验证发现，盘中已经能继承盘前 `dimensions`，但 `sector_confirmed` 仍然大面积待完善。根因不是实时行情缺字段，而是盘前 `top20_report_input.json` 没有把 `raw.ths_reason_tags`、`raw.sector_name`、`concept_detail_map` 中已有的题材信息提升为报告字段。追加最小修复：

- `rank_aggregator.aggregate_ranks()` 从 `raw.ths_reason_tags` 和 `concept_detail_map` 生成 `concept_tags`。
- 如果 `sector_name` 顶层为空，但 `raw.sector_name` 有值，则提升为顶层 `sector_name`。
- `generator.generate_outputs()` 把 `concept_tags` 写入 `top20_report_input.json`。
- `run_intraday_check.merge_premarket_metadata()` 继承 `concept_tags`。

这只补报告解释链路，不改变评分、排名和候选池。

### 3. 盘中合并盘前元数据

在 `run_intraday_check.py` 增加纯函数：

- `build_premarket_stock_map(report_data)`
- `merge_premarket_metadata(realtime_stock, premarket_stock)`

实时字段保留盘中数据，盘前字段补入：

- `rank`
- `total_score`
- `dimensions`
- `sector_name`
- `concept_tags`
- `tag`
- `risk_level`
- `risk_flags`
- `reason_short`
- `capital_tide`
- `data_quality`

这样盘中 `build_funnel_checks()` 能拿到完整对象，避免技术、资金、风控字段大面积待完善。

补充：盘中 Markdown 生成漏斗时也必须传入盘前 `market_context.top_sector_name`。否则即使 `stock_snapshot` 已有 `sector_name` / `concept_tags`，`match_sector_theme()` 仍会因为缺少市场主线而返回 `待完善`。该修复只把盘前报告头部里的主线板块作为解释上下文传给盘中渲染，不读取历史文件伪装实时结果，也不重算排名。

### 4. 漏斗检查增强

`build_funnel_checks(stock, market, emotion)` 保持 API 不变，但内部增强：

- 板块确认交给 `match_sector_theme()`。
- `technical_trigger` 优先用 `dimensions.technical`；如果没有盘前技术分，则用盘中 `pct_chg`、`volume_ratio`、`turnover_rate` 轻量判断。
- `capital_confirmed` 优先用 `dimensions.capital_flow`；如果没有盘前资金分，则用盘中 `amount`、`turnover_rate`、`volume_ratio` 轻量判断。
- `risk_filter` 继续使用 `risk_level` 和 `risk_flags`。

盘中量价判断只作为实时辅助，不回写分数、不改变排名。

## 风险和约束

- `limit_list_d` 在盘中可能被限频，不能强行重试；失败时保持缺失或低置信度。
- 板块名称不等价于题材链，轻量匹配只能降低缺失率，不能替代人工判断。
- 盘中合并盘前元数据后，报告会更完整，但盘前技术/资金分仍是盘前基准，不是实时重算分。

## 验证标准

- 新增单元测试覆盖短线情绪字段推导、板块匹配、盘中元数据合并和漏斗判断。
- 全量 `hot_stock_agent/tests` 通过。
- 用 2026-05-18 重新跑盘前、盘中 13:30/14:30、复盘，报告中不再大面积显示 `sector_confirmed,technical_trigger,capital_confirmed` 同时缺失。
- 盘前短线情绪缺失字段明显减少；确实缺失时仍有明确说明。
