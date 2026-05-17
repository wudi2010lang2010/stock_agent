# 实施完成报告 — A股热门股票 Top 10 预测 Agent（更新版）

**生成时间**: 2026-05-11（baostock+akshare 集成版）
**Git 提交数**: 27 次
**测试**: 10/10 通过
**代码行数**: ~3600 行（不含空行和 `__init__.py`）
**数据源**: tushare + baostock + akshare + mootdx

---

## 1. 文件清单

### 核心模块（10 个文件，~1400 行）

| 文件 | 行数 | 职责 |
|------|------|------|
| `config/settings.py` | 92 | 权重、阈值、自适应权重表、路径 |
| `models/state.py` | 97 | 10 个 Pydantic 数据模型 |
| `utils/tushare_client.py` | 255 | 26 个 API 封装函数 + 全局限流 |
| `utils/date_utils.py` | 47 | 交易日计算、日期工具 |
| `utils/formatters.py` | 51 | JSON I/O、NpEncoder、金额格式化 |
| `utils/baostock_client.py` | 100+ | 批量K线拉取 (300股~60s) |
| `utils/indicators.py` | 120+ | MACD/KDJ/RSI/MA/BOLL/VR 自算 |
| `utils/akshare_client.py` | 130+ | 低频backup (龙虎榜/北向/资金流) + 格式转换 |
| `utils/state_manager.py` | 136 | ledger、blacklist、cycle、reviews |
| `agents/supervisor.py` | 181 | 候选池构建（含渐进退化策略）、过滤、pipeline 编排 |
| `main.py` | 140 | CLI 四模式入口（pre_market/opening/intraday/review）|
| `reports/generator.py` | 145 | top20_full + top20_claude JSON + Markdown + Rich Panel |
| `validators/opening_check.py` | 80 | 9:35 开盘五级校验 |

### 采集器（6 个文件，~259 行）

| 文件 | 行数 | 职责 |
|------|------|------|
| `agents/collectors/popularity.py` | 27 | ths_hot + dc_hot + limit_list_d |
| `agents/collectors/capital_flow.py` | 36 | moneyflow_dc(单日) + hsgt_top10 + margin 变动 |
| `agents/collectors/technical.py` | 40+ | baostock OHLCV 自算指标 + daily_basic backup |
| `agents/collectors/concept.py` | 32 | concept_detail(逐股) + dc_concept + limit_list 聚合 |
| `agents/collectors/market_context.py` | 81 | 涨跌家数、成交额、连板梯度、最强板块、熔断警告 |
| `agents/collectors/institutional.py` | 70+ | broker_recommend + 东财 reportapi(前50只, 无限流)，带本地缓存 |

### 处理器（4 个文件，~693 行）

| 文件 | 行数 | 职责 |
|------|------|------|
| `agents/processors/signal_processor.py` | 420+ | 五维标准化 + 风险标签（8 种: 5技术+3事件） |
| `agents/processors/scoring_engine.py` | 73 | 双轮评分（全量粗排 → 前10精算） |
| `agents/processors/rank_aggregator.py` | 82 | 排序 + reason_short + 同题材熔断 |
| `agents/processors/copilot_reasoning.py` | 182 | 维度冲突检测(8种) + Alpha 特例(3类) + 博弈状态 |

### 测试（4 个文件，~335 行，10/10 通过）

| 文件 | 行数 | 测试数 | 覆盖内容 |
|------|------|--------|---------|
| `tests/test_rank_aggregator.py` | 33 | 3 | reason_short 生成、边界fallback、题材熔断 |
| `tests/test_scoring.py` | 204 | 4 | 评分管道、风险检测、零数据边界、排序一致性 |
| `tests/test_pipeline.py` | 44 | 2 | 候选池构建、输出结构验证 |
| `tests/test_qps.py` | 54 | 1 | 25 次连续调用校准 |

### 脚本与工具（8 个文件，~531 行）

