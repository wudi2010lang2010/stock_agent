# Hot Stock Agent V3.13 盘中可用性增强实施计划

> **给执行代理：** 必须使用 `superpowers:subagent-driven-development`（推荐）或 `superpowers:executing-plans` 按任务执行。步骤使用 checkbox（`- [ ]`）跟踪状态。

**目标：** 构建 V3.13 盘中可用性增强：交易日历 T+1、标准盘中时间点、结构化短线情绪、盘中链路总结和数据化漏斗解释。

**架构：** 先实现小型纯函数工具，再接入报告层。不改评分权重、不改候选池策略、不引入自动交易。报告接入时遇到数据缺失必须降低置信度，不能伪造实时结果。

**技术栈：** Python、pytest、现有 JSON/Markdown 报告文件、Tushare 交易日历；本地静态缓存仅允许用于交易日历。

---

## 范围和阶段顺序

V3.13 分五个小阶段交付：

1. 交易日历和 T+1 替换。
2. 标准盘中时间点标签。
3. 结构化短线情绪快照。
4. 盘中链路总结。
5. 漏斗检查和复盘接入。

每个阶段都要独立测试并独立提交。

## 文件范围

- 新建： `hot_stock_agent/trading/calendar.py`
- 新建： `hot_stock_agent/tests/test_v313_trade_calendar.py`
- 新建： `hot_stock_agent/reports/intraday_timepoints.py`
- 新建： `hot_stock_agent/tests/test_v313_intraday_timepoints.py`
- 新建： `hot_stock_agent/context/short_emotion.py`
- 新建： `hot_stock_agent/tests/test_v313_short_emotion.py`
- 新建： `hot_stock_agent/reports/intraday_chain.py`
- 新建： `hot_stock_agent/tests/test_v313_intraday_chain.py`
- 新建： `hot_stock_agent/reports/funnel_checks.py`
- 新建： `hot_stock_agent/tests/test_v313_funnel_checks.py`
- 修改： `hot_stock_agent/trading/discipline.py`
- 修改： `hot_stock_agent/scripts/run_intraday_check.py`
- 修改： `hot_stock_agent/reports/generator.py`
- 修改： `hot_stock_agent/main.py`，仅在复盘接入需要共享辅助输出时修改。
- 修改： `docs/superpowers/plans/2026-05-17-hot-stock-agent-v313-intraday-usability.md`，每个任务完成后同步勾选状态。

除目标化最终验证产物外，不读取或修改 `hot_stock_agent/data/`、`hot_stock_agent/output/` 或 `hot_stock_agent/logs/`。

---

## 任务 1：交易日历和 T+1

**文件：**
- 新建： `hot_stock_agent/trading/calendar.py`
- 修改： `hot_stock_agent/trading/discipline.py`
- 测试： `hot_stock_agent/tests/test_v313_trade_calendar.py`

- [x] **步骤 1：编写交易日历红灯测试**

新建 `hot_stock_agent/tests/test_v313_trade_calendar.py`:

```python
from hot_stock_agent.trading.calendar import can_sell_t1, is_trade_day, next_trade_date, prev_trade_date


SAMPLE_CALENDAR = {
    "20260515": True,   # Friday
    "20260516": False,  # Saturday
    "20260517": False,  # Sunday
    "20260518": True,   # Monday
}


def test_trade_day_helpers_skip_weekend():
    assert is_trade_day("20260515", SAMPLE_CALENDAR) is True
    assert is_trade_day("20260516", SAMPLE_CALENDAR) is False
    assert next_trade_date("20260515", SAMPLE_CALENDAR) == "20260518"
    assert prev_trade_date("20260518", SAMPLE_CALENDAR) == "20260515"


def test_can_sell_t1_uses_next_trade_day_not_calendar_day():
    assert can_sell_t1("20260515", "20260515", SAMPLE_CALENDAR) is False
    assert can_sell_t1("20260515", "20260516", SAMPLE_CALENDAR) is False
    assert can_sell_t1("20260515", "20260517", SAMPLE_CALENDAR) is False
    assert can_sell_t1("20260515", "20260518", SAMPLE_CALENDAR) is True
```

