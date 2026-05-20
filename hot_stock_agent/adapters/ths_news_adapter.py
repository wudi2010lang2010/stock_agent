"""ThsNewsAdapter — news search via news-search. No cache (real-time)."""
from __future__ import annotations

from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient


class ThsNewsAdapter:
    def __init__(self):
        self.client = ThsSkillHubClient()

    def search_news(self, query_text: str, limit: int = 10) -> list[dict]:
        if not self.client._check_key():
            return {"status": "degraded", "reason": "IWENCAI_API_KEY not configured"}
        resp = self.client.query("news-search", query_text, limit)
        if resp.get("status") == "degraded":
            return resp
        return resp.get("rows", [])
