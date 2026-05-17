# hot_stock_agent V3.7 Collector Quality Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为盘前流程增加 collector 级结构化耗时、数据缺口和工程优化建议，让后续优化不再依赖人工翻日志。

**Architecture:** `run_collectors()` 在保持原有 collector 结果结构的基础上增加 `_meta.collectors`。质量报告读取 `_meta` 生成 `collector_timings` 和 `optimization_hints`，Markdown 同步展示。

**Tech Stack:** Python 3.10, pandas, pytest, 现有 `hot_stock_agent` 报告与 collector 模块。

---

## 文件结构

- 修改：`hot_stock_agent/agents/supervisor.py`
  - 负责在 collector 执行后生成 `_meta.collectors`。
- 修改：`hot_stock_agent/reports/quality_report.py`
  - 负责把 `_meta` 转换为质量报告字段和 Markdown。
- 修改：`hot_stock_agent/tests/test_v36_quality_report.py`
  - 增加质量报告兼容旧结构和消费 `_meta` 的测试。
- 新建：`hot_stock_agent/tests/test_v37_collector_meta.py`
  - 增加 `run_collectors()` 元信息测试。
- 修改：`docs/superpowers/plans/2026-05-16-hot-stock-agent-v37-collector-quality-optimization.md`
  - 记录执行结果。

## Task 1: 为 `run_collectors()` 增加 `_meta`

**Files:**
- Modify: `hot_stock_agent/agents/supervisor.py`
- Create: `hot_stock_agent/tests/test_v37_collector_meta.py`

- [ ] **Step 1: 写失败测试**

测试代码：

```python
from hot_stock_agent.agents import supervisor


def test_run_collectors_returns_structured_meta(monkeypatch):
    def fake_popularity(pool, trade_date, prev_date, prev_date2):
        return {"ths_hot": [{"ts_code": "000001.SZ"}], "dc_hot": None}

    def fake_capital_flow(pool, trade_date, prev_date, prev_date2):
        return {"moneyflow_dc": []}

    monkeypatch.setattr(supervisor, "_collect_popularity", fake_popularity)
    monkeypatch.setattr(supervisor, "_collect_capital_flow", fake_capital_flow)

    result = supervisor.run_collectors(
        ["000001.SZ"],
        trade_date="20260515",
        prev_date="20260514",
        prev_date2="20260513",
        include_concept=False,
        collector_order=[
            ("popularity", supervisor._collect_popularity),
            ("capital_flow", supervisor._collect_capital_flow),
        ],
    )

    assert "_meta" in result
    assert result["_meta"]["collectors"]["popularity"]["status"] == "success"
    assert result["_meta"]["collectors"]["popularity"]["elapsed_seconds"] >= 0
    assert result["_meta"]["collectors"]["popularity"]["datasets"]["ths_hot"]["status"] == "available"
    assert result["_meta"]["collectors"]["popularity"]["datasets"]["dc_hot"]["status"] == "missing"
    assert result["_meta"]["collectors"]["capital_flow"]["datasets"]["moneyflow_dc"]["status"] == "missing"
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v37_collector_meta.py -v
```

Expected: 因为 `run_collectors()` 还不支持 `collector_order` 参数或 `_meta`，测试失败。

- [ ] **Step 3: 实现最小代码**

在 `run_collectors()` 增加可选参数：

```python
def run_collectors(
    candidate_pool: list,
    trade_date: str,
    prev_date: str,
    prev_date2: str,
    include_concept: bool = True,
    collector_order: list | None = None,
) -> dict:
```

如果 `collector_order is None`，使用原来的默认顺序。每个 collector 完成后写入：

```python
meta["collectors"][name] = {
    "elapsed_seconds": round(elapsed, 2),
    "status": "success",
    "datasets": _collector_dataset_status(results[name]),
}
```

失败时写入：

```python
meta["collectors"][name] = {
    "elapsed_seconds": round(elapsed, 2),
    "status": "failed",
    "error": str(e)[:120],
    "datasets": {},
}
```

新增内部函数：

```python
def _collector_dataset_status(data) -> dict:
    if not isinstance(data, dict):
        return {}
    return {key: _dataset_status(value) for key, value in data.items()}


def _dataset_status(value) -> dict:
    if value is None:
        return {"status": "missing", "rows": 0}
    if isinstance(value, dict):
        return {"status": "available" if value else "missing", "rows": len(value)}
    rows = len(value) if hasattr(value, "__len__") else 0
    empty = bool(getattr(value, "empty", False))
    return {"status": "missing" if empty or rows == 0 else "available", "rows": rows}
```

函数返回前执行：