- [x] **步骤 2：运行测试确认失败**

运行：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v313_trade_calendar.py -q
```

预期： fail because `hot_stock_agent.trading.calendar` does not exist.

- [x] **步骤 3：实现交易日历工具**

新建 `hot_stock_agent/trading/calendar.py`:

```python
from __future__ import annotations

from datetime import datetime, timedelta


def normalize_date(value: str) -> str:
    if len(value) >= 10 and value[4] == "-":
        return datetime.strptime(value[:10], "%Y-%m-%d").strftime("%Y%m%d")
    return value[:8]


def is_trade_day(date: str, calendar: dict[str, bool] | None = None) -> bool:
    day = normalize_date(date)
    if calendar is not None:
        return bool(calendar.get(day, False))
    parsed = datetime.strptime(day, "%Y%m%d")
    return parsed.weekday() < 5


def next_trade_date(date: str, calendar: dict[str, bool] | None = None) -> str:
    day = datetime.strptime(normalize_date(date), "%Y%m%d")
    for offset in range(1, 15):
        candidate = (day + timedelta(days=offset)).strftime("%Y%m%d")
        if is_trade_day(candidate, calendar):
            return candidate
    raise ValueError("未来 14 天内未找到交易日")


def prev_trade_date(date: str, calendar: dict[str, bool] | None = None) -> str:
    day = datetime.strptime(normalize_date(date), "%Y%m%d")
    for offset in range(1, 15):
        candidate = (day - timedelta(days=offset)).strftime("%Y%m%d")
        if is_trade_day(candidate, calendar):
            return candidate
    raise ValueError("过去 14 天内未找到交易日")


def can_sell_t1(buy_date: str, current_date: str, calendar: dict[str, bool] | None = None) -> bool:
    buy_day = normalize_date(buy_date)
    current_day = normalize_date(current_date)
    if not is_trade_day(current_day, calendar):
        return False
    return current_day >= next_trade_date(buy_day, calendar)
```

- [x] **步骤 4：替换交易纪律里的 T+1 实现**

修改 `hot_stock_agent/trading/discipline.py`:

```python
from hot_stock_agent.trading.calendar import can_sell_t1 as calendar_can_sell_t1
from hot_stock_agent.trading.calendar import normalize_date


def can_sell_t1(buy_date: str, current_date: str) -> bool:
    return calendar_can_sell_t1(buy_date, current_date)
```

保持 `evaluate_position()` API 不变。

- [x] **步骤 5：运行测试**

运行：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v313_trade_calendar.py hot_stock_agent/tests/test_v312_trade_discipline.py -q
```

预期： pass.

---

## 任务 2：标准盘中时间点

**文件：**
- 新建： `hot_stock_agent/reports/intraday_timepoints.py`
- 修改： `hot_stock_agent/scripts/run_intraday_check.py`
- 测试： `hot_stock_agent/tests/test_v313_intraday_timepoints.py`

- [x] **步骤 1：编写红灯测试**

新建 `hot_stock_agent/tests/test_v313_intraday_timepoints.py`:

```python
from hot_stock_agent.reports.intraday_timepoints import get_timepoint_label, is_standard_timepoint, previous_standard_time


def test_standard_timepoint_labels():
    assert get_timepoint_label("0930") == "开盘检查"
    assert get_timepoint_label("1030") == "上午确认"
    assert get_timepoint_label("1330") == "下午再确认"
    assert get_timepoint_label("1430") == "尾盘风险和隔夜决策"


def test_previous_standard_time():
    assert previous_standard_time("0930") is None
    assert previous_standard_time("1030") == "0930"
    assert previous_standard_time("1330") == "1030"
    assert previous_standard_time("1430") == "1330"


def test_custom_timepoint_is_allowed_but_marked_custom():
    assert is_standard_timepoint("1115") is False
    assert get_timepoint_label("1115") == "自定义盘中检查"
```

- [x] **步骤 2：运行测试确认失败**

运行：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v313_intraday_timepoints.py -q
```

预期： fail because module does not exist.

- [x] **步骤 3：实现时间点工具**

新建 `hot_stock_agent/reports/intraday_timepoints.py`:

```python
STANDARD_TIMEPOINTS = {
    "0930": "开盘检查",
    "1030": "上午确认",
    "1330": "下午再确认",
    "1430": "尾盘风险和隔夜决策",
}


