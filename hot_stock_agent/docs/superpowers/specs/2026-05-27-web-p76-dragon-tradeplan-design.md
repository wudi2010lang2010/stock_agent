# Web P7.6 疑似龙头标记 + 交易位 设计文档

**日期**: 2026-05-27
**阶段**: Web P7.6
**前置**: P7.5 验收通过
**定位**: 盘前 Top20 从"列表"升级为"作战卡"

---

## 1. 目标

P7.6 不改候选池策略、不重构五维评分、不改交易规则。在现有盘前流程上新增：

1. **疑似龙头标记** — 基于 strategy_snapshots 已有字段识别龙头类型 + 置信度 + 理由 + 验证条件
2. **交易位** — 入场/止盈/止损，按来源层 (layer = A/B/C/D) 匹配不同打法

---

## 2. 不做范围

- 不改候选池构建逻辑、不改五维评分权重
- 不新增自动交易
- P7.7 实时行情悬浮卡不在本版
- 盘中实时验证不在本版 (P7.5-C 已有基础框架)

---

## 3. 数据设计

### 3.1 DuckDB strategy_snapshots 新增列

复用现有 `layer` 列 (A/B/C/D)，只新增：

| 列名 | 类型 | 说明 |
|------|------|------|
| `dragon_type` | VARCHAR | 情绪龙头/容量龙头/趋势龙头/补涨龙头/暂无 |
| `dragon_confidence` | INTEGER | 0-100，0 表示无龙头特征 |
| `dragon_reason` | VARCHAR | 多行拼接，每条一行 |
| `dragon_verify` | VARCHAR | 盘中验证条件，多行拼接 |
| `trade_plan_json` | VARCHAR | 交易位 JSON |

### 3.2 trade_plan_json 结构

```json
{
  "entry": {
    "price_zone_low": 10.20, "price_zone_high": 10.45,
    "condition": "开盘后放量站稳分时均价，且板块资金继续流入",
    "avoid": "高开超过5%且快速缩量回落时不追"
  },
  "take_profit": {
    "target_low": 11.20, "target_high": 11.80,
    "strategy": "第一目标止盈一半，剩余按移动止盈跟踪",
    "trailing_trigger_pct": 5.0, "trailing_drawdown_pct": 1.5
  },
  "stop_loss": {
    "hard_stop_price": 9.80,
    "condition": "跌破进场价-4%或板块同步走弱",
    "time_stop": "买入后两日未走强，降级观察"
  }
}
```

---

## 4. 疑似龙头识别规则

基于 strategy_snapshots 已有字段：`theme` (主题/题材标签)、`sector` (板块)、`total_score` (综合评分)、`first_score` (初排粗排)、`score_details_json` (评分明细)、`candidate_bucket` (交易层)、`trading_strategy_json` (交易策略描述)、`layer` (来源层)。

### 4.1 判定条件

| 龙头类型 | 必要条件 | 权重 |
|----------|----------|------|
| 情绪龙头 | layer=A + candidate_bucket=core_1_3 + first_score >= 60 | 高 |
| 容量龙头 | layer=B + candidate_bucket=core_1_3 or backup_4_10 + total_score 同板块最高 | 中 |
| 趋势龙头 | total_score >= 70 + sector 匹配 score_details 中主线概念 | 中 |
| 补涨龙头 | candidate_bucket=backup_4_10 + sector 内存在 core_1_3 的同板块龙头 | 高 |

### 4.2 置信度

```python
if 必要条件全部满足:
    confidence = 75-85 (条件数越少越确定，反之调低)
elif 必要条件部分满足:
    confidence = 40-65
else:
    dragon_type = "暂无", confidence = 0
```

### 4.3 输出

```text
疑似龙头：情绪龙头
置信度：78
理由：
- A层涨停/连板来源
- 核心Top1-3交易层
- 所属机器人板块
- 初排粗排评分 82.3
盘中验证：
- 板块继续流入
- 个股不炸板
- 分时不跌破均价
```

无龙头特征 → `dragon_type = "暂无"`，confidence = 0。

---

## 5. 交易位生成规则

### 5.1 分层打法

| layer | 进场类型 | 止盈倍率 | 止损倍率 |
|-------|----------|----------|----------|
| A | 分歧转一致、回封确认 | 1.10-1.15 | 0.96 |
| B | 放量站稳关键位 | 1.10-1.15 | 0.95 |
| C | 确认突破，不追第一波 | 1.06-1.08 | 0.97 |
| D | 二次确认 | 1.08 | 0.96 |

### 5.2 价格计算

所有价格基于 `reference_price`：
- 进场区间: `[ref * 0.98, ref * 1.02]`
- 止盈目标: `[ref * profit_ratio, ref * (profit_ratio + 0.05)]`
- 硬止损: `ref * stop_ratio`
- ref 为 None 时标记 `"trade_plan_json": null`

---

## 6. API 设计

`GET /api/v1/premarket/results` 在返回前检查首条 snapshot 的 `dragon_type` 是否为 NULL。若为 NULL，调用 DragonIdentifier + TradePlanGenerator 增强后写回 DuckDB，再返回。不新增 API。

---

## 7. 前端设计

Top20 卡片在现有评分/层级/题材信息下方新增一行：

```text
🐉 情绪龙头 · 78%  │  进场 10.20-10.45  │  止盈 11.20  │  止损 9.80
```

`dragon_type = "暂无"` 时显示 `🐉 暂无`。点击展开显示完整理由、验证条件和 trade_plan 详情。

克隆买入计划时：
- `planned_price` = entry.price_zone_low 到 price_zone_high 的中间价
- `notes` 追加 entry.condition + take_profit.strategy
- 离场策略默认值取自 trade_plan