```python
results["_meta"] = meta
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v37_collector_meta.py -v
```

Expected: PASS。

## Task 2: 质量报告消费 `_meta`

**Files:**
- Modify: `hot_stock_agent/reports/quality_report.py`
- Modify: `hot_stock_agent/tests/test_v36_quality_report.py`

- [ ] **Step 1: 写失败测试**

在 `test_v36_quality_report.py` 增加：

```python
def test_quality_report_includes_collector_timings_and_optimization_hints():
    report = build_quality_report(
        trade_date="20260515",
        stage_timings={"total": 20.0},
        candidate_result={"candidates": ["000001.SZ"]},
        collector_results={
            "popularity": {"ths_hot": [{"ts_code": "000001.SZ"}], "dc_hot": None},
            "capital_flow": {"moneyflow_dc": []},
            "_meta": {
                "collectors": {
                    "popularity": {
                        "elapsed_seconds": 14.4,
                        "status": "success",
                        "datasets": {
                            "ths_hot": {"status": "available", "rows": 1},
                            "dc_hot": {"status": "missing", "rows": 0},
                        },
                    },
                    "capital_flow": {
                        "elapsed_seconds": 11.3,
                        "status": "success",
                        "datasets": {
                            "moneyflow_dc": {"status": "missing", "rows": 0},
                        },
                    },
                }
            },
        },
        overnight_context={"refine_pool": {"refine_pool_size": 0, "reasons_by_code": {}}},
        predictions=[],
    )

    assert report["collector_timings"][0]["name"] == "popularity"
    assert report["collector_timings"][0]["missing_datasets"] == ["dc_hot"]
    assert report["optimization_hints"][0]["collector"] == "popularity"
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v36_quality_report.py::test_quality_report_includes_collector_timings_and_optimization_hints -v
```

Expected: 因为报告还没有这些字段，测试失败。

- [ ] **Step 3: 实现报告字段**

新增函数：

```python
def _build_collector_timings(collector_results: dict) -> list:
    meta = (collector_results or {}).get("_meta", {})
    collectors = meta.get("collectors", {}) if isinstance(meta, dict) else {}
    timings = []
    for name, item in collectors.items():
        datasets = item.get("datasets", {}) if isinstance(item, dict) else {}
        missing = [
            key for key, value in datasets.items()
            if isinstance(value, dict) and value.get("status") == "missing"
        ]
        timings.append({
            "name": name,
            "elapsed_seconds": round(float(item.get("elapsed_seconds", 0) or 0), 2),
            "status": item.get("status", ""),
            "missing_dataset_count": len(missing),
            "missing_datasets": missing,
        })
    return sorted(timings, key=lambda item: (-item["elapsed_seconds"], item["name"]))


def _build_optimization_hints(collector_timings: list) -> list:
    hints = []
    for item in collector_timings:
        elapsed = item.get("elapsed_seconds", 0)
        missing_count = item.get("missing_dataset_count", 0)
        if elapsed < 5 and missing_count == 0:
            continue
        hints.append({
            "priority": len(hints) + 1,
            "collector": item.get("name", ""),
            "reason": f"耗时 {elapsed} 秒，缺失数据集 {missing_count} 个",
            "suggestion": "优先检查慢接口、缓存命中率和兜底源触发情况",
        })
    return hints
```

在 `build_quality_report()` 返回值中加入：

```python
"collector_timings": collector_timings,
"optimization_hints": _build_optimization_hints(collector_timings),
```

并让 `collector_data` 构建时跳过 `_meta`。

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v36_quality_report.py -v
```

Expected: PASS。

## Task 3: Markdown 展示优化建议

**Files:**
- Modify: `hot_stock_agent/reports/quality_report.py`
- Modify: `hot_stock_agent/tests/test_v36_quality_report.py`

- [ ] **Step 1: 写失败测试**

在 `test_v36_quality_report.py` 增加：

```python
def test_quality_report_markdown_renders_collector_sections(tmp_path):
    report = write_quality_report(
        tmp_path,
        trade_date="20260515",
        stage_timings={"total": 20.0},
        candidate_result={"candidates": ["000001.SZ"]},
        collector_results={
            "_meta": {
                "collectors": {
                    "popularity": {
                        "elapsed_seconds": 14.4,
                        "status": "success",
                        "datasets": {"dc_hot": {"status": "missing", "rows": 0}},
                    }
                }
            }
        },
        overnight_context={"refine_pool": {"refine_pool_size": 0, "reasons_by_code": {}}},
        predictions=[],
    )

    md = (tmp_path / "data_quality_report.md").read_text(encoding="utf-8")
    assert report["optimization_hints"]
    assert "## Collector 耗时" in md
    assert "## 优化建议" in md
    assert "popularity" in md
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v36_quality_report.py::test_quality_report_markdown_renders_collector_sections -v
```

Expected: 因为 Markdown 尚未渲染新小节，测试失败。

- [ ] **Step 3: 实现 Markdown 小节**

在 `_render_markdown()` 的阶段耗时后增加：

```python
lines.extend(["", "## Collector 耗时"])
for item in report.get("collector_timings", []):
    missing = ", ".join(item.get("missing_datasets", [])) or "无"
    lines.append(
        f"- {item.get('name')}: {item.get('elapsed_seconds')} 秒，"
        f"状态：{item.get('status')}，缺失：{missing}"
    )

