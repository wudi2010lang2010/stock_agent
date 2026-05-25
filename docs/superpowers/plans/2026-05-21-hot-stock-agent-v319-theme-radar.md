# Hot Stock Agent V3.19 Theme Radar Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现 V3.19 主线候选簇、昨日成交额核心承接、主线切换雷达，让报告从“单一主线板块”升级为“可验证的主线观察系统”。

**Architecture:** 新增 `hot_stock_agent/analysis/` 纯分析层，负责标签过滤、主线候选、成交额承接和切换推演；`hot_stock_agent/reports/generator.py` 只负责接入分析结果并输出 JSON/Markdown；`hot_stock_agent/reports/quality_report.py` 只展示数据质量，不参与交易判断。V3.19 不改变候选池来源、原始评分权重和 Top20 原始排名。

**Tech Stack:** Python、pytest、现有 Hot Stock Agent V3 报告生成链路、现有 `MarketContext` 和字典型 prediction 数据结构。

---

## 执行前必读

执行者请先读取：

- `D:/claude_project/AGENTS.md`
- `D:/claude_project/hot_stock_agent/CONTEXT_INDEX.md`
- `D:/claude_project/docs/superpowers/specs/2026-05-21-hot-stock-agent-v319-theme-rotation-design.md`

执行边界：

- 只做 V3.19 主线雷达与报告语义。
- 不改评分权重。
- 不重排 Top20。
- 不删除原始标签。
- 不把泛化标签当主线。
- 不让主线切换雷达输出确定买入建议。
- 不自动下单。
- 不全量扫描 `hot_stock_agent/data/`。
- 盘中实时数据失败时，不用本地历史文件伪装实时结果。

建议执行节奏：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests -q
```

若当前全量测试不是绿色，先把失败原因记录下来，不要把无关失败混入 V3.19。

---

## 文件结构

新增文件：

- `hot_stock_agent/analysis/__init__.py`
  - 标记分析层包。
- `hot_stock_agent/analysis/theme_taxonomy.py`
  - 泛化标签过滤、主题归一、候选股标签提取。
- `hot_stock_agent/analysis/theme_radar.py`
  - 生成主线候选簇，给每只股票打 `theme_membership`。
- `hot_stock_agent/analysis/turnover_leaders.py`
  - 生成昨日成交额核心股承接上下文。第一版支持注入数据；如果没有可用数据，明确输出“数据不足”。
- `hot_stock_agent/analysis/rotation_radar.py`
  - 基于主线候选和承接状态生成观察型切换雷达。
- `hot_stock_agent/tests/test_v319_theme_taxonomy.py`
- `hot_stock_agent/tests/test_v319_theme_radar.py`
- `hot_stock_agent/tests/test_v319_turnover_leaders.py`
- `hot_stock_agent/tests/test_v319_rotation_radar.py`
- `hot_stock_agent/tests/test_v319_report_theme_semantics.py`

修改文件：

- `hot_stock_agent/reports/generator.py`
  - 接入 V3.19 分析结果。
  - 输出 `theme_radar`、`turnover_leader_context`、`rotation_radar`。
  - 给每只 prediction 增加 `theme_membership`。
  - 给 `top20_full.json` 增加 `theme_execution_view`。
  - Markdown 增加主线候选簇、昨日成交额核心承接、主线切换雷达章节。
  - 将“主线板块”语义降级为“市场热度标签 / 主线候选”。
- `hot_stock_agent/reports/quality_report.py`
  - 支持 V3.19 主线雷达数据质量摘要。
- `hot_stock_agent/scripts/run_premarket.py`
  - 将 `generate_outputs()` 返回的 V3.19 结构传给 `write_quality_report()`。

尽量不修改：

- `hot_stock_agent/agents/supervisor.py`
- `hot_stock_agent/agents/processors/scoring_engine.py`
- 候选池、评分权重、交易策略相关模块

若实现中确实需要改上述文件，必须先写测试证明必要性，并在最终说明中单独列出。

---

### Task 1: 泛化标签过滤与主题归一

**Files:**

- Create: `hot_stock_agent/analysis/__init__.py`
- Create: `hot_stock_agent/analysis/theme_taxonomy.py`
- Test: `hot_stock_agent/tests/test_v319_theme_taxonomy.py`

- [ ] **Step 1: 写失败测试**

在 `hot_stock_agent/tests/test_v319_theme_taxonomy.py` 写入：

```python
from hot_stock_agent.analysis.theme_taxonomy import (
    collect_theme_labels,
    is_generic_theme_label,
    normalize_theme_label,
)


def test_generic_labels_cannot_be_trading_themes():
    labels = ["融资融券", "转融券", "国家大基金持股", "标普道琼斯A股", "沪股通"]

    assert all(is_generic_theme_label(label) for label in labels)


def test_industry_labels_are_kept_as_trading_themes():
    labels = ["半导体", "机器人", "PCB", "液冷服务器", "人工智能"]

    assert not any(is_generic_theme_label(label) for label in labels)


def test_normalize_theme_label_maps_aliases_to_cluster_name():
    assert normalize_theme_label("芯片") == "半导体"
    assert normalize_theme_label("集成电路") == "半导体"
    assert normalize_theme_label("CPO") == "算力"
    assert normalize_theme_label("AI算力") == "算力"


