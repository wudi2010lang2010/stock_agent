"""ThsMarketAdapter — real-time OHLCV via tencent_client (primary) + SkillHub (fallback). Cache TTL 30-120s intraday."""
from __future__ import annotations

import time
from datetime import datetime, time as dt_time
from zoneinfo import ZoneInfo

from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient

CST = ZoneInfo("Asia/Shanghai")
INTRADAY_CACHE_TTL = 60


def _is_intraday() -> bool:
    now = datetime.now(CST)
    t = now.time()
    return dt_time(9, 15) <= t <= dt_time(15, 0)


class ThsMarketAdapter:
    def __init__(self):
        self._cache: dict[str, dict] = {}
        self._cache_ts: float = 0.0

    def _cache_valid(self) -> bool:
        if not self._cache:
            return False
        if _is_intraday():
            return (time.monotonic() - self._cache_ts) < INTRADAY_CACHE_TTL
        return True

    def fetch_market_batch(self, codes: list[str]) -> dict:
        if self._cache_valid():
            cached_codes = set(self._cache.keys())
            if cached_codes.issuperset(codes):
                return {c: self._cache[c] for c in codes}

        # Primary: proven tencent_client (zero-auth, fast, already working)
        try:
            from hot_stock_agent.utils.tencent_client import get_quotes
            df = get_quotes(codes)
            if df is not None and not df.empty:
                result = {}
                for _, row in df.iterrows():
                    code = str(row.get("ts_code", ""))
                    if code:
                        result[code] = {
                            "open": _f(row.get("open")), "high": _f(row.get("high")),
                            "low": _f(row.get("low")), "close": _f(row.get("close")),
                            "turnover_rate": _f(row.get("turnover_rate")),
                            "volume_ratio": _f(row.get("volume_ratio")),
                            "pct_change": _f(row.get("pct_change")),
                        }
                if result:
                    self._cache = result
                    self._cache_ts = time.monotonic()
                    print(f"[ths_market] tencent: {len(result)} stocks")
                    return result
        except Exception as e:
            print(f"[ths_market] tencent failed: {e}")

        # Fallback: SkillHub API
        try:
            client = ThsSkillHubClient()
            if client._check_key():
                code_str = ",".join(codes[:20])
                resp = client.query("hithink-market-query", f"{code_str} 实时行情", len(codes))
                if resp.get("status") != "degraded":
                    rows = resp.get("rows", [])
                    result = {}
                    for row in rows:
                        code = row.get("ts_code", "") or row.get("code", "")
                        if code:
                            result[code] = {
                                "open": row.get("open"), "high": row.get("high"),
                                "low": row.get("low"), "close": row.get("close"),
                                "turnover_rate": row.get("turnover_rate"),
                                "volume_ratio": row.get("volume_ratio"),
                                "pct_change": row.get("pct_change"),
                            }
                    if result:
                        self._cache = result
                        self._cache_ts = time.monotonic()
                        return result
        except Exception as e:
            print(f"[ths_market] SkillHub fallback failed: {e}")

        return {"status": "degraded", "reason": "all market sources unavailable"}


def _f(v) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None
