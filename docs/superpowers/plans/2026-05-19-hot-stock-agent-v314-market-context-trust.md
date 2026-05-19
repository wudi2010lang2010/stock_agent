# Hot Stock Agent V3.14 MarketContext Trust Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 修复盘前 MarketContext 日期基准和缺数据硬判问题，让市场环境、短线情绪、资金潮汐通过统一市场许可输出。

**Architecture:** 先给 `MarketContext` 增加数据基准、质量、许可字段，再让盘前采集器用上一交易日作为日线基准。最后新增市场许可仲裁函数，并让报告读取统一结论，避免 “主升 + 退潮 + 强亏钱效应” 同时指导交易。

**Tech Stack:** Python、Pydantic、pytest、现有 Tushare/同花顺/腾讯数据封装。

---

## 文件范围

- 修改：`hot_stock_agent/models/state.py`
- 修改：`hot_stock_agent/agents/supervisor.py`
- 修改：`hot_stock_agent/agents/collectors/market_context.py`
- 新增：`hot_stock_agent/context/market_permission.py`
- 修改：`hot_stock_agent/context/short_emotion.py`
- 修改：`hot_stock_agent/reports/generator.py`
- 测试：`hot_stock_agent/tests/test_v314_market_context_basis.py`
- 测试：`hot_stock_agent/tests/test_v314_market_permission.py`
- 测试：`hot_stock_agent/tests/test_v314_premarket_market_context.py`

## 任务 1：MarketContext 增加数据基准和质量字段

- [x] 写红灯测试：`test_v314_market_context_basis.py`

```python
from hot_stock_agent.models.state import MarketContext


def test_market_context_has_basis_quality_and_permission_defaults():
    ctx = MarketContext(trade_date="20260519")

    assert ctx.data_basis_date == "20260519"
    assert ctx.data_basis_label == ""
    assert ctx.breadth_available is False
    assert ctx.daily_info_available is False
    assert ctx.limit_stats_available is False
    assert ctx.sector_available is False
    assert ctx.market_context_quality == "low"
    assert ctx.market_context_warnings == []
    assert ctx.market_permission == "数据不足"
    assert ctx.market_permission_reason == ""
```

- [x] 运行红灯测试：

```powershell
$env:PYTHONPATH='D:/claude_project'; pytest hot_stock_agent/tests/test_v314_market_context_basis.py -q
```

预期：失败，字段尚不存在。

- [x] 修改 `hot_stock_agent/models/state.py` 的 `MarketContext`：

```python
class MarketContext(BaseModel):
    trade_date: str
    data_basis_date: str = ""
    data_basis_label: str = ""
    breadth_available: bool = False
    daily_info_available: bool = False
    limit_stats_available: bool = False
    sector_available: bool = False
    market_context_quality: str = "low"
    market_context_warnings: List[str] = Field(default_factory=list)
    market_permission: str = "数据不足"
    market_permission_reason: str = ""
    ...
```

用 Pydantic 校验器让 `data_basis_date` 在未显式传入时默认等于 `trade_date`。显式传入 `basis_date` 时必须保留调用方给定值。

- [x] 运行测试确认通过。

## 任务 2：MarketContext 采集器区分真实 0 和缺失

- [x] 写红灯测试：`test_v314_market_context_basis.py`

```python
import pandas as pd

from hot_stock_agent.agents.collectors import market_context


def test_market_context_marks_missing_breadth_as_data_insufficient(monkeypatch):
    monkeypatch.setattr(market_context.tc, "get_daily_info", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_daily", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_limit_list_d_all", lambda trade_date: None)
    monkeypatch.setattr(market_context.tc, "get_index_daily", lambda code, trade_date: None)
    monkeypatch.setattr(
        "hot_stock_agent.utils.iwencai_client.get_top_sectors",
        lambda top_n: [{"name": "高压氧舱", "pct_change": 3.2}],
    )

    ctx = market_context.collect([], "20260519", north_flow={})

    assert ctx.breadth_available is False
    assert ctx.daily_info_available is False
    assert ctx.limit_stats_available is False
    assert ctx.sector_available is True
    assert ctx.sentiment == "数据不足"
    assert ctx.market_context_quality == "low"
    assert "涨跌家数缺失" in ctx.market_context_warnings
```

