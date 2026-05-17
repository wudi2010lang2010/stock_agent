# Hot Stock Agent V3.2 盘前上下文增强 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在盘前预测前生成可追溯的复盘、新闻、题材和竞价上下文，并把它转化为候选池、评分和 Top5 交易策略输出。

**Architecture:** 新增独立的 `context` 模块负责生成 `overnight_context`，不把新闻和复盘逻辑塞进现有采集器。候选池、评分和报告只消费结构化上下文，数据源失败时使用空上下文降级运行。

**Tech Stack:** Python、pandas、pydantic、pytest、现有 Tushare/i问财/腾讯行情客户端、现有 JSON/Markdown 输出工具。

---

## 文件结构

- Create: `hot_stock_agent/context/__init__.py`
  上下文模块包入口。
- Create: `hot_stock_agent/context/overnight_context.py`
  盘前上下文数据结构、空上下文生成、复盘摘要、新闻/题材映射、Markdown 摘要。
- Create: `hot_stock_agent/context/top5_strategy.py`
  Top5 条件化交易策略生成。
- Modify: `hot_stock_agent/models/state.py`
  增加上下文和 Top5 策略模型。
- Modify: `hot_stock_agent/agents/supervisor.py`
  候选池支持 D/E 层上下文来源，并返回元数据。
- Modify: `hot_stock_agent/agents/processors/signal_processor.py`
  接收上下文指标，新增辅助分和风险惩罚字段。
- Modify: `hot_stock_agent/agents/processors/scoring_engine.py`
  把上下文辅助分以保守权重接入总分。
- Modify: `hot_stock_agent/agents/processors/rank_aggregator.py`
  输出上下文字段和 Top5 策略。
- Modify: `hot_stock_agent/reports/generator.py`
  输出 `overnight_context.json`、`overnight_context.md`，并在 `prediction.md` 增加上下文和 Top5 策略章节。
- Modify: `hot_stock_agent/scripts/run_premarket.py`
  在构建候选池前生成上下文，并贯穿候选池、评分和报告。
- Create: `hot_stock_agent/tests/test_v32_overnight_context.py`
  测试上下文结构、降级和摘要。
- Create: `hot_stock_agent/tests/test_v32_context_scoring.py`
  测试上下文指标进入评分。
- Create: `hot_stock_agent/tests/test_v32_top5_strategy.py`
  测试 Top5 策略字段完整。

---

### Task 1: 盘前上下文数据结构和空降级

**Files:**
- Create: `hot_stock_agent/context/__init__.py`
- Create: `hot_stock_agent/context/overnight_context.py`
- Modify: `hot_stock_agent/models/state.py`
- Test: `hot_stock_agent/tests/test_v32_overnight_context.py`

- [ ] **Step 1: 写失败测试**

在 `hot_stock_agent/tests/test_v32_overnight_context.py` 增加：

```python
from hot_stock_agent.context.overnight_context import build_empty_overnight_context


def test_empty_overnight_context_has_required_shape():
    ctx = build_empty_overnight_context("20260515", "20260514")

    assert ctx["trade_date"] == "20260515"
    assert ctx["prev_trade_date"] == "20260514"
    assert ctx["data_quality"]["news_available"] is False
    assert ctx["data_quality"]["review_available"] is False
    assert ctx["themes"] == []
    assert ctx["news_items"] == []
    assert ctx["market_review"]["market_regime"] == "未知"
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v32_overnight_context.py -v
```

Expected: FAIL，原因是 `hot_stock_agent.context.overnight_context` 尚不存在。

- [ ] **Step 3: 实现最小上下文结构**

在 `hot_stock_agent/context/__init__.py` 增加：

```python
"""盘前上下文模块。"""
```

在 `hot_stock_agent/context/overnight_context.py` 增加：