| 文件 | 行数 | 职责 |
|------|------|------|
| `scripts/run_premarket.py` | 116 | 盘前预测入口 |
| `scripts/run_opening_check.py` | 43 | 开盘校验入口 |
| `scripts/run_intraday_check.py` | 78 | 盘中快照入口 |
| `scripts/run_backtest.py` | 145 | 回测脚本（双轨验证） |
| `scripts/view_latest.py` | 71 | 终端查看最新预测 |
| `scripts/setup_tasks.bat` | 24 | Windows 任务计划配置 |
| `scripts/setup_scheduled_tasks.ps1` | 54 | PowerShell 版任务计划 |

### 文档（4 个文件，~227 行）

| 文件 | 行数 | 职责 |
|------|------|------|
| `claude_skill.md` | 65 | Claude Code 推理技能定义 |
| `RUNBOOK.md` | 80 | 每日操作手册 |
| `pyproject.toml` | 17 | 依赖管理 |
| `IMPLEMENTATION_REPORT.md` | — | 本报告 |

---

## 2. 数据源架构 (v2.1)

| 数据源 | 用途 | 鉴权 | 限流 | 集成状态 |
|--------|------|------|------|:--:|
| **tushare** | 基本面/情绪/题材/资金 | token (2000分) | 部分接口 ≤2次/日 | 主数据源 |
| **baostock** | 技术维度 OHLCV→自算指标 | 无 | 无 | ✅ 已集成 |
| **akshare** | 低频backup (龙虎榜/北向/资金流) | 无 | 单次+2s间隔 | ✅ 已集成 |
| **mootdx** | 盘中实时/板块快照 (备选) | 无 | 无 | ✅ 已集成 |

**降级策略**: tushare 优先 → 失败/空返回时自动切 akshare backup。

---

## 3. 需求覆盖核查

### Phase 1: 基础设施 + 验证 ✅

| 任务 | 状态 | 备注 |
|------|------|------|
| settings.py — LONG_WAVE=0.8, 移除 nineturn/BURST_WAVE | ✅ | |
| tushare_client.py — 移除 nineturn/limit_cpt_list, 逐股 factor_pro | ✅ | |
| QPS 校准（25 次连续调用） | ✅ | 5/5→25次，轮换5只股票 |
| date_utils.py | ✅ | |
| models/state.py（10 个模型） | ✅ | MarketContext, ScoredStock, 等 |

### Phase 2: 数据采集层 ✅

| 任务 | 状态 | 备注 |
|------|------|------|
| supervisor.py（候选池 + 过滤 + 编排） | ✅ | v2: 渐进退化策略 |
| popularity collector | ✅ | |
| capital_flow collector | ⚠️ | 降级到单日（API 2次/日） |
| technical collector | ✅ | 移除 nineturn |
| concept collector | ✅ | 移除 limit_cpt_list，逐股 concept_detail |
| market_context collector | ✅ | |
| institutional collector | ✅ | 缓存 24h |

### Phase 3: 信号处理与评分 ✅

| 任务 | 状态 | 备注 |
|------|------|------|
| signal_processor.py（五维标准化） | ✅ | 移除 nineturn，概念覆盖率改为百分位 |
| scoring_engine.py（双轮评分） | ✅ | 全量粗排 → 前10精算 |
| rank_aggregator.py（排序 + reason_short + 题材熔断） | ✅ | |

### Phase 4: 报告 + 校验 + CLI ✅

| 任务 | 状态 | 备注 |
|------|------|------|
| reports/generator.py（两种 JSON + Markdown + Rich Panel） | ✅ | NpEncoder 处理 numpy 类型 |
| validators/opening_check.py | ✅ | 位于 validators/ 独立模块 |
| main.py（CLI 四模式） | ✅ | 解决 argparse 子脚本冲突 |
| 盘中轻量快照脚本 | ✅ | 仅 rt_k，6 个时间点 |
| claude_skill.md | ✅ | |

### Phase 5: 学习闭环 ✅

