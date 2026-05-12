# A股热门股票 Top 10 预测 Agent 系统 - 最终实施计划 v2

## Context

在 D:/claude_project 空项目中，从零搭建一个 Python 分析系统，用于预测 A 股即将成为热门前 10 的股票。

**架构原则：**
- MCP 工具是 Claude Code 的感知器官，Python 代码**不能**直接调用。改由 Python 通过 tushare + baostock + akshare 多数据源批量获取数据，Claude Code 负责驱动流程和生成自然语言报告。
- 使用顺序执行管线。safe_call 采用非阻断式轻量重试（2次×5s），全局限流间隔 0.8 秒（Phase 1 实测校准）。tushare 限流接口自动降级到 akshare backup。

系统定位为 **"盘前预测 + 开盘校验 + 盘中轻量监控"系统**：
- **盘前预测**：交易日上午 8:30 前运行，基于前一交易日数据预测当日热门股 Top 10
- **开盘校验**：9:35 快照扫描 Top 20，确认/证伪盘前逻辑（非重新评分）
- **盘中轻量快照**：10:00~14:30 每 30 分钟用 `rt_k` 做轻量快照（仅大盘/板块/个股价格对照，不修改分数/排名）
- 已裁剪：盘中完整再评分、Sentry 哨兵脉冲引擎（EOD 数据延迟是硬约束，免费账户无实时高频接口）

> **范围扩展决策记录：** 盘中轻量快照（10:00~14:30 共 6 个时间点，仅 `rt_k`）属于可接受的扩展。原裁剪指"盘中完整再评分"和"Sentry 哨兵引擎"——轻量快照不涉及重新评分或分数/排名修改。如需未来扩展到完整再评分，需走独立决策流程。

---

## 一、核心架构

```
Claude Code (orchestrator)
    │
    ├── 执行 Python 脚本 → tushare pip 包 → 批量获取数据 → 输出 JSON
    │
    └── 读取 JSON 结果 → 分析 + 生成报告
```

**分工原则（Phase 2.0 升级）：**
- **Python 负责**：数据采集、标准化计算、五维数值评分、风险标签检测、市场环境数据汇总 → 输出两份结构化 JSON（`top20_full.json` 全量数据 + `top20_claude.json` 仅维度分+风险标签）
- **Claude Code 负责**：作为"首席策略官"，读取 `top20_claude.json` 后执行：
  - 解析市场环境（大盘温度、情绪周期）
  - 对 Top 20 做"环境共振"语义二次筛选，产出最终 Top 10
  - 生成有温度的理由（含环境感知）
  - 输出博弈分析：正向确定性逻辑 + 反向证伪点
- **核心原则**：数值模型确定排序框架，LLM 不推翻排名，只增加解释和博弈推理
- **输入过滤**：给 Claude 的 JSON 仅传维度得分+风险标签，不传原始指标值（如 RSI=87），防止 LLM 训练常识推翻评分体系

---

## 二、主流程 Pipeline（盘前预测）

```
                              START
                                |
                        +=======v=======+
                        |  supervisor   |  (候选池构建, ~120-150 只)
                        +=======+=======+
                                |
                        +=======v=======+
                        | 6x顺序        |
                        | Collectors    |  (热度/资金/技术/题材/MarketContext/机构)
                        +=======+=======+
                                |
                        +=======v=======+
                        |process signals|  (原始→标准化 0-100)
                        +=======+=======+
                                |
                        +=======v=======+
                        |calc scores   |  (五维加权 + 双轮)
                        +=======+=======+
                                |
                        +=======v=======+
                        |aggregate     |  (排序 + copilot冲突检测 + game_state)
                        |ranks         |
                        +=======+=======+
                                |
                        +=======v=======+
                        |generate_json |  → top20_full.json + top20_claude.json
                        +=======+=======+
                                |
                        Claude Code 读取 top20_claude.json
                                |
                        +=======v=======+
                        | 语义推理      |  (环境共振 + 博弈分析 + reason_full)
                        +=======+=======+
                                |
                        +=======v=======+
                        | 最终 Top 10   |  + alpha_thesis + contrarian_view
                        +=======+=======+
                                |
                               END
```

采集为顺序执行（受全局限流控制）：

```python
def run_collectors(candidate_pool, trade_date, prev_date, prev_date2) -> dict:
    results = {}
    for name, fn in [
        ("popularity",    collect_popularity),
        ("capital_flow",  collect_capital_flow),
        ("technical",     collect_technical),
        ("concept",       collect_concept),
        ("market_context",collect_market_context),
        ("institutional", collect_institutional),
    ]:
        try:
            results[name] = fn(candidate_pool, trade_date, prev_date, prev_date2)
        except Exception as e:
            print(f"[{name}] 采集失败: {e}")
            results[name] = None
    return results
```

---

## 三、全市场环境上下文 (MarketContext)

新增第 6 个 Collector：`market_context_collector.py`，捕捉数值模型无法体现的环境温度。

| 环境信号 | 数据来源 | 说明 |
|---------|---------|------|
| 涨跌家数比 | `daily` 全市场汇总 | 上涨数/下跌数，判断整体情绪 |
| 全市场成交额 | `daily_info` | 万亿 vs 五千亿量级的市场判若两人 |
| 连板梯度健康度 | `limit_step` + `limit_list_d` | 最高板数、有无断层（如 3→2→1 无 4 = 断层） |
| 板块整体涨幅 | `dc_concept.pct_change` | 候选股所属板块的共振强度 |
| 板块龙头封板 | `dc_concept.lead_stock_code` + `limit_list_d` | 板块内是否有核心龙头先于候选股封板 |

注意：第一版**不引入外部新闻/政策**（延迟和不确定性大，后续迭代再加）。

### MarketContext 数据模型

```python
class MarketContext(BaseModel):
    trade_date: str
    up_count: int                # 上涨家数
    down_count: int              # 下跌家数
    up_down_ratio: float         # 涨跌比
    total_amount: float          # 全市场成交额(亿)
    sentiment: str               # 情绪标签: 强势/中性/弱势
    max_ladder: int              # 最高连板数
    ladder_healthy: bool         # 连板梯度是否健康(无断层)
    top_sector_name: str         # 最强板块名称（来自 dc_concept.strength 排序 Top 3）
    top_sector_pct: float        # 最强板块涨幅
```

---

## 四、候选池构建规则

`agents/supervisor.py` 的 `build_candidate_pool(trade_date)` 按以下规则获取去重后的 ~120-150 只候选池：

| 来源 | 接口 | 规则 | 预计数量 |
|------|------|------|---------|
| 连板池 | limit_list_d | 连板数 ≥ 2（前一交易日） | 5~15 |
| 同花顺热榜 | ths_hot | Top 50（前一交易日） | 50 |
| 东财热榜 | dc_hot | Top 50（前一交易日） | 50 |
| 活跃异动 | daily_basic | 换手率 Top 50 **∪** 量比 Top 50 | ~70 |
| **并集去重** | | | **~120-150** |

过滤规则：
- 剔除名称含 ST/\*ST、停牌股、北交所（.BJ）
- 动态剔除：成交额 < 1亿 或 换手率 < 1%（低流动性，无博弈价值）

---

## 五、风险提示体系

每只 Top 10 预测股票附带风险标签，基于已有数据生成，无额外交互。

### 风险信号定义

| 风险类型 | 数据来源 | 触发条件 |
|---------|---------|---------|
| 连板过热 | limit_list_d.limit_times | 连板 ≥ 3 |
| 高位超买 | stk_factor_pro.rsi_6 | RSI > 85 |
| 换手异常 | daily_basic.turnover_rate | > 20% |
| 炸板风险 | limit_list_d.open_times | 开板次数 ≥ 2 |
| 资金背离 | moneyflow_dc.net_mf_amount | 涨停 且 主力净流出 |
| 即将解禁 | iwencai event-query | 解禁日期 ≤ 5 个交易日 |
| 业绩预警 | iwencai event-query | 业绩预降/亏损公告 |
| 大股东质押 | iwencai event-query | 质押比例 > 60% |

> stk_nineturn 因 40203 无权限已移除（API 实测确认不可用）。

### 风险等级

| 等级 | 条件 |
|------|------|
| 🟢 低风险 | 0-1 个风险信号 |
| 🟡 中风险 | 2 个风险信号 |
| 🔴 高风险 | ≥ 3 个风险信号，或 连板≥3 / 即将解禁 / 业绩预警 (直接高风险) |
| 风险类型 | 5 种技术面 + 3 种事件面 (v2.3 新增) |

### 输出格式

JSON 报告中每个预测增加 `risk_level` 和 `risk_flags` 字段：

```json
{
  "rank": 1, "ts_code": "000858.SZ", "name": "五粮液",
  "total_score": 87.3,
  "risk_level": "低",
  "risk_flags": [],
  "reason_brief": "...",
  "risk_note": "无明显风险信号"
}
```

---

## 六、数据源架构（v2.1 扩展）

在原有 tushare 基础上，引入 baostock 和 mootdx 解决技术维度和实时数据瓶颈。

