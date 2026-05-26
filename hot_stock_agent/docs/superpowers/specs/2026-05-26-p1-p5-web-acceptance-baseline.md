# P1-P5 Web 验收基线文档

**日期**: 2026-05-26  
**状态**: 已固化为后续开发基线  
**适用范围**: Hot Stock Agent Web P1-P5  
**最新真实页面验收报告**: `hot_stock_agent/docs/superpowers/reports/2026-05-25-P1-P5-web-e2e-acceptance.md`

---

## 1. 基线目标

本文档用于锁定 Web P1-P5 已验收通过的业务能力，作为 P6 及后续开发的不可破坏基线。

后续任何 Claude Code、Antigravity 或 Codex 实现都必须保证以下闭环继续可用：

盘前候选展示 -> 克隆买入计划 -> 确认买入 -> 持仓盯盘 -> 手动卖出 -> 交易复盘 -> 策略记忆真实交易统计刷新。

系统定位不变：只做分析、提醒、记录和风控，不接券商、不自动下单、不自动买入、不自动卖出。

---

## 2. 已验收通过范围

### 2.1 P1/P2 盘前候选与买入计划

已通过能力：

- 页面能加载指定交易日的盘前候选。
- 候选按层级展示：
  - `core_1_3`: 核心 Top1-3，可直接克隆为买入计划。
  - `backup_4_10`: 备选 Top4-10，升级为买入计划时必须填写不少于 10 个字的理由。
  - `watch_11_20`: 观察 Top11-20，禁止创建买入计划。
- 候选卡片必须展示有效综合评分，初排粗排评分不能全部为 0。
- 买入计划必须追溯 `source_snapshot_id`、`candidate_bucket`、`reference_price` 等字段。
- 同一 `source_snapshot_id` 不允许重复创建未确认的买入计划。
- 页面“克隆为买入计划”成功后，交易账本能展示新增计划。

关键接口：

- `GET /api/v1/premarket/results`
- `GET /api/v1/premarket/decision`
- `POST /api/v1/trading/plans`
- `GET /api/v1/trading/plans`
- `POST /api/v1/trading/plans/{plan_id}/cancel`
- `POST /api/v1/trading/confirm_buy`

### 2.2 P3 持仓盯盘

已通过能力：

- 用户确认买入后，系统创建 `positions` 持仓记录。
- 系统为新持仓幂等创建默认离场策略。
- 持仓盯盘页展示：
  - 当前持仓数量、成本价、当前价、浮动盈亏。
  - 止损、止盈、移动止盈、硬性离场条件。
  - 最新提醒摘要和未读提醒数量。
- 手动点击“执行盯盘”可调用盯盘服务。
- 盯盘服务只生成提醒，不自动卖出。
- 已关闭持仓不允许修改离场策略。

关键接口：

- `GET /api/v1/trading/positions`
- `GET /api/v1/trading/position-dashboard`
- `POST /api/v1/trading/positions/{position_id}/exit-strategy`
- `POST /api/v1/trading/monitor/run-once`
- `GET /api/v1/trading/alerts`
- `POST /api/v1/trading/alerts/mark-read`

### 2.3 P4 策略记忆统计

已通过能力：

- 系统从 `strategy_snapshots` 同步候选快照到策略记忆表。
- 系统计算未来 1/3/5/10/20 日表现。
- 未到观察期的数据必须保持 `pending`，不能当作 0 收益或失败。
- 聚合统计支持时间窗口：
  - `1w`
  - `1m`
  - `1y`
  - `all`
- 聚合统计支持候选层分组、是否有买入计划、是否确认买入、是否已平仓等维度。
- 策略记忆页必须展示真实交易统计，不只能展示前向回测统计。

关键接口：

- `POST /api/v1/strategy-memory/sync`
- `POST /api/v1/strategy-memory/compute-outcomes`
- `POST /api/v1/strategy-memory/rebuild-metrics`
- `GET /api/v1/strategy-memory/dashboard`
- `POST /api/v1/backtest/recompute`
- `GET /api/v1/backtest/statistics`

### 2.4 P5 手动卖出与真实交易复盘

已通过能力：

