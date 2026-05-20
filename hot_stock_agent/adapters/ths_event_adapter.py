"""ThsEventAdapter — event/risk query via hithink-event-query. Cache TTL: same day."""
from __future__ import annotations

from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient


class ThsEventAdapter:
    def __init__(self):
        self.client = ThsSkillHubClient()
        self._cache: dict = {}

    def fetch_events(self, code: str) -> list[dict]:
        if not self.client._check_key():
            return {"status": "degraded", "reason": "IWENCAI_API_KEY not configured"}
        if code in self._cache:
            return self._cache[code]
        resp = self.client.query("hithink-event-query", f"{code} 近期公告 解禁 质押 调研 监管", 10)
        if resp.get("status") == "degraded":
            return resp
        rows = resp.get("rows", [])
        self._cache[code] = rows
        return rows
