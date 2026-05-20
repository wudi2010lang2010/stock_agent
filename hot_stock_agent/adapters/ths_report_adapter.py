"""ThsReportAdapter — research report search via report-search. Cache TTL: same day."""
from __future__ import annotations

from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient


class ThsReportAdapter:
    def __init__(self):
        self.client = ThsSkillHubClient()
        self._cache: dict = {}

    def search_reports(self, query_text: str, limit: int = 20) -> list[dict]:
        if not self.client._check_key():
            return {"status": "degraded", "reason": "IWENCAI_API_KEY not configured"}
        cache_key = f"{query_text}_{limit}"
        if cache_key in self._cache:
            return self._cache[cache_key]
        resp = self.client.query("report-search", query_text, limit)
        if resp.get("status") == "degraded":
            return resp
        rows = resp.get("rows", [])
        self._cache[cache_key] = rows
        return rows
