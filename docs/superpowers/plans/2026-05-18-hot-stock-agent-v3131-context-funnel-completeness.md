# Hot Stock Agent V3.13.1 Context Funnel Completeness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 修复 V3.13 真实交易日验收暴露的短线情绪字段、板块确认和盘中漏斗缺失问题。

**Architecture:** 先补模型和纯函数，再接入采集器和报告层。盘中实时行情保留实时字段，并合并盘前候选股元数据用于解释，不改变候选池排序和评分权重。

**Tech Stack:** Python、Pydantic、pandas、pytest、现有 Tushare/iwencai/Tencent 数据封装。

---

## 文件范围

- 修改：`hot_stock_agent/models/state.py`
- 修改：`hot_stock_agent/agents/collectors/market_context.py`
- 新建：`hot_stock_agent/reports/sector_matcher.py`
- 修改：`hot_stock_agent/reports/funnel_checks.py`
- 修改：`hot_stock_agent/context/short_emotion.py`
- 修改：`hot_stock_agent/scripts/run_intraday_check.py`
- 测试：`hot_stock_agent/tests/test_v3131_market_context_emotion.py`
- 测试：`hot_stock_agent/tests/test_v3131_sector_funnel.py`
- 测试：`hot_stock_agent/tests/test_v3131_intraday_metadata_merge.py`

## 任务 1：补齐 MarketContext 短线情绪字段

- [x] 写红灯测试：`test_v3131_market_context_emotion.py`，构造 daily 和 limit_list 数据，断言 `limit_up_count`、`limit_down_count`、`advance_rate`、`blow_up_rate`、`money_loss_effect` 有值。
- [x] 运行测试确认失败。
- [x] 在 `MarketContext` 增加短线情绪字段。
- [x] 修改 `market_context.collect()`，从 `daily_all` 和 `limit_all` 填充字段，并生成高位反馈、亏钱效应、题材持续性。
- [x] 运行聚焦测试和旧 market_context 测试。

## 任务 2：板块/题材匹配

- [x] 写红灯测试：`test_v3131_sector_funnel.py`，覆盖直接板块匹配、题材文本相关、字段缺失三种情况。
- [x] 运行测试确认失败。
- [x] 新建 `sector_matcher.py`，实现 `match_sector_theme()`。
- [x] 修改 `funnel_checks.py` 使用板块匹配 helper。
- [x] 运行聚焦测试。

## 任务 3：盘中合并盘前元数据

- [x] 写红灯测试：`test_v3131_intraday_metadata_merge.py`，断言实时行情合并盘前 `dimensions`、`sector_name`、`risk_level` 后，实时价格字段不被覆盖。
- [x] 运行测试确认失败。
- [x] 在 `run_intraday_check.py` 增加 `build_premarket_stock_map()` 和 `merge_premarket_metadata()`。
- [x] 在生成 `stock_snapshot` 时合并盘前元数据。
- [x] 运行盘中报告测试。

## 任务 4：漏斗实时触发增强

- [x] 扩展 `test_v3131_sector_funnel.py`，覆盖没有盘前维度分但有盘中量价字段时的技术/资金判断。
- [x] 运行测试确认失败。
- [x] 修改 `funnel_checks.py`，让 `technical_trigger` 和 `capital_confirmed` 支持盘中量价 fallback。
- [x] 运行聚焦测试。

## 任务 5：补齐报告链路里的个股题材标签

- [x] 写红灯测试：`aggregate_ranks()` 应从 `raw.ths_reason_tags` 和 `concept_detail_map` 输出 `concept_tags`，并从 `raw.sector_name` 提升顶层 `sector_name`。
- [x] 写红灯测试：`generate_outputs()` 应把 `concept_tags` 写入 `top20_report_input.json`，但仍不泄露 `raw` 明细字段。
- [x] 写红灯测试：`merge_premarket_metadata()` 应在盘中继承 `concept_tags`。
- [x] 修改 `rank_aggregator.py`、`generator.py`、`run_intraday_check.py`，只做字段传递，不改评分和排序。
- [x] 运行聚焦测试确认通过。

## 任务 6：盘中漏斗传入盘前主线板块

- [x] 写红灯测试：`build_intraday_markdown()` 在传入 `premarket_market_context.top_sector_name` 时，漏斗不应再缺 `sector_confirmed`。
- [x] 修改 `build_intraday_markdown()` 支持盘前市场上下文，并在 `main()` 从 `top20_report_input.json` 传入 `market_context`。
- [x] 运行聚焦测试确认通过。

## 任务 7：最终验证

- [x] 运行：`pytest hot_stock_agent/tests/test_v3131_market_context_emotion.py hot_stock_agent/tests/test_v3131_sector_funnel.py hot_stock_agent/tests/test_v3131_intraday_metadata_merge.py -q`
- [x] 运行：`pytest hot_stock_agent/tests -q`
- [x] 运行真实流程验证：

```powershell
python hot_stock_agent/main.py --mode pre_market --date 20260518 --force --output-suffix v3131_verify --news-cutoff "2026-05-18 08:30:00"
python hot_stock_agent/main.py --mode intraday --date 20260518 --time 1330
python hot_stock_agent/main.py --mode intraday --date 20260518 --time 1430
python hot_stock_agent/main.py --mode review --date 20260518
```

- [x] 抽查报告：盘前短线情绪缺失字段减少；盘中不再大面积同时缺 `sector_confirmed,technical_trigger,capital_confirmed`。
