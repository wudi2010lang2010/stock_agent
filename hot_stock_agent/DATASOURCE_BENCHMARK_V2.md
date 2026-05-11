# 数据源全面压测报告 v2 — 2026-05-11

**目的**: 测试 7 个数据源（tushare / mootdx / akshare / baostock / iTick / 掘金 / QMT-PTrade），评估引入价值。

---

## 1. 可访问性

| 数据源 | 接入方式 | 鉴权 | 状态 |
|--------|---------|------|:---:|
| **tushare** | `pip install tushare` | token (2000分) | ✅ 已集成 |
| **mootdx** | `pip install mootdx` | 无 | ✅ 可集成 |
| **baostock** | `pip install baostock` | 无 (需login) | ✅ 可集成 |
| **akshare** | `pip install akshare` | 无 | ❌ 不稳定 |
| iTick | pip 不存在 | — | ❌ 非公开包 |
| 掘金量化 | `pip install gm` | 注册+token | ❌ 需人工注册 |
| QMT | 券商客户端 | 券商账户 | ❌ 需开户 |
| PTrade | 券商客户端 | 券商账户 | ❌ 需开户 |

---

## 2. 性能实测

### 2.1 baostock

```
Login: 无需token，lg = bs.login() 即可
单次K线: 0.05s (含 OHLCV + turnover + peTTM + pbMRQ)
100次连续调用: 100/100 OK, 10.5s, 平均 0.10s, 最大 1.29s
吞吐: 9.5 req/s
限流: 无
1年历史数据(245天): 2.16s, 可自算 MACD/KDJ/RSI/MAs
```

**关键优势**: 内置 `turn`（换手率）、`peTTM`、`pbMRQ`，不用再调用 `daily_basic` 就能拿到技术+估值数据。`adjustflag='2'` 直接返回前复权。

### 2.2 mootdx

```
单次K线: 0.03s (仅 OHLCV，无 turnover/PE)
50次连续调用: 50/50 OK, 1.8s, 平均 0.036s
吞吐: 27.8 req/s
限流: 无
```

**关键限制**: 只返回 OHLCV + volume，没有换手率、PE、PB。需要额外从 tushare daily_basic 获取。

### 2.3 tushare

```
stk_factor_pro: 10次/日 (2000分) — 致命瓶颈
daily_basic: 全市场1次, 不限量
```

### 2.4 akshare

```
连续调用: 第5次起 Connection aborted
即使加1s间隔: 大量断开
龙虎榜API: 参数不匹配
结论: 不可用
```

---

## 3. 技术维度替代方案对比

需求：对 300+ 只候选股计算 MACD/KDJ/RSI/BOLL/换手率/量比/PE。

| 维度 | baostock | mootdx | current(tushare) |
|------|---------|---------|-----------------|
| OHLCV | ✅ | ✅ | ❌ (stk_factor_pro 限流) |
| 换手率 | ✅ (内置) | ❌ 需 daily_basic | ✅ (daily_basic) |
| PE/PB | ✅ (内置) | ❌ 需 daily_basic | ✅ (daily_basic) |
| 前复权 | ✅ adjustflag='2' | ❌ 需手动 | ✅ qfq 字段 |
| 单次耗时 | 0.10s | 0.03s | 0.8s |
| 300只批量 | 30s | 10s | 240s(不可行) |
| 限流 | 无 | 无 | 10次/日 |
| 稳定性 | 100/100 全过 | 50/50 全过 | — |

---

## 4. 推荐方案

### 技术维度: baostock (首选)

```
baostock.query_history_k_data_plus(code, 'date,open,high,low,close,volume,turn,peTTM,pbMRQ')
→ 本地计算: MACD(EMA12/26), KDJ(RSV 9日), RSI(6/12/24), MA(5/10/20/250), BOLL(20日)
→ 同时拿到 turnover(换手率), peTTM, pbMRQ → 替代 daily_basic 的技术+估值部分
```

**优势**:
- 一次调用同时拿到 OHLCV + 换手率 + PE/PB，减少 tushare 调用
- 无限流，300 只 × 0.1s = 30 秒
- 内置前复权

**劣势**:
- 比 mootdx 慢 3 倍（0.10s vs 0.03s），但 30s 总量完全可接受
- 需要 `bs.login()` / `bs.logout()` 包裹

### 最终数据源组合

```
tushare                        baostock
─────────────────────          ─────────────────────
  stock_basic - 股票列表         日线OHLCV (前复权)
  limit_list_d - 涨跌停         换手率 + PE + PB
  ths_hot/dc_hot - 热榜         → 自算 MACD/KDJ/RSI/MAs/BOLL
  moneyflow_dc - 资金流向
  margin_detail - 融资          mootdx (备选)
  dc_concept - 题材分类          ──────────
  concept_detail - 概念明细      盘中实时行情
  broker_recommend - 券商金股    板块快照
  daily_basic - 过滤+量比
```

**依赖**: `pyproject.toml` 只需增加 `"baostock>=0.9.0"` 和 `"mootdx>=1.0.0"`。

---

## 5. 结论

| 数据源 | 评价 | 决策 |
|--------|------|:---:|
| **baostock** | 100次全过，0.1s/次，内置换手率+PE/PB，完美替代技术维度 | **集成** |
| mootdx | 最快(0.03s)，但数据偏少，做盘中实时和板块快照 | **集成(盘中)** |
| tushare | 基本面/情绪/题材继续用 | 保留 |
| akshare | 5次内断开 | 不引入 |
| iTick | 非公开包 | 不引入 |
| 掘金 | 需人工注册 | 不引入 |
| QMT/PTrade | 需券商开户 | 不引入 |

**下一步**: 集成 baostock 改造技术维度，消除 tushare 10次/日瓶颈。盘中实时用 mootdx 做备选。
