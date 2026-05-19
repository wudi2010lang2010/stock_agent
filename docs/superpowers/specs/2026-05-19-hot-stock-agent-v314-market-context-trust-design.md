# Hot Stock Agent V3.14 MarketContext 可信度修复设计

## 背景

2026-05-19 盘前报告暴露出一个核心问题：盘前在 09:38 运行时，`MarketContext` 里的全市场字段几乎全是 0：

- `up_count/down_count/up_down_ratio`
- `total_amount`
- `limit_up_count/limit_down_count`
- `max_ladder`
- `advance_rate/blow_up_rate`

这不是“真实市场为 0”，而是盘前流程用 `trade_date=20260519` 去读取当天日线、成交额和涨跌停数据。盘前时点当天收盘数据尚不存在，因此这些接口返回空或失败。现有模型把缺失值和真实 0 混在一起，又继续输出“弱势”“主升”等结论，导致报告给出看似确定、实际不可信的判断。

## 目标

- 盘前 `MarketContext` 使用上一交易日作为全市场日线基准，不再拿当天未收盘数据硬判市场环境。
- 给 `MarketContext` 增加数据质量字段，区分“真实 0”和“数据缺失”。
- 缺少关键市场数据时，不输出确定性情绪结论，不进入“主升支持观察”这类表达。
- 增加统一市场许可 `market_permission`，让资金潮汐、亏钱效应、短线周期通过同一个仲裁结果进入报告和漏斗。
- 保持实时数据失败不能用本地历史文件伪装实时结果；本次只允许盘前使用上一交易日的可追溯收盘数据作为盘前基准。

## 非目标

- 不接入 `personal_filter`。本金、科创板权限、股价、PE、业绩增速等个人账户约束放到 V3.15。
- 不修改候选池评分权重。
- 不改变 Top10/Top20 输出数量。
- 不处理题材标签聚类、新闻正负面、交易策略模板分化，这些属于后续 P1/P2/P3。

## 根因

### 1. 日期语义混乱

`run_premarket.py` 计算了：

- `trade_date`: 报告日期，例如 `20260519`
- `prev_date`: 上一交易日，例如 `20260518`

候选池使用 `prev_date` 是正确的：

```python
candidate_result = build_candidate_pool_with_meta(prev_date, overnight_context=overnight_context)
```

但采集器仍使用 `trade_date`：

```python
collector_results = run_collectors(candidates, trade_date, prev_date, prev_date2, include_concept=False)
```

`run_collectors()` 内部调用 `_collect_market_context()`，再调用：

```python
market_context.collect(pool, trade_date)
```

于是盘前 `market_context` 拿 `20260519` 去取 `daily/daily_info/limit_list_d`，这些数据在盘前不可用。

### 2. 缺失值被默认 0 污染

`MarketContext` 目前用数字字段默认值 `0`，但没有 `*_available` 或质量字段。代码无法区分：

- 今天真实 0 个涨停
- 接口没取到涨停数据

因此 `up_down_ratio=0.0` 会被判为“弱势”，`limit_up_count=0` 会被报告当成真实统计。

### 3. 周期、潮汐、亏钱效应没有统一仲裁

当前报告可以同时出现：

- `cycle = 主升`
- `capital_tide.phase = 退潮`
- `money_loss_effect = 强`
- `sentiment = 弱势`

这些字段来自不同模块，没有统一的最终交易许可，报告会同时说“短线情绪支持观察”和“退潮防守为主”。

## 设计

### 1. 明确 MarketContext 数据基准日

在 `MarketContext` 增加：

- `data_basis_date`: 实际用于日线、成交额、涨跌停、连板统计的数据日期。
- `data_basis_label`: 数据基准说明，例如 `上一交易日收盘`、`当日盘后`、`实时盘中`。

`data_basis_date` 默认等于 `trade_date`。只有盘前这类明确需要上一交易日收盘数据的流程才覆盖它，避免采集器或测试构造对象时出现空基准日。

盘前流程中：

- 报告日期仍是 `trade_date`。
- `MarketContext` 的日线基准使用 `prev_date`。
- 北向资金、盘前板块可以继续使用实时/近实时来源，但需要保留质量说明。

### 2. 增加数据质量字段

在 `MarketContext` 增加：

