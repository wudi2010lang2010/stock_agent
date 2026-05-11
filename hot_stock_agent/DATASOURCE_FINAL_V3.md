# 数据源终极报告 V3 — 2026-05-11

**来源**: 《数据工具包 V2》中所有数据源实测整理

---

## 1. 新增四大数据源 (来自工具包)

| 数据源 | 接入 | 鉴权 | 核心数据 | 速度 | 限流 |
|--------|------|:--:|------|------|:--:|
| **腾讯财经** | HTTP GET | 无 | PE/PB/市值/换手率/量比/涨跌停 | 0.3s | 无 |
| **同花顺热点** | HTTP GET | 无 | 125只强势股+题材归因 reason tags | 0.45s | 无 |
| **同花顺北向** | HTTP GET | 无 | 262分钟实时北向累计净买入 | 0.8s | 无 |
| **东财 reportapi** | HTTP GET | 无 | 研报列表+评级+三年EPS预测 | 0.29s | 无 |

---

## 2. 腾讯财经 — 破解 daily_basic 瓶颈

### 一次请求返回 88 个字段，包含全部估值数据

```
000858 五粮液: PE_TTM=28.28 PB=2.78 市值=3563亿 换手=0.69% 量比=0.60 涨停=101.34
600519 茅台: PE_TTM=20.61 PB=6.29 市值=17047亿 换手=0.46% 量比=1.37 涨停=1510.29
```

### 压测

```
10次连续请求: 10/10 OK, 2.8s, 0.28s avg
限流: 无
```

### 对应 tushare

| tushare 接口 | 日限额 | 腾讯财经 |
|-------------|--------|---------|
| daily_basic (turnover/vol_ratio/pe/pb) | 不限 | ✅ 同字段, 更快 |
| stk_limit (涨跌停价) | — | ✅ 内置 |
| stock_basic (名称/市值) | 不限 | ✅ 内置 |

---

## 3. 同花顺热点 — 独家题材归因

### 核心价值

```
603636 南兴股份: 涨幅=10%  reason=算力租赁+Token工厂+AI政务+华为概念
```

**这是所有数据源中唯一的"为什么涨"数据**——同花顺编辑部人工标注的题材标签。tushare 的 `ths_hot` 只告诉你排名，这个告诉你涨的原因。

### 数据

```
125 stocks, 0.45s
字段: 代码, 名称, 涨幅%, 换手率%, 成交额, 大单净量, 题材归因(reason)
```

---

## 4. 同花顺北向 — 零鉴权实时北向

### 数据

```
262 minutes (09:10-15:00), 0.8s
沪股通 latest: -9.28亿
深股通 latest: -31.1亿
```

### 对应 tushare

| tushare 接口 | 日限额 | 同花顺北向 |
|-------------|--------|-----------|
| hsgt_top10 | 不限(偶空) | ✅ 更实时(分钟级) |
| moneyflow_hsgt | — | ✅ 历史日级可用 |

---

## 5. 东财 reportapi — 替代 report_rc

### 数据

```
000858 五粮液: 3 reports fetched, 0.29s
评级=买入, EPS今年=3.62, EPS明年=3.88
机构=银河证券
```

### 对应 tushare

| tushare 接口 | 日限额 | 东财 reportapi |
|-------------|--------|---------------|
| report_rc (研报列表) | 10次/日 | ✅ 无限流, 还多三年EPS+评级 |

---

## 6. 终极数据源优先级表

| 功能 | 首选 | 速度 | backup1 | backup2 |
|------|------|------|---------|---------|
| 行情/估值(PE/PB/市值/换手率) | **腾讯财经** | 0.3s | mootdx(0.03s) | tushare |
| OHLCV/自算指标 | **baostock** | 0.2s | mootdx(0.03s) | tushare(10次/日) |
| 涨停/龙虎榜 | **efinance** | 0.36s | 同花顺热点(0.45s) | pywencai(2s) |
| 题材归因(reason tags) | **同花顺热点** | 0.45s | 无(独家) | — |
| 北向资金 | **同花顺北向** | 0.8s | tushare hsgt_top10 | akshare |
| 主力资金流 | **pywencai** | 2.7s | tushare moneyflow_dc | akshare(backup) |
| 研报+评级+EPS | **东财 reportapi** | 0.29s | tushare report_rc(10次/日) | — |
| 概念/题材分类 | **tushare dc_concept** | 0.8s | — | — |
| 券商金股 | **tushare broker_recommend** | 月度 | — | — |

---

## 7. 零鉴权数据源汇总

```
腾讯财经   — PE/PB/市值/换手率/量比/涨跌停 (HTTP)
同花顺热点 — 题材归因 reason tags (HTTP)
同花顺北向 — 分钟级北向资金 (HTTP)
东财reportapi — 研报+评级+EPS (HTTP)
baostock  — OHLCV历史K线 (pip)
mootdx    — K线/盘口/财务快照 (TCP)
efinance  — 龙虎榜 (pip)
pywencai  — NL查询涨停/资金流 (pip)
```

全部零鉴权、零费用。tushare 从主力降格为后备——只保留概念分类(`dc_concept`)和券商金股(`broker_recommend`)两个独有能力。

---

## 8. 当前系统 vs 终极方案

| 维度 | 当前(仅tushare) | 终极方案 | 瓶颈消除 |
|------|---------------|---------|:--:|
| 技术指标 | stk_factor_pro 10次/日 | baostock 0.2s/次 | ✅ |
| 估值数据 | daily_basic 不限 | 腾讯财经 0.3s | ✅ |
| 涨停数据 | limit_list_d 1次/日 | efinance 0.36s | ✅ |
| 题材归因 | ths_hot 2次/日(无reason) | 同花顺热点 0.45s(有reason) | ✅ |
| 北向资金 | hsgt_top10 偶空 | 同花顺北向 0.8s | ✅ |
| 资金流向 | moneyflow_dc 2次/日 | pywencai 2.7s | ✅ |
| 研报覆盖 | report_rc 10次/日 | 东财 reportapi 0.29s | ✅ |

**7 个 tushare 瓶颈全部消除。系统只依赖 tushare 的概念分类和券商金股两个接口。**
