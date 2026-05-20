"""ThsAnnouncementAdapter — announcement search via announcement-search. Cache TTL: same day."""
from __future__ import annotations

from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient


class ThsAnnouncementAdapter:
    def __init__(self):
        self.client = ThsSkillHubClient()
        self._cache: dict = {}

    def search_announcements(self, code: str, limit: int = 10) -> list[dict]:
        if not self.client._check_key():
            return {"status": "degraded", "reason": "IWENCAI_API_KEY not configured"}
        cache_key = f"{code}_{limit}"
        if cache_key in self._cache:
            return self._cache[cache_key]
        resp = self.client.query("announcement-search", f"{code} 公告 回购 重组 业绩 监管", limit)
        if resp.get("status") == "degraded":
            return resp
        rows = resp.get("rows", [])
        self._cache[cache_key] = rows
        return rows