```python
from datetime import datetime


def build_empty_overnight_context(trade_date: str, prev_trade_date: str) -> dict:
    return {
        "trade_date": trade_date,
        "prev_trade_date": prev_trade_date,
        "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "market_review": {
            "market_regime": "未知",
            "limit_up_count": 0,
            "limit_down_count": 0,
            "max_ladder": 0,
            "blow_rate": None,
            "promotion_rate": None,
            "strong_themes": [],
            "retreat_themes": [],
            "summary": "复盘数据不可用，使用空上下文降级运行。",
        },
        "news_items": [],
        "themes": [],
        "context_candidates": [],
        "data_quality": {
            "review_available": False,
            "news_available": False,
            "theme_mapping_available": False,
            "auction_available": False,
        },
        "warnings": ["盘前上下文数据不足，预测主要依赖原有行情和榜单指标。"],
    }
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v32_overnight_context.py -v
```

Expected: PASS。

---

### Task 2: 生成昨日复盘和题材上下文

**Files:**
- Modify: `hot_stock_agent/context/overnight_context.py`
- Test: `hot_stock_agent/tests/test_v32_overnight_context.py`

- [ ] **Step 1: 写复盘测试**

追加测试：

```python
import pandas as pd

from hot_stock_agent.context.overnight_context import summarize_market_review


def test_summarize_market_review_counts_limit_and_themes():
    limit_df = pd.DataFrame([
        {"ts_code": "000001.SZ", "limit": "U", "limit_times": 2},
        {"ts_code": "000002.SZ", "limit": "U", "limit_times": 1},
        {"ts_code": "000003.SZ", "limit": "D", "limit_times": 0},
    ])
    concept_detail = pd.DataFrame([
        {"ts_code": "000001.SZ", "concept_name": "存储芯片"},
        {"ts_code": "000002.SZ", "concept_name": "存储芯片"},
        {"ts_code": "000003.SZ", "concept_name": "贵金属"},
    ])

    review = summarize_market_review(limit_df, concept_detail)

    assert review["limit_up_count"] == 2
    assert review["limit_down_count"] == 1
    assert review["max_ladder"] == 2
    assert review["strong_themes"][0]["theme_name"] == "存储芯片"
    assert review["market_regime"] in {"进攻", "均衡", "防守"}
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v32_overnight_context.py -v
```

Expected: FAIL，原因是 `summarize_market_review` 尚不存在。

- [ ] **Step 3: 实现复盘摘要**

在 `overnight_context.py` 增加：

```python
def summarize_market_review(limit_df, concept_detail) -> dict:
    if limit_df is None or limit_df.empty:
        return build_empty_overnight_context("", "")["market_review"]

    limit_up = limit_df[limit_df.get("limit") == "U"] if "limit" in limit_df.columns else limit_df
    limit_down = limit_df[limit_df.get("limit") == "D"] if "limit" in limit_df.columns else limit_df.iloc[0:0]
    max_ladder = int(limit_df["limit_times"].max()) if "limit_times" in limit_df.columns and not limit_df.empty else 0

    strong_themes = []
    if concept_detail is not None and not concept_detail.empty and "concept_name" in concept_detail.columns:
        up_codes = set(limit_up["ts_code"].dropna().astype(str).tolist())
        concept_up = concept_detail[concept_detail["ts_code"].isin(up_codes)]
        counts = concept_up["concept_name"].value_counts().head(10)
        strong_themes = [
            {"theme_name": name, "limit_up_count": int(count), "reason": f"昨日涨停股中有 {int(count)} 只属于该题材。"}
            for name, count in counts.items()
        ]

    limit_up_count = int(len(limit_up))
    if limit_up_count >= 80 and max_ladder >= 4:
        regime = "进攻"
    elif limit_up_count >= 50:
        regime = "均衡"
    else:
        regime = "防守"

    return {
        "market_regime": regime,
        "limit_up_count": limit_up_count,
        "limit_down_count": int(len(limit_down)),
        "max_ladder": max_ladder,
        "blow_rate": None,
        "promotion_rate": None,
        "strong_themes": strong_themes,
        "retreat_themes": [],
        "summary": f"昨日涨停 {limit_up_count} 只，跌停 {int(len(limit_down))} 只，连板高度 {max_ladder}。",
    }
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v32_overnight_context.py -v
```

