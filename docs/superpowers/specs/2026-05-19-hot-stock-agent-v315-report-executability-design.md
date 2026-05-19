# Hot Stock Agent V3.15 报告可执行性与个人交易过滤设计

## 背景

V3.14 已修复 `MarketContext` 数据基准、质量标记和市场许可仲裁。20260519 真实盘前补跑报告已经能够正确显示：

- 数据基准：`20260518 上一交易日收盘`
- 数据质量：`high`
- 市场许可：`低仓试错`

但报告仍存在执行语义问题：生成时间已经过 09:30，却仍表现为纯盘前报告；市场许可不足时 Top3 仍呈现为核心候选并输出完整交易策略；部分候选虽然漏斗检查大盘不通过，仍缺少自动降级表达；风险标签中“换手异常”过度泛化；报告没有结合用户当前账户约束给出可交易性提示。

V3.15 的目标不是让系统自动交易，也不是改变模型评分，而是把报告从“模型推荐结果”整理成“用户可执行观察清单”。

## 目标

- 过开盘时间补跑 `pre_market` 时，报告明确标记为盘中补跑观察，不再伪装成纯盘前计划。
- 市场许可不足或 Top3 漏斗大盘不通过时，Top3 自动降级为观察候选。
- 降级后不输出积极买入语气，默认表达为“等待盘中确认，不追高”。
- 给每只候选增加个人交易过滤结果，说明是否适合当前账户交易、最大可买手数和降级原因。
- 细分高换手风险标签，减少“换手异常”泛化。
- 数据质量报告能统计细分后的换手风险标签。

## 非目标

- 不改变原始候选池来源。
- 不改变评分权重。
- 不改变原始排名。
- 不新增自动下单。
- 不重构数据源。
- 不把个人过滤规则变成硬删除规则。不可交易股票仍可作为观察池中的市场风向样本，但不能输出交易计划。
- `personal_filter` 只影响报告表达，不改变 `rank`，不删除候选股，不改变评分，不改变 `top20_full.json` 的原始排序。

## 总体方案

采用“报告执行层适配”方案。

原始评分和排名保持不变。评分完成后、报告输出前增加一层执行适配逻辑，负责把模型结果转换为适合当前用户执行的报告表达：

1. 判断报告运行阶段：正常盘前、盘中补跑。
2. 判断市场许可是否足够。
3. 读取或计算 Top3 漏斗检查中的 `market_allowed`。
4. 应用 `personal_filter`。
5. 生成报告级降级状态。
6. 生成候选级可交易性、最大可买、降级原因和报告用策略。

这样做可以避免个人账户约束污染评分系统，也能保留原始排名用于复盘。

## Task 1：报告时间语义修复

### 字段

在报告输入上下文中增加运行阶段字段：

- `run_phase`: 报告运行阶段。
- `is_late_premarket`: `mode=pre_market` 且生成时间晚于 09:30 时为 `true`。
- `late_warning`: 过开盘补跑提示。

当 `mode=pre_market` 且当前时间晚于 09:30：

```python
run_phase = "盘中补跑"
is_late_premarket = True
late_warning = "当前已过开盘时间，本报告只能作为盘中补充观察，不可按盘前计划直接执行。"
```

时间边界：

- `09:29` 不算盘中补跑。
- `09:30` 及以后算盘中补跑。

### Markdown 表达

普通盘前：

```markdown
# A股热门股票盘前交易辅助报告
```

盘中补跑：

```markdown
# A股热门股票盘中补跑观察报告
```

并在标题下增加提示：

```markdown
> 当前已过开盘时间，本报告只能作为盘中补充观察，不可按盘前计划直接执行。
```

### 边界

V3.15 只解决“过 09:30 不再伪装成纯盘前”。若 15:00 后运行，本版仍统一标记为“盘中补跑”，不额外拆分“盘后补跑”。后续可单独扩展。

## Task 2：市场许可驱动报告降级

### 报告级降级条件

满足任一条件，则报告进入观察降级状态：

- `market_context.market_permission != "可进攻"`
- Top3 中任一候选的 `funnel_checks.market_allowed == "不通过"`

### 降级后报告表达

Top3 标题从：

```markdown
## Top3 核心候选
```

改为：

```markdown
## Top3 优先观察候选
```

并增加提示：

```markdown
> 当前市场许可不足，Top3 只代表观察优先级，不代表开仓顺序。
```

### 策略降级

降级状态下，报告用策略必须满足：

```python
trading_strategy.buy_timing = "等待盘中确认，不追高"
```

如果原始策略存在，保留在结构化数据中作为追溯字段，例如：

```json
"trading_strategy_original": {...}
```

报告中只展示降级后的策略表达。

## Task 3：个人交易过滤 personal_filter

新增模块：

```text
hot_stock_agent/trading/personal_filter.py
```

默认配置先写死，后续再迁移到 `settings`：

```python
DEFAULT_PERSONAL_PROFILE = {
    "capital": 19000,
    "max_single_position_pct": 0.35,
    "min_lot": 100,
    "allow_star_market": False,
    "allow_bj": False,
    "allow_new_third_board": False,
    "max_stock_price": 80.0,
}
```

每只股票输出：

```json
"personal_filter": {
  "tradable": true,
  "max_affordable_lots": 3,
  "estimated_position_amount": 6000,
  "warnings": [],
  "block_reasons": []
}
```

### 过滤规则

