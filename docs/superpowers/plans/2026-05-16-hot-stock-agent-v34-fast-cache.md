# Hot Stock Agent V3.4 本地快照加速 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 对慢变数据增加本地快照优先和日级缓存，减少盘前重复运行耗时，同时保持实时数据失败不使用旧文件兜底。

**Architecture:** 复用现有 `local_data_store` JSON 快照体系。技术面在已完成交易日先读本地快照；机构研报和东财概念板块新增快照路径与缓存包装；实时数据路径不改。

**Tech Stack:** Python、pandas、pytest、现有 `hot_stock_agent.utils.local_data_store`。

---

## 文件结构

- 修改：`hot_stock_agent/utils/local_data_store.py`
  - 新增 `institutional_report_path()` 和 `dc_concept_path()`。
- 修改：`hot_stock_agent/utils/tushare_client.py`
  - 新增 `get_dc_concept_cached()`。
- 修改：`hot_stock_agent/agents/collectors/concept.py`
  - 用 `get_dc_concept_cached()` 替代直接远程查询。
- 修改：`hot_stock_agent/agents/collectors/technical.py`
  - 已完成交易日先读本地技术快照。
- 修改：`hot_stock_agent/agents/collectors/institutional.py`
  - 东财逐股研报增加日级本地缓存。
- 测试：`hot_stock_agent/tests/test_v34_fast_cache.py`
  - 覆盖技术面本地优先、机构研报缓存、东财概念缓存。

## Task 1: 增加本地快照路径

**Files:**
- Modify: `hot_stock_agent/utils/local_data_store.py`
- Test: `hot_stock_agent/tests/test_v34_fast_cache.py`

- [ ] **Step 1: 写路径测试**

```python
from hot_stock_agent.utils.local_data_store import dc_concept_path, institutional_report_path


def test_v34_paths_are_stable():
    assert str(dc_concept_path("20260515")).endswith("data\\snapshots\\dc_concept\\20260515.json")
    assert str(institutional_report_path("20260515", "000001.SZ")).endswith(
        "data\\snapshots\\institutional_report\\20260515\\000001.SZ.json"
    )
```

- [ ] **Step 2: 实现路径函数**

```python
def dc_concept_path(trade_date: str) -> Path:
    return SNAPSHOT_DIR / "dc_concept" / f"{trade_date}.json"


def institutional_report_path(trade_date: str, ts_code: str) -> Path:
    return SNAPSHOT_DIR / "institutional_report" / trade_date / f"{_safe_name(ts_code)}.json"
```

- [ ] **Step 3: 运行测试**

Run: `python -m pytest hot_stock_agent/tests/test_v34_fast_cache.py::test_v34_paths_are_stable -v`

Expected: PASS。

## Task 2: 东财概念板块缓存

**Files:**
- Modify: `hot_stock_agent/utils/tushare_client.py`
- Modify: `hot_stock_agent/agents/collectors/concept.py`
- Test: `hot_stock_agent/tests/test_v34_fast_cache.py`

- [ ] **Step 1: 写缓存测试**

```python
import pandas as pd
from hot_stock_agent.utils import tushare_client as tc


def test_dc_concept_cached_uses_local_first_for_finalized_date(monkeypatch, tmp_path):
    calls = {"fetch": 0}

    def fake_get_or_fetch_frame(path, fetcher, meta, ttl_days=None, policy=None, **kwargs):
        calls["policy"] = policy
        return pd.DataFrame([{"trade_date": "20260515", "name": "测试概念"}])

    monkeypatch.setattr(tc, "_is_finalized_trade_date", lambda trade_date: True)
    monkeypatch.setattr("hot_stock_agent.utils.local_data_store.get_or_fetch_frame", fake_get_or_fetch_frame)

    df = tc.get_dc_concept_cached("20260515")

    assert len(df) == 1
    assert calls["policy"] == "local_first"
```

- [ ] **Step 2: 实现 `get_dc_concept_cached()`**

```python
def get_dc_concept_cached(trade_date: str, idx_type: str = "概念板块"):
    from .local_data_store import (
        POLICY_LOCAL_FIRST,
        POLICY_REMOTE_FIRST_STRICT,
        dc_concept_path,
        get_or_fetch_frame,
    )

    return get_or_fetch_frame(
        dc_concept_path(trade_date),
        lambda: get_dc_concept(trade_date, idx_type=idx_type),
        {"dataset": "dc_concept", "trade_date": trade_date, "source": "tushare"},
        ttl_days=None,
        policy=POLICY_LOCAL_FIRST if _is_finalized_trade_date(trade_date) else POLICY_REMOTE_FIRST_STRICT,
    )
```

- [ ] **Step 3: 切换概念采集调用**

把 `concept.collect_for_refine_pool()` 中：

```python
df = tc.get_dc_concept(trade_date)
```

改为：

