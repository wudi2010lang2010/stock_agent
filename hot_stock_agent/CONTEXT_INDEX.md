# Hot Stock Agent V3 上下文索引

本文件用于减少后续开发时的上下文浪费。处理 `hot_stock_agent` 时，优先读取本文件，再按需打开具体代码、计划或报告；不要默认通读根目录历史 Markdown、运行日志、输出 JSON 或快照数据。

## 当前目标

Hot Stock Agent V3 是 A 股交易决策辅助系统，不自动下单。目标是完成从盘前筛选、Top5 条件化交易策略、盘中盯盘、用户买入后的离场提醒、盘后复盘、策略记忆和回测验证的闭环。

## 当前路线锁定（2026-05-21）

- V3.18-smoke 只作为健康检查和粗粒度回测烟雾测试使用；正式 V3.18 暂缓。
- 先做 V3.19：主线候选簇、昨日成交额核心承接、主线切换雷达，解决“看哪里”和“主线是否可靠”。
- V3.19 完成并审查通过后，用 V3.18-smoke 跑一次验证，观察新主线逻辑下 Top10 与主线候选是否更一致。
- 再做 V3.20：龙头候选雷达，解决“盯谁”。
- 正式 V3.18 回测增强放在 V3.19/V3.20 后再做，避免用已知主线识别有偏差的旧信号做大量回测。
- 除非用户明确改顺序，否则不要提前推进 V3.18-formal。

## 当前工程状态

- V3 基础流程已可运行：盘前、开盘检查、盘中检查、复盘、中文报告。
- V3.1 已做候选池分层：A 层涨停/连板、B 层热榜、C 层活跃异动。
- V3.2 已加入昨晚复盘、新闻/题材上下文、资金潮汐初版、Top5 条件化交易策略。
- V3.3 已加入本地数据存储、两阶段精查池、概念轻采集/精查、本地优先快照。
- V3.4-V3.5 已优化缓存、概念空结果、同花顺原因补充。
- V3.6-V3.7 已加入数据质量报告、采集器耗时和优化建议。
- V3.8 已优化人气数据快路径。
- V3.9 已优化资金流快路径：北向资金共享、moneyflow no-retry、fund_flow fallback 缩减。
- V3.10 已优化 `market_context`：`limit_list_d` 失败快路径、板块 TopN 限制、iwencai 本地裁剪，并修复 `signal_processor._detect_event_risks` 内部自调用。
- Web P1/P2 已完成数据库优先与盘前决策可视化改造：核心 Top1-3、备选4-10、观察11-20 分层展示，备选升级需要理由，观察池不可交易。
- Web P3 持仓盯盘闭环已于 2026-05-25 验收通过：确认买入后生成持仓和离场策略，持仓盯盘可手动触发，止损/止盈/移动止盈/行情失联提醒写入数据库；系统仍然只做分析、提醒和风控，不自动下单。
- Web P4 策略记忆统计已于 2026-05-25 验收通过：候选快照、买入计划、持仓状态与未来 1/3/5/10/20 日表现入库统计；旧 backtest 接口桥接到新策略记忆服务；不启用复杂历史撮合引擎。
- Web P5 手动卖出记录与真实交易复盘闭环已于 2026-05-25 验收通过：用户手动录入卖出成交后，系统记录卖出原因、纪律归因、真实盈亏、累计收益率、T+1 合规标记和持仓天数，并刷新交易复盘与策略记忆统计；系统仍然不接券商、不自动卖出、不自动下单。
- Web P6 每日交易驾驶舱已于 2026-05-26 验收通过：今日工作台聚合盘前推荐、买入计划、持仓风险、今日卖出、策略记忆、纪律提醒和下一步动作；保留手动运行盘前筛选入口；今日卖出口径已改为基于 `trades WHERE side='sell'`，可覆盖部分卖出；系统仍然只读聚合，不自动交易。
- Web P7 盘后复盘助手已于 2026-05-26 完成中文设计与 Claude Code 执行计划：目标是在 P6 今日工作台基础上手动生成并持久化盘后复盘，覆盖当日推荐、计划、买入、持仓提醒、卖出、真实盈亏、纪律执行、策略记忆状态和明日关注；P7 只做复盘、归因、报告和下一日关注建议，不改候选池策略、评分权重、买卖规则。
- P7 之后新增学习型交易辅助路线已整理到 `hot_stock_agent/docs/superpowers/specs/2026-05-26-post-p7-learning-trading-roadmap.md`：包含系统维护、日志治理、定时任务、盘中板块热钱雷达、候选来源追溯、自定义筛选、分层打法、疑似龙头、交易位、实时行情悬浮卡、交易纪律评分、机会等级、失败案例库、三套剧本和 Claude Code 多角色评审。
- Hot Stock Agent V3 整体需求说明书已整理到 `hot_stock_agent/docs/superpowers/specs/2026-05-26-hot-stock-agent-overall-requirements.md`：作为 P7 之后拆分 P7.5/P7.6/P7.7/P7.8/P8 的总需求源，覆盖盘前、盘中、盘后、交易录入、学习辅助和 Claude Code 多角色评审。
- Web P7.5 系统维护、日志治理、本机定时任务与盘中雷达已完成中文设计和 Claude Code 执行计划，文档分别为 `hot_stock_agent/docs/superpowers/specs/2026-05-26-web-p75-maintenance-scheduler-intraday-radar-design.md` 和 `hot_stock_agent/docs/superpowers/plans/2026-05-26-web-p75-maintenance-scheduler-intraday-radar-implementation-plan.md`；P7.5 需在 P7 验收后实施，且必须分 P7.5-A/P7.5-B/P7.5-C 三批交付。
- Web P7.5-A 系统维护与日志治理已于 2026-05-27 经 Codex 复审通过：新增维护基础表、结构化任务日志、清空测试交易数据、备份记录和统计重算 API；清空操作要求确认文字，删除失败全事务回滚，重算强制通过 TaskRunner 异步启动；系统仍然不自动交易。
- Web P7.5-B/C 调度与盘中雷达修复已于 2026-06-01 完成代码与真实页面验收：调度器改为保存带日期的 `next_run`，修复跨日失效和跨日过期补跑；新增真实任务 dispatcher；盘中 Top20 接入腾讯批量实时行情；板块雷达输出候选相关实时代理热度并明确不冒充全市场净流入；财联社新闻支持关联股票提取并使用有边界超时的 HTTP 请求；调度与持仓盯盘环境开关已拆分；手动任务完成后页面自动刷新，后台重启会恢复无活跃任务支撑的调度残留状态。
- Web P7.5-D A 股交易日历接入已于 2026-06-04 完成代码实施与验收：新增 `TradingCalendarService`（日历查询、同步、状态判断）、`DataSyncService` 自动写入日历表、`SchedulerService` tick 日历检查与手动执行 warning、3 个 FastAPI 端点（calendar/today、calendar/sync、scheduler/jobs 返回日历状态）、前端日历状态条与 warn toast；定向回归 49 passed，`npm run lint` 与 `npm run build` 通过；完成报告归档到 `hot_stock_agent/docs/superpowers/reports/2026-06-04-P75-D-trading-calendar-completion.md`。

