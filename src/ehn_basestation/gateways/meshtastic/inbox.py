from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
from typing import Any
import uuid


class MeshtasticInbox:
    """Persistent, at-least-once handoff from the radio to the Basestation."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        path.touch(mode=0o600, exist_ok=True)
        with closing(self._connect()) as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS inbound_events "
                "(sequence INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL UNIQUE, payload TEXT NOT NULL)"
            )
            connection.commit()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5)
        connection.execute("PRAGMA synchronous=FULL")
        return connection

    def add(self, event: dict[str, Any]) -> str:
        event_id = uuid.uuid4().hex
        stored = {**event, "event_id": f"inbox-{event_id}", "inbox_id": event_id}
        payload = json.dumps(stored, separators=(",", ":"), ensure_ascii=True)
        with closing(self._connect()) as connection:
            connection.execute(
                "INSERT INTO inbound_events (event_id, payload) VALUES (?, ?)", (event_id, payload),
            )
            connection.commit()
        return event_id

    def list_pending(self, *, limit: int = 50) -> list[dict[str, Any]]:
        if not 1 <= limit <= 100:
            raise ValueError("Inbox limit must be between 1 and 100.")
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT payload FROM inbound_events ORDER BY sequence LIMIT ?", (limit,),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def acknowledge(self, event_id: str) -> None:
        if not isinstance(event_id, str) or not event_id:
            raise ValueError("Inbox event ID is required.")
        with closing(self._connect()) as connection:
            connection.execute("DELETE FROM inbound_events WHERE event_id = ?", (event_id,))
            connection.commit()

    def get_status(self) -> dict[str, Any]:
        with closing(self._connect()) as connection:
            count = connection.execute("SELECT COUNT(*) FROM inbound_events").fetchone()[0]
        usage = shutil.disk_usage(self.path.parent)
        low_storage = usage.free < max(100 * 1024 * 1024, int(usage.total * 0.05))
        return {"pending_count": count, "low_storage": low_storage, "free_bytes": usage.free}