- 用户手动录入卖出成交，系统记录卖出价格、数量、时间、原因、纪律标签、备注、手续费、印花税。
- 部分卖出后，持仓保持 `open`，数量和累计实现盈亏更新。
- 清仓后，持仓变为 `closed`，写入平仓时间、平仓交易 ID、累计收益率、持仓天数和纪律摘要。
- 同日卖出必须标记为 `is_t1_compliant = 0`。
- 分批卖出清仓后的 `positions.realized_return_pct` 必须按累计收益计算，不能只取最后一笔卖出收益率。
- 交易复盘页展示已平仓统计和明细。
- 策略记忆页同步展示真实交易统计。

关键接口：

- `POST /api/v1/trading/positions/{position_id}/sell`
- `GET /api/v1/trading/trade-review`
- `GET /api/v1/strategy-memory/dashboard`

---

## 3. 最新真实页面验收基线

2026-05-25 已完成真实页面复验，使用数据：

- 验收候选: 供销大集 `000564.SZ`
- 持仓记录: `pos_000564.SZ_1779719159`
- 买入记录: `tr_000564.SZ_1779719159`
- 部分卖出记录: `tr_sell_ead430286688`
- 清仓卖出记录: `tr_sell_12f9acd68c8f`

关键结果：

- 页面 Top1 克隆买入计划成功。
- 页面确认买入成功。
- 页面执行持仓盯盘成功。
- 页面清仓卖出成功。
- 数据库最终持仓状态为 `closed`。
- 两笔同日卖出均为 `is_t1_compliant = 0`。
- 清仓累计收益率为 `2.78%`。
- 交易复盘页展示本次已平仓记录。
- 策略记忆页展示“真实交易统计”。
- 浏览器 console 未发现 error/warn。

---

## 4. 不可破坏规则

后续开发必须保持以下规则：

1. 观察池 `watch_11_20` 不允许创建买入计划。
2. 备选池 `backup_4_10` 升级为买入计划必须填写不少于 10 个字理由。
3. 核心和备选池计划必须有有效 `source_snapshot_id`。
4. 候选池计划必须依赖数据库快照中的有效参考价。
5. 同一快照不能重复创建未确认买入计划。
6. 确认买入后必须创建持仓和离场策略。
7. 已关闭持仓不允许修改离场策略。
8. 持仓盯盘只能生成提醒，不能自动卖出。
9. 卖出数量不能超过可用数量。
10. 同日卖出必须标记为 T+1 不合规。
11. 分批卖出后的累计收益率必须按总买入成本计算。
12. 策略记忆中的 `pending` 不能当作失败或 0 收益。
13. 前端页面必须展示真实交易统计。
14. 实时数据接口失败时，不能用本地历史文件伪装实时结果。
15. 系统不得接入券商自动交易接口。

---

## 5. 推荐冒烟验收清单

每次 P6 或后续功能改动后，至少执行以下检查：

### 5.1 后端健康

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/health"
```

通过标准：

- 返回 `status = healthy`。
- PID 是当前新启动后端进程。

### 5.2 核心接口

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/premarket/results"
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/trading/plans"
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/trading/position-dashboard"
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/trading/trade-review?window=1m"
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/strategy-memory/dashboard?window=1m&horizon=5"
```

通过标准：

- 全部返回 200。
- 不出现后端异常堆栈。
- 策略记忆响应包含 `real_trade_summary`。

### 5.3 前端真实页面

打开 `http://127.0.0.1:5174/`，依次检查：

- 盘前决策页候选层级展示正常。
- 交易账本能展示买入计划和持仓。
- 持仓盯盘页能执行一次盯盘。
- 交易复盘页能展示已平仓统计。
- 策略记忆页能展示真实交易统计。
- 浏览器 console 无 error/warn。

---

## 6. 后续 P6 接入原则

P6 每日交易驾驶舱只能聚合 P1-P5 已有数据，不改变 P1-P5 的核心业务规则。

P6 可以新增：

- 聚合服务。
- 聚合 API。
- 今日工作台页面改造。
- 冒烟测试脚本。

P6 不允许新增：

- 自动买入。
- 自动卖出。
- 券商接口。
- 新的候选评分权重。
- 新的交易买卖规则。
- 用本地历史行情伪装实时状态的回退逻辑。

