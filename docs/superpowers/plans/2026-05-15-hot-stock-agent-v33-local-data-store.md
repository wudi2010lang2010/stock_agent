# Hot Stock Agent V3.3 本地数据仓库执行记录

## 目标

把高限频、可复用的数据沉淀到本地，减少重复请求外部接口，为后续回测、策略记忆和自动盯盘打基础。

## 本轮范围

第一批接入四类数据：

- `stock_basic`：长期本地库。
- `daily_basic`：按交易日快照。
- `limit_list_d`：按交易日快照。
- `concept_detail`：按股票长期缓存。

## 已完成改动

- 新增设计文档：
  - `docs/superpowers/specs/2026-05-15-hot-stock-agent-v33-local-data-store-design.md`
- 新增本地数据仓库工具：
  - `hot_stock_agent/utils/local_data_store.py`
- 新增测试：
  - `hot_stock_agent/tests/test_v33_local_data_store.py`
- 接入本地优先读取：
  - `tushare_client.get_stock_basic_cached()`
  - `tushare_client.get_daily_basic_cached()`
  - `tushare_client.get_limit_list_d_cached()`
  - `tushare_client.get_concept_detail_cached()`
- 已切换调用方：
  - 候选池活跃数据读取使用 `daily_basic` 本地快照。
  - 候选池过滤使用 `stock_basic` 本地库。
  - 盘前名称映射使用 `stock_basic` 本地库。
  - 题材采集使用 `concept_detail` 本地缓存。
- 已补充数据新鲜度策略：
  - `local_first`：历史不可变快照，本地优先。
  - `ttl_cache`：低频变化数据，未过期本地优先。
  - `remote_first_strict`：实时或准实时数据，接口优先，接口失败默认返回缺失，不读取旧本地文件。
  - `remote_first`：仅保留给显式允许旧快照降级的场景使用。
- 已接入策略：
  - `stock_basic` 使用 `ttl_cache`。
  - `concept_detail` 使用 `ttl_cache`。
  - `daily_basic` 已收盘日期使用 `local_first`，未收盘当天使用 `remote_first_strict`。
  - `limit_list_d` 已收盘日期使用 `local_first`，未收盘当天使用 `remote_first_strict`。

## 过程问题与修复

### 1. 测试污染真实本地仓库

早期测试失败时，候选池测试把假的 `stock_basic` 和 `limit_list_d/20260515` 写入了真实 `hot_stock_agent/data/`。

处理：

- 已删除污染文件：
  - `hot_stock_agent/data/local/stock_basic.json`
  - `hot_stock_agent/data/snapshots/limit_list_d/20260515.json`
  - `hot_stock_agent/data/snapshots/daily_basic/20260515.json`
- 已重新拉取真实 `stock_basic`，共 5517 行。
- 已更新候选池测试，让测试替换 cached 入口，避免再次写入真实仓库。

### 2. 小 JSON 文件读取过慢

第一版 `local_data_store` 使用 `pandas.read_json` 读取单股缓存。真实运行发现小文件多次读取很慢。

处理：

- 已改成标准库 `json.load/json.dump`。
- 保留对旧版 JSON 结构的兼容读取。

## 验证结果

- 相关测试：
  - `python -m pytest hot_stock_agent/tests/test_v33_local_data_store.py hot_stock_agent/tests/test_v3_candidate_pool.py hot_stock_agent/tests/test_v3_concept_blocker.py -v`
  - 结果：`10 passed`
- 全量测试：
  - `python -m pytest hot_stock_agent -v`
  - 初始结果：`51 passed, 255 warnings`
- 新鲜度规则追加测试：
  - `python -m pytest hot_stock_agent/tests/test_v33_local_data_store.py hot_stock_agent/tests/test_v3_candidate_pool.py -v`
  - 结果：`12 passed`
- 新鲜度规则全量回归：
  - `python -m pytest hot_stock_agent -v`
  - 结果：`56 passed, 261 warnings`
- 实时严格规则追加：
  - 接口失败时，`remote_first_strict` 不读取本地旧文件，返回缺失。
- 真实数据验证：
  - `stock_basic` 已保存到 `hot_stock_agent/data/local/stock_basic.json`
  - 行数：5517
  - 示例：`000001.SZ 平安银行`

## 真实运行观察

### 成功点

- `daily_basic/20260514` 已命中本地快照。
- `stock_basic` 已命中本地库。
- 多只 `concept_detail` 已命中本地缓存。
- 缺失的概念明细能远程补查并保存。

### 新暴露问题

完整盘前清洁复跑时，流程卡在 `technical/baostock` 阶段，并出现多条解码异常：

- `utf-8 codec can't decode...`
- `Error -3 while decompressing data...`
- `接收数据异常，请稍后再试。`

这不是 V3.3 本地仓库问题，而是技术面数据源稳定性问题。后续需要给 `technical` 增加本地快照、失败降级和更严格超时。

## 下一步建议

1. 给 `technical` 数据增加本地快照：
   - baostock K线指标；
   - 腾讯实时行情；
   - Tushare daily 批量结果。
2. 改造题材方案 3：
   - 先粗排；
   - 构建精查池；
   - 对精查池用 `concept_detail` 缓存补齐；
   - 二次评分。
3. 增加数据仓库统计输出：
   - 命中多少；
   - 请求多少；
   - 保存多少；
   - 失败多少；
   - 降级多少。