| 数据源 | 用途 | 接入方式 | 限流 |
|--------|------|---------|------|
| tushare | 概念分类(dc_concept)、券商金股(broker_recommend) | pip token | 退役为主力，保留 2 个独有能力 |
| **baostock** | 技术维度 OHLCV → 本地自算指标 | pip 无鉴权 | 无 |
| **腾讯财经** | PE/PB/市值/换手率/量比/涨跌停 (替代 daily_basic) | HTTP GET | 无 (10次/2.8s) |
| **同花顺热点** | 强势股+题材归因 reason tags (替代 ths_hot) | HTTP GET | 无 (0.45s) |
| **同花顺北向** | 262分钟实时北向资金 (替代 hsgt_top10) | HTTP GET | 无 (0.8s) |
| **东财 reportapi** | 研报+评级+三年EPS (替代 report_rc) | HTTP GET | 无 (0.29s) |
| **iwencai 官方 API** | 实时板块排名 (替代 dc_concept T+1) | HTTP SK | 100次/天 |
| **akshare** | 低频 backup | pip | 稳定 |
| **mootdx** | 盘中实时 (备选) | TCP | 无 |

### 技术维度：baostock 替代 stk_factor_pro

```
baostock.query_history_k_data_plus(code, 'date,open,high,low,close,volume,turn,peTTM,pbMRQ')
  → 本地计算 MACD(EMA12/26) / KDJ(RSV 9日) / RSI(6/12/24) / MA(5/10/20/250) / BOLL(20,2) / 量比
  → 同时获取换手率+PE+PB，复用 daily_basic 部分字段
  → 无限流，300只×0.1s = 30s
```

原 tushare stk_factor_pro 降级为 daily_basic 补充（volume_ratio 校准）。

### 数据源优先级（零鉴权优先）

| 功能 | 首选 | backup |
|------|------|--------|
| 行情/估值(PE/PB/市值/换手率) | 腾讯财经 (0.3s) | tushare daily_basic |
| 技术指标(MACD/KDJ/RSI) | baostock OHLCV 自算 | — |
| 涨停题材归因 | 同花顺热点 (0.45s, 含 reason) | efinance 龙虎榜 |
| 北向资金 | 同花顺北向 (262分钟) | tushare hsgt_top10 |
| 主力资金流 | pywencai (2.7s) | tushare moneyflow_dc |
| 研报+评级+EPS | 东财 reportapi (0.29s) | tushare report_rc |
| 实时板块排名 | iwencai 官方 API (T+0) | tushare dc_concept (T+1) |
| 概念分类 | tushare dc_concept (独有) | — |
| 券商金股 | tushare broker_recommend (独有) | — |

### 已废弃的 tushare 接口

| 接口 | 废弃原因 | 替代方案 |
|------|---------|---------|
| stk_factor_pro | 日限额 10 次，300+ 只不可能 | baostock OHLCV 自算 |
| ths_hot | 仅返回排名，无 reason | 同花顺热点 (含题材归因) |
| hsgt_top10 | 仅十大成交，偶空 | 同花顺北向 (262分钟全量) |
| daily_basic | 功能被腾讯财经完全覆盖 | 腾讯财经 (更快, 无限流) |
| report_rc | 日限额 10 次 | 东财 reportapi (无限流, 更多字段) |
| limit_list_d | 日限额 1 次 | efinance + 同花顺热点 |

---

## 七、五维评分体系

### 7.1 维度与权重

| 维度 | 权重 | 核心数据源 |
|------|------|-----------|
| 热度人气 | 30% | ths_hot, dc_hot, limit_list_d |
| 资金流向 | 25% | moneyflow_dc, hsgt_top10, margin_detail（rzye chg 自己算） |
| 技术动量 | 20% | stk_factor_pro, daily_basic |
| 题材概念 | 15% | dc_concept, concept_detail, limit_list_d |
| 机构关注 | 10% | broker_recommend, report_rc |

> **变更说明：** 技术维度移除 stk_nineturn（40203 无权限）；题材维度数据源由 limit_cpt_list 替换为 dc_concept.strength + limit_list_d 聚合。

注意：cyq_perf 延后至 Phase 6，不在当前评分中。

### 7.2 信号标准化公式

**热度维度：**

| 子项 | 来源 | 公式 |
|------|------|------|
| ths_rank_score | ths_hot.rank | `max(0, 100 - rank * 1.5)` |
| dc_rank_score | dc_hot.rank | `max(0, 100 - rank * 1.5)` |
| limit_score | limit_list_d | 涨停=100, 炸板=30, 未上榜=0 |
| cross_platform | 双榜加成 | 双榜前20 = +20 |

热度综合分 = `min(100, mean([ths_rank_score, dc_rank_score]) + limit_score*0.3 + cross_platform)`

**资金维度：**

| 子项 | 来源 | 公式 |
|------|------|------|
| main_net_inflow | moneyflow_dc.net_mf_amount | 近 3 日滚动均值 → `percentile_rank(全市场) * 100`（过滤一日游资金） |
| north_net_resonance | hsgt_top10 + margin 同向 | 北向+融资双流入 = +10 bonus |
| north_net | hsgt_top10.net_buy_amount | `percentile_rank(全市场内) * 100`（不在 top10 则为 0） |
| margin_change | margin_detail.rzye_chg | `percentile_rank(全市场) * 100` |

```
资金综合分_raw = 0.5*main_net_inflow + 0.3*north_net + 0.2*margin_change
资金综合分 = min(100, 资金综合分_raw + resonance_bonus)
```

**技术维度：**

| 子项 | 规则 |
|------|------|
| MACD | dif>dea 且 macd>0 = 80；dif>dea 且 macd<0 = 60；否则 = 30 |
| KDJ | 50<j<80 = 90；j>80 = 70；j<50 = 40 |
| RSI_6 | 50~70 = 100；70~80 = 70；>80 = 40；<50 = 50 |
| volume_ratio | >3 = 100；2~3 = 80；1~2 = 60；<1 = 30 |

技术综合分 = `0.30*MACD + 0.20*KDJ + 0.20*RSI + 0.30*volume_ratio`

> stk_nineturn 已移除，权重均分给其余子项。stk_factor_pro 一次调用即返回 MACD/KDJ/RSI/BOLL/CCI 等 50+ 指标，无需额外接口。

**题材维度：**

| 子项 | 来源 | 规则 |
|------|------|------|
| 板块涨停数 | `limit_list_d` 按概念聚合涨停数 | 百分位排名（<10=40, 10~20=60, 20~30=80, >30=100） |
| 龙头地位 | `dc_hot`/`ths_hot` 排名 + `limit_list_d` 连板数 | 热榜 Top 10 或连板 ≥ 3 = 100, 否则 = 0 |
| 题材强度 | `dc_concept.strength` | `percentile_rank(全市场题材) * 100` |
| 概念覆盖 | `concept_detail` | 全量候选池内所属概念数的**百分位排名**（与其他子项保持一致） |

题材综合分 = `0.25*板块涨停 + 0.30*龙头 + 0.20*题材强度 + 0.25*概念覆盖`

> 概念覆盖由原 `/10 * 100` 固定值改为百分位排名，解决原方案超过 10 个概念即满分、区分度低的问题。
> limit_cpt_list 因 40203 不可用，板块涨停数改为从 `limit_list_d` 自行聚合，龙头标识改用热榜排名+连板数联合判定。
> dc_concept.strength 字段已验证可用（API 实测确认返回数值）。

**机构维度：**

| 子项 | 规则 |
|------|------|
| 券商金股 | 本月被推荐次数 * 20, max=100 |
| 研报覆盖 | 近 30 天报告数 * 15, max=100 |

机构综合分 = `0.5*券商金股 + 0.5*研报覆盖`

重要：机构维度仅对**前三维评分（热度+资金+技术）的前 50 名**计算 report_rc（东财 reportapi 无限流），其余机构分默认为 0。券商金股仍覆盖全量（一次月度调用）。

---

## 八、理由生成（两层输出）

### 第一层：规则快照 (Python)

Python 端保留简短规则拼接，用于 JSON 中的 `reason_short` 字段：

```python
def build_reason_short(signals) -> str:
    """拼接 2~3 个最强数值信号，保证速度"""
    reasons = []
    if signals.get("ths_rank") and signals["ths_rank"] <= 10:
        reasons.append(f"同花顺热榜#{signals['ths_rank']}")
    if signals.get("is_limit_up"):
        reasons.append("涨停")
    if signals.get("macd_bullish"):
        reasons.append("MACD金叉")
    if signals.get("is_sector_leader"):
        reasons.append("板块龙头")
    return "，".join(reasons[:3]) if reasons else "多维度综合领先"
```

### 第二层：语义推理 (Claude Code)

Claude Code 读取 `top20_claude.json` 后，对 Top 20 候选股做"环境共振"分析，生成有温度的理由和博弈推演。新增输出字段：

| 字段 | 说明 |
|------|------|
| `reason_short` | Python 规则拼接的快照理由 |
| `reason_full` | LLM 生成的有温度的理由（含环境感知） |
| `positive_catalyst` | 正向确定性：如果明天能晋级，最核心的逻辑支撑 |
| `negative_risk` | 反向证伪点：如果走势不及预期，最可能被什么打败 |
| `contrarian_view` | 魔鬼视角：对 Top 3 强制给出"不买的理由" |
| `conflict_alerts` | 维度冲突检测标签列表（见下章） |

