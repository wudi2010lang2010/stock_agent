# Web P7 盘后复盘助手设计文档

**日期**: 2026-05-26  
**阶段**: Web P7  
**目标页面**: 今日工作台 / 盘后复盘  
**前置基线**: Web P1-P6 已验收通过  
**核心定位**: 把当天推荐、计划、买入、持仓提醒、卖出、真实盈亏、纪律执行、策略记忆更新和明日关注沉淀成可追溯复盘

---

## 1. 设计目标

P7 要解决的问题是“每天收盘后怎么复盘”。它不是新的选股模型，也不是新的交易规则，而是在 P6 每日交易驾驶舱基础上，把当天所有关键行为整理为一份可保存、可回看、可比较的盘后复盘。

用户在盘后应该能回答：

1. 今天是否有成功盘前筛选，Top1-3、备选4-10、观察11-20 是否都可追溯？
2. 盘前核心候选有没有被克隆成买入计划？
3. 买入计划有没有确认、取消或悬而未决？
4. 今日持仓有没有触发止损、止盈、移动止盈或行情失联提醒？
5. 今日卖出是真实盈利还是亏损，是否存在 T+1 纪律风险？
6. 真实交易结果有没有进入策略记忆统计？
7. 哪些问题需要明天继续盯，哪些股票只作为观察，不构成买入建议？

P7 的输出是一份数据库持久化的“盘后复盘快照”。它服务于复盘和追踪，不做自动交易。

---

## 2. 不做范围

P7 明确不做以下事项：

- 不接券商接口。
- 不自动下单。
- 不自动买入。
- 不自动卖出。
- 不修改候选池策略。
- 不修改评分权重。
- 不修改 Top1-3、备选4-10、观察11-20 的分层规则。
- 不修改止盈、止损、移动止盈规则。
- 不新增复杂历史撮合回测引擎。
- 不在实时数据失败时用本地历史文件伪装实时结果。
- 不把“明日关注”写成明确买入指令。

---

## 3. 用户流程

P7 推荐放在“今日工作台”内，也可以在页面 Tab 中保留一个清晰的“盘后复盘”入口。

典型流程：

1. 用户盘后打开今日工作台。
2. 用户点击“生成盘后复盘”。
3. 后端读取当天 P6 dashboard、交易记录、提醒、策略记忆状态。
4. 后端生成结构化复盘和中文复盘正文。
5. 后端写入 SQLite，形成可追溯记录。
6. 前端展示今日复盘结论、纪律提醒、明日关注、原始数据状态。
7. 用户可再次点击“重新生成”，覆盖同一天的复盘快照。

P7 不需要后台自动生成。第一版用手动触发更稳，避免收盘时间、节假日、数据源延迟造成误判。

---

## 4. 数据来源

P7 只聚合已有数据，不引入新行情源。

| 模块 | 数据来源 | 用途 |
|---|---|---|
| 每日总览 | `DailyDashboardService.get_dashboard()` | 复用 P6 今日工作台聚合结果 |
| 盘前结果 | `workflow_runs`, DuckDB `strategy_snapshots` | 判断盘前流程是否成功、候选层级是否完整 |
| 买入计划 | SQLite `buy_plans` | 判断计划执行、确认、取消、待处理 |
| 持仓与离场策略 | SQLite `positions`, `exit_strategies` | 判断当前风险和未平仓暴露 |
| 盯盘提醒 | SQLite `alerts` | 汇总未读提醒和今日触发提醒 |
| 卖出记录 | SQLite `trades WHERE side='sell'` | 统计今日真实卖出、真实盈亏、T+1 合规 |
| 策略记忆 | `StrategyMetricsService` / P6 strategy_memory 区块 | 判断统计是否已更新 |

如果某个来源缺失，必须标记 `data_status`，不能假装成功。

---

## 5. 数据库存储设计

新增 SQLite 表：`postmarket_reviews`。

它只保存复盘快照，不保存实时行情，不代替交易流水。