def test_collect_theme_labels_filters_generic_but_keeps_original_reason():
    stock = {
        "sector_name": "国家大基金持股",
        "concept_tags": ["融资融券", "芯片", "集成电路"],
        "ths_reason_tags": ["半导体设备"],
    }

    result = collect_theme_labels(stock)

    assert result["tradable_labels"] == ["半导体"]
    assert {"label": "国家大基金持股", "reason": "泛化背景标签，不作为交易主线"} in result["invalid_labels"]
    assert {"label": "融资融券", "reason": "泛化背景标签，不作为交易主线"} in result["invalid_labels"]
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_theme_taxonomy.py -q
```

Expected:

```text
ModuleNotFoundError: No module named 'hot_stock_agent.analysis'
```

- [ ] **Step 3: 写最小实现**

在 `hot_stock_agent/analysis/__init__.py` 写入：

```python
"""Analysis helpers for Hot Stock Agent V3."""
```

在 `hot_stock_agent/analysis/theme_taxonomy.py` 写入：

```python
GENERIC_THEME_LABELS = {
    "融资融券",
    "转融券",
    "融券标的",
    "融资标的股",
    "标普道琼斯A股",
    "沪股通",
    "深股通",
    "MSCI概念",
    "富时罗素",
    "国家大基金持股",
    "指数成分",
    "机构重仓",
    "证金持股",
}


THEME_ALIASES = {
    "芯片": "半导体",
    "集成电路": "半导体",
    "半导体设备": "半导体",
    "先进封装": "半导体",
    "光刻胶": "半导体",
    "存储芯片": "半导体",
    "CPO": "算力",
    "AI算力": "算力",
    "算力租赁": "算力",
    "液冷服务器": "液冷",
    "PCB概念": "PCB",
}


def is_generic_theme_label(label: str) -> bool:
    return str(label or "").strip() in GENERIC_THEME_LABELS


def normalize_theme_label(label: str) -> str:
    cleaned = str(label or "").strip()
    return THEME_ALIASES.get(cleaned, cleaned)


def _iter_stock_labels(stock: dict):
    sector_name = stock.get("sector_name")
    if sector_name:
        yield sector_name
    for key in ("concept_tags", "ths_reason_tags"):
        values = stock.get(key) or []
        if isinstance(values, str):
            values = [values]
        for value in values:
            if value:
                yield value


def collect_theme_labels(stock: dict) -> dict:
    tradable = []
    invalid = []
    for raw in _iter_stock_labels(stock):
        label = str(raw).strip()
        if not label:
            continue
        if is_generic_theme_label(label):
            item = {"label": label, "reason": "泛化背景标签，不作为交易主线"}
            if item not in invalid:
                invalid.append(item)
            continue
        normalized = normalize_theme_label(label)
        if normalized and normalized not in tradable:
            tradable.append(normalized)
    return {"tradable_labels": tradable, "invalid_labels": invalid}
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_theme_taxonomy.py -q
```

Expected:

```text
4 passed
```

- [ ] **Step 5: 提交**

```powershell
git add hot_stock_agent/analysis/__init__.py hot_stock_agent/analysis/theme_taxonomy.py hot_stock_agent/tests/test_v319_theme_taxonomy.py
git commit -m "V3.19 add theme taxonomy"
```

---

### Task 2: 主线候选簇与个股主题归属

**Files:**

- Create: `hot_stock_agent/analysis/theme_radar.py`
- Test: `hot_stock_agent/tests/test_v319_theme_radar.py`

- [ ] **Step 1: 写失败测试**

在 `hot_stock_agent/tests/test_v319_theme_radar.py` 写入：

```python
from hot_stock_agent.analysis.theme_radar import build_theme_radar, attach_theme_membership


def _stock(rank, code, name, sector="", concepts=None, ths=None):
    return {
        "rank": rank,
        "ts_code": code,
        "name": name,
        "sector_name": sector,
        "concept_tags": concepts or [],
        "ths_reason_tags": ths or [],
        "total_score": 80 - rank,
    }


def test_generic_top_sector_does_not_become_theme_candidate():
    predictions = [
        _stock(1, "000001.SZ", "A", sector="国家大基金持股", concepts=["融资融券"]),
        _stock(2, "000002.SZ", "B", sector="转融券", concepts=["沪股通"]),
    ]

    radar = build_theme_radar(predictions, top_sector_name="国家大基金持股")

    assert radar["theme_status"] == "主线未确认"
    assert radar["theme_candidates"] == []
    assert any(item["label"] == "国家大基金持股" for item in radar["invalid_theme_labels"])


def test_top10_shared_industry_generates_theme_candidate():
    predictions = [
        _stock(1, "000001.SZ", "A", concepts=["芯片"]),
        _stock(2, "000002.SZ", "B", concepts=["集成电路"]),
        _stock(3, "000003.SZ", "C", concepts=["机器人"]),
        _stock(4, "000004.SZ", "D", concepts=["半导体设备"]),
    ]

    radar = build_theme_radar(predictions, top_sector_name="国家大基金持股")

    assert radar["theme_status"] in ("主线候选", "主线候选未完全确认")
    semi = radar["theme_candidates"][0]
    assert semi["theme_name"] == "半导体"
    assert semi["matched_count"] == 3
    assert semi["is_tradable_theme"] is True
    assert "Top10 中 3 只股票匹配半导体" in semi["evidence"]


def test_attach_theme_membership_keeps_prediction_order():
    predictions = [
        _stock(1, "000001.SZ", "A", concepts=["芯片"]),
        _stock(2, "000002.SZ", "B", concepts=["机器人"]),
    ]
    radar = build_theme_radar(predictions)

    enriched = attach_theme_membership(predictions, radar)

    assert [item["ts_code"] for item in enriched] == ["000001.SZ", "000002.SZ"]
    assert "theme_membership" in enriched[0]
    assert enriched[0]["rank"] == 1
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_theme_radar.py -q
```

Expected:

```text
ModuleNotFoundError: No module named 'hot_stock_agent.analysis.theme_radar'
```

- [ ] **Step 3: 写最小实现**

在 `hot_stock_agent/analysis/theme_radar.py` 实现：

```python
from collections import defaultdict

