# Web P7.6 疑似龙头标记 + 交易位 Implementation Plan

**关联设计**: `hot_stock_agent/docs/superpowers/specs/2026-05-27-web-p76-dragon-tradeplan-design.md`
**交付批次**: P7.6-A → P7.6-B → P7.6-C

---

## 文件结构

- 修改: `hot_stock_agent/storage/db_initializer.py` (DuckDB migration + CREATE TABLE 重建路径)
- 新增: `hot_stock_agent/services/dragon_identifier.py`
- 新增: `hot_stock_agent/services/trade_plan_generator.py`
- 修改: `hot_stock_agent/web/backend/app.py` (get_premarket_results 内联 enrichment)
- 修改: `hot_stock_agent/web/frontend/src/App.jsx` (Top20 卡片增强)
- 新增测试: `test_web_p76_schema_contract.py`, `test_web_p76_dragon_identifier.py`, `test_web_p76_trade_plan_generator.py`
- 新增报告: `hot_stock_agent/docs/superpowers/reports/2026-05-27-P76-completion.md`

---

## 任务 1：P7.6-A — Schema + DragonIdentifier

### 步骤 1：Schema

在 `db_initializer.py` 两处更新 strategy_snapshots 定义（CREATE TABLE IF NOT EXISTS + 重建路径），新增列：

```
dragon_type VARCHAR
dragon_confidence INTEGER
dragon_reason VARCHAR
dragon_verify VARCHAR
trade_plan_json VARCHAR
```

在 `_migrate_duckdb_columns()` 追加迁移条目。

### 步骤 2：DragonIdentifier 失败测试

`test_web_p76_dragon_identifier.py`，覆盖：

- layer=A + core_1_3 + first_score ≥ 60 → 情绪龙头
- layer=B + backup_4_10 + total_score 同板块最高 → 容量龙头
- 无匹配 → dragon_type = "暂无"，confidence = 0
- 含 sector 字段时输出 dragon_verify 不为空
- 空列表输入返回空列表

### 步骤 3：实现

```python
class DragonIdentifier:
    def identify(self, snapshots: list[dict]) -> list[dict]:
        """
        基于 strategy_snapshots 已有字段（layer/total_score/first_score/
        candidate_bucket/sector/theme）识别疑似龙头类型。
        不查询外部数据源。
        """
```

判断规则见设计文档 §4.1。

### 步骤 4：验证

```bash
pytest hot_stock_agent/tests/test_web_p76_schema_contract.py hot_stock_agent/tests/test_web_p76_dragon_identifier.py -q
```

---

## 任务 2：P7.6-B — TradePlanGenerator

### 步骤 1：失败测试

`test_web_p76_trade_plan_generator.py`，覆盖：

- layer=A → entry.price_zone 基于 ref_price * 0.98 ~ 1.02，profit_ratio=1.10
- layer=C → profit_ratio=1.06，更保守
- reference_price=None → trade_plan_json = None
- trade_plan 内 entry/take_profit/stop_loss 三部分齐全

### 步骤 2：实现

```python
class TradePlanGenerator:
    PLAYBOOK = {
        "A": {"profit_ratio": 1.10, "stop_ratio": 0.96},
        "B": {"profit_ratio": 1.10, "stop_ratio": 0.95},
        "C": {"profit_ratio": 1.06, "stop_ratio": 0.97},
        "D": {"profit_ratio": 1.08, "stop_ratio": 0.96},
    }

    def generate(self, snapshots: list[dict]) -> list[dict]:
```

### 步骤 3：验证

```bash
pytest hot_stock_agent/tests/test_web_p76_trade_plan_generator.py -q
```

---

## 任务 3：P7.6-C — API enrichment + 前端

### 步骤 1：API 内联 enrichment

修改 `app.py` 的 `get_premarket_results()`：

```python
# 返回前检查首条 snapshot 是否缺少 dragon_type，若是则自动增强
if results and results[0].get("dragon_type") is None:
    from hot_stock_agent.services.dragon_identifier import DragonIdentifier
    from hot_stock_agent.services.trade_plan_generator import TradePlanGenerator
    results = DragonIdentifier().identify(results)
    results = TradePlanGenerator().generate(results)
    # 写回 DuckDB (按 snapshot_id UPDATE)
```

不新增 API 端点。

### 步骤 2：前端 Top20 卡片增强

现有工作台卡片新增一行：

```jsx
{dragon_type !== '暂无' && (
  <div>🐉 {dragon_type} · {dragon_confidence}%  |  进场 {entry_low}-{entry_high}  |  止盈 {target_low}  |  止损 {hard_stop}</div>
)}
{dragon_type === '暂无' && <div>🐉 暂无</div>}
```

展开面板显示完整理由、验证条件和 trade_plan 详情。

### 步骤 3：克隆计划带入

`handleCloneToPlan` 解析 `stock.trade_plan_json`：
- `planned_price` = `(entry.price_zone_low + entry.price_zone_high) / 2`
- `notes` 追加 `entry.condition` + `take_profit.strategy`

### 步骤 4：前端验证

```bash
cd hot_stock_agent/web/frontend && npm run lint && npm run build
```

---

## 约束

1. 不修改候选池构建、评分权重、交易规则
2. 不新增 API 端点（enrichment 复用现有 GET premarket/results）
3. DragonIdentifier 只用 strategy_snapshots 已有字段，不查询外部数据源
4. 所有用户可见文案中文
5. 每批完成后写阶段报告
