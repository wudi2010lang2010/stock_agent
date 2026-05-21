# Hot Stock Agent V3.18-smoke Closeout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 收口 V3.18-smoke，使其成为一个可稳定运行、可审计、不会误导实盘交易的最小回测烟雾测试工具。

**Architecture:** 保持现有盘前评分链路不变，只在 `hot_stock_agent/backtest/` 下补齐 smoke runner 串联，并新增独立 CLI。先修全量测试，再扩 smoke runner，最后跑真实 smoke 验证。

**Tech Stack:** Python, pytest, pandas, existing Hot Stock Agent V3 pipeline.

---

## 总边界

本计划只做 V3.18-smoke 收口。

禁止事项：

- 不做正式 V3.18。
- 不做分钟线。
- 不做 09:45 / 10:00 真实卖出。
- 不做止盈止损真实触发。
- 不改评分权重。
- 不改排名逻辑。
- 不改候选池策略。
- 不接自动交易。
- 不提交 `hot_stock_agent/output/`、`hot_stock_agent/data/`、`hot_stock_agent/logs/`。
- 不提交 `.env`、`.claude/settings.local.json`、`sector_output.json`、`tmp_sectors.py`。

## 文件范围

### 允许修改

- `hot_stock_agent/agents/collectors/market_context.py`
- `hot_stock_agent/agents/collectors/popularity.py`
- `hot_stock_agent/adapters/ths_astock_adapter.py`
- `hot_stock_agent/context/short_emotion.py`
- `hot_stock_agent/reports/generator.py`
- `hot_stock_agent/reports/executability.py`
- `hot_stock_agent/models/state.py`
- `hot_stock_agent/backtest/runner.py`
- `hot_stock_agent/backtest/signal_snapshot.py`
- `hot_stock_agent/backtest/buy_zone.py`
- `hot_stock_agent/backtest/simulator.py`
- `hot_stock_agent/backtest/report.py`
- `hot_stock_agent/scripts/run_v318_smoke_backtest.py`
- `hot_stock_agent/tests/test_v318_smoke_backtest.py`
- 相关旧测试文件中已过期的断言

### 尽量不要修改

- `hot_stock_agent/agents/processors/scoring_engine.py`
- `hot_stock_agent/agents/processors/signal_processor.py`
- `hot_stock_agent/agents/supervisor.py`
- `hot_stock_agent/config/settings.py`

这些不是绝对禁改文件。如果测试证明 smoke 收口必须触碰，例如报告生成器需要补字段透传、state 模型需要适配新字段，可以做最小改动；但必须有对应测试覆盖，并在提交说明里写清楚为什么不能只改 backtest 层。

---

## Task 1：先恢复全量测试绿灯

**目标：** 修复当前 7 个失败，让后续 smoke 改动有干净基线。

**Files:**
- Modify: `hot_stock_agent/agents/collectors/market_context.py`
- Modify: `hot_stock_agent/context/short_emotion.py`
- Modify: `hot_stock_agent/reports/generator.py`
- Modify: `hot_stock_agent/adapters/ths_astock_adapter.py`
- Modify: `hot_stock_agent/agents/collectors/popularity.py`
- Modify: affected tests only when旧预期已过期

- [ ] **Step 1: 复现当前失败**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests -q
```

Expected current baseline:

```text
7 failed, 274 passed
```

修复前先分类，不要把所有失败都当作业务 bug：

| 失败类型 | 处理方式 |
|----------|----------|
| V3.16/V3.17/V3.18-smoke 新设计导致的预期差异 | 更新测试预期，不回退代码行为 |
| mock 路径跟不上 adapter 重写 | 更新测试 patch 路径，或暴露稳定可测入口 |
| 真实 fallback 污染单元测试 | 改代码可测性，例如增加可禁用 fallback 参数 |
| 业务逻辑真实退化 | 改实现，并补回归测试 |

已知倾向：

- `test_v314` 中 limit 字段从 `int=0` 变成 `Optional[int]=None` 属于新语义适配，优先改测试。
- `test_v315` 中 09:29 / auction / late premarket 语义变化属于新语义适配，优先改测试。
- `test_v317` mock 路径失败属于 adapter 重写后的测试路径问题，优先改测试或测试 seam。
- market_context mock 被真实 fallback 污染属于代码可测性问题，应修实现边界。

- [ ] **Step 2: 修复 market_context mock 被真实 fallback 污染**

当前失败现象：

```text
test_market_context_derives_short_emotion_fields
expected ctx.limit_up_count == 2, got 83

