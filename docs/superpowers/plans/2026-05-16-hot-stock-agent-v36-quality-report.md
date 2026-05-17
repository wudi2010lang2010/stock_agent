# Hot Stock Agent V3.6 数据质量与耗时报告 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 每次盘前运行生成结构化数据质量与耗时报告，帮助判断预测结果可信度。

**Architecture:** 新增独立 `quality_report.py` 模块，从现有运行结果和本地缓存中汇总质量信息；`run_premarket.py` 只负责记录阶段耗时并调用报告生成。

**Tech Stack:** Python、JSON、Markdown、pytest。

---

## 文件结构

- Create: `hot_stock_agent/reports/quality_report.py`
- Modify: `hot_stock_agent/scripts/run_premarket.py`
- Test: `hot_stock_agent/tests/test_v36_quality_report.py`

## Task 1: 质量报告模块

**Files:**
- Create: `hot_stock_agent/reports/quality_report.py`
- Test: `hot_stock_agent/tests/test_v36_quality_report.py`

- [ ] **Step 1: 写报告输出测试**

测试应构造最小输入，调用 `write_quality_report()`，断言生成 JSON 和 MD。

- [ ] **Step 2: 实现 `build_quality_report()`**

输入：

- `trade_date`
- `stage_timings`
- `candidate_result`
- `collector_results`
- `overnight_context`
- `predictions`

输出 dict：

- `generated_at`
- `trade_date`
- `total_elapsed_seconds`
- `candidate_count`
- `refine_pool_size`
- `stage_timings`
- `collector_data`
- `concept_detail`
- `top20_quality`
- `risks`

- [ ] **Step 3: 实现 `write_quality_report()`**

写入：

- `data_quality_report.json`
- `data_quality_report.md`

## Task 2: 概念空缓存统计

**Files:**
- Modify: `hot_stock_agent/reports/quality_report.py`
- Test: `hot_stock_agent/tests/test_v36_quality_report.py`

- [ ] **Step 1: 写空概念统计测试**

创建一个临时空概念 JSON，断言报告能识别 `empty_concept_codes`。

- [ ] **Step 2: 实现 `_inspect_concept_cache()`**

对精查池 codes 检查：

- 有文件且 `meta.empty == true`：空概念。
- 有文件且 rows 非空：概念明细可用。
- 无文件：缺失。

## Task 3: 盘前流程接入

**Files:**
- Modify: `hot_stock_agent/scripts/run_premarket.py`

- [ ] **Step 1: 增加耗时记录**

使用 `time.perf_counter()` 记录大阶段耗时：

- candidate_pool
- collectors
- concept_light
- first_scoring
- concept_refine
- second_scoring
- conflict_detection
- report_generation

- [ ] **Step 2: 调用 `write_quality_report()`**

在 `generate_outputs()` 后调用。

## Task 4: 验证

- [ ] **Step 1: 跑 V3.6 测试**

Run: `python -m pytest hot_stock_agent/tests/test_v36_quality_report.py -v`

- [ ] **Step 2: 跑全量测试**

Run: `python -m pytest hot_stock_agent -v`

- [ ] **Step 3: 跑真实盘前流程**

Run:

```powershell
python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v36_quality_report_verify
```

验证：

- `data_quality_report.json` 存在。
- `data_quality_report.md` 存在。
- Top20 数量正常。
- 报告包含阶段耗时、空概念股票、Top20 数据质量。

- [ ] **Step 4: 写回执行记录**

把测试结果、真实运行耗时和报告文件路径写回本计划。

## 执行记录

### 2026-05-16 修复旧缓存格式兼容

真实运行 `v36_quality_report_verify` 时，质量报告阶段发现阻塞问题：

- 报错位置：`hot_stock_agent/reports/quality_report.py::_inspect_concept_cache()`
- 报错原因：部分历史 `concept_detail/*.json` 文件是旧格式，JSON 顶层为 list，质量报告按 dict 调用 `payload.get(...)`，导致 `AttributeError: 'list' object has no attribute 'get'`。
- 修复方式：兼容旧格式 `[{"meta": ..., "rows": ...}]`，读取时自动取第一个 dict；如果仍不是 dict，则按缺失缓存处理。
- 回归测试：新增 `test_quality_report_accepts_legacy_list_wrapped_concept_cache`。

### 2026-05-16 验证结果

- V3.6 单测：`python -m pytest hot_stock_agent/tests/test_v36_quality_report.py -v`，结果 `3 passed`。
- 全量测试：`python -m pytest hot_stock_agent -v`，结果 `74 passed`。
- 真实流程：`python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v36_quality_report_verify2`。
- 实际外部计时：约 `78.3` 秒。
- 程序内部总耗时：`76.73` 秒。
- 输出目录：`hot_stock_agent/output/reports/20260515_v36_quality_report_verify2`。
- 已生成质量报告：`data_quality_report.json`、`data_quality_report.md`。

质量报告关键指标：

- 候选池数量：`172`。
- 精查池数量：`50`。
- 概念明细可用：`37`。
- 概念明细空结果：`13`。
- 概念明细缺失：`0`。
- Top20 质量记录：`20`。
- 中风险数量：`9`。
- 高风险数量：`0`。

阶段耗时：

- `candidate_pool`: `17.33` 秒。
- `collectors`: `40.26` 秒。
- `concept_light`: `5.15` 秒。
- `first_scoring`: `3.17` 秒。
- `concept_refine`: `5.51` 秒。
- `second_scoring`: `0.15` 秒。
- `conflict_detection`: `0.74` 秒。
- `report_generation`: `0.04` 秒。
