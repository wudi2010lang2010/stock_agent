# 东方财富 (efinance) 数据源评估报告 — 2026-05-11

## 简介

efinance 是东方财富 Python 客户端，无需鉴权，pip 安装。基于东方财富公开 API。

## 实测结果

| 接口 | 状态 | 返回 | 耗时 | 限流 |
|------|:--:|------|------|:--:|
| `get_daily_billboard()` - 龙虎榜 | ✅ | 88 rows | 0.36s | 无 |
| `get_today_bill(code)` - 个股龙虎榜 | ⚠️ | 需传 code | — | — |
| `get_realtime_quotes()` - 实时行情 | ❌ | 连接超时 | — | — |
| `get_quote_history(code)` - 历史K线 | ❌ | 连接超时 | — | — |

### 龙虎榜数据列

```
股票代码, 股票名称, 上榜原因, 日期, 收盘价, 涨跌幅, 成交量,
成交金额, 买方金额, 卖方金额, 净买额, 买方机构数, 卖方机构数
```

### 龙虎榜压测

```
5 次连续调用: 5/5 OK, 4.3s total, 0.36s avg
限流: 无
```

---

## 龙虎榜数据源对比

| 数据源 | 接口 | 速度 | 限流 | 数据量 |
|--------|------|------|------|--------|
| **efinance** | `get_daily_billboard()` | **0.36s** | **无** | 88只 |
| pywencai | `今日涨停且非ST` | 2.0s | 无 | 94只 |
| akshare | `stock_lhb_detail_em()` | 0.9s | 2s间隔 | 637只 |
| tushare | `limit_list_d` | 0.8s | **1次/日** | — |

---

## 结论

- **龙虎榜**: efinance 最快(0.36s)、最稳定、无限流。可设为首选龙虎榜源。
- **实时行情**: 不可用（东方财富 push API 被墙/限流），不适合做实时快照
- **历史K线**: 不可用，baostock 保持首选
- **整体评价**: efinance 只适合龙虎榜，其他接口不稳定。与 tushare/akshare 功能重叠，边际价值有限

### 更新后的数据源优先级

```
龙虎榜/涨停:  efinance(0.36s) > pywencai(2s) > akshare(0.9s) > tushare(1次/日)
资金流向:    pywencai(2.7s) > tushare(2次/日) > akshare(backup)
技术指标:    baostock(0.2s, 自算) > tushare(10次/日, 已废弃)
```