def normalize_timepoint(value: str) -> str:
    return str(value).replace(":", "").zfill(4)


def is_standard_timepoint(value: str) -> bool:
    return normalize_timepoint(value) in STANDARD_TIMEPOINTS


def get_timepoint_label(value: str) -> str:
    return STANDARD_TIMEPOINTS.get(normalize_timepoint(value), "自定义盘中检查")


def previous_standard_time(value: str) -> str | None:
    current = normalize_timepoint(value)
    keys = list(STANDARD_TIMEPOINTS)
    if current not in keys:
        return None
    idx = keys.index(current)
    return keys[idx - 1] if idx > 0 else None
```

- [x] **步骤 4：给盘中 Markdown 标题加入时间点标签**

修改 `hot_stock_agent/scripts/run_intraday_check.py`:

```python
from hot_stock_agent.reports.intraday_timepoints import get_timepoint_label


def build_intraday_markdown(date, time, indices, stocks, open_positions=None):
    label = get_timepoint_label(time)
    lines = [
        f"# {format_trade_date(date)} {format_trade_time(time)} {label}盘中决策辅助报告",
        ...
    ]
```

- [x] **步骤 5：运行测试**

运行：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v313_intraday_timepoints.py hot_stock_agent/tests/test_v311_intraday_decision_report.py -q
```

预期： pass. If an existing assertion expects the old header, update it to include the standard label.

---

## 任务 3：结构化短线情绪快照

**文件：**
- 新建： `hot_stock_agent/context/short_emotion.py`
- 修改： `hot_stock_agent/reports/generator.py`
- 修改： `hot_stock_agent/scripts/run_intraday_check.py`
- 测试： `hot_stock_agent/tests/test_v313_short_emotion.py`

- [x] **步骤 1：编写红灯测试**

新建 `hot_stock_agent/tests/test_v313_short_emotion.py`:

```python
from hot_stock_agent.context.short_emotion import build_short_emotion_snapshot


def test_build_short_emotion_snapshot_marks_missing_fields():
    snapshot = build_short_emotion_snapshot({"cycle": "冰点", "defense_mode": True}, market_context={})

    assert snapshot["cycle"] == "冰点"
    assert snapshot["confidence"] == "低"
    assert "limit_up_count" in snapshot["missing_fields"]
    assert "blow_up_rate" in snapshot["missing_fields"]


def test_build_short_emotion_snapshot_uses_available_fields():
    snapshot = build_short_emotion_snapshot(
        {"cycle": "启动", "defense_mode": False},
        {
            "limit_up_count": 80,
            "limit_down_count": 5,
            "max_ladder": 4,
            "advance_rate": 0.45,
            "blow_up_rate": 0.18,
            "high_position_feedback": "高位股修复",
            "money_loss_effect": "弱",
            "theme_persistence": "人工智能连续走强",
        },
    )

    assert snapshot["cycle"] == "启动"
    assert snapshot["confidence"] == "高"
    assert snapshot["missing_fields"] == []
```

- [x] **步骤 2：运行测试确认失败**

运行：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v313_short_emotion.py -q
```

预期： fail because module does not exist.

- [x] **步骤 3：实现短线情绪工具**

新建 `hot_stock_agent/context/short_emotion.py`:

```python
FIELDS = [
    "limit_up_count",
    "limit_down_count",
    "max_ladder",
    "advance_rate",
    "blow_up_rate",
    "high_position_feedback",
    "money_loss_effect",
    "theme_persistence",
]


def build_short_emotion_snapshot(cycle_state: dict, market_context: dict) -> dict:
    missing = [field for field in FIELDS if market_context.get(field) in (None, "")]
    confidence = "高" if not missing else "中" if len(missing) <= 3 else "低"
    return {
        "cycle": cycle_state.get("cycle", "混沌"),
        "defense_mode": bool(cycle_state.get("defense_mode", False)),
        "limit_up_count": market_context.get("limit_up_count", 0),
        "limit_down_count": market_context.get("limit_down_count", 0),
        "max_ladder": market_context.get("max_ladder", 0),
        "advance_rate": market_context.get("advance_rate", 0.0),
        "blow_up_rate": market_context.get("blow_up_rate", 0.0),
        "high_position_feedback": market_context.get("high_position_feedback", "待完善"),
        "money_loss_effect": market_context.get("money_loss_effect", "待完善"),
        "theme_persistence": market_context.get("theme_persistence", "待完善"),
        "confidence": confidence,
        "missing_fields": missing,
    }