### 两份 JSON 输出

Python 端输出两份 JSON，实现 LLM 输入过滤：

| 文件 | 内容 | 用途 |
|------|------|------|
| `top20_full.json` | 全量数据含原始指标值、维度原始信号 | 复盘分析、Python 端调试 |
| `top20_claude.json` | 仅维度得分 + 风险标签 + MarketContext + reason_short | 给 Claude Code 推理用（不传 RSI=87 等原始值） |

---

## 九、副驾驶对抗性研判 (copilot_reasoning.py)

新增 `agents/processors/copilot_reasoning.py`，在评分之后运行，检测维度间的"不一致性"。这是副驾驶的核心价值——不是筛选工具，是指出你看不到的风险。

### 维度冲突检测规则（Python 端，确定性规则）

| 冲突模式 | 检测规则 | 标签 |
|---------|---------|------|
| 人气升 + 趋势降 | `ths_rank` 周环比上升 且 `macd_dif` 下降 或 `rsi_6` 周环比下降 >10 | 🔴 情绪末端陷阱 |
| 缩量上涨 | `pct_chg > 0` 且 `volume_ratio < 0.7` | 🟡 筹码不稳-缩量 |
| 放量下跌 | `pct_chg < 0` 且 `volume_ratio > 2` | 🔴 筹码松动 |
| 涨停 + 主力出货 | `limit=U` 且 `net_mf_amount < 0` | 🔴 涨停出货 |
| 机构唱多不做多 | `broker_recommend` 高 但 `main_net_inflow` 排名后 50% | 🟡 机构嘴炮 |
| 连板+高换手 | `limit_times ≥ 3` 且 `turnover_rate > 25%` | 🔴 高位筹码博弈 |
| 人气高+板块跌 | `ths_rank ≤ 3` 且所属 `dc_concept.pct_change < 0` | 🔴 情绪末端/无力回天 |
| 对倒嫌疑 | `volume_ratio > 3` 且 `|net_mf_amount| / amount < 0.01` | 🔴 疑似对倒/资金撤离 |

> stk_nineturn 的"九转见顶"冲突检测规则已移除（接口不可用）。

### 输出

`conflict_alerts` 数组写入每只候选股的 JSON，Claude Code 在推理时解读这些冲突的真实含义。

### 魔鬼视角 (contrarian_view)

Claude Code 对 Top 3 强制生成 `contrarian_view`：

> "如果明天 [大盘/板块/个股] 出现 [某种负面情况]，该逻辑会瞬间崩塌。不买它的核心理由是：[...]"

### 可视化警报（Rich 红色警告 Panel）

在 `reports/generator.py` 中，当 `risk_level == "高"` 或 `conflict_alerts` 非空时，输出终端醒目警告：

```
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃  🚨 高风险警报: 000858.SZ 五粮液                 ┃
┃  ────────────────────────────────────────────  ┃
┃  风险标签: [连板过热] [涨停出货]                  ┃
┃  维度冲突: 人气升+趋势降 → 情绪末端陷阱           ┃
┃  ────────────────────────────────────────────  ┃
┃  ⚠ 建议执行"魔鬼视角"反思后确认                   ┃
┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛
```

使用 `rich.panel.Panel` + `Style(color="red", bold=True)`。

### 强制中断逻辑 (Kill-Switch，可配置)

`main.py` 新增 `--interactive` flag，默认关闭（适配 Windows 任务计划无人值守运行）。

| 模式 | 行为 |
|------|------|
| 默认（无 `--interactive`） | 高风险标红色警告输出，JSON 完整生成，不中断 |
| 交互模式（`--interactive`） | 检测到红色风险项时暂停，输出 `"检测到高风险标的，输入 YES 继续 / SKIP 排除"`，根据用户输入决定是否保留该股 |

交互模式下 SKIP 的股票：不出现在 Top 10 中，单独列入 JSON 的 `watch_list` 观察名单。

### 分歧阿尔法特例识别 (Divergence Alpha)

在 `copilot_reasoning.py` 中增加 `detect_alpha_exception` 函数。捕捉"数据虽差但势头极强"的潜在妖股。Alpha 特例**豁免 Kill-Switch 中断**，改为金色高亮标注。

#### 触发条件（Python 确定性规则）

| 条件 | 规则 | 数据来源 |
|------|------|---------|
| A 逆势性 | 大盘跌幅 > 1% 且 个股涨幅 > 3% | `index_daily(000001.SH)` + `daily.pct_chg` |
| B 高承接 | `net_mf_amount < 0` 且 `close > (high+low+close)/3` 且 `turnover_rate > 20%` | `moneyflow_dc` + `daily` (VWAP 用典型价格近似) |
| C 关键突破 | `close > ma_bfq_250`（突破年线）或创新高 | `stk_factor_pro.ma_bfq_250` |

满足任一条件 → 标记 `[GOLDEN ALPHA]`，输出金色 Panel：

```
╔════════════════════════════════════════════════╗
║  ⚠️ 风险警示，但发现极致分歧机会: 000858.SZ   ║
║  🟡 [GOLDEN ALPHA] 逆势抗跌                   ║
║  大盘-1.2% vs 个股+3.5%，资金虽流出但收盘守住  ║
║  均价上方，高换手承接有力                       ║
╚════════════════════════════════════════════════╝
```

#### 输出字段

| 字段 | 内容 |
|------|------|
| `is_alpha` | `true` 如果触发任一 Alpha 条件 |
| `alpha_type` | `A` / `B` / `C` |
| `alpha_thesis` | Claude Code 生成：为什么这种背离反而是机会 |

#### 中断逻辑调整

```
risk_level == "高" ?
  ├── is_alpha == true → 不中断，金色标注，继续输出
  └── is_alpha == false → 执行 Kill-Switch 逻辑（默认红标，交互模式暂停）
```

### 盘面硬度 (Price Hardness) + 题材身位

`stk_mins` 在 2000 分账户**每天仅 2 次限额**，仅在 09:35 开盘校验用 1 次（批量 Top 20，5 分钟粒度），预留 1 次备用。

#### 分时承接力（Python 规则）

```python
def calc_承接力(mins_df) -> float:
    """close > 均价 的分钟占比。> 80% = 极强承接"""
    avg_price = mins_df["amount"].sum() / mins_df["vol"].sum()
    above = (mins_df["close"] > avg_price).sum()
    return above / len(mins_df)
```

#### 分歧转一致（无需分钟数据）

```python
# 直接用 limit_list_d 字段
open_times > 0 and limit == "U" → 🌟 分歧转一致
```

#### 题材身位（concept.py 增强）

| 标签 | 规则 | 数据来源 |
|------|------|---------|
| 先锋标的 | 所属最强板块内，封板时间排前 3 | `limit_list_d.first_time` + `dc_concept.lead_stock_code` |
| 情绪破局点 | 板块整体下跌，但该股逆势翻红 | `dc_concept.pct_change < 0` 且 `个股 pct_chg > 2` |

#### 即时博弈状态标签

新增 `game_state` 字段，Python 端判定：

| 标签 | 判定规则 |
|------|---------|
| 🟢 良性分歧 | `pct_chg < 0` 且 `net_mf_amount > 0` 且 `close > (high+low+close)/3` |
| 🟡 缩量加速 | `pct_chg > 0` 且 `volume_ratio < 0.7` |
| 🔴 多头力竭 | `pct_chg > 0` 但 `close < (high+open)/2`（冲高回落） |
| 🌟 分歧转一致 | `open_times > 0` 且 `limit == "U"`（曾开板最终封板） |

注意：`game_state` 是单值（互斥），优先级：分歧转一致 > 多头力竭 > 缩量加速 > 良性分歧。

#### 对抗性理由 (Claude Prompt 强化)

Claude Code 推理 prompt 中加入：

> "理由必须是博弈推演，不是事实陈述。差的写法：'技术面超跌反弹'。副驾驶写法：'在板块全天低迷背景下，该股午后出现主动性抢筹，在分时均线上方完成了充分换手，展现出极强的脱离板块独立的即时意愿。'"

---

## 十、项目结构