## 近期验证基线

- 最近完整测试：`88 passed`。
- Web P3 最近验收基线：`39 passed in 19.15s`，`npm run lint` 通过，`npm run build` 通过；运行态 `position-dashboard`、`monitor/run-once` 返回 200，浏览器持仓盯盘 Tab 与“执行盯盘”按钮可用，console 无 error/warn。
- Web P4 最近验收基线：P4/P2/P3 相关测试 `55 passed`，旧 Web 集成测试 `5 passed`，前端 `npm run lint` 与 `npm run build` 通过；完成报告已归档到 `hot_stock_agent/docs/superpowers/reports/2026-05-25-P4-strategy-memory-completion.md`。
- Web P5 最近验收基线：P5 定向测试 `13 passed`，P2/P3/P4 关键回归 `55 passed`，前端 `npm run lint` 与 `npm run build` 通过；完成报告已归档到 `hot_stock_agent/docs/superpowers/reports/2026-05-25-P5-manual-sell-review-completion.md`。
- Web P1-P5 真实页面端到端验收已于 2026-05-25 复验通过：页面克隆买入计划、确认买入、持仓盯盘、分批卖出/清仓、交易复盘、策略记忆真实交易统计均可用；验收报告归档到 `hot_stock_agent/docs/superpowers/reports/2026-05-25-P1-P5-web-e2e-acceptance.md`，基线文档归档到 `hot_stock_agent/docs/superpowers/specs/2026-05-26-p1-p5-web-acceptance-baseline.md`。
- Web P6 最近验收基线：P6 服务/API 测试 `4 passed`，P2-P5 关键回归 `13 passed`，P5 交易关闭 `6 passed`，前端 `npm run lint` 和 `npm run build` 通过；真实浏览器验收显示今日工作台 7 区块、运行盘前筛选按钮、刷新按钮可见，console 无 error/warn；Codex 验收报告归档到 `hot_stock_agent/docs/superpowers/reports/2026-05-26-P6-acceptance-report.md`。
- Web P7 设计基线：中文设计文档归档到 `hot_stock_agent/docs/superpowers/specs/2026-05-26-web-p7-postmarket-review-design.md`，Claude Code 执行计划归档到 `hot_stock_agent/docs/superpowers/plans/2026-05-26-web-p7-postmarket-review-implementation-plan.md`；实现前必须先按计划写失败测试。
- P7 后续路线基线：学习型交易辅助路线文档归档到 `hot_stock_agent/docs/superpowers/specs/2026-05-26-post-p7-learning-trading-roadmap.md`，后续 P7.5/P7.6/P7.7/P7.8/P8 设计应从该文档拆分，不要直接混入 P7 盘后复盘实现。
- 整体需求基线：总需求文档归档到 `hot_stock_agent/docs/superpowers/specs/2026-05-26-hot-stock-agent-overall-requirements.md`，后续给 Claude Code 的任何阶段计划都应优先引用该文档和对应阶段设计文档。
- Web P7.5 设计基线：系统维护、日志治理、本机定时任务、盘中 15 分钟检查、板块热钱雷达和财联社新闻雷达文档已归档；注意 09:30 不跑财联社新闻，新闻从 10:00 开始每 30 分钟运行。
- Web P7.5-A 最近验收基线：P7.5-A 定向测试 `20 passed`，P6/P5/P4 关键回归 `13 passed`，前端 `npm run lint` 与 `npm run build` 通过；完成报告归档到 `hot_stock_agent/docs/superpowers/reports/2026-05-26-P75-A-completion.md`。
- Web P7.5-B/C 修复最近验收基线：覆盖 P7.5、P7.6、P6 和交易核心链路的定向回归 `93 passed, 1 warning`，前端 `npm run lint` 与 `npm run build` 通过，Python `compileall` 通过；真实页面验收已通过：盘中检查完成后雷达自动刷新、候选代理流入/流出与龙头/领跌展示正常、财联社雷达完成后自动刷新、定时总开关可启停、浏览器控制台无 `error`。完成报告归档到 `hot_stock_agent/docs/superpowers/reports/2026-06-01-P75-scheduler-radar-repair-completion.md`。全量测试仍在历史测试段出现长时间阻塞。
- Web P7.5-D 最近验收基线：日历服务 7 + 调度 24 + API 契约 15 + 回归 3 = `49 passed`，前端 `npm run lint` 与 `npm run build` 通过；页面验收：定时任务区显示日历状态条（开市绿色/休市红色/不可用红色）、休市手动执行显示 warn toast、任务完成后自动刷新。完成报告归档到 `hot_stock_agent/docs/superpowers/reports/2026-06-04-P75-D-trading-calendar-completion.md`。
- 最近真实盘前验证目录：`hot_stock_agent/output/reports/20260515_v310_market_context_verify/`。
- 最近真实盘前验证：`market_context` 约 2.79 秒，`limit_list_d fast-fail within 70s` 生效，iwencai 板块日志已限制 Top3。
- 最近主要瓶颈：`candidate_pool` 约 18.07 秒；`collectors` 总耗时约 18.75 秒，其中 `popularity` 约 7.31 秒、`capital_flow` 约 4.75 秒、`institutional` 约 3.90 秒。