from hot_stock_agent.analysis.theme_taxonomy import collect_theme_labels


def build_theme_radar(
    predictions: list,
    top_sector_name: str = "",
    turnover_context: dict | None = None,
    mode: str = "pre_market",
) -> dict:
    top10 = list(predictions or [])[:10]
    grouped = defaultdict(list)
    invalid_by_label = {}

    if top_sector_name:
        top_sector_check = collect_theme_labels({"sector_name": top_sector_name})
        for item in top_sector_check["invalid_labels"]:
            invalid_by_label[item["label"]] = item

    for stock in top10:
        labels = collect_theme_labels(stock)
        for item in labels["invalid_labels"]:
            invalid_by_label[item["label"]] = item
        for label in labels["tradable_labels"]:
            grouped[label].append(stock)

    candidates = []
    for label, stocks in grouped.items():
        matched_count = len(stocks)
        top10_score = min(25, matched_count * 8)
        turnover_score = _turnover_theme_score(label, turnover_context)
        score = top10_score + turnover_score
        status = _theme_status(score, matched_count)
        candidates.append({
            "theme_name": label,
            "status": status,
            "confidence": _confidence(score),
            "score": score,
            "matched_count": matched_count,
            "matched_stocks": [item.get("ts_code", "") for item in stocks],
            "evidence": [f"Top10 中 {matched_count} 只股票匹配{label}"],
            "missing_evidence": _missing_evidence(turnover_context),
            "is_tradable_theme": True,
        })

    candidates.sort(key=lambda item: (-item["score"], -item["matched_count"], item["theme_name"]))
    theme_status = "主线未确认"
    if candidates and candidates[0]["score"] >= 55:
        theme_status = "主线候选"
    elif candidates:
        theme_status = "主线候选未完全确认"

    return {
        "theme_status": theme_status,
        "theme_candidates": candidates,
        "invalid_theme_labels": list(invalid_by_label.values()),
        "mode": mode,
    }


def attach_theme_membership(predictions: list, radar: dict) -> list:
    candidates = radar.get("theme_candidates", [])
    candidate_names = [item["theme_name"] for item in candidates]
    confirmed_names = [item["theme_name"] for item in candidates if item.get("status") == "主线确认"]
    enriched = []
    for stock in predictions or []:
        labels = collect_theme_labels(stock)
        matched = [label for label in labels["tradable_labels"] if label in candidate_names]
        item = dict(stock)
        item["theme_membership"] = {
            "matched_themes": matched,
            "is_in_confirmed_theme": any(label in confirmed_names for label in matched),
            "is_in_candidate_theme": bool(matched),
            "theme_evidence": [f"命中{label}" for label in matched],
            "invalid_theme_labels": labels["invalid_labels"],
        }
        enriched.append(item)
    return enriched


def _turnover_theme_score(theme_name: str, turnover_context: dict | None) -> int:
    if not turnover_context or turnover_context.get("data_status") != "available":
        return 0
    count = 0
    for leader in turnover_context.get("leaders", []):
        if theme_name in (leader.get("theme_tags") or []):
            count += 1
    return min(25, count * 8)


def _theme_status(score: int, matched_count: int) -> str:
    if score >= 75 and matched_count >= 3:
        return "主线确认"
    if score >= 55:
        return "候选"
    if score >= 35:
        return "观察候选"
    return "未确认"


def _confidence(score: int) -> str:
    if score >= 75:
        return "高"
    if score >= 55:
        return "中"
    return "低"


def _missing_evidence(turnover_context: dict | None) -> list:
    if not turnover_context or turnover_context.get("data_status") != "available":
        return ["昨日成交额核心承接数据不足"]
    return []
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_theme_taxonomy.py hot_stock_agent/tests/test_v319_theme_radar.py -q
```

Expected:

```text
7 passed
```

- [ ] **Step 5: 提交**

```powershell
git add hot_stock_agent/analysis/theme_radar.py hot_stock_agent/tests/test_v319_theme_radar.py
git commit -m "V3.19 add theme radar"
```

---

### Task 3: 昨日成交额核心承接上下文

**Files:**

- Create: `hot_stock_agent/analysis/turnover_leaders.py`
- Test: `hot_stock_agent/tests/test_v319_turnover_leaders.py`

- [ ] **Step 1: 写失败测试**

在 `hot_stock_agent/tests/test_v319_turnover_leaders.py` 写入：

```python
from hot_stock_agent.analysis.turnover_leaders import build_turnover_leader_context


def _leader(rank, code, pct, amount=1000000000, theme_tags=None):
    return {
        "rank": rank,
        "ts_code": code,
        "name": f"股票{rank}",
        "amount": amount,
        "pct_chg": pct,
        "theme_tags": theme_tags or [],
    }


def test_missing_turnover_leaders_returns_data_insufficient():
    result = build_turnover_leader_context("20260521", "20260520", leaders=None, mode="pre_market")

    assert result["data_status"] == "missing"
    assert result["conclusion"] == "数据不足"
    assert result["data_mode"] == "pre_market_pending"


def test_premarket_has_pending_today_confirmation():
    leaders = [_leader(i, f"00000{i}.SZ", pct=1.0) for i in range(1, 11)]

    result = build_turnover_leader_context("20260521", "20260520", leaders=leaders, mode="pre_market")

    assert result["data_status"] == "available"
    assert result["data_mode"] == "pre_market_pending"
    assert result["leaders"][0]["status"] == "待开盘确认"
    assert result["conclusion"] == "待开盘确认"