```

- [x] **步骤 4：在报告中渲染短线情绪**

第一版先使用现有 cycle 和 market_context 字段。在 `generator.py` 和 `run_intraday_check.py` 中增加章节或要点：

```markdown
## 短线情绪周期

- 周期：冰点
- 置信度：低
- 缺失字段：limit_up_count, blow_up_rate
- 说明：数据缺失，降低置信度，不补造实时情绪。
```

- [x] **步骤 5：运行测试**

运行：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v313_short_emotion.py hot_stock_agent/tests/test_v3_outputs.py hot_stock_agent/tests/test_v311_intraday_decision_report.py -q
```

预期： pass.

---

## 任务 4：盘中链路总结

**文件：**
- 新建： `hot_stock_agent/reports/intraday_chain.py`
- 修改： `hot_stock_agent/scripts/run_intraday_check.py`
- 测试： `hot_stock_agent/tests/test_v313_intraday_chain.py`

- [x] **步骤 1：编写红灯测试**

新建 `hot_stock_agent/tests/test_v313_intraday_chain.py`:

```python
from hot_stock_agent.reports.intraday_chain import build_intraday_chain_summary


def test_chain_summary_compares_premarket_top3_and_current_snapshot():
    premarket = {
        "predictions": [
            {"rank": 1, "ts_code": "601678.SH", "name": "滨化股份"},
            {"rank": 2, "ts_code": "600206.SH", "name": "有研新材"},
            {"rank": 3, "ts_code": "603000.SH", "name": "测试三"},
        ]
    }
    current = {
        "stocks": [
            {"ts_code": "601678.SH", "name": "滨化股份", "pct_chg": 10.04},
            {"ts_code": "600206.SH", "name": "有研新材", "pct_chg": -5.30},
        ]
    }

    summary = build_intraday_chain_summary(premarket, current, previous=None)

    assert "盘前 Top3 兑现" in summary["premarket_top3_summary"]
    assert "滨化股份 +10.04%" in summary["premarket_top3_summary"]
    assert "有研新材 -5.30%" in summary["premarket_top3_summary"]


def test_chain_summary_compares_previous_snapshot_rank_direction():
    premarket = {"predictions": []}
    previous = {
        "stocks": [
            {"ts_code": "601678.SH", "name": "滨化股份", "pct_chg": 1.0},
            {"ts_code": "600206.SH", "name": "有研新材", "pct_chg": 3.0},
        ]
    }
    current = {
        "stocks": [
            {"ts_code": "601678.SH", "name": "滨化股份", "pct_chg": 5.0},
            {"ts_code": "600206.SH", "name": "有研新材", "pct_chg": 1.0},
        ]
    }

    summary = build_intraday_chain_summary(premarket, current, previous)

    assert "滨化股份 上升" in summary["previous_time_summary"]
    assert "有研新材 下降" in summary["previous_time_summary"]
```

- [x] **步骤 2：运行测试确认失败**

