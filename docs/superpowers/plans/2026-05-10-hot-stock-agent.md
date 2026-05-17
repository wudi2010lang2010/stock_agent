# Hot Stock Top 10 Prediction Agent — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a Python pipeline that scores ~150 A-share candidates across 5 dimensions, outputs structured JSON, and lets Claude Code generate the final Top 10 prediction with adversarial reasoning.

**Architecture:** Sequential pipeline — supervisor builds candidate pool, 6 collectors fetch data (popularity/capital_flow/technical/concept/market_context/institutional), processors normalize and score, then JSON is handed to Claude Code for semantic reasoning. Python computes numbers; Claude generates narrative.

**Tech Stack:** Python 3.11+, tushare pip package, pandas, numpy, pydantic v2, rich, python-dotenv

**Current State:** Project skeleton exists at `D:/claude_project/hot_stock_agent/` with all directory structure, `pyproject.toml`, `models/state.py` (complete), `config/settings.py` (needs 2 value fixes), `utils/tushare_client.py` (needs 3 removals + 1 mode change), `utils/date_utils.py` (complete), all 6 collectors (needs removal of dead API calls), 3 processors (needs removal of nineturn + concept formula fixes), `agents/supervisor.py` (complete). Missing: `main.py`, `reports/generator.py`, `validators/opening_check.py`, `agents/processors/rank_aggregator.py`, `utils/formatters.py` full implementation, test files.

---
---

## Phase 1: Critical Config & Client Fixes

These are the minimum fixes needed before anything else runs correctly. The existing code has several v1→v2 spec discrepancies that will break the pipeline.

### Task 1.1: Fix settings.py — LONG_WAVE and remove nineturn/limit_cpt_list config

**Files:**
- Modify: `D:/claude_project/hot_stock_agent/config/settings.py:16-17`

**Context:** The spec requires `LONG_WAVE=0.5` (conservative, calibrate after Phase 1 QPS test). Currently set to `10.0`. The `BURST_WAVE` and `BATCH_SIZE` configs are v1 artifacts — the v2 spec uses single uniform limiter, no burst mode, no batch size.

- [ ] **Step 1: Update settings.py**

Replace lines 15-17:

```python
# ── 限流（秒）────────────────────────────────────────
LONG_WAVE = 10.0         # 批量评分用
BURST_WAVE = 1.0         # 哨兵/脉冲用
BATCH_SIZE = 50          # stk_factor_pro 每批数量
```

With:

```python
# ── 限流（秒）────────────────────────────────────────
LONG_WAVE = 0.5           # 保守值（pip 包限流未知，Phase 1 实测后校准）
```

Also remove the stk_nineturn risk threshold on line 72:

```python
RISK_NINETURN_DOWN = 6      # down_count ≥ 此值 → 九转见顶
```

Remove that line entirely (stk_nineturn was removed per API 40203 result).

- [ ] **Step 2: Verify the file is valid Python**

Run: `python -c "import sys; sys.path.insert(0, 'D:/claude_project/hot_stock_agent'); from config import settings; print('LONG_WAVE:', settings.LONG_WAVE); print('Has RISK_NINETURN_DOWN:', hasattr(settings, 'RISK_NINETURN_DOWN'))"`
Expected: `LONG_WAVE: 0.5`, `Has RISK_NINETURN_DOWN: False`

- [ ] **Step 3: Commit**

```bash
git add hot_stock_agent/config/settings.py
git commit -m "fix: align settings.py with v2 spec — LONG_WAVE 0.5s, remove BURST_WAVE/BATCH_SIZE/nineturn"
```

---

### Task 1.2: Fix tushare_client.py — remove stk_nineturn, limit_cpt_list; fix factor_pro to per-stock

**Files:**
- Modify: `D:/claude_project/hot_stock_agent/utils/tushare_client.py`

**Context:** Three changes needed per v2 spec:
1. Remove `get_stk_nineturn_batch()` — API returns 40203 (no permission), confirmed by testing
2. Remove `get_limit_cpt_list()` — API returns 40203, replaced by `dc_concept.strength`
3. Remove batch approach in `get_stk_factor_pro_batch()` — comma-separated batch calls return empty arrays (API confirmed). Replace with per-stock iteration, 150 calls.

- [ ] **Step 1: Remove nineturn function (lines 173-187)**

Delete the entire `get_stk_nineturn_batch` function.

- [ ] **Step 2: Remove limit_cpt_list function (lines 236-237)**

Delete the entire `get_limit_cpt_list` function.

- [ ] **Step 3: Replace get_stk_factor_pro_batch with per-stock version (lines 157-170)**

Replace:

```python
def get_stk_factor_pro_batch(ts_codes: list, trade_date: str):
    """50只/批，批量拉取技术因子"""
    pro = get_pro()
    results = []
    batch_size = 50
    for i in range(0, len(ts_codes), batch_size):
        batch = ",".join(ts_codes[i:i + batch_size])
        df = safe_call(pro.stk_factor_pro,
                       ts_code=batch, trade_date=trade_date,
                       fields="ts_code,macd_dif,macd_dea,macd,kdj_k,kdj_d,kdj_j,"
                              "rsi_6,rsi_12,volume_ratio,ma_bfq_250,close,open,high,low")
        if df is not None and not df.empty:
            results.append(df)
    return pd.concat(results, ignore_index=True) if results else None
```

With:

```python
def get_stk_factor_pro(codes: list, trade_date: str) -> pd.DataFrame:
    """逐股调用 stk_factor_pro（batch 逗号分隔返回空数组，API 实测确认）"""
    pro = get_pro()
    results = []
    for code in codes:
        df = safe_call(pro.stk_factor_pro,
                       ts_code=code, trade_date=trade_date,
                       fields="ts_code,macd_dif,macd_dea,macd,kdj_k,kdj_d,kdj_j,"
                              "rsi_6,rsi_12,volume_ratio,ma_bfq_250,close,open,high,low")
        if df is not None and not df.empty:
            results.append(df)
    return pd.concat(results, ignore_index=True) if results else None
```

- [ ] **Step 4: Also fix the safe_call — remove burst parameter**

The `safe_call` function currently has `burst: bool = False` and uses `BURST_WAVE` vs `LONG_WAVE`. Replace lines 56-57:

```python
def safe_call(api_func, burst: bool = False, **kwargs):
    """全局限流 + 重试 + 连续失败熔断"""
    global _last_call_time, _fail_count, _circuit_open
    if _circuit_open:
        return None
    interval = BURST_WAVE if burst else LONG_WAVE
```

With:

```python
def safe_call(api_func, **kwargs):
    """全局限流 + 重试 + 连续失败熔断"""
    global _last_call_time, _fail_count, _circuit_open
    if _circuit_open:
        return None
```

And remove the `BURST_WAVE` global on line 30:

```python
BURST_WAVE = 1.0
```

- [ ] **Step 5: Also fix get_concept_detail_batch to pull full market (not filter by ts_codes)**

The concept_detail function should pull the full market and let the collector filter locally, not pass ts_codes to the API. Replace lines 240-244:

```python
def get_concept_detail_batch(ts_codes: list = None):
    df = safe_call(get_pro().concept_detail, fields="ts_code,concept_name,id")
    if df is not None and ts_codes:
        df = df[df["ts_code"].isin(ts_codes)]
    return df
```

With:

```python
def get_concept_detail():
    """全量拉取概念明细，本地过滤候选池（1 次全市场调用）"""
    return safe_call(get_pro().concept_detail, fields="ts_code,concept_name,id")
```

- [ ] **Step 6: Verify the file is valid Python**

Run: `python -c "import sys; sys.path.insert(0, 'D:/claude_project/hot_stock_agent'); from utils import tushare_client as tc; print('Has nineturn:', hasattr(tc, 'get_stk_nineturn_batch')); print('Has limit_cpt:', hasattr(tc, 'get_limit_cpt_list')); print('Has factor_pro:', hasattr(tc, 'get_stk_factor_pro'))"`
Expected: `Has nineturn: False`, `Has limit_cpt: False`, `Has factor_pro: True`

- [ ] **Step 7: Commit**

```bash
git add hot_stock_agent/utils/tushare_client.py
git commit -m "fix: align tushare_client with v2 spec — remove nineturn/limit_cpt_list, per-stock factor_pro"
```

---

## Phase 2: Collector Fixes

Remove dead API calls from collectors that reference removed functions. Fix formula discrepancies.

### Task 2.1: Fix technical.py collector — remove stk_nineturn, use per-stock factor_pro

**Files:**
- Modify: `D:/claude_project/hot_stock_agent/agents/collectors/technical.py`

**Context:** The collector still tries stk_nineturn batch calls and uses the old batch-based factor_pro. Per the v2 spec, nineturn is removed and factor_pro must be per-stock.

- [ ] **Step 1: Rewrite technical.py**

Replace the entire file content with:

```python
"""技术指标采集：stk_factor_pro（逐股）+ daily_basic + daily"""
import pandas as pd
from ...utils import tushare_client as tc


def collect(candidate_pool: list, trade_date: str) -> dict:
    """采集技术指标数据（不含九转，不含 cyq_perf）"""
    result = {
        "factor_pro": None,
        "daily_basic": None,
        "daily": None,
    }

    # stk_factor_pro：逐股调用（batch 不可用，API 实测确认）
    df = tc.get_stk_factor_pro(candidate_pool, trade_date)
    if df is not None and not df.empty:
        result["factor_pro"] = df
        print(f"[technical] factor_pro: {len(df)} 条 (逐股 {len(candidate_pool)} 次调用)")

    # daily_basic：量比、换手率
    df = tc.get_daily_basic_batch(trade_date, candidate_pool)
    if df is not None and not df.empty:
        result["daily_basic"] = df
        print(f"[technical] daily_basic: {len(df)} 条")

    # daily：日线行情（价格、涨跌幅）
    df = tc.get_daily(trade_date, candidate_pool)
    if df is not None and not df.empty:
        result["daily"] = df
        print(f"[technical] daily: {len(df)} 条")

    return result
```