```python
df = tc.get_dc_concept_cached(trade_date)
```

- [ ] **Step 4: 运行测试**

Run: `python -m pytest hot_stock_agent/tests/test_v34_fast_cache.py::test_dc_concept_cached_uses_local_first_for_finalized_date -v`

Expected: PASS。

## Task 3: 技术面已完成交易日本地优先

**Files:**
- Modify: `hot_stock_agent/agents/collectors/technical.py`
- Test: `hot_stock_agent/tests/test_v34_fast_cache.py`

- [ ] **Step 1: 写本地优先测试**

```python
import pandas as pd
from hot_stock_agent.agents.collectors import technical


def test_technical_collect_uses_local_snapshots_for_finalized_date(monkeypatch):
    calls = {"remote": 0}

    def fake_load(kind, trade_date, candidate_pool):
        return pd.DataFrame([{"ts_code": "000001.SZ", "kind": kind}])

    def fake_remote(*args, **kwargs):
        calls["remote"] += 1
        return None

    monkeypatch.setattr(technical, "_technical_snapshot_local_first", lambda trade_date: True)
    monkeypatch.setattr(technical, "_load_technical_frame", fake_load)
    monkeypatch.setattr(technical, "get_kline_batch", fake_remote)

    result = technical.collect(["000001.SZ"], "20260515")

    assert calls["remote"] == 0
    assert result["factor_pro"] is not None
    assert result["daily_basic"] is not None
    assert result["daily"] is not None
```

- [ ] **Step 2: 增加本地优先辅助函数**

```python
def _technical_snapshot_local_first(trade_date: str) -> bool:
    from datetime import datetime

    today = datetime.now().strftime("%Y%m%d")
    if trade_date < today:
        return True
    if trade_date > today:
        return False
    return datetime.now().hour >= 16
```

- [ ] **Step 3: 修改 `collect()` 开头**

```python
    if _technical_snapshot_local_first(trade_date):
        local_result = {
            "factor_pro": _load_technical_frame("factor_pro", trade_date, candidate_pool),
            "daily_basic": _load_technical_frame("daily_basic", trade_date, candidate_pool),
            "daily": _load_technical_frame("daily", trade_date, candidate_pool),
        }
        if local_result["factor_pro"] is not None and local_result["daily_basic"] is not None:
            print("[technical] local snapshot hit, skip remote technical collectors")
            return local_result
```

- [ ] **Step 4: 运行测试**

Run: `python -m pytest hot_stock_agent/tests/test_v34_fast_cache.py::test_technical_collect_uses_local_snapshots_for_finalized_date -v`

Expected: PASS。

## Task 4: 机构研报日级缓存

**Files:**
- Modify: `hot_stock_agent/agents/collectors/institutional.py`
- Test: `hot_stock_agent/tests/test_v34_fast_cache.py`

- [ ] **Step 1: 写缓存命中测试**

```python
import pandas as pd
from hot_stock_agent.agents.collectors import institutional


def test_institutional_report_cache_hit_skips_eastmoney(monkeypatch):
    calls = {"remote": 0}

    def fake_load_report(code, trade_date):
        return pd.DataFrame([{"query_code": code, "title": "本地研报"}])

    def fake_get_reports(code, max_pages=1):
        calls["remote"] += 1
        return None

    monkeypatch.setattr(institutional, "_load_cached_report", fake_load_report)
    monkeypatch.setattr(institutional, "_save_cached_report", lambda code, trade_date, df: None)
    monkeypatch.setattr(institutional.tc, "get_broker_recommend", lambda month: None)
    monkeypatch.setattr("hot_stock_agent.utils.eastmoney_client.get_reports", fake_get_reports)
    monkeypatch.setattr(institutional.time, "sleep", lambda seconds: None)

    result = institutional.collect(["000001.SZ"], "20260515")

    assert calls["remote"] == 0
    assert result["report_rc"] is not None
    assert result["report_rc"]["ts_code"].tolist() == ["000001.SZ"]
```

- [ ] **Step 2: 实现缓存读写辅助函数**

```python
def _load_cached_report(code: str, trade_date: str) -> pd.DataFrame | None:
    from ...utils.local_data_store import institutional_report_path, load_frame

    return load_frame(institutional_report_path(trade_date, code), ttl_days=None, allow_stale=True)


def _save_cached_report(code: str, trade_date: str, df: pd.DataFrame):
    from ...utils.local_data_store import _write_frame, institutional_report_path

    if df is None or df.empty:
        return
    _write_frame(
        institutional_report_path(trade_date, code),
        df,
        {"dataset": "institutional_report", "trade_date": trade_date, "ts_code": code, "source": "eastmoney"},
    )
```

- [ ] **Step 3: 在逐股循环中先读缓存**

在 `for code in elite:` 内先调用 `_load_cached_report(code, trade_date)`。命中时加入 `report_data`，不调用远程；未命中时再调用 `get_reports()`，成功后保存。

