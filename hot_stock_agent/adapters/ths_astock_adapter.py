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

        # Use proven iwencai_client query format (same as supervisor's get_limit_up_candidates)
        from hot_stock_agent.utils.iwencai_client import get_limit_up_candidates
        df = get_limit_up_candidates(trade_date)
        if df is not None and not df.empty:
            result = []
            for _, row in df.iterrows():
                result.append({
                    "ts_code": str(row.get("ts_code", "")),
                    "name": str(row.get("name", "")),
                    "limit_times": int(row.get("limit_times", 1)) if "limit_times" in row else 1,
                    "pct_change": float(row.get("pct_change", 0)) if "pct_change" in row else None,
                })
            self._limit_cache = result
            self._limit_cache_ts = time.monotonic()
            print(f"[ths_astock] limit_up via iwencai: {len(result)} stocks")
            return result

        # Fallback: try direct API query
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

        # Use proven ths_client (zero-auth, already works)
        from hot_stock_agent.utils.ths_client import get_hot_stocks
        df = get_hot_stocks()
        if df is not None and not df.empty:
            result = []
            for _, row in df.iterrows():
                result.append({
                    "ts_code": str(row.get("ts_code", "")),
                    "name": str(row.get("name", "")),
                    "pct_change": float(row.get("pct_change", 0)) if "pct_change" in row else None,
                    "turnover_rate": float(row.get("turnover_rate", 0)) if "turnover_rate" in row else None,
                    "volume_ratio": float(row.get("volume_ratio", 0)) if "volume_ratio" in row else None,
                })
            self._hot_cache = result
            self._hot_cache_ts = time.monotonic()
            print(f"[ths_astock] hot_stocks via ths_client: {len(result)} stocks")
            return result[:n]

        # Fallback: direct API query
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
