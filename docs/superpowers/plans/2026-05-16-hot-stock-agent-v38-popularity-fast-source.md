# hot_stock_agent V3.8 Popularity Fast Source Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 降低 `popularity` collector 在 Tushare 限频源上的无效等待，并让 `dc_hot` 具备本地快照与快速失败能力。

**Architecture:** 在 local data store 增加 `dc_hot` 快照路径；在 Tushare client 增加 no-retry 和 cached 版本；popularity collector 改用 cached 版本，保留原返回字段。

**Tech Stack:** Python 3.10, pandas, pytest, 现有 local data store。

---

## 文件结构

- 修改：`hot_stock_agent/utils/local_data_store.py`
  - 增加 `dc_hot_path()`。
- 修改：`hot_stock_agent/utils/tushare_client.py`
  - 增加 `get_dc_hot_no_retry()` 和 `get_dc_hot_cached()`。
- 修改：`hot_stock_agent/agents/collectors/popularity.py`
  - `dc_hot` 使用 `get_dc_hot_cached()`。
- 修改：`hot_stock_agent/tests/test_v34_fast_cache.py`
  - 增加 `dc_hot` 快照路径和策略测试。
- 新建：`hot_stock_agent/tests/test_v38_popularity_fast_source.py`
  - 增加 popularity collector 行为测试。
- 修改：本计划文件
  - 写回执行记录。

## Task 1: 新增 `dc_hot` 快照路径和缓存接口

**Files:**
- Modify: `hot_stock_agent/utils/local_data_store.py`
- Modify: `hot_stock_agent/utils/tushare_client.py`
- Modify: `hot_stock_agent/tests/test_v34_fast_cache.py`

- [ ] **Step 1: 写失败测试**

在 `test_v34_fast_cache.py` 增加：

```python
def test_dc_hot_cached_uses_local_first_for_finalized_date(monkeypatch):
    calls = {}

    def fake_get_or_fetch_frame(path, fetcher, meta, ttl_days=None, policy=None, **kwargs):
        calls["path"] = str(path)
        calls["policy"] = policy
        calls["fetcher"] = fetcher
        return pd.DataFrame([{"ts_code": "000001.SZ", "rank": 1}])

    monkeypatch.setattr(tc, "_is_finalized_trade_date", lambda trade_date: True)
    monkeypatch.setattr("hot_stock_agent.utils.local_data_store.get_or_fetch_frame", fake_get_or_fetch_frame)

    df = tc.get_dc_hot_cached("20260515")

    assert len(df) == 1
    assert calls["policy"] == "local_first"
    assert "dc_hot" in calls["path"]
    assert calls["fetcher"].__name__ == "<lambda>"
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v34_fast_cache.py::test_dc_hot_cached_uses_local_first_for_finalized_date -v
```

Expected: `get_dc_hot_cached` 或 `dc_hot_path` 不存在，测试失败。

- [ ] **Step 3: 实现最小代码**

在 `local_data_store.py` 增加：

```python
def dc_hot_path(trade_date: str) -> Path:
    return SNAPSHOT_DIR / "dc_hot" / f"{trade_date}.json"
```

在 `tushare_client.py` 增加：

```python
def get_dc_hot_no_retry(trade_date: str):
    try:
        return get_pro().dc_hot(trade_date=trade_date, market="A股市场", is_new="Y")
    except Exception as e:
        print(f"[tushare] dc_hot no-retry failed: {str(e)[:120]}")
        return None


def get_dc_hot_cached(trade_date: str):
    from .local_data_store import (
        POLICY_LOCAL_FIRST,
        POLICY_REMOTE_FIRST_STRICT,
        dc_hot_path,
        get_or_fetch_frame,
    )

    return get_or_fetch_frame(
        dc_hot_path(trade_date),
        lambda: get_dc_hot_no_retry(trade_date),
        {"dataset": "dc_hot", "trade_date": trade_date, "source": "tushare"},
        ttl_days=None,
        policy=POLICY_LOCAL_FIRST if _is_finalized_trade_date(trade_date) else POLICY_REMOTE_FIRST_STRICT,
    )
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v34_fast_cache.py::test_dc_hot_cached_uses_local_first_for_finalized_date -v
```

Expected: PASS。

## Task 2: popularity 使用快速缓存接口

**Files:**
- Modify: `hot_stock_agent/agents/collectors/popularity.py`
- Create: `hot_stock_agent/tests/test_v38_popularity_fast_source.py`

- [ ] **Step 1: 写失败测试**

测试代码：