## 下一步优先级

1. P7.5-D 已验收通过，下一步复审已有 P7.6 疑似龙头标记和交易位实现，再决定是否进入 P7.7。
4. P7.6 验收重点检查：候选来源 A/B/C/D、来源层与交易层区分、疑似龙头、交易位、克隆买入计划继承交易位。
5. 继续避免实时失败后用本地历史文件伪装实时结果；历史行情只用于复盘、统计、回测和可追溯补齐。
6. 本机 `.env` 已取消 Git 跟踪并加入忽略规则；提交前仍需在服务侧轮换历史暴露过的密钥。

## 常用入口

- 盘前流程：`hot_stock_agent/scripts/run_premarket.py`
- 盘中流程：`hot_stock_agent/scripts/run_intraday_check.py`
- 主编排：`hot_stock_agent/agents/supervisor.py`
- 采集器：`hot_stock_agent/agents/collectors/`
- 本地数据：`hot_stock_agent/utils/local_data_store.py`
- 交易日历：`hot_stock_agent/services/trading_calendar_service.py`
- 数据源封装：`hot_stock_agent/utils/tushare_client.py`
- 质量报告：`hot_stock_agent/reports/quality_report.py`
- 当前总蓝图：`hot_stock_agent/MASTER_PLAN.md`

## 少读或不读

- `hot_stock_agent/data/`：本地快照和缓存，体量大，只在验证缓存命中时按文件名读取。
- `hot_stock_agent/output/reports/`：运行产物，默认只看最新目标目录的摘要文件。
- `hot_stock_agent/logs/`：命令日志，默认只看最近一次相关日志尾部。
- 根目录 `问题v*.md`、`备份planv2.md`、`proud-wishing-flute-v2.md`：历史资料，除非要追溯原始需求。