```
D:/claude_project/hot_stock_agent/
├── __init__.py
├── main.py                          # CLI 入口 + pipeline 编排
├── pyproject.toml                   # 依赖管理 (uv)
├── .env                             # TUSHARE_TOKEN（不提交 git）
│
├── config/
│   ├── __init__.py
│   └── settings.py                  # 权重、阈值、模式定义、load_dotenv
│
├── models/
│   ├── __init__.py
│   └── state.py                     # Signal/Prediction/ScoredStock 数据类
│
├── agents/
│   ├── __init__.py
│   ├── supervisor.py                # 候选池构建、模式路由、pipeline 编排（顺序执行）
│   ├── collectors/
│   │   ├── __init__.py
│   │   ├── popularity.py            # 热度数据采集
│   │   ├── capital_flow.py          # 资金流向采集
│   │   ├── technical.py             # 技术指标采集（不含九转，不含 cyq_perf）
│   │   ├── concept.py               # 题材概念采集
│   │   ├── market_context.py         # 全市场环境上下文采集
│   │   └── institutional.py         # 机构关注采集（前10只调 report_rc）
│   └── processors/
│       ├── __init__.py
│       ├── signal_processor.py      # 原始数据 -> 标准化信号
│       ├── scoring_engine.py        # 五维加权综合评分（含双轮评分逻辑）
│       ├── copilot_reasoning.py     # 维度冲突检测 + 魔鬼视角信号
│       └── rank_aggregator.py       # 排序、断点、Top 20 + reason_short
│
├── validators/
│   ├── __init__.py
│   └── opening_check.py             # 9:35 开盘快照校验
│
├── reports/
│   ├── __init__.py
│   └── generator.py                 # Markdown + JSON + Rich Panel
│
├── utils/
│   ├── __init__.py
│   ├── tushare_client.py            # tushare pip 包封装（批量调用 + 限速 0.8s）
│   ├── date_utils.py                # 交易日历、模式判断
│   └── formatters.py                # 数据格式化
│
├── scripts/
│   ├── run_premarket.py             # 盘前运行入口
│   ├── run_opening_check.py         # 9:35 开盘校验入口
│   └── run_intraday_check.py        # 10:00~14:30 盘中轻量快照
│
├── output/
│   └── reports/
│       └── {date}/
│           ├── top20_full.json      # 全量数据（含原始指标）
│           ├── top20_claude.json     # Claude 推理用（仅维度分+标签）
│           ├── prediction.md        # 盘前报告
│           └── review.md            # 复盘文件
│
├── state/
│   ├── ledger.json                  # 每日 Top 10 预测记录
│   ├── blacklist.json               # 打脸剔除名单（TTL 30天）
│   ├── cycle.json                   # 当前周期 + 历史
│   └── reviews/
│       └── YYYYMMDD.json            # 每日复盘
│
└── .cache/                          # 本地缓存目录 (gitignore)
```

**与初版 plan 的关键变更：**
- 删除 `graph/` 目录（不用 LangGraph）
- 删除 `utils/mcp_client.py`（MCP 不可被 Python 调用）
- 新增 `utils/tushare_client.py`（tushare pip 包封装）
- 新增 `.env`（存放 TUSHARE_TOKEN）
- 新增 `models/` 目录（数据模型，替代 graph/state.py）
- 删除 `reports/templates.py`（不需要）
- 新增 `output/reports/{date}/` 输出目录
- 新增 `state/` 统一状态目录（含 ledger/blacklist/cycle/reviews）
- 新增 `.cache/` 缓存目录
- 新增 `scripts/` 调度入口

---

## 十一、依赖 (pyproject.toml)

```toml
[project]
name = "hot-stock-agent"
version = "0.1.0"
requires-python = ">=3.11"

dependencies = [
    "pydantic>=2.0.0",
    "rich>=13.0.0",
    "tushare>=1.4.0",
    "pandas>=2.0.0",
    "numpy>=1.26.0",
    "python-dotenv>=1.0.0",
    "baostock>=0.9.0",
    "mootdx>=1.0.0",
    "akshare>=1.18.0",
]
```

共 9 个依赖（tushare/baostock/akshare/mootdx/pandas/numpy/pydantic/rich/python-dotenv），无 LangGraph/LangChain。

---

## 十二、tushare_client.py 实现规范

```python
"""tushare pip 包封装，全局限流 + 错误处理"""
import os
import time
import pandas as pd
import tushare as ts
from dotenv import load_dotenv

load_dotenv()
_pro = None

def get_pro():
    """tushare pro_api 单例（顺序执行，无需线程安全）"""
    global _pro
    if _pro is None:
        ts.set_token(os.environ["TUSHARE_TOKEN"])
        _pro = ts.pro_api()
    return _pro

# ── 全局限流 ──────────────────────────────────────────
_last_call_time = 0.0
LONG_WAVE = 0.8   # Phase 1 实测：25 次连续调用，0.6-0.8s/次

def safe_call(api_func, **kwargs):
    """全局限流 + 重试，单接口失败不影响其他接口（非阻断式）"""
    global _last_call_time
    for attempt in range(2):
        now = time.time()
        elapsed = now - _last_call_time
        if elapsed < LONG_WAVE:
            time.sleep(LONG_WAVE - elapsed)
        try:
            result = api_func(**kwargs)
            if result is not None and (not hasattr(result, 'empty') or not result.empty):
                _last_call_time = time.time()
                return result
            # 空结果通常是该股无数据（停牌/新股），非限流，快速返回
            if attempt < 1:
                time.sleep(5)
        except Exception as e:
            if attempt < 1:
                time.sleep(5)
            else:
                print(f"[tushare] 调用失败: {str(e)[:120]}")
    _last_call_time = time.time()
    return None

# === 热度 ===
def get_ths_hot(trade_date: str):
    return safe_call(get_pro().ths_hot, trade_date=trade_date)

def get_dc_hot(trade_date: str):
    return safe_call(get_pro().dc_hot, trade_date=trade_date)

_limit_list_cache = None
_limit_list_cache_date = None

def get_limit_list_d(trade_date: str):
    """涨跌停列表。limit_list_d 每日限 1 次，模块级缓存避免重复调用。"""
    global _limit_list_cache, _limit_list_cache_date
    if _limit_list_cache is not None and _limit_list_cache_date == trade_date:
        return _limit_list_cache
    result = safe_call(get_pro().limit_list_d, trade_date=trade_date, limit_type="U")
    _limit_list_cache = result
    _limit_list_cache_date = trade_date
    return result

def get_limit_list_d_all(trade_date: str):
    """获取涨跌停数据，复用 get_limit_list_d 缓存"""
    return get_limit_list_d(trade_date)

def get_limit_step(trade_date: str):
    """涨停连板天梯"""
    return safe_call(get_pro().limit_step, trade_date=trade_date)

# === 资金 ===
def get_moneyflow_dc(trade_date: str):
    """全市场接口，一次返回全部股票资金流向（已验证）"""
    return safe_call(get_pro().moneyflow_dc, trade_date=trade_date)

def get_hsgt_top10(trade_date: str):
    return safe_call(get_pro().hsgt_top10, trade_date=trade_date)

def get_margin_detail(trade_date: str):
    """融资融券明细，全市场一次返回"""
    return safe_call(get_pro().margin_detail, trade_date=trade_date)

def get_margin_change(trade_date: str, prev_date: str):
    """融资余额变化: T-1 vs T-2。trade_date 是 T-2，prev_date 是 T-1"""
    t1 = get_margin_detail(prev_date)
    t2 = get_margin_detail(trade_date)
    if t1 is None and t2 is None:
        return None
    if t1 is None:
        t2["rzye_chg"] = 0.0
        return t2[["ts_code", "rzye", "rzye_chg"]]
    if t2 is None:
        t1["rzye_chg"] = 0.0
        return t1[["ts_code", "rzye", "rzye_chg"]]
    t1 = t1.rename(columns={"rzye": "rzye_t1"})
    t2 = t2.rename(columns={"rzye": "rzye_t2"})
    merged = t1[["ts_code", "rzye_t1"]].merge(
        t2[["ts_code", "rzye_t2"]], on="ts_code", how="outer"
    )
    merged["rzye_chg"] = merged["rzye_t1"].fillna(0) - merged["rzye_t2"].fillna(0)
    merged["rzye"] = merged["rzye_t1"].fillna(merged["rzye_t2"]).fillna(0)
    return merged[["ts_code", "rzye", "rzye_chg"]]

# === 技术 ===
# stk_factor_pro batch（逗号分隔）已验证不可用（返回空数组）
# 改为逐股调用
def get_stk_factor_pro(codes: list[str], trade_date: str) -> pd.DataFrame:
    """逐股调用 stk_factor_pro，单次调用返回 50+ 技术指标（MACD/KDJ/RSI/BOLL/MA/CCI 等）"""
    pro = get_pro()
    results = []
    for code in codes:
        df = safe_call(pro.stk_factor_pro,
                       ts_code=code, trade_date=trade_date,
                       fields="ts_code,macd_dif,macd_dea,macd,kdj_k,kdj_d,kdj_j,rsi_6,rsi_12,ma_bfq_5,ma_bfq_10,ma_bfq_20,ma_bfq_250,cci")
        if df is not None and not df.empty:
            results.append(df)
    return pd.concat(results) if results else None

def get_daily_basic_batch(trade_date: str, ts_codes: list[str] = None):
    """全市场一次拉取，本地过滤"""
    df = safe_call(get_pro().daily_basic, trade_date=trade_date,
                   fields="ts_code,volume_ratio,turnover_rate,pe_ttm,pb,float_share")
    if df is not None and ts_codes:
        return df[df["ts_code"].isin(ts_codes)]
    return df

def get_daily(trade_date: str, ts_codes: list = None):
    """日线行情"""
    if ts_codes:
        code_str = ",".join(ts_codes)
        return safe_call(get_pro().daily, ts_code=code_str, trade_date=trade_date,
                         fields="ts_code,open,high,low,close,pre_close,pct_chg,vol,amount")
    return safe_call(get_pro().daily, trade_date=trade_date,
                     fields="ts_code,pct_chg,amount")

def get_index_daily(ts_code: str, trade_date: str):
    """指数日线"""
    return safe_call(get_pro().index_daily, ts_code=ts_code, trade_date=trade_date)

# stk_nineturn 因 40203 无权限已移除（API 实测确认不可用）

# === 分时（仅 09:35 用 1 次，5min 粒度，Top 20） ===
def get_stk_mins_batch(ts_codes: list[str], trade_date: str) -> dict:
    """拉取分钟数据。仅 09:35 开盘校验用 1 次（每天 2 次限额），5min 粒度。
    返回: {ts_code: DataFrame} 字典（与其他 get_* 返回 DataFrame 不同，调用方注意）"""
    pro = get_pro()
    results = {}
    for code in ts_codes:
        df = safe_call(pro.stk_mins,
                       ts_code=code, freq="5min",
                       start_date=f"{trade_date} 09:00:00",
                       end_date=f"{trade_date} 15:00:00")
        if df is not None:
            results[code] = df
    return results

def get_rt_k(ts_code: str):
    """实时行情快照，支持逗号分隔批量"""
    return safe_call(get_pro().rt_k, ts_code=ts_code)

def get_rt_idx_k(ts_code: str):
    """指数实时行情"""
    return safe_call(get_pro().rt_idx_k, ts_code=ts_code)

# cyq_perf 延后到 Phase 6，当前不实现

# === 题材 ===
# limit_cpt_list 因 40203 不可用，替换为 dc_concept.strength + limit_list_d 涨停聚合
def get_concept_detail(ts_code: str):
    """获取单只股票的概念明细。API 要求必传 ts_code 或 id，无法全量拉取。"""
    return safe_call(get_pro().concept_detail, ts_code=ts_code, fields="ts_code,concept_name,id")

def get_dc_concept(trade_date: str):
    """东方财富题材库，全市场一次返回（已验证 2000 分账户可用，含 strength/sort/hot 字段）"""
    return safe_call(get_pro().dc_concept, trade_date=trade_date)

# === 机构 ===
def get_broker_recommend(month: str):
    return safe_call(get_pro().broker_recommend, month=month)

def get_report_rc(ts_codes: list[str], trade_date: str):
    """个股研报，近30天。⚠️ 仅对前10只候选调用"""
    from datetime import datetime, timedelta
    start = (datetime.strptime(trade_date, "%Y%m%d") - timedelta(days=30)).strftime("%Y%m%d")
    results = []
    for code in ts_codes:
        df = safe_call(get_pro().report_rc,
                       ts_code=code, start_date=start, end_date=trade_date)
        if df is not None:
            results.append(df)
    return pd.concat(results) if results else None

# === 其他 ===
def get_stock_basic():
    """全市场股票列表"""
    return safe_call(get_pro().stock_basic, list_status="L",
                     fields="ts_code,symbol,name,area,industry,market,list_date")

def get_daily_info(trade_date: str):
    """沪深市场每日交易统计"""
    return safe_call(get_pro().daily_info, trade_date=trade_date)

def get_stock_st(trade_date: str):
    """ST 股票列表"""
    return safe_call(get_pro().stock_st, trade_date=trade_date)

def get_daily_basic(trade_date: str):
    """全市场 daily_basic"""
    return safe_call(get_pro().daily_basic, trade_date=trade_date)
```

