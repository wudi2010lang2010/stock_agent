# Hot Stock Agent V3.16 报告可信度与审计口径设计

## 背景

V3.15 解决了报告可执行性，但 V3.15 验证过程中暴露了 6 个可信度问题：

1. `20:09` 还在输出"盘中补跑"，实为"盘后回放"
2. `short_emotion` 和 `market_context` 的涨跌停数混用，口径不清
3. 主线板块"云办公"与 Top3 "华工科技"之间没有题材归属关系
4. "转融券标的""融资融券"等属性标签进入了题材确认和入场条件
5. `market_context_quality=high` 但实际缺了 dc_hot、daily 等数据源
6. 三个输出 JSON 没有自述角色，消费端可能选错文件

## 目标

让报告在任何时间点、任何数据缺失情况下都诚实表达"我基于什么数据、什么口径、做出什么判断、这些判断能否用于实盘"。

## 非目标

- 不改变评分权重
- 不改变原始排名
- 不改变候选池来源
- 不新增自动下单

## 方案

### 1. run_phase 四阶段（Asia/Shanghai 时区）

时间判断使用 `zoneinfo.ZoneInfo("Asia/Shanghai")`，不使用系统本地时间。

| 条件 | run_phase | mode（报告中） | 警告语 |
|------|-----------|---------------|--------|
| < 09:15 | 盘前 | pre_market | 无 |
| 09:15-09:30 | 竞价阶段 | auction | "当前处于竞价阶段，不可按盘前计划直接执行" |
| 09:30-15:00 | 盘中补跑 | late_premarket | "当前已过开盘时间，本报告只能作为盘中补充观察，不可按盘前计划直接执行" |
| >= 15:00 | 盘后回放 | post_market_replay | "报告生成时间已过当日收盘，不可用于当天实盘执行，只能用于复盘验证" |

### 2. 情绪双口径

`short_emotion_snapshot` 和 `market_context` 各自增加：

```
basis_date: "20260518"
source: "上一交易日收盘" | "实时盘中" | "实时盘后"
```

报告中情绪区分为两部分：
- "复盘口径（overnight_review，basis_date=X，source=Y）：涨停82，连板高度6"
- "市场上下文口径（market_context，basis_date=X，source=Y）：涨停82，连板高度6"

不一致时用 `⚠️` 警告标注。

### 3. 主线板块归属 + theme_aliases

为每只 Top3 候选股增加 `sector_membership` 字段：

- `main_sector`: Top3 属于当前主线板块 → "主线候选"
- `related_sector`: 题材关键词有交集 → "套利候选"
- `unrelated`: 无关联 → "非主线候选"

不能只做严格字符串匹配，需要 `THEME_ALIASES` 映射：

```python
THEME_ALIASES = {
    frozenset({"云办公", "在线办公", "远程办公", "协同办公"}),
    frozenset({"AI算力", "算力租赁", "液冷服务器", "数据中心"}),
    frozenset({"机器人", "机器人概念", "智能制造"}),
}
```

匹配逻辑：如果 `top_sector_name` 和个股 `concept_tags` 属于同一 alias 组，视为 main_sector。

### 4. 题材黑名单 + 审计输出

定义 `THEME_EXCLUDE_TAGS`:
```
转融券标的, 融资融券, 融资标的股, 融券标的股, 沪股通, 深股通,
标普道琼斯A股, MSCI, 机构重仓, 富时罗素, 转融通, 同花顺中证100,
同花顺漂亮100, 深股通标的, 沪股通标的, 陆股通标的
```

这些标签不进入 `strong_themes`、`sector_confirmation`、`entry_conditions`、`_select_execution_theme`。

过滤后，在报告 JSON 中增加 `excluded_theme_tags` 字段，列出被过滤掉的标签，便于审计。

### 5. 全局数据质量 - 明确判定规则

`data_quality_report.json` 增加 `global_data_quality`，有明确判定规则：

**high**：核心执行字段完整，缺失不影响主报告判断。
- 条件：`market_context`、`limit_stats`、`daily_basic`、`factor_pro` 全部可用
- dc_hot、hsgt_top10、daily 等非核心缺失不影响

**degraded**：缺失影响热度/资金/题材任一核心维度，但仍可生成观察报告。
- 条件：核心数据可用，但 dc_hot、moneyflow_dc、concept_detail 等影响精细化评分的源缺失

**low**：缺失 `market_context`、`limit_stats`、`daily_basic`、`factor_pro` 等核心数据。
- 不允许输出 Top3 执行策略，报告只输出观察清单。

### 6. 产物角色

三个 JSON 各增加 `artifact_role`:

| 文件 | artifact_role |
|------|--------------|
| top20_full.json | debug_full_dump |
| top20_report_input.json | report_input |
| top20_claude.json | model_compression_input |