- [x] 运行红灯测试，预期失败。

- [x] 修改 `hot_stock_agent/agents/collectors/market_context.py`：

  - `get_daily_info()` 有非空数据时设置 `daily_info_available=True`。
  - `daily_info.amount` 保持亿元口径，并优先用 `SH_A + SZ_MARKET` 计算两市成交额，避免重复累加和二次除以 `1e8`。
  - `get_daily()` 有非空数据且含 `pct_chg` 时设置 `breadth_available=True`。
  - `get_limit_list_d_all()` 有非空数据时设置 `limit_stats_available=True`。
  - `get_top_sectors()` 或 `dc_concept` 有主线板块时设置 `sector_available=True`。
  - 在 `_finalize_quality(ctx)` 中统一设置：

```python
def _finalize_quality(ctx: MarketContext) -> None:
    warnings = []
    if not ctx.breadth_available:
        warnings.append("涨跌家数缺失")
    if not ctx.daily_info_available:
        warnings.append("成交额缺失")
    if not ctx.limit_stats_available:
        warnings.append("涨跌停与连板数据缺失")
    if not ctx.sector_available:
        warnings.append("主线板块缺失")
    ctx.market_context_warnings = warnings
    if ctx.breadth_available and ctx.daily_info_available and ctx.limit_stats_available:
        ctx.market_context_quality = "high"
    elif ctx.breadth_available or (ctx.daily_info_available and ctx.limit_stats_available):
        ctx.market_context_quality = "medium"
    else:
        ctx.market_context_quality = "low"
```

只拿到板块数据不能把质量升为 `medium`。板块只作为解释补充，不足以支撑市场环境判断。

- [x] 修改情绪判断：

```python
if not ctx.breadth_available:
    ctx.sentiment = "数据不足"
elif ctx.up_down_ratio >= 2.0:
    ctx.sentiment = "强势"
elif ctx.up_down_ratio >= 1.0:
    ctx.sentiment = "中性"
else:
    ctx.sentiment = "弱势"
```

- [x] 修改亏钱效应与题材持续性：

```python
if ctx.breadth_available or ctx.limit_stats_available:
    ctx.money_loss_effect = _describe_money_loss_effect(ctx.advance_rate, ctx.limit_down_count, ctx.up_down_ratio)
else:
    ctx.money_loss_effect = "待确认"
ctx.theme_persistence = _describe_theme_persistence(ctx.top_sector_name, ctx.top_sector_pct, ctx.sentiment)
```

- [x] 运行测试确认通过。

## 任务 3：盘前采集 MarketContext 使用上一交易日作为日线基准

- [x] 写红灯测试：`test_v314_premarket_market_context.py`

```python
from hot_stock_agent.agents import supervisor


def test_collect_market_context_uses_prev_date_for_premarket_basis(monkeypatch):
    captured = {}

    def fake_collect(pool, trade_date, north_flow=None):
        captured["trade_date"] = trade_date
        from hot_stock_agent.models.state import MarketContext
        return MarketContext(trade_date="20260519", data_basis_date=trade_date)

    monkeypatch.setattr(
        "hot_stock_agent.agents.collectors.market_context.collect",
        fake_collect,
    )

    result = supervisor._collect_market_context(
        ["000001.SZ"],
        "20260519",
        "20260518",
        "20260515",
        north_flow={},
        basis_date="20260518",
        basis_label="上一交易日收盘",
    )

    assert captured["trade_date"] == "20260518"
    assert result.data_basis_date == "20260518"
```

- [x] 运行红灯测试，预期失败，因为 `_collect_market_context()` 还不支持 `basis_date`。

- [x] 修改 `hot_stock_agent/agents/supervisor.py`：

  - `run_collectors()` 增加可选参数 `market_context_basis_date=None`、`market_context_basis_label=""`。
  - 当 collector 名称为 `market_context` 时，把 basis 传给 `_collect_market_context()`。
  - `_collect_market_context()` 签名增加：

