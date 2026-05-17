# hot_stock_agent V3.9 Capital Flow Fast Path Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 降低 `capital_flow` 的重复北向请求和资金 fallback 等待时间。

**Architecture:** `run_collectors()` 创建共享北向资金缓存，并传给 `capital_flow` 和 `market_context`；`capital_flow` 改用 Tushare no-retry 资金流接口，并从 settings 读取 fallback 数量和超时。

**Tech Stack:** Python 3.10, pandas, pytest, 现有 collector/supervisor 架构。

---

## 文件结构

- 修改：`hot_stock_agent/config/settings.py`
  - 增加资金 fallback 配置。
- 修改：`hot_stock_agent/utils/tushare_client.py`
  - 增加 `get_moneyflow_dc_no_retry()`。
- 修改：`hot_stock_agent/agents/collectors/capital_flow.py`
  - 支持传入 `north_flow`，改用 no-retry，配置化 fallback。
- 修改：`hot_stock_agent/agents/collectors/market_context.py`
  - 支持传入 `north_flow`。
- 修改：`hot_stock_agent/agents/supervisor.py`
  - 在默认 collector 顺序下共享北向资金。
- 新建：`hot_stock_agent/tests/test_v39_capital_flow_fast_path.py`
  - 增加共享北向和 no-retry 测试。
- 修改：本计划文件
  - 写回执行记录。

## Task 1: collector 支持传入北向资金

**Files:**
- Modify: `hot_stock_agent/agents/collectors/capital_flow.py`
- Modify: `hot_stock_agent/agents/collectors/market_context.py`
- Create: `hot_stock_agent/tests/test_v39_capital_flow_fast_path.py`

- [ ] **Step 1: 写失败测试**

测试代码：

```python
import pandas as pd

from hot_stock_agent.agents.collectors import capital_flow, market_context


def test_capital_flow_uses_injected_north_flow(monkeypatch):
    calls = {"north": 0}
    north = {"hgt": [1.0], "sgt": [2.0]}

    monkeypatch.setattr(
        "hot_stock_agent.utils.ths_client.get_north_flow",
        lambda: calls.__setitem__("north", calls["north"] + 1) or None,
    )
    monkeypatch.setattr(capital_flow.tc, "get_moneyflow_dc_no_retry", lambda trade_date: None)
    monkeypatch.setattr(capital_flow.tc, "get_margin_change", lambda prev_date2, prev_date: None)
    monkeypatch.setattr("hot_stock_agent.utils.akshare_client.get_stock_fund_flow", lambda code: None)

    result = capital_flow.collect(["000001.SZ"], "20260515", "20260514", "20260513", north_flow=north)

    assert calls["north"] == 0
    assert result["north_flow"] == north


def test_market_context_uses_injected_north_flow(monkeypatch):
    calls = {"north": 0}
    north = {"hgt": [1.0], "sgt": [2.0]}

    monkeypatch.setattr(
        "hot_stock_agent.utils.ths_client.get_north_flow",
        lambda: calls.__setitem__("north", calls["north"] + 1) or None,
    )
    monkeypatch.setattr(market_context.tc, "get_daily_info", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_limit_list_d_all", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_dc_concept", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_index_daily", lambda ts_code, trade_date: None)
    monkeypatch.setattr("hot_stock_agent.utils.iwencai_client.get_top_sectors", lambda n: [])

    ctx = market_context.collect(["000001.SZ"], "20260515", north_flow=north)

    assert calls["north"] == 0
    assert ctx.north_flow_total == 3.0
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v39_capital_flow_fast_path.py -v
```

Expected: 函数不支持 `north_flow` 参数，测试失败。

- [ ] **Step 3: 实现最小代码**

`capital_flow.collect()` 签名改为：

```python
def collect(candidate_pool: list, trade_date: str, prev_date: str, prev_date2: str, north_flow: dict | None = None) -> dict:
```

如果 `north_flow is None`，再调用 `get_north_flow()`。

`market_context.collect()` 签名改为：

```python
def collect(candidate_pool: list, trade_date: str, north_flow: dict | None = None) -> MarketContext:
```

