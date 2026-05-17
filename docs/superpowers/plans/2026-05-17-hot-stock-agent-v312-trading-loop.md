# V3.12 Trading Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the V3.12 trading loop: real trade ledger, position state, T+1 discipline, -5% loss guard, unified report logic, and real-trade win-rate statistics.

**Architecture:** Implement in small layers. First add pure data models and ledger functions that do not depend on live market data. Then wire CLI commands for user buy/sell registration. Finally let intraday/review reports read positions and apply discipline rules. Keep candidate scoring and trading weights unchanged.

**Tech Stack:** Python, JSON state files under `hot_stock_agent/state/`, existing script entrypoints, pytest.

---

## Scope And Phase Order

V3.12 should not be delivered as one large patch. The safe order is:

1. Trade ledger core.
2. CLI buy/sell registration.
3. Position and T+1 risk view.
4. Intraday report integration.
5. Review statistics and report unification.

The first implementation should stop after phase 2 or phase 3 if the diff becomes large.

## Files

- Create: `hot_stock_agent/trading/__init__.py`
- Create: `hot_stock_agent/trading/ledger.py`
- Create: `hot_stock_agent/trading/discipline.py`
- Create: `hot_stock_agent/tests/test_v312_trade_ledger.py`
- Create: `hot_stock_agent/tests/test_v312_trade_discipline.py`
- Modify: `hot_stock_agent/main.py`
- Modify: `hot_stock_agent/scripts/run_intraday_check.py`
- Modify: `hot_stock_agent/scripts/run_premarket.py`
- Modify: `hot_stock_agent/scripts/run_backtest.py` only if review metrics need ledger statistics.
- Modify: `hot_stock_agent/utils/state_manager.py` only if a shared JSON helper is needed.
- Store runtime ledger data in ignored state files, for example `hot_stock_agent/state/trades.json`.

Do not modify scoring weights, candidate pool strategy, or automatic trading behavior.

---

## Task 1: Trade Ledger Core

**Files:**
- Create: `hot_stock_agent/trading/__init__.py`
- Create: `hot_stock_agent/trading/ledger.py`
- Test: `hot_stock_agent/tests/test_v312_trade_ledger.py`

- [x] **Step 1: Write tests for buy registration**

Test that `record_buy()` creates an open trade with:

- `trade_id`
- `ts_code`
- `name`
- `buy_price`
- `quantity`
- `buy_time`
- `status = "open"`
- `stop_loss_pct = -5.0`
- `source_reports`
- `strategy_tags`

Run:

`$env:PYTHONPATH='D:\claude_project'; pytest hot_stock_agent/tests/test_v312_trade_ledger.py -q`

Expected: fail because module does not exist.

- [x] **Step 2: Implement JSON ledger functions**

Implement:

```python
def load_ledger(path: Path) -> dict:
    ...

def save_ledger(path: Path, ledger: dict) -> None:
    ...

def record_buy(path: Path, *, ts_code: str, name: str, price: float, quantity: int, buy_time: str, reason: str = "", strategy_tags: list[str] | None = None, source_reports: dict | None = None) -> dict:
    ...
```

Use deterministic `trade_id` format:

`YYYYMMDDHHMMSS-TS_CODE-N`

where `N` is the sequence number for that timestamp/code.

- [x] **Step 3: Run ledger tests**

Run:

`$env:PYTHONPATH='D:\claude_project'; pytest hot_stock_agent/tests/test_v312_trade_ledger.py -q`

Expected: pass.

---

## Task 2: Sell Registration And Real Trade Statistics

**Files:**
- Modify: `hot_stock_agent/trading/ledger.py`
- Test: `hot_stock_agent/tests/test_v312_trade_ledger.py`

- [x] **Step 1: Write tests for sell registration**

Create a ledger with one open trade. Sell part or all of it. Assert:

- realized quantity is recorded.
- remaining quantity is reduced.
- trade closes when remaining quantity is zero.
- realized PnL and return percent are calculated.

- [x] **Step 2: Implement sell logic**

Implement:

```python
def record_sell(path: Path, *, trade_id: str, price: float, quantity: int, sell_time: str, reason: str = "") -> dict:
    ...

def summarize_closed_trades(ledger: dict, limit: int | None = None) -> dict:
    ...
```

Statistics must include:

- total closed trades
- wins
- losses
- win rate
- average return percent
- max gain percent
- max loss percent
- cumulative realized PnL

- [x] **Step 3: Run ledger tests**

Run:

`$env:PYTHONPATH='D:\claude_project'; pytest hot_stock_agent/tests/test_v312_trade_ledger.py -q`

Expected: pass.

---

## Task 3: Discipline And T+1 Rules

**Files:**
- Create: `hot_stock_agent/trading/discipline.py`
- Test: `hot_stock_agent/tests/test_v312_trade_discipline.py`

- [x] **Step 1: Write discipline tests**

Test cases:

- floating loss at `-3%` returns warning.
- floating loss at `-4%` returns strong risk.
- floating loss at `-5%` returns discipline stop.
- same-day buy returns `can_sell = False`.
- next trading day returns `can_sell = True`.

- [x] **Step 2: Implement discipline functions**

Implement:

```python
def calc_return_pct(cost: float, current: float) -> float:
    ...

def evaluate_loss_guard(cost: float, current: float) -> dict:
    ...

def can_sell_t1(buy_date: str, current_date: str) -> bool:
    ...

def evaluate_position(trade: dict, current_price: float, current_date: str) -> dict:
    ...
```