```python
def _collect_market_context(pool, trade_date, prev_date, prev_date2, north_flow=None, basis_date=None, basis_label=""):
    from .collectors.market_context import collect
    ctx = collect(pool, basis_date or trade_date, north_flow=north_flow)
    ctx.trade_date = trade_date
    ctx.data_basis_date = basis_date or trade_date
    ctx.data_basis_label = basis_label
    return ctx
```

- [x] 修改 `hot_stock_agent/scripts/run_premarket.py`：

```python
collector_results = run_collectors(
    candidates,
    trade_date,
    prev_date,
    prev_date2,
    include_concept=False,
    market_context_basis_date=prev_date,
    market_context_basis_label="上一交易日收盘",
)
```

- [x] 运行测试确认通过。

## 任务 4：统一市场许可仲裁

- [x] 新建红灯测试：`test_v314_market_permission.py`

```python
from hot_stock_agent.context.market_permission import resolve_market_permission
from hot_stock_agent.models.state import MarketContext


def test_permission_is_data_insufficient_when_market_quality_low():
    ctx = MarketContext(trade_date="20260519", market_context_quality="low")
    result = resolve_market_permission(ctx, {"cycle": "主升"}, {"phase": "涨潮"})

    assert result["permission"] == "数据不足"
    assert "市场数据质量低" in result["reason"]


def test_retreat_tide_caps_permission_even_when_cycle_is_main_rise():
    ctx = MarketContext(
        trade_date="20260519",
        market_context_quality="high",
        sentiment="中性",
        money_loss_effect="中",
    )
    result = resolve_market_permission(ctx, {"cycle": "主升"}, {"phase": "退潮"})

    assert result["permission"] == "只观察"
    assert "资金潮汐退潮" in result["reason"]


def test_strong_money_loss_caps_permission_to_watch_only():
    ctx = MarketContext(
        trade_date="20260519",
        market_context_quality="high",
        sentiment="强势",
        money_loss_effect="强",
    )
    result = resolve_market_permission(ctx, {"cycle": "主升"}, {"phase": "涨潮"})

    assert result["permission"] == "只观察"
    assert "亏钱效应强" in result["reason"]


def test_freezing_tide_blocks_new_positions():
    ctx = MarketContext(
        trade_date="20260519",
        market_context_quality="high",
        sentiment="中性",
        money_loss_effect="中",
    )
    result = resolve_market_permission(ctx, {"cycle": "主升"}, {"phase": "冰点"})

    assert result["permission"] == "禁开新仓"
    assert "冰点" in result["reason"]
```

- [x] 运行红灯测试，预期失败，因为模块尚不存在。

- [x] 新建 `hot_stock_agent/context/market_permission.py`：

```python
def resolve_market_permission(market_context, cycle_state=None, capital_tide=None) -> dict:
    cycle = (cycle_state or {}).get("cycle", "")
    phase = (capital_tide or {}).get("phase", "")
    quality = getattr(market_context, "market_context_quality", "low")
    sentiment = str(getattr(market_context, "sentiment", "") or "")
    money_loss = str(getattr(market_context, "money_loss_effect", "") or "")

    if quality == "low":
        return {"permission": "数据不足", "reason": "市场数据质量低，禁止输出确定性市场判断。"}
    if phase == "冰点":
        return {"permission": "禁开新仓", "reason": f"资金潮汐冰点，即使短线周期为{cycle or '未知'}，也禁止新开仓。"}
    if phase == "退潮":
        return {"permission": "只观察", "reason": f"资金潮汐退潮，即使短线周期为{cycle or '未知'}，也不允许激进开仓。"}
    if money_loss == "强":
        return {"permission": "只观察", "reason": "亏钱效应强，优先防守。"}
    if "弱" in sentiment:
        return {"permission": "低仓试错", "reason": "市场情绪偏弱，只允许低仓试错。"}
    if cycle in ("启动", "主升", "修复") and phase in ("涨潮", "回流"):
        return {"permission": "可进攻", "reason": f"短线周期{cycle}且资金潮汐{phase}，允许进攻但仍需盘中确认。"}
    return {"permission": "低仓试错", "reason": "市场条件未形成强一致，只能低仓试错。"}
```