---

## 十三、API 调用量估算（修正后）

基于 API 实测结果（2026-05-10），以下为修正后的调用量：

| 采集器 | 调用次数 | 方式 | 变更说明 |
|--------|---------|------|---------|
| popularity（ths_hot + dc_hot + limit_list_d） | 3 次 | 全市场 | tushare 优先，限流时 akshare backup 各 1 次 |
| capital_flow（moneyflow_dc + hsgt_top10 + margin×2） | 4 次 | 全市场 | tushare 优先，限流时 akshare backup 各 1 次 |
| technical - baostock | **335 次** | **逐股** | OHLCV 自算 MACD/KDJ/RSI，0.2s/次，~60s 总 |
| technical - daily_basic | 1 次 | 全市场 | 不变 |
| concept（dc_concept + concept_detail） | **~336 次** | 全市场 + 逐股 | dc_concept 1 次；concept_detail 逐股 335 次 |
| market_context（指数行情） | 3-5 次 | 全市场 | 不变 |
| institutional - broker_recommend | 1 次 | 月度 | 不变 |
| institutional - report_rc（东财前 50） | **50 次** | 逐股 | ELITE_COUNT=50（东财 reportapi 无限流 0.29s/次） |
| stk_mins（仅 09:35，Top 20） | **1 次** | 5min 粒度 | 每天 2 次限额，仅用 1 次 |
| **合计** | **~695 次** | | 含 baostock 335次 + concept 335次 |

**耗时估算：**

| 阶段 | 调用次数 | 耗时 |
|------|---------|------|
| 候选池构建 | 3-5 次 | ~4s |
| popularity | 3 次（+akshare fallback） | ~6s |
| capital_flow | 4 次（+akshare fallback） | ~8s |
| technical - baostock | 335 次 | **~60s**（335 × 0.2s） |
| concept | 336 次 | **~270s**（335 × 0.8s） |
| market_context | 3-5 次 | ~6s |
| institutional | 11 次 | **~10s**（10 × 0.8s + 1） |
| 本地评分 | — | ~1s |
| **总计** | **~695 次** | **~6-7 分钟** |

> 并行方案待后续评估。当前顺序 ~6-7 分钟仍在盘前窗口内（08:30→08:37），无需并行复杂度。

**调度策略（最终版）：**
```
08:30:00  run_collectors.py（顺序执行，~6-7分钟）
          ├─ baostock:       OHLCV 335 次 (~60s)
          ├─ concept_detail: 逐股 335 次 (~270s)
          ├─ stk_nineturn:   已移除（40203 无权限）
          ├─ limit_cpt_list: 替换为 dc_concept.strength
          ├─ stk_mins:       不用（留到 09:35）
          └─ akshare:        backup（tushare 限流时自动接管）

08:37:00  信号处理 + 双轮评分 + 输出 top20_full + top20_claude

08:38:00  Claude Code 读取 top20_claude.json → 生成 top10.json

08:45:00  generate_report.py --phase premarket → 盘前报告

─── 盘前窗口完成 ───

09:35:00  run_opening_check.py
          ├─ stk_mins 用 1 次（批量 Top 20，5min 粒度）
          ├─ rt_k 批量查实时行情
          └─ 预留 1 次 stk_mins 备用

10:00:00  run_intraday_check.py --time 1000（仅 rt_k）
10:30:00  run_intraday_check.py --time 1030（仅 rt_k）
11:00:00  run_intraday_check.py --time 1100（仅 rt_k）
13:30:00  run_intraday_check.py --time 1330（仅 rt_k）
14:00:00  run_intraday_check.py --time 1400（仅 rt_k）
14:30:00  run_intraday_check.py --time 1430（仅 rt_k）

15:00:00  盘后复盘 → 写入 ledger + review.md
```

---

## 十四、双轮评分策略

第一轮（全量 ~300 只）：
- 热度 + 资金 + 技术(baostock OHLCV 自算) + 题材 + 券商金股 → 初步评分

第二轮（前 50 名，ELITE_COUNT=50）：
- 补充 report_rc（东财 reportapi）→ 机构维度完整评分 → 重新计算总分 → 排序
- v2.1 曾降至 10（tushare report_rc 日限额），v2.2 恢复 50（东财 reportapi 无限流 0.29s/次）

其余 ~250 只：机构分 = 券商金股 × 0.5（无研报分）

---

## 十五、机构数据缓存

`agents/collectors/institutional.py` 对 `report_rc` 和 `broker_recommend` 引入本地 JSON 缓存：

- 缓存目录：`.cache/`
- TTL：24 小时
- report_rc 对前 50 只（ELITE_COUNT=50）调用，东财 reportapi 无限流 0.29s/次（v2.2 恢复，v2.1 曾因 tushare 限流降至 10）
- 命中则跳过 API 调用，避免浪费额度

---

## 十六、开盘快照校验 (Opening Validator)

新增 `validators/opening_check.py`。盘前预测产出 Top 20 JSON 后，9:35 独立运行。

### 执行逻辑

```
rt_idx_k(000001.SH, 399006.SZ)   → 市场开局状态
rt_k(Top 20 批量)                → 开盘快照
```

stk_mins 用 1 次（批量 Top 20，5min 粒度，每天 2 次限额，预留 1 次备用）。

### 校验规则

| 判定 | 条件 | 含义 |
|------|------|------|
| 🟢 强势确认 | 涨幅 >3% + 量比 >2 | 逻辑确认，抢筹中 |
| 🟡 待观察 | 平开/小幅高开且量比<1 | 方向未明，等 10:00 再看 |
| 🔴 逻辑证伪 | 低开 >1.5% 或高开低走破昨收 | 触发拦截，不及预期 |
| ⚪ 无成交 | `close == pre_close` | 待确认 |
| 🟣 虚假强势 | 高开 >3% 但量比 <1（无量诱多） | 直接证伪，标记 [诱多] |

### 输出面板