test_market_context_marks_missing_breadth_as_data_insufficient
expected limit_stats_available is False, got True
```

原因方向：

`market_context.collect()` 先调用 `_ths_astock_limit_fallback()`，导致测试 mock 了 `tc.get_limit_list_d_all()` 也挡不住真实 iwencai/adapter fallback。

推荐实现：

1. 保留真实流程中的 SkillHub fallback。
2. 给 `collect()` 增加参数：

```python
def collect(
    candidate_pool: list,
    trade_date: str,
    north_flow: dict | None = None,
    allow_skillhub_limit_fallback: bool = True,
) -> MarketContext:
```

3. 调整顺序：先使用 `tc.get_limit_list_d_all(trade_date)`；只有它返回 None/empty 且 `allow_skillhub_limit_fallback=True` 时，才调用 `_ths_astock_limit_fallback()`。
4. 修改相关测试：验证 tushare/mock 缺失语义时传 `allow_skillhub_limit_fallback=False`，避免真实 fallback 污染单元测试。

伪代码：

```python
limit_all = None
try:
    limit_all = tc.get_limit_list_d_all(trade_date)
except Exception as e:
    print(f"[market_context] 连板梯度 获取失败: {e}")

if limit_all is not None and not limit_all.empty:
    _apply_limit_stats(ctx, limit_all)
elif allow_skillhub_limit_fallback:
    _ths_astock_limit_fallback(ctx, trade_date)
```

如果拆 `_apply_limit_stats()` 改动过大，可以先不拆函数，但必须保证测试能关掉 SkillHub fallback。

最低验收：

```powershell
pytest hot_stock_agent/tests/test_v3131_market_context_emotion.py hot_stock_agent/tests/test_v314_market_context_basis.py -q
```

Expected:

```text
passed
```

- [ ] **Step 3: 修复 short_emotion 周期预期**

当前失败：

```text
test_build_short_emotion_snapshot_uses_available_fields
```

判断：

如果新逻辑根据 `limit_up_count=80`、`max_ladder=4` 重新推导周期为“主升/高潮后谨慎”，这是设计变化，则更新测试断言，不要强行回到旧 cycle。

要求：

- 测试必须明确验证：有足够 limit stats 时，computed cycle 可以覆盖外部 cycle。
- 测试必须验证：limit_stats 不可用时返回“待确认”。

Run:

```powershell
pytest hot_stock_agent/tests/test_v313_short_emotion.py -q
```

- [ ] **Step 4: 修复 V3.15 报告测试与竞价阶段语义冲突**

当前测试传入：

```python
generated_dt=datetime(2026, 5, 19, 9, 29)
```

新逻辑中 09:15-09:30 是 `auction`，报告结构可能不是普通 pre_market。

处理方式二选一：

1. 如果该测试目标是验证普通盘前降级，把时间改成 `09:14`。
2. 如果该测试目标是验证竞价阶段，更新断言为竞价报告结构。

推荐：把原 V3.15 降级测试时间改成 `09:14`，另保留/新增 auction 测试。

Run:

```powershell
pytest hot_stock_agent/tests/test_v315_report_executability.py -q
```

- [ ] **Step 5: 修复 ths_astock_adapter patch 路径**

当前失败：

```text
AttributeError: ths_astock_adapter does not have attribute get_limit_up_candidates
```

原因：

`get_limit_up_candidates` 是函数内部 import，不是模块级属性。

修复方式：

- 优先修改测试 patch 路径为：

```python
patch("hot_stock_agent.utils.iwencai_client.get_limit_up_candidates", return_value=None)
```

- 如果为了可测性，也可以把 import 提到模块级，但不要改变行为。

Run:

```powershell
pytest hot_stock_agent/tests/test_v317_ths_skillhub_adapter.py -q
```

- [ ] **Step 6: 修复 popularity 快路径旧预期**

当前失败：

```text
expected get_dc_hot_cached called 1, got 0
```

V3.17 后 `ThsAstockAdapter.fetch_hot_stocks()` 成了更高优先级来源，这是设计变化。

处理方式：

- 更新旧测试：当 THS SkillHub hot 成功时，不要求 `dc_hot_cached` 被调用。
- 新增/保留一个测试：当 THS SkillHub hot degraded 时，才调用 `get_dc_hot_cached`。

Run:

```powershell
pytest hot_stock_agent/tests/test_v38_popularity_fast_source.py -q
```

- [ ] **Step 7: 跑全量测试**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests -q
```

Expected:

```text
all passed
```

Commit:

```powershell
git add hot_stock_agent/agents/collectors/market_context.py hot_stock_agent/context/short_emotion.py hot_stock_agent/reports/generator.py hot_stock_agent/adapters/ths_astock_adapter.py hot_stock_agent/agents/collectors/popularity.py hot_stock_agent/tests/test_v3131_market_context_emotion.py hot_stock_agent/tests/test_v313_short_emotion.py hot_stock_agent/tests/test_v314_market_context_basis.py hot_stock_agent/tests/test_v315_report_executability.py hot_stock_agent/tests/test_v317_ths_skillhub_adapter.py hot_stock_agent/tests/test_v38_popularity_fast_source.py
git commit -m "fix: restore v318 smoke test baseline"
```

