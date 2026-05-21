# Hot Stock Agent V3.18-smoke 收口设计

## 背景

当前项目已经完成到 V3.18-smoke 阶段，但还没有进入正式 V3.18。

已完成基础：

- V3.17.2：technical collector 数据源重做，方向为 tushare + mootdx + tencent + baostock fallback。
- V3.18-smoke：已新增 `hot_stock_agent/backtest/` 骨架，包括 signal snapshot、buy zone、simulator、report 和 smoke 测试。

当前问题：

1. 全量测试仍有红灯，不能继续堆功能。
2. V3.18-smoke 的 runner 还没有真正串起 `signal_snapshot -> buy_zone -> simulator -> report`。
3. smoke 与正式 V3.18 边界需要写死，防止 Claude Code 扩大范围。
4. 回测必须严格防未来函数，不能为了跑通而使用 T 日收盘数据生成 T 日盘前信号。
5. 当前工作区有输出目录、临时脚本和配置改动，提交前必须清理。
6. 预测评价与触价仿真不能混用同一批 `trades` 统计，否则会把“没买到的预测样本”错误排除在 Top3/Top10 命中率之外。

## 版本定位

本阶段只做 **V3.18-smoke 收口**，不是正式 V3.18。

V3.18-smoke 的目标是：

> 用最近 N 个完整历史交易日做粗粒度回测烟雾测试，验证盘前 Top3/Top10 信号是否具备观察价值，并用日线 OHLC 粗略模拟触价买入和 T+1 开盘卖出。

这里的“完整历史交易日”必须满足：T 日行情已收盘，且 T+1 开盘数据已可用。若 T+1 数据缺失，只能记录 `missing_ohlc`，不能编造卖出结果。

正式 V3.18 暂不做。

## 做什么

### 1. 修复全量测试

当前已知全量测试失败点：

- `test_v3131_market_context_emotion.py::test_market_context_derives_short_emotion_fields`
- `test_v313_short_emotion.py::test_build_short_emotion_snapshot_uses_available_fields`
- `test_v314_market_context_basis.py::test_market_context_marks_missing_breadth_as_data_insufficient`
- `test_v315_report_executability.py::test_market_permission_low_downgrades_top3_title_and_buy_timing`
- `test_v315_report_executability.py::test_downgraded_report_removes_core_candidate_and_full_trade_plan_words`
- `test_v317_ths_skillhub_adapter.py::TestThsAstockAdapter::test_fetch_limit_up_key_missing_degraded`
- `test_v38_popularity_fast_source.py::test_popularity_collect_uses_cached_dc_hot`

修复原则：

- 先判断是代码退化还是旧测试预期已过期。
- 如果旧测试不符合 V3.16/V3.17/V3.18-smoke 新设计，可以改测试，并在测试名或断言中体现新语义。
- 如果代码绕过 mock 调用真实 fallback，优先修代码的可测性。
- 不允许为了绿灯删除关键断言。

分类原则：

| 类型 | 处理 |
|------|------|
| 新设计导致的预期差异 | 改测试，不回退代码 |
| mock 路径跟不上 adapter 重写 | 改测试 patch 路径或暴露可测入口 |
| 真实 fallback 污染单元测试 | 改代码可测性，例如增加可禁用 fallback 参数 |
| 业务逻辑退化 | 改代码，并补回归测试 |

### 2. 串起 smoke backtest runner

当前 `hot_stock_agent/backtest/runner.py` 只收集 signals，还没有生成 trades 和 daily_returns。

收口后不允许 `_get_trade_ohlc()` 长期保持空实现。CLI 真实运行时必须能尝试读取历史 OHLC；如果数据缺失，可以输出 `missing_ohlc` 和样本不足提示，但不能假装已经完成触价仿真。

OHLC provider 第一版必须 **只读本地 snapshot**，不直接调用 tushare 远程接口。原因：

- smoke 的目标是快，不应该因为 2 天回测触发多次远程行情请求。
- 本地 snapshot 是可追溯数据，适合回测烟雾测试。
- 如果本地 snapshot 缺失，记录 `missing_ohlc`，不要用远程实时接口补数据，更不要编造收益。

推荐读取顺序：

1. `technical_daily_path(trade_date)`
2. `technical_daily_basic_path(trade_date)`
3. `daily_basic_path(trade_date)`

能拼出 `prev_close / prev_high / day_open / day_high / day_low / day_close / t1_open / t1_high` 就参与评价；缺关键字段就标记缺失。

本阶段要补齐最小链路：

```text
dates
  -> generate_signal(trade_date, mode="pre_market")
  -> top3/top10
  -> prediction_evaluations（Top3/Top10 后续涨跌评价）
  -> compute_buy_zone()
  -> check_trigger()
  -> simulate_sell()
  -> write_reports()
```

注意：

