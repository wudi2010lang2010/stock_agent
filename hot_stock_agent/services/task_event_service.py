from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore


class TaskEventService:
    def __init__(self, sqlite_store: SQLiteStore):
        self.store = sqlite_store

    def append_event(
        self,
        task_id: str,
        stage: str,
        level: str,
        title: str,
        summary: str,
        metrics: Optional[dict] = None,
        raw_ref: Optional[str] = None,
    ) -> str:
        event_id = f"evt_{uuid.uuid4().hex[:12]}"
        event_time = datetime.now().isoformat(timespec="seconds")
        metrics_json = json.dumps(metrics, ensure_ascii=False) if metrics else None

        with self.store.get_conn() as conn:
            conn.execute(
                """
                INSERT INTO task_events (
                    event_id, task_id, event_time, stage, level, title,
                    summary, metrics_json, raw_ref
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (event_id, task_id, event_time, stage, level, title, summary, metrics_json, raw_ref),
            )
        return event_id

    def list_events(self, task_id: str) -> list[dict]:
        with self.store.get_conn() as conn:
            rows = conn.execute(
                """
                SELECT event_id, task_id, event_time, stage, level, title,
                       summary, metrics_json, raw_ref, created_at
                FROM task_events
                WHERE task_id = ?
                ORDER BY event_time ASC
                """,
                (task_id,),
            ).fetchall()
        return [dict(row) for row in rows]
