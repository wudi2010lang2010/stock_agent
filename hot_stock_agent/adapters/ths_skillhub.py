"""ThsSkillHub base client — unified key management, security gating, common requests."""
from __future__ import annotations

import secrets
import requests

from hot_stock_agent.config import settings


class ThsSkillHubClient:
    def __init__(self):
        self.key = settings.IWENCAI_API_KEY
        self.base = settings.IWENCAI_BASE_URL or settings.IWENCAI_BASE

    def _check_key(self) -> bool:
        return bool(self.key)

    def query(self, skill_id: str, query_text: str, limit: int = 10) -> dict:
        if not self._check_key():
            return {"status": "degraded", "reason": "IWENCAI_API_KEY not configured"}

        try:
            r = requests.post(
                f"{self.base}/v1/query2data",
                json={"query": query_text, "page": "1", "limit": str(limit)},
                headers={
                    "Authorization": f"Bearer {self.key}",
                    "Content-Type": "application/json",
                    "X-Claw-Skill-Id": skill_id,
                    "X-Claw-Skill-Version": "2.0.0",
                    "X-Claw-Plugin-Id": "none",
                    "X-Claw-Plugin-Version": "none",
                    "X-Claw-Trace-Id": secrets.token_hex(32),
                },
                timeout=15,
            )
            if r.status_code != 200:
                return {"status": "degraded", "reason": f"HTTP {r.status_code}"}
            d = r.json()
            if d.get("status_code", 0) != 0:
                return {"status": "degraded", "reason": d.get("status_msg", "unknown error")}
            data = d.get("data", {})
            if isinstance(data, dict) and "rows" in data:
                return {"rows": data["rows"]}
            return {"rows": []}
        except Exception as e:
            return {"status": "degraded", "reason": str(e)[:120]}

    def __repr__(self):
        return f"<ThsSkillHubClient base={self.base}>"
