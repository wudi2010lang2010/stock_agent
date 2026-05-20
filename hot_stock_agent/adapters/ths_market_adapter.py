"""ThsMarketAdapter — real-time OHLCV snapshot via hithink-market-query. Cache TTL 30-120s intraday."""
from __future__ import annotations

import time
from datetime import datetime, time as dt_time
from zoneinfo import ZoneInfo

from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient

CST = ZoneInfo("Asia/Shanghai")
INTRADAY_CACHE_TTL = 60  # seconds


def _is_intraday() -> bool:
    now = datetime.now(CST)
    t = now.time()
    return dt_time(9, 15) <= t <= dt_time(15, 0)


class ThsMarketAdapter:
    def __init__(self):
        self.client = ThsSkillHubClient()
        self._cache: dict[str, dict] = {}
        self._cache_ts: float = 0.0

    def _cache_valid(self) -> bool:
        if not self._cache:
            return False
        if _is_intraday():
            return (time.monotonic() - self._cache_ts) < INTRADAY_CACHE_TTL
        return True  # post-market: cache for the day

    def fetch_market_batch(self, codes: list[str]) -> dict:
        if not self.client._check_key():
            return {"status": "degraded", "reason": "IWENCAI_API_KEY not configured"}

        if self._cache_valid():
            cached_codes = set(self._cache.keys())
            if cached_codes.issuperset(codes):
                return {c: self._cache[c] for c in codes}

        code_str = ",".join(codes[:20])
        query_text = f"{code_str} 实时行情 开盘价 最高价 最低价 最新价 成交量 成交额 换手率 量比 涨跌幅"
        resp = self.client.query("hithink-market-query", query_text, len(codes))
        if resp.get("status") == "degraded":
            return resp

        rows = resp.get("rows", [])
        result = {}
        for row in rows:
            code = row.get("ts_code", "") or row.get("code", "")
            if code:
                result[code] = {
                    "open": row.get("open"), "high": row.get("high"),
                    "low": row.get("low"), "close": row.get("close"),
                    "vol": row.get("vol"), "amount": row.get("amount"),
                    "turnover_rate": row.get("turnover_rate"), "volume_ratio": row.get("volume_ratio"),
                    "pct_change": row.get("pct_change"),
                }

        self._cache = result
        self._cache_ts = time.monotonic()
        return result
