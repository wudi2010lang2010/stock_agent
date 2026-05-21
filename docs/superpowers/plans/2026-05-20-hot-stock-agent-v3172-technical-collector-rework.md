# Hot Stock Agent V3.17.2 Implementation Plan

> TDD only. All tests mock external sources.

**Goal:** technical collector < 10s (target 3-5s).

**Boundary:** no scoring/ranking/candidate pool changes. baostock kept as fallback.

---

## 文件范围

**新增：** `adapters/mootdx_adapter.py`  
**修改：** `agents/collectors/technical.py`  
**新增测试：** `tests/test_v3172_technical_collector.py`

---

## Task 1：mootdx_adapter.py

- [ ] tushare 批量日线优先 → factor_pro
- [ ] mootdx 当日快照 → daily
- [ ] 腾讯补充字段校验 → daily_basic
- [ ] baostock fallback（tushare 失败/部分缺失时）
- [ ] tushare 失败不得导致 collector missing

## Task 2：模式口径

- [ ] pre_market 用上一交易日 K 线计算指标
- [ ] intraday 不更新 factor_pro，不拼未收盘数据

## Task 3：缓存修正

- [ ] factor_pro cache key: `{date}_{candidate_hash}_{lookback}_{source}.json`
- [ ] 输出 `technical_cache_hit` / `technical_source` / `fallback_used`

## Task 4：腾讯字段校验

- [ ] 空值/`"--"`/异常字符串 → null，不填 0
- [ ] null 时标记 daily_basic degraded

## Task 5: 全量验证

- [ ] 全量测试 mock 通过
- [ ] E2E technical < 10s

---

## 测试清单

- [ ] test_tushare_batch_daily_success
- [ ] test_tushare_partial_missing_falls_back_to_baostock_for_missing_codes
- [ ] test_tushare_rate_limit_falls_back_to_baostock
- [ ] test_mootdx_snapshot_only_not_used_for_factor_pro
- [ ] test_tencent_quote_invalid_fields_become_null_not_zero
- [ ] test_technical_cache_key_uses_candidate_hash
- [ ] test_factor_pro_matches_old_baostock_algorithm_on_fixture
- [ ] test_pre_market_uses_prev_trade_date_for_indicators
- [ ] test_intraday_does_not_pollute_daily_indicators
- [ ] test_technical_collector_under_10s_with_mocked_sources
