# Hot Stock Agent V3.17 同花顺 SkillHub 适配层设计

## 背景

dc_hot、dc_concept、limit_list_d_all、daily 四个数据源长期缺失，导致 global_data_quality=low，且慢速旧 collector 仍作为首选源阻塞早盘。同花顺 SkillHub（IWENCAI API）已封装 13 个技能，可作为更可靠的二选源。

## 目标

1. 7 个 SkillHub 业务 adapter + 1 个基础客户端 + 1 个 effective_quality，全覆盖当前长期缺失的数据源
2. 本地缓存优先，盘中行情短 TTL，非行情数据当日缓存
3. 引入基于 capability 的有效质量判定
4. 不改评分权重、不改排名逻辑、不改候选池来源

## 非目标

- 不改变评分权重
- 不改变原始排名
- 不改变候选池来源
- 不移除旧 collector（保留为 fallback）
- 不新增自动下单

---

## 一、安全设计

### 1.1 Key 管理
- `IWENCAI_API_KEY` 只从 `settings` 读取（`.env`）
- 基础客户端 `ths_skillhub.py` 统一管理，所有 adapter 通过它访问
- 检测 key 缺失时 adapter 返回 `degraded`，不崩溃
- 不将 key 写入日志、异常消息、报告文件、snapshot 文件

### 1.2 URL 配置
- `settings.py` 同时支持 `IWENCAI_BASE_URL` 和 `IWENCAI_BASE`
- 优先级：`IWENCAI_BASE_URL` > `IWENCAI_BASE`

---

## 二、新增文件（共 9 个）

```
hot_stock_agent/adapters/
├── __init__.py
├── ths_skillhub.py           ← 1. 基础客户端（key/安全/通用请求）
├── ths_market_adapter.py     ← 2. 实时行情替代 daily（OHLCV/换手/量比/成交额）
├── ths_sector_adapter.py     ← 3. 板块排名替代 dc_concept
├── ths_astock_adapter.py     ← 4. 涨停/连板/强势替代 dc_hot + limit_list_d_all
├── ths_news_adapter.py       ← 5. 新闻催化
├── ths_event_adapter.py      ← 6. 风险事件（业绩/解禁/质押/调研/监管）
├── ths_announcement_adapter.py ← 7. 公告搜索（回购/重组/监管）
├── ths_report_adapter.py     ← 8. 研报搜索（兜底 institutional）
└── effective_quality.py      ← 9. 有效质量判定
```

测试文件：
```
tests/test_v317_ths_skillhub_adapter.py
```

### 2.1 基础客户端 `ths_skillhub.py`

```python
class ThsSkillHubClient:
    def __init__(self):
        self.key = settings.IWENCAI_API_KEY
        self.base = settings.IWENCAI_BASE_URL or settings.IWENCAI_BASE

    def _check_key(self) -> bool: ...
    def query(self, skill_id: str, query: str, limit: int) -> dict: ...
```

### 2.2 `ths_market_adapter.py`

| 功能 | Skill ID | 替代源 | 覆盖范围 |
|------|----------|--------|----------|
| 实时 OHLCV/换手/量比/成交额 | hithink-market-query | daily | 实时快照 |

约束：只替代实时行情，不伪装历史 daily 序列。技术指标依赖多日历史（MACD/均线等）的，仍由 factor_pro 支撑。

### 2.3 `ths_sector_adapter.py`

| 功能 | Skill ID | 替代源 |
|------|----------|--------|
| 概念板块排名/涨幅/资金 | hithink-sector-selector | dc_concept |

### 2.4 `ths_astock_adapter.py`

| 功能 | Skill ID | 替代源 |
|------|----------|--------|
| 涨停筛选 | hithink-astock-selector | limit_list_d_all |
| 连板/炸板 | hithink-astock-selector | limit_list_d_all |
| 强势股/热榜 | hithink-astock-selector | dc_hot |

### 2.5-2.8 其余 adapter

| Adapter | Skill ID | 替代/增强 |
|---------|----------|----------|
| ths_news | news-search | 新闻催化 |
| ths_event | hithink-event-query | 业绩/解禁/质押/监管 |
| ths_announcement | announcement-search | 公告风险/回购/重组 |
| ths_report | report-search | institutional 维度兜底 |

---

## 三、数据源优先级

```
1. 本地缓存 (data/snapshots/ths_*/)
2. 同花顺 SkillHub API
3. 旧 collector (tushare/akshare/东财等)
```

不再让长期缺失的旧源阻塞早盘。

---

## 四、缓存 TTL

