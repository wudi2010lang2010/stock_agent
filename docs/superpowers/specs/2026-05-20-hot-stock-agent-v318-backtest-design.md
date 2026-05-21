# Hot Stock Agent V3.18 Backtest + Price Trigger Simulator 设计

## 背景

当前系统只能每天等新交易日验证。V3.18 新增历史回测与仿真交易能力。

## 版本目标

```
历史日期批量生成预测 → 触价仿真买入 → T+1 强制卖出 → 统计胜率/收益/回撤
```

**不改评分权重、不改排名逻辑、不改候选池、不接实盘。**

## 核心边界

**不做：** 不改评分/排名/候选池、不接自动下单、不做分钟完整撮合、不用未来数据

**只做：** backtest runner、historical data provider、signal snapshot、buy zone、simulator、metrics、report、limit_price_calculator

## 最重要原则：禁止未来函数

回测 T 日盘前预测时：

| 可用 | 不可用 |
|------|--------|
| T-1 收盘及以前数据 | T 日收盘行情 |
| 发布时间 <= signal_time 的新闻 | T 日盘后涨停原因/龙虎榜 |
| 披露日期 <= signal_date 的财务 | 未来披露的财报/公告 |

买入区间也只能用：上一交易日收盘价、历史均线、T 日盘前可见新闻。

每个 snapshot 强制保存数据截止时间用于审计。

## 系统目录

```
hot_stock_agent/backtest/
  __init__.py
  runner.py              # 批量回测流程
  historical_provider.py # 按历史日期提供"当时可见数据"
  signal_snapshot.py     # 每天预测快照 + 数据截止信息
  buy_zone.py            # 5 种买入区间
  limit_price_calculator.py # 涨跌停价格计算
  simulator.py           # 触价买入+T+1卖出
  metrics.py             # 统计指标
  report.py              # 输出报告
  schemas.py             # 数据结构
```

## 两类回测模式

### 第一类：预测评价回测

不模拟交易，只评价排序价值。

指标：Top3/Top10 次日收益、上涨命中率、跑赢指数比例、盘中冲高命中率。

### 第二类：触价仿真交易回测

```
T 日盘前预测+买入区间 → 盘中触价买入 → T+1 日 10:00 前强制卖出
```

## watch_only 与 simulated_watch_trade 语义

| 类型 | 含义 | 触发条件 |
|------|------|----------|
| **watch_only** | 完全不买，只做预测评价 | global_dq=low、关键价格缺失无法生成 buy_zone、market_context 完全不可用 |
| **simulated_watch_trade** | 实盘不允许，但回测允许按 buy_zone 触价仿真买入，验证观察清单价值 | execution_strategy_allowed=false、market_context_quality=low 但部分字段可用（limit_stats/sector 等） |
| **正常回测** | 按 buy_zone 触价买入 | 其余 |

simulated_watch_trade 的交易结果标记 `simulated_only`，不作为实盘建议。

### market_context_quality=low 细化

- 如果 limit_stats_available=true 或 sector_available=true 仍有部分数据 → **simulated_watch_trade**，报告标记 `market_context_degraded`
- 如果所有字段不可用 → **watch_only**

## 买入区间规则（MVP 简单版）

| signal_type | buy_zone_lower | buy_zone_upper |
|-------------|---------------|---------------|
| 普通强势 | prev_close × 0.98 | prev_close × 1.02 |
| 高位谨慎 | prev_close × 0.96 | prev_close × 1.00 |
| 突破型 | prev_high × 1.00 | prev_high × 1.015 |
| 涨停接力 | prev_close × 1.02 | prev_close × 1.06 |
| watch_only | 不买入 | — |

## 日线触价可信度

日线 OHLC 触价属于粗粒度近似，不等同真实分钟成交：

- `trigger_method = daily_ohlc_approx`
- `trigger_confidence = low`
- backtest_summary.md 必须提示此限制

## 触价买入

```
day_low <= buy_zone_upper AND day_high >= buy_zone_lower → 触发
buy_price = buy_zone_upper（保守）
```

不追高：`day_open > buy_zone_upper × 1.01` → gap_missed  
一字涨停：`day_open == limit_up AND day_low == limit_up` → unbuyable

## 涨跌停价格规则

新增 `limit_price_calculator.py`：

| 板块 | 涨跌幅 |
|------|--------|
| 主板 | 10% |
| 创业板/科创板 | 20% |
| ST | 5% |
| 无法识别 | limit_rule_unknown，不误判一字板不可买 |

## MVP 卖出能力边界

| 模型 | MVP 状态 |
|------|----------|
| A: T+1 open | **主收益** |
| B: 09:45 | 无分钟线 → `no_minute_data` |
| C: 10:00 强制 | 无分钟线 → `no_minute_data` |
| D: 止盈止损 | 无分钟线 → `no_minute_data` |

MVP 不声称已完成真实 10:00 强制卖出收益。分钟线接入后再启用 B/C/D。

## signal_snapshot 强制保存数据截止

```json
{
  "trade_date": "20260520",
  "signal_time": "2026-05-20 09:00:00",
  "mode": "pre_market",
  "market_data_until": "20260519",
  "news_until": "2026-05-20 09:00:00",
  "announcement_until": "2026-05-20 09:00:00",
  "report_until": "2026-05-20 09:00:00",
  "financial_until": "2026-05-20 09:00:00",
  "generated_with_mode": "pre_market",
  "top3": [],
  "top10": [],
  "global_data_quality": {},
  "market_context_quality": "degraded",
  "short_emotion": {}
}
```

## 新增输出指标

```
simulated_watch_trade_count
watch_only_count
daily_ohlc_approx_trigger_count
minute_trigger_count        # MVP 为 0
no_minute_data_count
limit_rule_unknown_count
```

## MVP 范围

- 最近 20 个完整交易日
- initial_cash=30000, top_n=3, 等权
- 日线触价买入 + T+1 开盘卖出（主收益）
- 输出 5 个文件

### MVP 验收样本覆盖率

backtest_summary 必须输出：

```
signal_days_count            # 有信号的交易日数
valid_signal_days_count      # 有效信号日数
simulated_watch_trade_count  # simulated_watch_trade 交易数
watch_only_count             # 完全不买的 stock-day 数
daily_ohlc_approx_trigger_count  # 日线触价数
triggered_trade_count        # 实际触价数
bought_trade_count           # 最终买入数
no_minute_data_count         # 无分钟线数
```

如果 `bought_trade_count` 太低，报告必须提示样本不足，不能过度解读胜率。

## 保留边界

- 不使用 T+1 全天最高价作为真实卖出
- 不用未来数据
- 不改评分权重/排名逻辑/候选池

## 测试（27+ 个，全 mock，新增 6 个）

在 `回测.md` 27 个基础上新增：

- test_limit_price_calculator_main_board
- test_limit_price_calculator_chinext_star
- test_limit_rule_unknown_does_not_false_mark_unbuyable
- test_execution_disallowed_can_still_simulated_watch
- test_signal_snapshot_saves_data_cutoff_fields
- test_daily_ohlc_trigger_marks_confidence_low

## 特别提醒

目标是建立验证框架，不是证明策略赚钱。不：用未来数据、次日最高价卖出、事后挑买点、隐藏亏损、改评分适配历史。
