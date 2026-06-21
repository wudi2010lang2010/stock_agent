# Web P7.5 调度与盘中雷达修复设计

**日期**: 2026-06-01  
**阶段**: Web P7.5 修复批次  
**目标**: 修复本机调度器跨日失效和空执行问题，让盘中雷达第一版能够输出可追溯的 Top20 实时强弱、候选相关板块代理热度和财联社关联股票。

## 1. 背景

P7.5-B 与 P7.5-C 已有页面、API 和基础测试，但距离日常使用还有五个缺口：

1. 调度器在当天最后一次运行后把 `next_run` 写成 `23:59`，第二天不会重新计算。
2. 定时任务只写“成功拉起”日志，没有调用实际业务服务。
3. 盘中 Top20 没有实时涨跌字段，板块流入和流出固定为空数组。
4. 财联社新闻能够分类板块，但关联股票固定为空数组。
5. 调度线程复用了 `HSA_DISABLE_MONITOR`，无法独立启停。

## 2. 方案比较

### 方案 A：只补丁修复 `23:59`

把当天最后一次执行后的 `next_run` 改为 `NULL`。改动最小，但同一分钟内守护线程会再次触发，仍然不可靠。

### 方案 B：保存带日期的下一次运行时间，并增加 dispatcher

`next_run` 统一保存为 `YYYY-MM-DD HH:MM`。调度器只负责判断时间，新的 dispatcher 负责调用业务服务。盘中雷达通过腾讯批量实时行情构建 Top20 实时状态和候选相关板块代理热度。

这是本次采用的方案。它能解决跨日、重启恢复、同一分钟重复执行和空执行问题，同时复用现有服务边界。

### 方案 C：引入 APScheduler

能力完整，但当前系统是本机单用户 FastAPI 应用，引入第三方调度框架会扩大迁移和状态治理范围。本阶段不采用。

## 3. 调度设计

### 3.1 日期语义

- `scheduler_jobs.next_run` 保持 `TEXT` 字段，但值改为 `YYYY-MM-DD HH:MM`。
- 固定时间任务当天错过后，计算下一天相同时间。
- 区间任务当天最后一个检查点结束后，计算下一天第一个检查点。
- 服务重启后直接读取持久化的 `next_run`；如果旧数据仍是 `HH:MM`，按当前日期重新归一化。
- `tick()` 使用完整时间比较，避免跨日失效和同一分钟重复执行。

### 3.2 真实任务分发

新增 `SchedulerJobDispatcher`，负责以下映射：

| job_type | 实际动作 |
|---|---|
| `premarket` | 调用 `PremarketService.run_premarket_task()` |
| `intraday_check` | 调用 `IntradayRadarService.run_checkpoint()` |
| `cls_news_radar` | 调用 `ClsNewsRadarService.run_window_analysis()` |
| `strategy_memory_sync` | 同步策略记忆、计算到期结果、重建统计 |
| `postmarket_review` | 调用 `PostmarketReviewService.generate_review()` |
| `sync_check` | 读取 Token 和同步断点，输出轻检查结果 |
| `data_gap_check` | 读取本地行情覆盖范围，输出轻检查结果；没有交易日历时必须标记 `partial` |

未知任务类型必须抛出异常，任务记录标记 `failed`，不能伪装成功。

### 3.3 环境开关

- `HSA_DISABLE_MONITOR=1` 只关闭持仓自动盯盘。
- `HSA_DISABLE_SCHEDULER=1` 只关闭本机定时调度。
- 正常启动时二者互不影响。

## 4. 盘中雷达第一版

### 4.1 实时行情

复用 `hot_stock_agent.utils.tencent_client.get_quotes()`，一次批量查询盘前 Top20。每只股票补充：

- 当前价。
- 涨跌幅。
- 开盘价、最高价、最低价。
- 成交额。
- 换手率。
- 量比。
- 实时数据状态。

接口失败时保留盘前快照，但 `data_status` 必须标记 `partial` 或 `unavailable`，不能用历史文件伪装实时结果。

### 4.2 候选相关板块代理热度

腾讯实时行情不提供全市场板块净流入，因此第一版只计算“候选相关板块实时代理热度”，不能展示成全市场真实资金净流入。

按 Top20 的 `sector` 或 `theme` 聚合：

- 候选数量。
- 平均涨跌幅。
- 候选成交额。
- 强势股数量。
- 领跌股数量。
- 代理热度：`sum(amount * pct_chg / 100)`。
- 龙头候选：板块内实时涨幅最高的股票。

输出 `inflow_top5`、`outflow_top5`、`advancing_sectors`、`fading_sectors`，并固定声明：

```text
data_status = partial
data_basis = candidate_realtime_proxy
```

后续接入稳定的全市场板块资金源后，再升级为真实净流入。

## 5. 财联社新闻关联股票

- 扫描新闻标题和正文中的 6 位股票代码。
- 从 DuckDB `stock_basic` 读取股票代码和名称，扫描新闻中的股票名称。
- 输出去重后的 `code`、`name`、`matched_by`。
- DuckDB 不可用时仍允许返回代码匹配结果，并标记可追溯的数据状态。

## 6. 测试与验收

必须补充以下测试：

1. 当天最后一次盘中检查后，`next_run` 指向第二天第一个检查点。
2. 服务重启后能够使用持久化 `next_run` 在第二天触发。
3. dispatcher 对盘中任务和新闻任务调用真实服务。
4. 未知任务类型执行失败，不记录虚假成功。
5. 腾讯行情成功时，Top20 带实时字段，板块代理雷达输出 `partial`。
6. 腾讯行情失败时，不使用历史数据伪装实时结果。
7. 财联社新闻能够识别代码和股票名称。
8. `HSA_DISABLE_SCHEDULER` 与 `HSA_DISABLE_MONITOR` 语义拆分。

验收命令：

```powershell
python -m pytest hot_stock_agent/tests/test_web_p75_scheduler_service.py hot_stock_agent/tests/test_web_p75_scheduler_dispatcher.py hot_stock_agent/tests/test_web_p75_intraday_radar_service.py hot_stock_agent/tests/test_web_p75_cls_news_radar_service.py hot_stock_agent/tests/test_web_p75_api_contract.py -q
cd hot_stock_agent/web/frontend
npm run lint
npm run build
```

## 7. 不变边界

- 不自动买入。
- 不自动卖出。
- 不接券商接口。
- 不用历史文件伪装实时行情、实时资金或实时新闻。
- 不把候选相关板块代理热度宣传成全市场真实净流入。
- 不在本修复批次改动盘前候选池规则、评分权重或 P7.6 龙头规则。