---

## Task 2：补齐 smoke runner 串联

**目标：** `run_backtest()` 不只返回 signals，还要生成 `prediction_evaluations`、`trades`、`daily_returns`、summary 输入。

重要语义：

- `prediction_evaluations` 覆盖 Top10，用于预测评价。
- `trades` 只覆盖 Top3，用于触价仿真交易。
- `prediction_top3_hit_rate` / `prediction_top10_hit_rate` 不能从 `trades` 计算。

**Files:**
- Modify: `hot_stock_agent/backtest/runner.py`
- Modify: `hot_stock_agent/backtest/buy_zone.py`
- Modify: `hot_stock_agent/backtest/simulator.py`
- Modify: `hot_stock_agent/tests/test_v318_smoke_backtest.py`

- [ ] **Step 1: 新增 failing test：runner 生成预测评价和 trades**

在 `hot_stock_agent/tests/test_v318_smoke_backtest.py` 增加测试：

```python
def test_runner_generates_prediction_evaluations_and_trade_records(monkeypatch):
    from hot_stock_agent.backtest.runner import run_backtest

    signal = _mock_signal("20260520")
    signal["top3"] = [
        {"rank": 1, "ts_code": "000001.SZ", "name": "测试A", "total_score": 80.0}
    ]
    signal["top10"] = signal["top3"] + [
        {"rank": 4, "ts_code": "000004.SZ", "name": "测试D", "total_score": 70.0}
    ]

    monkeypatch.setattr("hot_stock_agent.backtest.runner.generate_signal", lambda d, mode="pre_market": signal)
    monkeypatch.setattr(
        "hot_stock_agent.backtest.runner._get_trade_ohlc",
        lambda trade_date, ts_code: {
            "prev_close": 10.0,
            "prev_high": 10.5,
            "day_open": 10.0,
            "day_high": 10.4,
            "day_low": 9.9,
            "day_close": 10.4,
            "t1_open": 10.3,
            "t1_high": 10.8,
            "limit_up_price": None,
        },
    )

    result = run_backtest(["20260520"], mode="pre_market")

    assert result["signal_days_count"] == 1
    assert len(result["prediction_evaluations"]) == 2
    assert result["prediction_evaluations"][0]["evaluation_basis"] == "same_day_close_vs_prev_close"
    assert result["prediction_evaluations"][0]["hit"] is True
    assert len(result["trades"]) == 1
    assert result["trades"][0]["triggered"] is True
    assert result["trades"][0]["return_pct"] == 0.98
    assert result["daily_returns"][0]["trade_date"] == "20260520"
```

Run:

```powershell
pytest hot_stock_agent/tests/test_v318_smoke_backtest.py::test_runner_generates_prediction_evaluations_and_trade_records -q
```

Expected: FAIL because `prediction_evaluations` / `trades` are missing.

- [ ] **Step 2: 实现 runner 串联**

在 `hot_stock_agent/backtest/runner.py` 中实现：

```python
from hot_stock_agent.backtest.buy_zone import compute_buy_zone, determine_signal_type
from hot_stock_agent.backtest.simulator import check_trigger, simulate_sell


def run_backtest(dates: list[str], mode: str = "pre_market") -> dict:
    signals = []
    prediction_evaluations = []
    trades = []
    daily_returns = []
    failed = []

    for d in dates:
        try:
            sig = generate_signal(d, mode=mode)
            signals.append(sig)
            day_evaluations = _evaluate_predictions(sig)
            day_trades = _simulate_signal_day(sig)
            prediction_evaluations.extend(day_evaluations)
            trades.extend(day_trades)
            daily_returns.append({
                "trade_date": d,
                "daily_return": _avg_return(day_trades),
                "trade_count": len([t for t in day_trades if t.get("triggered")]),
            })
        except Exception as e:
            failed.append({"trade_date": d, "reason": str(e)[:200]})

    return {
        "signal_days_count": len(signals),
        "failed_days_count": len(failed),
        "failed_days_detail": failed,
        "signals": signals,
        "prediction_evaluations": prediction_evaluations,
        "trades": trades,
        "daily_returns": daily_returns,
    }
```

同时新增：