def test_intraday_top1_5_weak_top6_10_strong_outputs_high_low_rotation():
    leaders = []
    for i in range(1, 6):
        leaders.append(_leader(i, f"00000{i}.SZ", pct=-2.0))
    for i in range(6, 11):
        leaders.append(_leader(i, f"0000{i}.SZ", pct=2.0))

    result = build_turnover_leader_context("20260521", "20260520", leaders=leaders, mode="intraday")

    assert result["top1_5_summary"]["status"] == "核心分歧"
    assert result["top6_10_summary"]["status"] == "次核心承接"
    assert result["conclusion"] == "高低切倾向"
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_turnover_leaders.py -q
```

Expected:

```text
ModuleNotFoundError: No module named 'hot_stock_agent.analysis.turnover_leaders'
```

- [ ] **Step 3: 写最小实现**

在 `hot_stock_agent/analysis/turnover_leaders.py` 实现：

```python
def build_turnover_leader_context(
    trade_date: str,
    basis_date: str = "",
    leaders: list | None = None,
    mode: str = "pre_market",
) -> dict:
    data_mode = "pre_market_pending" if mode == "pre_market" else "intraday_realtime"
    if not leaders:
        return {
            "trade_date": trade_date,
            "basis_date": basis_date,
            "data_status": "missing",
            "data_mode": data_mode,
            "leaders": [],
            "top1_5_summary": _empty_summary("数据不足"),
            "top6_10_summary": _empty_summary("数据不足"),
            "conclusion": "数据不足",
            "warnings": ["昨日成交额排行缺失，不参与主线确认"],
        }

    rows = []
    for idx, raw in enumerate(leaders[:10], start=1):
        row = dict(raw)
        row["rank"] = int(row.get("rank") or idx)
        row["status"] = "待开盘确认" if mode == "pre_market" else _leader_status(row.get("pct_chg"))
        rows.append(row)

    top1_5 = _summarize(rows[:5], pending=(mode == "pre_market"))
    top6_10 = _summarize(rows[5:10], pending=(mode == "pre_market"))
    conclusion = "待开盘确认" if mode == "pre_market" else _conclusion(top1_5["status"], top6_10["status"])

    return {
        "trade_date": trade_date,
        "basis_date": basis_date,
        "data_status": "available",
        "data_mode": data_mode,
        "leaders": rows,
        "top1_5_summary": top1_5,
        "top6_10_summary": top6_10,
        "conclusion": conclusion,
        "warnings": [],
    }


def _empty_summary(status: str) -> dict:
    return {"up_count": 0, "down_count": 0, "avg_pct_chg": None, "status": status}


def _leader_status(pct_chg) -> str:
    pct = float(pct_chg or 0)
    if pct >= 1.0:
        return "强承接"
    if pct <= -1.0:
        return "分歧走弱"
    return "震荡承接"


def _summarize(rows: list, pending: bool = False) -> dict:
    if not rows:
        return _empty_summary("数据不足")
    if pending:
        return {
            "up_count": 0,
            "down_count": 0,
            "avg_pct_chg": None,
            "status": "待开盘确认",
        }
    pct_values = [float(item.get("pct_chg") or 0) for item in rows]
    up_count = sum(1 for value in pct_values if value > 0)
    down_count = sum(1 for value in pct_values if value < 0)
    avg_pct = round(sum(pct_values) / len(pct_values), 2)
    if up_count >= 3 and avg_pct > 0:
        status = "次核心承接"
    elif down_count >= 3 and avg_pct < 0:
        status = "核心分歧"
    else:
        status = "震荡分歧"
    return {
        "up_count": up_count,
        "down_count": down_count,
        "avg_pct_chg": avg_pct,
        "status": status,
    }


def _conclusion(top1_5_status: str, top6_10_status: str) -> str:
    top1_strong = top1_5_status == "次核心承接"
    top6_strong = top6_10_status == "次核心承接"
    if top1_strong and top6_strong:
        return "核心延续"
    if not top1_strong and top6_strong:
        return "高低切倾向"
    if top1_strong and not top6_strong:
        return "核心抱团，扩散不足"
    return "资金承接失败"
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_turnover_leaders.py -q
```

Expected:

```text
3 passed
```

- [ ] **Step 5: 提交**

```powershell
git add hot_stock_agent/analysis/turnover_leaders.py hot_stock_agent/tests/test_v319_turnover_leaders.py
git commit -m "V3.19 add turnover leader context"
```

---

### Task 4: 主线切换雷达

**Files:**

- Create: `hot_stock_agent/analysis/rotation_radar.py`
- Test: `hot_stock_agent/tests/test_v319_rotation_radar.py`

- [ ] **Step 1: 写失败测试**

在 `hot_stock_agent/tests/test_v319_rotation_radar.py` 写入：

```python
from hot_stock_agent.analysis.rotation_radar import build_rotation_radar


def test_rotation_radar_outputs_forbidden_actions_when_theme_unconfirmed():
    theme_radar = {"theme_status": "主线未确认", "theme_candidates": []}
    turnover = {"conclusion": "数据不足", "data_status": "missing"}

    result = build_rotation_radar(theme_radar, turnover, market_permission="只观察")

    assert result["rotation_status"] == "主线未确认，暂不推演进攻切换"
    assert "主线未确认时不追高" in result["forbidden_actions"]
    assert result["rotation_candidates"] == []


