# hot_stock_agent V3.7 Collector 质量优化设计

## 背景

V3.6 已经能输出 `data_quality_report.json` 和 `data_quality_report.md`，并记录盘前流程的大阶段耗时。2026-05-15 的验证结果显示：

- 总耗时：约 76.73 秒。
- `collectors` 阶段耗时：约 40.26 秒，是当前最大耗时来源。
- 通过日志人工拆分后可见：`popularity` 约 14.4 秒，`capital_flow` 约 11.3 秒，`market_context` 约 9.9 秒，`institutional` 约 4.5 秒，`technical` 约 0 秒。

问题在于，这些 collector 级耗时只存在日志里，没有进入结构化报告。后续如果要稳定优化接口、缓存、兜底策略，不能依赖人工翻日志。

## 目标

V3.7 的目标是让系统自动回答三个问题：

1. 哪个 collector 最慢？
2. 哪个 collector 的数据缺口最大？
3. 下一步应该优先优化哪个 collector？

本版本只做诊断和报告增强，不直接大改接口调用策略。

## 非目标

- 不调整候选池筛选规则。
- 不调整 Top20 排名权重。
- 不改实时数据失败后的本地回退规则。
- 不引入数据库。
- 不并发改造 collector。
- 不删除现有日志输出。

## 设计方案

### 1. `run_collectors()` 返回结构化元信息

在 `hot_stock_agent/agents/supervisor.py` 中保留原有返回结构，同时增加 `_meta` 字段：

```python
{
    "popularity": {...},
    "capital_flow": {...},
    "technical": {...},
    "market_context": MarketContext(...),
    "institutional": {...},
    "_meta": {
        "collectors": {
            "popularity": {
                "elapsed_seconds": 14.4,
                "status": "success",
                "datasets": {
                    "ths_hot": {"status": "available", "rows": 9},
                    "dc_hot": {"status": "missing", "rows": 0}
                }
            }
        }
    }
}
```

`_meta` 是保留字段，不参与评分，不传入各 collector 内部。现有消费者如果遍历 `collector_results.items()`，需要跳过 `_meta`。

### 2. 质量报告消费 `_meta`

在 `hot_stock_agent/reports/quality_report.py` 中新增：

- `collector_timings`：按耗时倒序展示 collector。
- `optimization_hints`：根据耗时、缺失数据集数量生成优化建议。

示例：

```json
{
  "collector_timings": [
    {
      "name": "popularity",
      "elapsed_seconds": 14.4,
      "status": "success",
      "missing_datasets": ["dc_hot"]
    }
  ],
  "optimization_hints": [
    {
      "priority": 1,
      "collector": "popularity",
      "reason": "耗时 14.4 秒，且存在 1 个缺失数据集",
      "suggestion": "优先检查慢接口、缓存命中率和兜底源触发情况"
    }
  ]
}
```

### 3. 报告 Markdown 增加可读摘要

`data_quality_report.md` 增加两个小节：

- `## Collector 耗时`
- `## 优化建议`

这样每次运行后，不打开 JSON 也能看到优化方向。

## 数据口径

collector 数据集状态沿用 V3.6 的 `_frame_status()`：

- DataFrame 非空：`available`
- DataFrame 空或 `None`：`missing`
- dict：`available`，行数为 key 数量

`market_context` 不是 dict，本版本只记录 collector 总耗时和成功状态，不拆内部字段。

## 风险与处理

- 风险：新增 `_meta` 可能被下游当作普通 collector。
  - 处理：质量报告和上下文增强逻辑应跳过 `_meta`。
- 风险：部分测试构造的 `collector_results` 没有 `_meta`。
  - 处理：报告函数必须兼容无 `_meta` 的旧结构。
- 风险：优化建议被误认为交易建议。
  - 处理：字段命名为 `optimization_hints`，只描述工程优化，不描述股票买卖。

## 验收标准

1. `run_collectors()` 返回 `_meta.collectors`，包含每个 collector 的耗时、状态、数据集状态。
2. 质量报告 JSON 包含 `collector_timings` 和 `optimization_hints`。
3. 质量报告 Markdown 包含 `Collector 耗时` 和 `优化建议` 小节。
4. 无 `_meta` 的旧输入仍能生成报告。
5. 全量测试通过。
6. 真实盘前流程能生成 V3.7 报告。

## 自检记录

- 无 TBD/TODO。
- 范围只包含 collector 结构化诊断和质量报告增强。
- 不改变评分、交易策略、实时数据回退规则。
- 输出面向工程优化，不输出买卖建议。