Expected: PASS。

---

### Task 3: 候选池接入 D/E 层上下文来源

**Files:**
- Modify: `hot_stock_agent/agents/supervisor.py`
- Test: `hot_stock_agent/tests/test_v3_candidate_pool.py`

- [ ] **Step 1: 写候选池测试**

在 `test_v3_candidate_pool.py` 增加：

```python
def test_candidate_pool_accepts_context_candidates(monkeypatch):
    from hot_stock_agent.agents import supervisor

    monkeypatch.setattr(supervisor.tc, "get_limit_list_d", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_ths_hot", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_dc_hot", lambda trade_date: None)
    monkeypatch.setattr(supervisor.tc, "get_daily_basic", lambda trade_date: None)
    monkeypatch.setattr(supervisor, "apply_filters", lambda codes, trade_date, degraded=False: codes)

    context = {
        "context_candidates": [
            {"ts_code": "300001.SZ", "source": "overnight_news", "tier": "D", "confidence": 0.7, "reason": "隔夜新闻催化"},
            {"ts_code": "300002.SZ", "source": "strong_theme_core", "tier": "E", "confidence": 0.65, "reason": "昨日强题材核心股"},
        ]
    }

    result = supervisor.build_candidate_pool_with_meta("20260514", overnight_context=context)

    assert result["candidates"] == ["300001.SZ", "300002.SZ"]
    assert result["meta"]["300001.SZ"]["candidate_tier"] == "D"
    assert result["meta"]["300002.SZ"]["candidate_tier"] == "E"
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v3_candidate_pool.py::test_candidate_pool_accepts_context_candidates -v
```

Expected: FAIL，原因是 `build_candidate_pool_with_meta` 不接收 `overnight_context`。

- [ ] **Step 3: 修改候选池接口**

修改函数签名：

```python
def build_candidate_pool_with_meta(trade_date: str, overnight_context: dict = None) -> dict:
```

在活跃异动来源后、排序前增加：

```python
    context_candidates = (overnight_context or {}).get("context_candidates", [])
    for item in context_candidates:
        code = item.get("ts_code", "")
        source = item.get("source", "overnight_context")
        tier = item.get("tier", "D")
        confidence = float(item.get("confidence", 0.6))
        reason = item.get("reason", "盘前上下文来源")
        order_counter = _add_candidate(candidate_meta, code, source, tier, confidence, reason, order_counter)
    if context_candidates:
        source_count += 1
        print(f"[supervisor] Context candidates: {len(context_candidates)} stocks")
```

扩展 `_tier_rank`：

```python
def _tier_rank(tier: str) -> int:
    return {"A": 0, "B": 1, "D": 2, "E": 3, "C": 4}.get(tier, 9)
```

- [ ] **Step 4: 保持旧接口兼容**

确认 `build_candidate_pool(trade_date)` 不需要改调用方：

```python
def build_candidate_pool(trade_date: str) -> List[str]:
    result = build_candidate_pool_with_meta(trade_date)
    return result["candidates"]
```

- [ ] **Step 5: 运行候选池测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v3_candidate_pool.py -v
```

Expected: PASS。

---

### Task 4: 上下文指标进入信号和评分

**Files:**
- Modify: `hot_stock_agent/agents/processors/signal_processor.py`
- Modify: `hot_stock_agent/agents/processors/scoring_engine.py`
- Test: `hot_stock_agent/tests/test_v32_context_scoring.py`

- [ ] **Step 1: 写评分测试**

创建 `test_v32_context_scoring.py`：

```python
from hot_stock_agent.agents.processors.signal_processor import apply_context_scores


