# 热门股 Agent V3 实施计划

> 给执行者：实现时必须逐项勾选任务。每个任务都要先写测试，再实现，再验证。不得恢复 Windows 任务计划。

**目标：** 将热门股 Agent 收敛为 V3：Python 负责确定性评分，Codex 负责中文报告表达且不改排名。

**架构：** 保留现有 `hot_stock_agent` 包和主流程。新增 `top20_report_input.json`，保留 `top20_claude.json` 兼容期；修复风险等级、防守模式、北向资金边界、数据覆盖率和复盘指标。

**技术栈：** Python、pandas、pydantic、pytest、现有 `hot_stock_agent` 模块。

---

## 一、文件职责

需要修改：

- `hot_stock_agent/reports/generator.py`
  - 输出 `top20_report_input.json`。
  - 兼容输出旧文件 `top20_claude.json`。
  - 防守模式下 Markdown 只展示 Top5。

- `hot_stock_agent/scripts/run_intraday_check.py`
  - 优先读取 `top20_report_input.json`。
  - 找不到时回退读取 `top20_claude.json`。

- `hot_stock_agent/scripts/run_opening_check.py`
  - 同上。

- `hot_stock_agent/main.py`
  - 复盘模式优先读取 `top20_report_input.json`。
  - 增加 V3 复盘指标计算。

- `hot_stock_agent/agents/processors/signal_processor.py`
  - 增加风险等级规则。
  - 事件风险必须进入最终输出。
  - 增加 `data_quality`，记录维度数据是否缺失。

- `hot_stock_agent/agents/processors/rank_aggregator.py`
  - 将 `data_quality` 传入最终排序结果。

- `hot_stock_agent/agents/collectors/capital_flow.py`
  - 不再制造 `__TOTAL__` 假个股行。
  - 北向资金总量只作为市场级信息。

- `hot_stock_agent/agents/collectors/market_context.py`
  - 将同花顺北向资金总量写入市场环境。

- `hot_stock_agent/models/state.py`
  - 增加北向资金市场级字段。

- `hot_stock_agent/config/settings.py`
  - 增加 V3 文件名和兼容期配置。

- `hot_stock_agent/utils/state_manager.py`
  - 复盘 JSON 支持保存 V3 指标。

- `hot_stock_agent/RUNBOOK.md`
  - 说明 V3 手动试运行流程。
  - 明确 5 日试运行期间不恢复 Windows 任务。

- `hot_stock_agent/IMPLEMENTATION_REPORT.md`
  - 增加 V3 追溯记录。

需要新增：

- `hot_stock_agent/codex_report_prompt.md`
- `hot_stock_agent/tests/test_v3_outputs.py`
- `hot_stock_agent/tests/test_v3_risk.py`
- `hot_stock_agent/tests/test_v3_defense.py`
- `hot_stock_agent/tests/test_v3_capital_flow.py`
- `hot_stock_agent/tests/test_v3_review.py`

---

## 二、任务清单

### 任务 1：输出 `top20_report_input.json`

验证目标：

- `generate_outputs()` 同时生成 `top20_full.json`、`top20_report_input.json`、兼容期旧文件 `top20_claude.json`。
- `top20_report_input.json` 不包含 `rsi_6`、`macd_dif`、`raw` 等原始指标。

测试文件：

- `hot_stock_agent/tests/test_v3_outputs.py`

执行命令：

```powershell
python -m pytest hot_stock_agent/tests/test_v3_outputs.py -v
```

完成状态：

- 已完成。
- 当前验证：`test_v3_outputs.py` 通过。

### 任务 2：读取侧优先使用 V3 文件

验证目标：

- 开盘、盘中、复盘优先读取 `top20_report_input.json`。
- 旧目录只有 `top20_claude.json` 时仍能兼容读取。

涉及文件：

- `hot_stock_agent/reports/generator.py`
- `hot_stock_agent/scripts/run_intraday_check.py`
- `hot_stock_agent/scripts/run_opening_check.py`
- `hot_stock_agent/main.py`

完成状态：

- 已完成。
- 当前验证：`test_v3_outputs.py` 通过。

### 任务 3：修复风险等级

验证目标：

- 0 到 1 个普通风险标签为“低”。
- 2 个普通风险标签为“中”。
- 3 个及以上普通风险标签为“高”。
- `连板过热`、`即将解禁`、`业绩预警` 直接为“高”。
- 事件风险不会因为二次评分而从最终输出中丢失。

测试文件：

- `hot_stock_agent/tests/test_v3_risk.py`

执行命令：

