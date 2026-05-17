# Hot Stock Agent V3.3 两阶段粗排与精查池设计

## 背景

盘前候选池通常在 150 只以上。此前流程会对候选池前 50 只逐只查询 `concept_detail`，导致题材采集耗时高、接口限频风险大。

现在已经具备本地数据仓库、新鲜度规则和技术面快照，可以把题材逐股精查从“全量前置”改为“粗排后按需补齐”。

## 目标

1. 先用轻量数据完成全候选粗排。
2. 再构建精查池，只对最可能进入 Top20/Top5 的股票补齐 `concept_detail`。
3. 精查池查询优先使用本地缓存，缺失才请求接口。
4. 二次评分后生成最终 Top20/Top5。
5. 输出精查池元信息，保证可追溯。

## 流程

### 阶段一：轻量粗排

采集：

- 热度
- 资金
- 技术
- 市场环境
- 机构
- 轻量题材数据：`dc_concept`、`limit_list_d_all`

暂不进行全量 `concept_detail` 逐股查询。

输出：

- 全候选粗排信号。
- 粗排 Top40。
- 粗排阶段的题材分只使用全市场/板块级数据，不依赖单股概念明细。

### 阶段二：精查池

精查池来源：

- 粗排 Top40。
- A层候选：涨停、连板、i问财涨停来源。
- B层热榜：同花顺/东财热榜来源。
- 资金或技术分特别强但粗排略低的股票。

第一版精查池上限：

- 默认 50 只。

精查池排序原则：

1. 粗排 Top40 优先。
2. A层候选兜底进入。
3. B层热榜兜底进入。
4. 强资金、强技术兜底进入。
5. 超过上限时保留先进入的股票，并保留入池原因。

### 阶段三：题材精查与二次评分

只对精查池查询 `concept_detail`：

- 命中本地缓存：直接使用。
- 缺失或过期：远程补查。
- 失败：标记缺失，不阻塞主流程。

随后用补齐后的题材数据重新调用评分器，生成最终 Top20 和 Top5。

二次评分仍覆盖全候选池，但只有精查池具备完整 `concept_detail`。非精查池保留轻量题材信号，不做逐股概念补齐。

## 文件改动范围

- `hot_stock_agent/context/refine_pool.py`
  - 新增精查池构建逻辑。
- `hot_stock_agent/agents/collectors/concept.py`
  - 增加轻量题材采集。
  - 增加精查池题材采集。
- `hot_stock_agent/agents/supervisor.py`
  - `run_collectors()` 增加是否跳过重题材采集的参数。
- `hot_stock_agent/scripts/run_premarket.py`
  - 改为“轻量粗排 -> 精查池 -> 题材精查 -> 二次评分”。
- `hot_stock_agent/tests/`
  - 增加精查池和轻量题材采集测试。

## 成功标准

- 粗排阶段不触发 `concept_detail` 逐股查询。
- 精查阶段最多查询 50 只。
- `overnight_context.json` 中包含精查池元信息。
- 最终仍生成 `top20_full.json`、`top20_report_input.json`、`prediction.md`。
- 全量测试通过。
- 真实运行时题材采集耗时低于原先全量前置方案。

## 回滚方式

如果两阶段流程出现不可接受的问题，可临时退回：

- `run_collectors(..., include_concept=True)`；
- 不调用 `build_refine_pool()`；
- 直接使用原有 `collector_results["concept"]` 进行一次评分。

## 输出元信息

`overnight_context.json` 增加 `refine_pool`：

- `coarse_top_n`
- `refine_pool_size`
- `max_refine_size`
- `reasons_by_code`
- `candidate_count`

## 第一版不做

- 不新增数据库。
- 不重构评分器。
- 不改变 Top5 策略生成逻辑。
- 不引入并发查询。

## 验证标准

- 单元测试覆盖精查池构建：
  - 粗排 TopN 入池；
  - A/B 层兜底入池；
  - 上限生效；
  - 入池原因可追溯。
- 全量测试通过。
- 真实盘前运行可生成报告，并输出精查池元信息。