如果 `north_flow is None`，再调用 `get_north_flow()`。

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v39_capital_flow_fast_path.py -v
```

Expected: PASS。

## Task 2: moneyflow no-retry 和 fallback 配置化

**Files:**
- Modify: `hot_stock_agent/config/settings.py`
- Modify: `hot_stock_agent/utils/tushare_client.py`
- Modify: `hot_stock_agent/agents/collectors/capital_flow.py`
- Modify: `hot_stock_agent/tests/test_v39_capital_flow_fast_path.py`

- [ ] **Step 1: 写失败测试**

追加测试：

```python
def test_capital_flow_uses_no_retry_and_configured_backup_limit(monkeypatch):
    calls = {"no_retry": 0, "backup": []}

    monkeypatch.setattr(capital_flow.tc, "get_moneyflow_dc_no_retry", lambda trade_date: calls.__setitem__("no_retry", calls["no_retry"] + 1) or None)
    monkeypatch.setattr(capital_flow.tc, "get_margin_change", lambda prev_date2, prev_date: None)
    monkeypatch.setattr(capital_flow.settings, "CAPITAL_FLOW_BACKUP_FUND_FLOW_MAX", 1, raising=False)
    monkeypatch.setattr(capital_flow.settings, "CAPITAL_FLOW_BACKUP_FUND_FLOW_TIMEOUT", 1.0, raising=False)
    monkeypatch.setattr("hot_stock_agent.utils.baostock_client._run_with_timeout", lambda fn, timeout, code: fn(code))

    def fake_fund_flow(code):
        calls["backup"].append(code)
        return pd.DataFrame([{"ts_code": code, "net_amount": 100.0}])

    monkeypatch.setattr("hot_stock_agent.utils.akshare_client.get_stock_fund_flow", fake_fund_flow)

    result = capital_flow.collect(
        ["000001.SZ", "000002.SZ"],
        "20260515",
        "20260514",
        "20260513",
        north_flow={"hgt": [0], "sgt": [0]},
    )

    assert calls["no_retry"] == 1
    assert calls["backup"] == ["000001.SZ"]
    assert len(result["moneyflow_dc"]) == 1
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v39_capital_flow_fast_path.py::test_capital_flow_uses_no_retry_and_configured_backup_limit -v
```

Expected: `get_moneyflow_dc_no_retry` 不存在或 collector 未调用，测试失败。

- [ ] **Step 3: 实现最小代码**

`settings.py` 增加：

```python
CAPITAL_FLOW_BACKUP_FUND_FLOW_MAX = 2
CAPITAL_FLOW_BACKUP_FUND_FLOW_TIMEOUT = 5.0
```

`tushare_client.py` 增加：

```python
def get_moneyflow_dc_no_retry(trade_date: str):
    try:
        return get_pro().moneyflow_dc(trade_date=trade_date)
    except Exception as e:
        print(f"[tushare] moneyflow_dc no-retry failed: {str(e)[:120]}")
        return None
```

`capital_flow.collect()` 中：

```python
df = tc.get_moneyflow_dc_no_retry(trade_date)
backup_max = getattr(settings, "CAPITAL_FLOW_BACKUP_FUND_FLOW_MAX", BACKUP_FUND_FLOW_MAX)
backup_timeout = getattr(settings, "CAPITAL_FLOW_BACKUP_FUND_FLOW_TIMEOUT", BACKUP_FUND_FLOW_TIMEOUT)
backup_pool = candidate_pool[:backup_max]
...
fdf = _run_with_timeout(get_stock_fund_flow, backup_timeout, code)
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v39_capital_flow_fast_path.py -v
```

Expected: PASS。

## Task 3: supervisor 共享北向资金

**Files:**
- Modify: `hot_stock_agent/agents/supervisor.py`
- Modify: `hot_stock_agent/tests/test_v39_capital_flow_fast_path.py`

- [ ] **Step 1: 写失败测试**

追加测试：

```python
from hot_stock_agent.agents import supervisor


def test_run_collectors_fetches_north_flow_once_for_capital_and_market(monkeypatch):
    calls = {"north": 0}
    north = {"hgt": [1.0], "sgt": [2.0]}

    monkeypatch.setattr(
        "hot_stock_agent.utils.ths_client.get_north_flow",
        lambda: calls.__setitem__("north", calls["north"] + 1) or north,
    )
    monkeypatch.setattr(supervisor, "_collect_popularity", lambda *args: {})
    monkeypatch.setattr(supervisor, "_collect_technical", lambda *args: {})
    monkeypatch.setattr(supervisor, "_collect_institutional", lambda *args: {})
    monkeypatch.setattr(supervisor, "_collect_capital_flow", lambda pool, trade_date, prev_date, prev_date2, north_flow=None: {"north_flow": north_flow})
    monkeypatch.setattr(supervisor, "_collect_market_context", lambda pool, trade_date, prev_date, prev_date2, north_flow=None: {"north_flow": north_flow})

    result = supervisor.run_collectors(["000001.SZ"], "20260515", "20260514", "20260513", include_concept=False)

    assert calls["north"] == 1
    assert result["capital_flow"]["north_flow"] == north
    assert result["market_context"]["north_flow"] == north
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v39_capital_flow_fast_path.py::test_run_collectors_fetches_north_flow_once_for_capital_and_market -v
```

Expected: 当前 supervisor 不传共享 north_flow，测试失败。

- [ ] **Step 3: 实现最小代码**

在 `run_collectors()` 中创建：

```python
shared = {}

def get_shared_north_flow():
    if "north_flow" not in shared:
        from ..utils.ths_client import get_north_flow
        shared["north_flow"] = get_north_flow()
    return shared["north_flow"]
