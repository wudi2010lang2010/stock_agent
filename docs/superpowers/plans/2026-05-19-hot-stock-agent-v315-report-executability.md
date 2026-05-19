# Hot Stock Agent V3.15 Report Executability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让 V3.15 报告从模型推荐结果降级成用户可执行观察清单，加入盘中补跑语义、市场许可降级、个人账户可交易性和换手风险细分。

**Architecture:** 不改候选池、不改评分权重、不改原始排名。新增报告执行适配层，在 `generate_outputs()` 内为 `top20_report_input.json` 和 `prediction.md` 生成执行态字段；`top20_full.json` 保留原始排序和原始预测字段。个人过滤和换手风险细分各自独立成小模块，便于测试和后续迁移配置。

**Tech Stack:** Python、Pydantic 模型现状、pytest、现有报告生成器、现有风险标签流程。

---

## 文件范围

- 新增：`hot_stock_agent/reports/executability.py`
- 新增：`hot_stock_agent/trading/personal_filter.py`
- 新增：`hot_stock_agent/trading/turnover_risk.py`
- 修改：`hot_stock_agent/reports/generator.py`
- 修改：`hot_stock_agent/reports/quality_report.py`
- 修改：`hot_stock_agent/agents/processors/signal_processor.py`
- 新增测试：`hot_stock_agent/tests/test_v315_report_executability.py`
- 新增测试：`hot_stock_agent/tests/test_v315_personal_filter.py`
- 新增测试：`hot_stock_agent/tests/test_v315_turnover_risk.py`
- 可能修改测试：`hot_stock_agent/tests/test_v3_outputs.py`

## 成功标准

- `09:29` 的 `pre_market` 不标记为盘中补跑。
- `09:30` 及以后 `pre_market` 标记为盘中补跑。
- `market_permission != "可进攻"` 时，Top3 标题为 `Top3 优先观察候选`。
- Top3 任一 `funnel_checks.market_allowed == "不通过"` 时，Top3 标题为 `Top3 优先观察候选`。
- 降级后报告中 Top3 策略买入时机为 `等待盘中确认，不追高`。
- 每只报告候选都有 `personal_filter`。
- `personal_filter` 不删除候选、不改 rank、不改评分、不改变 `top20_full.json` 原始排序。
- `688xxx.SH`、`.BJ`、新三板、高价股和不足一手都能给出明确原因。
- `risk_flags` 中高换手标签能细分为 `健康高换手`、`高位爆量分歧`、`放量滞涨`、`冲高回落`，兜底才是 `换手异常`。
- `data_quality_report.md/json` 风险摘要能展示细分换手标签统计。

---

## Task 1：报告运行阶段 run_phase

**Files:**
- Create: `hot_stock_agent/reports/executability.py`
- Test: `hot_stock_agent/tests/test_v315_report_executability.py`

- [x] **Step 1: 写红灯测试，覆盖 09:29/09:30 边界**

在 `hot_stock_agent/tests/test_v315_report_executability.py` 新增：

```python
from datetime import datetime

from hot_stock_agent.reports.executability import build_run_phase


def test_premarket_0929_is_not_late_premarket():
    result = build_run_phase("pre_market", datetime(2026, 5, 19, 9, 29))

    assert result["run_phase"] == "盘前"
    assert result["is_late_premarket"] is False
    assert result["late_warning"] == ""


def test_premarket_0930_is_late_premarket():
    result = build_run_phase("pre_market", datetime(2026, 5, 19, 9, 30))

    assert result["run_phase"] == "盘中补跑"
    assert result["is_late_premarket"] is True
    assert result["late_warning"] == "当前已过开盘时间，本报告只能作为盘中补充观察，不可按盘前计划直接执行。"
```

- [x] **Step 2: 运行红灯测试**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v315_report_executability.py::test_premarket_0929_is_not_late_premarket hot_stock_agent/tests/test_v315_report_executability.py::test_premarket_0930_is_late_premarket -q
```

预期：失败，`hot_stock_agent.reports.executability` 尚不存在。

- [x] **Step 3: 实现 `build_run_phase()`**

创建 `hot_stock_agent/reports/executability.py`：

```python
"""Report executability adapter: output-only trading practicality fields."""
from __future__ import annotations

from datetime import datetime, time
from copy import deepcopy


LATE_PREMARKET_WARNING = "当前已过开盘时间，本报告只能作为盘中补充观察，不可按盘前计划直接执行。"
DOWNGRADED_BUY_TIMING = "等待盘中确认，不追高"