| 任务 | 状态 | 备注 |
|------|------|------|
| state/ 目录结构 | ✅ | ledger, blacklist, cycle, reviews |
| ledger 写入 | ✅ | |
| 复盘生成器 | ✅ | main.py --mode review |
| blacklist（TTL 30 天） | ✅ | 含复活机制 |
| 周期感知 + 自适应权重 | ✅ | 主升/混沌/退潮/冰点，80/20 平滑 |
| 防守模式 | ✅ | 胜率<40% 自动缩表 |
| 同题材熔断 | ✅ | Top 10 同概念 ≤ 3 只 |

### Phase 6: 调度与验证 ✅

| 任务 | 状态 | 备注 |
|------|------|------|
| Windows 任务计划（9 个任务） | ✅ | 08:30-15:10 |
| E2E 端到端测试 | ⚠️ | 跑通但数据不完整（API 额度耗尽），需首次跑验证 |
| 回测脚本（双轨验证） | ✅ | 热榜重合率 + 涨幅正向率 |
| 多日回测数据 | ⚠️ | 需 API 额度恢复 |

### Phase 7: 增强（后续迭代）❌

| 任务 | 状态 | 备注 |
|------|------|------|
| cyq_perf 筹码分布 | ❌ | 逐股 200 次调用 + 高积分消耗 |
| 并行采集 | ❌ | 需独立限流器设计，当前 ~6-7 分钟已在窗口内 |

---

## 4. 关键代码片段

### safe_call() — tushare_client.py

```python
def safe_call(api_func, **kwargs):
    """全局限流 + 重试，单接口失败不影响其他接口（非阻断式）"""
    global _last_call_time
    for attempt in range(2):
        now = time.time()
        elapsed = now - _last_call_time
        if elapsed < LONG_WAVE:     # 0.8s
            time.sleep(LONG_WAVE - elapsed)
        try:
            result = api_func(**kwargs)
            if result is not None and (not hasattr(result, 'empty') or not result.empty):
                _last_call_time = time.time()
                return result
            if attempt < 1: time.sleep(5)    # 空结果短等
        except Exception as e:
            if attempt < 1: time.sleep(5)
            else: print(f"[tushare] 调用失败: {str(e)[:120]}")
    _last_call_time = time.time()
    return None
```

### build_candidate_pool() — supervisor.py（含渐进退化）

```python
def build_candidate_pool(trade_date: str) -> List[str]:
    """4 个数据源并集。统计可用源数 source_count：
       - source_count < 2 时：活跃异动扩大到 Top 200 + 过滤阈值降低
       - source_count >= 2 时：正常 Top 100 + 正常阈值"""

def apply_filters(codes, trade_date, degraded=False) -> List[str]:
    """degraded=True 时：
       - 最小成交额从 5000万 降至 1000万
       - 最小换手率从 1% 降至 0.5%"""
```

### run_collectors() — supervisor.py

```python
def run_collectors(candidate_pool, trade_date, prev_date, prev_date2) -> dict:
    """顺序执行 6 个 Collector：popularity → capital_flow → technical
       → concept → market_context → institutional"""
    collector_order = [
        ("popularity", _collect_popularity), ("capital_flow", _collect_capital_flow),
        ("technical", _collect_technical),   ("concept", _collect_concept),
        ("market_context", _collect_market_context), ("institutional", _collect_institutional),
    ]
    for name, fn in collector_order:
        try: results[name] = fn(...)
        except Exception as e: results[name] = None
    return results
```

### signal_processor 五维标准化函数

