# Hot Stock Agent V3.17.2 技术维度数据源重做设计

## 背景

technical collector 当前用 baostock 逐只拉取 60 日 K 线计算指标，耗时 60-90s。换 tushare 批量日线做主源，mootdx 做实时快照，目标降至 <10s（理想 3-5s）。

## 目标

technical collector 耗时从 60-90s 降至 <10s。不改评分权重、不改指标算法、不改候选池。

## 数据源职责

| 源 | 职责 | 输出字段 |
|----|------|----------|
| **tushare** | 历史 60 日 OHLCV → MACD/RSI/KDJ | factor_pro |
| **mootdx** | 当日实时 OHLCV 快照 | daily |
| **腾讯财经** | 换手率/量比/PE/PB | daily_basic |
| **baostock** | tushare 失败时的兜底 | factor_pro (fallback) |

## 约束

### 1. Tushare 不是无条件可用

- 限流/权限不足/返回空 → 自动 fallback 到 baostock
- 部分股票缺失 → 仅对缺失股票做 baostock 补充，不整体回退
- technical collector **不得因 tushare 失败直接 missing**

### 2. mootdx 当日快照不污染 factor_pro

- mootdx 快照只写 `daily`，不进 `factor_pro`
- factor_pro 只由 tushare/baostock 历史 K 线计算
- 盘中未收盘数据不拼入日线 factor_pro

### 3. 不同模式的口径

| 模式 | 指标数据源 | K 线截止日 |
|------|-----------|-----------|
| pre_market | tushare 历史 | 上一交易日 |
| post_market_replay | 同上 | 上一交易日 |
| auction / intraday | 不更新 factor_pro | 仅 daily 快照 |

盘中强弱由 intraday collector 处理，日线 factor_pro 不混入当日未收盘数据。

### 4. 缓存 key 含 candidate_hash

```
factor_pro 缓存: data/snapshots/technical_factor/{date}_{candidate_hash}_{lookback}_{source}.json
```

不用 `{date}.json`，避免候选池变化导致缓存错配。

输出 `technical_cache_hit`、`technical_source`、`fallback_used`。

### 5. 腾讯字段校验

- turnover_rate / volume_ratio / PE / PB 为空、`"--"`、异常字符串 → **null**
- 不得填 0 伪装有效数据
- null 时标记 daily_basic degraded

### 6. 性能目标

- 验收线：**< 10 秒**
- 理想线：**3-5 秒**

## 指标算法

`calc_all_indicators` 算法不改。只需把 baostock DataFrame 换成 tushare DataFrame（字段名对齐即可）。

## 非目标

- 不改变评分权重
- 不改变 calc_all_indicators 算法
- 不改变候选池
- 不改变排名逻辑
- baostock 不删除，保留为 fallback
