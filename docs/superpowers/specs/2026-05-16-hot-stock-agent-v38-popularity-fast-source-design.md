# hot_stock_agent V3.8 Popularity 快速数据源设计

## 背景

V3.7 结构化质量报告显示，`popularity` 是当前最慢 collector：

- `popularity`: `14.13` 秒。
- 缺失数据集：`dc_hot`。
- 日志显示 Tushare `dc_hot` 和 `limit_list_d` 经常触发限频错误。

当前 `popularity.collect()` 的三个来源为：

1. 同花顺热榜：`ths_client.get_hot_stocks()`，能提供题材归因，是主来源。
2. 东方财富热榜：`tushare_client.get_dc_hot()`，当前经常限频，且最终缺失。
3. 涨跌停列表：`tushare_client.get_limit_list_d_all()`，失败后用 AKShare 龙虎榜兜底。

最明显的问题是：限频源失败时仍会消耗时间，最后还没有贡献数据。

## 目标

V3.8 的目标是降低 `popularity` collector 的无效等待时间，同时保持现有评分口径不变。

具体目标：

1. `dc_hot` 使用本地快照和快速失败路径。
2. `limit_list` 优先使用本地快照，远端失败后再兜底 AKShare。
3. 保持返回字段不变：`ths_hot`、`dc_hot`、`limit_list`。
4. 保持实时数据原则：真正实时数据失败时，不使用本地文件冒充实时。

## 非目标

- 不改变候选池规则。
- 不改变 popularity 评分规则。
- 不新增数据源。
- 不并发化 collector。
- 不把失败的实时数据用旧文件替代。
- 不引入数据库。

## 设计方案

### 1. 新增 `dc_hot` 快照路径

在 `hot_stock_agent/utils/local_data_store.py` 增加：

```python
def dc_hot_path(trade_date: str) -> Path:
    return SNAPSHOT_DIR / "dc_hot" / f"{trade_date}.json"
```

这是按交易日保存的低频快照，适合历史日期本地优先。

### 2. 新增 `get_dc_hot_no_retry()` 和 `get_dc_hot_cached()`

在 `hot_stock_agent/utils/tushare_client.py` 增加：

- `get_dc_hot_no_retry(trade_date)`：直接调用 Tushare，不走 `safe_call()` 的二次重试和 5 秒等待。
- `get_dc_hot_cached(trade_date)`：历史日期本地优先；当天盘中/盘前远端严格优先。

策略：

- 历史日期：`POLICY_LOCAL_FIRST`。
- 当天未收盘：`POLICY_REMOTE_FIRST_STRICT`。
- 当天收盘后：`POLICY_LOCAL_FIRST`。

这符合之前定下的规则：实时数据失败时不能用本地旧文件冒充实时。

### 3. popularity collector 使用缓存接口

在 `hot_stock_agent/agents/collectors/popularity.py` 中：

- `dc_hot` 从 `tc.get_dc_hot()` 改为 `tc.get_dc_hot_cached()`。
- `limit_list` 保持使用 `tc.get_limit_list_d_all()`，该接口已有本地快照能力。
- 如果 `limit_list` 仍为空，再走 AKShare 兜底。

### 4. 数据质量报告无需改动

V3.7 已经记录 `collector_timings` 和缺失数据集。V3.8 优化后，可直接通过真实运行报告观察效果：

- `popularity.elapsed_seconds` 是否下降。
- `dc_hot` 是否仍缺失。
- `limit_list` 是否可用。

## 风险与处理

- 风险：`dc_hot_no_retry()` 太快失败，可能少一次重试机会。
  - 处理：该接口本来是 backup，不是主来源；主来源同花顺热榜仍保留。
- 风险：历史日期没有本地快照时仍需访问 Tushare。
  - 处理：如果失败则返回空，不阻塞主流程。
- 风险：当天盘前/盘中不能用旧缓存。
  - 处理：当天未收盘使用 `POLICY_REMOTE_FIRST_STRICT`。

## 验收标准

1. `dc_hot_path("20260515")` 路径稳定。
2. `get_dc_hot_cached()` 对历史日期使用 `local_first`。
3. `get_dc_hot_cached()` 调用快速 fetcher，不走 `safe_call()` 慢重试。
4. `popularity.collect()` 使用 `get_dc_hot_cached()`。
5. `popularity.collect()` 在 `dc_hot` 失败时仍能返回 `ths_hot` 和 `limit_list`。
6. 全量测试通过。
7. 真实盘前流程能生成 V3.8 报告，并可看到 `popularity` 耗时。

## 自检记录

- 无 TBD/TODO。
- 不改变评分和候选池。
- 不违反实时数据失败不读本地旧文件的规则。
- 范围只处理 popularity 的慢源和缺失源。
