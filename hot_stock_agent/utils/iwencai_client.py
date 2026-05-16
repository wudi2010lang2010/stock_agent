"""iwencai (同花顺问财) 官方 API — 实时板块排名、语义搜索。

免费版每天 100 次。仅用于 market_context (1-2次/天) + 盘中查询。
"""
import os
import secrets
from pathlib import Path
import requests
import pandas as pd
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
BASE = os.environ.get("IWENCAI_BASE_URL", "https://openapi.iwencai.com")
KEY = os.environ.get("IWENCAI_API_KEY", "")


def _headers(skill_id: str = "report-search"):
    return {
        "Authorization": f"Bearer {KEY}",
        "Content-Type": "application/json",
        "X-Claw-Call-Type": "normal",
        "X-Claw-Skill-Id": skill_id,
        "X-Claw-Skill-Version": "2.0.0",
        "X-Claw-Plugin-Id": "none",
        "X-Claw-Plugin-Version": "none",
        "X-Claw-Trace-Id": secrets.token_hex(32),
    }


def query_sectors(query: str = "概念板块 按涨幅排序", limit: int = 10) -> list[dict]:
    """查询板块排名。返回 [{name, code, pct_change}, ...]"""
    if not KEY:
        print("[iwencai] API key not configured")
        return []

    try:
        r = requests.post(
            f"{BASE}/v1/query2data",
            json={"query": query, "page": "1", "limit": str(limit)},
            headers=_headers(),
            timeout=15,
        )
        if r.status_code != 200:
            print(f"[iwencai] HTTP {r.status_code}")
            return []

        d = r.json()
        if d.get("status_code", 0) != 0:
            print(f"[iwencai] error: {d.get('status_msg', '')}")
            return []

        datas = d.get("datas", [])
        results = []
        for item in datas:
            keys = list(item.keys())
            if len(keys) >= 5:
                results.append({
                    "name": item[keys[1]],
                    "code": item[keys[0]],
                    "pct_change": item[keys[4]],
                })
        return results[:limit]

    except Exception as e:
        print(f"[iwencai] failed: {str(e)[:80]}")
        return []


def get_top_sectors(top_n: int = 5) -> list[dict]:
    """Top N 领涨板块"""
    return query_sectors("概念板块 按涨幅排序", top_n)


def get_bottom_sectors(bottom_n: int = 5) -> list[dict]:
    """Bottom N 领跌板块"""
    return query_sectors("概念板块 按跌幅排序", bottom_n)


def get_limit_up_candidates(trade_date: str) -> pd.DataFrame:
    """Fetch non-ST limit-up candidates for a trade date via SkillHub."""
    if not KEY:
        print("[iwencai] API key not configured")
        return None

    query = f"{trade_date}涨停，非ST，按连板数降序"
    try:
        r = requests.post(
            f"{BASE}/v1/query2data",
            json={"query": query, "page": "1", "limit": "100"},
            headers=_headers(),
            timeout=20,
        )
        if r.status_code != 200:
            print(f"[iwencai] limit_up HTTP {r.status_code}")
            return None

        d = r.json()
        if d.get("status_code", 0) != 0:
            print(f"[iwencai] limit_up error: {d.get('status_msg', '')}")
            return None

        parsed = []
        for row in d.get("datas") or []:
            code = row.get("股票代码")
            if not code:
                continue
            limit_times = 1
            for key, value in row.items():
                if "连续涨停天数" in key:
                    try:
                        limit_times = int(float(value))
                    except (TypeError, ValueError):
                        limit_times = 1
                    break
            parsed.append({
                "ts_code": str(code),
                "name": row.get("股票简称", ""),
                "limit": "U",
                "limit_times": limit_times,
            })

        if not parsed:
            return None
        df = pd.DataFrame(parsed)
        print(f"[iwencai] limit_up: {len(df)} rows")
        return df

    except Exception as e:
        print(f"[iwencai] limit_up failed: {str(e)[:80]}")
        return None


def search_reports(query: str, size: int = 5) -> list[dict]:
    """语义搜索研报"""
    if not KEY:
        return []

    try:
        r = requests.post(
            f"{BASE}/v1/comprehensive/search",
            json={"query": query, "channels": ["report"], "size": size, "app_id": "AIME_SKILL"},
            headers=_headers("report-search"),
            timeout=30,
        )
        if r.status_code == 200:
            return r.json().get("data", [])
        return []
    except Exception:
        return []


def search_news(query: str, size: int = 5) -> list[dict]:
    """Search market news through SkillHub news-search."""
    if not KEY:
        return []

    try:
        r = requests.post(
            f"{BASE}/v1/comprehensive/search",
            json={"query": query, "channels": ["news"], "size": size, "app_id": "AIME_SKILL"},
            headers=_headers("news-search"),
            timeout=30,
        )
        if r.status_code != 200:
            print(f"[iwencai] news HTTP {r.status_code}")
            return []

        payload = r.json()
        raw_items = payload.get("data", [])
        items = []
        for item in raw_items:
            title = item.get("title") or item.get("name") or ""
            if not title:
                continue
            items.append({
                "title": title,
                "summary": item.get("summary") or item.get("content") or item.get("abstract") or "",
                "source": item.get("source") or item.get("media") or "i问财新闻搜索",
                "publish_time": item.get("publish_time") or item.get("publish_date") or item.get("time") or "",
                "url": item.get("url") or item.get("link") or "",
                "query": query,
            })
        return items
    except Exception as e:
        print(f"[iwencai] news failed: {str(e)[:80]}")
        return []
