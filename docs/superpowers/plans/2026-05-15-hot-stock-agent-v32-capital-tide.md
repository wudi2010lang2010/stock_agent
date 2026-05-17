# Hot Stock Agent V3.2 资金潮汐层实施记录

## 目标

新增资金潮汐层，用来判断当前市场资金像水一样处于涨潮、高潮、退潮、冰点还是回流阶段，并影响评分和 Top5 交易策略。

## 输入数据

第一版使用已有数据，不新增外部依赖：

- `market_context`：涨跌比、成交额、最高板、市场情绪、强势板块。
- `overnight_context.market_review`：昨日涨停数、跌停数、连板高度、强题材。
- `overnight_context.themes`：题材强度、延续性、拥挤风险。
- 个股 `raw`：换手、量比、热榜、涨停、题材来源。

## 输出字段

`overnight_context.capital_tide` 增加：

- `phase`：涨潮、高潮、退潮、冰点、回流、未知。
- `market_water_level`：市场水位。
- `theme_tide_strength`：题材潮汐强度。
- `diffusion_score`：扩散程度。
- `crowding_score`：拥挤程度。
- `retreat_score`：退潮风险。
- `return_flow_score`：回流强度。
- `strategy_bias`：策略倾向。
- `reason`：中文判断原因。

## 接入方式

- `signal_processor` 增加 `capital_tide_score` 和 `tide_mismatch_penalty`。
- `scoring_engine` 把潮汐适配作为小幅加分/惩罚，不压倒原五维评分。
- `top5_strategy` 根据潮汐阶段调整买入时机、仓位和止损。
- `prediction.md` 输出资金潮汐判断。

## 风控规则

- 高潮期：不鼓励追后排，强调核心和分歧低吸。
- 退潮期：不输出积极追高计划，止损更严格。
- 冰点期：只允许轻仓试错。
- 回流期：只看核心股确认，后排降权。
- 涨潮期：允许突破买入，但仍需量价确认。

## 验证方式

- 单元测试不同市场输入能识别不同潮汐阶段。
- 单元测试退潮期 Top5 策略不输出积极追高。
- 单元测试潮汐字段写入 `overnight_context.json`。
- 完整测试通过后跑 `--output-suffix v32_tide` 对照输出。
