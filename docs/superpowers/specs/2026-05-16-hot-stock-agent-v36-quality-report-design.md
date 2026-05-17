# Hot Stock Agent V3.6 数据质量与耗时报告设计

## 背景

V3.3 到 V3.5 已经解决了候选池、两阶段精查、本地快照、空概念缓存等关键问题。真实盘前运行耗时从 200 秒以上下降到约 78 秒。

下一步不应盲目继续改接口，而是让系统每次运行后主动说明：

- 哪些阶段耗时最多。
- 哪些数据命中本地缓存。
- 哪些实时接口失败或降级。
- 哪些股票缺少概念明细。
- Top20 的数据质量是否足够支撑判断。

这对用户决策更重要：不仅要知道“推荐了什么”，还要知道“这次推荐靠哪些数据、哪些地方不可靠”。

## 目标

新增输出文件：

- `data_quality_report.json`
- `data_quality_report.md`

内容包括：

- 总耗时。
- 候选池数量、精查池数量。
- 各采集阶段耗时。
- 本地缓存命中/保存/空缓存统计。
- 实时接口失败或降级摘要。
- 空概念明细股票列表。
- Top20 数据质量摘要。
- 今日关键风险。

## 数据来源

### 耗时

在 `run_premarket.py` 内记录关键阶段：

- candidate_pool
- collectors
- concept_light
- first_scoring
- concept_refine
- second_scoring
- conflict_detection
- report_generation

`run_collectors()` 已经打印各 collector 耗时，但未返回结构化数据。V3.6 第一版先在 `run_premarket.py` 记录大阶段耗时，不改 collector 返回结构。

### 数据质量

来自已有结构：

- `candidate_result`
- `overnight_context.refine_pool`
- `collector_results`
- `predictions`
- `data/local/concept_detail/*.json`

### 空概念缓存

读取精查池股票对应的 `concept_detail/<ts_code>.json`：

- `meta.empty == true` 记为空概念。
- `rows` 非空记为概念明细可用。

### Top20 数据质量

从 `predictions[*].data_quality` 和 `dimensions` 汇总：

- 各维度是否 available/missing/reason_only。
- 风险等级和风险标签。
- 是否有同花顺 reason 补充。
- 是否缺少概念明细。

## 文件改动

- 新增 `hot_stock_agent/reports/quality_report.py`
  - 负责构建和写入质量报告。
- 修改 `hot_stock_agent/scripts/run_premarket.py`
  - 记录阶段耗时。
  - 在最终输出阶段调用 `write_quality_report()`。
- 新增 `hot_stock_agent/tests/test_v36_quality_report.py`
  - 覆盖 JSON/MD 输出结构。

## 不做事项

- 不改评分权重。
- 不改候选池逻辑。
- 不改实时数据兜底规则。
- 不解析日志文件。
- 不引入数据库。

## 成功标准

- 单元测试覆盖质量报告输出。
- 全量测试通过。
- 真实盘前运行生成 `data_quality_report.json` 和 `data_quality_report.md`。
- 报告能清楚展示耗时、空概念股票、Top20 数据质量和关键风险。