def build_run_phase(mode: str, generated_dt: datetime | None = None) -> dict:
    generated_dt = generated_dt or datetime.now()
    if mode == "pre_market" and generated_dt.time() >= time(9, 30):
        return {
            "run_phase": "盘中补跑",
            "is_late_premarket": True,
            "late_warning": LATE_PREMARKET_WARNING,
        }
    if mode == "pre_market":
        return {"run_phase": "盘前", "is_late_premarket": False, "late_warning": ""}
    return {"run_phase": mode, "is_late_premarket": False, "late_warning": ""}
```

- [x] **Step 4: 运行测试确认通过**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v315_report_executability.py::test_premarket_0929_is_not_late_premarket hot_stock_agent/tests/test_v315_report_executability.py::test_premarket_0930_is_late_premarket -q
```

预期：`2 passed`。

---

## Task 2：个人交易过滤 personal_filter

**Files:**
- Create: `hot_stock_agent/trading/personal_filter.py`
- Test: `hot_stock_agent/tests/test_v315_personal_filter.py`

- [x] **Step 1: 写红灯测试**

创建 `hot_stock_agent/tests/test_v315_personal_filter.py`：

```python
from hot_stock_agent.trading.personal_filter import apply_personal_filter


def test_star_market_is_not_tradable_for_current_profile():
    result = apply_personal_filter({"ts_code": "688001.SH", "name": "测试科创", "close": 20.0})

    assert result["tradable"] is False
    assert "科创板权限/风险不适合当前账户" in result["block_reasons"]


def test_high_price_marks_small_capital_warning():
    result = apply_personal_filter({"ts_code": "000001.SZ", "name": "高价股", "close": 147.0})

    assert result["tradable"] is False
    assert "高价小资金不友好" in result["warnings"]
    assert "单票仓位纪律下不足一手" in result["block_reasons"]


def test_position_lots_use_19000_capital_35_percent_and_100_share_lot():
    result = apply_personal_filter({"ts_code": "000001.SZ", "name": "测试股", "close": 20.0})

    assert result["tradable"] is True
    assert result["max_affordable_lots"] == 3
    assert result["estimated_position_amount"] == 6000
    assert result["warnings"] == []
    assert result["block_reasons"] == []


def test_bj_market_is_not_tradable():
    result = apply_personal_filter({"ts_code": "430001.BJ", "name": "北交所", "close": 10.0})

    assert result["tradable"] is False
    assert "北交所权限/风险不适合当前账户" in result["block_reasons"]
```

- [x] **Step 2: 运行红灯测试**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v315_personal_filter.py -q
```

预期：失败，模块尚不存在。

- [x] **Step 3: 实现 personal_filter**

创建 `hot_stock_agent/trading/personal_filter.py`：

```python
"""Personal account suitability filter for report wording only."""
from __future__ import annotations

from math import floor


DEFAULT_PERSONAL_PROFILE = {
    "capital": 19000,
    "max_single_position_pct": 0.35,
    "min_lot": 100,
    "allow_star_market": False,
    "allow_bj": False,
    "allow_new_third_board": False,
    "max_stock_price": 80.0,
}


def apply_personal_filter(stock: dict, profile: dict | None = None) -> dict:
    profile = {**DEFAULT_PERSONAL_PROFILE, **(profile or {})}
    ts_code = str(stock.get("ts_code", "") or "")
    price = _price_of(stock)
    warnings = []
    block_reasons = []

    if ts_code.startswith("688") and ts_code.endswith(".SH") and not profile["allow_star_market"]:
        block_reasons.append("科创板权限/风险不适合当前账户")
    if ts_code.endswith(".BJ") and not profile["allow_bj"]:
        block_reasons.append("北交所权限/风险不适合当前账户")
    if _is_new_third_board(ts_code) and not profile["allow_new_third_board"]:
        block_reasons.append("新三板不适合当前账户")
    if price > float(profile["max_stock_price"]):
        warnings.append("高价小资金不友好")

    max_position_amount = float(profile["capital"]) * float(profile["max_single_position_pct"])
    lot_cost = price * int(profile["min_lot"]) if price > 0 else 0
    max_affordable_lots = floor(max_position_amount / lot_cost) if lot_cost > 0 else 0
    estimated_position_amount = round(max_affordable_lots * lot_cost, 2)

    if max_affordable_lots <= 0:
        block_reasons.append("单票仓位纪律下不足一手")

    block_reasons = list(dict.fromkeys(block_reasons))
    warnings = list(dict.fromkeys(warnings))

    return {
        "tradable": len(block_reasons) == 0,
        "max_affordable_lots": int(max_affordable_lots),
        "estimated_position_amount": estimated_position_amount,
        "warnings": warnings,
        "block_reasons": block_reasons,
    }


