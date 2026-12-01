from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
import sqlite3
from threading import Lock
from typing import Any


_TAIL_BYTES = 2 * 1024 * 1024
_MAX_ENTRIES = 200
_LOCAL_FRAME = re.compile(r"^\[\d+L\]\s+(.+)$")
_LOG = logging.getLogger("ehn_aprs_gateway.transmit_log")


class TransmitHistory:
    """Bounded diagnostic history; records are never loaded into the retry queue."""

    def __init__(self, path: Path, *, max_entries: int = 2000) -> None:
        self.path = path
        self.max_entries = max_entries
        self._lock = Lock()
        self._last_error: str | None = None
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS events "
                "(id INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL)"
            )

    def record(self, kind: str, payload: dict[str, Any]) -> None:
        with self._lock:
            try:
                with closing(sqlite3.connect(self.path)) as connection, connection:
                    connection.execute(
                        "INSERT INTO events (recorded_at, kind, payload) VALUES (?, ?, ?)",
                        (datetime.now(timezone.utc).isoformat(), kind, json.dumps(payload)),
                    )
                    connection.execute(
                        "DELETE FROM events WHERE id NOT IN (SELECT id FROM events ORDER BY id DESC LIMIT ?)",
                        (self.max_entries,),
                    )
            except (OSError, sqlite3.Error) as exc:
                self._last_error = str(exc)
                _LOG.exception("Unable to persist APRS transmit history; an event may be missing.")

    def read(self, *, limit: int = 100) -> dict[str, Any]:
        if not 1 <= limit <= _MAX_ENTRIES:
            raise ValueError(f"Transmit history limit must be between 1 and {_MAX_ENTRIES}.")
        with self._lock, closing(sqlite3.connect(self.path)) as connection:
            rows = connection.execute(
                "SELECT recorded_at, kind, payload FROM events ORDER BY id DESC LIMIT ?", (limit,),
            ).fetchall()
            return {
                "api_version": 1,
                "entries": [
                    {"recorded_at": recorded_at, "kind": kind, "detail": json.loads(payload)}
                    for recorded_at, kind, payload in rows
                ],
                "recording_error": self._last_error,
            }

    def find_message(self, outbound_id: str) -> tuple[dict[str, Any] | None, str | None]:
        with self._lock, closing(sqlite3.connect(self.path)) as connection:
            rows = connection.execute(
                "SELECT payload FROM events WHERE kind = 'message' ORDER BY id DESC"
            )
            for (payload,) in rows:
                record = json.loads(payload)
                if (
                    not isinstance(record, dict)
                    or not isinstance(record.get("outbound_id"), str)
                    or not isinstance(record.get("status"), str)
                ):
                    raise ValueError("Invalid APRS transmit history message record.")
                if record.get("outbound_id") == outbound_id:
                    return record, self._last_error
            return None, self._last_error


def read_transmit_log(path: Path, *, limit: int = 100) -> dict[str, Any]:
    if not 1 <= limit <= _MAX_ENTRIES:
        raise ValueError(f"Transmit log limit must be between 1 and {_MAX_ENTRIES}.")
    try:
        with path.open("rb") as file:
            file.seek(0, 2)
            size = file.tell()
            start = max(0, size - _TAIL_BYTES)
            file.seek(start)
            data = file.read()
    except FileNotFoundError:
        return {"api_version": 1, "entries": [], "file_exists": False, "tail_truncated": False}
    text = data.decode("utf-8", errors="replace")
    if start:
        text = text.split("\n", 1)[1] if "\n" in text else ""
    if not text.endswith("\n"):
        text = text.rsplit("\n", 1)[0] if "\n" in text else ""
    frames = []
    for line in text.splitlines():
        match = _LOCAL_FRAME.match(line.strip())
        if match:
            frames.append({"frame": match.group(1)})
    return {
        "api_version": 1,
        "entries": list(reversed(frames[-limit:])),
        "file_exists": True,
        "tail_truncated": start > 0,
    }
