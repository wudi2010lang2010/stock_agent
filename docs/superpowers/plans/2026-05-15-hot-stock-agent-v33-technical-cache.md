# Hot Stock Agent V3.3 技术面快照与降级执行记录

## 目标

解决盘前流程在 `technical/baostock` 阶段被外部数据源拖慢或卡住的问题。

## 背景

V3.3 本地数据仓库接入后，清洁复跑时暴露出新的阻塞点：

- `technical` 阶段调用 baostock 批量 K 线。
- baostock 偶发返回解码和压缩异常。
- 盘前流程在技术面阶段无法稳定结束。

典型异常：

- `utf-8 codec can't decode...`
- `Error -3 while decompressing data...`
- `接收数据异常，请稍后再试。`

## 设计

技术面采集生成三类表：

- `factor_pro`：baostock K 线计算出来的技术指标。
- `daily_basic`：腾讯实时行情和估值补充。
- `daily`：Tushare 日线价格备份。

本轮给这三类表增加按日期快照：

- `hot_stock_agent/data/snapshots/technical_factor/YYYYMMDD.json`
- `hot_stock_agent/data/snapshots/technical_daily_basic/YYYYMMDD.json`
- `hot_stock_agent/data/snapshots/technical_daily/YYYYMMDD.json`

读取规则：

1. 优先尝试远程采集。
2. 远程成功后保存快照。
3. 远程失败或返回空时，读取本地快照降级。
4. 快照只保存可 JSON 化字段，不保存 `_ohlcv_df` 原始嵌套 K 线对象。

## 验证标准

- 单元测试覆盖：
  - 远程成功后保存技术面快照；
  - 远程失败时读取已有快照；
  - 快照不包含 `_ohlcv_df`。
- 全量测试通过。
- 真实诊断中，baostock 异常时不再导致流程长时间卡死。

## 已完成改动

- 新增技术面快照路径：
  - `technical_factor/YYYYMMDD.json`
  - `technical_daily_basic/YYYYMMDD.json`
  - `technical_daily/YYYYMMDD.json`
- `technical.collect()` 已在远程成功后写入快照。
- `technical.collect()` 已在远程失败或返回空时读取本地快照降级。
- 快照保存前会移除 `_ohlcv_df`，避免嵌套 DataFrame 造成序列化不稳定。
- 新增测试：
  - `hot_stock_agent/tests/test_v33_technical_cache.py`

## 验证结果

- 相关测试：
  - `python -m pytest hot_stock_agent/tests/test_v33_technical_cache.py hot_stock_agent/tests/test_v33_local_data_store.py hot_stock_agent/tests/test_scoring.py -v`
  - 结果：`9 passed`
- 全量测试：
  - `python -m pytest hot_stock_agent -v`
  - 结果：`53 passed, 258 warnings`
- 真实小样本验证：
  - 使用 Top20 前 20 只股票运行 `technical.collect(codes, "20260515")`
  - 耗时：约 `6.56` 秒
  - 结果：
    - `factor_pro`：20 行
    - `daily_basic`：20 行
    - `daily`：20 行
  - 已生成：
    - `hot_stock_agent/data/snapshots/technical_factor/20260515.json`
    - `hot_stock_agent/data/snapshots/technical_daily_basic/20260515.json`
    - `hot_stock_agent/data/snapshots/technical_daily/20260515.json`
- 降级验证：
  - 模拟 baostock、腾讯、Tushare 全部失败。
  - `technical.collect()` 能从本地快照返回三张表，并按候选池过滤。

## 剩余风险

- 如果本地没有任何技术面快照，第一次运行仍依赖远程数据源。
- 技术面快照是按交易日保存；盘中实时刷新场景后续需要按时间点保存。