```python
import pandas as pd

from hot_stock_agent.agents.collectors import popularity


def test_popularity_collect_uses_cached_dc_hot(monkeypatch):
    calls = {"cached": 0, "slow": 0}

    ths_df = pd.DataFrame([{"ts_code": "000001.SZ", "rank": 1}])
    limit_df = pd.DataFrame([{"ts_code": "000001.SZ", "limit": "U"}])

    monkeypatch.setattr("hot_stock_agent.utils.ths_client.get_hot_stocks", lambda: ths_df)
    monkeypatch.setattr(popularity.tc, "get_dc_hot_cached", lambda trade_date: calls.__setitem__("cached", calls["cached"] + 1) or None)
    monkeypatch.setattr(popularity.tc, "get_dc_hot", lambda trade_date: calls.__setitem__("slow", calls["slow"] + 1) or None)
    monkeypatch.setattr(popularity.tc, "get_limit_list_d_all", lambda trade_date: limit_df)

    result = popularity.collect(["000001.SZ"], "20260515")

    assert calls["cached"] == 1
    assert calls["slow"] == 0
    assert result["ths_hot"] is not None
    assert result["limit_list"] is not None
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v38_popularity_fast_source.py -v
```

Expected: 当前代码仍调用 `get_dc_hot()`，测试失败。

- [ ] **Step 3: 实现最小代码**

在 `popularity.collect()` 中把：

```python
df = tc.get_dc_hot(trade_date)
```

改为：

```python
df = tc.get_dc_hot_cached(trade_date)
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v38_popularity_fast_source.py -v
```

Expected: PASS。

## Task 3: 验证和执行记录

**Files:**
- Modify: `docs/superpowers/plans/2026-05-16-hot-stock-agent-v38-popularity-fast-source.md`

- [ ] **Step 1: 跑相关测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v34_fast_cache.py hot_stock_agent/tests/test_v38_popularity_fast_source.py -v
```

Expected: PASS。

- [ ] **Step 2: 跑全量测试**

Run:

```powershell
python -m pytest hot_stock_agent -v
```

Expected: PASS。

- [ ] **Step 3: 跑真实盘前流程**

Run:

```powershell
python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v38_popularity_fast_verify
```

Expected:

- `data_quality_report.json` 存在。
- `collector_timings` 中存在 `popularity`。
- `optimization_hints` 中能看到新的耗时结果。

- [ ] **Step 4: 写回执行记录**

记录：

- 相关测试结果。
- 全量测试结果。
- 真实流程总耗时。
- `popularity` 新耗时。
- `dc_hot` 是否仍缺失。

## 自检记录

- 已覆盖设计文档验收标准。
- 没有 TBD/TODO。
- 测试步骤先失败再实现。
- 不改变评分、候选池、交易策略。
- 当天盘前/盘中仍不使用旧本地文件冒充实时数据。

## 执行记录

### 2026-05-16 实现结果

已完成 V3.8：

- 新增 `dc_hot_path(trade_date)`，保存东方财富热榜按交易日快照。
- 新增 `get_dc_hot_no_retry(trade_date)`，避免 Tushare 限频时进入 `safe_call()` 的二次重试和 5 秒等待。
- 新增 `get_dc_hot_cached(trade_date)`，历史日期本地优先，当天未收盘远端严格优先。
- `popularity.collect()` 已从 `get_dc_hot()` 切换到 `get_dc_hot_cached()`。
- 未改变 popularity 评分逻辑、候选池逻辑、交易策略。

### 2026-05-16 测试结果

- 红灯测试已确认：
  - `test_dc_hot_cached_uses_local_first_for_finalized_date` 初始失败，原因是 `get_dc_hot_cached()` 不存在。
  - `test_popularity_collect_uses_cached_dc_hot` 初始失败，原因是 `popularity.collect()` 仍调用旧的 `get_dc_hot()`。
- 相关测试：`python -m pytest hot_stock_agent/tests/test_v34_fast_cache.py hot_stock_agent/tests/test_v38_popularity_fast_source.py -v`，结果 `6 passed`。
- 全量测试：`python -m pytest hot_stock_agent -v`，结果 `79 passed`。

### 2026-05-16 真实流程验证

运行命令：

```powershell
python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v38_popularity_fast_verify
```

验证结果：

- 外部计时：约 `73.6` 秒。
- 程序内部总耗时：`71.99` 秒。
- 输出目录：`hot_stock_agent/output/reports/20260515_v38_popularity_fast_verify`。
- 已生成：`data_quality_report.json`、`data_quality_report.md`。

Collector 耗时：

- `capital_flow`: `11.05` 秒，缺失 `hsgt_top10`。
- `market_context`: `9.70` 秒，无缺失。
- `popularity`: `7.27` 秒，缺失 `dc_hot`。
- `institutional`: `3.93` 秒，无缺失。
- `technical`: `0.01` 秒，无缺失。

对比 V3.7：

- V3.7 `popularity`: `14.13` 秒。
- V3.8 `popularity`: `7.27` 秒。
- 降低约 `6.86` 秒，约 `48.5%`。

剩余问题：

- `dc_hot` 仍然因为 Tushare 限频缺失，但已经快速失败，不再长时间阻塞。
- `limit_list_d` 仍在多个流程点触发限频，后续应做全局复用或快照预热。
- 下一优先级已从 `popularity` 转移到 `capital_flow` 和 `market_context`。
