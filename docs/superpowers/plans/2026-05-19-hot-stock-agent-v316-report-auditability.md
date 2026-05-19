# Hot Stock Agent V3.16 Report Auditability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:test-driven-development for each task.
> 严格测试先行：每个 Task 先写红灯测试，再写实现代码。

**Goal:** 让报告在任何时间点、任何数据缺失情况下诚实表达"基于什么数据、什么口径、做什么判断、能否用于实盘"。

**Architecture:** 不改候选池、不改评分、不改排名。修改报告生成层和辅助模块。

**Tech Stack:** Python, Pydantic, pytest, zoneinfo.

---

## 文件范围

- 修改：`hot_stock_agent/reports/executability.py`
- 修改：`hot_stock_agent/reports/generator.py`
- 修改：`hot_stock_agent/reports/sector_matcher.py`
- 修改：`hot_stock_agent/reports/funnel_checks.py`
- 修改：`hot_stock_agent/reports/quality_report.py`
- 修改：`hot_stock_agent/context/short_emotion.py`
- 新增：`hot_stock_agent/reports/theme_filter.py`
- 新增测试：`hot_stock_agent/tests/test_v316_report_auditability.py`
- 可能修改：`hot_stock_agent/tests/test_v315_report_executability.py`
- 可能修改：`hot_stock_agent/tests/test_v3_outputs.py`

## 成功标准

- run_phase 四阶段：盘前(<09:15) → 竞价(09:15-09:30) → 盘中补跑(09:30-15:00) → 盘后回放(>=15:00)
- 所有时间判断使用 `Asia/Shanghai` 时区
- 盘后回放 mode 为 `post_market_replay`，报告包含"不可用于当天实盘执行，只能用于复盘验证"
- `short_emotion_snapshot` 包含 `basis_date`、`source`
- 两种口径不一致时报告解释差异
- Top3 候选股含 `sector_membership`（主线候选/套利候选/非主线候选）
- sector_membership 支持 theme_aliases 语义别名
- 黑名单过滤后 `top20_report_input.json` 含 `excluded_theme_tags`
- entry_conditions 不包含黑名单题材
- `data_quality_report.json` 含 `global_data_quality`，有 high/degraded/low 明确判定
- low 时报告不可输出 Top3 执行策略
- `prediction.md` 缺失说明反映真实 collector 缺失
- 三个 JSON 各含 `artifact_role`

---

## Task 1：run_phase 四阶段 + 时区

**Files:** `executability.py`, `generator.py`
**Test:** `test_v316_report_auditability.py`

- [ ] **Step 1: 写红灯测试**
  - `test_premarket_0914_is_normal` — 09:14 前 = 盘前
  - `test_auction_0915_to_0929` — 09:15-09:29 = 竞价阶段
  - `test_auction_0929_not_late_premarket` — 09:29 不等于 盘中补跑
  - `test_late_premarket_0930` — 09:30 = 盘中补跑
  - `test_post_market_1500` — 15:00 = 盘后回放
  - `test_timezone_is_asia_shanghai` — 时区验证
- [ ] **Step 2: 修改 `build_run_phase`** — 使用 `zoneinfo.ZoneInfo("Asia/Shanghai")`，四个时间边界
- [ ] **Step 3: 修改 `resolve_report_mode`** — 竞价返回 `auction`，盘后返回 `post_market_replay`
- [ ] **Step 4: 修改 `_write_markdown_report`** — 竞价标题和警告语

## Task 2：情绪双口径

**Files:** `short_emotion.py`, `generator.py`
**Test:** `test_v316_report_auditability.py`

- [ ] **Step 1: 写测试** — 覆盖 `basis_date`/`source` 字段存在和默认值
- [ ] **Step 2: 修改 `build_short_emotion_snapshot`** — 已完成（保留现有改动）
- [ ] **Step 3: 修改 `_write_markdown_report`** — 双口径展示

## Task 3：主线板块归属 + theme_aliases

**Files:** `sector_matcher.py`, `executability.py`, `generator.py`
**Test:** `test_v316_report_auditability.py`

- [ ] **Step 1: 写测试**
  - `test_classify_sector_membership_main` — 直接匹配
  - `test_classify_sector_membership_alias` — 别名匹配（如 云办公 ↔ 在线办公）
  - `test_classify_sector_membership_related` — 关键词交集
  - `test_classify_sector_membership_unrelated` — 无关联
- [ ] **Step 2: 实现 `THEME_ALIASES` + `_resolve_theme_alias`** — 在 `sector_matcher.py`
- [ ] **Step 3: 修改 `classify_sector_membership`** — 别名感知匹配
- [ ] **Step 4: 修改 `_write_markdown_report`** — Top3 显示 sector_membership 标签

## Task 4：题材黑名单 + excluded_theme_tags

**Files:** `theme_filter.py`, `sector_matcher.py`, `executability.py`, `generator.py`
**Test:** `test_v316_report_auditability.py`

- [ ] **Step 1: 写测试**
  - `test_excluded_theme_tags_not_empty`
  - `test_filter_theme_tags_removes_excluded`
  - `test_excluded_theme_tags_in_output` — 输出 JSON 含 excluded_theme_tags
- [ ] **Step 2: 创建 `theme_filter.py`** — 已完成
- [ ] **Step 3: 修改 `match_sector_theme`** — 匹配前过滤黑名单
- [ ] **Step 4: 修改 `_select_execution_theme`** — 过滤黑名单
- [ ] **Step 5: 修改 `_to_report_prediction`** — 增加 `excluded_theme_tags`

## Task 5：全局数据质量判定

**Files:** `quality_report.py`, `generator.py`
**Test:** `test_v316_report_auditability.py`

- [ ] **Step 1: 写测试**
  - `test_global_data_quality_high` — 核心数据齐全
  - `test_global_data_quality_degraded` — dc_hot缺失
  - `test_global_data_quality_low` — market_context/daily_basic缺失
  - `test_low_quality_suppresses_top3_strategy` — low时不输出执行策略
- [ ] **Step 2: 修改 `build_quality_report`** — 加 `global_data_quality` 判定
- [ ] **Step 3: 修改 `_write_markdown_report`** — 缺失说明使用真实数据

## Task 6：产物角色

**Files:** `generator.py`
**Test:** `test_v316_report_auditability.py`

- [ ] **Step 1: 写测试** — 三个文件各验证 artifact_role
- [ ] **Step 2: 修改 `generate_outputs`** — 三文件加 `artifact_role`