def test_high_low_rotation_when_core_weak_and_candidate_theme_exists():
    theme_radar = {
        "theme_status": "主线候选",
        "theme_candidates": [
            {"theme_name": "半导体", "score": 63, "confidence": "中", "status": "候选"}
        ],
    }
    turnover = {"conclusion": "高低切倾向", "data_status": "available"}

    result = build_rotation_radar(theme_radar, turnover, market_permission="低仓试错")

    assert result["rotation_status"] == "存在切换迹象"
    assert result["rotation_candidates"][0]["type"] == "同主线高低切"
    assert result["rotation_candidates"][0]["confidence"] == "中"
    assert "切换候选只代表观察方向，不代表开仓信号" in result["warnings"]
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_rotation_radar.py -q
```

Expected:

```text
ModuleNotFoundError: No module named 'hot_stock_agent.analysis.rotation_radar'
```

- [ ] **Step 3: 写最小实现**

在 `hot_stock_agent/analysis/rotation_radar.py` 实现：

```python
def build_rotation_radar(
    theme_radar: dict,
    turnover_context: dict,
    market_permission: str = "",
    mode: str = "pre_market",
) -> dict:
    forbidden_actions = [
        "主线未确认时不追高",
        "高位后排加速板不参与",
        "泛化标签不能作为买入理由",
    ]
    warnings = ["切换候选只代表观察方向，不代表开仓信号"]
    candidates = []

    if theme_radar.get("theme_status") == "主线未确认":
        return {
            "rotation_status": "主线未确认，暂不推演进攻切换",
            "rotation_candidates": [],
            "forbidden_actions": forbidden_actions,
            "warnings": warnings,
            "mode": mode,
        }

    if turnover_context.get("conclusion") == "高低切倾向":
        base_theme = _first_theme_name(theme_radar)
        candidates.append({
            "type": "同主线高低切",
            "from_theme": f"{base_theme}高位核心",
            "to_theme": f"{base_theme}低位补涨",
            "confidence": "中",
            "observe_conditions": [
                "低位分支成交额进入板块前列",
                "10:30 前至少 2 只同题材红盘承接",
                "高位核心不出现放量跌停或大幅杀跌",
            ],
            "fail_conditions": [
                "低位分支冲高回落",
                "板块内无涨停扩散",
            ],
        })

    status = "存在切换迹象" if candidates else "暂无明确切换迹象"
    if market_permission and market_permission != "可进攻":
        warnings.append(f"市场许可为{market_permission}，切换方向只观察不追高")

    return {
        "rotation_status": status,
        "rotation_candidates": candidates,
        "forbidden_actions": forbidden_actions,
        "warnings": warnings,
        "mode": mode,
    }


def _first_theme_name(theme_radar: dict) -> str:
    candidates = theme_radar.get("theme_candidates") or []
    if not candidates:
        return "候选主线"
    return candidates[0].get("theme_name") or "候选主线"
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_rotation_radar.py -q
```

Expected:

```text
2 passed
```

- [ ] **Step 5: 提交**

```powershell
git add hot_stock_agent/analysis/rotation_radar.py hot_stock_agent/tests/test_v319_rotation_radar.py
git commit -m "V3.19 add rotation radar"
```

---

### Task 5: 接入 JSON 输出，不改变原始排名

**Files:**

- Modify: `hot_stock_agent/reports/generator.py`
- Test: `hot_stock_agent/tests/test_v319_report_theme_semantics.py`

- [ ] **Step 1: 写失败测试**

在 `hot_stock_agent/tests/test_v319_report_theme_semantics.py` 写入第一组 JSON 测试：

```python
import json
from datetime import datetime

from hot_stock_agent.models.market_context import MarketContext
from hot_stock_agent.reports.generator import generate_outputs


def _ctx(**kwargs):
    base = {
        "trade_date": "20260521",
        "data_basis_date": "20260520",
        "data_basis_label": "上一交易日收盘",
        "market_permission": "只观察",
        "market_permission_reason": "测试",
        "sentiment": "中性",
        "top_sector_name": "国家大基金持股",
        "top_sector_pct": 2.1,
    }
    base.update(kwargs)
    return MarketContext(**base)


def _prediction(rank, code, concepts):
    return {
        "rank": rank,
        "ts_code": code,
        "name": f"股票{rank}",
        "total_score": 80 - rank,
        "dimensions": {"concept": 20, "technical": 20, "capital_flow": 20},
        "risk_level": "中",
        "risk_flags": [],
        "reason_short": "测试",
        "sector_name": "",
        "concept_tags": concepts,
        "ths_reason_tags": [],
        "data_quality": {},
        "trading_strategy": {},
    }


def test_report_input_contains_v319_theme_structures(tmp_path):
    predictions = [
        _prediction(1, "000001.SZ", ["芯片"]),
        _prediction(2, "000002.SZ", ["集成电路"]),
        _prediction(3, "000003.SZ", ["机器人"]),
    ]

    generate_outputs(
        predictions,
        _ctx(),
        "20260521",
        "pre_market",
        "混沌",
        False,
        {},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 21, 8, 30),
    )

    report_input = json.loads((tmp_path / "top20_report_input.json").read_text(encoding="utf-8"))

    assert "theme_radar" in report_input
    assert "turnover_leader_context" in report_input
    assert "rotation_radar" in report_input
    assert "theme_membership" in report_input["predictions"][0]


def test_top20_full_keeps_original_order_and_adds_theme_execution_view(tmp_path):
    predictions = [
        _prediction(1, "000001.SZ", ["芯片"]),
        _prediction(2, "000002.SZ", ["机器人"]),
    ]

    generate_outputs(
        predictions,
        _ctx(),
        "20260521",
        "pre_market",
        "混沌",
        False,
        {},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 21, 8, 30),
    )

    full = json.loads((tmp_path / "top20_full.json").read_text(encoding="utf-8"))

    assert [item["ts_code"] for item in full["predictions"]] == ["000001.SZ", "000002.SZ"]
    assert "theme_execution_view" in full["predictions"][0]
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_report_theme_semantics.py::test_report_input_contains_v319_theme_structures hot_stock_agent/tests/test_v319_report_theme_semantics.py::test_top20_full_keeps_original_order_and_adds_theme_execution_view -q
```

Expected:

```text
AssertionError: assert 'theme_radar' in ...
```

- [ ] **Step 3: 修改 `generator.py` 接入分析层**

在 `generate_outputs()` 中，完成 `report_predictions` 后、生成 `execution_by_key` 前，加入：

```python
from hot_stock_agent.analysis.theme_radar import attach_theme_membership, build_theme_radar
from hot_stock_agent.analysis.turnover_leaders import build_turnover_leader_context
from hot_stock_agent.analysis.rotation_radar import build_rotation_radar