运行：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v313_intraday_chain.py -q
```

预期： fail because module does not exist.

- [x] **步骤 3：实现链路总结工具**

新建 `hot_stock_agent/reports/intraday_chain.py`:

```python
def build_intraday_chain_summary(premarket: dict, current: dict, previous: dict | None = None) -> dict:
    current_map = {s.get("ts_code"): s for s in current.get("stocks", [])}
    top3_parts = []
    for item in premarket.get("predictions", [])[:3]:
        stock = current_map.get(item.get("ts_code"))
        if stock:
            top3_parts.append(f"{item.get('name', '')} {float(stock.get('pct_chg', 0)):+.2f}%")
        else:
            top3_parts.append(f"{item.get('name', '')} 缺少实时数据")
    premarket_text = "盘前 Top3 兑现：" + "；".join(top3_parts) if top3_parts else "盘前 Top3 兑现：缺少盘前数据"

    previous_text = "上一时间点：无可对比快照"
    if previous:
        prev_map = {s.get("ts_code"): idx for idx, s in enumerate(sorted(previous.get("stocks", []), key=lambda x: float(x.get("pct_chg", 0)), reverse=True), 1)}
        current_rank = {s.get("ts_code"): idx for idx, s in enumerate(sorted(current.get("stocks", []), key=lambda x: float(x.get("pct_chg", 0)), reverse=True), 1)}
        parts = []
        for stock in current.get("stocks", [])[:10]:
            code = stock.get("ts_code")
            if code in prev_map and code in current_rank:
                direction = "上升" if current_rank[code] < prev_map[code] else "下降" if current_rank[code] > prev_map[code] else "持平"
                parts.append(f"{stock.get('name', '')} {direction}")
        previous_text = "上一时间点对比：" + "；".join(parts) if parts else "上一时间点：无共同股票"

    return {
        "premarket_top3_summary": premarket_text,
        "previous_time_summary": previous_text,
    }
```

- [x] **步骤 4：在盘中脚本中读取上一时间点快照**

在 `run_intraday_check.py` 构造当前快照后：

- Read premarket report input using `resolve_report_input_path(report_dir)`.
- Use `previous_standard_time(args.time)` to locate `intraday_PREV.json`.
- If previous file exists, load it.
- Add Markdown section `## 盘中链路总结`.

- [x] **步骤 5：运行测试**

运行：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v313_intraday_chain.py hot_stock_agent/tests/test_v311_intraday_decision_report.py -q
```

预期： pass.

---

## 任务 5：漏斗字段检查

**文件：**
- 新建： `hot_stock_agent/reports/funnel_checks.py`
- 修改： `hot_stock_agent/reports/generator.py`
- 修改： `hot_stock_agent/scripts/run_intraday_check.py`
- 测试： `hot_stock_agent/tests/test_v313_funnel_checks.py`

- [x] **步骤 1：编写红灯测试**

新建 `hot_stock_agent/tests/test_v313_funnel_checks.py`:

```python
from hot_stock_agent.reports.funnel_checks import build_funnel_checks


def test_funnel_checks_marks_missing_data_as_pending():
    result = build_funnel_checks(stock={}, market={}, emotion={})

    assert result["market_allowed"] == "待完善"
    assert result["sector_confirmed"] == "待完善"
    assert "缺少" in result["summary"]


def test_funnel_checks_uses_existing_fields_without_changing_score():
    stock = {
        "ts_code": "601678.SH",
        "sector_name": "减速器",
        "dimensions": {"technical": 80, "capital_flow": 75},
        "risk_level": "低",
        "risk_flags": [],
        "reason_short": "MACD金叉，资金流入",
    }
    market = {"sentiment": "偏强", "top_sector_name": "减速器"}
    emotion = {"cycle": "启动", "confidence": "高"}

    result = build_funnel_checks(stock, market, emotion)

    assert result["market_allowed"] == "通过"
    assert result["emotion_supported"] == "通过"
    assert result["sector_confirmed"] == "通过"
    assert result["technical_trigger"] == "通过"
    assert result["capital_confirmed"] == "通过"
    assert result["risk_filter"] == "通过"
```

- [x] **步骤 2：运行测试确认失败**

运行：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v313_funnel_checks.py -q
```

预期： fail because module does not exist.

- [x] **步骤 3：实现漏斗检查**

新建 `hot_stock_agent/reports/funnel_checks.py`:

