# P7.6 疑似龙头标记 + 交易位 完成报告

**日期**: 2026-05-27
**状态**: 待 Codex 审查

## 实现范围

P7.6 在盘前 Top20 基础上新增疑似龙头标记、交易位和前端卡片增强：

1. DuckDB strategy_snapshots 新增 5 列 (dragon_type/confidence/reason/verify/trade_plan_json)
2. DragonIdentifier — 基于快照已有字段识别四种龙头类型
3. TradePlanGenerator — 按 A/B/C/D 层生成进场/止盈/止损
4. API 内联 enrichment — GET premarket/results 自动增强
5. 前端 dashboard Top20 卡片新增 🐉 龙头 + 交易位行

## 修改文件

| 文件 | 操作 | 说明 |
|------|------|------|
| `storage/db_initializer.py` | 修改 | DuckDB migration + 重建路径新增 5 列 |
| `services/dragon_identifier.py` | 新建 | 龙头识别：情绪/容量/趋势/补涨/暂无 |
| `services/trade_plan_generator.py` | 新建 | 交易位生成：A/B/C/D 四套打法 |
| `services/daily_dashboard_service.py` | 修改 | _build_premarket 查询新列 |
| `web/backend/app.py` | 修改 | get_premarket_results enrichment |
| `web/frontend/src/App.jsx` | 修改 | Top20 卡片龙头+交易位行 |
| `tests/test_web_p76_schema_contract.py` | 新建 | 1 test |
| `tests/test_web_p76_dragon_identifier.py` | 新建 | 6 tests |
| `tests/test_web_p76_trade_plan_generator.py` | 新建 | 5 tests |

## 龙头识别规则

| 类型 | 条件 | 置信度 |
|------|------|--------|
| 情绪龙头 | layer=A + core_1_3 + first_score ≥ 60 | 75 |
| 容量龙头 | layer=B + backup/core + total_score 同板块最高 | 60 |
| 趋势龙头 | total_score ≥ 70 | 50 |
| 补涨龙头 | backup_4_10 + 同板块有 core_1_3 龙头 | 55 |
| 暂无 | 以上皆不满足 | 0 |

## 交易位打法

| layer | 进场 | 止盈倍率 | 止损倍率 |
|-------|------|----------|----------|
| A | breakout_confirm | 1.10-1.15 | 0.96 |
| B | trend_follow | 1.10-1.15 | 0.95 |
| C | breakout_confirm | 1.06-1.08 | 0.97 |
| D | confirm_first | 1.08-1.11 | 0.96 |

## 测试结果

| 测试组 | 通过 |
|--------|------|
| P7.6 schema | 1 passed |
| DragonIdentifier | 6 passed |
| TradePlanGenerator | 5 passed |
| P7.5 全量回归 | 53 passed |
| P6/P5/P4 关键回归 | 13 passed |

前端: lint 0 errors, build 237ms

## 不变边界

- 不修改候选池构建、评分权重、交易规则
- 不新增 API 端点
- DragonIdentifier 只读 strategy_snapshots，不查外部数据源
- 所有文案中文
