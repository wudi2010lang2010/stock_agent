# Hot Stock Agent V3.3 两阶段粗排与精查池执行计划

## 前置说明

本计划用于实现“方案 3：粗排 -> 精查池 -> 本地优先补齐 -> 二次评分”。

在本计划写入前，曾经产生了部分代码改动，但尚未验证。后续执行必须以本计划为准，先修正中间态，再测试。

## 当前已产生的代码中间态

已新增：

- `hot_stock_agent/context/refine_pool.py`

已修改：

- `hot_stock_agent/agents/collectors/concept.py`
- `hot_stock_agent/agents/supervisor.py`
- `hot_stock_agent/scripts/run_premarket.py`

当前风险：

- `run_premarket.py` 已插入两阶段逻辑，但尚未跑测试。
- `run_collectors()` 已增加 `include_concept` 参数，但盘前调用点还需要确认是否真正跳过重题材采集。
- 精查池构建工具还没有单元测试。
- 需要确认粗排阶段不会触发 `concept_detail` 逐股查询。

## 实施步骤

### 1. 稳定精查池构建工具

文件：

- `hot_stock_agent/context/refine_pool.py`

要求：

- 输入粗排后的 `sorted_signals` 和 `candidate_meta`。
- 输出：
  - `codes`
  - `meta`
- 入池原因必须可追溯。
- 精查池上限默认 50。

验证：

- 粗排 TopN 入池。
- A/B 层兜底入池。
- 强资金/强技术兜底入池。
- 上限生效。

### 2. 稳定题材采集接口

文件：

- `hot_stock_agent/agents/collectors/concept.py`

要求：

- `collect_light(trade_date)` 只采集 `dc_concept` 和 `limit_list_d_all`。
- `collect_for_refine_pool(codes, trade_date)` 只对精查池补 `concept_detail`。
- 原 `collect(candidate_pool, trade_date)` 保持兼容。

验证：

- `collect_light()` 不调用 `get_concept_detail_cached()`。
- `collect_for_refine_pool()` 只查询传入列表。

### 3. 改造盘前流程

文件：

- `hot_stock_agent/scripts/run_premarket.py`
- `hot_stock_agent/agents/supervisor.py`

流程：

1. 生成候选池。
2. 跳过重题材采集，运行热度、资金、技术、市场环境、机构。
3. 用 `collect_light()` 补轻量题材。
4. 第一次评分得到粗排。
5. 构建精查池。
6. 用 `collect_for_refine_pool()` 补精查池题材。
7. 第二次评分生成最终 Top20/Top5。
8. 输出精查池元信息到 `overnight_context.json`。

验证：

- 全量测试通过。
- 真实运行生成报告。
- 日志出现精查池大小。

### 4. 追溯输出

输出到 `overnight_context.json`：

- `refine_pool.candidate_count`
- `refine_pool.coarse_top_n`
- `refine_pool.max_refine_size`
- `refine_pool.refine_pool_size`
- `refine_pool.reasons_by_code`

## 成功标准

- `python -m pytest hot_stock_agent -v` 通过。
- 真实盘前输出目录生成完整报告。
- 题材精查不再对全候选池前 50 无差别执行，而是只对精查池执行。
- 精查池原因可在输出文件中追溯。

## 暂不做

- 不引入数据库。
- 不做并发精查。
- 不改 Top5 策略生成逻辑。
- 不重构评分器内部权重。

## 执行记录（2026-05-15）

已完成：

- 新增 `hot_stock_agent/context/refine_pool.py`，用于构建可追溯精查池。
- `run_premarket.py` 改为“轻量粗排 -> 精查池 -> 概念明细补齐 -> 二次评分”。
- `concept.collect_light()` 不再查询逐股 `concept_detail`。
- `concept.collect_for_refine_pool()` 仅对精查池查询 `concept_detail`。
- `run_collectors()` 支持 `include_concept=False`，盘前第一阶段跳过重题材采集。
- 新增配置：`REFINE_POOL_COARSE_TOP_N = 40`、`REFINE_POOL_MAX_SIZE = 50`。
- 删除盘前流程中重复的手工 `process_signals()` 调用，减少重复事件检查和耗时。

验证结果：

- `python -m pytest hot_stock_agent -v`：62 passed。
- 真实运行命令：
  - `python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v33_refine_verify`
- 输出目录：
  - `hot_stock_agent/output/reports/20260515_v33_refine_verify`
- 输出文件：
  - `overnight_context.json`
  - `overnight_context.md`
  - `prediction.md`
  - `top20_report_input.json`
  - `top20_full.json`
  - `top20_claude.json`
- 候选池数量：172。
- 粗排 TopN：40。
- 精查池数量：50。
- 精查池概念明细：50 次调用，合并 296 行，大部分命中本地缓存，少数新增缓存落盘。
- Top20 输出数量：20。
- 资金潮汐：冰点，策略倾向为轻仓观察，等待新主线确认。

遗留风险：

- 第一次冷启动时，如果本地概念明细缓存缺失较多，精查阶段仍会受 Tushare 接口速度和限频影响。
- 当前方案只做串行精查，暂未做并发和单股硬超时；如果后续实盘耗时仍偏长，再进入下一轮优化。

## 补充优化计划：概念精查硬超时

目标：

- 解决冷启动时单只股票 `concept_detail` 查询拖慢整条盘前流程的问题。
- 保持本地优先逻辑不变：有本地缓存先用本地；缺失时才请求接口。
- 实时/准实时数据仍遵守原规则，不用旧本地文件替代失败的实时接口。

实施范围：

- `hot_stock_agent/agents/collectors/concept.py`
  - 对 `get_concept_detail_cached(code)` 增加单股硬超时。
  - 超时视为一次缺失，继续后续股票。
  - 连续缺失达到 `CONCEPT_DETAIL_MAX_MISSES` 后停止精查。
- `hot_stock_agent/config/settings.py`
  - 新增 `CONCEPT_DETAIL_TIMEOUT_SECONDS`。
- `hot_stock_agent/tests/test_v33_concept_light.py`
  - 增加超时不阻塞主流程的测试。

验收标准：

- 单股概念明细超时时，`collect_for_refine_pool()` 能快速返回。
- 全量测试 `python -m pytest hot_stock_agent -v` 通过。

执行记录：

- 已新增 `CONCEPT_DETAIL_TIMEOUT_SECONDS = 8.0`。
- 已对精查池逐股 `concept_detail` 查询增加硬超时保护。
- 超时或异常会计为一次缺失，并继续后续股票；连续缺失仍按 `CONCEPT_DETAIL_MAX_MISSES` 熔断。
- 新增测试 `test_collect_for_refine_pool_treats_detail_timeout_as_miss`。
- 局部测试：
  - `python -m pytest hot_stock_agent/tests/test_v33_concept_light.py hot_stock_agent/tests/test_v3_concept_blocker.py -v`
  - 结果：4 passed。
- 全量测试：
  - `python -m pytest hot_stock_agent -v`
  - 结果：63 passed。
- 真实运行命令：
  - `python -u hot_stock_agent/scripts/run_premarket.py --date=20260515 --force --output-suffix=v33_refine_timeout_verify`
- 真实运行结果：
  - 耗时约 230 秒。
  - 候选池 172 只。
  - 精查池 50 只。
  - 概念明细 50 次调用，合并 325 行。
  - Top20 输出 20 条。
  - 本次未触发单股超时，说明超时保护作为异常兜底存在，不影响正常产出。