```python
def build_funnel_checks(stock: dict, market: dict, emotion: dict) -> dict:
    missing = []
    sentiment = market.get("sentiment")
    top_sector = market.get("top_sector_name")
    sector = stock.get("sector_name")
    dims = stock.get("dimensions", {})

    market_allowed = "待完善" if not sentiment else "不通过" if "弱" in str(sentiment) else "通过"
    emotion_supported = "待完善" if not emotion.get("cycle") else "谨慎" if emotion.get("cycle") in ("冰点", "退潮", "分歧") else "通过"
    sector_confirmed = "待完善" if not top_sector or not sector else "通过" if top_sector == sector else "谨慎"
    technical_trigger = "待完善" if "technical" not in dims else "通过" if float(dims.get("technical", 0)) >= 70 else "谨慎"
    capital_confirmed = "待完善" if "capital_flow" not in dims else "通过" if float(dims.get("capital_flow", 0)) >= 70 else "谨慎"
    risk_filter = "不通过" if stock.get("risk_level") == "高" else "通过" if stock.get("risk_level") else "待完善"

    for name, value in {
        "market_allowed": market_allowed,
        "sector_confirmed": sector_confirmed,
        "technical_trigger": technical_trigger,
        "capital_confirmed": capital_confirmed,
    }.items():
        if value == "待完善":
            missing.append(name)

    summary = "；".join([
        f"大盘{market_allowed}",
        f"情绪{emotion_supported}",
        f"板块{sector_confirmed}",
        f"技术{technical_trigger}",
        f"资金{capital_confirmed}",
        f"风控{risk_filter}",
    ])
    if missing:
        summary += "；缺少 " + ",".join(missing)

    return {
        "market_allowed": market_allowed,
        "emotion_supported": emotion_supported,
        "sector_confirmed": sector_confirmed,
        "activity_filter": "待完善",
        "technical_trigger": technical_trigger,
        "capital_confirmed": capital_confirmed,
        "risk_filter": risk_filter,
        "summary": summary,
    }
```

- [x] **步骤 4：在盘前报告中渲染漏斗检查**

修改 `generator.py` Top3 table or details so each Top3 candidate includes:

```markdown
- 漏斗检查：大盘通过；情绪通过；板块通过；技术通过；资金谨慎；风控通过
```

If any field is `待完善`, report must say `数据缺失，降低置信度` or include missing field names.

- [x] **步骤 5：运行测试**

运行：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v313_funnel_checks.py hot_stock_agent/tests/test_v3_outputs.py -q
```

预期： pass.

---

## 任务 6：复盘接入和最终验证

**文件：**
- 修改： `hot_stock_agent/main.py`
- 测试： extend `hot_stock_agent/tests/test_v3_review.py` only if review helper behavior changes.
- Docs: update `docs/superpowers/specs/2026-05-17-hot-stock-agent-v313-intraday-usability-design.md` only if implementation scope changes.

- [x] **步骤 1：如果存在盘中快照，在复盘中加入链路总结**

In `_generate_daily_report()`, read `intraday_*.json` as it already does. Add a short section:

```markdown
### 标准时间点链路

- 09:30：开盘检查
- 10:30：上午确认
- 13:30：下午再确认
- 14:30：尾盘风险和隔夜决策
```

只列出实际存在的文件。

- [x] **步骤 2：运行聚焦测试**

运行：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v3_review.py hot_stock_agent/tests/test_v313_intraday_chain.py -q
```

预期： pass.

- [x] **步骤 3：运行全量测试**

运行：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests -q
```

预期： pass.

- [x] **步骤 4：运行真实流程冒烟验证**

运行：

```powershell
python hot_stock_agent/main.py --mode pre_market --date 20260515 --force --output-suffix v313_verify --news-cutoff "2026-05-15 08:30:00"
python hot_stock_agent/main.py --mode intraday --date 20260515 --time 0930
python hot_stock_agent/main.py --mode intraday --date 20260515 --time 1030
python hot_stock_agent/main.py --mode intraday --date 20260515 --time 1330
python hot_stock_agent/main.py --mode review --date 20260515
```

预期：

- 报告生成成功。
- 标准时间点标签出现。
- 上一时间点快照存在时，链路总结出现。
- 实时失败会明确展示，不伪装成成功。

---

## 最终成功标准

- V3.13 测试通过。
- 全量 `hot_stock_agent/tests` 通过。
- 标准时间点报告可以生成。
- T+1 正确处理周五 -> 周末 -> 周一。
- 盘中报告展示短线情绪和链路总结。
- 漏斗检查解释缺失数据，不伪造置信度。
- 运行状态文件继续被 git 忽略。