```powershell
python -m pytest hot_stock_agent/tests/test_v3_risk.py hot_stock_agent/tests/test_scoring.py -v
```

完成状态：

- 已完成。
- 当前验证：风险测试和评分测试通过。

### 任务 4：防守模式实际缩表

验证目标：

- `defense_mode=True` 时，`prediction.md` 只展示 Top5。
- 报告中必须出现“防守模式”。

测试文件：

- `hot_stock_agent/tests/test_v3_defense.py`

执行命令：

```powershell
python -m pytest hot_stock_agent/tests/test_v3_defense.py -v
```

完成状态：

- 已完成。

### 任务 5：北向资金边界修复

验证目标：

- 不再将同花顺北向总量写成 `__TOTAL__` 假个股。
- 北向资金总量只进入 `MarketContext`。
- 个股资金评分只使用个股级数据。

测试文件：

- `hot_stock_agent/tests/test_v3_capital_flow.py`

执行命令：

```powershell
python -m pytest hot_stock_agent/tests/test_v3_capital_flow.py hot_stock_agent/tests/test_scoring.py -v
```

完成状态：

- 已完成。

### 任务 6：增加数据覆盖率字段

验证目标：

- 每只股票都有 `data_quality`。
- 缺失维度标记为 `missing`。
- 有真实信号贡献的维度标记为 `available`。
- `data_quality` 进入 `top20_report_input.json`。

测试文件：

- `hot_stock_agent/tests/test_v3_capital_flow.py`
- `hot_stock_agent/tests/test_v3_outputs.py`

完成状态：

- 已完成。

### 任务 7：复盘指标完善

验证目标：

- 复盘指标包含 Top5 正向率、Top10 正向率、Top10 平均涨幅、热榜重合率、跌幅超过 3% 数量。
- `state/reviews/YYYYMMDD.json` 保存 `metrics` 字段。

测试文件：

- `hot_stock_agent/tests/test_v3_review.py`

执行命令：

```powershell
python -m pytest hot_stock_agent/tests/test_v3_review.py -v
```

完成状态：

- 已完成。

### 任务 8：Codex 报告规则文档

验证目标：

- 新增 `hot_stock_agent/codex_report_prompt.md`。
- 文档必须中文。
- 明确 Codex 不改排名、不新增股票、不读 `top20_full.json` 重新解释指标。

完成状态：

- 已完成。

### 任务 9：运行手册和实施报告追溯

验证目标：

- `RUNBOOK.md` 说明 V3 手动试运行流程。
- `RUNBOOK.md` 明确 5 日试运行期间不恢复 Windows 任务。
- `IMPLEMENTATION_REPORT.md` 追加 V3 设计文档和实施计划链接。

完成状态：

- 已完成。

### 任务 10：完整验证

已完成的验证：

```powershell
python -m pytest hot_stock_agent/tests/test_v3_outputs.py hot_stock_agent/tests/test_v3_risk.py hot_stock_agent/tests/test_v3_defense.py hot_stock_agent/tests/test_v3_capital_flow.py hot_stock_agent/tests/test_v3_review.py -v
```

结果：

- 12 个 V3 测试全部通过。

```powershell
python -m pytest hot_stock_agent -v
```

结果：

- 22 个测试全部通过。

未完成的验证：

- `python hot_stock_agent/main.py --mode pre_market --force` 两次超时。
- 第一次 5 分钟超时。
- 第二次 12 分钟超时。
- 已停止残留进程。
- 需要作为独立阻塞问题继续定位。

---

## 三、当前阻塞问题

### 问题

V3 代码级测试全部通过，但实际盘前端到端生成超时，未生成新的 `top20_report_input.json`。

### 已收集证据

90 秒探针显示流程已完成：

- 候选池构建
- 同花顺热点
- akshare 龙虎榜 fallback
- 同花顺北向市场级资金
- akshare 个股资金 fallback
- margin 变化
- baostock 登录

探针在 baostock 技术采集附近停止，后续未进入腾讯财经、题材、市场环境、机构采集日志。

### 初步怀疑

`baostock_client.py` 的 `_run_with_timeout()` 使用 `ThreadPoolExecutor` 的 `with` 语句。即使 `future.result(timeout=...)` 抛出超时，退出 `with` 时仍可能等待线程结束，导致超时保护失效。

下一步必须先写最小测试验证这个假设，再修复。

---

## 四、禁止事项

- 不恢复 Windows 任务计划。
- 不把单日结果写成上线结论。
- 不让 Codex 修改排名。
- 不用北向市场总量给个股打资金分。
- 不在未定位根因前继续给 `pre_market` 加随机超时或跳过逻辑。

---

