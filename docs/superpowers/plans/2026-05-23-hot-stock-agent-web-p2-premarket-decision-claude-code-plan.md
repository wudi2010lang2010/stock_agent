# Hot Stock Agent Web P-2 盘前决策页闭环实施计划

> **给执行代理：** 必须使用 `superpowers:subagent-driven-development`（推荐）或 `superpowers:executing-plans`，按任务逐项执行。本计划使用 `- [ ]` 复选框跟踪进度。

**目标：** 实现 Web 盘前决策页闭环，让页面忠实展示原盘前预测报告语义，并支持 AI 评审与买入计划生成。

**架构：** 后端新增盘前决策聚合 service，从 SQLite `workflow_runs/reports/ai_reviews/buy_plans` 与 DuckDB `strategy_snapshots` 组装一个页面级 DTO。前端不再自行拼业务语义，只消费 `/api/v1/premarket/decision`；AI 评审通过后端适配 OpenAI 兼容 HTTP 接口，结果写入 `ai_reviews`。

**技术栈：** Python 3.11、FastAPI、SQLite、DuckDB、pytest、React、Vite、ESLint。

---

## 0. 强制边界

- 不改候选池策略。
- 不改评分权重。
- 不改交易买卖规则。
- 不自动下单。
- 不从 `.md` 或 `.json` 文件直接驱动 Web 页面。
- 不把 Top4-10 默认展示为买入清单。
- 不给 Top11-20 提供交易按钮。
- AI 评审只做额外参考，不修改排名、评分和候选池。
- 实时数据失败时，不允许用本地历史数据伪装实时结果。
- 不提交 `hot_stock_agent/.env`。

## 1. 文件职责

### 新增文件

- `hot_stock_agent/services/premarket_decision_service.py`
  - 负责组装盘前决策页 DTO。
  - 只读 SQLite 和 DuckDB。
  - 不访问网络。

- `hot_stock_agent/services/ai_review_service.py`
  - 负责 AI 评审 prompt 组装、配置读取、调用和结果入库。
  - 未配置模型时返回 `not_configured`，不伪造结果。

- `hot_stock_agent/tests/test_web_p2_premarket_decision.py`
  - 覆盖后端决策 DTO、AI 评审、分桶和买入计划约束。

### 修改文件

- `hot_stock_agent/services/premarket_persistence.py`
  - 补齐 `trading_strategy_json` 写入。
  - 保持 `candidate_bucket` 语义不变。

- `hot_stock_agent/web/backend/app.py`
  - 新增 `/api/v1/premarket/decision`。
  - 新增 `/api/v1/premarket/ai-review`。
  - 新增或扩展 LLM 设置保存与脱敏读取。

- `hot_stock_agent/web/frontend/src/App.jsx`
  - 重构盘前工作台为决策页结构。
  - 展示 Top1-3、Top4-10、Top11-20 三层。
  - 增加 AI 评审区。

- `hot_stock_agent/web/frontend/src/App.css`
  - 调整盘前决策页布局。
  - 保持工作台风格，不做营销式页面。

## 2. Task 1：后端决策 DTO 测试

**文件：**

- 新建：`hot_stock_agent/tests/test_web_p2_premarket_decision.py`
- 后续新建：`hot_stock_agent/services/premarket_decision_service.py`

- [ ] **步骤 1: 写失败测试**

在 `hot_stock_agent/tests/test_web_p2_premarket_decision.py` 写入测试，构造临时 SQLite 与 DuckDB：

```python
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.premarket_decision_service import PremarketDecisionService


def test_decision_groups_latest_success_run(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))

    with sqlite_store.get_conn() as conn:
        conn.execute(
            "INSERT INTO workflow_runs (run_id, workflow_type, trade_date, status, data_quality, summary, finished_at) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
            ("run_1", "premarket", "20260523", "success", "normal", "盘前完成",),
        )
        conn.execute(
            "INSERT INTO reports (report_id, run_id, trade_date, report_type, content_markdown, structured_data_json) VALUES (?, ?, ?, ?, ?, ?)",
            ("rep_1", "run_1", "20260523", "premarket", "## 盘前报告", '{"market":"ok"}'),
        )

    with duck_store.get_conn(write_mode=True) as conn:
        for rank in range(1, 21):
            bucket = "core_1_3" if rank <= 3 else ("backup_4_10" if rank <= 10 else "watch_11_20")
            conn.execute(
                """
                INSERT INTO strategy_snapshots (
                    snapshot_id, run_id, trade_date, rank, candidate_bucket,
                    code, name, layer, total_score, first_score,
                    score_details_json, theme, buy_trigger_condition,
                    trading_strategy_json, reference_price, reference_price_source,
                    reference_price_time
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"snap_{rank}", "run_1", "20260523", rank, bucket,
                    f"000{rank:03d}.SZ", f"测试{rank}", "A", 100 - rank, 80 - rank,
                    '{"reason":"强势"}', "机器人,算力", "放量突破",
                    '{"entry_timing":"回踩承接","take_profit":"冲高分批","stop_loss":"跌破5日线","give_up_conditions":["低开低走"]}',
                    10.5, "close_price", "20260523",
                ),
            )

    service = PremarketDecisionService(sqlite_store, duck_store)
    data = service.get_decision("20260523")

    assert data["status"] == "success"
    assert data["run"]["run_id"] == "run_1"
    assert len(data["candidates"]["core_1_3"]) == 3
    assert len(data["candidates"]["backup_4_10"]) == 7
    assert len(data["candidates"]["watch_11_20"]) == 10
    assert data["report"]["content_markdown"] == "## 盘前报告"
    assert data["candidates"]["core_1_3"][0]["trading_strategy"]["entry_timing"] == "回踩承接"
```