def test_apply_context_scores_adds_positive_and_penalty_fields():
    scores = {
        "300001.SZ": {"raw": {}, "risk_flags": [], "data_quality": {}},
        "300002.SZ": {"raw": {}, "risk_flags": [], "data_quality": {}},
    }
    context = {
        "themes": [
            {
                "theme_name": "存储芯片",
                "strength": 0.9,
                "continuation": 0.8,
                "crowding_risk": 0.2,
                "related_stocks": ["300001.SZ"],
                "reason": "隔夜利好叠加昨日强势。",
            },
            {
                "theme_name": "贵金属",
                "strength": 0.3,
                "continuation": 0.1,
                "crowding_risk": 0.9,
                "related_stocks": ["300002.SZ"],
                "reason": "昨日高潮后早盘走弱。",
            },
        ]
    }

    apply_context_scores(scores, context)

    assert scores["300001.SZ"]["raw"]["news_catalyst_score"] > 0
    assert scores["300001.SZ"]["raw"]["sector_continuation_score"] > 0
    assert scores["300002.SZ"]["raw"]["theme_crowding_penalty"] > 0
    assert "题材拥挤" in scores["300002.SZ"]["risk_flags"]
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v32_context_scoring.py -v
```

Expected: FAIL，原因是 `apply_context_scores` 尚不存在。

- [ ] **Step 3: 实现上下文分数函数**

在 `signal_processor.py` 增加：

```python
def apply_context_scores(scores: dict, overnight_context: dict = None):
    context = overnight_context or {}
    themes = context.get("themes", [])
    for theme in themes:
        related = theme.get("related_stocks", [])
        strength = float(theme.get("strength", 0) or 0)
        continuation = float(theme.get("continuation", 0) or 0)
        crowding = float(theme.get("crowding_risk", 0) or 0)
        for code in related:
            if code not in scores:
                continue
            raw = scores[code].setdefault("raw", {})
            raw["news_catalyst_score"] = max(raw.get("news_catalyst_score", 0), round(strength * 100, 1))
            raw["sector_continuation_score"] = max(raw.get("sector_continuation_score", 0), round(continuation * 100, 1))
            raw["theme_crowding_penalty"] = max(raw.get("theme_crowding_penalty", 0), round(crowding * 30, 1))
            raw["context_theme_name"] = theme.get("theme_name", "")
            raw["context_theme_reason"] = theme.get("reason", "")
            scores[code].setdefault("data_quality", {})["overnight_context"] = "available"
            if crowding >= 0.75 and "题材拥挤" not in scores[code].setdefault("risk_flags", []):
                scores[code]["risk_flags"].append("题材拥挤")
```

在 `process_signals` 签名增加：

```python
    overnight_context: dict = None,
```

并在风险检测前调用：

```python
    apply_context_scores(scores, overnight_context)
```

- [ ] **Step 4: 在评分引擎接入保守权重**

在 `scoring_engine.py` 中读取 `raw`：

```python
context_bonus = min(8.0, 0.04 * raw.get("news_catalyst_score", 0) + 0.04 * raw.get("sector_continuation_score", 0))
context_penalty = min(8.0, 0.15 * raw.get("theme_crowding_penalty", 0) + 0.15 * raw.get("retreat_penalty", 0))
total_score = total_score + context_bonus - context_penalty
```

要求：上下文加分上限 8 分，惩罚上限 8 分，第一版不让新闻因子压倒原五维评分。

- [ ] **Step 5: 运行评分测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v32_context_scoring.py hot_stock_agent/tests/test_scoring.py -v
```

Expected: PASS。

---

### Task 5: Top5 条件化交易策略输出

**Files:**
- Create: `hot_stock_agent/context/top5_strategy.py`
- Modify: `hot_stock_agent/agents/processors/rank_aggregator.py`
- Modify: `hot_stock_agent/reports/generator.py`
- Test: `hot_stock_agent/tests/test_v32_top5_strategy.py`

- [ ] **Step 1: 写 Top5 策略测试**

创建 `test_v32_top5_strategy.py`：

