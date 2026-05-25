# Hot Stock Agent Web P-1 验收记录

## 1. 验收结论

P-1 数据库基线返工已经可以收口验收。

本轮验收确认 Web 后端能够真实启动，SQLite 与 DuckDB 基线写法已经统一到数据库优先设计，前端构建通过，旧 CLI 测试链路未被破坏。

P-1 的目标不是补齐全部业务页面，而是建立后续 Web 化工作的稳定底座。该目标已经达到。

## 2. 已解决的问题

### 2.1 DuckDB 访问方式统一

已清理旧写法：

- 不再使用 `DuckDBStore(write_mode=True)`。
- 不再使用 `duck_store.conn` 长连接。
- 不再使用 `DuckDBStore._lock`。
- 不再调用不存在的 `duck_store.close()`。

当前约定：

- `DuckDBStore(db_path)` 只保存数据库路径。
- 所有读写通过 `with duck_store.get_conn(write_mode=True/False)`。
- 写入由 `portalocker` 串行化。

### 2.2 Web 后端真实启动通过

已用 FastAPI `TestClient` 真实进入 lifespan，并验证：

- Startup GC 能运行。
- DuckDB 初始化能运行。
- 健康检查 `/api/v1/health` 返回 `200`。
- 盯盘线程能在真实启动场景启动并在关闭期退出。

### 2.3 测试不再污染真实数据库

`test_health_endpoint_returns_200` 已改为：

- 使用 `tmp_path` 创建临时 SQLite。
- 使用 `tmp_path` 创建临时 DuckDB。
- 使用临时 PID 文件。
- 使用 `HSA_DISABLE_MONITOR=1` 禁用测试中的盯盘线程。
- 使用 `monkeypatch.setenv(...)` 自动恢复环境变量。

这避免了测试运行时误改 `hot_stock_agent/data/web_system.db` 中真实任务状态。

### 2.4 同步进度表约束修复

`sync_progress` 写入已经补齐：

- `sync_key`
- `start_date`
- `end_date`
- `last_sync_date`
- `status`
- `updated_at`

避免了 `NOT NULL constraint failed: sync_progress.start_date`。

### 2.5 旧库增量迁移补齐

`buy_plans` 已纳入 SQLite 增量迁移，补齐：

- `reference_price`
- `reference_price_source`
- `reference_price_time`
- `planned_price`

避免旧数据库因缺列导致创建买入计划失败。

## 3. 验证记录

已运行并通过：

- `python -m pytest hot_stock_agent/tests/test_v3_web_system_integration.py::test_health_endpoint_returns_200 -q`
- `python -m pytest hot_stock_agent/tests/test_web_p1_schema_contract.py hot_stock_agent/tests/test_premarket_persistence.py hot_stock_agent/tests/test_web_api_p1_contract.py hot_stock_agent/tests/test_duckdb_store.py hot_stock_agent/tests/test_duckdb_concurrency.py hot_stock_agent/tests/test_task_runner.py hot_stock_agent/tests/test_v3_web_system_integration.py -q`
- `npm run lint`
- `npm run build`
- `python -m pytest hot_stock_agent/tests -q`

最终全量结果：

- `348 passed`
- 前端 lint 通过
- 前端 build 通过

## 4. 未覆盖风险

以下内容不属于 P-1 验收范围，后续阶段继续处理：

- 未执行真实 Tushare 长周期数据同步。
- 未做完整浏览器交互 E2E。
- 未实现完整 AI 评审闭环。
- 未实现盘前报告在 Web 中的完整语义化展示。
- 未实现持仓盯盘页面的完整交易闭环优化。

## 5. 提交注意事项

当前工作区存在 `hot_stock_agent/.env` 修改状态。该文件通常包含密钥，提交前必须排除。

P-1 可提交范围应聚焦：

- `hot_stock_agent/storage/`
- `hot_stock_agent/services/`
- `hot_stock_agent/web/`
- `hot_stock_agent/tests/`
- 与 P-1 明确相关的设计、计划、验收文档

不要混入临时文件、输出目录、真实密钥和无关历史 Markdown。