def apply_personal_filters(predictions: list[dict], profile: dict | None = None) -> list[dict]:
    result = []
    for item in predictions:
        entry = dict(item)
        entry["personal_filter"] = apply_personal_filter(entry, profile)
        result.append(entry)
    return result


def _price_of(stock: dict) -> float:
    for key in ("close", "price", "latest_price"):
        try:
            value = stock.get(key)
            if value is not None and float(value) > 0:
                return float(value)
        except (TypeError, ValueError):
            continue
    raw = stock.get("raw") or {}
    for key in ("close", "price", "latest_price"):
        try:
            value = raw.get(key)
            if value is not None and float(value) > 0:
                return float(value)
        except (TypeError, ValueError):
            continue
    return 0.0


def _is_new_third_board(ts_code: str) -> bool:
    return ts_code.startswith("4") or ts_code.startswith("8")
```

- [x] **Step 4: 运行测试确认通过**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v315_personal_filter.py -q
```

预期：`4 passed`。

---

## Task 3：执行适配层整合报告输出

**Files:**
- Modify: `hot_stock_agent/reports/executability.py`
- Modify: `hot_stock_agent/reports/generator.py`
- Test: `hot_stock_agent/tests/test_v315_report_executability.py`
- Test: `hot_stock_agent/tests/test_v3_outputs.py`

- [x] **Step 1: 写红灯测试，覆盖市场许可降级和结构化字段**

追加到 `hot_stock_agent/tests/test_v315_report_executability.py`：

```python
import json
from datetime import datetime

from hot_stock_agent.models.state import MarketContext
from hot_stock_agent.reports.generator import generate_outputs


def _prediction(rank=1, ts_code=None, close=20.0):
    return {
        "rank": rank,
        "ts_code": ts_code or f"00000{rank}.SZ",
        "name": f"测试股票{rank}",
        "close": close,
        "total_score": 80 - rank,
        "dimensions": {
            "popularity": 80,
            "capital_flow": 75,
            "technical": 70,
            "concept": 60,
            "institutional": 50,
        },
        "risk_level": "低",
        "risk_flags": [],
        "reason_short": "多维度综合领先",
        "trading_strategy": {
            "buy_timing": "竞价强势可考虑小仓跟随",
            "position_suggestion": "小仓试错",
            "entry_conditions": ["放量突破"],
            "take_profit_strategy": ["冲高分批止盈"],
            "stop_loss_strategy": ["跌破分时均线止损"],
            "invalid_conditions": ["板块走弱"],
        },
    }


def test_late_premarket_markdown_uses_intraday_rerun_title(tmp_path):
    ctx = MarketContext(trade_date="20260519", market_permission="可进攻", sentiment="强势")

    generate_outputs(
        predictions=[_prediction(rank=1)],
        market_context=ctx,
        reference_date="20260519",
        mode="pre_market",
        cycle="主升",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 19, 9, 30),
    )

    markdown = (tmp_path / "prediction.md").read_text(encoding="utf-8")
    report_input = json.loads((tmp_path / "top20_report_input.json").read_text(encoding="utf-8"))

    assert "# A股热门股票盘中补跑观察报告" in markdown
    assert "当前已过开盘时间，本报告只能作为盘中补充观察" in markdown
    assert report_input["run_phase"] == "盘中补跑"
    assert report_input["is_late_premarket"] is True


def test_market_permission_low_downgrades_top3_title_and_buy_timing(tmp_path):
    ctx = MarketContext(
        trade_date="20260519",
        market_permission="低仓试错",
        market_permission_reason="市场情绪偏弱，只允许低仓试错。",
        sentiment="中性",
    )

    generate_outputs(
        predictions=[_prediction(rank=1), _prediction(rank=2), _prediction(rank=3)],
        market_context=ctx,
        reference_date="20260519",
        mode="pre_market",
        cycle="主升",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 19, 9, 29),
    )

    markdown = (tmp_path / "prediction.md").read_text(encoding="utf-8")
    report_input = json.loads((tmp_path / "top20_report_input.json").read_text(encoding="utf-8"))

    assert "## Top3 优先观察候选" in markdown
    assert "## Top3 核心候选" not in markdown
    assert "当前市场许可不足，Top3 只代表观察优先级，不代表开仓顺序。" in markdown
    assert "竞价强势可考虑小仓跟随" not in markdown
    assert "等待盘中确认，不追高" in markdown
    assert report_input["predictions"][0]["trading_strategy"]["buy_timing"] == "等待盘中确认，不追高"
    assert report_input["predictions"][0]["trading_strategy_original"]["buy_timing"] == "竞价强势可考虑小仓跟随"


def test_market_allowed_failed_downgrades_top3_even_when_permission_can_attack(tmp_path):
    ctx = MarketContext(trade_date="20260519", market_permission="可进攻", sentiment="弱势")

    generate_outputs(
        predictions=[_prediction(rank=1)],
        market_context=ctx,
        reference_date="20260519",
        mode="pre_market",
        cycle="主升",
        defense_mode=False,
        weights_used={"popularity": 0.3},
        output_dir=tmp_path,
        generated_dt=datetime(2026, 5, 19, 9, 29),
    )

    markdown = (tmp_path / "prediction.md").read_text(encoding="utf-8")
    report_input = json.loads((tmp_path / "top20_report_input.json").read_text(encoding="utf-8"))

    assert "## Top3 优先观察候选" in markdown
    assert report_input["predictions"][0]["funnel_checks"]["market_allowed"] == "不通过"
    assert "大盘不通过" in "；".join(report_input["predictions"][0]["execution_downgrade_reasons"])
```