```python
def _evaluate_predictions(signal: dict) -> list[dict]:
    evaluations = []
    trade_date = signal.get("trade_date", "")
    for prediction in signal.get("top10", []):
        code = prediction.get("ts_code", "")
        ohlc = _get_trade_ohlc(trade_date, code)
        if not ohlc:
            evaluations.append({
                "trade_date": trade_date,
                "ts_code": code,
                "name": prediction.get("name", ""),
                "rank": prediction.get("rank"),
                "status": "missing_ohlc",
                "evaluation_basis": "same_day_close_vs_prev_close",
            })
            continue
        prev_close = float(ohlc["prev_close"])
        eval_close = float(ohlc["day_close"])
        return_pct = round((eval_close - prev_close) / prev_close * 100, 2) if prev_close else 0.0
        evaluations.append({
            "trade_date": trade_date,
            "ts_code": code,
            "name": prediction.get("name", ""),
            "rank": prediction.get("rank"),
            "prev_close": prev_close,
            "eval_close": eval_close,
            "return_pct": return_pct,
            "hit": return_pct > 0,
            "status": "evaluated",
            "evaluation_basis": "same_day_close_vs_prev_close",
        })
    return evaluations


def _simulate_signal_day(signal: dict) -> list[dict]:
    trades = []
    trade_date = signal.get("trade_date", "")
    for prediction in signal.get("top3", []):
        code = prediction.get("ts_code", "")
        ohlc = _get_trade_ohlc(trade_date, code)
        if not ohlc:
            trades.append(_trade_record(signal, prediction, triggered=False, reason="missing_ohlc"))
            continue

        signal_type = determine_signal_type(prediction)
        zone = compute_buy_zone(
            signal_type,
            prev_close=float(ohlc["prev_close"]),
            prev_high=float(ohlc["prev_high"]),
        )
        triggered, method, confidence = check_trigger(
            zone["buy_zone_lower"],
            zone["buy_zone_upper"],
            float(ohlc["day_low"]),
            float(ohlc["day_high"]),
            float(ohlc["day_open"]),
            float(ohlc["prev_close"]),
            ohlc.get("limit_up_price"),
        )
        record = _trade_record(
            signal,
            prediction,
            triggered=triggered,
            reason="" if triggered else "not_triggered",
            buy_price=zone["buy_zone_upper"] if triggered else None,
            trigger_method=method,
            trigger_confidence=confidence,
        )
        record.update(zone)
        if triggered:
            sell = simulate_sell(zone["buy_zone_upper"], float(ohlc["t1_open"]), float(ohlc.get("t1_high", 0)))
            record.update(sell)
        trades.append(record)
    return trades
```

新增 helper：

```python
def _trade_record(signal: dict, prediction: dict, triggered: bool, reason: str,
                  buy_price=None, trigger_method="", trigger_confidence="") -> dict:
    return {
        "trade_date": signal.get("trade_date", ""),
        "signal_time": signal.get("signal_time", ""),
        "mode": signal.get("mode", ""),
        "ts_code": prediction.get("ts_code", ""),
        "name": prediction.get("name", ""),
        "rank": prediction.get("rank"),
        "triggered": triggered,
        "reason": reason,
        "buy_price": buy_price,
        "trigger_method": trigger_method,
        "trigger_confidence": trigger_confidence,
    }


def _avg_return(trades: list[dict]) -> float:
    bought = [t for t in trades if t.get("triggered") and t.get("return_pct") is not None]
    if not bought:
        return 0.0
    return round(sum(float(t["return_pct"]) for t in bought) / len(bought), 2)
```

`_get_trade_ohlc()` 第一版可以是可 patch 的占位函数：

```python
def _get_trade_ohlc(trade_date: str, ts_code: str) -> dict | None:
    return None
```

注意：这个函数只能在 Task 2 中作为临时可 patch 接口。Task 3 必须补成真实历史 OHLC provider，否则 CLI 只会输出空交易，不能算 V3.18-smoke 收口完成。

- [ ] **Step 3: 跑测试**

Run:

```powershell
pytest hot_stock_agent/tests/test_v318_smoke_backtest.py -q
```

Expected: PASS.

Commit:

```powershell
git add hot_stock_agent/backtest/runner.py hot_stock_agent/tests/test_v318_smoke_backtest.py
git commit -m "feat: connect v318 smoke runner pipeline"
```

---

## Task 3：补齐历史 OHLC provider

**目标：** `_get_trade_ohlc()` 使用本地历史 snapshot 生成预测评价和交易仿真所需字段。不得使用 T 日 close 生成信号或 buy_zone，只能用于预测评价。

重要约束：

- 不允许在 smoke provider 中调用 tushare 远程接口。
- 不允许调用 `tc.get_daily()` 补数据。
- 只读本地 snapshot；本地缺数据就返回 `None`，由 runner 记录 `missing_ohlc`。
- 第一版读取顺序：`technical_daily_path()` -> `technical_daily_basic_path()` -> `daily_basic_path()`。
- 多个 snapshot 行可以合并字段；仍缺关键字段时，不能编造默认价格参与收益计算。

