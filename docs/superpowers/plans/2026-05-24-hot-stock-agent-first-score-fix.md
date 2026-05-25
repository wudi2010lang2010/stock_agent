# Hot Stock Agent 初排粗排评分为 0 修复计划

## 问题

Chrome 页面 `http://localhost:5174/` 中，Top20 卡片的“综合评分”正常，但“初排粗排评分”全部显示 `0.0`。

## 已验证链路

1. Chrome 页面显示的是 `score_details.first_score`。
2. 后端接口 `/api/v1/premarket/results` 返回的 `score_details.first_score` 已经是 `0.0`。
3. DuckDB `strategy_snapshots.first_score` 与 `score_details_json.first_score` 也都是 `0.0`。
4. `scoring_engine.calculate_scores()` 第一轮粗排计算了 `round1_scores`，但没有把粗排分写回每只股票的 `signals`。
5. `rank_aggregator.aggregate_ranks()` 生成 Top20 prediction 时没有输出 `first_score`。
6. `premarket_persistence.build_snapshot_rows()` 按 `item.get("first_score", 0)` 写库，因此最终只能落为 0。

## 修复范围

1. 在第一轮粗排完成时，把粗排分写入 `signals[code]["first_score"]`。
2. 在 Top20 聚合结果里输出 `first_score`。
3. 增加单元测试，保证粗排分不会在聚合、持久化链路中丢失。

## 不做内容

1. 不修改评分权重。
2. 不修改候选池策略。
3. 不回填旧快照数据；旧快照已经丢失粗排分来源，修复后需要重新跑盘前流程生成新快照。