```python
def process_signals(popularity_data, capital_flow_data, technical_data,
                    concept_data, institutional_data, candidate_pool) -> dict:

def _score_popularity(scores, data):
    """热度: ths_rank(100-rank*1.5) + dc_rank + limit(U=100/Z=30) + 双榜加成(+20)"""
def _score_capital_flow(scores, data, candidate_pool):
    """资金: 0.5*主力净流入分位 + 0.3*北向分位 + 0.2*融资分位 + 共振bonus(+10)"""
def _score_technical(scores, data):
    """技术: 0.30*MACD + 0.20*KDJ + 0.20*RSI + 0.30*volume_ratio"""
def _score_concept(scores, data, candidate_pool):
    """题材: 0.25*板块涨停 + 0.30*龙头 + 0.20*题材强度 + 0.25*概念覆盖"""
def _score_institutional(scores, data):
    """机构: 0.5*券商金股 + 0.5*研报覆盖"""
def _detect_risks(scores, technical_data, popularity_data, capital_flow_data):
    """风险标签(5种): 连板过热(≥3) | 高位超买(RSI>85) | 换手异常(>20%)
       | 炸板风险(≥2次) | 资金背离(涨停+主力流出)"""
```

### scoring_engine 加权公式

```python
def calculate_scores(popularity_data, capital_flow_data, technical_data,
                     concept_data, institutional_data, candidate_pool,
                     weights, cycle) -> dict:
    """双轮评分:
    Round1: total = wp*pop + wc*cap + wt*tech + wc2*concept + wi*broker*0.5
    Round2: Top10补充report_rc → 完整机构维度 → 重新计算总分"""
```

### build_reason_short()

```python
def build_reason_short(signals) -> str:
    """拼接 2~3 个最强数值信号（Python 规则）:
       同花顺热榜#N > 东财热榜#N > 涨停 > 板块龙头 > MACD金叉 > 北向净买"""
```

### detect_conflicts() + Alpha 特例

```python
def detect_conflicts(signals, candidate_pool, popularity_data,
                     capital_flow_data, technical_data, concept_data,
                     trade_date) -> dict:
    """维度冲突(8种): 情绪末端陷阱|筹码不稳|筹码松动|涨停出货|
       机构嘴炮|高位筹码博弈|无力回天|疑似对倒
       博弈状态: 分歧转一致|多头力竭|缩量加速|良性分歧
       Alpha特例(3类): A-逆势抗跌 | B-高承接 | C-关键突破"""
```

### `_log_circuit_break()` — 已删除

原设计的熔断机制在实施中被替换为**非阻断式轻量重试**。熔断过于激进——第一次 API 失败即永久阻断所有后续调用。当前 `safe_call` 每次调用独立重试 2 次。

---

## 5. 已知偏差

| 偏差 | 设计文档 | 实施 | 原因 |
|------|---------|------|------|
| safe_call 熔断 | 全局熔断，3 次失败停所有 | 独立重试，不影响其他接口 | 熔断过于激进，单接口失败不应阻断 pipeline |
| moneyflow_dc 3 日滚动 | 近 3 日均值 | 单日数据 | API 限额 2 次/日，无法拉 3 天 |
| concept_detail 全量 | 1 次全市场拉取 | 逐股 ~150 次 | API 要求必传 ts_code 参数 |
| stk_factor_pro | tushare 技术因子 | 替换为 baostock OHLCV 自算 | 日限额 10 次无法覆盖 300+ 只 |
| stk_nineturn | 包含在评分中 | 已移除 | API 返回 40203 无权限 |
| limit_cpt_list | 涨停最强板块 | 替换为 dc_concept.strength | API 返回 40203 无权限 |
| LONG_WAVE | 0.5s | 0.8s | QPS 25 次实测校准 |
| 候选池活跃异动 | Top 50 | Top 100/200 自适应 | 北交所高换手占 Top 50，去 BJ 后候选不足 |
| 渐进退化过滤 | 固定阈值 | 数据源<2 时自动放宽 | 保证 API 限流时候选池仍有合理规模 |
| 总耗时 | ~2 分钟 | ~6-7 分钟 | baostock 60s + concept 335次/268s + 其余 40s |
| 回测指标 | 涨幅 Top 20 重合率 | 热榜重合率 + 涨幅正向率双轨 | 热门股≠涨幅最高股 |
| 技术维度数据源 | tushare stk_factor_pro | baostock OHLCV + 自算指标 | stk_factor_pro 日限额 10 次，无法覆盖 300+ 只候选股 |
| backup 数据源 | 无 | akshare + mootdx | tushare 限流时自动降级，保证 pipeline 可用性 |
| ELITE_COUNT 10→50 | 前10精算(日限额10次) | 前50精算 | v2.1 因 tushare report_rc 日限额降至 10；v2.2 东财 reportapi 无限流恢复 50 |
| 零鉴权替代 tushare | tushare 为主力 | 腾讯财经/同花顺/东财为主力 | tushare 6 个接口日限额被零鉴权源替代，保留 dc_concept/broker_recommend |

