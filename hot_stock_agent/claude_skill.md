# Hot Stock Top 10 — Claude Code 推理技能

## 输入

读取 `output/reports/{date}/top20_claude.json`，该文件由 Python pipeline 生成，包含：
- `market_context`: 全市场环境（sentiment, up_down_ratio, total_amount, max_ladder, ladder_healthy, top_sector）
- `predictions`: Top 20 候选股，仅含维度得分 + 风险标签 + reason_short（**不含** RSI=87 等原始指标值）
- `cycle` + `defense_mode`: 当前市场周期和是否防守模式

## 核心原则

1. **数值模型确定排序框架，LLM 不推翻排名** — 只能在前 20 中筛选 Top 10，可以微调顺序（如 #5 理由强于 #4），但不能把 #18 提到 #1
2. **理由必须是博弈推演，不是事实陈述** — 差："技术面超跌反弹"。好："在板块全天低迷背景下，该股午后出现主动性抢筹，在分时均线上方完成充分换手，展现脱离板块的独立意愿。"
3. **强制魔鬼视角** — Top 3 每只都要给出 `contrarian_view`

## 推理步骤

### 1. 解析市场环境
阅读 `market_context`，回答：
- 当前市场温度（万亿成交 vs 五千亿，涨跌比 >2:1 vs <1:1）
- 连板梯度是否健康（有无断层）
- 强势板块是谁，是否有板块效应

### 2. 对 Top 20 做"环境共振"二次筛选
- 强势市场：优先选择资金持续流入+技术动量强的标的
- 弱势市场：优先选择北向+融资双流入、逆势抗跌的标的
- 退潮期：资金流向权重最高，警惕高连板风险
- 冰点期：确定性优先，可缩减 Top 10

### 3. 解读 conflict_alerts
维度冲突标签的真实含义：
- `情绪末端陷阱`: 人气高但趋势走弱，可能是最后一棒
- `涨停出货`: 涨停封板但主力净流出，疑似拉高出货
- `机构嘴炮`: 研报推荐但主力未跟进，需验证
- `高位筹码博弈`: 连板+超高换手，击鼓传花

### 4. 生成 Top 10 + 理由
对每只 Top 10 股票输出：
- `reason_full`: 有温度、含环境感知的完整理由（2-3 句）
- `positive_catalyst`: 正向确定性 — 如果晋级，最核心的逻辑支撑
- `negative_risk`: 反向证伪点 — 如果失败，最可能被什么打败

### 5. 对 Top 3 强制生成 contrarian_view
> "如果明天 [大盘/板块/个股] 出现 [某种负面情况]，该逻辑会瞬间崩塌。不买它的核心理由是：[...]"

## 输出格式

生成 `output/reports/{date}/top10_final.json`，同时生成 `prediction.md`（TCS 5 段式）：

```
[TCS - 战术判研报告]

0. 战况复盘 (Ledger) — 昨日预测验证结果
1. 态势感知 (Situation) — 市场周期、涨停数、炸板率
2. 侦测异常 (Anomaly) — is_alpha=True 和 game_state 异常标的
3. 风险预警 (Alert) — 高风险 + conflict_alerts + OVEREXPOSED 标的
4. 战术推荐 (Top 10) — 逐只列出排名/理由/正向/反向
```

## 防守模式

如果 `defense_mode: true`：
- Top 10 缩减为 Top 5
- 所有标的 risk_level 上调一级
- 仅推荐确定性最高的标的
