"""ThsAstockAdapter — limit-up/ladder/hot stocks via hithink-astock-selector. Cache TTL 30-120s intraday."""
from __future__ import annotations

import time
from datetime import datetime, time as dt_time
from zoneinfo import ZoneInfo

from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient

CST = ZoneInfo("Asia/Shanghai")
INTRADAY_CACHE_TTL = 60  # 60s intraday


def _is_intraday() -> bool:
    now = datetime.now(CST)
    t = now.time()
    return dt_time(9, 15) <= t <= dt_time(15, 0)


class ThsAstockAdapter:
    def __init__(self):
        self.client = ThsSkillHubClient()
        self._limit_cache: list[dict] = []
        self._limit_cache_ts: float = 0.0
        self._hot_cache: list[dict] = []
        self._hot_cache_ts: float = 0.0

    def _cache_stale(self, cache_ts: float) -> bool:
        if _is_intraday():
            return (time.monotonic() - cache_ts) >= INTRADAY_CACHE_TTL
        return False  # post-market: keep all day

    def fetch_limit_up(self, trade_date: str) -> list[dict]:
        if not self.client._check_key():
            return {"status": "degraded", "reason": "IWENCAI_API_KEY not configured"}

        if self._limit_cache and not self._cache_stale(self._limit_cache_ts):
            return self._limit_cache

        resp = self.client.query("hithink-astock-selector", f"{trade_date} 涨停股 非ST", 100)
        if resp.get("status") == "degraded":
            return resp

        rows = resp.get("rows", [])
        result = []
        for row in rows:
            result.append({
                "ts_code": row.get("ts_code", ""),
                "name": row.get("name", ""),
                "limit_times": row.get("limit_times", 1),
                "pct_change": row.get("pct_change"),
            })
        self._limit_cache = result
        self._limit_cache_ts = time.monotonic()
        return result

    def fetch_hot_stocks(self, n: int = 50) -> list[dict]:
        if not self.client._check_key():
            return {"status": "degraded", "reason": "IWENCAI_API_KEY not configured"}

        if self._hot_cache and not self._cache_stale(self._hot_cache_ts):
            return self._hot_cache[:n]

        resp = self.client.query("hithink-astock-selector", "放量强势股 非ST 按热度排序", n)
        if resp.get("status") == "degraded":
            return resp

        rows = resp.get("rows", [])
        result = []
        for row in rows:
            result.append({
                "ts_code": row.get("ts_code", ""),
                "name": row.get("name", ""),
                "pct_change": row.get("pct_change"),
                "turnover_rate": row.get("turnover_rate"),
                "volume_ratio": row.get("volume_ratio"),
            })
        self._hot_cache = result
        self._hot_cache_ts = time.monotonic()
        return result[:n]
