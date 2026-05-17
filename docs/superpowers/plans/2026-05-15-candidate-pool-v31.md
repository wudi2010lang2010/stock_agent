# V3.1 候选池优化执行记录

目标：把候选池从“来源并集”升级为“分层候选池”，同时保持旧接口兼容。

## 执行任务

1. 新增候选池元数据接口。
2. 增加来源记录、层级、可信度、入池原因。
3. 限制活跃异动兜底规模。
4. 按层级和可信度稳定排序。
5. 补充测试，验证旧接口兼容和新元数据行为。

## 验证命令

```powershell
python -m pytest hot_stock_agent/tests/test_v3_candidate_pool.py -v
python -m pytest hot_stock_agent -v
```

## 执行结果

已完成：

- 新增 `build_candidate_pool_with_meta(trade_date)`。
- `build_candidate_pool(trade_date)` 保持旧接口，只返回股票代码列表。
- 每只候选股记录：
  - `candidate_sources`
  - `candidate_tier`
  - `source_confidence`
  - `why_in_pool`
  - `first_seen_order`
- 候选排序改为：层级优先，其次来源可信度，其次入池顺序。
- 活跃异动兜底数量改为配置项：
  - `CANDIDATE_ACTIVE_TOP_N_NORMAL = 80`
  - `CANDIDATE_ACTIVE_TOP_N_DEGRADED = 120`
- 热榜数量改为配置项：`CANDIDATE_HOT_TOP_N = 50`
- 当 Tushare `ths_hot` 不可用时，候选池会调用零鉴权同花顺热点作为 B 层 fallback，来源标记为 `ths_hot_zero_auth`。

已通过验证：

```powershell
python -m pytest hot_stock_agent/tests/test_v3_candidate_pool.py -v
```

结果：3 个候选池测试全部通过。

```powershell
python -m pytest hot_stock_agent -v
```

结果：28 个测试全部通过。

补充验证：

```powershell
python -m pytest hot_stock_agent/tests/test_v3_candidate_pool.py -v
```

结果：4 个候选池测试全部通过。

```powershell
python -m pytest hot_stock_agent -v
```

结果：29 个测试全部通过。

## 2026-05-15 实际候选池检查

以 `20260514` 为候选池基准交易日：

- Tushare `limit_list_d`：频率超限。
- Tushare `ths_hot`：频率超限。
- 零鉴权同花顺热点：返回 79 只，候选池取 Top50。
- Tushare `dc_hot`：频率超限。
- 活跃异动：降级模式下取换手率 Top120 + 量比 Top120。

过滤后结果：

- 候选池总数：231 只。
- 可用来源：2/4。
- 降级模式：是。
- B 层：29 只，来源为 `ths_hot_zero_auth`。
- C 层：202 只，来源为 `turnover_top` 或 `volume_ratio_top`。

结论：fallback 生效后，候选池不再是纯 C 层活跃股池，前排优先进入同花顺零鉴权热榜票。

## SkillHub A 层探针记录

用户提出 `同花顺SkillHub-全技能手册.md` 可能比 Tushare 更稳定。已用 `iwencai_client.py` 对 2026-05-14 做探针。

第一次探针因 PowerShell 中文编码损坏，查询被 API 识别成泛化查询，返回 5524 只全市场股票，不可用。

第二次用 Unicode 转义构造查询，结果正常：

- `2026年5月14日涨停股票`：返回 80 行，字段包括 `股票代码`、`股票简称`、`涨停[20260514]`。
- `2026年5月14日连板股票`：返回 28 行，字段包括 `股票代码`、`股票简称`、`涨停[20260514]`、`连续涨停天数[20260514]`。
- `2026年5月14日首板股票`：返回 52 行，字段包括 `股票代码`、`股票简称`、`首板涨停[20260514]`。
- `2026年5月14日炸板股票`：返回 40 行，字段包括 `股票代码`、`股票简称`、`涨停炸板[20260514]`。
- `20260514涨停，非ST，按连板数降序`：返回 55 行，字段包括 `股票代码`、`股票简称`、`涨停[20260514]`、`连续涨停天数[20260514]`。