turnover_leader_context = build_turnover_leader_context(
    trade_date=reference_date,
    basis_date=getattr(market_context, "data_basis_date", ""),
    leaders=(collector_results or {}).get("turnover_leaders"),
    mode=mode,
)
theme_radar = build_theme_radar(
    report_predictions,
    top_sector_name=getattr(market_context, "top_sector_name", ""),
    turnover_context=turnover_leader_context,
    mode=mode,
)
report_predictions = attach_theme_membership(report_predictions, theme_radar)
rotation_radar = build_rotation_radar(
    theme_radar,
    turnover_leader_context,
    market_permission=getattr(market_context, "market_permission", ""),
    mode=mode,
)
```

在 `header` 或 `report_input_data` 层加入：

```python
"theme_radar": theme_radar,
"turnover_leader_context": turnover_leader_context,
"rotation_radar": rotation_radar,
```

给 `top20_full.json` 每只股票的 `execution_view` 同级或内部新增：

```python
entry["theme_execution_view"] = {
    "theme_membership": theme_by_key.get((entry.get("rank"), entry.get("ts_code")), {}),
    "rotation_relevance": {},
    "theme_warnings": [],
}
```

注意：

- `theme_by_key` 必须来自增强后的 `report_predictions`。
- 不允许重新排序 `predictions`。
- 不允许删除 `execution_view`。
- 如果 `collector_results` 没有 `turnover_leaders`，输出数据不足，不调用新实时接口。

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_theme_taxonomy.py hot_stock_agent/tests/test_v319_theme_radar.py hot_stock_agent/tests/test_v319_turnover_leaders.py hot_stock_agent/tests/test_v319_rotation_radar.py hot_stock_agent/tests/test_v319_report_theme_semantics.py -q
```

Expected:

```text
全部通过
```

- [ ] **Step 5: 提交**

```powershell
git add hot_stock_agent/reports/generator.py hot_stock_agent/tests/test_v319_report_theme_semantics.py
git commit -m "V3.19 add theme radar json output"
```

---

### Task 6: Markdown 报告语义改造

**Files:**

- Modify: `hot_stock_agent/reports/generator.py`
- Test: `hot_stock_agent/tests/test_v319_report_theme_semantics.py`

- [ ] **Step 1: 追加失败测试**

在 `hot_stock_agent/tests/test_v319_report_theme_semantics.py` 追加：

```python
def test_markdown_does_not_call_generic_label_main_sector(tmp_path):
    predictions = [
        _prediction(1, "000001.SZ", ["芯片"]),
        _prediction(2, "000002.SZ", ["集成电路"]),
    ]

    generate_outputs(
        predictions,
        _ctx(top_sector_name="国家大基金持股"),
        "20260521",
        "pre_market",
        "混沌",
        False,
        {},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 21, 8, 30),
    )

    md = (tmp_path / "prediction.md").read_text(encoding="utf-8")

    assert "## 主线候选簇" in md
    assert "## 昨日成交额核心股承接" in md
    assert "## 主线切换雷达" in md
    assert "主线板块：国家大基金持股" not in md
    assert "国家大基金持股" in md
    assert "不作为交易主线" in md


def test_markdown_theme_unconfirmed_has_no_aggressive_buying_language(tmp_path):
    predictions = [
        _prediction(1, "000001.SZ", ["融资融券"]),
        _prediction(2, "000002.SZ", ["转融券"]),
    ]

    generate_outputs(
        predictions,
        _ctx(top_sector_name="融资融券"),
        "20260521",
        "pre_market",
        "混沌",
        False,
        {},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 21, 8, 30),
    )

    md = (tmp_path / "prediction.md").read_text(encoding="utf-8")

    assert "主线未确认" in md
    assert "优先买入" not in md
    assert "确定买入" not in md
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_report_theme_semantics.py -q
```

Expected:

```text
至少一个断言失败，通常是 Markdown 缺少 V3.19 章节或仍出现旧语义。
```

- [ ] **Step 3: 修改 Markdown 渲染**

修改 `_write_markdown_report()` 签名，增加：

```python
theme_radar=None,
turnover_leader_context=None,
rotation_radar=None,
```

调用 `_write_markdown_report()` 时传入这三个结构。

在 “## 短线情绪周期” 后、“## 候选池漏斗” 前插入三个渲染函数：

```python
lines.extend(_render_theme_radar_markdown(theme_radar or {}))
lines.extend(_render_turnover_leader_markdown(turnover_leader_context or {}))
lines.extend(_render_rotation_radar_markdown(rotation_radar or {}))
```

把旧板块章节改成：

```python
"## 市场热度标签 / 主线候选"
```

旧行：

```python
f"- 主线板块：{_sector_text(market_context)}"
```

改为：

```python
f"- 市场热度标签：{_sector_text(market_context)}"
```

新增渲染函数建议：