---

## 6. 审核问题修复记录

以下为 `implementation_review.md` 中提出的 7 个问题及处理结果：

| # | 严重度 | 问题 | 处理 |
|---|--------|------|------|
| 1 | 🔴 | 候选池 190→14 只 | 实施渐进退化策略：数据源 < 2 时自动扩大到 Top 200 + 成交额阈值降至 1000 万 + 换手率阈值减半 |
| 2 | 🟡 | E2E 数据空缺 | 代码已就绪，需 API 额度恢复后首次运行验证 |
| 3 | 🟡 | validators 路径偏差 | 确认 `validators/opening_check.py` 是独立顶层模块，import 正常 |
| 4 | 🟡 | hsgt_top10 0 条 | API 限流导致，非代码 bug（首日有额度时返回正常） |
| 5 | 🟡 | 测试覆盖不足 | +2 个测试（零数据边界、排序一致性），现 10/10 通过 |
| 6 | 🟢 | Top 50→100 无文档记录 | spec 决策表已补 |
| 7 | 🟢 | main.py / run_premarket.py 双入口 | run_premarket.py 就是 pipeline 薄入口，main.py --mode pre_market 通过 sys.argv 转发调用 |

---

## 7. 端到端测试结果

```
$ python -u -c "(pipeline with baostock+akshare)" --date 20260508

[supervisor] Raw pool: 358 stocks (1/4 sources available)
[supervisor] Filtered pool: 335 stocks
[popularity] tushare limit_list_d rate limited, trying akshare...
[akshare] lhb_detail: 637 stocks converted → 21 matched
[capital_flow] tushare moneyflow_dc rate limited, trying akshare...
[akshare] fund_flow: 10 stocks with net values
[capital_flow] margin_change: 231 rows
[technical] baostock: 335 stocks with indicators  ← 替代 stk_factor_pro
[technical] daily_basic: 335 rows (backup)
[concept] concept_detail: 2094 rows (per-stock 335 calls)
[concept] dc_concept: 595 rows
[institutional] broker_recommend: 155 rows
[scoring_engine] Round1 done, Top 10: ['000547.SZ', ...]
[scoring_engine] Round2 done, 335 stocks
  #1 000547.SZ: total=30.1 pop=0 cap=14 tech=82 concept=68 inst=0
  #2 002334.SZ: total=28.6 pop=0 cap=9 tech=86 concept=61 inst=0
```

**测试条件说明**: 本日已多次调测，tushare 额度耗尽。akshare backup 自动接管（limit_list_d→龙虎榜, moneyflow_dc→个股资金流）。baostock 335/335 技术指标正常。热度/机构维度因 tushare 限流为 0。明天首次跑四维齐全，最高分预计 60-80。

---

## 8. 未完成项

| 项目 | Phase | 原因 |
|------|-------|------|
| cyq_perf 筹码分布 | P7(后续) | 逐股 200 次调用 + 高积分消耗，边际贡献待验证 |
| 并行采集 | P7(后续) | 需独立限流器设计，当前顺序 ~6-7 分钟已在窗口内 |
| 多日回测数据 | P6 | 需 API 额度恢复后多次运行 |
| 完整五维评分 E2E | P6 | 需 API 额度恢复后首次运行 |