**Files:**
- Modify: `hot_stock_agent/backtest/runner.py`
- Modify: `hot_stock_agent/tests/test_v318_smoke_backtest.py`

- [ ] **Step 1: 新增 failing test：OHLC provider 只读本地 snapshot**

```python
def test_get_trade_ohlc_uses_local_snapshots_only(monkeypatch):
    from pathlib import Path
    import pandas as pd
    from hot_stock_agent.backtest.runner import _get_trade_ohlc

    calls = []

    def fake_path(prefix):
        return lambda trade_date: Path(f"{prefix}_{trade_date}.parquet")

    def fake_load_frame(path, ttl_days=None, allow_stale=False):
        calls.append(str(path))
        text = str(path)
        if "20260519" in text:
            return pd.DataFrame([{"ts_code": "000001.SZ", "close": 10.0, "high": 10.5}])
        if "20260520" in text:
            return pd.DataFrame([{"ts_code": "000001.SZ", "open": 10.1, "high": 10.6, "low": 9.9, "close": 10.4}])
        if "20260521" in text:
            return pd.DataFrame([{"ts_code": "000001.SZ", "open": 10.3, "high": 10.8}])
        return pd.DataFrame()

    monkeypatch.setattr("hot_stock_agent.backtest.runner.technical_daily_path", fake_path("technical_daily"))
    monkeypatch.setattr("hot_stock_agent.backtest.runner.technical_daily_basic_path", fake_path("technical_daily_basic"))
    monkeypatch.setattr("hot_stock_agent.backtest.runner.daily_basic_path", fake_path("daily_basic"))
    monkeypatch.setattr("hot_stock_agent.backtest.runner.load_frame", fake_load_frame)

    ohlc = _get_trade_ohlc("20260520", "000001.SZ")

    assert ohlc["prev_close"] == 10.0
    assert ohlc["prev_high"] == 10.5
    assert ohlc["day_close"] == 10.4
    assert ohlc["t1_open"] == 10.3
    assert any("20260519" in path for path in calls)
    assert any("20260520" in path for path in calls)
    assert any("20260521" in path for path in calls)
```

Expected: FAIL because `_get_trade_ohlc()` returns None.

- [ ] **Step 2: 实现 snapshot-only `_get_trade_ohlc()`**

在 `hot_stock_agent/backtest/runner.py` 中增加：

```python
import math
from datetime import datetime, timedelta
from hot_stock_agent.utils.date_utils import get_prev_trade_date
from hot_stock_agent.utils.local_data_store import (
    daily_basic_path,
    load_frame,
    technical_daily_basic_path,
    technical_daily_path,
)


def _get_trade_ohlc(trade_date: str, ts_code: str) -> dict | None:
    prev_date = get_prev_trade_date(trade_date, 1)
    next_date = _get_next_weekday_trade_date(trade_date)

    prev = _load_snapshot_row(prev_date, ts_code)
    day = _load_snapshot_row(trade_date, ts_code)
    t1 = _load_snapshot_row(next_date, ts_code)
    if prev is None or day is None or t1 is None:
        return None

    prev_close = _safe_float(prev.get("close"))
    prev_high = _safe_float(prev.get("high") or prev_close)
    day_open = _safe_float(day.get("open"))
    day_high = _safe_float(day.get("high"))
    day_low = _safe_float(day.get("low"))
    day_close = _safe_float(day.get("close"))
    t1_open = _safe_float(t1.get("open"))
    t1_high = _safe_float(t1.get("high") or t1_open)

    required = [prev_close, prev_high, day_open, day_high, day_low, day_close, t1_open]
    if any(value is None for value in required):
        return None

    return {
        "prev_close": prev_close,
        "prev_high": prev_high,
        "day_open": day_open,
        "day_high": day_high,
        "day_low": day_low,
        "day_close": day_close,
        "t1_open": t1_open,
        "t1_high": t1_high,
        "limit_up_price": None,
    }
```

新增 helper：

```python
def _load_snapshot_row(trade_date: str, ts_code: str) -> dict | None:
    merged = {}
    for path_fn in (technical_daily_path, technical_daily_basic_path, daily_basic_path):
        df = load_frame(path_fn(trade_date), ttl_days=None, allow_stale=True)
        row = _first_code_row(df, ts_code)
        if row is not None:
            merged.update({k: v for k, v in row.to_dict().items() if v is not None})
    return merged or None


def _get_next_weekday_trade_date(date_str: str) -> str:
    dt = datetime.strptime(date_str, "%Y%m%d")
    while True:
        dt = dt + timedelta(days=1)
        if dt.weekday() < 5:
            return dt.strftime("%Y%m%d")


def _first_code_row(df, ts_code: str):
    if df is None or df.empty:
        return None
    if "ts_code" in df.columns:
        filtered = df[df["ts_code"] == ts_code]
        if filtered.empty:
            return None
        return filtered.iloc[0]
    return df.iloc[0]


def _safe_float(value) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(result):
        return None
    return result
```