- [ ] **Step 4: 运行测试**

Run: `python -m pytest hot_stock_agent/tests/test_v34_fast_cache.py::test_institutional_report_cache_hit_skips_eastmoney -v`

Expected: PASS。

## Task 5: 全量验证和真实运行

**Files:**
- Modify: `docs/superpowers/plans/2026-05-16-hot-stock-agent-v34-fast-cache.md`

- [ ] **Step 1: 运行 V3.4 测试**

Run: `python -m pytest hot_stock_agent/tests/test_v34_fast_cache.py -v`

Expected: PASS。

- [ ] **Step 2: 运行全量测试**

Run: `python -m pytest hot_stock_agent -v`

Expected: 全部通过。

- [ ] **Step 3: 真实盘前流程验证**

Run:

```powershell
python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v34_fast_cache_verify
```

Expected:

- 输出目录生成。
- `top20_report_input.json` 包含 20 条。
- `overnight_context.json` 包含 `refine_pool`。
- 日志出现技术面或机构研报本地缓存命中。

- [ ] **Step 4: 写回执行记录**

把测试结果、真实运行耗时、候选池数量、精查池数量、Top20 数量写回本计划文档。

## 自检

- 本计划覆盖设计文档中的技术面、机构研报、东财概念板块三项慢变数据缓存。
- 不触碰实时资金、分时、盘中行情的失败兜底规则。
- 不引入数据库和并发。
- 每个实现任务都有对应测试和验证命令。

## 执行记录（2026-05-16）

已完成：

- 新增 `dc_concept_path()` 和 `institutional_report_path()`。
- 新增 `get_dc_concept_cached()`，已完成交易日走本地优先，未完成交易日远程优先严格。
- `concept.collect_for_refine_pool()` 已切换到 `get_dc_concept_cached()`。
- `technical.collect()` 对已完成交易日先读本地技术快照，命中 `factor_pro` 和 `daily_basic` 后跳过远程技术采集。
- `institutional.collect()` 对东财逐股研报增加日级缓存，命中本地时跳过东财远程请求。
- 新增 `hot_stock_agent/tests/test_v34_fast_cache.py`，覆盖路径、东财概念缓存、技术面本地优先、机构研报缓存。

测试结果：

- `python -m pytest hot_stock_agent/tests/test_v34_fast_cache.py -v`：4 passed。
- `python -m pytest hot_stock_agent/tests/test_v33_concept_light.py hot_stock_agent/tests/test_v34_fast_cache.py -v`：7 passed。
- `python -m pytest hot_stock_agent -v`：67 passed。

真实运行记录：

- 第一次 V3.4 运行：
  - 命令：`python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v34_fast_cache_verify`
  - 耗时约 380 秒。
  - 技术面命中本地快照，耗时约 0.1 秒。
  - 东财概念板块首次保存本地快照。
  - 机构研报仍在补缓存，耗时约 59.8 秒。
  - 概念精查出现 2 次 8 秒超时。
  - 输出 Top20 正常，候选池 172 只，精查池 50 只。
- 第二次 V3.4 热缓存运行：
  - 命令：`python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v34_fast_cache_verify2`
  - 耗时约 212 秒。
  - 技术面本地快照命中，耗时约 0.0 秒。
  - 东财概念板块本地快照命中。
  - 机构研报大量命中本地缓存，耗时约 21.9 秒。
  - 概念精查出现 5 次 8 秒超时。
  - 输出 Top20 正常，候选池 172 只，精查池 50 只。

追加修正：

- 将 `CONCEPT_DETAIL_TIMEOUT_SECONDS` 从 8.0 秒收紧到 3.0 秒。
- 理由：概念明细是增强信号，不应让少数缺失股票反复拖慢盘前主流程；本地命中仍完整使用，远程缺失快速跳过。
- 修正后全量测试：
  - `python -m pytest hot_stock_agent -v`
  - 结果：67 passed。
- 第三次 V3.4 热缓存运行：
  - 命令：`python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v34_fast_cache_verify3`
  - 耗时约 117.5 秒。
  - 技术面本地快照命中，耗时约 0.0 秒。
  - 机构研报本地缓存命中，耗时约 3.9 秒。
  - 东财概念板块本地快照命中。
  - 概念精查出现 13 次 3 秒超时，均快速跳过，主流程正常完成。
  - 输出 Top20 正常，候选池 172 只，精查池 50 只。

仍需关注：

- 市场环境、实时资金、热度等实时数据仍有自然耗时，不能用旧本地文件兜底。
- 机构研报对无缓存且无研报股票仍会发起远程请求；如果后续仍偏慢，再做“空结果日级缓存”。
- 概念明细仍存在重复超时股票；下一轮可做“空结果/超时结果短 TTL 缓存”，避免同一天重复探测同一批缺失股票。