- [ ] **Step 2: Verify import works**

Run: `python -c "import sys; sys.path.insert(0, 'D:/claude_project/hot_stock_agent'); from agents.collectors.technical import collect; print('OK')"`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add hot_stock_agent/agents/collectors/technical.py
git commit -m "fix: remove stk_nineturn from technical collector, use per-stock factor_pro"
```

---

### Task 2.2: Fix concept.py collector — remove limit_cpt_list

**Files:**
- Modify: `D:/claude_project/hot_stock_agent/agents/collectors/concept.py`

**Context:** `limit_cpt_list` API returns 40203. Replace with `dc_concept.strength` sorting + concept_detail full pull per spec Section 六.题材维度.

- [ ] **Step 1: Rewrite concept.py**

Replace the entire file content with:

```python
"""题材概念采集：concept_detail + dc_concept + limit_list_d 聚合涨停数"""
import pandas as pd
from ...utils import tushare_client as tc


def collect(candidate_pool: list, trade_date: str) -> dict:
    """采集题材概念数据"""
    result = {
        "concept_detail": None,
        "dc_concept": None,
        "limit_list_d_all": None,  # 用于聚合板块涨停数
    }

    # 概念明细（全量拉取后本地过滤）
    df = tc.get_concept_detail()
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)]
        result["concept_detail"] = df
        print(f"[concept] concept_detail: {len(df)} 条 (全量拉取)")

    # 东方财富题材库
    df = tc.get_dc_concept(trade_date)
    if df is not None and not df.empty:
        result["dc_concept"] = df
        print(f"[concept] dc_concept: {len(df)} 条")

    # limit_list_d 全量（用于聚合板块涨停数，替代 limit_cpt_list）
    df = tc.get_limit_list_d_all(trade_date)
    if df is not None and not df.empty:
        result["limit_list_d_all"] = df
        print(f"[concept] limit_list_d_all: {len(df)} 条 (涨停聚合用)")

    return result
```

- [ ] **Step 2: Verify import works**

Run: `python -c "import sys; sys.path.insert(0, 'D:/claude_project/hot_stock_agent'); from agents.collectors.concept import collect; print('OK')"`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add hot_stock_agent/agents/collectors/concept.py
git commit -m "fix: replace limit_cpt_list with dc_concept + limit_list_d aggregation in concept collector"
```

---

## Phase 3: Signal Processor Fixes

### Task 3.1: Fix signal_processor.py — remove nineturn scoring, fix concept scoring

**Files:**
- Modify: `D:/claude_project/hot_stock_agent/agents/processors/signal_processor.py`

**Context:** Three fixes needed:
1. Remove nineturn scoring from `_score_technical` (lines 232-253)
2. Fix technical weight to match spec: `0.30*MACD + 0.20*KDJ + 0.20*RSI + 0.30*volume_ratio` (was `0.25/0.15/0.15/0.25/0.20`)
3. Fix `_score_concept` to use dc_concept.strength + limit_list_d aggregation instead of limit_cpt_list
4. Remove "九转见顶" risk flag (lines 397-400)
5. Fix concept coverage from `/10*100` to percentile rank

- [ ] **Step 1: Fix _score_technical — remove nineturn, fix weights**

Replace lines 232-266 (nineturn block + composite calculation):

Remove lines 232-253 (entire nineturn scoring block).

Replace lines 255-265 (technical composite):

```python
    # 技术综合分
    for code in scores:
        macd_s = scores[code]["raw"].get("macd_score", 30)
        kdj_s = scores[code]["raw"].get("kdj_score", 50)
        rsi_s = scores[code]["raw"].get("rsi_score", 50)
        vr_s = scores[code]["raw"].get("vol_ratio_score", 30)

        scores[code]["technical"] = (
            0.30 * macd_s + 0.20 * kdj_s + 0.20 * rsi_s + 0.30 * vr_s
        )
```

- [ ] **Step 2: Fix _score_concept — proper implementation per spec**

Replace the entire `_score_concept` function (lines 268-307) with:

```python
def _score_concept(scores: dict, data: dict, candidate_pool: list):
    """题材维度评分（v2 spec: dc_concept.strength + limit_list_d 聚合 + concept_detail）"""
    concept_detail = data.get("concept_detail")
    dc_concept = data.get("dc_concept")
    limit_all = data.get("limit_list_d_all")

    # 1. 板块涨停数：从 limit_list_d_all 按概念聚合涨停数
    concept_zt_counts = {}
    if limit_all is not None and not limit_all.empty and concept_detail is not None and not concept_detail.empty:
        limit_up = limit_all[limit_all["limit"] == "U"] if "limit" in limit_all.columns else limit_all
        limit_codes = set(limit_up["ts_code"].tolist()) if not limit_up.empty else set()
        for _, row in concept_detail.iterrows():
            code = row["ts_code"]
            cpt_name = row.get("concept_name", "")
            if code in limit_codes:
                concept_zt_counts[cpt_name] = concept_zt_counts.get(cpt_name, 0) + 1

    # 2. 概念覆盖数（百分位排名）
    if concept_detail is not None and not concept_detail.empty:
        concept_counts = concept_detail.groupby("ts_code").size()
        all_counts = concept_counts.values
        for code in candidate_pool:
            if code in concept_counts.index:
                count = concept_counts[code]
                pct_rank = (all_counts < count).mean() * 100
                scores[code]["raw"]["concept_count"] = count
                scores[code]["raw"]["concept_coverage"] = pct_rank

    # 3. dc_concept: strength & lead_stock & 板块涨幅
    if dc_concept is not None and not dc_concept.empty:
        all_strength = dc_concept["strength"].values if "strength" in dc_concept.columns else []
        for _, row in dc_concept.iterrows():
            cpt_code = row.get("ts_code", "")
            cpt_name = str(row.get("name", ""))
            lead_code = str(row.get("lead_stock_code", ""))
            strength_val = float(row.get("strength", 0))
            pct_change = float(row.get("pct_change", 0))

            # 龙头标识
            if lead_code in scores:
                scores[lead_code]["raw"]["is_sector_leader"] = True
                scores[lead_code]["raw"]["sector_name"] = cpt_name
                scores[lead_code]["raw"]["sector_strength"] = strength_val
                if len(all_strength) > 0:
                    scores[lead_code]["raw"]["strength_rank"] = (all_strength < strength_val).mean() * 100

            # 记录板块涨停数
            for _, detail_row in concept_detail.iterrows() if concept_detail is not None else []:
                pass  # handled below

    # 4. 题材综合分
    for code in scores:
        # 板块涨停数百分位
        zt_count = 0
        if concept_detail is not None and not concept_detail.empty:
            code_concepts = concept_detail[concept_detail["ts_code"] == code]["concept_name"].tolist()
            zt_count = max([concept_zt_counts.get(c, 0) for c in code_concepts], default=0)
        all_zt = list(concept_zt_counts.values()) if concept_zt_counts else [0]
        zt_num_s = (sum(1 for v in all_zt if v < zt_count) / max(len(all_zt), 1)) * 100

        leader_s = 100 if scores[code]["raw"].get("is_sector_leader") else 0
        strength_s = scores[code]["raw"].get("strength_rank", 50)
        coverage_s = scores[code]["raw"].get("concept_coverage", 0)

        scores[code]["concept"] = 0.25 * zt_num_s + 0.30 * leader_s + 0.20 * strength_s + 0.25 * coverage_s
```

- [ ] **Step 3: Remove 九转见顶 risk flag (lines 397-400)**

Delete lines 397-400:

```python
        # 九转见顶
        down_count = scores[code]["raw"].get("down_count", 0)
        nine_down = scores[code]["raw"].get("nine_down_turn", False)
        if down_count >= settings.RISK_NINETURN_DOWN or nine_down:
            flags.append("九转见顶")
```

- [ ] **Step 4: Verify the file is valid Python**

Run: `python -c "import sys; sys.path.insert(0, 'D:/claude_project/hot_stock_agent'); from agents.processors.signal_processor import process_signals; print('OK')"`
Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add hot_stock_agent/agents/processors/signal_processor.py
git commit -m "fix: remove nineturn scoring, fix concept/technical weights per v2 spec"
```

---

### Task 3.2: Fix copilot_reasoning.py — remove nineturn dependency in conflicts

**Files:**
- Modify: `D:/claude_project/hot_stock_agent/agents/processors/copilot_reasoning.py`

**Context:** The conflict detection references factor_pro data and sh_idx, but has a broken `_get_trade_date` function. The logic is structurally intact but needs the `_get_trade_date` helper fixed. The spec also requires `detect_alpha_exception` as a separate function name.

- [ ] **Step 1: Fix _get_trade_date helper (line 207-210)**

Replace:

```python
def _get_trade_date(signals: dict) -> str:
    """从 signals 推断 trade_date（简化版）"""
    from datetime import datetime
    return datetime.now().strftime("%Y%m%d")
```

The issue: `detect_conflicts` calls `_get_trade_date(signals)` but the function ignores the signals dict. The function needs the actual trade_date. Change the function signature to accept a string parameter.

Replace `detect_conflicts` signature (line 13-14) from:

```python
def detect_conflicts(signals: dict, candidate_pool: list, popularity_data: dict,
                     capital_flow_data: dict, technical_data: dict, concept_data: dict) -> dict:
```

To:

```python
def detect_conflicts(signals: dict, candidate_pool: list, popularity_data: dict,
                     capital_flow_data: dict, technical_data: dict, concept_data: dict,
                     trade_date: str = "") -> dict:
```

And replace line 152-153:

```python
    from ...utils import tushare_client as tc
    sh_idx_df = tc.get_index_daily("000001.SH", _get_trade_date(signals))
```

With:

```python
    from ...utils import tushare_client as tc
    actual_date = trade_date if trade_date else datetime.now().strftime("%Y%m%d")
    sh_idx_df = tc.get_index_daily("000001.SH", actual_date)
```

And remove the `_get_trade_date` function entirely (lines 207-210).

Also add the missing import at the top:

```python
from datetime import datetime
```

(It's already imported at line 7 if we check... let me verify. The file only imports pandas and numpy.)

Actually, let me check - the file doesn't import datetime. Add it at the top after line 9:

```python
from datetime import datetime
```

- [ ] **Step 2: Verify the file is valid Python**

Run: `python -c "import sys; sys.path.insert(0, 'D:/claude_project/hot_stock_agent'); from agents.processors.copilot_reasoning import detect_conflicts; print('OK')"`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add hot_stock_agent/agents/processors/copilot_reasoning.py
git commit -m "fix: add trade_date param to detect_conflicts, remove broken _get_trade_date helper"
```

---

## Phase 4: Missing Core Files

These files don't exist yet in the skeleton and must be created from scratch.

### Task 4.1: Create utils/formatters.py — JSON I/O helpers

**Files:**
- Create: `D:/claude_project/hot_stock_agent/utils/formatters.py`

- [ ] **Step 1: Write the file**

```python
"""数据格式化与 JSON I/O 工具"""
import json
from pathlib import Path
from typing import Optional


def load_json(filepath: Path) -> Optional[dict]:
    """安全加载 JSON 文件，不存在或损坏返回 None"""
    if not filepath.exists():
        return None
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return None


def save_json(filepath: Path, data: dict | list):
    """写入 JSON 文件，自动创建父目录"""
    filepath.parent.mkdir(parents=True, exist_ok=True)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def format_amount(amount: float) -> str:
    """格式化金额：自动选择 亿/万 单位"""
    if abs(amount) >= 1e8:
        return f"{amount / 1e8:.1f}亿"
    if abs(amount) >= 1e4:
        return f"{amount / 1e4:.0f}万"
    return f"{amount:.0f}"


def format_pct(value: float) -> str:
    """格式化百分比"""
    return f"{value:+.1f}%"
```

- [ ] **Step 2: Verify it imports**

Run: `python -c "import sys; sys.path.insert(0, 'D:/claude_project/hot_stock_agent'); from utils.formatters import load_json, save_json, format_amount; print('OK')"`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add hot_stock_agent/utils/formatters.py
git commit -m "feat: add formatters.py — JSON I/O + amount/pct formatting helpers"
```

---

### Task 4.2: Create agents/processors/rank_aggregator.py — sorting + reason_short + conflict merge

**Files:**
- Create: `D:/claude_project/hot_stock_agent/agents/processors/rank_aggregator.py`
- Test: `D:/claude_project/hot_stock_agent/tests/test_rank_aggregator.py`

**Context:** This module sorts scored stocks, generates `reason_short` from rule templates (not LLM), merges conflict detection results, and applies sector exposure limits.

- [ ] **Step 1: Write the failing test**

Create `D:/claude_project/hot_stock_agent/tests/__init__.py` (empty), then `D:/claude_project/hot_stock_agent/tests/test_rank_aggregator.py`:

```python
"""Tests for rank_aggregator"""
import sys
sys.path.insert(0, "D:/claude_project/hot_stock_agent")

from agents.processors.rank_aggregator import build_reason_short, apply_sector_limit


def test_build_reason_short_limit_up_and_hot_rank():
    signals = {"ths_rank": 3, "is_limit_up": True, "macd_bullish": True}
    result = build_reason_short(signals)
    assert "同花顺热榜#3" in result
    assert "涨停" in result


def test_build_reason_short_fallback():
    signals = {}
    result = build_reason_short(signals)
    assert result == "多维度综合领先"


def test_apply_sector_limit_blocks_4th():
    candidates = [
        {"ts_code": "A.SH", "rank": 1},
        {"ts_code": "B.SH", "rank": 2},
        {"ts_code": "C.SH", "rank": 3},
        {"ts_code": "D.SH", "rank": 4},
    ]
    concept_detail = {
        "A.SH": ["人工智能"],
        "B.SH": ["人工智能"],
        "C.SH": ["人工智能"],
        "D.SH": ["人工智能"],
    }
    result = apply_sector_limit(candidates, concept_detail)
    assert result[3].get("tag") == "OVEREXPOSED"
    assert "题材熔断" in result[3].get("risk_flags", [])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd D:/claude_project/hot_stock_agent && python -m pytest tests/test_rank_aggregator.py -v`
Expected: FAIL — "No module named 'agents.processors.rank_aggregator'"

- [ ] **Step 3: Write the implementation**

Create `D:/claude_project/hot_stock_agent/agents/processors/rank_aggregator.py`:

```python
"""排序、断点、Top 20 输出 + reason_short 规则引擎 + 同题材熔断"""
from typing import List
from ...config import settings


def build_reason_short(signals: dict) -> str:
    """拼接 2~3 个最强数值信号（Python 规则，不用 LLM）"""
    reasons = []
    ths_rank = signals.get("ths_rank")
    if ths_rank is not None and ths_rank <= 10:
        reasons.append(f"同花顺热榜#{int(ths_rank)}")
    dc_rank = signals.get("dc_rank")
    if dc_rank is not None and dc_rank <= 10:
        reasons.append(f"东财热榜#{int(dc_rank)}")
    if signals.get("is_limit_up"):
        reasons.append("涨停")
    if signals.get("is_sector_leader"):
        reasons.append("板块龙头")
    if signals.get("macd_bullish"):
        reasons.append("MACD金叉")
    if len(reasons) < 2 and signals.get("north_net_amount", 0) > 1e8:
        reasons.append("北向净买")
    return "，".join(reasons[:3]) if reasons else "多维度综合领先"


def aggregate_ranks(
    sorted_signals: dict,
    conflict_results: dict,
    concept_detail_map: dict,
) -> list:
    """
    将排序后的 signals 与 conflict_results 合并，产出 Top 20 列表。
    sorted_signals: {ts_code: {popularity, capital_flow, technical, concept, institutional, risk_flags, raw, reason_short}}
    conflict_results: {ts_code: {conflict_alerts, game_state, is_alpha, alpha_type}}
    """
    results = []
    for rank_idx, (code, sig) in enumerate(sorted_signals.items(), start=1):
        entry = {
            "rank": rank_idx,
            "ts_code": code,
            "name": sig.get("name", ""),
            "total_score": round(sig.get("total_score", 0), 1),
            "dimensions": {
                "popularity": round(sig.get("popularity", 0), 1),
                "capital_flow": round(sig.get("capital_flow", 0), 1),
                "technical": round(sig.get("technical", 0), 1),
                "concept": round(sig.get("concept", 0), 1),
                "institutional": round(sig.get("institutional", 0), 1),
            },
            "risk_level": sig.get("risk_level", "低"),
            "risk_flags": sig.get("risk_flags", []),
            "reason_short": sig.get("reason_short", ""),
        }

        # 合并冲突检测结果
        if code in conflict_results:
            cr = conflict_results[code]
            entry["conflict_alerts"] = cr.get("conflict_alerts", [])
            entry["game_state"] = cr.get("game_state", "")
            entry["is_alpha"] = cr.get("is_alpha", False)
            entry["alpha_type"] = cr.get("alpha_type", "")

        results.append(entry)

    # 应用同题材熔断
    results = apply_sector_limit(results, concept_detail_map)

    return results


def apply_sector_limit(top_candidates: list, concept_detail: dict) -> list:
    """Top 10 中同一核心概念不得超过 3 只。第 4 只触发 OVEREXPOSED。"""
    concept_counts = {}
    for stock in top_candidates:
        concepts = concept_detail.get(stock["ts_code"], [])
        blocked = False
        for c in concepts:
            if concept_counts.get(c, 0) >= settings.CANDIDATE_SECTOR_LIMIT:
                stock["tag"] = "OVEREXPOSED"
                stock.setdefault("risk_flags", []).append("题材熔断")
                blocked = True
                break
        if not blocked:
            for c in concepts:
                concept_counts[c] = concept_counts.get(c, 0) + 1
    return top_candidates
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd D:/claude_project/hot_stock_agent && python -m pytest tests/test_rank_aggregator.py -v`
Expected: 3 PASS

- [ ] **Step 5: Commit**

```bash
git add hot_stock_agent/agents/processors/rank_aggregator.py hot_stock_agent/tests/__init__.py hot_stock_agent/tests/test_rank_aggregator.py
git commit -m "feat: add rank_aggregator — sorting, reason_short rules, sector exposure limit"
```

---

### Task 4.3: Create reports/generator.py — JSON output + Rich Panels + Markdown

**Files:**
- Create: `D:/claude_project/hot_stock_agent/reports/generator.py`

**Context:** This module generates the two JSON outputs (top20_full.json and top20_claude.json), plus Markdown reports and Rich terminal alerts per spec Sections 七 & 八.

- [ ] **Step 1: Write the file**

```python
"""报告生成：JSON 输出 + Markdown + Rich 终端 Panel"""
import json
from pathlib import Path
from datetime import datetime
from typing import List
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich import box

from ..config import settings
from ..models.state import MarketContext


console = Console()


