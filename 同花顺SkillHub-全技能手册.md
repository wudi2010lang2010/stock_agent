# 同花顺 SkillHub 全技能手册

**来源**: iwencai.com/skillhub
**API Key**: 已配置在 `.env`
**每日限额**: 每个技能 100 次/天
**接入方式**: `https://openapi.iwencai.com/v1/query2data` (Python 已封装在 `utils/iwencai_client.py`)

---

## 安装

```bash
# 1. 安装 CLI
curl -fsSL https://www.iwencai.com/skillhub/static/0.0.4/download_and_install.sh | bash -s

# 2. 安装技能 (示例)
iwencai-skillhub-cli install announcement-search

# 3. 配置环境变量
export IWENCAI_API_KEY="sk-proj-..."
export IWENCAI_BASE_URL="https://openapi.iwencai.com"
```

---

## 技能清单 (16 个官方技能)

### 一、搜索类 (3 个)

| 技能 | ID | 说明 | 适用场景 |
|------|----|------|---------|
| **新闻搜索** | `news-search` | 财经资讯搜索，覆盖官媒、主流财经媒体、垂直行业网站、上市公司官网 | 了解最新事件、政策动态 |
| **公告搜索** | `announcement-search` | A股/港股/基金/ETF 公告查询，含定期财报、分红派息、回购增持、资产重组 | 查询公司公告 |
| **研报搜索** | `report-search` | 主流投研机构研究报告，含分析逻辑、投资评级、目标价 | 深度投研分析 |

### 二、市场数据类 (4 个)

| 技能 | ID | 说明 | 适用场景 |
|------|----|------|---------|
| **指数数据** | `hithink-zhishu-query` | 上证指数、沪深300、创业板指、恒生指数、纳斯达克等，支持涨跌幅/成交量/点位 | 大盘行情 |
| **行情数据** | `hithink-market-query` | 实时价格、涨跌幅、成交量、主力资金流向、大小单、技术指标 | 个股实时数据 |
| **问财选A股** | `hithink-astock-selector` | 自然语言 A 股筛选，支持行情/技术形态/财务/行业概念组合筛选 | 选股 |
| **问财选板块** | `hithink-sector-selector` | 行业估值、资金流向、涨跌幅、板块类型组合筛选 | 板块筛选 |

### 三、基本面类 (3 个)

| 技能 | ID | 说明 | 适用场景 |
|------|----|------|---------|
| **财务数据** | `hithink-finance-query` | 营业收入、净利润、ROE、负债率、现金流、毛利率、净利率 | 财务分析 |
| **公司经营** | `hithink-business-query` | 主营业务构成、主要客户、供应商、参控股公司、股权投资、重大合同 | 产业链调研 |
| **基本资料** | `hithink-basicinfo-query` | 股票/基金/期货/期权/转债的基础信息、费率、上市日期 | 基础查询 |

### 四、专题数据类 (3 个)

| 技能 | ID | 说明 | 适用场景 |
|------|----|------|---------|
| **股东股本** | `hithink-management-query` | 股本结构、股东户数、前十大股东/流通股东、实控人、股权质押 | 股权分析 |
| **事件数据** | `hithink-event-query` | 业绩预告、增发、质押、解禁、机构调研、监管函 | 事件驱动 |
| **宏观数据** | `hithink-macro-query` | GDP、CPI、PPI、利率、汇率、社融、M2、PMI、工业增加值 | 宏观研判 |

---

## Claude Code 对话式调用

在对话中直接要求调用技能，格式：

```
用 hithink-astock-selector 查询：市盈率<20，ROE>15%，非ST
用 hithink-finance-query 查询：贵州茅台 近三年净利润
用 hithink-macro-query 查询：2025年M2增速
```

**映射到 Python**：

```python
from hot_stock_agent.utils.iwencai_client import query_sectors

# 板块查询
sectors = query_sectors("概念板块 按涨幅排序", limit=10)
for s in sectors:
    print(f"{s['name']}: {s['pct_change']:+.2f}%")
```

---

## 与当前系统已集成的关系

| SkillHub 技能 | 系统中已有的替代方案 | 是否集成 |
|-------------|-------------------|:--:|
| 问财选A股 | pywencai (免费爬虫) | ✅ |
| 问财选板块 | iwencai_client.py | ✅ (今天) |
| 研报搜索 | 东财 reportapi | ✅ |
| 指数/行情数据 | 腾讯财经 + baostock | ✅ |
| 公司经营 | tushare fina_mainbz | ❌ |
| 财务数据 | tushare income/blancesheet | ❌ |
| 宏观数据 | — | ❌ |
| 新闻/公告/事件 | — | ❌ |

---

## 免费额度

- 每个官方技能每天 100 次
- 当前 pipeline 每天消耗 ~3 次 (market_context: 板块Top3 + 板块Bottom3 + 研报搜索)
- 盘中查询额外消耗 0-5 次/天
- **总计 ~5-8 次/天，远低于 100 次限额**
