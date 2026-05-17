# Hot Stock Agent V3.5 概念空结果缓存与同花顺题材补充 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让 Tushare `concept_detail` 空结果快速缓存，并用同花顺 reason 补充题材解释，减少盘前精查无效等待。

**Architecture:** 在 Tushare client 增加 concept_detail no-retry 缓存路径；在信号处理器中把同花顺 reason 写入 raw，并作为 concept 维度的低权重补充信号。

**Tech Stack:** Python、pandas、pytest、现有 JSON 本地缓存。

---

## 文件结构

- 修改：`hot_stock_agent/utils/tushare_client.py`
  - 新增 `get_concept_detail_no_retry()`。
  - `get_concept_detail_cached()` 改用 no-retry fetcher，并允许空结果保存。
- 修改：`hot_stock_agent/utils/local_data_store.py`
  - 支持 `cache_empty=True`，允许空 DataFrame 写入缓存。
- 修改：`hot_stock_agent/agents/processors/signal_processor.py`
  - 保存同花顺 `reason`。
  - 用 reason 做轻量题材补充。
- 测试：`hot_stock_agent/tests/test_v35_concept_empty_reason.py`
  - 覆盖空结果缓存、缓存命中、reason 补充分。

## Task 1: 本地缓存支持空 DataFrame

**Files:**
- Modify: `hot_stock_agent/utils/local_data_store.py`
- Test: `hot_stock_agent/tests/test_v35_concept_empty_reason.py`

- [ ] **Step 1: 写空缓存测试**

```python
import pandas as pd

from hot_stock_agent.utils.local_data_store import get_or_fetch_frame, POLICY_TTL_CACHE


def test_get_or_fetch_frame_can_cache_empty_frame(tmp_path):
    path = tmp_path / "empty.json"

    df = get_or_fetch_frame(
        path,
        lambda: pd.DataFrame(columns=["ts_code", "concept_name", "id"]),
        {"dataset": "concept_detail"},
        ttl_days=30,
        policy=POLICY_TTL_CACHE,
        cache_empty=True,
    )

    assert df is not None
    assert df.empty
    assert path.exists()

    calls = {"fetch": 0}

    def fetch_again():
        calls["fetch"] += 1
        return pd.DataFrame([{"ts_code": "SHOULD_NOT_FETCH"}])

    cached = get_or_fetch_frame(
        path,
        fetch_again,
        {"dataset": "concept_detail"},
        ttl_days=30,
        policy=POLICY_TTL_CACHE,
        cache_empty=True,
    )

    assert calls["fetch"] == 0
    assert cached.empty
```

- [ ] **Step 2: 修改实现**

给 `get_or_fetch_frame()` 增加参数：

```python
cache_empty: bool = False
```

把保存条件改为：

```python
    if df is not None and (not df.empty or cache_empty):
        save_meta = {**meta, "policy": policy}
        if df.empty:
            save_meta["empty"] = True
            save_meta["empty_reason"] = "no_rows"
        _write_frame(path, df, save_meta)
        print(f"[datastore] saved {path} rows={len(df)}")
        return df
```

- [ ] **Step 3: 运行测试**

Run: `python -m pytest hot_stock_agent/tests/test_v35_concept_empty_reason.py::test_get_or_fetch_frame_can_cache_empty_frame -v`

Expected: PASS。

## Task 2: concept_detail no-retry + 空缓存

**Files:**
- Modify: `hot_stock_agent/utils/tushare_client.py`
- Test: `hot_stock_agent/tests/test_v35_concept_empty_reason.py`

- [ ] **Step 1: 写 no-retry 空结果测试**

```python
import pandas as pd

from hot_stock_agent.utils import tushare_client as tc


def test_concept_detail_cached_saves_empty_without_safe_call_retry(monkeypatch):
    calls = {"raw": 0}

    class FakePro:
        def concept_detail(self, **kwargs):
            calls["raw"] += 1
            return pd.DataFrame(columns=["ts_code", "concept_name", "id"])

    monkeypatch.setattr(tc, "get_pro", lambda: FakePro())

    df = tc.get_concept_detail_no_retry("688478.SH")

    assert calls["raw"] == 1
    assert df is not None
    assert df.empty
```