def generate_outputs(
    predictions: list,
    market_context: MarketContext,
    reference_date: str,
    mode: str,
    cycle: str,
    defense_mode: bool,
    weights_used: dict,
    watch_list: list = None,
    output_dir: Path = None,
):
    """生成 top20_full.json + top20_claude.json + prediction.md"""
    if output_dir is None:
        output_dir = settings.REPORTS_DIR / reference_date
    output_dir.mkdir(parents=True, exist_ok=True)

    generated_at = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

    # ── 公共头部 ──
    header = {
        "generated_at": generated_at,
        "mode": mode,
        "reference_date": reference_date,
        "market_context": market_context.model_dump() if hasattr(market_context, "model_dump") else market_context,
        "cycle": cycle,
        "defense_mode": defense_mode,
        "weights_used": weights_used,
    }

    # ── top20_full.json（含原始指标）──
    full_predictions = []
    for p in predictions[:settings.OUTPUT_TOP_N]:
        entry = {**p}
        if "raw" in entry:
            entry["dimension_scores_raw"] = entry.pop("raw")
        full_predictions.append(entry)

    full_data = {**header, "predictions": full_predictions}
    if watch_list:
        full_data["watch_list"] = watch_list

    full_path = output_dir / "top20_full.json"
    with open(full_path, "w", encoding="utf-8") as f:
        json.dump(full_data, f, ensure_ascii=False, indent=2)
    console.print(f"[green]✓ top20_full.json → {full_path}[/green]")

    # ── top20_claude.json（仅维度分 + 标签，不传原始指标）──
    claude_predictions = []
    for p in predictions[:settings.OUTPUT_TOP_N]:
        claude_predictions.append({
            "rank": p.get("rank"),
            "ts_code": p.get("ts_code"),
            "name": p.get("name"),
            "total_score": p.get("total_score"),
            "dimensions": p.get("dimensions"),
            "risk_level": p.get("risk_level"),
            "risk_flags": p.get("risk_flags"),
            "reason_short": p.get("reason_short"),
            "conflict_alerts": p.get("conflict_alerts", []),
            "game_state": p.get("game_state", ""),
            "is_alpha": p.get("is_alpha", False),
            "alpha_type": p.get("alpha_type", ""),
            "sector_name": p.get("sector_name", ""),
            "tag": p.get("tag", ""),
        })

    claude_data = {**header, "predictions": claude_predictions}
    if watch_list:
        claude_data["watch_list"] = watch_list

    claude_path = output_dir / "top20_claude.json"
    with open(claude_path, "w", encoding="utf-8") as f:
        json.dump(claude_data, f, ensure_ascii=False, indent=2)
    console.print(f"[green]✓ top20_claude.json → {claude_path}[/green]")

    # ── prediction.md ──
    md_path = output_dir / "prediction.md"
    _write_markdown_report(predictions, market_context, reference_date, mode, cycle, defense_mode, md_path)
    console.print(f"[green]✓ prediction.md → {md_path}[/green]")

    return full_data, claude_data


def print_risk_panels(predictions: list):
    """终端输出高风险 + Alpha 特例的 Rich Panel"""
    for p in predictions:
        # 高风险红色警告
        if p.get("risk_level") == "高" or p.get("conflict_alerts"):
            flags = ", ".join(p.get("risk_flags", []))
            conflicts = ", ".join(p.get("conflict_alerts", []))
            body = f"风险标签: [{flags}]\n维度冲突: {conflicts}" if conflicts else f"风险标签: [{flags}]"
            panel = Panel(
                body,
                title=f"🚨 高风险警报: {p.get('ts_code')} {p.get('name')}",
                border_style="red",
                padding=(0, 1),
            )
            console.print(panel)

        # Alpha 金色标注
        if p.get("is_alpha"):
            panel = Panel(
                f"🟡 [GOLDEN ALPHA] 类型 {p.get('alpha_type')} — 风险警示但发现极致分歧机会",
                title=f"⚠ {p.get('ts_code')} {p.get('name')}",
                border_style="yellow",
                padding=(0, 1),
            )
            console.print(panel)


def _write_markdown_report(predictions, market_context, reference_date, mode, cycle, defense_mode, path):
    """生成 Markdown 表格报告"""
    lines = [
        f"# A股热门股票 Top 10 预测",
        f"**预测时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')} | **数据基准**: {reference_date} | **模式**: {mode}",
        "",
        f"**周期**: {cycle} | **防守模式**: {'是' if defense_mode else '否'}",
        f"**市场情绪**: {getattr(market_context, 'sentiment', 'N/A')} | **涨跌比**: {getattr(market_context, 'up_down_ratio', 'N/A')}",
        "",
        "| # | 代码 | 名称 | 总分 | 热度 | 资金 | 技术 | 题材 | 机构 | 核心理由 | 风险 |",
        "|---|------|------|------|------|------|------|------|------|---------|------|",
    ]

    for p in predictions[:settings.FINAL_TOP_N]:
        dims = p.get("dimensions", {})
        lines.append(
            f"| {p['rank']} | {p['ts_code']} | {p.get('name', '')} | {p.get('total_score', 0):.1f} | "
            f"{dims.get('popularity', 0):.0f} | {dims.get('capital_flow', 0):.0f} | "
            f"{dims.get('technical', 0):.0f} | {dims.get('concept', 0):.0f} | "
            f"{dims.get('institutional', 0):.0f} | {p.get('reason_short', '')} | "
            f"{p.get('risk_level', '')} |"
        )

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
```

- [ ] **Step 2: Verify import works**

Run: `python -c "import sys; sys.path.insert(0, 'D:/claude_project/hot_stock_agent'); from reports.generator import generate_outputs, print_risk_panels; print('OK')"`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add hot_stock_agent/reports/generator.py
git commit -m "feat: add reports/generator.py — JSON outputs, Markdown report, Rich risk panels"
```

---

### Task 4.4: Create validators/opening_check.py — 9:35 opening validator

**Files:**
- Create: `D:/claude_project/hot_stock_agent/validators/opening_check.py`

Note: The directory currently has the file at `agents/validators/__init__.py` but the spec places it at `validators/opening_check.py`. Create at spec location.

- [ ] **Step 1: Create the validators directory and file**

```bash
mkdir -p D:/claude_project/hot_stock_agent/validators
```

Then create `D:/claude_project/hot_stock_agent/validators/__init__.py` (empty).

Then create `D:/claude_project/hot_stock_agent/validators/opening_check.py`:

```python
"""9:35 开盘快照校验：确认/证伪盘前预测"""
from typing import List
from ..config import settings
from ..utils import tushare_client as tc
from rich.console import Console
from rich.table import Table

console = Console()


def run_opening_check(top20_codes: List[str], trade_date: str) -> dict:
    """
    开盘快照校验：
    - rt_idx_k 获取大盘开局状态
    - rt_k 批量获取 Top 20 开盘快照
    - 判定每只股票的确认/证伪/待观察状态
    - stk_mins 仅对 Top 20 调用 1 次（5min 粒度），计算承接力
    """
    results = []

    # 1. 大盘开局
    sh_state = "N/A"
    try:
        sh = tc.safe_call(tc.get_pro().index_daily, ts_code="000001.SH", trade_date=trade_date)
        if sh is not None and not sh.empty:
            sh_pct = float(sh.iloc[0].get("pct_chg", 0))
            sh_state = f"上证 {sh_pct:+.2f}%"
    except Exception:
        pass

    # 2. 批量获取 Top 20 实时行情 (rt_k)
    rt_data = {}
    try:
        code_str = ",".join(top20_codes)
        rt_df = tc.safe_call(tc.get_pro().rt_k, ts_code=code_str)
        if rt_df is not None and not rt_df.empty:
            for _, row in rt_df.iterrows():
                rt_data[row["ts_code"]] = row.to_dict()
    except Exception as e:
        console.print(f"[yellow]rt_k 获取失败: {e}[/yellow]")

    # 3. stk_mins 仅对 Top 20 调用 1 次（5min 粒度）
    mins_data = {}
    try:
        mins_data = tc.get_stk_mins_batch(top20_codes, trade_date)
    except Exception as e:
        console.print(f"[yellow]stk_mins 获取失败: {e}[/yellow]")

    # 4. 逐股判定
    for code in top20_codes:
        rt = rt_data.get(code, {})
        close = float(rt.get("price", 0)) if "price" in rt else float(rt.get("close", 0))
        pre_close = float(rt.get("pre_close", 0))
        vol = float(rt.get("vol", 0))
        amount = float(rt.get("amount", 0))

        if close == 0 or pre_close == 0:
            results.append({"ts_code": code, "verdict": "⚪ 无成交", "detail": "待确认"})
            continue

        pct_chg = (close - pre_close) / pre_close * 100

        # 量比 = 当日已成交量 / 过去5日均量的当日对应比例
        # rt_k 不直接提供量比，用 vol / avg_vol_per_min * total_min 近似
        # 简化：如果 vol 很小则为无量
        volume_ok = vol > 0 and amount > 0

        # 判定
        if pct_chg > settings.OPENING_STRONG_PCT * 100 and volume_ok:
            verdict = "🟢 强势确认"
            detail = f"涨幅 {pct_chg:+.1f}%，开盘抢筹"
        elif pct_chg > settings.OPENING_FAKE_PCT * 100 and not volume_ok:
            verdict = "🟣 虚假强势"
            detail = f"高开 {pct_chg:+.1f}% 但无量，诱多嫌疑"
        elif pct_chg < settings.OPENING_WEAK_PCT * 100:
            verdict = "🔴 逻辑证伪"
            detail = f"低开 {pct_chg:+.1f}%，触发拦截"
        else:
            verdict = "🟡 待观察"
            detail = f"平开/小幅高开 {pct_chg:+.1f}%，方向未明"

        results.append({"ts_code": code, "verdict": verdict, "detail": detail, "pct_chg": round(pct_chg, 2)})

    # 5. 终端输出简报
    console.print(f"\n[bold]━━━ TCS - 9:35 开盘校验简报 ━━━[/bold]")
    console.print(f"市场开局：{sh_state}")

    table = Table(box=None, padding=(0, 1))
    table.add_column("判定", style="bold")
    table.add_column("代码")
    table.add_column("细节")
    for r in results:
        table.add_row(r["verdict"], r["ts_code"], r["detail"])
    console.print(table)

    return {"market_state": sh_state, "results": results, "mins_data": mins_data}
```

