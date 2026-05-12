# iwencai SkillHub 技能调用指南

## 环境变量 (已配置在 hot_stock_agent/.env)
- IWENCAI_API_KEY=sk-proj-00-...
- IWENCAI_BASE_URL=https://openapi.iwencai.com

## 调用方式
所有 16 个技能共享同一个 API 端点，只差一个 X-Claw-Skill-Id Header:

```
POST https://openapi.iwencai.com/v1/query2data
Headers:
  Authorization: Bearer {KEY}
  X-Claw-Skill-Id: {技能ID}
  X-Claw-Skill-Version: 2.0.0
Body:
  {"query": "自然语言问题", "page": "1", "limit": "10"}
```

## 技能 ID 速查

| 用途 | Skill ID | 示例 query |
|------|----------|-----------|
| 选板块 | hithink-sector-selector | "概念板块 按涨幅排序" |
| 财务数据 | hithink-finance-query | "贵州茅台 近三年净利润" |
| 行情数据 | hithink-market-query | "600519 实时行情" |
| 选A股 | hithink-astock-selector | "PE<20 ROE>15% 非ST" |
| 宏观数据 | hithink-macro-query | "中国M2" |
| 指数 | hithink-zhishu-query | "上证指数 涨跌幅" |
| 基本资料 | hithink-basicinfo-query | "茅台 基本信息" |
| 股东股本 | hithink-management-query | "茅台 前十大股东" |
| 公司经营 | hithink-business-query | "茅台 主营业务构成" |
| 事件数据 | hithink-event-query | "601991 近期公告" |
| 研报搜索 | report-search | "存储芯片 2026" |
| 新闻搜索 | news-search | "AI芯片 最新消息" |
| 公告搜索 | announcement-search | "茅台 分红公告" |

## Python 封装
已集成在 utils/iwencai_client.py：
- query_sectors(query, limit) → [{name, code, pct_change}]
- get_top_sectors(n) → Top N 领涨板块
- search_reports(query, size) → [{title, publish_date, ...}]

## 限额
每个技能 100 次/天。pipeline 每天消耗 ~3-5 次。