```python
def _render_theme_radar_markdown(theme_radar: dict) -> list:
    lines = ["", "## 主线候选簇", ""]
    status = theme_radar.get("theme_status", "主线未确认")
    lines.append(f"- 主线状态：{status}")
    invalid = theme_radar.get("invalid_theme_labels", [])
    if invalid:
        labels = "、".join(item.get("label", "") for item in invalid[:8])
        lines.append(f"- 不可作为主线的标签：{labels}")
        lines.append("- 说明：上述标签属于交易属性、持股背景或宽泛指数标签，不作为交易主线。")
    candidates = theme_radar.get("theme_candidates", [])
    if not candidates:
        lines.append("- 候选方向：暂无有效产业题材共振，主线未确认。")
        return lines
    lines.extend(["", "| 方向 | 状态 | 分数 | 证据 | 盘中确认条件 |", "|---|---|---:|---|---|"])
    for item in candidates[:3]:
        evidence = "；".join(item.get("evidence", [])[:2]) or "证据不足"
        lines.append(
            f"| {item.get('theme_name', '')} | {item.get('status', '')} | "
            f"{item.get('score', 0)} | {evidence} | 10:30 看成交额、涨停扩散和 Top10 承接 |"
        )
    return lines
```

```python
def _render_turnover_leader_markdown(ctx: dict) -> list:
    lines = ["", "## 昨日成交额核心股承接", ""]
    lines.append(f"- 数据状态：{ctx.get('data_status', 'missing')}")
    lines.append(f"- 基准日：{ctx.get('basis_date', '')}")
    lines.append(f"- Top1-5：{ctx.get('top1_5_summary', {}).get('status', '数据不足')}")
    lines.append(f"- Top6-10：{ctx.get('top6_10_summary', {}).get('status', '数据不足')}")
    lines.append(f"- 结论：{ctx.get('conclusion', '数据不足')}")
    if ctx.get("data_mode") == "pre_market_pending":
        lines.append("- 说明：盘前只记录昨日成交额核心，今日承接需开盘后确认。")
    return lines
```

```python
def _render_rotation_radar_markdown(rotation: dict) -> list:
    lines = ["", "## 主线切换雷达", ""]
    lines.append(f"- 切换状态：{rotation.get('rotation_status', '暂无明确切换迹象')}")
    warnings = rotation.get("warnings", [])
    for item in warnings[:3]:
        lines.append(f"- 提醒：{item}")
    candidates = rotation.get("rotation_candidates", [])
    if candidates:
        lines.extend(["", "| 类型 | 方向 | 置信度 | 确认条件 | 失效条件 |", "|---|---|---|---|---|"])
        for item in candidates[:3]:
            observe = "；".join(item.get("observe_conditions", [])[:2])
            fail = "；".join(item.get("fail_conditions", [])[:2])
            lines.append(
                f"| {item.get('type', '')} | {item.get('to_theme', '')} | "
                f"{item.get('confidence', '')} | {observe} | {fail} |"
            )
    forbidden = rotation.get("forbidden_actions", [])
    if forbidden:
        lines.append(f"- 禁止动作：{'；'.join(forbidden[:3])}")
    return lines
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_report_theme_semantics.py -q
```

Expected:

```text
全部通过
```

- [ ] **Step 5: 提交**

```powershell
git add hot_stock_agent/reports/generator.py hot_stock_agent/tests/test_v319_report_theme_semantics.py
git commit -m "V3.19 render theme radar report sections"
```

---

### Task 7: 数据质量报告接入 V3.19 摘要

**Files:**

- Modify: `hot_stock_agent/reports/quality_report.py`
- Modify: `hot_stock_agent/scripts/run_premarket.py`
- Test: `hot_stock_agent/tests/test_v319_report_theme_semantics.py`
- Test: `hot_stock_agent/tests/test_v36_quality_report.py`

- [ ] **Step 1: 写失败测试**

在 `hot_stock_agent/tests/test_v319_report_theme_semantics.py` 追加：

```python
from hot_stock_agent.reports.quality_report import build_quality_report, _render_markdown


def test_quality_report_renders_v319_theme_radar_quality():
    theme_quality = {
        "turnover_leaders": "missing",
        "top10_theme_labels": "available",
        "generic_label_filter": "enabled",
        "intraday_continuation": "pre_market_pending",
    }
    report = build_quality_report(
        trade_date="20260521",
        stage_timings={},
        candidate_result={"candidates": []},
        collector_results={},
        overnight_context={},
        predictions=[],
        theme_radar_quality=theme_quality,
    )

    md = _render_markdown(report)

    assert "## V3.19 主线雷达数据质量" in md
    assert "昨日成交额排行：missing" in md
    assert "泛化标签过滤：enabled" in md
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_report_theme_semantics.py::test_quality_report_renders_v319_theme_radar_quality -q
```

Expected:

```text
TypeError: build_quality_report() got an unexpected keyword argument 'theme_radar_quality'
```

- [ ] **Step 3: 修改质量报告函数签名与 Markdown**

在 `build_quality_report()` 和 `write_quality_report()` 增加参数：

```python
theme_radar_quality: dict | None = None,
```

返回结构中加入：

```python
"theme_radar_quality": theme_radar_quality or {},
```

在 `_render_markdown()` 中追加：

```python
theme_quality = report.get("theme_radar_quality", {})
if theme_quality:
    lines.extend([
        "",
        "## V3.19 主线雷达数据质量",
        f"- 昨日成交额排行：{theme_quality.get('turnover_leaders', 'unknown')}",
        f"- Top10 题材标签：{theme_quality.get('top10_theme_labels', 'unknown')}",
        f"- 泛化标签过滤：{theme_quality.get('generic_label_filter', 'unknown')}",
        f"- 盘中持续数据：{theme_quality.get('intraday_continuation', 'unknown')}",
    ])
```

在 `run_premarket.py` 中，`generate_outputs()` 返回 `report_input_data` 后构建：

```python
theme_radar_quality = {
    "turnover_leaders": (report_input_data.get("turnover_leader_context") or {}).get("data_status", "missing"),
    "top10_theme_labels": "available" if report_input_data.get("theme_radar") else "missing",
    "generic_label_filter": "enabled",
    "intraday_continuation": (report_input_data.get("turnover_leader_context") or {}).get("data_mode", "unknown"),
}
```