lines.extend(["", "## 优化建议"])
hints = report.get("optimization_hints", [])
if hints:
    for item in hints:
        lines.append(
            f"- P{item.get('priority')} {item.get('collector')}: "
            f"{item.get('reason')}；{item.get('suggestion')}"
        )
else:
    lines.append("- 暂无明显工程优化项。")
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v36_quality_report.py -v
```

Expected: PASS。

## Task 4: 真实流程验证和执行记录

**Files:**
- Modify: `docs/superpowers/plans/2026-05-16-hot-stock-agent-v37-collector-quality-optimization.md`

- [ ] **Step 1: 跑相关测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v37_collector_meta.py hot_stock_agent/tests/test_v36_quality_report.py -v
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
python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v37_collector_quality_verify
```

Expected:

- `hot_stock_agent/output/reports/20260515_v37_collector_quality_verify/data_quality_report.json` 存在。
- JSON 包含 `collector_timings`。
- JSON 包含 `optimization_hints`。
- Markdown 包含 `Collector 耗时` 和 `优化建议`。

- [ ] **Step 4: 写回执行记录**

将测试结果、真实耗时、优化建议 Top3 写入本计划末尾。

## 自检记录

- 已覆盖设计文档中的 6 条验收标准。
- 没有 TBD/TODO。
- 测试步骤先失败再实现。
- 不改变评分、候选池、交易策略和实时数据回退规则。

## 执行记录

### 2026-05-16 实现结果

已完成 V3.7：

- `run_collectors()` 增加 `_meta.collectors`，记录每个 collector 的耗时、状态、数据集状态。
- `data_quality_report.json` 增加 `collector_timings` 和 `optimization_hints`。
- `data_quality_report.md` 增加 `Collector 耗时` 和 `优化建议` 小节。
- 保持兼容：没有 `_meta` 的旧输入仍可生成质量报告。
- 未改变评分、候选池、交易策略和实时数据回退规则。

### 2026-05-16 测试结果

- 红灯测试已确认：
  - `test_run_collectors_returns_structured_meta` 初始失败，原因是 `run_collectors()` 不支持 `collector_order` 参数。
  - `test_quality_report_includes_collector_timings_and_optimization_hints` 初始失败，原因是报告缺少 `collector_timings`。
  - `test_quality_report_markdown_renders_collector_sections` 初始失败，原因是 Markdown 缺少 collector 小节。
- 相关测试：`python -m pytest hot_stock_agent/tests/test_v37_collector_meta.py hot_stock_agent/tests/test_v36_quality_report.py -v`，结果 `6 passed`。
- 全量测试：`python -m pytest hot_stock_agent -v`，结果 `77 passed`。

### 2026-05-16 真实流程验证

运行命令：

```powershell
python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v37_collector_quality_verify
```

验证结果：

- 外部计时：约 `77.5` 秒。
- 程序内部总耗时：`75.89` 秒。
- 输出目录：`hot_stock_agent/output/reports/20260515_v37_collector_quality_verify`。
- 已生成：`data_quality_report.json`、`data_quality_report.md`。
- JSON 已包含：`collector_timings`、`optimization_hints`。
- Markdown 已包含：`Collector 耗时`、`优化建议`。

Collector 耗时：

- `popularity`: `14.13` 秒，缺失 `dc_hot`。
- `capital_flow`: `11.16` 秒，缺失 `hsgt_top10`。
- `market_context`: `9.94` 秒，无缺失。
- `institutional`: `3.85` 秒，无缺失。
- `technical`: `0.02` 秒，无缺失。

优化建议 Top3：

1. `popularity`：耗时 `14.13` 秒，缺失数据集 `1` 个。
2. `capital_flow`：耗时 `11.16` 秒，缺失数据集 `1` 个。
3. `market_context`：耗时 `9.94` 秒，缺失数据集 `0` 个。