```
[TCS - 9:35 开盘校验简报]

市场开局：上证 4181.05 高开 +0.02%，情绪平稳

🟢 逻辑确认: 000858.SZ 五粮液  涨幅 +4.1%  开盘抢筹
🟡 待观察:   300750.SZ 宁德时代  涨幅 +0.3%  方向未明
🔴 逻辑证伪: 600XXX.SH XX股份   低开 -2.0%  触发拦截
```

---

> **扩展层 — 盘中三层偏差检测**（配合上方开盘验证使用，不替代原有规则）
>
> 开盘验证（09:35）是第一道防线——基于个股价格做快速判断，触发证伪立即拦截。
>
> 盘中偏差检测（10:00 起的每个 30 分钟时间点）是第二道防线——从大盘→板块→个股自上而下对比"盘前预期 vs 盘中实际"，产出偏差等级供 Claude 推理引用。两层的关系：
>
> | 防线 | 时间 | 范围 | 判断依据 | 产出 |
> |------|------|------|---------|------|
> | 第一道：开盘验证 | 09:35 | 个股 | 价格+量比固定阈值 | 确认/待观察/证伪/虚假强势，触发 blacklist |
> | 第二道：偏差检测 | 10:00~14:30 | 大盘→板块→个股 | 预期 vs 实际偏差 | 大盘偏离等级 + 板块证伪度，供 Claude 做推理证据链 |
>
> **盘中偏差检测仅用 rt_k（实时快照），不使用 stk_mins。** 分时形态判断降级：不能用分钟线做精细判断，改用 rt_k 快照对比。
>
> **偏差等级判定：**
>
> | 层级 | 盘前预期 | 盘中实际对比 | 偏差等级 |
> |------|---------|-------------|---------|
> | 大盘 | up_down_ratio / cycle 判定依据 / 成交额 vs 60日均额 | 当前涨跌比、大盘涨跌幅、当前成交额 | 一致 / 轻微偏离 / 严重偏离 |
> | 板块 | dc_concept Top 3 板块代码及涨幅（按 strength 排序） | 当前板块实时涨跌幅 + 排名变化 | 维持 / 减弱 / 证伪 |
>
> **使用场景举例：**
>
> 开盘验证判定"🔴 逻辑证伪"的同时，偏差检测可能揭示两种截然不同的情况：
> - 大盘【一致】+ 板块【维持】→ 个股自身逻辑问题，证伪成立
> - 大盘【严重偏离】+ 板块【证伪】→ 系统性风险拖累，个股逻辑未必错，contrarian_view 中的风险部分已兑现

---

## 十七、学习闭环 (Feedback Loop)

### 逻辑持久化

每次盘前预测生成 Top 10 时，Python 自动追加写入 `state/ledger.json`：

```json
{
  "date": "20260508",
  "predictions": [
    {
      "rank": 1, "ts_code": "000858.SZ", "name": "五粮液",
      "total_score": 87.3, "game_state": "🟢 良性分歧",
      "positive_catalyst": "白酒板块补涨+北向5日净买+MACD金叉",
      "negative_risk": "大盘缩量至5000亿以下则消费防御逻辑被科技吸金打破"
    }
  ]
}
```

### 自我修正回路（每日复盘）

盘前预测前，Python 先产出昨日复盘 JSON → Claude 读取 → 调整今日判断。

复盘数据源：9:35 开盘校验 + 日终 `daily` 收盘数据。

```
昨日预测 → 今日盘前
    │
    ├── 🟢 confirmed: 开盘抢筹 + 收盘符合预期
    ├── 🟡 uncertain: 平开缩量，方向未明
    └── 🔴 falsified: 低开破位 / 涨幅远不及预期 / 逻辑崩塌
```

每日复盘写入 `state/reviews/YYYYMMDD.json`：

```json
{
  "date": "20260507",
  "confirmed": [{"ts_code": "000858.SZ", "name": "五粮液", "actual_pct": 4.1, "match": true}],
  "falsified": [{"ts_code": "600XXX.SH", "name": "XX股份", "fail_reason": "开盘即破昨收", "tag": "开盘核按钮"}],
  "win_rate": 0.6
}
```

### 打脸机制 (Blacklist)

Python 端确定性规则，无需 Claude 参与：

| 触发条件 | 执行 |
|---------|------|
| 同一标的连续 2 天被逻辑证伪 | 加入 `state/blacklist.json`，从候选池剔除 |
| 9:35 开盘跌穿昨收 | 标记 `disqualified`，盘中不追 |
| positive_catalyst 前提条件未成立 | 记录 `fail_reason` 到复盘 |

`blacklist.json` 自动过期：30 天后自动移除。另增复活机制：黑名单期内出现以下信号，提前解禁：
- 所属板块涨幅居前 且 该股连续 2 日放量阳线
- 板块龙头封板 且 该股主力净流入转正
- 记录 `released_reason` 字段用于复盘

### 周期感知

Python 端统计近 5 日数据，判定当前市场周期：

| 周期 | 判定规则 |
|------|---------|
| 🧊 冰点 | 近 3 日全市场涨停数 (<50) + 预测胜率 < 30% |
| 🔥 主升 | 涨停数连续 3 日 >80 + 连板梯度无断层 + 最高板 >5 |
| 📉 退潮 | 高位连板股大面积炸板（炸板率 > 40%） + 预测胜率骤降 |
| ➡️ 混沌 | 不满足以上任一条件 |

写入 `state/cycle.json`，Claude Code 在推理时读取，调整风险偏好（冰点期升高风险容忍度，退潮期收紧）。

### 防守模式

当预测胜率 < 40%（连续 3 日），自动进入防守模式：

- Top 10 缩减为 Top 5
- 全部标的 risk_level 上调一级
- `cycle.json` 设 `defense_mode: true`
- Claude 推理 prompt 追加："当前处于防守模式，仅推荐确定性最高的标的"

### 文件结构

```
state/
├── ledger.json               # 每日 Top 10 预测记录
├── blacklist.json             # 打脸剔除名单（TTL 30天）
├── cycle.json                 # 当前周期 + 历史
└── reviews/
    └── YYYYMMDD.json          # 每日复盘
```

### 自适应权重 (Adaptive Weighting)

废除静态 30/25/20/15/10，根据 `cycle.json` 的周期标签动态调整。Python 端 swap 权重字典：

| 周期 | 热度 | 资金 | 技术 | 题材 | 机构 | 逻辑 |
|------|------|------|------|------|------|------|
| 🔥 主升 | 35% | 20% | 15% | 25% | 5% | 6板高度下 RSI>80 是常态，压制技术超买权重 |
| ➡️ 混沌 | 30% | 25% | 20% | 15% | 10% | 静态基准（当前默认） |
| 📉 退潮 | 20% | 35% | 10% | 15% | 20% | 主力动向最诚实，技术指标失效 |
| 🧊 冰点 | 15% | 30% | 25% | 15% | 15% | 缩量市场靠资金+技术信号找确定性 |

**周期切换平滑**：使用 3 日均值 + 连续 2 日满足条件才切换。权重切换加入动量：

```python
actual_weight = yesterday_weight * 0.8 + target_weight * 0.2
```

防止单日数据导致权重蹦极、Top 10 名单异常抖动。

### 同题材熔断 (Sector Exposure Limit)

Top 10 中同一核心概念不得超过 3 只。第 4 只触发 `[OVEREXPOSED]` 标签，降级至备选池。

```python
def apply_sector_limit(top_candidates: list, concept_detail: dict) -> list:
    concept_counts = {}
    result = []
    for stock in top_candidates:
        concepts = concept_detail.get(stock["ts_code"], [])
        for c in concepts:
            if concept_counts.get(c, 0) >= 3:
                stock["tag"] = "OVEREXPOSED"
                stock["risk_flags"].append("题材熔断")
                break
        else:
            for c in concepts:
                concept_counts[c] = concept_counts.get(c, 0) + 1
        result.append(stock)
    return result
```

---

## 十八、终端输出模板 (CLI Style)

Claude Code 推理完毕后，按 TCS 军事化 5 段式输出：

```
[TCS - 战术判研报告]  2026-05-08 08:45

━━━ 0. 战况复盘 (Ledger) ━━━
  000858.SZ (昨日#1): 开盘抢筹+4.1%，[逻辑确认] ✓
  600XXX.SH (昨日#5): 低开破位，[逻辑证伪]，已移入黑名单

━━━ 1. 态势感知 (Situation) ━━━
  市场周期: 📉 退潮期  |  涨停数: 47 (5日低)  |  炸板率: 38%
  判定: 触发[自适应防守权重]，资金流向权重 25%→35%

━━━ 2. 侦测异常 (Anomaly) ━━━
  000858.SZ 五粮液  总分 87.3  🟡 [GOLDEN ALPHA]
    逆势抗跌，主力在板块回落时强力护盘，分时承接极强
  300750.SZ 宁德时代  总分 85.1  🌟 [分歧转一致]
    曾炸板后回封，展现极强的博弈转势信号

━━━ 3. 风险预警 (Alert) ━━━
  🔴 600XXX.SH XX股份  连板≥3 + 涨停出货  → [红色拦截]
  🟡 3000XX.SZ XX科技  低空经济概念已达3只上限  → [题材熔断] 降级备选

━━━ 4. 战术推荐 (Top 10) ━━━
  #1  000858.SZ  五粮液    87.3分  低风险  🟢
      正向: 白酒补涨+北向5日净买
      反向: 大盘缩量至5000亿以下则消费防御逻辑破灭

  #2  300750.SZ  宁德时代  85.1分  中风险  🟡
      ...
```