- `breadth_available`: 涨跌家数是否可用。
- `daily_info_available`: 成交额是否可用。
- `limit_stats_available`: 涨跌停、炸板、连板是否可用。
- `sector_available`: 主线板块是否可用。
- `market_context_quality`: `high` / `medium` / `low`。
- `market_context_warnings`: 字符串列表，记录缺失原因。

成交额口径：

- `daily_info.amount` 保持接口返回的亿元口径，不再二次除以 `1e8`。
- 优先使用 `SH_A + SZ_MARKET` 作为两市成交额，避免把 `SH_MARKET/基金/科创/创业板` 等重复分类行累加。
- 若缺少优先口径，则回退到 `SH_MARKET + SZ_MARKET`，再不满足才退回全表求和。

质量规则：

- `breadth_available` 和 `daily_info_available` 都为真，且 `limit_stats_available` 为真：`high`。
- `breadth_available=True`，或 `daily_info_available=True` 且 `limit_stats_available=True`：`medium`。
- 涨跌家数缺失，且涨跌停缺失：`low`。

只拿到板块数据不能撑起市场环境判断。`sector_available=True` 只能作为报告补充，不能单独把质量提升到 `medium`。

### 3. 缺数据不输出硬结论

`market_context.collect()` 的 `sentiment` 规则改为：

- `breadth_available=False`：`sentiment = "数据不足"`
- `breadth_available=True` 且 `up_down_ratio >= 2.0`：`强势`
- `breadth_available=True` 且 `up_down_ratio >= 1.0`：`中性`
- `breadth_available=True` 且 `up_down_ratio < 1.0`：`弱势`

短线情绪快照的 missing 判断也要把“关键字段为 0 且对应 available=false”视为缺失，而不是默认可用。

`money_loss_effect` 依赖涨跌家数、涨跌停和涨跌比。若 `breadth_available=False` 且 `limit_stats_available=False`，该字段必须为 `待确认`，不能用默认 0 推出“强亏钱效应”。

### 4. 统一市场许可

新增 `market_permission` 字段，取值：

- `数据不足`
- `禁开新仓`
- `只观察`
- `低仓试错`
- `可进攻`

新增 `market_permission_reason` 字段说明原因。

仲裁优先级：

1. `market_context_quality=low`：`数据不足`
2. `capital_tide.phase="冰点"`：`禁开新仓`
3. `capital_tide.phase="退潮"`：最多 `只观察`
4. `money_loss_effect="强"`：最多 `只观察`
5. `sentiment="弱势"`：最多 `低仓试错`
6. `cycle in ("启动", "主升", "修复")` 且 `sentiment` 不弱、亏钱效应不强：可到 `低仓试错` 或 `可进攻`

报告中的“大盘结论”“短线情绪支持”“买入纪律”都应引用 `market_permission`，避免各模块互相打架。

### 5. 报告表达

盘前报告必须明确：

- 报告日期。
- 市场日线基准日期。
- 哪些数据可用，哪些缺失。
- 如果数据不足，候选股仍可输出，但只能作为观察池，不能输出积极开仓语气。

示例：

```text
市场数据基准：2026-05-18 收盘
市场许可：只观察
原因：资金潮汐退潮，亏钱效应强，即使短线周期文件显示主升，也不允许激进开仓。
```

盘中流程本次不改造成 `MarketContext` 全量采集。盘中报告仍使用实时指数与候选股快照判断盘面，并显示盘中实时情绪字段不足。V3.14 只保证盘前 MarketContext 不再用当天未收盘日线硬判。

## 验证标准

- 单元测试覆盖盘前使用 `prev_date` 采集 `market_context`。
- 单元测试覆盖 `breadth_available=False` 时 `sentiment="数据不足"`。
- 单元测试覆盖 `capital_tide=退潮` 与 `cycle=主升` 冲突时，最终 `market_permission` 不高于 `只观察`。
- 重新跑 `20260519` 盘前验证时，`MarketContext` 不再因为当天日线缺失而出现全 0 还硬判弱势。
- 盘前报告能显示数据基准日和市场许可。

## 后续

V3.15 再做 `personal_filter`，用于账户约束：

- 本金 19000。
- 屏蔽科创板、北交所、新三板。
- 股价、换手率、PE、业绩增速等个人交易过滤。

该过滤只影响“我能不能买”，不反过来污染市场环境判断。