- [x] **Step 2: 运行红灯测试**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v315_report_executability.py -q
```

预期：失败，`generate_outputs()` 尚不支持 `generated_dt`，也未生成执行适配字段。

- [x] **Step 3: 扩展 `executability.py`**

在 `hot_stock_agent/reports/executability.py` 追加：

```python
from hot_stock_agent.trading.personal_filter import apply_personal_filter


def market_permission_allows_attack(market_context) -> bool:
    return getattr(market_context, "market_permission", "") == "可进攻"


def should_downgrade_top3(market_context, top_predictions: list[dict]) -> bool:
    if not market_permission_allows_attack(market_context):
        return True
    for item in top_predictions:
        funnel = item.get("funnel_checks") or {}
        if funnel.get("market_allowed") == "不通过":
            return True
    return False


def adapt_prediction_for_report(
    prediction: dict,
    market_context,
    funnel_checks: dict,
    report_downgraded: bool,
) -> dict:
    entry = deepcopy(prediction)
    entry["funnel_checks"] = funnel_checks
    entry["personal_filter"] = apply_personal_filter(entry)
    reasons = _downgrade_reasons(market_context, funnel_checks, entry["personal_filter"], report_downgraded)
    entry["execution_downgrade_reasons"] = reasons

    original_strategy = deepcopy(entry.get("trading_strategy", {}) or {})
    if original_strategy:
        entry["trading_strategy_original"] = original_strategy
    if report_downgraded or not entry["personal_filter"]["tradable"]:
        strategy = deepcopy(original_strategy)
        strategy["buy_timing"] = DOWNGRADED_BUY_TIMING
        entry["trading_strategy"] = strategy
    return entry


def _downgrade_reasons(market_context, funnel_checks: dict, personal_filter: dict, report_downgraded: bool) -> list[str]:
    reasons = []
    permission = getattr(market_context, "market_permission", "")
    if permission and permission != "可进攻":
        reasons.append("市场许可不足")
    if funnel_checks.get("market_allowed") == "不通过":
        reasons.append("大盘不通过")
    for reason in personal_filter.get("block_reasons", []):
        reasons.append(reason)
    for warning in personal_filter.get("warnings", []):
        reasons.append(warning)
    if report_downgraded and not reasons:
        reasons.append("报告降级观察")
    return list(dict.fromkeys(reasons))


def personal_filter_text(personal_filter: dict) -> str:
    if not personal_filter.get("tradable"):
        return "不适合当前账户"
    if personal_filter.get("warnings"):
        return "需降低仓位"
    return "可交易"
```

- [x] **Step 4: 修改 `generate_outputs()` 接收 `generated_dt` 并生成执行态 report_predictions**

修改 `hot_stock_agent/reports/generator.py`：

```python
from ..reports.executability import (
    adapt_prediction_for_report,
    build_run_phase,
    personal_filter_text,
    should_downgrade_top3,
)
```

把函数签名改为：

```python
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
    generated_dt: datetime = None,
):
```

把生成时间改为：

```python
    generated_dt = generated_dt or datetime.now()
    generated_at = generated_dt.strftime("%Y-%m-%dT%H:%M:%S")
    run_phase = build_run_phase(mode, generated_dt)