判断：

- SkillHub 可以作为 A 层 fallback。
- 优先接入查询：`YYYYMMDD涨停，非ST，按连板数降序`。
- 返回字段足够解析 `ts_code`、股票名称、是否涨停、连续涨停天数。
- 查询每天只需 1 次，额度压力低。
- 注意：必须在 Python 内部用 Unicode/UTF-8 正确传参，避免 PowerShell 中文编码导致泛化查询。

## SkillHub A 层 fallback 接入结果

已接入：

- 新增 `iwencai_client.get_limit_up_candidates(trade_date)`。
- 当 Tushare `limit_list_d` 不可用时，候选池调用 SkillHub 查询：
  - `YYYYMMDD涨停，非ST，按连板数降序`
- fallback 来源标记为 `iwencai_limit_up`。
- 进入 A 层，可信度 `0.9`。

已通过验证：

```powershell
python -m pytest hot_stock_agent/tests/test_v3_candidate_pool.py -v
```

结果：5 个候选池测试全部通过。

```powershell
python -m pytest hot_stock_agent -v
```

结果：30 个测试全部通过。

实际检查 `20260514` 候选池：

- Tushare `limit_list_d`：频率超限。
- SkillHub 涨停 fallback：返回 55 行，过滤后进入候选池 52 只。
- Tushare `ths_hot`：频率超限。
- 零鉴权同花顺热点：返回 79 只，候选池取 Top50，过滤后有 27 只来源命中。
- 活跃异动：正常模式下取换手率 Top80 + 量比 Top80。

过滤后结果：

- 候选池总数：172 只。
- 可用来源：3/4。
- 降级模式：否。
- A 层：52 只，来源为 `iwencai_limit_up`。
- C 层：120 只，来源为 `turnover_top` 或 `volume_ratio_top`。
- 热榜来源有 27 只命中，但基本与 A 层涨停池重合，因此最终未形成单独 B 层。

结论：A 层 fallback 生效后，候选池从纯活跃兜底转为“涨停优先 + 活跃补充”，候选数量从 231 收敛到 172，前排质量明显更符合 V3.1 目标。

## V3.1 对照输出

为避免覆盖 2026-05-15 正式试运行结果，已新增对照输出目录能力：

- 新增 `build_report_output_dir(reference_date, output_suffix)`。
- `run_premarket.py` 支持 `--output-suffix`。
- `main.py` 支持转发 `--output-suffix` 到盘前脚本。

执行命令：

```powershell
python -u hot_stock_agent/main.py --mode pre_market --date 20260515 --force --output-suffix v31_candidate_pool
```

输出目录：

- `hot_stock_agent/output/reports/20260515_v31_candidate_pool/`

验证：

```powershell
python -m pytest hot_stock_agent -v
```

结果：32 个测试全部通过。

## V3.1 与原始 Top20 对照

已生成对照报告：

- `hot_stock_agent/output/reports/20260515_v31_candidate_pool/comparison_vs_original.md`

关键结论：

- 原始 Top20 与 V3.1 Top20 重合 0 只。
- 原始 Top20 盘中可匹配 20 只，上涨 12 只，平均涨跌幅 +1.48%。
- V3.1 Top20 盘中可匹配 20 只，上涨 7 只，平均涨跌幅 -0.46%。
- V3.1 候选池结构更合理，但当前评分没有充分区分“涨停延续”和“涨停退潮”。

下一步建议：

- 不回退候选池。
- 在 A 层候选上增加开盘/盘中确认逻辑。
- 或在评分阶段加强对过热、情绪末端、资金承接不足的惩罚。

## 后续观察点

- 下一次盘前运行时，关注候选池数量是否从 300+ 明显下降。
- 关注 Top50 精算顺序是否更偏向涨停、热榜和高可信来源。
- 如果候选池仍过宽，再考虑把活跃异动拆成 D 层，并要求至少满足成交额、换手、量比中的两个条件。
