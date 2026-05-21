# Hot Stock Agent V3.18-smoke 回测烟雾测试设计

## 背景

V3.17.2 技术维度重做完成，需要快速验证 Top3/Top10 历史预测质量和触价仿真表现。不做完整 V3.18，先跑 20 天 smoke test。

## 目标

用最近 20 个完整交易日批量回测，验证 V3.17.2 的预测有效性，输出胜率/收益/回撤。

## 核心边界

- 不改评分权重/排名/候选池/数据源
- 不做分钟线
- 不做 09:45/10:00 真实卖出（标记 no_minute_data）
- 不做止盈止损
- 只做日线 OHLC 触价 + T+1 开盘卖出

## 回测流程

```
每个历史 trade_date:
1. runner 显式注入 run_mode=pre_market，signal_time=trade_date 09:00
2. 生成 V3.17.2 预测（只用 signal_time 之前数据）
3. 保存 signal_snapshot（含 data_cutoff）
4. 生成 buy_zone
5. 日线 OHLC 粗触价判断
6. T+1 开盘卖出
7. 单日失败不中断 → 记录 failed_signal_day + failed_reason
```

**关键约束：**
- runner 显式传入 `run_mode=pre_market`，不能依赖当前时间推断
- 所有 signal 的 mode 必须是 pre_market，不得出现 post_market_replay

## 禁止未来函数

- signal 只能使用 trade_date 前一交易日及以前数据
- 新闻/公告/研报按 published_at/disclosure_date 截断
- 买入区间不用 T 日盘后数据

## signal_snapshot 字段

```
trade_date, signal_time(=09:00), mode(=pre_market)
top3, top10
global_data_quality, market_context_quality, market_permission
short_emotion.cycle, hot_coverage
concept_available/empty/missing_count
execution_strategy_allowed, watch_strategy_allowed
data_cutoff:
  market_data_until
  news_until
  announcement_until
  report_until
  financial_until
  generated_with_mode
```

## 单日失败不中断

- 某 trade_date 生成预测失败 → 记录 `failed_signal_day` + `failed_reason`
- 继续后续交易日
- backtest_summary 输出 `failed_days_count` + `failed_days_detail`

## 预测评价 vs 仿真交易严格区分

- **预测评价**：Top3/Top10 后续涨跌，只看排序有没有价值，不代表能买到
- **触价仿真**：只有触发 buy_zone 且未被 gap_missed/unbuyable 排除的样本才进入交易统计
- summary 不得把预测命中率和交易胜率混写成一个数字

## 买入规则

| 规则 | 值 |
|------|-----|
| buy_zone | 5 种 signal_type |
| 触价判断 | day_low <= buy_zone_upper AND day_high >= buy_zone_lower |
| trigger_method | daily_ohlc_approx |
| trigger_confidence | low |
| buy_price | buy_zone_upper |
| gap_missed | day_open > buy_zone_upper × 1.01 |
| unbuyable | 一字涨停 |

## 卖出规则

- A 股 T+1
- 主结果：T+1 open sell
- 09:45/10:00/止盈止损字段保留但标记 no_minute_data
- 不得使用 T+1 全天最高价

## 输出文件

```
backtest_summary.json / .md
backtest_trades.csv
backtest_daily_returns.csv
backtest_signals.jsonl
```

## backtest_summary.md 必须展示

1. 回测区间 + 有效交易日数
2. Top3/Top10 命中率、次日收益
3. 日线触价率、买入数
4. T+1 开盘卖出胜率/平均收益/最大回撤
5. 最赚/最亏 10 笔
6. 数据质量分组表现
7. 日线 OHLC 触价是粗粒度近似的提示

## 验收标准

1. 20 个交易日跑完
2. 5 个输出文件完整
3. 所有 signal 都是 pre_market
4. 不用未来数据
5. 不用 T+1 全天最高价
6. 能看出 V3.17.2 历史表现
7. pytest 全过

## 后续扩展（完整 V3.18）

smoke 通过后：60 日/半年回测、分钟线触价、09:45/10:00 卖出、止盈止损、情绪阶段分组。