```

把 `header` 增加：

```python
        "run_phase": run_phase["run_phase"],
        "is_late_premarket": run_phase["is_late_premarket"],
        "late_warning": run_phase["late_warning"],
```

构造 `report_predictions` 时先生成漏斗和执行态：

```python
    base_report_predictions = []
    for p in predictions[:settings.OUTPUT_TOP_N]:
        funnel_checks = build_funnel_checks(p, market_for_funnel, emotion_for_funnel)
        adapted = adapt_prediction_for_report(
            p,
            market_context,
            funnel_checks,
            report_downgraded=False,
        )
        base_report_predictions.append(adapted)

    report_downgraded = should_downgrade_top3(market_context, base_report_predictions[:3])
    report_predictions = []
    for adapted in base_report_predictions:
        adapted = adapt_prediction_for_report(
            adapted,
            market_context,
            adapted["funnel_checks"],
            report_downgraded,
        )
        report_predictions.append({
            "rank": adapted.get("rank"),
            "ts_code": adapted.get("ts_code"),
            "name": adapted.get("name"),
            "total_score": adapted.get("total_score"),
            "dimensions": adapted.get("dimensions"),
            "risk_level": adapted.get("risk_level"),
            "risk_flags": adapted.get("risk_flags"),
            "reason_short": adapted.get("reason_short"),
            "conflict_alerts": adapted.get("conflict_alerts", []),
            "game_state": adapted.get("game_state", ""),
            "is_alpha": adapted.get("is_alpha", False),
            "alpha_type": adapted.get("alpha_type", ""),
            "sector_name": adapted.get("sector_name", ""),
            "concept_tags": adapted.get("concept_tags", []),
            "tag": adapted.get("tag", ""),
            "data_quality": adapted.get("data_quality", {}),
            "trading_strategy": adapted.get("trading_strategy", {}),
            "trading_strategy_original": adapted.get("trading_strategy_original", {}),
            "watch_strategy": adapted.get("watch_strategy", ""),
            "capital_tide": adapted.get("capital_tide", {}),
            "funnel_checks": adapted.get("funnel_checks", {}),
            "personal_filter": adapted.get("personal_filter", {}),
            "execution_downgrade_reasons": adapted.get("execution_downgrade_reasons", []),
        })
```

调用 Markdown 时传执行态列表和阶段：

```python
    _write_markdown_report(
        report_predictions,
        market_context,
        reference_date,
        mode,
        cycle,
        defense_mode,
        md_path,
        run_phase=run_phase,
        report_downgraded=report_downgraded,
    )
```

- [x] **Step 5: 修改 Markdown 输出降级标题和单票可交易性**

修改 `_write_markdown_report()` 签名：

```python
def _write_markdown_report(
    predictions,
    market_context,
    reference_date,
    mode,
    cycle,
    defense_mode,
    path,
    run_phase=None,
    report_downgraded=False,
):
```

标题和 warning：

```python
    run_phase = run_phase or build_run_phase(mode)
    title = "# A股热门股票盘中补跑观察报告" if run_phase.get("is_late_premarket") else "# A股热门股票盘前交易辅助报告"
    top3_title = "## Top3 优先观察候选" if report_downgraded else "## Top3 核心候选"
```

把固定标题替换为 `title`，并在免责声明后追加：

```python
    if run_phase.get("late_warning"):
        lines.extend([f"> {run_phase['late_warning']}", ""])
```

把 Top3 区块替换：

```python
        top3_title,
        "",
```

如果降级：

```python
    if report_downgraded:
        lines.append("> 当前市场许可不足，Top3 只代表观察优先级，不代表开仓顺序。")
        lines.append("")
        lines.append("- 定位：优先观察候选，不代表开仓顺序；只有盘中确认后才考虑。")
    else:
        lines.append("- 定位：核心候选，不等于无条件买入；盘中仍需验证大盘、板块和个股承接。")
```

在 Top3 条件化交易策略循环中，在买入时机前加入：

```python
        personal = p.get("personal_filter", {})
        reasons = p.get("execution_downgrade_reasons", [])
        lines.append(f"- 可交易性：{personal_filter_text(personal)}")
        lines.append(f"- 最大可买：{personal.get('max_affordable_lots', 0)} 手，约 {personal.get('estimated_position_amount', 0)} 元")
        lines.append(f"- 降级原因：{'；'.join(reasons) if reasons else '无'}")
```

- [x] **Step 6: 运行报告执行性测试**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v315_report_executability.py -q
```