```sql
CREATE TABLE IF NOT EXISTS postmarket_reviews (
    review_id TEXT PRIMARY KEY,
    trade_date TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL,
    data_status TEXT NOT NULL,
    source_dashboard_json TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    discipline_json TEXT NOT NULL,
    next_day_focus_json TEXT NOT NULL,
    review_markdown TEXT NOT NULL,
    generated_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

索引：

```sql
CREATE INDEX IF NOT EXISTS idx_postmarket_reviews_date
ON postmarket_reviews(trade_date);
```

字段说明：

| 字段 | 说明 |
|---|---|
| `review_id` | 复盘记录 ID，建议 `pmr_YYYYMMDD_uuid` |
| `trade_date` | 交易日，格式 `YYYYMMDD`，同一天只保留一份最新复盘 |
| `status` | `success` / `partial` / `failed` |
| `data_status` | 继承聚合结果，`success` / `partial` / `missing` / `error` |
| `source_dashboard_json` | 生成复盘时使用的 P6 dashboard 原始快照 |
| `summary_json` | 复盘摘要指标 |
| `discipline_json` | 纪律问题和人工检查项 |
| `next_day_focus_json` | 明日关注事项，不是买入建议 |
| `review_markdown` | 中文复盘正文 |
| `generated_at` | 复盘生成时间 |

---

## 6. 后端服务设计

新增文件：

`hot_stock_agent/services/postmarket_review_service.py`

服务类：

```python
class PostmarketReviewService:
    def __init__(self, sqlite_store, duckdb_store):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def get_review(self, trade_date: str | None = None) -> dict:
        ...

    def generate_review(self, trade_date: str | None = None, force: bool = False) -> dict:
        ...
```

### 6.1 `get_review`

职责：

- 查询 `postmarket_reviews`。
- 默认日期为当前日期。
- 找不到时返回 `{"status": "missing", "review": None}`。
- 不自动生成复盘，避免页面刷新带来隐式写入。

### 6.2 `generate_review`

职责：

- 调用 `DailyDashboardService.get_dashboard(trade_date)`。
- 从 dashboard 生成结构化 summary。
- 生成纪律检查列表。
- 生成明日关注列表。
- 生成中文 markdown 正文。
- 写入 `postmarket_reviews`。
- `force=False` 且当天已有复盘时，直接返回已有记录。
- `force=True` 时重算并覆盖当天记录。

### 6.3 摘要指标

`summary_json` 建议结构：

```json
{
  "premarket_status": "success",
  "total_candidates": 20,
  "core_count": 3,
  "backup_count": 7,
  "watch_count": 10,
  "planned_count": 2,
  "confirmed_count": 1,
  "cancelled_count": 0,
  "open_position_count": 3,
  "unread_alert_count": 2,
  "sell_trade_count": 1,
  "closed_today_count": 1,
  "realized_pnl_today": 128.5,
  "t1_violation_count": 0,
  "strategy_memory_status": "success"
}
```

### 6.4 纪律检查规则

P7 第一版使用确定性规则，不调用大模型。

规则：

1. 当天无成功盘前流程 -> `high`。
2. 有待处理买入计划 -> `high`。
3. 有未读持仓提醒 -> `high`。
4. 有 T+1 违规卖出记录 -> `high`。
5. 有备选升级但缺少升级理由 -> `medium`。
6. 有卖出记录但缺少卖出原因或纪律标签 -> `medium`。
7. 策略记忆状态为 `error` 或 `partial` -> `medium`。
8. 当天无任何交易和无提醒 -> `info`，提示“今天以观察和复盘为主”。

输出结构：

```json
[
  {
    "level": "high",
    "type": "pending_buy_plan",
    "message": "还有 2 个买入计划未确认或取消。",
    "related_id": null
  }
]
```

### 6.5 明日关注规则

明日关注不是买入建议，只是“明天需要看什么”。

规则：

1. 当前仍 open 的持仓进入 `position_watch`。
2. 今日有未读提醒的持仓进入 `risk_follow_up`。
3. 今日 Top1-3 中未克隆买入计划的候选进入 `core_candidate_review`。
4. 今日卖出亏损的股票进入 `loss_review`。
5. 策略记忆异常时加入 `strategy_memory_refresh`。

输出结构：

```json
[
  {
    "focus_type": "position_watch",
    "priority": "high",
    "code": "000001.SZ",
    "name": "平安银行",
    "reason": "仍为 open 持仓，明天需继续按离场策略盯盘。"
  }
]
```

---

## 7. API 设计

新增请求模型：

```python
class PostmarketReviewGenerateRequest(BaseModel):
    trade_date: Optional[str] = None
    force: bool = False
