# Hot Stock Agent V3.18 Implementation Plan

> TDD only. All tests mock external data.

**Goal:** 建立历史回测与仿真交易框架。

**Boundary:** 不改评分/排名/候选池。新增 backtest/ 目录。

---

## 新增文件（10 个）

```
hot_stock_agent/backtest/
  __init__.py
  schemas.py              # BacktestConfig SignalSnapshot BuyZone TradeRecord DailyReturn BacktestMetrics
  historical_provider.py  # 按 signal_time 截断数据
  signal_snapshot.py      # 每交易日快照 + 数据截止
  buy_zone.py             # 5 种买入区间
  limit_price_calculator.py # 涨跌停价格
  simulator.py            # 触价买入 + T+1 卖出
  metrics.py              # 统计指标 + 新增 6 个
  report.py               # 5 个输出文件
tests/test_v318_backtest_engine.py
```

---

## Task 1：数据结构

- [ ] schemas.py：BacktestConfig / SignalSnapshot / BuyZone / TradeRecord / DailyReturn / BacktestMetrics
- [ ] SignalSnapshot 含 data_cutoff 字段

## Task 2：historical_provider.py

- [ ] get_visible_market_data(trade_date, signal_time)
- [ ] 新闻/公告/研报/财务 按时间截断

## Task 3：limit_price_calculator.py

- [ ] 主板 10% / 创业板科创板 20% / ST 5%
- [ ] 无法识别 → limit_rule_unknown

## Task 4：signal_snapshot.py

- [ ] 每个 trade_date 保存快照
- [ ] 强制保存 data_cutoff 信息

## Task 5：buy_zone.py

- [ ] 5 种买入区间
- [ ] watch_only 判定（只有 global_dq=low / 无价格 / 完全不可用）
- [ ] simulated_watch_trade 判定（execution_blocked 但部分数据可用）
- [ ] market_context 部分可用 → simulated_watch_trade，标记 market_context_degraded

## Task 6：simulator.py（触价买入）

- [ ] 日线 OHLC 触价，trigger_method=daily_ohlc_approx，trigger_confidence=low
- [ ] gap_missed / unbuyable / insufficient_cash

## Task 7：simulator.py（T+1 卖出）

- [ ] 四模型，MVP 主收益=T+1 open
- [ ] 无分钟线 → no_minute_data

## Task 8：metrics.py

- [ ] 预测评价 + 触价交易 + 卖出模型 + 新增 6 个指标
- [ ] 样本覆盖率统计（signal_days/valid_days/watch_only/simulated_watch/bought 计数）
- [ ] bought_trade_count 太低时报告样本不足提示

## Task 9：report.py

- [ ] 5 个输出文件
- [ ] backtest_summary.md 提示日线触价置信度

## Task 10：MVP 验收

- [ ] 20 个交易日跑通
- [ ] 输出胜率/收益/回撤

---

## 测试清单（36 个，全 mock）

**禁止未来函数（5）：** test_backtest_uses_only_past_data / test_news_cutoff / test_financial_cutoff / test_no_same_day_close_for_signal / test_buy_zone_only_past

**信号快照（3）：** test_snapshot_saved / test_reproducible / test_snapshot_saves_data_cutoff_fields

**涨跌停（3）：** test_limit_calculator_main_board / test_limit_calculator_chinext_star / test_limit_rule_unknown_not_false_mark_unbuyable

**触价买入（5）：** test_buy_zone_triggered / test_gap_missed / test_limit_up_unbuyable / test_untriggered_not_bought / test_insufficient_cash

**watch_only + simulated_watch（3）：** test_execution_disallowed_can_still_simulated_watch / test_market_context_partial_available_simulated_watch / test_simulated_only_trade_not_real_advice

**T+1 卖出（5）：** test_t_plus_one_sell / test_sell_before_1000 / test_next_day_high_not_sell / test_forced_1000 / test_no_minute_fallback

**止盈止损（3）：** test_take_profit / test_stop_loss / test_same_minute_conservative

**指标统计（4）：** test_hit_rate / test_trigger_rate / test_max_drawdown / test_profit_loss_ratio

**输出文件（3）：** test_summary_outputs / test_trades_fields / test_daily_returns_fields

**日线置信度（1）：** test_daily_ohlc_trigger_marks_confidence_low

**样本覆盖率（2）：** test_summary_outputs_sample_coverage_fields / test_low_bought_count_warns_insufficient_sample

---

## 成功标准

1. pytest 全部通过
2. 20 个交易日回测跑完
3. 5 个输出文件完整
4. 不用未来数据
5. 日线触价 + T+1 开盘卖出
6. 不用 T+1 全天最高价
7. 报告展示胜率/收益/最大回撤
8. backtest_summary.md 提示日线置信度限制
9. 样本覆盖率字段完整输出
10. bought_trade_count 过低时报告样本不足提示
