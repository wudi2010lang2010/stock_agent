# Hot Stock Agent V3.18-smoke Implementation Plan

> TDD only. Uses existing V3.17.2 pipeline, no modification to scoring/ranking.

**Goal:** 20 交易日 smoke test — 验证 V3.17.2 预测质量 + 日线触价仿真。

---

## 新增文件（6 个）

```
hot_stock_agent/backtest/
  __init__.py
  runner.py              # 批量遍历历史日期
  signal_snapshot.py     # 保存每个交易日信号
  buy_zone.py            # 5 种买入区间
  simulator.py           # OHLC 触价 + T+1 open sell
  report.py              # 5 个输出文件
tests/test_v318_smoke_backtest.py
```

---

## Task 1：signal_snapshot.py

- [ ] runner 显式注入 run_mode=pre_market，signal_time=trade_date 09:00
- [ ] 不依赖当前时间推断 mode
- [ ] 所有 signal mode 必须是 pre_market
- [ ] 每个 trade_date 保存含 data_cutoff 的快照（6 个截止字段）
- [ ] 单日失败 → 记录 failed_signal_day + failed_reason → 继续后续
- [ ] 禁止未来函数

## Task 2：buy_zone.py

- [ ] 5 种 signal_type 买入区间
- [ ] watch_only / simulated_watch_trade 判定

## Task 3：simulator.py

- [ ] 日线 OHLC 触价（day_low/ day_high vs buy_zone）
- [ ] trigger_method=daily_ohlc_approx, trigger_confidence=low
- [ ] gap_missed / unbuyable 处理
- [ ] T+1 open sell（主结果）
- [ ] 09:45/10:00/止盈止损标 no_minute_data

## Task 4：report.py

- [ ] 5 个输出文件
- [ ] backtest_summary.md 含全部必填章节
- [ ] 预测评价和仿真交易分两节展示，不混写
- [ ] failed_days_count + failed_days_detail
- [ ] 数据质量分组表现
- [ ] 日线触价粗粒度提示

## Task 5：MVP 验收

- [ ] 20 个交易日跑完
- [ ] pytest 全过
- [ ] 所有 signal 都是 pre_market

---

## 测试清单（19 个，全 mock）

**禁止未来函数（3）：** test_signal_uses_only_past_data / test_no_future_ohlc_in_buy_zone / test_news_cutoff

**信号快照（4）：** test_signal_mode_is_pre_market / test_snapshot_has_required_fields / test_backtest_reproducible / test_data_cutoff_fields_present

**单日失败（2）：** test_failed_day_does_not_interrupt_backtest / test_failed_days_detail_in_summary

**触价买入（4）：** test_daily_ohlc_trigger / test_gap_missed / test_limit_up_unbuyable / test_untriggered

**T+1 卖出（2）：** test_t_plus_one_open_sell / test_next_day_high_not_used

**报告输出（4）：** test_5_output_files / test_summary_sections / test_daily_ohlc_disclaimer / test_prediction_vs_trade_separated

---

## 成功标准

1. 20 交易日跑完，单日失败不中断
2. 所有 signal mode 为 pre_market（无 post_market_replay）
3. 5 个输出文件完整
4. failed_days_count + failed_days_detail 在 summary 中
5. 预测评价和交易胜率分开展示
6. 不用未来数据 / T+1 全天最高价
7. 能展示 V3.17.2 的 Top3/Top10 历史表现
8. pytest 全部通过