- [x] 运行测试确认通过。

## 任务 5：把市场许可写入盘前上下文和报告

- [x] 写红灯测试：`test_v314_market_permission.py`

```python
from hot_stock_agent.context.market_permission import apply_market_permission_to_context
from hot_stock_agent.models.state import MarketContext


def test_apply_market_permission_writes_fields_to_context():
    ctx = MarketContext(
        trade_date="20260519",
        market_context_quality="high",
        sentiment="中性",
        money_loss_effect="中",
    )

    apply_market_permission_to_context(ctx, {"cycle": "主升"}, {"phase": "退潮"})

    assert ctx.market_permission == "只观察"
    assert "退潮" in ctx.market_permission_reason
```

- [x] 实现 `apply_market_permission_to_context()`：

```python
def apply_market_permission_to_context(market_context, cycle_state=None, capital_tide=None):
    result = resolve_market_permission(market_context, cycle_state, capital_tide)
    market_context.market_permission = result["permission"]
    market_context.market_permission_reason = result["reason"]
    return market_context
```

- [x] 修改 `run_premarket.py`：

  - 在 `overnight_context = apply_capital_tide_to_context(...)` 之后，调用：

```python
from hot_stock_agent.context.market_permission import apply_market_permission_to_context
market_ctx = collector_results.get("market_context")
apply_market_permission_to_context(
    market_ctx,
    {"cycle": cycle, "defense_mode": defense_mode},
    overnight_context.get("capital_tide", {}),
)
```

  - 注意 `cycle` 当前在代码中较晚读取，需要把 `cycle_data` 读取提前到 `apply_capital_tide_to_context()` 之前，或在读取后再调用市场许可。

- [x] 修改 `reports/generator.py`：

  - 大盘段增加：

```python
f"- 数据基准：{getattr(market_context, 'data_basis_date', reference_date)} {getattr(market_context, 'data_basis_label', '')}",
f"- 数据质量：{getattr(market_context, 'market_context_quality', 'low')}；缺失说明：{_warnings_text(market_context)}",
f"- 市场许可：{getattr(market_context, 'market_permission', '数据不足')}；{getattr(market_context, 'market_permission_reason', '')}",
```

  - `_market_permission_text()` 改为优先读取 `market_context.market_permission`，不再自己重新判断。

- [x] 运行聚焦测试确认通过。

## 任务 6：最终验证

- [x] 运行新增测试：

```powershell
$env:PYTHONPATH='D:/claude_project'; pytest hot_stock_agent/tests/test_v314_market_context_basis.py hot_stock_agent/tests/test_v314_market_permission.py hot_stock_agent/tests/test_v314_premarket_market_context.py -q
```

- [x] 运行相关旧测试：

```powershell
$env:PYTHONPATH='D:/claude_project'; pytest hot_stock_agent/tests/test_v3131_market_context_emotion.py hot_stock_agent/tests/test_v3_outputs.py -q
```

- [x] 运行全量测试：

```powershell
$env:PYTHONPATH='D:/claude_project'; pytest hot_stock_agent/tests -q
```

- [x] 真实流程验证：

```powershell
$env:PYTHONPATH='D:/claude_project'; python hot_stock_agent/main.py --mode pre_market --date 20260519 --force --output-suffix v314_verify --news-cutoff "2026-05-19 08:30:00"
```

- [x] 抽查：

```powershell
Select-String -LiteralPath D:/claude_project/hot_stock_agent/output/reports/20260519_v314_verify/prediction.md -Encoding UTF8 -Pattern '数据基准|数据质量|市场许可|市场情绪|涨停/跌停|缺失字段'
```

期望：

- `数据基准` 显示 `20260518 上一交易日收盘`。
- 如果上一交易日数据可用，不再出现全 0 还硬判弱势。
- 如果关键字段缺失，`市场许可` 为 `数据不足`，报告不说“短线支持开仓”。