- [ ] **Step 2: 实现 no-retry 函数**

```python
def get_concept_detail_no_retry(ts_code: str):
    try:
        return get_pro().concept_detail(ts_code=ts_code, fields="ts_code,concept_name,id")
    except Exception as e:
        print(f"[tushare] concept_detail no-retry failed {ts_code}: {str(e)[:120]}")
        return None
```

- [ ] **Step 3: 修改 `get_concept_detail_cached()`**

把 fetcher 从 `get_concept_detail(ts_code)` 改为 `get_concept_detail_no_retry(ts_code)`，并传入 `cache_empty=True`。

- [ ] **Step 4: 运行测试**

Run: `python -m pytest hot_stock_agent/tests/test_v35_concept_empty_reason.py::test_concept_detail_cached_saves_empty_without_safe_call_retry -v`

Expected: PASS。

## Task 3: 同花顺 reason 写入 raw

**Files:**
- Modify: `hot_stock_agent/agents/processors/signal_processor.py`
- Test: `hot_stock_agent/tests/test_v35_concept_empty_reason.py`

- [ ] **Step 1: 写 reason raw 测试**

```python
import pandas as pd

from hot_stock_agent.agents.processors.signal_processor import process_signals


def test_ths_reason_is_stored_in_raw():
    scores = process_signals(
        {"ths_hot": pd.DataFrame([{"ts_code": "000001.SZ", "rank": 1, "reason": "人工智能+机器人"}])},
        {},
        {},
        {},
        {},
        ["000001.SZ"],
    )

    raw = scores["000001.SZ"]["raw"]
    assert raw["ths_reason"] == "人工智能+机器人"
    assert raw["ths_reason_tags"] == ["人工智能", "机器人"]
```

- [ ] **Step 2: 实现 reason 提取**

在 `_score_popularity()` 处理 ths 行时增加：

```python
                reason = str(row.get("reason", "") or "").strip()
                if reason:
                    tags = [item.strip() for item in reason.replace("，", "+").replace("、", "+").split("+") if item.strip()]
                    scores[code]["raw"]["ths_reason"] = reason
                    scores[code]["raw"]["ths_reason_tags"] = tags[:8]
```

- [ ] **Step 3: 运行测试**

Run: `python -m pytest hot_stock_agent/tests/test_v35_concept_empty_reason.py::test_ths_reason_is_stored_in_raw -v`

Expected: PASS。

## Task 4: reason 轻量补题材分

**Files:**
- Modify: `hot_stock_agent/agents/processors/signal_processor.py`
- Test: `hot_stock_agent/tests/test_v35_concept_empty_reason.py`

- [ ] **Step 1: 写 reason_only 题材补分测试**

```python
import pandas as pd

from hot_stock_agent.agents.processors.signal_processor import process_signals


def test_ths_reason_adds_light_concept_score_without_concept_detail():
    scores = process_signals(
        {"ths_hot": pd.DataFrame([{"ts_code": "000001.SZ", "rank": 3, "reason": "人工智能+机器人"}])},
        {},
        {},
        {"concept_detail": None, "dc_concept": None, "limit_list_d_all": None},
        {},
        ["000001.SZ"],
    )

    item = scores["000001.SZ"]
    assert item["raw"]["concept_reason_score"] > 0
    assert item["concept"] >= item["raw"]["concept_reason_score"]
    assert item["data_quality"]["concept"] == "reason_only"
```

- [ ] **Step 2: 实现轻量补分**

在 `_score_concept()` 最终汇总 concept 分数前或后加入：