预期：全部通过。

- [x] **Step 7: 运行既有报告测试**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v3_outputs.py -q
```

若 `test_generate_outputs_writes_v312_premarket_trading_loop_sections` 因默认当前时间晚于 09:30 失败，在测试里传 `generated_dt=datetime(2026, 5, 14, 9, 29)`，保持旧用例语义为正常盘前。

---

## Task 4：换手风险细分

**Files:**
- Create: `hot_stock_agent/trading/turnover_risk.py`
- Modify: `hot_stock_agent/agents/processors/signal_processor.py`
- Test: `hot_stock_agent/tests/test_v315_turnover_risk.py`

- [x] **Step 1: 写红灯测试**

创建 `hot_stock_agent/tests/test_v315_turnover_risk.py`：

```python
from hot_stock_agent.trading.turnover_risk import classify_turnover_risk


def test_high_turnover_up_with_strong_close_is_healthy():
    result = classify_turnover_risk(
        turnover_rate=12,
        pct_chg=6,
        close=10.8,
        open=10.0,
        high=11.0,
        low=9.9,
        volume_ratio=1.8,
    )

    assert result == "健康高换手"


def test_high_turnover_with_upper_shadow_is_intraday_pullback():
    result = classify_turnover_risk(
        turnover_rate=12,
        pct_chg=2,
        close=10.2,
        open=10.0,
        high=11.0,
        low=9.9,
        volume_ratio=1.8,
    )

    assert result == "冲高回落"


def test_high_turnover_and_high_volume_ratio_is_blowup_divergence():
    result = classify_turnover_risk(
        turnover_rate=18,
        pct_chg=5,
        close=10.5,
        open=10.0,
        high=10.7,
        low=9.9,
        volume_ratio=3.2,
    )

    assert result == "高位爆量分歧"


def test_high_volume_ratio_but_weak_gain_is_volume_stagnation():
    result = classify_turnover_risk(
        turnover_rate=8,
        pct_chg=0.5,
        close=10.05,
        open=10.0,
        high=10.2,
        low=9.9,
        volume_ratio=3.0,
    )

    assert result == "放量滞涨"
```

- [x] **Step 2: 运行红灯测试**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v315_turnover_risk.py -q
```

预期：失败，模块尚不存在。

- [x] **Step 3: 实现 `classify_turnover_risk()`**

创建 `hot_stock_agent/trading/turnover_risk.py`：

```python
"""Turnover risk label classification for report risk wording only."""
from __future__ import annotations


TURNOVER_LABELS = {"健康高换手", "高位爆量分歧", "放量滞涨", "冲高回落", "换手异常"}


def classify_turnover_risk(turnover_rate, pct_chg, close, open, high, low, volume_ratio) -> str:
    turnover_rate = _safe_float(turnover_rate)
    pct_chg = _safe_float(pct_chg)
    close = _safe_float(close)
    open_price = _safe_float(open)
    high = _safe_float(high)
    low = _safe_float(low)
    volume_ratio = _safe_float(volume_ratio)

    upper_shadow_ratio = _upper_shadow_ratio(open_price, close, high, low)
    if upper_shadow_ratio >= 0.35 and pct_chg <= 3:
        return "冲高回落"
    if turnover_rate >= 15 and volume_ratio >= 3:
        return "高位爆量分歧"
    if volume_ratio >= 2.5 and pct_chg < 2:
        return "放量滞涨"
    if turnover_rate >= 8 and pct_chg >= 3 and upper_shadow_ratio < 0.25 and volume_ratio <= 2.5:
        return "健康高换手"
    return "换手异常"


def is_turnover_risk_label(label: str) -> bool:
    return label in TURNOVER_LABELS


def _upper_shadow_ratio(open_price: float, close: float, high: float, low: float) -> float:
    day_range = max(high - low, 0)
    if day_range <= 0:
        return 0.0
    body_top = max(open_price, close)
    upper_shadow = max(high - body_top, 0)
    return upper_shadow / day_range


def _safe_float(value) -> float:
    try:
        if value is None:
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0
```

- [x] **Step 4: 修改 `signal_processor.py` 使用细分标签**

在 `hot_stock_agent/agents/processors/signal_processor.py` 导入：

```python
from ...trading.turnover_risk import classify_turnover_risk
```

替换原逻辑：

```python
        # 换手异常
        turn = float(db_map.get(code, {}).get("turnover_rate", 0))
        if turn > settings.RISK_TURNOVER_ABNORMAL:
            flags.append("换手异常")
```

为：