- [ ] **步骤 2: 运行测试确认失败**

运行：

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_p2_premarket_decision.py::test_decision_groups_latest_success_run -q
```

预期：

- 因 `PremarketDecisionService` 尚不存在而失败。

## 3. Task 2：实现 PremarketDecisionService

**文件：**

- 新建：`hot_stock_agent/services/premarket_decision_service.py`
- 测试：`hot_stock_agent/tests/test_web_p2_premarket_decision.py`

- [ ] **步骤 1: 创建 service**

实现 `PremarketDecisionService.get_decision(trade_date)`：

- 查 SQLite 最新成功 `workflow_runs`。
- 查 SQLite 同 `run_id` 的 `reports`。
- 查 DuckDB 同 `run_id` 的 `strategy_snapshots`。
- 按 `candidate_bucket` 分为 `core_1_3`、`backup_4_10`、`watch_11_20`。
- 解析 `score_details_json` 和 `trading_strategy_json`。
- 查 SQLite 最近 AI 评审。
- 返回页面级 DTO。

- [ ] **步骤 2: 空状态测试**

新增测试：

```python
def test_decision_returns_empty_state_without_success_run(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    service = PremarketDecisionService(sqlite_store, duck_store)

    data = service.get_decision("20260523")

    assert data["status"] == "no_success_run"
    assert data["candidates"]["core_1_3"] == []
    assert data["candidates"]["backup_4_10"] == []
    assert data["candidates"]["watch_11_20"] == []
```

- [ ] **步骤 3: 跑测试**

运行：

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_p2_premarket_decision.py -q
```

预期：

- 本任务相关测试通过。

## 4. Task 3：补齐交易策略入库

**文件：**

- 修改：`hot_stock_agent/services/premarket_persistence.py`
- 测试：`hot_stock_agent/tests/test_premarket_persistence.py`

- [ ] **步骤 1: 写失败测试**

在 `test_premarket_persistence.py` 增加测试：

```python
def test_build_snapshot_rows_keeps_trading_strategy_json():
    predictions = [{
        "ts_code": "000001.SZ",
        "name": "平安银行",
        "total_score": 88.0,
        "first_score": 80.0,
        "layer": "A",
        "reason_short": "放量突破",
        "concept_tags": ["金融科技"],
        "trading_strategy": {
            "entry_timing": "回踩承接",
            "take_profit": "冲高分批止盈",
            "stop_loss": "跌破关键支撑止损",
            "give_up_conditions": ["低开低走"],
        },
    }]

    rows = build_snapshot_rows(predictions, "20260523", "run_1")

    assert "trading_strategy_json" in rows[0]
    assert "回踩承接" in rows[0]["trading_strategy_json"]
```

- [ ] **步骤 2: 修改实现**

`build_snapshot_rows` 从候选项读取 `trading_strategy` 或兼容字段，并写入 `trading_strategy_json`。

`write_snapshots` 插入 `strategy_snapshots.trading_strategy_json`。

- [ ] **步骤 3: 跑测试**

运行：

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_premarket_persistence.py -q
```

预期：

- 相关测试通过。

## 5. Task 4：新增后端 API

**文件：**

- 修改：`hot_stock_agent/web/backend/app.py`
- 测试：`hot_stock_agent/tests/test_web_p2_premarket_decision.py`

- [ ] **步骤 1: 新增 `/api/v1/premarket/decision`**

接口行为：

- 接受 `trade_date`。
- 使用 `app.state.sqlite_store` 和 `app.state.duck_store`。
- 调用 `PremarketDecisionService.get_decision(trade_date)`。
- 返回 DTO。

- [ ] **步骤 2: 测试 API**

新增 TestClient 测试，使用 `monkeypatch` 设置临时 SQLite、DuckDB、PID 文件和 `HSA_DISABLE_MONITOR=1`。

断言：

- `/api/v1/premarket/decision?trade_date=20260523` 返回 `200`。
- 无成功工作流时 `status = no_success_run`。

- [ ] **步骤 3: 跑测试**

运行：

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_p2_premarket_decision.py -q
```

预期：

- API 测试通过。

## 6. Task 5：AI 评审服务

**文件：**

- 新建：`hot_stock_agent/services/ai_review_service.py`
- 修改：`hot_stock_agent/web/backend/app.py`
- 测试：`hot_stock_agent/tests/test_web_p2_premarket_decision.py`

- [ ] **步骤 1: 未配置测试**

新增测试：

```python
def test_ai_review_returns_not_configured_without_llm_settings(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))

    from hot_stock_agent.services.ai_review_service import AIReviewService
    service = AIReviewService(sqlite_store, duck_store)
    result = service.run_review(trade_date="20260523", run_id="run_1", scope="premarket_decision")

    assert result["status"] == "not_configured"
```

- [ ] **步骤 2: 实现 AIReviewService**

服务要求：

- 从 `app_settings` 读取 `llm_provider`、`llm_api_base`、`llm_api_key`、`llm_model`。
- 任一必需配置缺失时返回 `not_configured`。
- 从数据库读取盘前决策 DTO 作为输入。
- 生成 prompt。
- 调用 OpenAI 兼容 HTTP 接口。
- 成功写入 `ai_reviews.status = success`。
- 失败写入 `ai_reviews.status = failed` 和 `error_message`。

- [ ] **步骤 3: mock 成功测试**

测试中 monkeypatch HTTP 调用函数，返回固定 Markdown：

```python
"# AI 盘前复核\n\n风险摘要：主线一致，但需关注高开回落。"
```

断言 `ai_reviews` 表写入成功。

- [ ] **步骤 4: 新增 `/api/v1/premarket/ai-review`**

请求：

```json
{
  "trade_date": "20260523",
  "run_id": "run_1",
  "scope": "premarket_decision"
}
```

返回：

- `status`
- `review_id`
- `message`

## 7. Task 6：前端盘前决策页

**文件：**

- 修改：`hot_stock_agent/web/frontend/src/App.jsx`
- 修改：`hot_stock_agent/web/frontend/src/App.css`

- [ ] **步骤 1: 新增数据读取**

前端新增：

- `fetchPremarketDecision(tradeDate)`
- 状态：`decisionData`
- 状态：`isLoadingDecision`
- 状态：`isRunningAIReview`

读取：

`GET /api/v1/premarket/decision?trade_date=${tradeDate}`

- [ ] **步骤 2: 重构盘前工作台**

页面结构：

- 顶部运行区。
- 决策摘要区。
- Top1-3 主候选区。
- Top4-10 备选观察区。
- Top11-20 扩展观察区。
- AI 评审区。
- 报告正文折叠区。

- [ ] **步骤 3: 交互规则**

必须实现：

- Top1-3 显示“克隆为买入计划”。
- Top4-10 显示“提升为买入计划”，点击后必须填写不少于 10 个汉字理由。
- Top11-20 不显示交易按钮。
- 未配置 AI 时显示“未配置大模型服务”。
- AI 失败时显示后端错误。

- [ ] **步骤 4: 跑前端验证**

运行：

```powershell
cd D:\claude_project\hot_stock_agent\web\frontend
npm run lint
npm run build
```

预期：

- lint 通过。
- build 通过。

## 8. Task 7：全量验证

**文件：**

- 不新增文件。

- [ ] **步骤 1: 后端关键测试**

运行：

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests/test_web_p2_premarket_decision.py hot_stock_agent/tests/test_premarket_persistence.py hot_stock_agent/tests/test_web_api_p1_contract.py -q
```

预期：

- 全部通过。

- [ ] **步骤 2: 全量测试**

运行：

```powershell
$env:PYTHONPATH="D:\claude_project"; python -m pytest hot_stock_agent/tests -q
```

预期：

- 全量通过。

- [ ] **步骤 3: 手工启动验证**

运行：

```powershell
cd D:\claude_project
python -m hot_stock_agent.web.backend.app
```

另开终端：

```powershell
cd D:\claude_project\hot_stock_agent\web\frontend
npm run dev
```

在页面验证：

- 盘前决策页能加载。
- 无成功工作流时显示空状态。
- 有成功工作流时显示三层候选。
- AI 未配置时显示明确提示。

## 9. 完成标准

本计划完成时必须满足：

- 后端新增决策 DTO API。
- 页面按 Top1-3、Top4-10、Top11-20 展示。
- 主候选展示交易策略。
- 备选提升必须填写理由。
- AI 评审入口存在，结果写入 `ai_reviews`。
- 未配置 AI 时不伪造评审。
- 所有 Web 数据来自数据库。
- 全量测试与前端构建通过。