- `prediction_evaluations` 覆盖 Top10，用于回答“选出来的票后来有没有表现”。
- `trades` 只覆盖 Top3 触价仿真样本，用于回答“按 buy_zone 粗略模拟是否能买到、T+1 开盘卖出结果如何”。
- `backtest_summary` 的 `prediction_top3_hit_rate` / `prediction_top10_hit_rate` 必须来自 `prediction_evaluations`，不能来自 `trades`。

### 3. 新增清晰 smoke CLI

新增一个明确入口，不改旧 `scripts/run_backtest.py` 的语义。

建议新增：

```text
hot_stock_agent/scripts/run_v318_smoke_backtest.py
```

支持：

```powershell
python hot_stock_agent/scripts/run_v318_smoke_backtest.py --dates 20260518,20260519 --output-dir hot_stock_agent/output/backtest_smoke
```

可选：

```powershell
python hot_stock_agent/scripts/run_v318_smoke_backtest.py --days 20 --output-dir hot_stock_agent/output/backtest_smoke
```

如果 `--days` 需要交易日历但当前不稳定，可以第一版只要求 `--dates`，`--days` 可以后续补。

### 4. 输出 smoke 报告

输出目录包含：

```text
backtest_summary.json
backtest_summary.md
backtest_trades.csv
backtest_daily_returns.csv
backtest_signals.jsonl
```

报告必须区分：

- 预测评价：Top3/Top10 后续涨跌，不代表可以买到。
- 触价仿真交易：只有触发 buy_zone 且未被 gap_missed/unbuyable 排除的样本。

### 5. 清理工作区

提交前不得包含：

- `hot_stock_agent/output/`
- `hot_stock_agent/data/`
- `hot_stock_agent/logs/`
- `sector_output.json`
- `tmp_sectors.py`
- `.env`
- `.claude/settings.local.json`

如需保留 output 作为人工验收，只能留在工作区，不能提交。

## 不做什么

本阶段禁止做：

- 不做正式 V3.18。
- 不做分钟线。
- 不做 09:45 / 10:00 真实卖出。
- 不做止盈止损真实触发。
- 不改评分权重。
- 不改排名逻辑。
- 不改候选池策略。
- 不接自动交易。
- 不使用 T 日收盘数据生成 T 日盘前信号。
- 不使用 T+1 最高价作为卖出收益。

## 未来函数规则

T 日盘前信号只能使用：

- T-1 及以前的行情数据。
- `signal_time <= T 日 09:00` 前可见的新闻、公告、研报、财务。
- 已保存并可追溯的历史快照。

T 日盘前信号不能使用：

- T 日收盘价。
- T 日盘后涨停原因。
- T 日盘后龙虎榜。
- T+1 任意数据。

触价仿真阶段可以使用：

- T 日 OHLC 判断是否触发买入区间。
- T+1 open 作为 MVP 主卖出价。
- T 日 close 可用于 `prediction_evaluations` 的预测评价，但不能反向影响 T 日盘前信号、排名或 buy_zone。

但报告必须注明：

> 日线 OHLC 触价是粗粒度近似，不等同真实分钟成交。

## 数据语义

### prediction_evaluations

预测评价样本，覆盖 Top10。

字段至少包含：

```json
{
  "trade_date": "20260520",
  "ts_code": "000001.SZ",
  "name": "测试A",
  "rank": 1,
  "prev_close": 10.0,
  "eval_close": 10.4,
  "return_pct": 4.0,
  "hit": true,
  "evaluation_basis": "same_day_close_vs_prev_close"
}
```

它只用于评价预测排序，不代表真实买卖。

### watch_only

完全不模拟买入，仅参与预测评价。

触发条件：

- global data quality 为 low。
- 关键价格缺失，无法生成 buy_zone。
- market_context 完全不可用。

### simulated_watch_trade

实盘不建议，但 smoke 回测允许用 buy_zone 粗略模拟，验证观察清单价值。

触发条件：

- 市场许可不足。
- execution_strategy_allowed=false。
- market_context_quality 为 low/degraded 但仍有部分可用字段。

### normal simulated trade

可参与 smoke 触价仿真，但仍不是实盘建议。

## 风险提示要求

`backtest_summary.md` 必须出现类似说明：

```markdown
> 日线 OHLC 触价为粗粒度近似，不等同真实分钟成交。
> 回测结果只用于验证观察清单，不构成自动交易或确定性买卖建议。
```

如果 `bought_trade_count < 10`，必须提示：

```markdown
> 买入样本不足，不能过度解读胜率。
```

## 验收标准

1. `pytest hot_stock_agent/tests -q` 全量通过。
2. V3.18-smoke 聚焦测试通过。
3. smoke runner 能输出 5 个文件。
4. 所有 signal 的 `mode` 都是 `pre_market`。
5. `backtest_summary.md` 明确区分预测评价和触价仿真交易。
6. `backtest_summary.md` 明确提示日线 OHLC 粗粒度限制。
7. 不使用 T+1 high 作为卖出收益。
8. 不改评分权重、不改排名逻辑、不改候选池策略。
9. 提交不包含 output/data/logs/tmp/env/local settings。
