# Hot Stock Agent V3.12 交付归档

## 交付目标

V3.12 把 Hot Stock Agent 从“生成选股报告”推进到“辅助真实交易闭环”：

- 盘前、盘中、盘后统一为：大盘 -> 短线情绪周期 -> 板块 -> 个股 -> 操作/风控。
- 建立真实交易账本，真实胜率只来自用户实际登记的买入和卖出。
- 将 A 股 T+1、单票最大亏损 -5% 纪律纳入盘中和复盘。
- 把候选池解释改成漏斗式：先看大盘和情绪，再看板块、活跃度、技术、资金和风控。
- 系统仍只做分析、提醒和风控，不自动下单。

## 已完成范围

- 真实交易账本：
  - `buy` 登记买入。
  - `sell` 登记卖出，支持部分卖出和全部卖出。
  - `positions` 查看当前未平仓持仓。
  - 默认状态文件：`hot_stock_agent/state/trades.json`。

- 交易纪律：
  - -3% 预警。
  - -4% 强风险提示。
  - -5% 纪律止损。
  - 当日买入按 T+1 标记为不可卖。
  - 实时现价缺失时，不计算假浮亏，不伪造止损结论。

- 盘前报告：
  - 新结构：大盘、短线情绪周期、板块、候选池漏斗、Top3 核心候选、Top4-10 备选观察、操作/风控。
  - Top3 是核心候选，不等于无条件买入。
  - Top4-10 是备选观察，不作为买入清单。
  - 缺失数据用“待完善”或“降低置信度”表达，不补造数据。

- 盘中报告：
  - 读取真实持仓。
  - 区分“已持仓处理”和“未持仓观察”。
  - 展示 T+1 可卖/不可卖、浮动收益、距离 -5% 纪律线、纪律动作。
  - 未持仓股票提示新开仓的 T+1 隔夜风险。

- 盘后复盘：
  - 区分“预测复盘胜率”和“真实交易统计”。
  - 真实交易统计只统计已闭合交易。
  - 展示累计闭合交易、真实交易胜率、平均收益、最大盈利、最大亏损、累计已实现盈亏、最近 5/20/60 笔胜率。
  - 增加交易纪律复盘：执行止损、违反 -5% 纪律、按计划卖出等。

## 使用方法

### 盘前选股

```powershell
python hot_stock_agent/main.py --mode pre_market --date 20260515 --force --output-suffix v312_final_verify --news-cutoff "2026-05-15 08:30:00"
```

主要查看：

- `hot_stock_agent/output/reports/20260515_v312_final_verify/prediction.md`

### 登记买入

```powershell
python hot_stock_agent/main.py --mode buy --code 601678.SH --name 滨化股份 --price 5.81 --quantity 1000 --reason "Top3 低仓试错"
```

系统会输出 `trade_id`。后续卖出时需要使用这个编号。

### 查看持仓

```powershell
python hot_stock_agent/main.py --mode positions
```

### 登记卖出

```powershell
python hot_stock_agent/main.py --mode sell --trade-id 20260515103000-601678.SH-1 --price 6.05 --quantity 1000 --reason "纪律止盈"
```

### 盘中检查

```powershell
python hot_stock_agent/main.py --mode intraday --date 20260515 --time 1030
```

主要查看：

- `hot_stock_agent/output/reports/20260515/intraday_1030.md`

### 盘后复盘

```powershell
python hot_stock_agent/main.py --mode review --date 20260515
```

主要查看：

- `hot_stock_agent/output/reports/20260515/review.md`
- `hot_stock_agent/output/reports/20260515/daily_report.md`

## 最终验证

本轮收口验证通过：

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests -q
```

结果：

- `111 passed, 304 warnings`

真实流程验证：

```powershell
python hot_stock_agent/main.py --mode pre_market --date 20260515 --force --output-suffix v312_final_verify --news-cutoff "2026-05-15 08:30:00"
python hot_stock_agent/main.py --mode intraday --date 20260515 --time 1030
python hot_stock_agent/main.py --mode review --date 20260515
```

验证结论：

- 盘前报告已生成七段式 V3.12 结构。
- 盘中报告已包含持仓状态和持仓纪律列。
- 复盘报告已包含真实交易统计。
- Tushare 限频时日志明确显示失败或 fast-fail，没有伪装成实时成功。

## 已知限制

- `can_sell_t1()` 当前使用简化日期判断：买入日之后可卖，尚未接入交易所日历。
- 短线情绪周期仍主要来自已有 `cycle.json` 和 market context，涨停家数、炸板率、晋级率等细项还未完整结构化。
- 候选池漏斗中的部分层级目前是解释性输出，后续可继续把板块持续性、竞价强度、缩量回踩等变成可计算字段。
- 控制台在当前 PowerShell 环境下可能显示中文乱码，但 Markdown/JSON 文件按 UTF-8 正常写入。
- 系统不做自动下单，也不替代人工交易决策。

## 下一版建议

V3.13 可以优先考虑：

1. 交易日历接入：让 T+1 判断识别周末、节假日和非交易日。
2. 开盘 9:30、盘中 13:30 报告时间点标准化。
3. 短线情绪周期结构化：涨停、跌停、连板高度、晋级率、炸板率、高位反馈。
4. 盘中链路总结：对比盘前 Top3、上一时间点变化、预测是否兑现。
5. 漏斗字段数据化：板块持续性、竞价强度、放量启动、缩量回踩、财务风控。
