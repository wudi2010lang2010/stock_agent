
# 同花顺 SkillHub 技能包

同花顺 iwencai 官方 API，16 个结构化数据技能。自然语言输入，结构化 JSON 返回。

> 每个技能每天 100 次。pipeline 接入 `utils/iwencai_client.py`，日常消耗 ~5 次/天。

## When to Activate

- 用户要查 A 股财务（净利润/ROE/负债率/现金流）
- 用户要查宏观数据（M2/GDP/CPI/PMI）
- 用户要查股东/股本/质押/解禁
- 用户要查板块涨跌排名
- 用户要用条件选 A 股
- 用户要查公司主营业务、客户、供应商
- 用户要看研报/公告/新闻
- 关键词：财务、净利润、ROE、宏观、M2、股东、板块、选股、研报、公告

## Prerequisites

API Key 已配置在 `hot_stock_agent/.env`：

```bash
IWENCAI_API_KEY=sk-proj-00-...
IWENCAI_BASE_URL=https://openapi.iwencai.com
```

无需额外安装。用 `requests` 发 HTTP POST。

---

## 调用模板（16 个技能通用）

```python
import requests, secrets

r = requests.post(
    "https://openapi.iwencai.com/v1/query2data",
    json={"query": "你的问题", "page": "1", "limit": "10"},
    headers={
        "Authorization": f"Bearer {KEY}",
        "Content-Type": "application/json",
        "X-Claw-Skill-Id": "技能ID",          # 唯一变化
        "X-Claw-Skill-Version": "2.0.0",
        "X-Claw-Plugin-Id": "none",
        "X-Claw-Plugin-Version": "none",
        "X-Claw-Trace-Id": secrets.token_hex(32),
    },
    timeout=30,
)
data = r.json()  # {"datas": [{...}]}
```

---

## 技能目录

### 一、市场与搜索

| 技能 | Skill ID | 查询示例 |
|------|----------|---------|
| 新闻搜索 | `news-search` | "AI芯片 最新消息" |
| 公告搜索 | `announcement-search` | "茅台 分红公告" |
| 研报搜索 | `report-search` | "存储芯片 2026 深度研报" |
| 指数行情 | `hithink-zhishu-query` | "上证指数 涨跌幅" |
| 个股行情 | `hithink-market-query` | "600519 实时行情 资金流向" |
| 选A股 | `hithink-astock-selector` | "PE<20 ROE>15% 非ST" |
| 选板块 | `hithink-sector-selector` | "概念板块 按涨幅排序" |

### 二、基本面

| 技能 | Skill ID | 查询示例 |
|------|----------|---------|
| 财务数据 | `hithink-finance-query` | "天山铝业 近三年归母净利润" |
| 公司经营 | `hithink-business-query` | "茅台 主营业务构成" |
| 基本资料 | `hithink-basicinfo-query` | "茅台 上市日期 总股本" |

### 三、专题

| 技能 | Skill ID | 查询示例 |
|------|----------|---------|
| 股东股本 | `hithink-management-query` | "茅台 前十大股东 股权质押" |
| 事件数据 | `hithink-event-query` | "茅台 业绩预告 限售解禁" |
| 宏观数据 | `hithink-macro-query` | "中国M2 M1同比" |

---

## 已验证示例

### 财务数据
```python
headers["X-Claw-Skill-Id"] = "hithink-finance-query"
body = {"query": "天山铝业 近三年归母净利润"}
# 返回: 2025年48.18亿, 2024年44.55亿, 2023年22.05亿
```

### 宏观数据
```python
headers["X-Claw-Skill-Id"] = "hithink-macro-query"
body = {"query": "中国M2"}
# 返回: 353863653000000元 (2026年3月末)
```

### 板块排名
```python
headers["X-Claw-Skill-Id"] = "hithink-sector-selector"
body = {"query": "概念板块 按涨幅排序"}
# 返回: [{name, code, pct_change}, ...]
```

### 事件数据
```python
headers["X-Claw-Skill-Id"] = "hithink-event-query"
body = {"query": "601991 近期公告"}
# 返回: 10条公告记录
```

---

## FAQ

### Q: 每个技能每天能调多少次？
A: 每个 100 次/天。pipeline 只消耗 3-5 次/天。剩余额度充足。

### Q: 参数格式是什么？
A: 所有技能共用 `POST /v1/query2data`，body 为 `{"query", "page", "limit"}`，唯一变化是 Header `X-Claw-Skill-Id`。

### Q: 调研报告搜索呢？
A: `POST /v1/comprehensive/search`，body 多了 `"channels": ["report"]` 和 `"size"`。详见 `utils/iwencai_client.py:search_reports()`。

### Q: 返回字段是中文乱码怎么办？
A: Windows 终端 GBK 编码问题。Python 中 `sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')` 解决。实际 JSON 数据不受影响。