注意：

- `day_close` 只能用于 `prediction_evaluations`，不能用于 buy_zone。
- `simulate_sell()` 只能用 `t1_open` 计算收益，不能用 `t1_high`。
- 这里先用简化交易日历（周一到周五），与当前项目 `date_utils.py` 保持一致。
- 如果本地 snapshot 缺失，不允许临时调用 tushare 补数据；返回 `None`，让上层记录 `missing_ohlc`。

- [ ] **Step 3: 跑测试**

Run:

```powershell
pytest hot_stock_agent/tests/test_v318_smoke_backtest.py -q
```

Commit:

```powershell
git add hot_stock_agent/backtest/runner.py hot_stock_agent/tests/test_v318_smoke_backtest.py
git commit -m "feat: add v318 smoke historical ohlc provider"
```

---

## Task 4：完善 report summary 对 failed days 和 prediction_evaluations 的支持

**目标：** `write_reports()` 能接收 failed days 和 prediction evaluations，不再把 failed count 写死为 0；预测命中率从 `prediction_evaluations` 计算，而不是从 `trades` 计算。

**Files:**
- Modify: `hot_stock_agent/backtest/report.py`
- Modify: `hot_stock_agent/tests/test_v318_smoke_backtest.py`

- [ ] **Step 1: 新增 failing test**

```python
def test_summary_uses_prediction_evaluations_for_prediction_hit_rate():
    from hot_stock_agent.backtest.report import build_summary

    summary = build_summary(
        signals=[_mock_signal("20260520")],
        trades=[],
        daily_returns=[],
        total=1,
        failed_days=[],
        prediction_evaluations=[
            {"rank": 1, "return_pct": 3.0, "hit": True, "status": "evaluated"},
            {"rank": 2, "return_pct": -1.0, "hit": False, "status": "evaluated"},
            {"rank": 4, "return_pct": 2.0, "hit": True, "status": "evaluated"},
        ],
    )

    assert summary["prediction_top3_hit_rate"] == 0.5
    assert summary["prediction_top10_hit_rate"] == round(2 / 3, 3)
    assert summary["trade_win_rate"] == 0.0
```

再新增 failed days 测试：

```python
def test_summary_includes_failed_days_detail():
    from hot_stock_agent.backtest.report import build_summary

    summary = build_summary(
        signals=[_mock_signal("20260520")],
        trades=[],
        daily_returns=[],
        total=2,
        failed_days=[{"trade_date": "20260519", "reason": "API rate limited"}],
        prediction_evaluations=[],
    )

    assert summary["failed_days_count"] == 1
    assert summary["failed_days_detail"][0]["trade_date"] == "20260519"
```

Expected: FAIL because `build_summary()` has no `failed_days` / `prediction_evaluations` parameter.

- [ ] **Step 2: 修改 build_summary 签名**

```python
def build_summary(signals: list, trades: list, daily_returns: list, total: int,
                  failed_days: list[dict] | None = None,
                  prediction_evaluations: list[dict] | None = None) -> dict:
    failed_days = failed_days or []
    prediction_evaluations = prediction_evaluations or []
    buy_trades = [t for t in trades if t.get("triggered")]
    n_bought = len(buy_trades)
    return {
        "total_trading_days": total,
        "signal_days_count": len(signals),
        "failed_days_count": len(failed_days),
        "failed_days_detail": failed_days,
        ...
    }
```

新增预测命中率计算函数：

```python
def _compute_prediction_hit_rate(evaluations: list, top_n: int) -> float:
    items = [
        item for item in evaluations
        if item.get("status", "evaluated") == "evaluated"
        and int(item.get("rank", 999) or 999) <= top_n
    ]
    if not items:
        return 0.0
    wins = sum(1 for item in items if bool(item.get("hit")))
    return round(wins / len(items), 3)
```

`build_summary()` 中必须改为：

```python
"prediction_top3_hit_rate": _compute_prediction_hit_rate(prediction_evaluations, 3),
"prediction_top10_hit_rate": _compute_prediction_hit_rate(prediction_evaluations, 10),
```

同步修改 `write_reports()`：

```python
def write_reports(signals: list[dict], trades: list[dict],
                  daily_returns: list[dict], output_dir: Path,
                  failed_days: list[dict] | None = None,
                  prediction_evaluations: list[dict] | None = None) -> None:
    failed_days = failed_days or []
    prediction_evaluations = prediction_evaluations or []
    total_days = len(signals) + len(failed_days)
    summary = build_summary(
        signals,
        trades,
        daily_returns,
        total_days,
        failed_days=failed_days,
        prediction_evaluations=prediction_evaluations,
    )
```