```python
        # 换手风险细分：只替换标签表达，不修改评分权重和排序。
        turn = float(db_map.get(code, {}).get("turnover_rate", 0))
        if turn > settings.RISK_TURNOVER_ABNORMAL:
            raw = scores[code].get("raw", {})
            daily_row = db_map.get(code, {})
            flags.append(
                classify_turnover_risk(
                    turnover_rate=turn,
                    pct_chg=raw.get("pct_chg", daily_row.get("pct_chg", 0)),
                    close=raw.get("close", daily_row.get("close", 0)),
                    open=raw.get("open", daily_row.get("open", 0)),
                    high=raw.get("high", daily_row.get("high", 0)),
                    low=raw.get("low", daily_row.get("low", 0)),
                    volume_ratio=raw.get("volume_ratio", daily_row.get("volume_ratio", 0)),
                )
            )
```

- [x] **Step 5: 运行换手测试**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v315_turnover_risk.py -q
```

预期：全部通过。

---

## Task 5：数据质量报告换手标签统计

**Files:**
- Modify: `hot_stock_agent/reports/quality_report.py`
- Test: `hot_stock_agent/tests/test_v315_turnover_risk.py`

- [x] **Step 1: 写红灯测试**

追加到 `hot_stock_agent/tests/test_v315_turnover_risk.py`：

```python
from hot_stock_agent.reports.quality_report import build_quality_report


def test_quality_report_counts_turnover_risk_labels():
    report = build_quality_report(
        trade_date="20260519",
        stage_timings={},
        candidate_result={"candidates": []},
        collector_results={},
        overnight_context={},
        predictions=[
            {"rank": 1, "ts_code": "000001.SZ", "name": "A", "risk_level": "中", "risk_flags": ["健康高换手"]},
            {"rank": 2, "ts_code": "000002.SZ", "name": "B", "risk_level": "高", "risk_flags": ["冲高回落"]},
            {"rank": 3, "ts_code": "000003.SZ", "name": "C", "risk_level": "高", "risk_flags": ["冲高回落"]},
        ],
    )

    assert report["risks"]["turnover_risk_flags"] == {"冲高回落": 2, "健康高换手": 1}
```

追加 Markdown 测试：

```python
from hot_stock_agent.reports.quality_report import _render_markdown


def test_quality_report_markdown_renders_turnover_risk_summary():
    markdown = _render_markdown({
        "trade_date": "20260519",
        "total_elapsed_seconds": 0,
        "candidate_count": 0,
        "refine_pool_size": 0,
        "stage_timings": {},
        "collector_timings": [],
        "optimization_hints": [],
        "concept_detail": {},
        "top20_quality": [],
        "risks": {
            "high_risk_count": 1,
            "medium_risk_count": 0,
            "risk_flags": {"冲高回落": 1},
            "turnover_risk_flags": {"冲高回落": 1},
        },
    })

    assert "### 换手风险细分" in markdown
    assert "- 冲高回落: 1" in markdown
```

- [x] **Step 2: 运行红灯测试**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v315_turnover_risk.py::test_quality_report_counts_turnover_risk_labels hot_stock_agent/tests/test_v315_turnover_risk.py::test_quality_report_markdown_renders_turnover_risk_summary -q
```

预期：失败，报告尚未输出 `turnover_risk_flags`。

- [x] **Step 3: 修改 quality_report**

在 `hot_stock_agent/reports/quality_report.py` 导入：

```python
from ..trading.turnover_risk import is_turnover_risk_label
```

新增函数：

```python
def _count_turnover_flags(predictions: list) -> dict:
    counts = {}
    for item in predictions[:20]:
        for flag in item.get("risk_flags", []) or []:
            if is_turnover_risk_label(flag):
                counts[flag] = counts.get(flag, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
```

在 `risks` 中增加：

```python
        "turnover_risk_flags": _count_turnover_flags(predictions or []),
```

在 `_render_markdown()` 风险摘要后追加：

```python
    if risks.get("turnover_risk_flags"):
        lines.extend(["", "### 换手风险细分"])
        for flag, count in risks["turnover_risk_flags"].items():
            lines.append(f"- {flag}: {count}")
```

- [x] **Step 4: 运行测试确认通过**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v315_turnover_risk.py -q
```

预期：全部通过。

---

## Task 6：聚焦测试、全量测试、真实流程验证

**Files:**
- Modify: `docs/superpowers/plans/2026-05-19-hot-stock-agent-v315-report-executability.md`

- [x] **Step 1: 运行 V3.15 聚焦测试**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v315_report_executability.py hot_stock_agent/tests/test_v315_personal_filter.py hot_stock_agent/tests/test_v315_turnover_risk.py -q
```

