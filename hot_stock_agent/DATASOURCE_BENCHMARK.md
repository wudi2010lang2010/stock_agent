# 数据源压测报告 — 2026-05-11

**目的**: 测试 tushare / mootdx(通达信) / akshare 三个数据源的接口性能、限流和稳定性，决策数据源组合方案。

---

## 1. 实测结果

| 数据源 | 安装方式 | 鉴权 | 测试接口 | 单次耗时 | 连续调用 | 限流情况 |
|--------|---------|------|---------|---------|---------|---------|
| **mootdx** | `pip install mootdx` | 无需 | K线(OHLCV) | 0.03s | 50/50 全过 | **无** |
| **tushare** | `pip install tushare` | token | stk_factor_pro | 0.8s | 10次/日 | **极严** |
| **akshare** | `pip install akshare` | 无需 | daily K-line | 0.2-0.4s | 第5次起断开 | **严重** |

---

## 2. mootdx (通达信) 详细测试

### 连通性
```
Connect: 27053 stocks, 1.5s (首次含服务器选择)
K-line:  5/5 stocks OK, 0.03s per call
```

### OHLCV 数据完整性
```
600519(茅台): O=1372.89 H=1372.89 L=1361.00 C=1361.92 V=40491
000858(五粮液): O=92.03 H=92.29 L=91.37 C=91.67 V=202922
300750(宁德): O=440.00 H=450.51 L=435.10 C=447.19 V=268331
000001(平安): O=11.29 H=11.29 L=11.16 C=11.23 V=656225
601318(太保): O=59.78 H=60.55 L=59.26 C=59.84 V=641921
```
所有市场（SH/SZ/CYB）完整返回 OHLCV，可用于自算技术指标。

### 压力测试
```
50次连续调用: 50/50 OK
总耗时: 1.8s
平均: 0.036s/次
最大: 0.060s
吞吐: 27.8 req/s
首次限流: 无
```
**结论: 无限流，0.03s/次，非常适合批量拉取。**

---

## 3. tushare 已知限额 (2000分)

| 接口 | 日限额 | 用途 | 风险 |
|------|--------|------|------|
| daily_basic | 不限 | 候选池+过滤 | 无 |
| stock_basic | 不限 | 基础信息 | 无 |
| dc_concept | 不限 | 题材分类 | 无 |
| concept_detail | 不限 | 概念明细 | 无 |
| broker_recommend | 不限 | 券商金股 | 无 |
| margin_detail | 不限 | 融资数据 | 无 |
| moneyflow_dc | 2次/日 | 资金流向 | 低 |
| ths_hot | 2次/日 | 同花顺热榜 | 低 |
| dc_hot | 2次/日 | 东财热榜 | 低 |
| limit_list_d | 1次/日 | 涨跌停 | 高 |
| **stk_factor_pro** | **10次/日** | **技术指标** | **致命** |
| report_rc | 10次/日 | 机构研报 | 高 |

---

## 4. akshare 测试 (不可用)

### 稳定性
```
第1-4次: OK (0.2-0.4s)
第5次起: Connection aborted / RemoteDisconnected
即使加 1s 间隔也大量断开
```

### 龙虎榜
`stock_lhb_detail_em(date='20260508')` — 参数不匹配报错
板块概念 `stock_board_concept_name_em()` — 连接断开

**结论: 不稳定，不适合生产 pipeline。不与 tushare/mootdx 共存。**

---

## 5. 决策建议

### 推荐方案: tushare + mootdx

```
tushare (基本面+情绪+题材)        mootdx (技术+实时)
───────────────────────────     ──────────────────
  daily_basic - 候选池过滤         bars() - K线OHLCV
  stock_basic - 股票列表           → 本地自算 MACD/KDJ/RSI/MAs
  dc_concept - 题材分类            → 无限流，0.03s/次
  broker_recommend - 券商金股
  moneyflow_dc - 资金流向         实时行情 (备选)
  margin_detail - 融资数据        板块行情 (备选)
  ths_hot/dc_hot - 热榜
  limit_list_d - 涨跌停
```

### 技术维度改造

移除 `stk_factor_pro` → 用 mootdx 拉日线 OHLCV → 本地自算：

```python
def calc_indicators_from_ohlcv(close, high, low, volume):
    """从 OHLCV 自算技术指标，不再依赖 tushare stk_factor_pro"""
    # MACD: EMA12/EMA26 → DIF/DEA/MACD
    # KDJ: RSV → K/D/J
    # RSI: 6日RSI
    # MA: 5/10/20/250日均线
    # 量比: volume / MA(volume, 5)
```

### 依赖变更

```toml
# pyproject.toml 新增
"mootdx>=1.0.0",    # 通达信行情，无限流
# 不引入 akshare   # 不稳定，移除
```

### 调用量对比

| 维度 | 当前(tushare) | 新方案(tushare+mootdx) |
|------|-------------|----------------------|
| 技术 | stk_factor_pro 335次(不可行) | mootdx 335次(0.03s×335=10s) |
| 总耗时 | ~5分钟(假设不限流) | ~1分钟(tushare 30s + mootdx 30s) |

---

## 6. 结论

| 数据源 | 评价 | 集成 |
|--------|------|------|
| tushare | 继续用于基本面/情绪/题材 | 保持 |
| **mootdx** | 无鉴权、无限流、0.03s/次，技术维度理想替代 | **新增** |
| akshare | 极不稳定，5次内断开，不推荐 | **不引入** |

**下一步**: 集成 mootdx，改造技术维度为 OHLCV 自算方案，消除 tushare stk_factor_pro 10次/日的致命瓶颈。

---

*关联: E2E_REPORT_20260511.md*