- `688xxx.SH`: 不可交易，`block_reasons` 增加 `科创板权限/风险不适合当前账户`。
- `.BJ`: 不可交易，`block_reasons` 增加 `北交所权限/风险不适合当前账户`。
- 新三板：不可交易，`block_reasons` 增加 `新三板不适合当前账户`。
- 股价 `> 80`: 不直接屏蔽，但 `warnings` 增加 `高价小资金不友好`。
- 单票建议金额上限：`capital * max_single_position_pct`，默认 `19000 * 0.35 = 6650`。
- 按 100 股一手计算：

```python
max_affordable_lots = floor(max_position_amount / (price * 100))
estimated_position_amount = max_affordable_lots * price * 100
```

- 若 `max_affordable_lots <= 0`，则不可交易，`block_reasons` 增加 `单票仓位纪律下不足一手`。

### 表达原则

`personal_filter` 不改变原始排名。不可交易股票可以保留在 Top10 或观察池，但报告中必须明确“不适合当前账户”，且不输出可执行买入计划。

## Task 4：换手异常标签细分

新增函数：

```python
def classify_turnover_risk(turnover_rate, pct_chg, close, open, high, low, volume_ratio) -> str:
    ...
```

输出标签：

- `健康高换手`: 上涨、收盘承接较好、未明显冲高回落、量比合理。
- `高位爆量分歧`: 换手高且量比高。
- `放量滞涨`: 量比高但涨幅弱。
- `冲高回落`: 上影明显。
- `换手异常`: 兜底标签。

### 建议判定顺序

1. 上影明显优先判为 `冲高回落`。
2. 高换手且高量比判为 `高位爆量分歧`。
3. 高量比但涨幅弱判为 `放量滞涨`。
4. 高换手上涨且收盘强判为 `健康高换手`。
5. 剩余情况才用 `换手异常`。

具体阈值在计划阶段结合现有风险标签逻辑确定，原则是先保持保守、可测试、可解释。

### 范围约束

换手风险细分只替换风险标签表达和质量报告统计，不修改评分权重，不改变排序，不扩大候选池。

## Task 5：报告输出改造

### Top3 区块

市场许可不足时：

```markdown
## Top3 优先观察候选

> 当前市场许可不足，Top3 只代表观察优先级，不代表开仓顺序。
```

### 单票新增字段

每只 Top3 增加：

```markdown
- 可交易性：可交易 / 不适合当前账户 / 需降低仓位
- 最大可买：X 手，约 Y 元
- 降级原因：大盘不通过 / 市场许可不足 / 高价小资金不友好 / 科创板不可交易
```

### 降级原因合并规则

降级原因来自三类来源：

- 报告级：市场许可不足、盘中补跑。
- 漏斗级：大盘不通过、板块不确认、技术不确认、资金不确认。
- 个人账户级：科创板不可交易、北交所不可交易、新三板不可交易、高价小资金不友好、单票仓位纪律下不足一手。

报告应展示合并后的中文原因，避免重复堆叠。

## Task 6：测试

新增测试文件：

```text
hot_stock_agent/tests/test_v315_report_executability.py
hot_stock_agent/tests/test_v315_personal_filter.py
hot_stock_agent/tests/test_v315_turnover_risk.py
```

至少覆盖：

1. 09:30 后 `pre_market` 自动标记为盘中补跑。
2. `market_permission=低仓试错` 时 Top3 标题降级。
3. `market_allowed=不通过` 时不输出积极交易语气。
4. `688xxx.SH` 被 `personal_filter` 标记为不可交易。
5. 股价 147 元时标记小资金不友好。
6. 19000 本金、35% 单票仓位、100 股一手时，正确计算可买手数。
7. 高换手上涨和高换手冲高回落能打不同标签。
8. `data_quality_report` 风险摘要能展示细分换手标签。

## 验证命令

聚焦测试：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v315_report_executability.py hot_stock_agent/tests/test_v315_personal_filter.py hot_stock_agent/tests/test_v315_turnover_risk.py -q
```

全量测试：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests -q
```

真实流程验证：

```powershell
python hot_stock_agent/main.py --mode pre_market --date 20260519 --force --output-suffix v315_executability_verify --news-cutoff "2026-05-19 08:30:00"
```

## 验收标准

- 11:05 这类补跑报告不再伪装成纯盘前报告。
- 市场许可不足时，Top3 自动降级为观察候选。
- Top3 即使有 `trading_strategy`，也不能出现积极追高语气。
- 每只股票有 `personal_filter` 字段。
- 科创板、北交所、高价股能被识别。
- 风险标签不再全部泛化为“换手异常”。
- `data_quality_report.md` 能统计细分换手标签。
- 全量测试通过。
- 不改变原始评分权重和排名逻辑。
- `prediction.md`、`top20_report_input.json`、`data_quality_report.md` 三处输出保持一致。

## 执行补充要求

1. `personal_filter` 只影响报告表达，不改变原始排名，不删除候选股，不改变评分。
2. 不可交易股票可以保留在 Top10/观察池中，但不能输出完整交易计划，只能输出观察说明。
3. `09:29` 不算盘中补跑；`09:30` 及以后算盘中补跑。
4. 换手风险细分只替换风险标签表达，不修改评分权重和排序。
5. 本版本优先保证 `prediction.md`、`top20_report_input.json`、`data_quality_report.md` 三处输出一致。
6. 如果实现过程中发现改动范围过大，优先完成 Task 1、Task 2、Task 3，Task 4 换手细分可以单独提交。

## 风险与后续

- V3.15 的个人过滤是报告表达层，不是交易系统，不能替代人工判断。
- 交易时间语义后续可以扩展为：盘前、盘中补跑、盘后补跑。
- 个人配置后续应移入 `settings` 或用户画像文件，避免长期写死。
- 高换手细分标签需要后续用真实报告复盘微调阈值。
