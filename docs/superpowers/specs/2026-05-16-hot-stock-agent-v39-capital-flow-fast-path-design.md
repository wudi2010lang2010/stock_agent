# hot_stock_agent V3.9 Capital Flow 快速路径设计

## 背景

V3.8 之后，`popularity` 已从 `14.13` 秒降至 `7.27` 秒，新的第一耗时项变为 `capital_flow`：

- `capital_flow`: `11.05` 秒。
- 缺失数据集：`hsgt_top10`。
- 日志显示：`capital_flow` 和 `market_context` 都会调用同花顺北向资金 `get_north_flow()`。
- `moneyflow_dc` 经常触发 Tushare 限频，然后逐只调用 AKShare 资金流 fallback，当前最多查 3 只。

当前耗时来源主要有两类：

1. 北向资金重复调用。
2. `moneyflow_dc` 限频后 fallback 查多只股票。

## 目标

V3.9 的目标是降低 `capital_flow` 的重复网络请求和 fallback 时间，同时保留已有字段结构。

具体目标：

1. 北向资金只拉一次，并在 `capital_flow` 与 `market_context` 之间复用。
2. `moneyflow_dc` 增加 no-retry 快速失败接口，避免 Tushare 限频时进入 `safe_call()` 的慢重试。
3. 资金流 AKShare fallback 数量可配置，默认从 3 降到 2。
4. 保持返回字段不变：`moneyflow_dc`、`moneyflow_dc_3d`、`hsgt_top10`、`margin_change`、`north_flow`。

## 非目标

- 不改变资金流评分公式。
- 不新增资金数据源。
- 不并发化 fallback。
- 不使用旧本地文件冒充实时资金流。
- 不引入数据库。
- 不处理 `market_context` 的全市场行情耗时。

## 设计方案

### 1. `capital_flow.collect()` 支持外部传入北向资金

新增参数：

```python
def collect(candidate_pool, trade_date, prev_date, prev_date2, north_flow=None):
```

如果 `north_flow` 已传入，则直接复用，不再调用 `ths_client.get_north_flow()`。

### 2. `market_context.collect()` 支持外部传入北向资金

新增参数：

```python
def collect(candidate_pool, trade_date, north_flow=None):
```

如果 `north_flow` 已传入，则直接用于市场环境；否则保持原逻辑自行获取。

### 3. `run_collectors()` 负责共享北向资金

在 `supervisor.run_collectors()` 中：

- 第一次需要北向资金时拉取一次。
- 传给 `capital_flow` 和 `market_context`。

为了让测试简单且避免大改 collector 顺序，可新增内部 helper：

```python
def _get_shared_north_flow(cache: dict):
```

`_collect_capital_flow()` 和 `_collect_market_context()` 从 `run_collectors()` 的共享 cache 中获得 north flow。

### 4. `moneyflow_dc` 使用 no-retry

在 `tushare_client.py` 增加：

```python
def get_moneyflow_dc_no_retry(trade_date: str):
```

`capital_flow.collect()` 优先调用该接口。Tushare 限频时快速失败，随后进入 AKShare fallback。

### 5. fallback 数量配置化并降为 2

在 `settings.py` 增加：

```python
CAPITAL_FLOW_BACKUP_FUND_FLOW_MAX = 2
CAPITAL_FLOW_BACKUP_FUND_FLOW_TIMEOUT = 5.0
```

`capital_flow.py` 从 settings 读取，保留模块常量作为 fallback 默认值。

## 风险与处理

- 风险：fallback 从 3 只降到 2 只，资金覆盖略少。
  - 处理：fallback 只是降级路径，不是主数据源；质量报告会继续显示资金数据覆盖情况。
- 风险：共享北向数据失败会同时影响两个模块。
  - 处理：原来两次调用也可能失败；失败时两个模块都按缺失处理，且质量报告会记录。
- 风险：改变函数签名影响测试或调用方。
  - 处理：新增参数有默认值，不破坏现有调用。

## 验收标准

1. `capital_flow.collect()` 传入 `north_flow` 时不调用 `get_north_flow()`。
2. `market_context.collect()` 传入 `north_flow` 时不调用 `get_north_flow()`。
3. `run_collectors()` 对北向资金只获取一次，并复用给两个 collector。
4. `capital_flow.collect()` 使用 `get_moneyflow_dc_no_retry()`。
5. fallback 数量可从 settings 配置。
6. 全量测试通过。
7. 真实盘前流程能生成 V3.9 报告，并可看到 `capital_flow` 耗时。

## 自检记录

- 无 TBD/TODO。
- 不改变资金评分。
- 不使用旧本地文件冒充实时资金流。
- 范围只处理 `capital_flow` 快速路径和北向复用。