---

## 十九、实现步骤

### Phase 1: 基础设施 + 验证
- [ ] 创建项目目录结构
- [ ] 编写 `pyproject.toml`（仅 6 个依赖）
- [ ] 创建 `.env`，填入 TUSHARE_TOKEN
- [ ] **验证 stk_factor_pro 逐股调用**（测试 `ts_code="000858.SZ"`，确认返回非空，记录单次耗时）
- [ ] **用 Python pip 包测试安全 QPS**（连续调用 25 次不限流，轮换 5 只股票，记录首次失败位置，校准 LONG_WAVE 值）
- [ ] 实现 `utils/tushare_client.py`（按第十二节规范）
- [ ] 实现 `utils/date_utils.py`（交易日判断、模式自动检测、取前第二个交易日函数）
- [ ] 实现 `config/settings.py`（权重、阈值、load_dotenv）
- [ ] 实现 `models/state.py`（Signal/Prediction/ScoredStock pydantic 模型）

### Phase 2: 数据采集层
- [ ] 实现 `agents/supervisor.py`（候选池构建、ST 过滤、pipeline 编排、顺序执行调度）
- [ ] 实现 `agents/collectors/popularity.py`
- [ ] 实现 `agents/collectors/capital_flow.py`（注意 prev_date2 参数）
- [ ] 实现 `agents/collectors/technical.py`（不含九转，不含 cyq_perf；baostock OHLCV 自算指标）
- [ ] 实现 `agents/collectors/concept.py`（数据源：dc_concept 替代 limit_cpt_list）
- [ ] 实现 `agents/collectors/market_context.py`（大盘情绪+板块效应+连板梯度）
- [ ] 实现 `agents/collectors/institutional.py`（前 10 名的 report_rc 调用逻辑）

### Phase 3: 信号处理与评分
- [ ] 实现 `agents/processors/signal_processor.py`（按第七节公式，全部标准化）
- [ ] 实现 `agents/processors/scoring_engine.py`（双轮评分逻辑）
- [ ] 实现 `agents/processors/rank_aggregator.py`（排序 + reason_brief 规则引擎）

### Phase 4: Python 报告 + Claude 推理层
- [ ] 实现 `reports/generator.py`（输出 top20_full.json + top20_claude.json）
- [ ] 实现 `validators/opening_check.py`（9:35 开盘快照校验，stk_mins 仅用 1 次）
- [ ] 实现 `main.py`（CLI 入口：`--mode pre_market|opening --date YYYYMMDD`）
- [ ] 实现机构数据缓存层（`.cache/` 目录，TTL 24h）
- [ ] 实现盘中轻量快照脚本 `run_intraday_check.py`（仅 rt_k，不修改评分）
- [ ] 定义 Claude Code skill 指令：读取 top20_claude.json → 环境共振分析 → 筛选 Top 10 → 生成 reason_full + positive_catalyst + negative_risk → 输出最终报告

### Phase 5: 学习闭环
- [ ] 实现 `state/` 目录结构
- [ ] 实现 ledger 写入逻辑（每次预测后自动追加）
- [ ] 实现复盘生成器（日终对比预测 vs 实际，写入 `state/reviews/`）
- [ ] 实现打脸机制（blacklist TTL 30 天，候选池过滤）
- [ ] 实现周期感知（涨停数 + 预测胜率 + 炸板率，写入 `cycle.json`）
- [ ] 实现自适应权重（根据 cycle 动态 swap 五维权重字典）
- [ ] 实现同题材熔断（Top 10 同概念 ≤ 3 只）

### Phase 6: 调度与端到端验证
- [ ] `scripts/run_premarket.py`（Windows 任务计划 8:30）
- [ ] `scripts/run_opening_check.py`（Windows 任务计划 9:35）
- [ ] `scripts/run_intraday_check.py`（Windows 任务计划 10:00~14:30 每 30 分钟）
- [ ] 端到端测试：`python main.py --mode pre_market --date 20260507`
- [ ] 回测（双轨验证）：系统预测的是"热门股"（热度+资金+技术+题材），不是"涨幅最高股"，故用双轨指标避免低估准确率：
  - 热榜重合率：预测 Top 10 与次日 ths_hot/dc_hot Top 20 重合数，目标 ≥ 4/10
  - 涨幅正向率：预测 Top 10 中次日涨幅 > 0 的比例，目标 ≥ 6/10

### Phase 7: 增强（后续迭代）
- [ ] cyq_perf 筹码分布接入（逐股 200 次调用，积分消耗大，独立评估收益后再决定）
- [ ] pip 包限流实测后评估是否引入 ThreadPoolExecutor 并行（需设计独立限流器模式，当前顺序 ~5 分钟已在窗口内）

---

## 二十、验证方法

| 验证项 | 方法 |
|--------|------|
| stk_factor_pro 逐股验证 | Phase 1 测试 `ts_code="000858.SZ"`，确认返回非空并记录耗时 |
| pip 包安全 QPS 测试 | 连续调用 25 次不限流，轮换 5 只股票，记录首次失败位置，校准 LONG_WAVE 值 |
| 数据采集测试 | 用 `20260507` 验证各 Collector 返回非空 DataFrame |
| 单元测试 | 对 scoring_engine 输入模拟信号，验证加权计算 |
| 端到端测试 | `python main.py --mode pre_market --date 20260506` 检查输出合理性 |
| 回测指标 | 双轨：① 热榜重合率（预测 Top 10 与次日 ths_hot/dc_hot Top 20 重合数，目标 ≥ 4/10）；② 涨幅正向率（预测 Top 10 次日涨幅>0 比例，目标 ≥ 6/10）。热门股≠涨幅最高股，涨幅正向率反映"方向判断力"，热榜重合率反映"热度预测力" |
| 开盘校验测试 | 9:35 运行 `python main.py --mode opening --date YYYYMMDD`，检查 rt_k 数据返回和判定标签 |
| 盘中快照测试 | 10:00/10:30/11:00/13:30/14:00/14:30 运行 `python run_intraday_check.py --time HHMM`，确认仅 rt_k 调用 |

---

## 二十一、输出格式

Python 端输出两份 JSON 到 `output/reports/{date}/`：

### top20_full.json（全量数据，用于复盘）

```json
{
  "generated_at": "2026-05-08T08:45:00",
  "mode": "pre_market",
  "reference_date": "2026-05-07",
  "market_context": {
    "up_down_ratio": 1.8, "total_amount": 1.2e12,
    "sentiment": "强势", "max_ladder": 5, "ladder_healthy": true,
    "top_sector_name": "人工智能", "top_sector_pct": 3.2
  },
  "predictions": [
    {
      "rank": 1, "ts_code": "000858.SZ", "name": "五粮液",
      "total_score": 87.3,
      "dimensions": {"popularity": 92, "capital_flow": 85, "technical": 78, "concept": 80, "institutional": 95},
      "dimension_scores_raw": {"macd_dif": 0.85, "rsi_6": 72, "volume_ratio": 2.3, ...},
      "risk_level": "低", "risk_flags": [],
      "reason_short": "同花顺#3+东财#5，MACD金叉，白酒龙头",
      "game_state": "🟢 良性分歧"
    }
  ]
}
```

### top20_claude.json（给 Claude Code 推理用，不含原始指标）

```json
{
  "generated_at": "2026-05-08T08:45:00",
  "mode": "pre_market",
  "reference_date": "2026-05-07",
  "market_context": {
    "up_down_ratio": 1.8, "total_amount": 1.2e12,
    "sentiment": "强势", "max_ladder": 5, "ladder_healthy": true,
    "top_sector_name": "人工智能", "top_sector_pct": 3.2
  },
  "predictions": [
    {
      "rank": 1, "ts_code": "000858.SZ", "name": "五粮液",
      "total_score": 87.3,
      "dimensions": {"popularity": 92, "capital_flow": 85, "technical": 78, "concept": 80, "institutional": 95},
      "risk_level": "低", "risk_flags": [],
      "reason_short": "同花顺#3+东财#5，MACD金叉，白酒龙头"
    }
  ]
}
```

### Markdown 报告 (output/reports/{date}/prediction.md)

```
# A股热门股票 Top 10 预测
**预测时间**: 2026-05-08 08:45 | **数据基准**: 2026-05-07 | **模式**: 盘前

| # | 代码 | 名称 | 总分 | 热度 | 资金 | 技术 | 题材 | 机构 | 核心理由 |
|---|------|------|------|------|------|------|------|------|---------|
| 1 | 000858.SZ | 五粮液 | 87.3 | 92 | 85 | 78 | 80 | 95 | 同花顺#3+东财#5，北向净买1.2亿，MACD金叉，白酒龙头 |
| ... |
```

### 复盘文件 (output/reports/{date}/review.md)

盘后复盘写入 `output/reports/{date}/review.md` 而非 `state/reviews/`，便于与盘前报告一起查阅。