```

### 7.1 查询复盘

`GET /api/v1/postmarket-review?trade_date=YYYYMMDD`

返回：

```json
{
  "trade_date": "20260526",
  "status": "success",
  "review": {
    "review_id": "pmr_20260526_abcd1234",
    "trade_date": "20260526",
    "data_status": "success",
    "summary": {},
    "discipline": [],
    "next_day_focus": [],
    "review_markdown": "## 20260526 盘后复盘\n..."
  }
}
```

未生成时：

```json
{
  "trade_date": "20260526",
  "status": "missing",
  "review": null
}
```

### 7.2 生成复盘

`POST /api/v1/postmarket-review/generate`

请求：

```json
{
  "trade_date": "20260526",
  "force": true
}
```

返回同查询复盘的 `review` 结构，并额外返回：

```json
{
  "status": "success",
  "created": true,
  "message": "盘后复盘已生成"
}
```

日期校验：

- `trade_date` 为空时使用当前日期。
- 非 8 位数字返回 400。

---

## 8. 前端设计

P7 推荐在现有 Web 前端增加“盘后复盘”区块，避免新系统割裂。

入口：

- 今日工作台页面底部新增“盘后复盘”区块。
- 或现有 Tab 中新增 `盘后复盘`，但数据仍来自同一套 API。

区块内容：

1. 顶部状态：复盘日期、生成时间、数据状态。
2. 操作按钮：`生成盘后复盘`、`重新生成`、`刷新`。
3. 摘要卡片：盘前候选、买入计划、持仓提醒、今日卖出、真实盈亏、T+1 风险。
4. 纪律提醒列表：按 high / medium / info 展示。
5. 明日关注列表：持仓跟踪、风险提醒、核心候选复看、亏损复盘。
6. 中文复盘正文：展示 `review_markdown`。

交互边界：

- 页面加载时只查询，不自动生成。
- 点击生成才写入数据库。
- 生成中显示按钮 loading，避免重复点击。
- 生成失败时展示后端错误，不用假数据填充。

---

## 9. 验收标准

P7 必须满足以下标准才可验收：

1. SQLite 存在 `postmarket_reviews` 表和日期索引。
2. `GET /api/v1/postmarket-review` 未生成时返回 `missing`，不报 500。
3. `POST /api/v1/postmarket-review/generate` 可基于 P6 dashboard 生成复盘。
4. 同一天重复生成时，`force=False` 返回已有复盘，`force=True` 覆盖复盘。
5. 复盘内容包含 summary、discipline、next_day_focus、review_markdown。
6. 有待确认计划、未读提醒、T+1 风险时，纪律列表必须出现对应项。
7. 今日卖出统计必须继续基于 `trades WHERE side='sell'`，不能退回只看 `positions closed`。
8. 前端能展示复盘状态、摘要、纪律提醒、明日关注和中文正文。
9. 前端 `npm run lint` 与 `npm run build` 通过。
10. P6 今日工作台入口不被破坏，盘前手动运行按钮仍可见可用。

---

## 10. 给实现方的硬约束

1. 所有用户可见文案和报告必须中文。
2. 先写失败测试，再实现。
3. 不允许引入自动交易能力。
4. 不允许用本地历史行情伪装实时结果。
5. 不允许改 P1-P6 已验收的业务口径，尤其是 Top1-3、备选4-10、观察11-20，以及 P6 今日卖出统计口径。
6. 不允许把复盘生成做成页面刷新时自动写库。
7. 代码实现完成后必须提交完成报告，列出修改文件、测试命令和浏览器验收结果。