For the first version, `can_sell_t1()` can use date string comparison and treat any later date as sellable. Later versions can use exchange calendar.

- [x] **Step 3: Run discipline tests**

Run:

`$env:PYTHONPATH='D:\claude_project'; pytest hot_stock_agent/tests/test_v312_trade_discipline.py -q`

Expected: pass.

---

## Task 4: CLI Buy/Sell Entry Points

**Files:**
- Modify: `hot_stock_agent/main.py`
- Test: add CLI-light tests if current test style supports invoking parser; otherwise test ledger functions only and manually run commands.

- [x] **Step 1: Extend CLI modes**

Add modes:

- `buy`
- `sell`
- `positions`

Arguments:

- `--code`
- `--name`
- `--price`
- `--quantity`
- `--reason`
- `--trade-id`

Example commands:

```powershell
python hot_stock_agent/main.py --mode buy --code 601678.SH --name 滨化股份 --price 5.81 --quantity 1000 --reason "Top3 低仓试错"
python hot_stock_agent/main.py --mode sell --trade-id 20260515103000-601678.SH-1 --price 6.05 --quantity 1000 --reason "纪律止盈"
python hot_stock_agent/main.py --mode positions
```

- [x] **Step 2: Wire CLI to ledger**

Use `settings.STATE_DIR / "trades.json"` as default ledger path. This file is runtime state and must remain ignored by git.

- [x] **Step 3: Manual command verification**

Run the buy, positions, sell commands on a temporary ledger path if possible, or reset the state file after manual verification only with explicit user approval. Prefer tests with temporary paths.

---

## Task 5: Intraday Report Reads Positions

**Files:**
- Modify: `hot_stock_agent/scripts/run_intraday_check.py`
- Test: extend `hot_stock_agent/tests/test_v311_intraday_decision_report.py` or create `test_v312_intraday_positions.py`

- [x] **Step 1: Add tests for held vs unheld wording**

Given:

- one stock in open positions
- one stock not held

Assert Markdown distinguishes:

- `已持仓处理`
- `未持仓观察`
- `T+1 不可卖`
- `距离 -5% 纪律线`

- [x] **Step 2: Load open positions in intraday script**

Read `trades.json`. Match open trades by `ts_code`. Add position info into stock assessment.

- [x] **Step 3: Apply discipline output**

For held stocks, include:

- cost
- current price
- floating return
- can sell today
- loss guard status
- action suggestion

For unheld stocks, keep new-open-position wording and T+1 risk warning.

---

## Task 6: Premarket Report Top3/Top10 Language

**Files:**
- Modify: `hot_stock_agent/reports/generator.py`
- Modify: `hot_stock_agent/scripts/run_premarket.py` only if report input needs new labels.
- Test: add report rendering tests if existing report functions are easy to call.

- [ ] **Step 1: Add funnel explanation to premarket output**

Premarket output must explain the candidate funnel:

1. 大盘允许
2. 短线情绪支持
3. 主线板块确认
4. 活跃股过滤
5. 技术启动确认
6. 资金确认
7. 风控过滤
8. Top3/Top10 输出

The report should not claim unavailable data. If a funnel layer lacks reliable data, print `待完善` or `数据缺失，降低置信度`.

- [ ] **Step 2: Add Top3 and Top4-10 labels**

Report language:

- Top1-3: 核心候选
- Top4-10: 备选观察
- Do not present Top10 as a buy list.

- [ ] **Step 3: Add report sections**

Premarket Markdown order:

1. 大盘
2. 短线情绪周期
3. 板块
4. 候选池漏斗
5. Top3 核心候选
6. Top4-10 备选观察
7. 操作/风控

The first implementation can use existing market context fields and mark missing short-cycle indicators as `待完善`, but must not fabricate data.

---

## Task 7: Review Real Trade Statistics

**Files:**
- Modify: `hot_stock_agent/main.py`
- Modify: review/report code path used by `--mode review`
- Test: ledger statistic tests from Task 2 should cover core math.

- [ ] **Step 1: Add trade statistics into review**

When review runs, load closed trades and print:

- total trades
- wins/losses
- win rate
- average return
- max loss
- max gain
- recent 5/20/60 trade win rates when sample size exists

- [ ] **Step 2: Add discipline review**

For completed trades, list:

- violated -5% discipline
- followed stop loss
- followed planned sell
- error tags if user supplied them later

Do not calculate fake prediction win rate.

---

## Verification

Run after each implementation phase:

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v312_trade_ledger.py -q
pytest hot_stock_agent/tests/test_v312_trade_discipline.py -q
pytest hot_stock_agent/tests -q
```

Run real workflow smoke tests after report integration:

```powershell
python hot_stock_agent/main.py --mode pre_market --date 20260515 --force --output-suffix v312_verify --news-cutoff "2026-05-15 08:30:00"
python hot_stock_agent/main.py --mode intraday --date 20260515 --time 1030
python hot_stock_agent/main.py --mode review --date 20260515
```

Success criteria:

- Tests pass.
- Runtime state files stay ignored.
- Reports do not claim automatic trading.
- Reports distinguish held and unheld stocks.
- -5% discipline appears in position decisions.
- Real trade statistics only use ledger trades.
