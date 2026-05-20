# Hot Stock Agent V3.17 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:test-driven-development. All unit tests must mock SkillHub client.

**Goal:** 7 个 SkillHub 业务 adapter + 1 个基础客户端 + 1 个 effective_quality，用同花顺 SkillHub 作为主要数据源（本地缓存→SkillHub→旧collector），引入基于 capability 的有效质量判定和多层缓存策略。

**Architecture:** 不改候选池、不改评分、不改排名。新增 adapters/ 目录，修改数据采集和质量管理。

**Tech Stack:** Python, iwencai API, local JSON cache, pytest with mock.

---

## 文件范围

### 新增（10 个）

| # | 文件 | 类型 |
|---|------|------|
| 1 | `adapters/__init__.py` | 模块入口 |
| 2 | `adapters/ths_skillhub.py` | 基础客户端（key 管理、安全门控、通用请求） |
| 3 | `adapters/ths_market_adapter.py` | 实时行情替代 daily |
| 4 | `adapters/ths_sector_adapter.py` | 板块排名替代 dc_concept |
| 5 | `adapters/ths_astock_adapter.py` | 涨停/连板/强势替代 dc_hot + limit_list |
| 6 | `adapters/ths_news_adapter.py` | 新闻催化 |
| 7 | `adapters/ths_event_adapter.py` | 风险事件 |
| 8 | `adapters/ths_announcement_adapter.py` | 公告搜索 |
| 9 | `adapters/ths_report_adapter.py` | 研报搜索（兜底 institutional） |
| 10 | `adapters/effective_quality.py` | 有效质量判定 |
| 11 | `tests/test_v317_ths_skillhub_adapter.py` | 全 mock 测试 |

### 修改（8 个）

| # | 文件 | 修改内容 |
|---|------|----------|
| 1 | `config/settings.py` | IWENCAI_BASE_URL 兼容 + 缓存路径配置 |
| 2 | `agents/collectors/technical.py` | 接入 ths_market（daily 缺失时） |
| 3 | `agents/collectors/popularity.py` | 接入 ths_astock（dc_hot 缺失时） |
| 4 | `agents/collectors/concept.py` | 接入 ths_sector（dc_concept 缺失时） |
| 5 | `agents/collectors/market_context.py` | 接入 ths_astock（limit_list 缺失时） |
| 6 | `reports/quality_report.py` | 使用 effective_quality 替换旧判定 |
| 7 | `reports/generator.py` | 使用 effective_quality |
| 8 | `context/overnight_context.py` | 加商誉减值黑名单过滤 |

### 不改
评分权重、排名逻辑、候选池来源、自动下单相关

---

## Task 1：基础客户端 `ths_skillhub.py`

- [ ] **Step 1: 写测试（mock）** — key 缺失返回 degraded；key 不在异常/log/snapshot 中出现
- [ ] **Step 2: 实现 client** — `_check_key()`, `query(skill_id, query, limit)`
- [ ] **Step 3: settings 兼容** — IWENCAI_BASE_URL 优先，IWENCAI_BASE 兜底

## Task 2：`ths_market_adapter.py`

- [ ] **Step 1: 写测试（mock）** — 返回 OHLCV 快照（非完整历史）、盘中缓存 TTL 过期重新调
- [ ] **Step 2: 实现** — `fetch_market_batch(codes)`，缓存 30-120s
- [ ] **Step 3: 接入 technical collector** — daily 缺失时用 ths_market 实时快照

## Task 3：`ths_sector_adapter.py`

- [ ] **Step 1: 写测试（mock）** — 返回板块排名、盘中缓存 TTL 过期
- [ ] **Step 2: 实现** — `fetch_top_sectors(n)`，缓存 3-5min
- [ ] **Step 3: 接入 concept collector** — dc_concept 缺失时 fallback

## Task 4：`ths_astock_adapter.py`

- [ ] **Step 1: 写测试（mock）** — 返回涨停/连板/热榜、盘中缓存 TTL 30-120s
- [ ] **Step 2: 实现** — `fetch_limit_up(date)`, `fetch_hot_stocks(n)`，盘中短 TTL
- [ ] **Step 3: 接入 popularity collector** — dc_hot 缺失时 fallback
- [ ] **Step 4: 接入 market_context collector** — limit_list_d_all 缺失时 fallback

## Task 5：news + event + announcement + report adapter

- [ ] **Step 1: 写测试（mock）** — news 不缓存，其他当日缓存
- [ ] **Step 2: 实现** — 4 个 adapter
- [ ] **Step 3: 接入 overnight_context** — news fallback
- [ ] **Step 4: 接入 institutional collector** — report fallback

## Task 6：`effective_quality.py`

- [ ] **Step 1: 写测试** — 基于 capability 的 high/degraded/low 判定；core_missing_after_fallback 为空 → high
- [ ] **Step 2: 实现** — REQUIRED_CAPABILITIES + compute_effective_quality
- [ ] **Step 3: 接入 quality_report.py + generator.py**

## Task 7：黑名单 + 配置统一

- [ ] **Step 1: THEME_EXCLUDE_TAGS 加商誉减值**
- [ ] **Step 2: settings IWENCAI_BASE_URL/IWENCAI_BASE 双兼容**

## Task 8：全量验证

- [ ] 全量测试 mock 通过
- [ ] 生成 8 个报告文件
- [ ] 验证 effective_quality 提升 global_data_quality

---

## 成功标准

- 所有新测试 mock SkillHub client，不真实调 API
- dc_hot/dc_concept/limit_list_d_all/daily 缺失由 SkillHub fallback 覆盖
- hsgt_top10 缺失不影响 global_dq（标记 partial，capability northbound_detail coverage=none）
- global_data_quality 基于 capability 判定，不因单一 raw missing 判定 low
- 缓存命中时不调 API
- key 不进入日志/异常/报告/snapshot
- key 缺失时返回 degraded 不崩溃