---

*报告生成时间: 2026-05-11（审核修订版） | 项目路径: D:/claude_project/hot_stock_agent/*

---

## V3 收敛重构记录

V3 设计文档: `docs/superpowers/specs/2026-05-14-hot-stock-agent-v3-design.md`

V3 原则:

- Python 负责确定性。
- Codex 负责表达和质疑。
- Codex 不改排名。
- `top20_claude.json` 进入兼容期，新主文件为 `top20_report_input.json`。
- 5 日试运行期间不恢复 Windows 任务。

V3 实施计划: `docs/superpowers/plans/2026-05-14-hot-stock-agent-v3.md`

---

## V3 阻塞问题修复补充

2026-05-14 已定位并解决盘前端到端运行超时问题。

根因有两个：

- `baostock_client.py` 的 `_run_with_timeout()` 在超时后仍可能等待工作线程结束，超时保护没有真正释放卡住的调用。
- `concept.collect()` 对候选池逐股调用 Tushare `concept_detail`，在接口限频或连续空返回时会把主流程拖到几十分钟级别。

修复内容：

- `_run_with_timeout()` 超时后取消 future，并使用 `shutdown(wait=False, cancel_futures=True)` 立即释放。
- 题材逐股采集增加 `CONCEPT_DETAIL_MAX_CALLS = 50` 和 `CONCEPT_DETAIL_MAX_MISSES = 5`，连续 5 次无结果后停止弱数据源调用，继续后续流程。
- 新增 `test_v3_timeout.py` 和 `test_v3_concept_blocker.py`，防止超时保护和题材采集阻塞回退。

验证结果：

- `python -m pytest hot_stock_agent -v`：24 个测试全部通过。
- `python -u hot_stock_agent/main.py --mode pre_market --force`：真实端到端运行成功，生成 `top20_report_input.json`、`top20_claude.json`、`top20_full.json`、`prediction.md`。

---

## V3 2026-05-15 试运行补充

2026-05-15 继续试运行时，外部网络大面积失败。首次端到端运行超时，定位后发现新阻塞点为东财研报逐股请求。

根因：

- `institutional.collect()` 会对前 50 只股票逐只请求东财研报。
- 网络不可用时，每只请求最多等待约 15 秒。
- 50 只股票最坏接近 12 分钟，叠加其他源失败重试后会导致端到端运行超时。

修复内容：

- 新增 `INSTITUTIONAL_REPORT_MAX_MISSES = 5`。
- 东财研报连续 5 只股票无结果后熔断，保留 broker_recommend 缓存数据，继续后续流程。
- 新增 `test_v3_institutional_blocker.py`。

验证结果：

- `python -m pytest hot_stock_agent -v`：25 个测试全部通过。
- `python -u hot_stock_agent/main.py --mode pre_market --date 20260515 --force`：真实端到端运行成功。
- 已生成 `hot_stock_agent/output/reports/20260515/top20_report_input.json`。
- `top20_report_input.json` 未发现 `raw` 字段。

质量说明：

2026-05-15 输出是在外部网络异常条件下生成的低覆盖率试运行结果。Top20 中热度维度 0 只有真实数据，资金维度 15 只有真实数据，技术维度 0 只有真实数据，题材维度 18 只有真实数据，机构维度 3 只有真实数据。该结果只能验证降级能力和报告结构，不能作为上线质量判断。

网络恢复后已按用户要求重新执行：

- `python -u hot_stock_agent/main.py --mode pre_market --date 20260515 --force`
- 运行成功完成，输出时间更新为 2026-05-15 09:36:40。
- `top20_report_input.json` 未发现 `raw` 字段。
- Top20 覆盖率更新为：热度 4/20，资金 17/20，技术 20/20，题材 15/20，机构 19/20。

该重跑结果明显优于断网时的低覆盖率结果，可作为 2026-05-15 的 V3 试运行输出继续审阅。