```python
from hot_stock_agent.context.top5_strategy import build_top5_strategy


def test_build_top5_strategy_has_required_fields():
    stock = {
        "rank": 1,
        "ts_code": "300001.SZ",
        "name": "测试股份",
        "risk_level": "中",
        "raw": {
            "news_catalyst_score": 85,
            "sector_continuation_score": 80,
            "volume_ratio": 2.5,
            "context_theme_name": "存储芯片",
        },
    }

    strategy = build_top5_strategy(stock)

    assert strategy["buy_timing"]
    assert strategy["entry_conditions"]
    assert strategy["take_profit_strategy"]
    assert strategy["stop_loss_strategy"]
    assert strategy["position_suggestion"]
    assert strategy["invalid_conditions"]
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v32_top5_strategy.py -v
```

Expected: FAIL，原因是 `top5_strategy.py` 尚不存在。

- [ ] **Step 3: 实现策略生成**

在 `hot_stock_agent/context/top5_strategy.py` 增加：

```python
def build_top5_strategy(stock: dict) -> dict:
    raw = stock.get("raw", {})
    risk_level = stock.get("risk_level", "中")
    theme = raw.get("context_theme_name", "")
    volume_ratio = float(raw.get("volume_ratio", 0) or 0)

    if risk_level == "高":
        position = "谨慎观察，除非竞价和板块同时强确认，否则不追高。"
    elif volume_ratio >= 2:
        position = "标准仓位以下，等待量价确认后分批参与。"
    else:
        position = "轻仓试探，优先等待回踩确认。"

    theme_text = f"所属题材 {theme} 需要同步走强。" if theme else "所属板块需要同步走强。"

    return {
        "buy_timing": "优先等待竞价不弱、开盘后放量站稳分时均价线，或回踩均价线不破后再考虑。",
        "entry_conditions": [
            "开盘后价格不低于昨日收盘价附近，不能低开低走。",
            "分时成交量明显放大，且主动买盘持续。",
            theme_text,
        ],
        "take_profit_strategy": [
            "第一止盈位参考盘中冲高 3%-5% 区间，放量封板则保留强势观察。",
            "冲高后跌破分时均价线且板块同步回落时，优先落袋。",
        ],
        "stop_loss_strategy": [
            "跌破开盘价且无法快速收回时降低仓位。",
            "跌破分时均价线并持续放量走弱时止损。",
            "板块不延续或题材证伪时，不等待技术反抽。",
        ],
        "position_suggestion": position,
        "invalid_conditions": [
            "竞价明显不及预期。",
            "开盘低开低走。",
            "所属板块未延续或快速退潮。",
            "放量滞涨或冲高回落。",
        ],
    }
```

- [ ] **Step 4: 聚合器只给 Top5 附加完整策略**

在 `rank_aggregator.aggregate_ranks` 得到 `entry` 后增加：

```python
        if rank_idx <= 5:
            from ...context.top5_strategy import build_top5_strategy
            entry["trading_strategy"] = build_top5_strategy(entry)
        elif rank_idx <= 10:
            entry["watch_strategy"] = "仅作为观察池，等待板块和个股强确认，不输出完整交易计划。"
```

- [ ] **Step 5: 报告输入包含策略字段**

在 `reports/generator.py` 的 `report_predictions.append` 字段中增加：

```python
            "trading_strategy": p.get("trading_strategy", {}),
            "watch_strategy": p.get("watch_strategy", ""),
```

- [ ] **Step 6: 运行 Top5 策略测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v32_top5_strategy.py hot_stock_agent/tests/test_v3_outputs.py -v
```

Expected: PASS。

---

### Task 6: 盘前流程输出上下文文件和中文报告章节

**Files:**
- Modify: `hot_stock_agent/context/overnight_context.py`
- Modify: `hot_stock_agent/scripts/run_premarket.py`
- Modify: `hot_stock_agent/reports/generator.py`
- Test: `hot_stock_agent/tests/test_v3_outputs.py`

- [ ] **Step 1: 增加上下文写文件测试**

在 `test_v3_outputs.py` 增加：

```python
from hot_stock_agent.context.overnight_context import write_overnight_context_files


