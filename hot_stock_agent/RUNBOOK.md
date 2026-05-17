# 每日操作手册

## 数据源

| 数据源 | 用途 | 鉴权 |
|--------|------|------|
| tushare | 基本面/情绪/题材/资金 | .env 中 TUSHARE_TOKEN |
| baostock | 技术指标 (OHLCV自算) | 无 |
| akshare | 低频backup (龙虎榜/北向/资金流) | 无 |
| mootdx | 盘中实时 (备选) | 无 |

## 自动运行（V2 历史方式，V3 试运行期间不要启用）

以管理员身份运行 PowerShell，执行：

```powershell
D:\claude_project\hot_stock_agent\scripts\setup_scheduled_tasks.ps1
```

V3 5 日试运行期间不要执行此脚本。试运行完成并确认恢复任务计划后，再使用本节。

会自动创建以下任务计划：

| 时间 | 任务 | 命令 |
|------|------|------|
| 08:30 | 盘前预测 | `python main.py --mode pre_market` |
| 09:35 | 开盘校验 | `python main.py --mode opening` |
| 10:00 | 盘中快照 | `python main.py --mode intraday --time 1000` |
| 10:30 | 盘中快照 | `python main.py --mode intraday --time 1030` |
| 11:00 | 盘中快照 | `python main.py --mode intraday --time 1100` |
| 13:30 | 盘中快照 | `python main.py --mode intraday --time 1330` |
| 14:00 | 盘中快照 | `python main.py --mode intraday --time 1400` |
| 14:30 | 盘中快照 | `python main.py --mode intraday --time 1430` |
| 15:10 | 盘后复盘 | `python main.py --mode review` |

## 手动运行

```bash
# 盘前预测（使用前一交易日数据）
cd D:\claude_project
python hot_stock_agent/main.py --mode pre_market

# 指定日期
python hot_stock_agent/main.py --mode pre_market --date 20260509

# 开盘校验
python hot_stock_agent/main.py --mode opening --date 20260511

# 盘中快照
python hot_stock_agent/main.py --mode intraday --time 1000

# 盘后复盘
python hot_stock_agent/main.py --mode review --date 20260511
```

## 回测验证

```bash
cd D:\claude_project
python hot_stock_agent/scripts/run_backtest.py --dates 20260505,20260506,20260507
```

## 输出位置

```
output/reports/{date}/
├── top20_full.json      # 全量数据（含原始指标）
├── top20_report_input.json # Codex 报告输入（仅维度分+标签）
├── top20_claude.json    # V3 兼容期旧文件名
├── prediction.md        # 盘前报告
├── opening_check.json   # 9:35 开盘校验结果
├── review.md            # 盘后复盘报告
└── intraday_HHMM.json   # 盘中快照
```

## V3 手动试运行流程

V3 第一阶段不恢复 Windows 任务计划。每天手动运行，确认输出后再进入下一天。

### 盘前

```powershell
cd D:\claude_project
python hot_stock_agent/main.py --mode pre_market --force
```

检查：

- `hot_stock_agent/output/reports/YYYYMMDD/top20_full.json`
- `hot_stock_agent/output/reports/YYYYMMDD/top20_report_input.json`
- `hot_stock_agent/output/reports/YYYYMMDD/prediction.md`

### 盘中快照

```powershell
cd D:\claude_project
python hot_stock_agent/main.py --mode intraday --time 1000
python hot_stock_agent/main.py --mode intraday --time 1330
python hot_stock_agent/main.py --mode intraday --time 1430
```

### 盘后复盘

```powershell
cd D:\claude_project
python hot_stock_agent/main.py --mode review
```

检查：

- `review.md`
- `daily_report.md`
- `state/reviews/YYYYMMDD.json`

### 5 日试运行完成前禁止事项

- 不恢复 Windows 任务计划。
- 不启用 LLM 重排。
- 不根据单日胜负修改权重。

## 验证指标

- 热榜重合率：预测 Top 10 与次日 ths_hot/dc_hot Top 20 重合数 ≥ 4/10
- 涨幅正向率：预测 Top 10 中次日涨幅 > 0 的比例 ≥ 6/10

## 排查

```bash
# 查看任务计划
taskschd.msc

# 查看 git 日志
git log --oneline -10

# 手动测试单个接口
python -c "from hot_stock_agent.utils.tushare_client import get_daily; print(get_daily('20260508', ['000858.SZ']))"
```
