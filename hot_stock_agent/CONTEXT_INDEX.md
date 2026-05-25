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

## 近期验证基线

- 最近完整测试：`88 passed`。
- Web P3 最近验收基线：`39 passed in 19.15s`，`npm run lint` 通过，`npm run build` 通过；运行态 `position-dashboard`、`monitor/run-once` 返回 200，浏览器持仓盯盘 Tab 与“执行盯盘”按钮可用，console 无 error/warn。
- 最近真实盘前验证目录：`hot_stock_agent/output/reports/20260515_v310_market_context_verify/`。
- 最近真实盘前验证：`market_context` 约 2.79 秒，`limit_list_d fast-fail within 70s` 生效，iwencai 板块日志已限制 Top3。
- 最近主要瓶颈：`candidate_pool` 约 18.07 秒；`collectors` 总耗时约 18.75 秒，其中 `popularity` 约 7.31 秒、`capital_flow` 约 4.75 秒、`institutional` 约 3.90 秒。

## 下一步优先级

1. Web P4 优先做策略记忆统计：把每日盘前/盘中候选快照、买入计划、实际持仓和卖出结果沉淀为可统计样本，输出最近一周、一个月、一年胜率与收益表现。
2. P4 先做策略记忆和结果补齐，不先做复杂历史重放撮合引擎；回测引擎必须另有中文设计后再推进。
3. 不改候选池策略、评分权重、交易买卖规则，除非已有中文设计文档明确要求。
4. 继续避免实时失败后用本地历史文件伪装实时结果；历史行情只用于复盘、统计、回测和可追溯补齐。
5. 继续保留中文设计文档、中文执行记录、测试和真实流程验证。

## 常用入口

- 盘前流程：`hot_stock_agent/scripts/run_premarket.py`
- 盘中流程：`hot_stock_agent/scripts/run_intraday_check.py`
- 主编排：`hot_stock_agent/agents/supervisor.py`
- 采集器：`hot_stock_agent/agents/collectors/`
- 本地数据：`hot_stock_agent/utils/local_data_store.py`
- 数据源封装：`hot_stock_agent/utils/tushare_client.py`
- 质量报告：`hot_stock_agent/reports/quality_report.py`
- 当前总蓝图：`hot_stock_agent/MASTER_PLAN.md`

## 少读或不读

- `hot_stock_agent/data/`：本地快照和缓存，体量大，只在验证缓存命中时按文件名读取。
- `hot_stock_agent/output/reports/`：运行产物，默认只看最新目标目录的摘要文件。
- `hot_stock_agent/logs/`：命令日志，默认只看最近一次相关日志尾部。
- 根目录 `问题v*.md`、`备份planv2.md`、`proud-wishing-flute-v2.md`：历史资料，除非要追溯原始需求。