def test_write_overnight_context_files_creates_json_and_md(tmp_path):
    ctx = {
        "trade_date": "20260515",
        "prev_trade_date": "20260514",
        "market_review": {"summary": "昨日涨停 80 只。", "strong_themes": []},
        "themes": [],
        "news_items": [],
        "data_quality": {"news_available": False},
        "warnings": ["新闻数据不可用。"],
    }

    write_overnight_context_files(ctx, tmp_path)

    assert (tmp_path / "overnight_context.json").exists()
    assert (tmp_path / "overnight_context.md").exists()
    assert "昨日涨停" in (tmp_path / "overnight_context.md").read_text(encoding="utf-8")
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v3_outputs.py::test_write_overnight_context_files_creates_json_and_md -v
```

Expected: FAIL，原因是 `write_overnight_context_files` 尚不存在。

- [ ] **Step 3: 实现上下文输出**

在 `overnight_context.py` 增加：

```python
import json
from pathlib import Path


def write_overnight_context_files(context: dict, output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "overnight_context.json"
    md_path = output_dir / "overnight_context.md"

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(context, f, ensure_ascii=False, indent=2)

    lines = [
        "# 盘前上下文",
        "",
        f"**预测日期**: {context.get('trade_date', '')}",
        f"**复盘基准日**: {context.get('prev_trade_date', '')}",
        "",
        "## 昨日复盘",
        context.get("market_review", {}).get("summary", "复盘数据不可用。"),
        "",
        "## 今日题材催化",
    ]
    themes = context.get("themes", [])
    if themes:
        for item in themes:
            lines.append(f"- {item.get('theme_name', '')}: {item.get('reason', '')}")
    else:
        lines.append("- 暂无可用题材催化。")

    warnings = context.get("warnings", [])
    if warnings:
        lines.extend(["", "## 数据风险"])
        for warning in warnings:
            lines.append(f"- {warning}")

    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
```

- [ ] **Step 4: 串接盘前流程**

在 `run_premarket.py` 中，计算 `prev_date` 后增加：

```python
    from hot_stock_agent.context.overnight_context import build_empty_overnight_context, write_overnight_context_files
    overnight_context = build_empty_overnight_context(trade_date, prev_date)
```

候选池调用改为：

```python
    from hot_stock_agent.agents.supervisor import build_candidate_pool_with_meta, run_collectors
    candidate_result = build_candidate_pool_with_meta(prev_date, overnight_context=overnight_context)
    candidates = candidate_result["candidates"]
```

信号处理调用增加：

```python
        overnight_context=overnight_context,
```

生成报告前写上下文：

```python
    write_overnight_context_files(overnight_context, output_dir)
```

修复最终输出提示：

```python
    print(f"[run_premarket] 盘前预测完成，输出目录: {output_dir}")
```

- [ ] **Step 5: Markdown 增加上下文和 Top5 策略章节**

在 `reports/generator.py` 的 `_write_markdown_report` 表格后追加：

```python
    lines.extend(["", "## Top5 交易策略", ""])
    for p in predictions[:5]:
        strategy = p.get("trading_strategy", {})
        lines.append(f"### {p.get('rank')}、{p.get('name', '')}（{p.get('ts_code', '')}）")
        lines.append(f"- 买入时机：{strategy.get('buy_timing', '缺少盘中确认，策略可信度下降。')}")
        lines.append(f"- 仓位建议：{strategy.get('position_suggestion', '谨慎观察。')}")
        lines.append(f"- 触发条件：{'；'.join(strategy.get('entry_conditions', []))}")
        lines.append(f"- 止盈策略：{'；'.join(strategy.get('take_profit_strategy', []))}")
        lines.append(f"- 止损策略：{'；'.join(strategy.get('stop_loss_strategy', []))}")
        lines.append(f"- 失效条件：{'；'.join(strategy.get('invalid_conditions', []))}")
        lines.append("")
```

- [ ] **Step 6: 运行输出测试**

Run:

```powershell
python -m pytest hot_stock_agent/tests/test_v3_outputs.py hot_stock_agent/tests/test_v32_top5_strategy.py -v
```

Expected: PASS。

---

### Task 7: 端到端验证和对照运行

**Files:**
- Modify: `docs/superpowers/plans/2026-05-15-hot-stock-agent-v32-context.md`
- Output: `hot_stock_agent/output/reports/<YYYYMMDD>_v32_context/`

- [ ] **Step 1: 运行完整测试**

Run:

```powershell
python -m pytest hot_stock_agent -v
```

Expected: 全部 PASS。

- [ ] **Step 2: 跑 V3.2 对照输出**

Run:

```powershell
python -u hot_stock_agent/main.py --mode pre_market --date 20260515 --force --output-suffix v32_context
```

Expected:

- `hot_stock_agent/output/reports/20260515_v32_context/top20_full.json`
- `hot_stock_agent/output/reports/20260515_v32_context/top20_report_input.json`
- `hot_stock_agent/output/reports/20260515_v32_context/prediction.md`
- `hot_stock_agent/output/reports/20260515_v32_context/overnight_context.json`
- `hot_stock_agent/output/reports/20260515_v32_context/overnight_context.md`

- [ ] **Step 3: 检查 Top5 策略字段**

Run:

```powershell
@'
import json
from pathlib import Path
p = Path("hot_stock_agent/output/reports/20260515_v32_context/top20_report_input.json")
data = json.loads(p.read_text(encoding="utf-8"))
for item in data["predictions"][:5]:
    s = item.get("trading_strategy", {})
    missing = [k for k in ["buy_timing", "entry_conditions", "take_profit_strategy", "stop_loss_strategy", "position_suggestion", "invalid_conditions"] if not s.get(k)]
    print(item["rank"], item["ts_code"], item.get("name", ""), "missing=", missing)
'@ | python -
```

Expected: Top5 每只股票 `missing=[]`。

- [ ] **Step 4: 写执行记录**

在本计划文档末尾追加：

```markdown
## 执行记录

- 测试命令：`python -m pytest hot_stock_agent -v`
- 对照命令：`python -u hot_stock_agent/main.py --mode pre_market --date 20260515 --force --output-suffix v32_context`
- 输出目录：`hot_stock_agent/output/reports/20260515_v32_context/`
- 结论：记录 V3.2 是否成功生成上下文、Top5 策略和对照输出。
```

---

## 自检清单

- V3.2 先生成上下文，再进入候选池和评分。
- 数据源不可用时必须写 `data_quality` 和中文风险提示。
- Top5 输出完整交易策略，Top6-Top10 只作为观察池。
- 新闻和题材只作为辅助分，不压倒原五维评分。
- 所有新增报告和文档输出中文。
- 完整测试必须通过后才能跑对照输出。

## 执行记录

- 执行方式：内联执行。
- 测试命令：`python -m pytest hot_stock_agent -v`
- 测试结果：`39 passed, 35 warnings`
- 对照命令：`python -u hot_stock_agent/main.py --mode pre_market --date 20260515 --force --output-suffix v32_context`
- 输出目录：`hot_stock_agent/output/reports/20260515_v32_context/`
- 已生成文件：`overnight_context.json`、`overnight_context.md`、`top20_full.json`、`top20_report_input.json`、`top20_claude.json`、`prediction.md`
- 上下文结果：`review_available=true`，`theme_mapping_available=true`，复盘摘要为“昨日涨停 11 只，跌停 0 只，连板高度 1。”
- Top5 策略校验：Top5 每只股票均包含买入时机、触发条件、止盈策略、止损策略、仓位建议和策略失效条件。
- 当前限制：本轮已接入昨日复盘和题材映射，但隔夜新闻源仍为结构预留，尚未接入稳定新闻采集。
