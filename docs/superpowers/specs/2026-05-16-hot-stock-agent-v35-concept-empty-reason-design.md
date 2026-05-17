# Hot Stock Agent V3.5 概念空结果缓存与同花顺题材补充设计

## 背景

V3.4 真实运行中，部分股票在 `concept_detail` 精查阶段显示 3 秒超时。后续诊断确认：

- 原始 Tushare `pro.concept_detail()` 对这些股票会快速返回空 DataFrame。
- 项目通用 `safe_call()` 对空结果会等待 5 秒后重试。
- 外层 3 秒硬超时先触发，因此日志表现为 timeout。

这些股票不是接口忙，而是 Tushare 概念明细源没有数据。

同时验证发现：

- AKShare 概念接口多为“概念板块 -> 成分股”，要反查单股概念需要遍历大量板块，不适合盘前实时主流程。
- 同花顺热点/涨停接口可以提供 `reason` 题材归因，但不是完整概念明细库。

## 目标

1. `concept_detail` 空结果快速返回，不再触发 5 秒重试等待。
2. 空结果也写入本地短 TTL 缓存，当天重复运行不再重复探测。
3. 同花顺 `reason` 作为题材解释补充，在 Tushare 概念明细缺失时仍保留题材线索。
4. AKShare 概念反查不进入盘前主流程，只可作为后续离线预热方案。
5. 保持实时数据规则：不使用旧本地文件替代实时接口失败。

## 方案

### 1. Tushare no-retry 概念查询

新增 `get_concept_detail_no_retry(ts_code)`：

- 直接调用 `get_pro().concept_detail(...)`。
- 有数据：返回 DataFrame。
- 空 DataFrame：立即返回空 DataFrame。
- 异常：返回 None 并记录日志。

该函数只用于 `concept_detail`，不改变通用 `safe_call()` 行为。

### 2. 空结果 TTL 缓存

继续使用 `concept_detail/<ts_code>.json` 路径。

保存规则：

- 有数据：保存 rows。
- 空结果：保存 `rows: []`，meta 中增加：
  - `empty: true`
  - `empty_reason: no_concept_detail`

读取规则：

- TTL 内命中空结果时返回空 DataFrame。
- 调用方看到空 DataFrame 后不再远程查询。

TTL：

- 第一版仍使用现有 `ttl_days=30`。
- 理由：概念明细属于慢变数据，不是盘中实时数据。

### 3. 同花顺 reason 补充

从 `popularity.ths_hot.reason` 提取同花顺题材归因。

在 `signal_processor._score_popularity()` 中写入：

- `raw.ths_reason`
- `raw.ths_reason_tags`

在 `_score_concept()` 中使用：

- 如果某只股票没有 `concept_count`，但有 `ths_reason_tags`，给轻量题材补充分。
- 该加分低于完整 `concept_detail`，防止把热点原因当作完整概念库。
- 标记 `data_quality.concept = "reason_only"`。

建议第一版加分：

- `concept_reason_score = min(35, 12 + 4 * 标签数)`

## 不做事项

- 不把 AKShare 概念反查放入盘前主流程。
- 不修改评分权重。
- 不引入并发。
- 不引入数据库。
- 不把同花顺 reason 当作完整概念明细。

## 成功标准

- 对已知 Tushare 空结果股票，查询能快速返回并写入空缓存。
- 重复查询同一只空结果股票时命中本地缓存，不再请求远程。
- 同花顺 reason 能写入 `raw` 并参与轻量题材补充。
- 全量测试通过。
- 真实盘前流程仍能生成 Top20，概念精查耗时不再被空结果股票拖慢。