```

执行 collector 时：

```python
if name in {"capital_flow", "market_context"}:
    results[name] = fn(candidate_pool, trade_date, prev_date, prev_date2, north_flow=get_shared_north_flow())
else:
    results[name] = fn(candidate_pool, trade_date, prev_date, prev_date2)
```

更新 `_collect_capital_flow()` 和 `_collect_market_context()` 包装函数签名，向 collector 传递 `north_flow`。

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v39_capital_flow_fast_path.py -v
```

Expected: PASS。

## Task 4: 验证和执行记录

**Files:**
- Modify: `docs/superpowers/plans/2026-05-16-hot-stock-agent-v39-capital-flow-fast-path.md`

- [ ] **Step 1: 跑相关测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v39_capital_flow_fast_path.py hot_stock_agent/tests/test_v3_capital_flow.py -v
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
python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v39_capital_flow_fast_verify
```

Expected:

- `data_quality_report.json` 存在。
- `collector_timings` 中存在 `capital_flow`。
- 日志中 `north` 只出现一次。

- [ ] **Step 4: 写回执行记录**

记录：

- 相关测试结果。
- 全量测试结果。
- 真实流程总耗时。
- `capital_flow` 新耗时。
- `north` 调用次数。

## 自检记录

- 已覆盖设计文档验收标准。
- 没有 TBD/TODO。
- 测试步骤先失败再实现。
- 不改变资金评分。
- 不使用旧本地文件冒充实时资金流。

## 执行记录

### 2026-05-16 实现结果

已完成 V3.9：

- `capital_flow.collect()` 支持注入 `north_flow`，传入时不再自行调用同花顺北向。
- `market_context.collect()` 支持注入 `north_flow`，传入时不再自行调用同花顺北向。
- `supervisor.run_collectors()` 在默认 collector 顺序下共享一次北向资金，传给 `capital_flow` 和 `market_context`。
- 新增 `get_moneyflow_dc_no_retry()`，Tushare 限频时快速失败，不再进入 `safe_call()` 的慢重试。
- 新增配置：
  - `CAPITAL_FLOW_BACKUP_FUND_FLOW_MAX = 2`
  - `CAPITAL_FLOW_BACKUP_FUND_FLOW_TIMEOUT = 5.0`
- `capital_flow` 的 AKShare fallback 从默认 3 只降为 2 只。
- 未改变资金评分、候选池、交易策略。

### 2026-05-16 测试结果

- 红灯测试已确认：
  - `test_capital_flow_uses_injected_north_flow` 初始失败，原因是 `capital_flow.collect()` 不支持 `north_flow` 参数。
  - `test_market_context_uses_injected_north_flow` 初始失败，原因是 `market_context.collect()` 不支持 `north_flow` 参数。
  - `test_capital_flow_uses_no_retry_and_configured_backup_limit` 初始失败，原因是 `capital_flow` 未接入 settings 和 no-retry 接口。
  - `test_run_collectors_fetches_north_flow_once_for_capital_and_market` 初始失败，原因是 `supervisor` 未共享北向资金。
- 相关测试：`python -m pytest hot_stock_agent/tests/test_v39_capital_flow_fast_path.py hot_stock_agent/tests/test_v3_capital_flow.py -v`，结果 `6 passed`。
- 全量测试：`python -m pytest hot_stock_agent -v`，结果 `83 passed`。

### 2026-05-16 真实流程验证

运行命令：

```powershell
python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v39_capital_flow_fast_verify
```

验证结果：

- 外部计时：约 `62.9` 秒。
- 程序内部总耗时：`61.51` 秒。
- 输出目录：`hot_stock_agent/output/reports/20260515_v39_capital_flow_fast_verify`。
- 已生成：`data_quality_report.json`、`data_quality_report.md`。
- 日志中 `[ths] north` 出现 `1` 次。
- 日志中 `moneyflow_dc no-retry` 出现 `1` 次。
- 日志中 `[capital_flow] fund_flow` 出现 `2` 次。

Collector 耗时：

- `market_context`: `9.70` 秒，无缺失。
- `popularity`: `7.66` 秒，缺失 `dc_hot`。
- `capital_flow`: `4.36` 秒，缺失 `hsgt_top10`。
- `institutional`: `3.85` 秒，无缺失。
- `technical`: `0.01` 秒，无缺失。

对比 V3.8：

- V3.8 `capital_flow`: `11.05` 秒。
- V3.9 `capital_flow`: `4.36` 秒。
- 降低约 `6.69` 秒，约 `60.5%`。

剩余问题：

- `market_context` 变成第一耗时项，主要来自全市场环境和板块排名采集。
- `limit_list_d` 仍在多个流程点触发限频，后续应考虑全局快照预热或一次采集多处复用。
- `hsgt_top10` 字段仍显示缺失，但该字段已废弃，实际北向资金通过 `north_flow` 提供。
