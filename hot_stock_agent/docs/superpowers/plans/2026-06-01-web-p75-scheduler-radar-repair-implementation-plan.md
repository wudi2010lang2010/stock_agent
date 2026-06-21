# Web P7.5 调度与盘中雷达修复实施计划

> **执行要求:** 按 TDD 顺序逐项完成。每个行为先写失败测试，确认失败原因正确，再写最小实现。

**目标:** 修复跨日调度、真实任务分发、盘中实时代理雷达、新闻关联股票和独立调度开关。

**架构:** `SchedulerService` 只负责时间计算和异步任务拉起；新增 `SchedulerJobDispatcher` 调用实际业务服务。`IntradayRadarService` 复用腾讯批量实时行情，输出候选相关板块代理热度并明确标记 `partial`。

**技术栈:** Python、FastAPI、SQLite、DuckDB、pytest、React、Vite。

---

## 任务 1：修复跨日调度

**文件:**
- 修改: `hot_stock_agent/services/scheduler_service.py`
- 修改: `hot_stock_agent/tests/test_web_p75_scheduler_service.py`

- [ ] 增加跨日和重启恢复失败测试。
- [ ] 将 `next_run` 改为 `YYYY-MM-DD HH:MM`。
- [ ] 兼容旧 `HH:MM` 数据。
- [ ] 验证当天最后一次运行后指向第二天首个时间点。

## 任务 2：增加真实 dispatcher

**文件:**
- 新增: `hot_stock_agent/services/scheduler_dispatcher.py`
- 新增: `hot_stock_agent/tests/test_web_p75_scheduler_dispatcher.py`
- 修改: `hot_stock_agent/services/scheduler_service.py`
- 修改: `hot_stock_agent/web/backend/app.py`

- [ ] 先写盘中、新闻、未知任务失败测试。
- [ ] 实现 `SchedulerJobDispatcher.dispatch()`。
- [ ] 在 FastAPI lifespan 和调度 API 中注入 `DuckDBStore`。
- [ ] 删除“只记日志即成功”的占位行为。

## 任务 3：增强盘中雷达

**文件:**
- 修改: `hot_stock_agent/services/intraday_radar_service.py`
- 修改: `hot_stock_agent/tests/test_web_p75_intraday_radar_service.py`

- [ ] 先写腾讯行情成功和失败测试。
- [ ] 批量查询 Top20 实时行情。
- [ ] 增加当前价、涨跌幅、成交额、换手率和量比。
- [ ] 聚合候选相关板块代理热度。
- [ ] 明确输出 `data_basis = candidate_realtime_proxy` 和 `data_status = partial`。

## 任务 4：补齐财联社关联股票

**文件:**
- 修改: `hot_stock_agent/services/cls_news_radar_service.py`
- 修改: `hot_stock_agent/tests/test_web_p75_cls_news_radar_service.py`

- [ ] 先写代码匹配和名称匹配失败测试。
- [ ] 从 `stock_basic` 读取代码和名称。
- [ ] 扫描标题和正文并输出去重结果。

## 任务 5：拆分环境开关

**文件:**
- 修改: `hot_stock_agent/web/backend/app.py`
- 新增或修改: `hot_stock_agent/tests/test_web_p75_api_contract.py`

- [ ] 增加开关语义测试。
- [ ] 调度线程仅由 `HSA_DISABLE_SCHEDULER` 控制。
- [ ] 持仓盯盘线程继续仅由 `HSA_DISABLE_MONITOR` 控制。

## 任务 6：回归、页面验收与归档

**文件:**
- 新增: `hot_stock_agent/docs/superpowers/reports/2026-06-01-P75-scheduler-radar-repair-completion.md`
- 修改: `hot_stock_agent/CONTEXT_INDEX.md`

- [ ] 运行 P7.5 定向测试。
- [ ] 运行 P7.6 回归测试。
- [ ] 运行前端 `npm run lint` 和 `npm run build`。
- [ ] 用真实页面检查定时任务和盘中雷达区块。
- [ ] 更新中文完成报告和上下文索引。