---

## 二十二、关键技术决策

| 决策 | 理由 |
|------|------|
| tushare pip 包（非 MCP） | MCP 不可被 Python 调用；pip 包可批量拉取 |
| 顺序执行（非并行） | 全局限流 0.8s 下并行有竞争条件（类似 get_pro() 线程安全问题），顺序 ~3.5 分钟已在盘前窗口内 |
| 全局限流 LONG_WAVE=0.8s | pip 包限流未知，保守值；MCP 通道不限频**不能推论**到 pip 包（不同 HTTP 通道，频率限制独立管理） |
| 候选池 4 源并集 | 连板+双热榜+活跃异动，覆盖热度/资金/技术多维 |
| MarketContext 环境感知 | 数值脱离环境无意义，大盘温度决定同一信号的含义 |
| 两层理由（规则+LLM） | 规则保证速度，LLM 提供有温度的语义推理 |
| Python 评分 + Claude 推理 | 数值确定框架，LLM 不推翻排名，增加解释和博弈推演 |
| 维度冲突检测（副驾驶） | 人气升+趋势降=情绪陷阱；缩量涨/放量跌=筹码不稳；确定性规则 |
| 魔鬼视角 (contrarian_view) | Top 3 强制"不买的理由"，避免确认偏误 |
| Rich 红色警告 Panel | 高风险标的终端醒目提醒，风险标签+冲突信号一览 |
| Kill-Switch 可配置 | `--interactive` flag，默认不中断适配定时任务，交互模式可 SKIP |
| 分歧阿尔法特例豁免 | Alpha 标的"数据差势头强"，豁免 Kill-Switch，金色标注 |
| VWAP 用典型价格近似 | tushare 不提供 VWAP，用 `(high+low+close)/3` 替代判断高承接 |
| stk_mins 每天仅 1 次（09:35） | 每天 2 次限额实测确认，预留 1 次备用；分时判断降级用 rt_k 快照对比 |
| 博弈状态标签 | 良性分歧/缩量加速/多头力竭/分歧转一致，Python 规则判定 |
| 题材身位分析 | 先锋标的 + 情绪破局点，零额外 API 调用 |
| 盘中轻量快照仅 rt_k | 不涉及完整再评分、不修改分数/排名，属于"盘中监控"而非"盘中评分" |
| 文件存储（非数据库） | JSON 数据量小，零依赖，透明可检，不需要 SQL |
| 学习闭环 | ledger + 复盘 + blacklist + 周期感知，让系统从错误中学习 |
| 自适应权重 | 狂热期增热度，冰点期压风险，动态 swap 权重字典 |
| 同题材熔断 | Top 10 同概念 ≤ 3 只，第 4 只 OVEREXPOSED 降级备选池 |
| 开盘快照校验 | 9:35 单次快照确认，不重新评分，取代盘中模式 |
| 机构数据缓存 | JSON 文件缓存 TTL 24h，省 10 次/天 |
| 接口熔断+重试 | 失败前重试3次×15s，触发后全局标志跳过所有后续调用 |
| 融资退化处理 | T-1 数据不可用时置0，不中断流程 |
| 自适应权重平滑 | 3日均值+连续2日确认+80/20动量，防止权重蹦极 |
| 黑名单复活机制 | 放量阳线/主力回流可提前解禁，防止错杀洗盘标的 |
| 熔断告警日志 | 触发时记录时间戳到 state/circuit_log.json |
| 数据完整性校验 | Collector 输出 JSON 前检查必填字段、非空 |
| 权重表/周期阈值外置 | settings.py 管理，不硬编码，便于策略微调 |
| 冲突阈值百分位化 | 缩量/放量等阈值用全市场百分位替代固定值 |
| dimension_scores_raw | JSON 输出原始信号值，复盘时可知"为什么打这个分" |
| 市场级熔断警告 | 大盘波动>3%或跌停>500时，报告顶部红色横幅提示置信度降低 |
| 结构化日志 | `[HH:MM] collector_x: OK 150条`，每阶段输出状态 |
| LLM 输入过滤 | 不传原始指标值，只传维度分+标签，防止幻觉推翻评分 |
| 动态低流动剔除 | 成交额<1亿或换手率<1%直接过滤，只做有博弈价值的标的 |
| 3日滚动净流入 | 过滤一日游资金，单日主力净流入改3日均值 |
| 虚假强势识别 | 高开>3%但量比<1=诱多，直接证伪 |
| 防守模式 | 胜率<40%自动缩表至Top5+全标高risk |
| margin T-1 vs T-2 | 融资 T+1 延迟，盘前对比前两个交易日 |
| Phase 1 不引入新闻/政策 | 减少延迟和不确定性，后续迭代再加 |
| 新增博弈分析字段 | positive_catalyst + negative_risk + contrarian_view + conflict_alerts |
| stk_nineturn 移除 | 40203 无权限（API 实测确认），九转见顶规则一并删除 |
| limit_cpt_list → dc_concept | limit_cpt_list 40203 不可用，改用 dc_concept.strength 排序 + limit_list_d 聚合涨停数 |
| ths_member 删除 | 403 无权限（2000 分账户），已验证不可用 |
| hk_hold 删除 | 持仓快照预测价值低，与 hsgt_top10 信号重叠，简化评分 |
| margin 差额自己算 | margin_detail 无 `rzye_chg` 字段，拉两日数据本地做差 |
| stk_factor_pro → baostock | 日限额 10 次无法覆盖 300+ 只，替换为 baostock OHLCV 自算（详见上） |
| moneyflow_dc 单日降级 | 日限额 2 次/日，降级为单日数据，不做 3 日滚动 |
| concept_detail 逐股 | API 要求必传 ts_code，无法全量拉取，改为逐股 335 次 |
| 概念覆盖改用百分位排名 | 原 /10 * 100 固定值区分度低，改全量候选池百分位排名 |
| dc_concept.strength 已验证 | 字段存在且为数值（示例值：1333、161、643） |
| report_rc 仅前 10 只 | ELITE_COUNT=10，匹配日限额 10 次 |
| north_net 用分位数 | 替代二值 "top10=80/else=0"，区分净买量级 |
| cyq_perf 延后 | 逐股 200 次调用 + 高积分消耗，边际贡献待验证 |
| 候选池 Top 50→Top 100/200 | 北交所高换手占 Top 50，去 BJ 后候选不足；API 限流时自动扩大到 Top 200 补偿 |
| 渐进退化过滤 | 数据源 < 2 个时，成交额阈值降至 1000 万、换手率阈值减半，确保候选池规模 |
| 技术维度 baostock 替代 | tushare stk_factor_pro 限制 10次/日无法覆盖 300+ 候选股；改用 baostock 拉 OHLCV 本地自算 MACD/KDJ/RSI/MA/BOLL，不限流 0.1s/次。**禁止恢复 stk_factor_pro**，除非先解决日限额问题（升级 tushare 积分或引入新数据源） |
| baostock 内置字段替代 daily_basic | baostock 返回换手率(turn)+PE(peTTM)+PB(pbMRQ)，减少 tushare daily_basic 调用 |
| akshare 低频 backup | 龙虎榜/北向资金/个股资金流备份，只在天首次跑时各调 1 次；tushare 优先，限流时切 akshare |
| 腾讯财经替代 daily_basic | 腾讯财经 HTTP API 提供 PE/PB/市值/换手率/量比/涨跌停，0.3s/次，无限流，完全覆盖 daily_basic 功能 |
| 同花顺热点替代 ths_hot | 同花顺热点接口 0.45s 返回 125 只强势股+题材归因 reason tags，独家数据源 |
| 同花顺北向替代 hsgt_top10 | 同花顺 hsgtApi 262 分钟实时北向累计净买入，0.8s，零鉴权 |
| 东财 reportapi 替代 report_rc | 东财研报 API 0.29s，无限流，含评级+三年EPS预测 |
| ELITE_COUNT 10→50 | v2.1 因 tushare report_rc 日限额 10 次降至 10；v2.2 东财 reportapi 无限流后恢复 50 |
| tushare 6 接口已废弃 | stk_factor_pro/ths_hot/hsgt_top10/daily_basic/report_rc/limit_list_d 被零鉴权源替代，保留概念分类和券商金股两个独有能力 |
| iwencai 实时板块排名 | market_context 用 iwencai 官方 API 获取当日板块涨跌排名 (T+0)，替代 tushare dc_concept 的 T+1 延迟 |
| 事件风险标签 | iwencai event-query 实时检测解禁/业绩预警/大股东质押，新增 3 个风险标签（总数 5→8） |
| reason_brief 规则模板 | 不用 LLM，快速、可复现、不消耗 token |
| 双轮评分 | 先全量粗排，再前 10 名精算机构维度 |
| Phase 1 pip 包 QPS 测试 | MCP 测试结果不能推论到 pip 包（根本上不同 HTTP 通道），需独立测试安全 QPS 后校准 LONG_WAVE |

---

*此文档由 `proud-wishing-flute.md` 应用 `final_req_modification_plan.md` 所有修改后生成。原始文档保留为 `proud-wishing-flute.md` 供追溯。*
*生成日期：2026-05-10*
