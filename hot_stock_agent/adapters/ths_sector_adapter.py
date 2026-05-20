"""ThsSectorAdapter — sector ranking via hithink-sector-selector. Cache TTL 3-5min intraday."""
from __future__ import annotations

import time
from datetime import datetime, time as dt_time
from zoneinfo import ZoneInfo

from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient

CST = ZoneInfo("Asia/Shanghai")
INTRADAY_CACHE_TTL = 180  # 3 min


def _is_intraday() -> bool:
    now = datetime.now(CST)
    t = now.time()
    return dt_time(9, 15) <= t <= dt_time(15, 0)


class ThsSectorAdapter:
    def __init__(self):
        self.client = ThsSkillHubClient()
        self._cache: list[dict] = []
        self._cache_ts: float = 0.0

    def fetch_top_sectors(self, n: int = 10) -> list[dict]:
        if not self.client._check_key():
            return {"status": "degraded", "reason": "IWENCAI_API_KEY not configured"}

        if self._cache and _is_intraday() and (time.monotonic() - self._cache_ts) < INTRADAY_CACHE_TTL:
            return self._cache[:n]
        if self._cache and not _is_intraday():
            return self._cache[:n]

        resp = self.client.query("hithink-sector-selector", "概念板块 按涨幅排序", n)
        if resp.get("status") == "degraded":
            return resp

        rows = resp.get("rows", [])
        result = []
        for row in rows:
            result.append({
                "name": row.get("name", ""),
                "code": row.get("code", ""),
                "pct_change": row.get("pct_change"),
                "leading_stock": row.get("leading_stock"),
            })
        self._cache = result
        self._cache_ts = time.monotonic()
        return result