## 五、阻塞问题修复记录

### 最终结论

真实阻塞由两个外部数据源调用问题叠加造成：

- `baostock_client.py` 的 `_run_with_timeout()` 在超时后仍可能等待工作线程结束，导致超时保护失效。
- `concept.collect()` 对候选池逐股调用 `concept_detail`，当 Tushare 限频或连续空返回时，319 只候选股会把主流程拖到几十分钟级别。

### 已实施修复

- 修复 `_run_with_timeout()`：超时后取消 future，并用 `shutdown(wait=False, cancel_futures=True)` 立即释放，不再等待卡住的线程。
- 为题材逐股采集增加上限和熔断：
  - `CONCEPT_DETAIL_MAX_CALLS = 50`
  - `CONCEPT_DETAIL_MAX_MISSES = 5`
- `concept_detail` 连续 5 次无结果后停止逐股调用，继续执行 `dc_concept`、`market_context`、`institutional` 等后续流程。

### 验证结果

已通过：

```powershell
python -m pytest hot_stock_agent -v
```

结果：24 个测试全部通过。

已通过真实端到端运行：

```powershell
python -u hot_stock_agent/main.py --mode pre_market --force
```

结果：

- 运行成功完成。
- 生成 `hot_stock_agent/output/reports/20260514/top20_report_input.json`。
- 同步生成兼容文件 `top20_claude.json`。
- 生成 `top20_full.json` 和 `prediction.md`。

### 当前状态

阻塞问题已解决。V3 仍处于试运行阶段，暂不恢复 Windows 任务计划。

---

## 六、2026-05-15 试运行记录

### 运行结论

2026-05-15 首次端到端运行再次超时。按系统化调试复现后，确认这不是昨天的 baostock 或题材采集问题，而是外部网络失败时机构研报采集缺少熔断。

### 证据

当天多个零鉴权外部源同时失败：

- 同花顺热点：连接失败。
- 同花顺北向：连接失败。
- akshare 龙虎榜：东财连接失败。
- akshare 个股资金：东财连接失败。
- baostock：登录超时，已按昨天修复逻辑跳过。
- 腾讯财经：DNS 解析失败。
- iwencai：连接失败。
- 东财研报：连续连接失败。

原有机构采集会对前 50 只股票逐只请求东财研报。网络不可用时，每只最多等待约 15 秒，最坏接近 12 分钟，因此导致端到端运行超时。

### 修复

- 新增 `INSTITUTIONAL_REPORT_MAX_MISSES = 5`。
- `institutional.collect()` 对东财研报逐股请求增加连续失败熔断。
- 连续 5 只股票无研报结果后停止东财研报采集，继续后续评分和报告生成。
- 新增测试 `hot_stock_agent/tests/test_v3_institutional_blocker.py`。

### 验证

已通过：

```powershell
python -m pytest hot_stock_agent -v
```

结果：25 个测试全部通过。

已通过真实端到端运行：

```powershell
python -u hot_stock_agent/main.py --mode pre_market --date 20260515 --force
```

结果：

- 运行成功完成。
- 生成 `hot_stock_agent/output/reports/20260515/top20_report_input.json`。
- 同步生成 `top20_claude.json`、`top20_full.json`、`prediction.md`。
- `top20_report_input.json` 未发现 `raw` 字段。

### 今日输出质量提示

由于外部网络大面积失败，2026-05-15 输出属于低覆盖率试运行结果：

- 热度维度：Top20 中 0 只有真实数据。
- 资金维度：Top20 中 15 只有真实数据。
- 技术维度：Top20 中 0 只有真实数据。
- 题材维度：Top20 中 18 只有真实数据。
- 机构维度：Top20 中 3 只有真实数据。

该结果可以用于验证系统降级能力和报告结构，不应用作上线质量判断。

### 网络恢复后重跑记录

用户确认网络断开后，已重新执行：

```powershell
python -u hot_stock_agent/main.py --mode pre_market --date 20260515 --force
```

结果：

- 运行成功完成。
- 输出时间更新为 2026-05-15 09:36:40。
- 已覆盖生成 `top20_report_input.json`、`top20_claude.json`、`top20_full.json`、`prediction.md`。
- `top20_report_input.json` 未发现 `raw` 字段。

重跑后 Top20 数据覆盖率：

- 热度维度：4 只有真实数据。
- 资金维度：17 只有真实数据。
- 技术维度：20 只有真实数据。
- 题材维度：15 只有真实数据。
- 机构维度：19 只有真实数据。

重跑结果明显优于断网时的低覆盖率结果，可作为 2026-05-15 的 V3 试运行输出继续审阅。
