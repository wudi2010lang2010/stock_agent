# Hot Stock Agent V3.2 隔夜新闻源补充记录

## 目标

在 V3.2 已有“昨日复盘 + 题材映射”的基础上，补充隔夜新闻源，让盘前上下文能记录昨晚到今天早盘发生的新闻催化。

## 数据源选择

第一版优先使用已配置的同花顺 SkillHub / i问财新闻搜索能力：

- Skill ID：`news-search`
- 使用方式：复用 `IWENCAI_API_KEY` 和 `IWENCAI_BASE_URL`
- 查询对象：A股盘前早报、重点题材新闻、昨日强题材相关新闻

暂不新增不稳定网页抓取作为主来源。网页新闻后续可以作为二级补充，但不能成为唯一依据。

## 接入原则

- 新闻只作为辅助因子，不直接决定 Top20。
- 新闻必须映射到题材后再影响个股。
- 新闻源不可用时，`data_quality.news_available=false`，原盘前流程继续运行。
- 只保留标题、发布时间、来源、摘要、URL，不保存长正文。
- 如果新闻无法映射到已知题材，不强行造题材。

## 第一版映射方法

第一版使用保守关键词映射：

- 优先匹配昨日复盘已识别的强题材名称。
- 如果新闻标题或摘要包含题材名，则把该新闻加入对应题材。
- 对已有题材增加 `news_catalyst_score`，但加分上限仍受评分引擎限制。
- 不在第一版自动扩展大量关联个股，避免新闻误伤。

## 输出变化

`overnight_context.json` 增加：

- `news_items`
- `data_quality.news_available=true/false`

`overnight_context.md` 增加：

- “隔夜新闻”章节

## 验证方式

- 单元测试新闻搜索封装在无 API Key 或请求失败时返回空列表。
- 单元测试新闻能映射到已知题材。
- 单元测试上下文 Markdown 包含新闻章节。
- 完整测试通过后，用 `--output-suffix v32_news` 跑一次对照输出。

## 执行记录

- 已新增 `hot_stock_agent/utils/news_client.py`，封装财联社快讯、东财全球资讯和东财个股新闻。
- 已新增 `hot_stock_agent/tests/test_v32_news_client.py`。
- 已接入 `overnight_context.news_items`、`data_quality.news_sources`、`stock_news_risks`。
- 已在 `overnight_context.md` 输出“隔夜新闻”和“个股新闻风险”章节。
- 已完成测试：`python -m pytest hot_stock_agent -v`
- 测试结果：`46 passed, 35 warnings`
- 已完成对照运行：`python -u hot_stock_agent/main.py --mode pre_market --date 20260515 --force --output-suffix v32_news`
- 输出目录：`hot_stock_agent/output/reports/20260515_v32_news/`
- 新闻源状态：财联社、东财全球资讯、Top20 个股新闻均可用。
- 本次新闻数量：`91` 条。
- 个股新闻风险命中：`002782.SZ`、`603093.SH`、`002165.SZ`、`002254.SZ`。

## 当前限制

- 本次对照运行发生在下午，新闻源返回了 13:00 之后的新闻；正式盘前和历史回测必须增加时间边界，避免使用预测时点之后的新闻。
- 财联社和东财新闻已进入上下文和题材映射；Top20 个股新闻风险当前主要进入上下文报告，后续需要做二次评分或二次排序，才能让个股新闻风险完全影响 Top20 排名。

## 2026-05-15 追加执行记录：时间边界和阻塞修复

### 修复目标

盘前预测不能使用预测时点之后的新闻；同时真实运行时发现流程可能被外部数据源拖慢，需要定位并解决阻塞点。

### 已完成改动

- `run_premarket.py` 已支持 `--news-cutoff`，默认截止到交易日 `08:30:00`。
- `news_client.filter_news_before()` 已按发布时间过滤新闻，避免下午新闻进入早盘预测。
- `news_risk_adjuster.py` 已把 Top20 个股新闻风险用于二次扣分、重排和策略重建。
- `supervisor.run_collectors()` 已增加采集器开始、结束和耗时日志，便于追溯卡点。
- `capital_flow.collect()` 已对 Tushare 主资金限频后的 akshare 个股资金流备选做降级：
  - 只查询候选池前 3 只；
  - 单只查询 8 秒超时；
  - 输出单只检查耗时日志。

### 阻塞定位

第一次真实运行在 4 分钟内超时，未生成输出目录。通过重定向日志诊断确认：

- 候选池可完成；
- `popularity` 采集约 34.5 秒；
- 流程随后卡在 `capital_flow`；
- 原因是 `moneyflow_dc` 被 Tushare 限频后，备选路径逐只调用 akshare 个股资金流，最多 10 只且缺少单只超时保护。

### 验证结果

- 相关测试：`python -m pytest hot_stock_agent/tests/test_v3_capital_flow.py hot_stock_agent/tests/test_scoring.py -v`
  - 结果：`6 passed`
- 全量测试：`python -m pytest hot_stock_agent -v`
  - 结果：`48 passed, 35 warnings`
- 真实盘前运行：`python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v32_news_guard`
  - 结果：运行成功并生成报告。
  - 输出目录：`hot_stock_agent/output/reports/20260515_v32_news_guard/`

### 本次真实输出摘要

- 候选池：原始 206 只，过滤后 172 只。
- 新闻截止：默认 `2026-05-15 08:30:00`。
- 新闻数量：48 条。
- 未来新闻检查：0 条晚于 `2026-05-15 08:30:00`。
- 个股新闻风险命中：`002971.SZ`、`002165.SZ`、`002929.SZ`。
- 资金潮汐：`冰点`。
- 资金潮汐结论：轻仓观察，等待新主线确认。

### 剩余风险

- 真实运行总耗时仍约 255 秒，其中 `concept` 采集约 113.8 秒，是下一轮优化重点。
- 当前资金流备选只查前 3 只，速度稳定性提升，但覆盖率下降；后续可改成异步批量、缓存或盘后预热。
- 财联社和东财全球资讯在本次截止过滤后无有效早盘前新闻，主要有效新闻来自东财个股新闻。
