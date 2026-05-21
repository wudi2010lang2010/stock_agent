# Hot Stock Agent V3.19 前置修复：报告日期目录解析设计

## 背景

当前盘前流程支持 `--output-suffix`，会生成类似：

```text
hot_stock_agent/output/reports/20260521_pre/
hot_stock_agent/output/reports/20260521_v319_theme_verify/
```

但盘中、开盘校验、盘后复盘等流程仍有路径直接写法：

```python
settings.REPORTS_DIR / trade_date
```

如果盘前报告不在纯日期目录 `20260521/`，后续流程就可能找不到 `top20_report_input.json`。V3.19 还需要读取上一交易日成交额核心承接，如果目录解析继续散落，容易再次出现“前一天数据因为文件夹命名读不到”。

## 目标

新增一个统一报告目录解析规则：

1. 默认优先找纯日期目录：`YYYYMMDD/`。
2. 如果纯日期目录不存在，或纯日期目录没有有效报告输入，则自动查找 `YYYYMMDD_*` 目录。
3. 多个 suffix 目录同时存在时，优先使用最近修改且包含报告输入文件的目录。
4. 前一交易日报告目录也必须复用同一套解析规则。
5. 旧的 `build_report_output_dir()` 行为保持不变，避免影响盘前写入。

## 不做什么

- 不扫描 `hot_stock_agent/data/`。
- 不改候选池、评分权重、排名逻辑。
- 不引入数据库。
- 不改变报告文件名。
- 不把历史文件伪装成实时数据。

## 设计

在 `hot_stock_agent/reports/generator.py` 中新增或保留兼容函数：

```python
resolve_report_dir_for_date(reference_date, reports_dir=None, output_suffix=None, require_input=False)
resolve_report_input_for_date(reference_date, reports_dir=None, output_suffix=None)
resolve_previous_report_dir(reference_date, n=1, reports_dir=None, require_input=False)
```

解析顺序：

```text
1. 如果传入 output_suffix：直接返回 build_report_output_dir(reference_date, output_suffix)。
2. 检查 reports_dir / reference_date。
3. 如果 require_input=True 且纯日期目录没有 top20_report_input/top20_claude，则继续查 suffix 目录。
4. 查找 reports_dir 下所有 YYYYMMDD_* 目录。
5. require_input=True 时只保留存在报告输入文件的目录。
6. 按最近修改时间倒序选第一个。
7. 如果找不到，返回纯日期目录，用于保留原有错误提示路径。
```

## 需要接入的位置

最小接入：

- `hot_stock_agent/scripts/run_opening_check.py`
- `hot_stock_agent/scripts/run_intraday_check.py`
- `hot_stock_agent/main.py` 的盘后复盘路径
- `hot_stock_agent/backtest/signal_snapshot.py` 读取已有预测输入时

## 测试计划

新增测试覆盖：

1. 纯日期目录存在且有输入文件时，优先返回纯日期目录。
2. 纯日期目录不存在但 `YYYYMMDD_pre` 有输入文件时，能回退到 suffix 目录。
3. 纯日期目录存在但没有输入文件、suffix 目录有输入文件时，`require_input=True` 能选择 suffix。
4. 多个 suffix 目录时，选择最近修改且有输入文件的目录。
5. 周一读取前一交易日报告时，能从周五的 suffix 目录解析。

## 验收命令

```powershell
$env:PYTHONPATH='D:\claude_project'
pytest hot_stock_agent/tests/test_v3190_report_path_resolver.py hot_stock_agent/tests/test_v3_outputs.py -q
```

## 自审

- 这是 V3.19 前置修复，不改变交易逻辑。
- 只统一报告目录读取，不改变报告生成目录命名。
- `require_input=True` 是关键，避免空的纯日期目录遮蔽真正有报告的 suffix 目录。