调用 `write_quality_report()` 时传入：

```python
theme_radar_quality=theme_radar_quality,
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_report_theme_semantics.py hot_stock_agent/tests/test_v36_quality_report.py -q
```

Expected:

```text
全部通过
```

- [ ] **Step 5: 提交**

```powershell
git add hot_stock_agent/reports/quality_report.py hot_stock_agent/scripts/run_premarket.py hot_stock_agent/tests/test_v319_report_theme_semantics.py
git commit -m "V3.19 add theme radar quality report"
```

---

### Task 8: 聚焦验证、全量验证与真实流程验收

**Files:**

- No new files required

- [ ] **Step 1: 聚焦测试**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v319_theme_taxonomy.py hot_stock_agent/tests/test_v319_theme_radar.py hot_stock_agent/tests/test_v319_turnover_leaders.py hot_stock_agent/tests/test_v319_rotation_radar.py hot_stock_agent/tests/test_v319_report_theme_semantics.py -q
```

Expected:

```text
全部通过
```

- [ ] **Step 2: 相邻测试**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v3_outputs.py hot_stock_agent/tests/test_v315_report_executability.py hot_stock_agent/tests/test_v316_report_auditability.py hot_stock_agent/tests/test_v36_quality_report.py -q
```

Expected:

```text
全部通过
```

- [ ] **Step 3: 全量测试**

Run:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests -q
```

Expected:

```text
全部通过
```

- [ ] **Step 4: 真实盘前流程验证**

Run:

```powershell
python hot_stock_agent/main.py --mode pre_market --date 20260521 --force --output-suffix v319_theme_verify
```

Expected files:

```text
hot_stock_agent/output/reports/20260521_v319_theme_verify/prediction.md
hot_stock_agent/output/reports/20260521_v319_theme_verify/top20_report_input.json
hot_stock_agent/output/reports/20260521_v319_theme_verify/top20_full.json
hot_stock_agent/output/reports/20260521_v319_theme_verify/data_quality_report.md
```

Manual checks:

- `prediction.md` 有 `## 主线候选簇`。
- `prediction.md` 有 `## 昨日成交额核心股承接`。
- `prediction.md` 有 `## 主线切换雷达`。
- `prediction.md` 不再出现 `主线板块：国家大基金持股` 这类泛化标签主线表达。
- `top20_report_input.json` 有 `theme_radar`、`turnover_leader_context`、`rotation_radar`。
- `top20_full.json` 原始排名不变，并有 `theme_execution_view`。
- `data_quality_report.md` 有 `## V3.19 主线雷达数据质量`。

- [ ] **Step 5: 如果盘中数据源未明确可用，不强跑盘中验证**

如果执行者确认盘中实时数据可用，可以运行：

```powershell
python hot_stock_agent/main.py --mode intraday --date 20260521 --time 1030 --output-suffix v319_theme_verify
```

如果盘中实时数据不可用，最终报告必须写：

```text
盘中实时验证未执行；V3.19 当前仅完成盘前报告语义和结构化输出验证。
```

- [ ] **Step 6: 最终 diff 检查**

Run:

```powershell
git diff --check
git status --short
```

Expected:

```text
git diff --check 不报错。
git status --short 只包含 V3.19 相关文件和用户已有未提交文件。
```

- [ ] **Step 7: 最终提交**

```powershell
git add hot_stock_agent/analysis hot_stock_agent/reports/generator.py hot_stock_agent/reports/quality_report.py hot_stock_agent/scripts/run_premarket.py hot_stock_agent/tests/test_v319_theme_taxonomy.py hot_stock_agent/tests/test_v319_theme_radar.py hot_stock_agent/tests/test_v319_turnover_leaders.py hot_stock_agent/tests/test_v319_rotation_radar.py hot_stock_agent/tests/test_v319_report_theme_semantics.py
git commit -m "V3.19 add theme radar and rotation view"
```

若前面已经按任务分多次提交，最后不需要重复提交同一批文件，只需确保 `git status --short` 中没有漏掉 V3.19 相关改动。

---

## 验收标准

Claude Code 完成后，必须在交付说明中逐条回答：

- 是否新增 `theme_radar`、`turnover_leader_context`、`rotation_radar`。
- 是否保留 Top20 原始排名。
- 是否没有改评分权重。
- 是否没有删除原始标签。
- 是否没有把泛化标签当交易主线。
- 是否在主线未确认时降级为观察语气。
- 是否输出昨日成交额核心承接的数据状态。
- 是否输出主线切换候选的确认条件和失效条件。
- 聚焦测试结果。
- 全量测试结果。
- 真实流程验证报告路径。
- 未验证风险。

---

## 自审

Spec coverage:

- 泛化标签过滤：Task 1。
- 主线候选簇：Task 2。
- 昨日成交额核心承接：Task 3。
- 主线切换雷达：Task 4。
- JSON 输出：Task 5。
- Markdown 语义：Task 6。
- data_quality_report：Task 7。
- 测试和真实流程验证：Task 8。

Scope check:

- 本计划只做解释层、观察层、报告层。
- 不进入评分权重。
- 不进入候选池来源。
- 不进入 V3.20 龙头雷达。
- 不进入 V3.18 formal 回测增强。

Data safety check:

- 盘前允许使用上一交易日历史成交额排行。
- 盘前不判断当日承接，只写待确认。
- 盘中实时数据失败时写数据不足。
- 不读取历史文件伪装实时结果。

Trading safety check:

- 主线未确认时不输出积极买入语气。
- 切换候选只代表观察方向。
- 泛化标签不能成为买入理由。