- [ ] **Step 3: Markdown 输出 failed detail**

在 `build_summary_md()` 增加：

```python
if summary.get("failed_days_detail"):
    lines.extend(["", "## 失败交易日", ""])
    for item in summary["failed_days_detail"]:
        lines.append(f"- {item.get('trade_date')}: {item.get('reason')}")
```

- [ ] **Step 4: 内建报告语义审查**

不要把“报告语义审查”做成独立大任务，直接在 report summary 任务里补测试和输出。

新增测试：

```python
def test_summary_md_contains_not_real_advice_warning():
    from hot_stock_agent.backtest.report import build_summary_md

    md = build_summary_md(
        {"signal_days_count": 1, "failed_days_count": 0, "bought_trade_count": 1},
        trades=[],
        daily_returns=[],
    )

    assert "不构成自动交易" in md or "不构成确定性买卖建议" in md
    assert "日线 OHLC" in md
    assert "粗粒度近似" in md
```

确保 `build_summary_md()` 有：

```markdown
> 日线 OHLC 触价为粗粒度近似，不等同真实分钟成交。
> 回测结果只用于验证观察清单，不构成自动交易或确定性买卖建议。
```

并且预测评价和交易评价分为两个二级标题：

```markdown
## 预测评价（不代表可买到）
## 触价仿真交易（只含触发 buy_zone 且未被排除的样本）
```

Run:

```powershell
pytest hot_stock_agent/tests/test_v318_smoke_backtest.py -q
```

Commit:

```powershell
git add hot_stock_agent/backtest/report.py hot_stock_agent/tests/test_v318_smoke_backtest.py
git commit -m "fix: separate prediction evaluation from trade summary"
```

---

## Task 5：新增 smoke CLI

**目标：** 增加独立命令入口，不污染旧 `run_backtest.py`。

**Files:**
- Create: `hot_stock_agent/scripts/run_v318_smoke_backtest.py`
- Modify: `hot_stock_agent/tests/test_v318_smoke_backtest.py`

- [ ] **Step 1: 新增 CLI 测试**

新增测试：

```python
def test_smoke_cli_parses_dates_and_writes_reports(tmp_path, monkeypatch):
    from hot_stock_agent.scripts.run_v318_smoke_backtest import run_cli

    monkeypatch.setattr(
        "hot_stock_agent.scripts.run_v318_smoke_backtest.run_backtest",
        lambda dates, mode="pre_market": {
            "signal_days_count": len(dates),
            "failed_days_count": 0,
            "failed_days_detail": [],
            "signals": [_mock_signal(dates[0])],
            "prediction_evaluations": [],
            "trades": [],
            "daily_returns": [],
        },
    )

    run_cli(["--dates", "20260520", "--output-dir", str(tmp_path)])

    assert (tmp_path / "backtest_summary.json").exists()
    assert (tmp_path / "backtest_summary.md").exists()
```

- [ ] **Step 2: 实现 CLI**

创建 `hot_stock_agent/scripts/run_v318_smoke_backtest.py`：

```python
"""V3.18-smoke backtest CLI."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from hot_stock_agent.backtest.runner import run_backtest
from hot_stock_agent.backtest.report import write_reports


def run_cli(argv: list[str] | None = None) -> dict:
    parser = argparse.ArgumentParser(description="V3.18-smoke 回测烟雾测试")
    parser.add_argument("--dates", required=True, help="逗号分隔交易日 YYYYMMDD")
    parser.add_argument("--output-dir", required=True, help="输出目录")
    args = parser.parse_args(argv)

    dates = [d.strip() for d in args.dates.split(",") if d.strip()]
    result = run_backtest(dates, mode="pre_market")
    output_dir = Path(args.output_dir)
    write_reports(
        result.get("signals", []),
        result.get("trades", []),
        result.get("daily_returns", []),
        output_dir,
        failed_days=result.get("failed_days_detail", []),
        prediction_evaluations=result.get("prediction_evaluations", []),
    )
    print(f"[v318-smoke] 完成，输出目录: {output_dir}")
    print(f"[v318-smoke] 信号日: {result.get('signal_days_count', 0)}，失败日: {result.get('failed_days_count', 0)}")
    return result


def main():
    run_cli()


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: 跑测试**

Run:

```powershell
pytest hot_stock_agent/tests/test_v318_smoke_backtest.py -q
```

Commit:

```powershell
git add hot_stock_agent/scripts/run_v318_smoke_backtest.py hot_stock_agent/tests/test_v318_smoke_backtest.py
git commit -m "feat: add v318 smoke backtest cli"
```

---

## Task 6：最终验证

**目标：** 给代码审查提供完整证据。

- [ ] **Step 1: 聚焦测试**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v318_smoke_backtest.py hot_stock_agent/tests/test_v3172_technical_collector.py -q
```