预期：全部通过。

- [x] **Step 2: 运行相关旧报告测试**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v3_outputs.py hot_stock_agent/tests/test_v314_market_context_basis.py hot_stock_agent/tests/test_v314_market_permission.py hot_stock_agent/tests/test_v314_premarket_market_context.py -q
```

预期：全部通过。

- [x] **Step 3: 运行全量测试**

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests -q
```

预期：全部通过。允许已有 pandas/numpy deprecation warnings。

- [x] **Step 4: 真实流程验证**

```powershell
$env:PYTHONPATH='D:\claude_project'
python hot_stock_agent/main.py --mode pre_market --date 20260519 --force --output-suffix v315_executability_verify --news-cutoff "2026-05-19 08:30:00"
```

预期：退出码 0，生成：

```text
D:\claude_project\hot_stock_agent\output\reports\20260519_v315_executability_verify\prediction.md
D:\claude_project\hot_stock_agent\output\reports\20260519_v315_executability_verify\top20_report_input.json
D:\claude_project\hot_stock_agent\output\reports\20260519_v315_executability_verify\data_quality_report.md
```

- [x] **Step 5: 抽查报告关键行**

```powershell
Select-String -LiteralPath D:/claude_project/hot_stock_agent/output/reports/20260519_v315_executability_verify/prediction.md -Encoding UTF8 -Pattern '盘中补跑观察报告|当前已过开盘时间|Top3 优先观察候选|当前市场许可不足|可交易性|最大可买|降级原因|等待盘中确认'
```

预期至少出现：

- `# A股热门股票盘中补跑观察报告`
- `当前已过开盘时间，本报告只能作为盘中补充观察`
- `## Top3 优先观察候选`
- `当前市场许可不足，Top3 只代表观察优先级，不代表开仓顺序。`
- `可交易性`
- `最大可买`
- `降级原因`
- `等待盘中确认，不追高`

- [x] **Step 6: 抽查 JSON 字段**

```powershell
$json = Get-Content -LiteralPath D:/claude_project/hot_stock_agent/output/reports/20260519_v315_executability_verify/top20_report_input.json -Encoding UTF8 -Raw | ConvertFrom-Json
$json.run_phase
$json.is_late_premarket
$json.predictions[0].personal_filter | ConvertTo-Json -Depth 4
$json.predictions[0].execution_downgrade_reasons
```

预期：

- `run_phase` 为 `盘中补跑`
- `is_late_premarket` 为 `True`
- `personal_filter` 字段存在
- `execution_downgrade_reasons` 字段存在

- [x] **Step 7: 抽查数据质量报告**

```powershell
Select-String -LiteralPath D:/claude_project/hot_stock_agent/output/reports/20260519_v315_executability_verify/data_quality_report.md -Encoding UTF8 -Pattern '换手风险细分|健康高换手|高位爆量分歧|放量滞涨|冲高回落|换手异常'
```

预期：如果 Top20 存在高换手风险标签，则展示 `### 换手风险细分` 和具体标签计数；如果当日无高换手风险标签，则命令可以无输出，但 JSON 中 `turnover_risk_flags` 应为空对象。

- [x] **Step 8: 提交实现**

```powershell
git status --short
git add -- hot_stock_agent/reports/executability.py hot_stock_agent/trading/personal_filter.py hot_stock_agent/trading/turnover_risk.py hot_stock_agent/reports/generator.py hot_stock_agent/reports/quality_report.py hot_stock_agent/agents/processors/signal_processor.py hot_stock_agent/tests/test_v315_report_executability.py hot_stock_agent/tests/test_v315_personal_filter.py hot_stock_agent/tests/test_v315_turnover_risk.py hot_stock_agent/tests/test_v3_outputs.py docs/superpowers/plans/2026-05-19-hot-stock-agent-v315-report-executability.md
git commit -m "feat: add v315 report executability"
```

提交前确认不要暂存 `.claude/skills/stock-analysis-team`。

---

## 拆分策略

如果实现过程中发现改动范围过大，按以下顺序拆分提交：

1. Task 1-3：盘中补跑、市场许可降级、personal_filter 和报告输出一致性。
2. Task 4-5：换手风险细分和数据质量报告统计。
3. Task 6：真实流程验证与计划勾选归档。

任何拆分都必须保持：不改评分权重、不改原始排名、不删除候选股。
