# P7.5-C 盘中雷达与财联社新闻雷达 — 阶段报告

**日期**: 2026-05-27
**状态**: 第三交付批次完成，待 Codex 审查

## 实现范围

P7.5-C 完成了盘中雷达和财联社新闻雷达服务：

1. IntradayRadarService — 盘中 checkpoint、Top20 状态分类、板块雷达
2. ClsNewsRadarService — 财联社新闻获取、去重、情绪分析、窗口分析
3. 盘中雷达 API — 5 个端点
4. 前端"盘中雷达"区块 — 工作台第 10 区块

## 修改文件

| 文件 | 操作 | 说明 |
|------|------|------|
| `services/intraday_radar_service.py` | 新建 | 盘中检查：Top20 快照、持仓摘要、板块雷达 |
| `services/cls_news_radar_service.py` | 新建 | 财联社新闻：获取/去重/情绪/窗口分析 |
| `tests/test_web_p75_intraday_radar_service.py` | 新建 | 5 tests |
| `tests/test_web_p75_cls_news_radar_service.py` | 新建 | 5 tests |
| `web/backend/app.py` | 修改 | 5 个盘中雷达 API |
| `web/frontend/src/App.jsx` | 修改 | 工作台第 10 区块"盘中雷达" |

## 新增 API

- `GET /api/v1/intraday/checkpoints` — 最近 50 条 checkpoint 列表
- `GET /api/v1/intraday/checkpoints/latest` — 最新 checkpoint 详情（含 Top20/持仓/板块）
- `POST /api/v1/intraday/run-once` — 手动执行一次盘中检查
- `GET /api/v1/intraday/sector-radar/latest` — 板块资金流向 Top5
- `GET /api/v1/intraday/news-radar/latest` — 财联社新闻最新分析

## IntradayRadarService

- `run_checkpoint(trade_date, time_label)`: 从 DuckDB strategy_snapshots 取 Top20 快照，从 SQLite 取持仓/提醒摘要，写入 intraday_checkpoints
- Top20 状态分类（第一版基于 candidate_bucket）
- 实时数据不可用时标记 data_status = "unavailable"
- 板块雷达第一版标记 unavailable，结构留空待后续数据源接入

## ClsNewsRadarService

- `run_window_analysis(trade_date, time_label)`: 获取 AKShare 财联社新闻，按时间窗口过滤，标题 hash 去重，写入 intraday_news_events + intraday_news_analysis
- 09:30 直接 reject，最早 10:00 执行
- 时间窗口: 前 30 分钟（10:00 分析 09:30-10:00 新闻）
- 情绪分类: 利好/利空/中性（关键词匹配）
- 板块关联: 关键词匹配 9 大板块
- AKShare 不可用时标记 data_status = "unavailable"

## 验收要点

| 验收项 | 结果 |
|--------|------|
| 09:30 不执行新闻分析 | 返回 data_status = "rejected" |
| 新闻去重（标题 hash） | 3 条含 1 重复 → 2 条有效 |
| 时间窗口过滤 | 10:05 的新闻不在 09:30-10:00 窗口中 |
| 接口失败标记 unavailable | mock 抛异常 → data_status = "unavailable" |
| Top20 快照写入 checkpoint | 5 个测试覆盖 |
| 实时数据失败不伪装 | data_status 明确标记 |
| 前端 lint/build | 0 errors, 274ms |

## 测试结果

| 测试组 | 通过 |
|--------|------|
| IntradayRadarService | 5 passed |
| ClsNewsRadarService | 5 passed |
| P7.5-B 回归 (scheduler + API) | 28 passed |
| P7.5-A 回归 (schema/event/maintenance) | 15 passed |
| P6/P5/P4 关键回归 | 13 passed |

前端: lint 0 errors, build 274ms

## 不变边界

- 不自动下单
- 不自动买入、不自动卖出
- 不接券商接口
- 实时数据失败标记 unavailable，不用历史数据伪装
- 09:30 不跑财联社新闻
- 盘中新发现默认不生成买入计划