Expected:

```text
passed
```

- [ ] **Step 2: 之前失败测试回归**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v3131_market_context_emotion.py hot_stock_agent/tests/test_v313_short_emotion.py hot_stock_agent/tests/test_v314_market_context_basis.py hot_stock_agent/tests/test_v315_report_executability.py hot_stock_agent/tests/test_v317_ths_skillhub_adapter.py hot_stock_agent/tests/test_v38_popularity_fast_source.py -q
```

Expected:

```text
passed
```

- [ ] **Step 3: 全量测试**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests -q
```

Expected:

```text
all passed
```

- [ ] **Step 4: smoke CLI 测试运行**

用两个日期做最小运行：

```powershell
python hot_stock_agent/scripts/run_v318_smoke_backtest.py --dates 20260518,20260519 --output-dir hot_stock_agent/output/backtest_smoke_verify
```

日期要求：

- 只能使用完整历史交易日。
- 每个 T 日必须已有 T 日收盘行情和 T+1 开盘行情。
- 如果 T+1 数据缺失，runner 只能记录 `missing_ohlc`，不能编造卖出收益。

Expected:

```text
[v318-smoke] 完成
```

必须生成：

```text
hot_stock_agent/output/backtest_smoke_verify/backtest_summary.json
hot_stock_agent/output/backtest_smoke_verify/backtest_summary.md
hot_stock_agent/output/backtest_smoke_verify/backtest_trades.csv
hot_stock_agent/output/backtest_smoke_verify/backtest_daily_returns.csv
hot_stock_agent/output/backtest_smoke_verify/backtest_signals.jsonl
```

注意：这个 output 目录只用于人工验收，不提交。

抽查 `backtest_summary.json`：

```powershell
Get-Content hot_stock_agent/output/backtest_smoke_verify/backtest_summary.json -Encoding UTF8
```

要求：

- 有 `prediction_top3_hit_rate`。
- 有 `prediction_top10_hit_rate`。
- 有 `bought_trade_count`。
- 有 `daily_ohlc_approx_trigger_count`。
- `prediction_*` 指标来自 `prediction_evaluations`，不是 `trades`。

- [ ] **Step 5: 提交前检查**

Run:

```powershell
git diff --check
git status --short
git diff --stat
```

要求：

- 不包含 `hot_stock_agent/output/`。
- 不包含 `hot_stock_agent/data/`。
- 不包含 `.env`。
- 不包含 `.claude/settings.local.json`。
- 不包含 `sector_output.json`。
- 不包含 `tmp_sectors.py`。

- [ ] **Step 6: 最终提交**

如果所有验证通过：

```powershell
git add hot_stock_agent/agents/collectors/market_context.py hot_stock_agent/context/short_emotion.py hot_stock_agent/reports/generator.py hot_stock_agent/adapters/ths_astock_adapter.py hot_stock_agent/agents/collectors/popularity.py hot_stock_agent/backtest/runner.py hot_stock_agent/backtest/report.py hot_stock_agent/scripts/run_v318_smoke_backtest.py hot_stock_agent/tests/test_v318_smoke_backtest.py hot_stock_agent/tests/test_v3131_market_context_emotion.py hot_stock_agent/tests/test_v313_short_emotion.py hot_stock_agent/tests/test_v314_market_context_basis.py hot_stock_agent/tests/test_v315_report_executability.py hot_stock_agent/tests/test_v317_ths_skillhub_adapter.py hot_stock_agent/tests/test_v38_popularity_fast_source.py docs/superpowers/specs/2026-05-21-hot-stock-agent-v318-smoke-closeout-design.md docs/superpowers/plans/2026-05-21-hot-stock-agent-v318-smoke-closeout-plan.md
git commit -m "fix: close out v318 smoke backtest"
```

---

## 给代码审查的交付信息

Claude Code 完成后，请把以下内容给 Codex 审查：

```powershell
git status --short
git diff --stat
git diff
$env:PYTHONPATH='D:\claude_project'; pytest hot_stock_agent/tests -q
python hot_stock_agent/scripts/run_v318_smoke_backtest.py --dates 20260518,20260519 --output-dir hot_stock_agent/output/backtest_smoke_verify
```

Codex 审查重点：

- 是否仍然只是 V3.18-smoke。
- 是否改了评分权重/排名/候选池。
- 是否存在未来函数。
- smoke runner 是否真的串起 signal -> buy_zone -> simulator -> report。
- 报告是否把预测评价和仿真交易分开。
- 输出和临时文件是否未提交。
