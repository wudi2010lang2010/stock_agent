# V3.11 Intraday Decision Report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a human-readable intraday Markdown report with market context, volume/turnover based observations, and decision-support suggestions.

**Architecture:** Keep the existing intraday JSON path and command interface. Add pure helper functions inside `hot_stock_agent/scripts/run_intraday_check.py` for market assessment, stock assessment, and Markdown rendering so they can be tested without live network calls.

**Tech Stack:** Python, existing Tencent quote client, pytest, Markdown output.

---

### Task 1: Add Pure Assessment Helpers

**Files:**
- Modify: `hot_stock_agent/scripts/run_intraday_check.py`
- Test: `hot_stock_agent/tests/test_v311_intraday_decision_report.py`

- [ ] **Step 1: Write tests for market and stock assessment**

Create tests that call helper functions with fixed dict inputs and assert:

- Weak index environment returns a defensive suggestion.
- Strong stock with positive pct and volume ratio returns a strong-observation bucket.
- Falling stock with negative pct and high volume ratio returns a risk bucket.

- [ ] **Step 2: Implement helper functions**

Add:

- `format_amount(value)`
- `assess_market(indices, stocks)`
- `assess_stock(stock)`

Keep thresholds simple and documented in code.

- [ ] **Step 3: Run focused test**

Run:

`$env:PYTHONPATH='D:\claude_project'; pytest hot_stock_agent/tests/test_v311_intraday_decision_report.py -q`

Expected: pass.

### Task 2: Generate Markdown Report

**Files:**
- Modify: `hot_stock_agent/scripts/run_intraday_check.py`
- Test: `hot_stock_agent/tests/test_v311_intraday_decision_report.py`

- [ ] **Step 1: Write Markdown rendering test**

Assert rendered Markdown contains:

- Title with date and time.
- Market section.
- Strong observation section.
- Risk section.
- Stock code, name, pct, turnover, volume ratio.
- Data quality section.

- [ ] **Step 2: Implement `build_intraday_markdown()`**

The function should:

- Group assessed stocks into strong, risk, and watch buckets.
- Render a compact Markdown table.
- Include clear non-automatic-trading disclaimer.
- Include missing-field count.

- [ ] **Step 3: Run focused test**

Run:

`$env:PYTHONPATH='D:\claude_project'; pytest hot_stock_agent/tests/test_v311_intraday_decision_report.py -q`

Expected: pass.

### Task 3: Wire Into Intraday Script

**Files:**
- Modify: `hot_stock_agent/scripts/run_intraday_check.py`

- [ ] **Step 1: Preserve richer Tencent fields**

When building `stock_snapshot`, include:

- `open`
- `high`
- `low`
- `amount`
- `turnover_rate`
- `volume_ratio`

- [ ] **Step 2: Write Markdown file**

After writing `intraday_HHMM.json`, also write:

`intraday_HHMM.md`

Print its path to terminal.

- [ ] **Step 3: Run real intraday command**

Run:

`$env:PYTHONPATH='D:\claude_project'; python hot_stock_agent/main.py --mode intraday --date 20260515 --time 1030`

Expected:

- `intraday_1030.json` exists.
- `intraday_1030.md` exists.
- Terminal prints both paths.

### Task 4: Final Verification

**Files:**
- No new implementation files.

- [ ] **Step 1: Run full tests**

Run:

`$env:PYTHONPATH='D:\claude_project'; pytest hot_stock_agent/tests -q`

Expected: all tests pass.

- [ ] **Step 2: Review git diff**

Run:

`git diff --stat`

Expected: changes limited to V3.11 docs, intraday script, and new tests.