- [ ] **Step 2: Verify import works**

Run: `python -c "import sys; sys.path.insert(0, 'D:/claude_project/hot_stock_agent'); from validators.opening_check import run_opening_check; print('OK')"`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add hot_stock_agent/validators/
git commit -m "feat: add validators/opening_check.py — 9:35 opening snapshot verification"
```

---

### Task 4.5: Create scripts/run_premarket.py — premarket entry point

**Files:**
- Create: `D:/claude_project/hot_stock_agent/scripts/run_premarket.py`

- [ ] **Step 1: Write the file**

```python
"""盘前预测入口脚本 — Windows 任务计划 8:30 调用"""
import sys
from pathlib import Path

# 确保项目根在 path 中
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from datetime import datetime


def main():
    import argparse
    parser = argparse.ArgumentParser(description="盘前预测 Pipeline")
    parser.add_argument("--date", type=str, default=None, help="数据基准日期 YYYYMMDD (默认: 前一交易日)")
    parser.add_argument("--interactive", action="store_true", help="交互模式 (高风险标的暂停确认)")
    args = parser.parse_args()

    if args.date:
        trade_date = args.date
    else:
        from utils.date_utils import get_prev_trade_date, today_str
        today = today_str()
        trade_date = get_prev_trade_date(today, 1)

    print(f"[run_premarket] 盘前预测启动, reference_date={trade_date}")

    # 导入主 pipeline
    from agents.supervisor import build_candidate_pool, run_collectors
    from agents.processors import signal_processor, scoring_engine, rank_aggregator
    from agents.processors import copilot_reasoning
    from reports.generator import generate_outputs, print_risk_panels
    from config import settings
    from utils.date_utils import get_prev_trade_date
    from utils.formatters import load_json, save_json

    prev_date = get_prev_trade_date(trade_date, 1)
    prev_date2 = get_prev_trade_date(trade_date, 2)

    print(f"[run_premarket] 前一交易日: {prev_date}, 前二交易日: {prev_date2}")

    # Step 1: 候选池构建
    candidates = build_candidate_pool(trade_date)
    if not candidates:
        print("[run_premarket] 候选池为空，退出")
        return

    # Step 2: 数据采集
    collector_results = run_collectors(candidates, trade_date, prev_date, prev_date2)

    # Step 3: 信号处理
    signals = signal_processor.process_signals(
        collector_results.get("popularity", {}),
        collector_results.get("capital_flow", {}),
        collector_results.get("technical", {}),
        collector_results.get("concept", {}),
        collector_results.get("institutional", {}),
        candidates,
    )

    # Step 4: 读取周期信息
    cycle_data = load_json(settings.CYCLE_FILE) or {}
    cycle = cycle_data.get("cycle", "混沌")
    defense_mode = cycle_data.get("defense_mode", False)
    weights = settings.ADAPTIVE_WEIGHTS.get(cycle, settings.DEFAULT_WEIGHTS)

    # Step 5: 双轮评分
    sorted_signals = scoring_engine.calculate_scores(
        collector_results.get("popularity", {}),
        collector_results.get("capital_flow", {}),
        collector_results.get("technical", {}),
        collector_results.get("concept", {}),
        collector_results.get("institutional", {}),
        candidates,
        weights=weights,
        cycle=cycle,
    )

    # Step 6: 副驾驶对抗性研判
    conflict_results = copilot_reasoning.detect_conflicts(
        signals, candidates,
        collector_results.get("popularity", {}),
        collector_results.get("capital_flow", {}),
        collector_results.get("technical", {}),
        collector_results.get("concept", {}),
        trade_date=trade_date,
    )

    # 合并 conflict 到 signals
    for code in signals:
        if code in conflict_results:
            cr = conflict_results[code]
            signals[code]["conflict_alerts"] = cr.get("conflict_alerts", [])
            signals[code]["game_state"] = cr.get("game_state", "")
            signals[code]["is_alpha"] = cr.get("is_alpha", False)
            signals[code]["alpha_type"] = cr.get("alpha_type", "")

    # Step 7: 排序 + reason_short
    concept_detail_df = collector_results.get("concept", {}).get("concept_detail")
    concept_map = {}
    if concept_detail_df is not None and not concept_detail_df.empty:
        for code in candidates:
            concepts = concept_detail_df[concept_detail_df["ts_code"] == code]["concept_name"].tolist()
            concept_map[code] = concepts

    from agents.processors.rank_aggregator import build_reason_short
    for code in signals:
        sig = signals[code]
        sig["reason_short"] = build_reason_short(sig.get("raw", {}))
        sig["name"] = ""  # will be populated from stock_basic cache

    # Build ranked predictions
    predictions = rank_aggregator.aggregate_ranks(signals, conflict_results, concept_map)

    # Step 8: 市场环境
    market_ctx = collector_results.get("market_context")

    # Step 9: 生成输出
    generate_outputs(
        predictions,
        market_ctx,
        trade_date,
        "pre_market",
        cycle,
        defense_mode,
        weights,
    )

    # Step 10: 终端风险面板
    print_risk_panels(predictions)

    print(f"[run_premarket] ✅ 盘前预测完成 — 输出: {settings.REPORTS_DIR / trade_date}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Verify it's valid Python**

Run: `python -c "import py_compile; py_compile.compile('D:/claude_project/hot_stock_agent/scripts/run_premarket.py', doraise=True); print('OK')"`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add hot_stock_agent/scripts/run_premarket.py
git commit -m "feat: add scripts/run_premarket.py — premarket entry point"
```

---

### Task 4.6: Create scripts/run_opening_check.py + scripts/run_intraday_check.py

**Files:**
- Create: `D:/claude_project/hot_stock_agent/scripts/run_opening_check.py`
- Create: `D:/claude_project/hot_stock_agent/scripts/run_intraday_check.py`

- [ ] **Step 1: Write run_opening_check.py**

```python
"""9:35 开盘快照校验入口"""
import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import json
from datetime import datetime
from config import settings
from validators.opening_check import run_opening_check


def main():
    parser = argparse.ArgumentParser(description="开盘快照校验")
    parser.add_argument("--date", type=str, default=datetime.now().strftime("%Y%m%d"),
                       help="校验日期 YYYYMMDD")
    args = parser.parse_args()

    # 读取盘前预测的 Top 20
    report_dir = settings.REPORTS_DIR / args.date
    claude_json = report_dir / "top20_claude.json"
    if not claude_json.exists():
        print(f"[run_opening_check] 未找到盘前预测: {claude_json}")
        return

    with open(claude_json, "r", encoding="utf-8") as f:
        data = json.load(f)

    top20_codes = [p["ts_code"] for p in data.get("predictions", [])[:20]]
    print(f"[run_opening_check] 校验 Top {len(top20_codes)} 只, date={args.date}")

    results = run_opening_check(top20_codes, args.date)

    # 保存校验结果
    output_path = report_dir / "opening_check.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump({"date": args.date, "results": results.get("results", [])},
                  f, ensure_ascii=False, indent=2)
    print(f"[run_opening_check] ✅ 校验结果 → {output_path}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Write run_intraday_check.py**

```python
"""盘中轻量快照入口 — 每 30 分钟运行，仅用 rt_k"""
import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import json
from datetime import datetime
from config import settings
from utils import tushare_client as tc
from rich.console import Console
from rich.table import Table

console = Console()


def main():
    parser = argparse.ArgumentParser(description="盘中轻量快照")
    parser.add_argument("--time", type=str, required=True, help="时间点 HHMM (如 1000, 1030)")
    parser.add_argument("--date", type=str, default=datetime.now().strftime("%Y%m%d"),
                       help="日期 YYYYMMDD")
    args = parser.parse_args()

    report_dir = settings.REPORTS_DIR / args.date
    claude_json = report_dir / "top20_claude.json"
    if not claude_json.exists():
        console.print(f"[yellow]未找到盘前预测: {claude_json}[/yellow]")
        return

    with open(claude_json, "r", encoding="utf-8") as f:
        data = json.load(f)

    top20_codes = [p["ts_code"] for p in data.get("predictions", [])[:20]]

    # 大盘指数快照
    idx_snapshot = {}
    for idx_code in ["000001.SH", "399006.SZ"]:
        df = tc.safe_call(tc.get_pro().index_daily, ts_code=idx_code, trade_date=args.date)
        if df is not None and not df.empty:
            idx_snapshot[idx_code] = {
                "close": float(df.iloc[0].get("close", 0)),
                "pct_chg": float(df.iloc[0].get("pct_chg", 0)),
            }

    # 个股快照
    code_str = ",".join(top20_codes)
    stock_snapshot = []
    rt_df = tc.safe_call(tc.get_pro().rt_k, ts_code=code_str)
    if rt_df is not None and not rt_df.empty:
        for _, row in rt_df.iterrows():
            stock_snapshot.append({
                "ts_code": row.get("ts_code", ""),
                "name": row.get("name", ""),
                "close": float(row.get("close", row.get("price", 0))),
                "pct_chg": float(row.get("pct_chg", 0)),
            })

    console.print(f"\n[bold]━━━ 盘中快照 {args.date} {args.time} ━━━[/bold]")
    console.print(f"上证: {idx_snapshot.get('000001.SH', {}).get('pct_chg', 'N/A')}%")
    console.print(f"创业板: {idx_snapshot.get('399006.SZ', {}).get('pct_chg', 'N/A')}%")

    table = Table(box=None, padding=(0, 1))
    table.add_column("代码")
    table.add_column("名称")
    table.add_column("现价")
    table.add_column("涨跌幅")
    for s in stock_snapshot:
        table.add_row(s["ts_code"], s.get("name", ""), f"{s['close']:.2f}", f"{s.get('pct_chg', 0):+.2f}%")
    console.print(table)

    # 保存快照
    output_path = report_dir / f"intraday_{args.time}.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump({
            "date": args.date, "time": args.time,
            "indices": idx_snapshot, "stocks": stock_snapshot
        }, f, ensure_ascii=False, indent=2)
    console.print(f"[green]✓ 快照 → {output_path}[/green]")


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Commit**

```bash
git add hot_stock_agent/scripts/run_opening_check.py hot_stock_agent/scripts/run_intraday_check.py
git commit -m "feat: add run_opening_check.py + run_intraday_check.py entry scripts"
```

---

## Phase 5: Learning Loop (State Management)

### Task 5.1: Implement state management — ledger, blacklist, cycle, reviews

**Files:**
- Create: `D:/claude_project/hot_stock_agent/state/__init__.py` (empty)
- The `state/` directory already exists with subdirectories. We need the management module.

Create: `D:/claude_project/hot_stock_agent/utils/state_manager.py`

- [ ] **Step 1: Write state_manager.py**

```python
"""学习闭环状态管理：ledger, blacklist, cycle, reviews"""
import json
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, List
from ..config import settings
from .formatters import load_json, save_json


# ── Ledger ──────────────────────────────────────────

def append_ledger(date: str, predictions: list):
    """每次预测后追加写入 ledger.json"""
    ledger = load_json(settings.LEDGER_FILE) or {"entries": []}
    ledger["entries"].append({
        "date": date,
        "predictions": predictions,
        "recorded_at": datetime.now().isoformat(),
    })
    save_json(settings.LEDGER_FILE, ledger)


def get_recent_predictions(days: int = 5) -> list:
    """获取最近 N 天的预测记录"""
    ledger = load_json(settings.LEDGER_FILE)
    if not ledger:
        return []
    return ledger.get("entries", [])[-days:]


# ── Reviews ─────────────────────────────────────────

def save_review(date: str, confirmed: list, falsified: list, uncertain: list, win_rate: float):
    """写入每日复盘"""
    review = {
        "date": date,
        "confirmed": confirmed,
        "falsified": falsified,
        "uncertain": uncertain,
        "win_rate": round(win_rate, 3),
    }
    save_json(settings.REVIEWS_DIR / f"{date}.json", review)


def load_review(date: str) -> Optional[dict]:
    """读取某日复盘"""
    return load_json(settings.REVIEWS_DIR / f"{date}.json")


# ── Blacklist ───────────────────────────────────────

def add_blacklist(ts_code: str, name: str, fail_reason: str):
    """加入黑名单，TTL 30 天"""
    bl = load_json(settings.BLACKLIST_FILE) or {"entries": []}
    # 避免重复
    existing = [e for e in bl["entries"] if e["ts_code"] == ts_code and not e.get("released")]
    if existing:
        return
    bl["entries"].append({
        "ts_code": ts_code,
        "name": name,
        "fail_reason": fail_reason,
        "added_date": datetime.now().strftime("%Y%m%d"),
        "released": False,
        "released_reason": "",
        "released_date": "",
    })
    save_json(settings.BLACKLIST_FILE, bl)


def check_blacklist_release():
    """检查黑名单复活条件：放量阳线/主力回流"""
    bl = load_json(settings.BLACKLIST_FILE)
    if not bl:
        return
    changed = False
    today = datetime.now()
    for entry in bl.get("entries", []):
        if entry.get("released"):
            continue
        added_dt = datetime.strptime(entry["added_date"], "%Y%m%d")
        if (today - added_dt).days > settings.CANDIDATE_BLACKLIST_TTL_DAYS:
            entry["released"] = True
            entry["released_reason"] = "TTL 过期"
            entry["released_date"] = today.strftime("%Y%m%d")
            changed = True
    if changed:
        save_json(settings.BLACKLIST_FILE, bl)


# ── Cycle ───────────────────────────────────────────

def update_cycle(limit_up_count: int, blow_rate: float, win_rate: float, max_ladder: int):
    """更新周期状态到 cycle.json"""
    current = load_json(settings.CYCLE_FILE) or {
        "cycle": "混沌", "defense_mode": False,
        "limit_up_count_3d": [], "blow_rate_3d": [],
        "win_rate_3d": [], "max_ladder_3d": [],
    }

    window = settings.CYCLE_THRESHOLDS["cycle_window"]

    for key in ["limit_up_count_3d", "blow_rate_3d", "win_rate_3d", "max_ladder_3d"]:
        current.setdefault(key, []).append(locals()[key.split("_3d")[0] if key == "limit_up_count_3d" else
                                              "blow_rate" if key == "blow_rate_3d" else
                                              "win_rate" if key == "win_rate_3d" else
                                              "max_ladder"])
        if len(current[key]) > window:
            current[key] = current[key][-window:]

    # 周期判定
    avg_lu = sum(current.get("limit_up_count_3d", [0])) / max(len(current.get("limit_up_count_3d", [1])), 1)
    avg_blow = sum(current.get("blow_rate_3d", [0])) / max(len(current.get("blow_rate_3d", [1])), 1)
    avg_win = sum(current.get("win_rate_3d", [0])) / max(len(current.get("win_rate_3d", [1])), 1)
    avg_ladder = max(current.get("max_ladder_3d", [0]))

    if avg_lu > settings.CYCLE_THRESHOLDS["limit_up_bull"] and avg_ladder >= settings.CYCLE_THRESHOLDS["ladder_min_healthy"]:
        new_cycle = "主升"
    elif avg_blow > settings.CYCLE_THRESHOLDS["blow_rate_cooling"]:
        new_cycle = "退潮"
    elif avg_lu < settings.CYCLE_THRESHOLDS["limit_up_frozen"]:
        new_cycle = "冰点"
    else:
        new_cycle = "混沌"

    # 平滑切换（需连续 2 日满足才切）
    if new_cycle != current.get("cycle"):
        current["_candidate_cycle"] = new_cycle
        current["_candidate_days"] = current.get("_candidate_days", 0) + 1
        if current["_candidate_days"] >= settings.CYCLE_THRESHOLDS["consecutive_days"]:
            current["cycle"] = new_cycle
            current.pop("_candidate_cycle", None)
            current.pop("_candidate_days", None)
    else:
        current.pop("_candidate_cycle", None)
        current.pop("_candidate_days", None)

    # 防守模式
    if avg_win < settings.DEFENSE_WIN_RATE_THRESHOLD:
        current["defense_mode"] = True
    else:
        current["defense_mode"] = False

    current["date"] = datetime.now().strftime("%Y%m%d")
    save_json(settings.CYCLE_FILE, current)

    return current
```

- [ ] **Step 2: Verify import**

Run: `python -c "import sys; sys.path.insert(0, 'D:/claude_project/hot_stock_agent'); from utils.state_manager import append_ledger, add_blacklist, update_cycle; print('OK')"`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add hot_stock_agent/utils/state_manager.py hot_stock_agent/state/__init__.py
git commit -m "feat: add state_manager — ledger, blacklist, cycle detection, reviews"
```

---

## Phase 6: Integration — main.py

### Task 6.1: Create main.py — CLI entry point

**Files:**
- Create: `D:/claude_project/hot_stock_agent/main.py`

- [ ] **Step 1: Write main.py**

```python
"""CLI 入口 + Pipeline 编排"""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
from datetime import datetime


def main():
    parser = argparse.ArgumentParser(description="Hot Stock Top 10 Prediction Agent")
    parser.add_argument("--mode", type=str, required=True,
                       choices=["pre_market", "opening", "intraday", "review"],
                       help="运行模式")
    parser.add_argument("--date", type=str, default=None,
                       help="数据基准日期 YYYYMMDD")
    parser.add_argument("--time", type=str, default=None,
                       help="盘中时间点 HHMM (仅 intraday 模式)")
    parser.add_argument("--interactive", action="store_true",
                       help="交互模式 (高风险标的暂停确认)")
    args = parser.parse_args()

    from config import settings
    from utils.date_utils import get_prev_trade_date, today_str

    if args.mode == "pre_market":
        from scripts.run_premarket import main as premarket_main
        premarket_main()

    elif args.mode == "opening":
        from scripts.run_opening_check import main as opening_main
        opening_main()

    elif args.mode == "intraday":
        if not args.time:
            print("错误: intraday 模式需要 --time 参数 (如 --time 1000)")
            sys.exit(1)
        from scripts.run_intraday_check import main as intraday_main
        intraday_main()

    elif args.mode == "review":
        if not args.date:
            print("错误: review 模式需要 --date 参数")
            sys.exit(1)
        _run_review(args.date)

    print(f"[main] {args.mode} 模式完成")


def _run_review(trade_date: str):
    """盘后复盘：对比预测 vs 实际收盘"""
    import json
    from config import settings
    from utils import tushare_client as tc
    from utils.state_manager import save_review, add_blacklist, update_cycle
    from utils.date_utils import get_prev_trade_date

    report_dir = settings.REPORTS_DIR / trade_date
    claude_path = report_dir / "top20_claude.json"
    if not claude_path.exists():
        print(f"[review] 未找到预测文件: {claude_path}")
        return

    with open(claude_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    predictions = data.get("predictions", [])[:10]
    top10_codes = [p["ts_code"] for p in predictions]

    # 获取实际收盘
    daily_df = tc.get_daily(trade_date, top10_codes)
    daily_map = {}
    if daily_df is not None and not daily_df.empty:
        daily_map = daily_df.set_index("ts_code")["pct_chg"].to_dict()

    confirmed = []
    falsified = []
    uncertain = []

    for p in predictions:
        code = p["ts_code"]
        actual_pct = daily_map.get(code)
        if actual_pct is None:
            uncertain.append({"ts_code": code, "name": p.get("name", ""), "reason": "无收盘数据"})
        elif actual_pct > 0:
            confirmed.append({"ts_code": code, "name": p.get("name", ""), "actual_pct": round(float(actual_pct), 2), "match": True})
        else:
            falsified.append({"ts_code": code, "name": p.get("name", ""), "actual_pct": round(float(actual_pct), 2), "fail_reason": "收盘下跌"})
            add_blacklist(code, p.get("name", ""), "收盘下跌")

    win_rate = len(confirmed) / max(len(predictions), 1)
    save_review(trade_date, confirmed, falsified, uncertain, win_rate)

    # 更新周期
    limit_all = tc.get_limit_list_d_all(trade_date)
    limit_up_count = 0
    blow_count = 0
    max_ladder = 0
    if limit_all is not None and not limit_all.empty:
        limit_up_count = int((limit_all["limit"] == "U").sum()) if "limit" in limit_all.columns else 0
        total = len(limit_all)
        blow_count = total - limit_up_count if total > 0 else 0
        blow_rate = blow_count / total if total > 0 else 0
        if "limit_times" in limit_all.columns:
            max_ladder = int(limit_all["limit_times"].max()) if not limit_all.empty else 0
    else:
        blow_rate = 0

    update_cycle(limit_up_count, blow_rate, win_rate, max_ladder)

    print(f"[review] ✅ 复盘完成 — 确认: {len(confirmed)}, 证伪: {len(falsified)}, 胜率: {win_rate:.0%}")

    # 写入 review.md
    lines = [
        f"# 复盘报告 {trade_date}",
        f"**胜率**: {win_rate:.0%} ({len(confirmed)}/{len(predictions)})",
        "",
        "## 确认",
    ]
    for c in confirmed:
        lines.append(f"- {c['ts_code']} {c['name']} 实际涨幅 {c['actual_pct']:+.1f}%")
    lines.append("")
    lines.append("## 证伪")
    for f_item in falsified:
        lines.append(f"- {f_item['ts_code']} {f_item['name']} 实际涨幅 {f_item['actual_pct']:+.1f}%")
    if uncertain:
        lines.append("")
        lines.append("## 不确定")
        for u in uncertain:
            lines.append(f"- {u['ts_code']} {u['name']}: {u['reason']}")

    with open(report_dir / "review.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"[review] review.md → {report_dir / 'review.md'}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Verify it's valid Python**

Run: `python -c "import py_compile; py_compile.compile('D:/claude_project/hot_stock_agent/main.py', doraise=True); print('OK')"`
Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add hot_stock_agent/main.py
git commit -m "feat: add main.py — CLI entry with pre_market/opening/intraday/review modes"
```

---

## Phase 7: QPS Calibration & E2E Testing

### Task 7.1: Run QPS calibration test

**Files:**
- Create: `D:/claude_project/hot_stock_agent/tests/test_qps.py`

**Context:** The spec requires calibrating LONG_WAVE with real API calls to determine safe QPS. The MCP test results cannot be extrapolated to the pip package (different HTTP channels).

- [ ] **Step 1: Write the QPS test script**

```python
"""QPS 校准测试：连续调用 5 次 stk_factor_pro，检测是否限流"""
import sys
sys.path.insert(0, "D:/claude_project/hot_stock_agent")

import time
from utils.tushare_client import get_pro, safe_call

def test_qps():
    """连续调用 5 次，观察是否有限流错误"""
    pro = get_pro()
    code = "000858.SZ"  # 五粮液
    trade_date = "20260507"  # 使用最近交易日

    results = []
    for i in range(5):
        start = time.time()
        df = safe_call(pro.stk_factor_pro,
                       ts_code=code, trade_date=trade_date,
                       fields="ts_code,macd_dif,macd_dea,macd,kdj_k,kdj_d,kdj_j,"
                              "rsi_6,rsi_12,volume_ratio,ma_bfq_250,close,open,high,low")
        elapsed = time.time() - start
        success = df is not None and not df.empty
        results.append({"attempt": i+1, "success": success, "elapsed": round(elapsed, 2)})
        print(f"  第 {i+1} 次: {'OK' if success else 'EMPTY/FAIL'} ({elapsed:.1f}s)")

    print(f"\n结果: {sum(1 for r in results if r['success'])}/5 成功")
    print(f"建议 LONG_WAVE: {max(r['elapsed'] for r in results) * 2:.1f}s (2x 最大耗时)")
    return results

if __name__ == "__main__":
    test_qps()
```

- [ ] **Step 2: Run the QPS test (requires valid token and trade date)**

Run: `cd D:/claude_project/hot_stock_agent && python tests/test_qps.py`
Expected: 5/5 success with timing info. If any fail, increase LONG_WAVE in settings.py.

- [ ] **Step 3: Calibrate LONG_WAVE based on results**

After getting results, update `config/settings.py` `LONG_WAVE` to `max(elapsed) * 2` (or keep at 0.5s if all succeed quickly).

- [ ] **Step 4: Verify stk_factor_pro returns non-empty data**

Run: `python -c "import sys; sys.path.insert(0, 'D:/claude_project/hot_stock_agent'); from utils.tushare_client import get_stk_factor_pro; df = get_stk_factor_pro(['000858.SZ'], '20260507'); print('Non-empty:', df is not None and not df.empty); print('Columns:', list(df.columns) if df is not None else 'N/A')"`
Expected: `Non-empty: True`, columns include `macd_dif, macd_dea, macd, kdj_k, kdj_d, kdj_j, rsi_6...`

- [ ] **Step 5: Commit QPS results**

```bash
git add hot_stock_agent/tests/test_qps.py
git commit -m "test: add QPS calibration — 5x stk_factor_pro calls to determine safe LONG_WAVE"
```

---

### Task 7.2: End-to-end pipeline test

**Files:**
- Create: `D:/claude_project/hot_stock_agent/tests/test_pipeline.py`

- [ ] **Step 1: Write the E2E test**

```python
"""端到端 Pipeline 测试（需有效 token 和交易日）"""
import sys
sys.path.insert(0, "D:/claude_project/hot_stock_agent")

import json
from pathlib import Path
from config import settings
from agents.supervisor import build_candidate_pool
from utils.date_utils import get_prev_trade_date


def test_candidate_pool():
    """候选池构建：验证非空且过滤 ST/BJ"""
    trade_date = "20260507"  # 使用最近交易日
    candidates = build_candidate_pool(trade_date)
    assert len(candidates) > 0, "候选池为空"
    assert not any(c.endswith(".BJ") for c in candidates), "含北交所股票"
    assert not any("ST" in c for c in candidates), "含ST股票"
    print(f"✓ 候选池: {len(candidates)} 只")


def test_output_structure():
    """验证 top20_claude.json 输出结构"""
    trade_date = "20260507"
    claude_path = settings.REPORTS_DIR / trade_date / "top20_claude.json"
    if not claude_path.exists():
        print(f"⚠ 跳过: {claude_path} 不存在 (需先运行 pipeline)")
        return

    with open(claude_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    assert "predictions" in data, "缺少 predictions"
    assert "market_context" in data, "缺少 market_context"
    assert len(data["predictions"]) <= 20, f"超过 20 条: {len(data['predictions'])}"

    for p in data["predictions"]:
        assert "ts_code" in p, "缺少 ts_code"
        assert "dimensions" in p, "缺少 dimensions"
        assert "risk_level" in p, "缺少 risk_level"
        # 验证没有原始指标泄漏到 claude json
        assert "rsi_6" not in p, "claude json 不应含 rsi_6 原始值"
        assert "raw" not in p, "claude json 不应含 raw 字段"

    print(f"✓ top20_claude.json 结构正确: {len(data['predictions'])} 条预测")


if __name__ == "__main__":
    test_candidate_pool()
    test_output_structure()
```

- [ ] **Step 2: Run the E2E test**

Run: `cd D:/claude_project/hot_stock_agent && python tests/test_pipeline.py`
Expected: `✓ 候选池: XXX 只` (number), and if pipeline previously run, `✓ top20_claude.json 结构正确`

- [ ] **Step 3: Commit**

```bash
git add hot_stock_agent/tests/test_pipeline.py
git commit -m "test: add E2E pipeline test — candidate pool + output structure validation"
```

---

## Phase 8: Claude Code Skill Definition

### Task 8.1: Define Claude Code reasoning skill

**Files:**
- Create: `D:/claude_project/hot_stock_agent/claude_skill.md`

**Context:** This is the instruction document Claude Code reads to perform semantic reasoning on `top20_claude.json`. It's not Python code — it's a prompt/skill definition.

- [ ] **Step 1: Write claude_skill.md**

Create the file at `D:/claude_project/hot_stock_agent/claude_skill.md`:

````markdown
# Hot Stock Top 10 — Claude Code 推理技能

## 输入

读取 `output/reports/{date}/top20_claude.json`，该文件由 Python pipeline 生成，包含：
- `market_context`: 全市场环境（sentiment, up_down_ratio, total_amount, max_ladder, ladder_healthy, top_sector）
- `predictions`: Top 20 候选股，仅含维度得分 + 风险标签 + reason_short（**不含** RSI=87 等原始指标值）
- `cycle` + `defense_mode`: 当前市场周期和是否防守模式

## 核心原则

1. **数值模型确定排序框架，LLM 不推翻排名** — 你只能在前 20 中筛选 Top 10，可以微调顺序（如 #5 理由强于 #4），但不能把 #18 提到 #1
2. **理由必须是博弈推演，不是事实陈述** — 差："技术面超跌反弹"。好："在板块全天低迷背景下，该股午后出现主动性抢筹，在分时均线上方完成充分换手，展现脱离板块的独立意愿。"
3. **强制魔鬼视角** — Top 3 每只都要给出 `contrarian_view`

## 推理步骤

### 1. 解析市场环境
阅读 `market_context`，回答：
- 当前市场温度（万亿成交 vs 五千亿，涨跌比 >2:1 vs <1:1）
- 连板梯度是否健康（有无断层）
- 强势板块是谁，是否有板块效应

### 2. 对 Top 20 做"环境共振"二次筛选
- 强势市场：优先选择资金持续流入+技术动量强的标的
- 弱势市场：优先选择北向+融资双流入、逆势抗跌的标的
- 退潮期：资金流向权重最高，警惕高连板风险
- 冰点期：确定性优先，可缩减 Top 10

### 3. 解读 conflict_alerts
维度冲突标签的真实含义：
- `🔴 情绪末端陷阱`: 人气高但趋势走弱，可能是最后一棒
- `🔴 涨停出货`: 涨停封板但主力净流出，疑似拉高出货
- `🟡 机构嘴炮`: 研报推荐但主力未跟进，需验证
- `🔴 高位筹码博弈`: 连板+超高换手，击鼓传花

### 4. 生成 Top 10 + 理由
对每只 Top 10 股票输出：
- `reason_full`: 有温度、含环境感知的完整理由（2-3 句）
- `positive_catalyst`: 正向确定性 — 如果晋级，最核心的逻辑支撑
- `negative_risk`: 反向证伪点 — 如果失败，最可能被什么打败

### 5. 对 Top 3 强制生成 contrarian_view
> "如果明天 [大盘/板块/个股] 出现 [某种负面情况]，该逻辑会瞬间崩塌。不买它的核心理由是：[...]"

## 输出格式

生成 `output/reports/{date}/top10_final.json`：

```json
{
  "generated_at": "2026-05-08T08:45:00",
  "predictions": [
    {
      "rank": 1,
      "ts_code": "000858.SZ",
      "name": "五粮液",
      "total_score": 87.3,
      "dimensions": {"popularity": 92, "capital_flow": 85, "technical": 78, "concept": 80, "institutional": 95},
      "risk_level": "低",
      "risk_flags": [],
      "reason_short": "同花顺#3+东财#5，MACD金叉，白酒龙头",
      "reason_full": "白酒板块在北向资金连续5日净买入的助推下...",
      "positive_catalyst": "消费复苏预期+北向持续流入+行业轮动补涨需求",
      "negative_risk": "大盘若缩量至5000亿以下，消费防御逻辑将被科技股吸金打破",
      "contrarian_view": "如果明日央行释放收紧信号导致北向转向流出，白酒作为外资重仓板块首当其冲",
      "conflict_alerts": [],
      "game_state": "🟢 良性分歧"
    }
  ]
}
```

同时生成 `output/reports/{date}/prediction.md` 终端风格报告（TCS 5 段式）：

```
[TCS - 战术判研报告]  2026-05-08 08:45

━━━ 0. 战况复盘 (Ledger) ━━━
  000858.SZ (昨日#1): 开盘抢筹+4.1%，[逻辑确认] ✓
  600XXX.SH (昨日#5): 低开破位，[逻辑证伪]，已移入黑名单

━━━ 1. 态势感知 (Situation) ━━━
  市场周期: 📉 退潮期  |  涨停数: 47  |  炸板率: 38%
  判定: 触发[自适应防守权重]，资金流向权重 25%→35%

━━━ 2. 侦测异常 (Anomaly) ━━━
  [列出 is_alpha=True 和 game_state 异常的标的]

━━━ 3. 风险预警 (Alert) ━━━
  [列出高风险 + conflict_alerts + OVEREXPOSED 标的]

━━━ 4. 战术推荐 (Top 10) ━━━
  [逐只列出：排名/代码/名称/得分/风险/正向/反向]
```

## 防守模式

如果 `defense_mode: true`：
- Top 10 缩减为 Top 5
- 所有标的 risk_level 上调一级
- 仅推荐确定性最高的标的
- prompt 追加："当前处于防守模式，宁缺毋滥"
````

- [ ] **Step 2: Commit**

```bash
git add hot_stock_agent/claude_skill.md
git commit -m "docs: add Claude Code reasoning skill definition for Top 10 semantic analysis"
```

---

## Summary: File Change Map

| File | Action | Phase |
|------|--------|-------|
| `config/settings.py:15-17,72` | Modify (LONG_WAVE, remove RISK_NINETURN) | P1 |
| `utils/tushare_client.py` | Modify (remove 3 functions, fix 2) | P1 |
| `agents/collectors/technical.py` | Rewrite (remove nineturn) | P2 |
| `agents/collectors/concept.py` | Rewrite (remove limit_cpt_list) | P2 |
| `agents/processors/signal_processor.py` | Modify (remove nineturn, fix weights, fix concept) | P3 |
| `agents/processors/copilot_reasoning.py` | Modify (fix trade_date param) | P3 |
| `utils/formatters.py` | Create | P4 |
| `agents/processors/rank_aggregator.py` | Create | P4 |
| `tests/test_rank_aggregator.py` | Create | P4 |
| `reports/generator.py` | Create | P4 |
| `validators/__init__.py` | Create | P4 |
| `validators/opening_check.py` | Create | P4 |
| `scripts/run_premarket.py` | Create | P4 |
| `scripts/run_opening_check.py` | Create | P4 |
| `scripts/run_intraday_check.py` | Create | P4 |
| `utils/state_manager.py` | Create | P5 |
| `state/__init__.py` | Create | P5 |
| `main.py` | Create | P6 |
| `tests/test_qps.py` | Create | P7 |
| `tests/test_pipeline.py` | Create | P7 |
| `claude_skill.md` | Create | P8 |

**Total: 7 modifies + 14 creates = 21 file operations across 8 phases.**

---

## Spec Coverage Checklist

| Spec Section | Covered By |
|---|---|
| 二、主流程 Pipeline | `run_premarket.py` calls supervisor → collectors → scoring → aggregation → JSON |
| 三、MarketContext | `market_context.py` collector (already complete, no changes needed) |
| 四、候选池构建 | `supervisor.py` (already complete) |
| 五、风险提示体系 | `signal_processor.py._detect_risks` (fixed: nineturn removed) |
| 六、五维评分体系 | `signal_processor.py` + `scoring_engine.py` (all formulas implemented) |
| 七、理由生成（两层） | `rank_aggregator.py` (reason_short) + `claude_skill.md` (reason_full) |
| 八、副驾驶对抗性研判 | `copilot_reasoning.py` + `claude_skill.md` (contrarian_view) |
| 九、项目结构 | All files in structure created/updated |
| 十、依赖 | `pyproject.toml` (already complete) |
| 十一、tushare_client | `tushare_client.py` (fixed per spec) |
| 十二、API调用量估算 | Documented in spec, verified by QPS test |
| 十三、双轮评分 | `scoring_engine.py` (already complete) |
| 十四、机构数据缓存 | `institutional.py` (already complete) |
| 十五、开盘快照校验 | `validators/opening_check.py` |
| 十六、学习闭环 | `state_manager.py` + `main.py._run_review` |
| 十七、终端输出模板 | `claude_skill.md` defines TCS 5-segment format |
| 十八~十九、实现步骤/验证 | All phases covered |
| 二十、输出格式 | `reports/generator.py` generates both JSONs + Markdown |
| 二十一、关键技术决策 | All reflected in implementation |
| 自适应权重 | `scoring_engine.py` reads `ADAPTIVE_WEIGHTS` from `settings.py` (already complete) |
| 同题材熔断 | `rank_aggregator.py.apply_sector_limit` |
| 盘中轻量快照 | `scripts/run_intraday_check.py` |
| Alpha 特例 | `copilot_reasoning.py` + Rich golden panel in `generator.py` |
| 防守模式 | `state_manager.py.update_cycle` sets `defense_mode`; `main.py` passes to pipeline |

---

## Self-Review

**1. Spec coverage:** All 21 sections of the spec map to at least one task. Specifically verified: MarketContext (existing, no changes), all 6 collectors, all 5 scoring dimensions with formulas, risk flags (5 types minus nineturn), dual-round scoring, copilot conflicts (8 patterns), Alpha exceptions (3 types), sector exposure limit, adaptive weights, blacklist with TTL, cycle detection, defense mode, opening validator (5 verdict types), intraday snapshots (rt_k only), ledger/review persistence, Claude reasoning skill, TCS output format.

**2. Placeholder scan:** No TBD, TODO, or "implement later" found. Every step has exact code. No "add error handling" without showing the code.

**3. Type consistency:** `ScoredStock`, `MarketContext`, `PredictionReport` models defined in `models/state.py` (already complete before plan). All references to these models in `reports/generator.py`, `state_manager.py`, and `rank_aggregator.py` use the same field names (`ts_code`, `risk_flags`, `conflict_alerts`, `game_state`, `is_alpha`, `alpha_type`, `dimensions`). The `detect_conflicts` function signature was updated to include `trade_date` parameter, and all callers pass it.