```python
    for code in scores:
        tags = scores[code]["raw"].get("ths_reason_tags", [])
        if tags and not scores[code]["raw"].get("concept_count"):
            reason_score = min(35.0, 12.0 + 4.0 * len(tags))
            scores[code]["raw"]["concept_reason_score"] = reason_score
            scores[code]["concept"] = max(scores[code]["concept"], reason_score)
            scores[code]["data_quality"]["concept"] = "reason_only"
```

- [ ] **Step 3: 运行测试**

Run: `python -m pytest hot_stock_agent/tests/test_v35_concept_empty_reason.py::test_ths_reason_adds_light_concept_score_without_concept_detail -v`

Expected: PASS。

## Task 5: 验证与真实运行

- [ ] **Step 1: V3.5 测试**

Run: `python -m pytest hot_stock_agent/tests/test_v35_concept_empty_reason.py -v`

Expected: PASS。

- [ ] **Step 2: 相关测试**

Run: `python -m pytest hot_stock_agent/tests/test_v33_concept_light.py hot_stock_agent/tests/test_v34_fast_cache.py -v`

Expected: PASS。

- [ ] **Step 3: 全量测试**

Run: `python -m pytest hot_stock_agent -v`

Expected: PASS。

- [ ] **Step 4: 真实盘前验证**

Run:

```powershell
python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v35_concept_empty_reason_verify
```

Expected:

- 输出 Top20。
- 已知 13 只空概念股票不再触发 3 秒超时。
- 日志显示空结果缓存保存或命中。
- 同花顺 reason 写入 raw。

- [ ] **Step 5: 写回执行记录**

把测试结果、真实运行耗时、Top20 输出、空缓存命中情况写回本计划。

## 执行记录（2026-05-16）

已完成：

- `local_data_store.get_or_fetch_frame()` 新增 `cache_empty=True`，支持保存空 DataFrame。
- `tushare_client.get_concept_detail_no_retry()` 新增 no-retry 查询路径，空结果立即返回。
- `get_concept_detail_cached()` 已切换到 no-retry fetcher，并允许空结果缓存。
- `signal_processor._score_popularity()` 已写入同花顺 `ths_reason` 和 `ths_reason_tags`。
- `signal_processor._score_concept()` 已使用 `ths_reason_tags` 做轻量题材补分，数据质量标记为 `reason_only`。
- 更新旧测试 `test_v3_concept_blocker.py`，改为 mock 新的 `get_concept_detail_cached()` 入口。
- 清理了一次全量测试误生成的 `000000.SZ` 到 `000019.SZ` 概念缓存文件。

测试结果：

- `python -m pytest hot_stock_agent/tests/test_v35_concept_empty_reason.py -v`：4 passed。
- `python -m pytest hot_stock_agent/tests/test_v33_concept_light.py hot_stock_agent/tests/test_v34_fast_cache.py hot_stock_agent/tests/test_v35_concept_empty_reason.py -v`：11 passed。
- `python -m pytest hot_stock_agent/tests/test_v3_concept_blocker.py hot_stock_agent/tests/test_v35_concept_empty_reason.py -v`：5 passed。
- `python -m pytest hot_stock_agent -v`：71 passed。

真实运行验证：

- 第一次 V3.5 运行：
  - 命令：`python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v35_concept_empty_reason_verify`
  - 耗时约 78.5 秒。
  - 13 只已知 Tushare 空概念股票全部保存 `rows=0` 空缓存。
  - `timeout after 3.0s` 数量：0。
  - 输出 Top20 正常，候选池 172 只，精查池 50 只。
- 第二次 V3.5 热缓存运行：
  - 命令：`python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v35_concept_empty_reason_verify2`
  - 耗时约 77.6 秒。
  - 13 只空概念股票全部命中本地空缓存。
  - `timeout after 3.0s` 数量：0。
  - 输出 Top20 正常。

结论：

- 这批“超时”股票的根因已经从等待重试改为快速确认空结果。
- V3.5 后，概念精查不再被无概念明细股票拖慢。
- 同花顺 reason 已进入信号层，可作为概念明细缺失时的轻量题材解释。