| 数据类型 | 盘中 TTL | 盘后 TTL |
|---------|---------|---------|
| 行情快照 (ths_market) | 30-120 秒 | 当日 |
| 板块排名 (ths_sector) | 3-5 分钟 | 当日 |
| 涨停/连板/炸板/强势/热榜 (ths_astock) | 30-120 秒（1-3 分钟也可接受） | 当日（仅在盘后涨停池最终确认后） |
| 新闻 (ths_news) | 不缓存 | 不缓存 |
| 事件 (ths_event) | 当日 | 当日 |
| 公告 (ths_announcement) | 当日 | 当日 |
| 研报 (ths_report) | 当日 | 当日 |

---

## 五、有效质量判定 `effective_quality.py`

### 5.1 核心概念

不按 raw missing 或 fallback coverage 的简单映射判定。改为**基于 required_capabilities 是否满足**的多层判定：

```python
REQUIRED_CAPABILITIES = {
    "ohlcv_snapshot": {
        "primary": "daily",
        "fallback": "ths_market",
        "coverage": "full",  # full: 实时快照 = 满足
    },
    "turnover_volume": {
        "primary": "daily",
        "fallback": "ths_market",
        "coverage": "full",
    },
    "sector_ranking": {
        "primary": "dc_concept",
        "fallback": "ths_sector",
        "coverage": "full",
    },
    "limit_up_detection": {
        "primary": "limit_list_d_all",
        "fallback": "ths_astock",
        "coverage": "full",
    },
    "hot_ranking": {
        "primary": "dc_hot",
        "fallback": "ths_astock",
        "coverage": "full",
    },
    "northbound_detail": {
        "primary": "hsgt_top10",
        "fallback": None,
        "coverage": "none",
    },
    "historical_daily_series": {
        "primary": "daily",
        "fallback": None,
        "coverage": "none",  # ths_market 不提供历史序列
    },
    "research_report": {
        "primary": "report_rc",
        "fallback": "ths_report",
        "coverage": "full",
    },
}
```

### 5.2 输出结构

```python
{
    "raw_missing_components": [...],
    "fallback_attempted": [...],       # 尝试过 fallback 的能力
    "fallback_available": [...],       # fallback 可用的能力
    "fallback_failed": [...],          # fallback 也失败的能力
    "fallback_coverage": "full" | "partial" | "none",
    "core_missing_after_fallback": [...],      # fallback 后仍缺失的核心能力
    "non_core_missing_after_fallback": [...],  # fallback 后仍缺失的非核心能力
    "status": "high" | "degraded" | "low",
    "affects": [...],
}
```

### 5.3 status 判定

- **high**: core_missing_after_fallback 为空，且 `historical_daily_series` 的 fallback 标注 `coverage=none`（允许实时替代历史，不影响执行）
- **degraded**: fallback 覆盖了关键能力（ohlcv_snapshot/turnover_volume/sector_ranking/limit_up_detection/hot_ranking），但仍有非核心能力缺失（如 northbound_detail、research_report 等）
- **low**: core_missing_after_fallback 包含 ohlcv_snapshot、turnover_volume、sector_ranking 或 limit_up_detection 中的任一能力（表明连实时快照都不可用，完全不可执行）

---

## 六、替代规则

| raw missing | fallback adapter | capability | coverage |
|-------------|-----------------|-----------|----------|
| dc_hot | ths_astock_adapter | hot_ranking | full |
| dc_concept | ths_sector_adapter | sector_ranking | full |
| limit_list_d_all | ths_astock_adapter | limit_up_detection | full |
| daily | ths_market_adapter | ohlcv_snapshot / turnover_volume | full |
| hsgt_top10 | 无 | northbound_detail | none（报告标注） |
| report_rc（缺失） | ths_report_adapter | research_report | full |
| 历史 daily 序列 | 无 | historical_daily_series | none |

---

## 七、保留黑名单

转融券标的, 融资融券, 融资标的股, 融券标的股, 沪股通, 深股通, 标普道琼斯A股, MSCI概念, 机构重仓, 商誉减值

---

## 八、边界

- 不改评分权重
- 不改排名逻辑
- 不改候选池来源
- 不新增自动下单

---

## 九、测试

新增 `tests/test_v317_ths_skillhub_adapter.py`（所有测试必须 mock SkillHub client）：

1. test_key_missing_returns_degraded_not_crash
2. test_key_not_in_logs_exceptions_reports_snapshots
3. test_cache_hit_skips_api_call
4. test_ths_market_intraday_cache_ttl_expires
5. test_ths_astock_intraday_cache_ttl_expires
6. test_ths_market_returns_ohlcv_not_full_history
7. test_ths_sector_replaces_dc_concept_missing
8. test_ths_astock_replaces_dc_hot_and_limit_missing
9. test_hsgt_top10_missing_is_partial_not_low
10. test_effective_quality_required_capabilities
11. test_fallback_coverage_full_partial_none
12. test_blacklisted_tags_not_enter_themes
13. test_prediction_md_shows_fallback_sources
