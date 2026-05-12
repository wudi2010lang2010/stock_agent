"""iwencai (同花顺问财) 官方 API — 实时板块排名、语义搜索。

免费版每天 100 次。仅用于 market_context (1-2次/天) + 盘中查询。
"""
import os
import secrets
from pathlib import Path
import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
BASE = os.environ.get("IWENCAI_BASE_URL", "https://openapi.iwencai.com")
KEY = os.environ.get("IWENCAI_API_KEY", "")


def _headers():
    return {
        "Authorization": f"Bearer {KEY}",
        "Content-Type": "application/json",
        "X-Claw-Call-Type": "normal",
        "X-Claw-Skill-Id": "report-search",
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
        return results

    except Exception as e:
        print(f"[iwencai] failed: {str(e)[:80]}")
        return []


def get_top_sectors(top_n: int = 5) -> list[dict]:
    """Top N 领涨板块"""
    return query_sectors("概念板块 按涨幅排序", top_n)


def get_bottom_sectors(bottom_n: int = 5) -> list[dict]:
    """Bottom N 领跌板块"""
    return query_sectors("概念板块 按跌幅排序", bottom_n)


def search_reports(query: str, size: int = 5) -> list[dict]:
    """语义搜索研报"""
    if not KEY:
        return []

    try:
        r = requests.post(
            f"{BASE}/v1/comprehensive/search",
            json={"query": query, "channels": ["report"], "size": size, "app_id": "AIME_SKILL"},
            headers=_headers(),
            timeout=30,
        )
        if r.status_code == 200:
            return r.json().get("data", [])
        return []
    except Exception:
        return []
