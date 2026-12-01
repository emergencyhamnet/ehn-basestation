from __future__ import annotations

from contextlib import closing
import csv
from datetime import datetime, timezone
import io
import json
import logging
from pathlib import Path
import re
import sqlite3
from threading import Lock
from typing import Any


MAX_PACKET_LOG_LIMIT = 200
_TAIL_BYTES = 256 * 1024
_LEVEL_RE = re.compile(r"^\s*(\d+)")
_LOG = logging.getLogger("ehn_aprs_gateway.packet_log")
_FIELDS = (
    "chan",
    "utime",
    "isotime",
    "source",
    "heard",
    "level",
    "error",
    "dti",
    "name",
    "symbol",
    "latitude",
    "longitude",
    "speed",
    "course",
    "altitude",
    "frequency",
    "offset",
    "tone",
    "system",
    "status",
    "telemetry",
    "comment",
)


class ReceiveHistory:
    """Persistent bounded history of decoded KISS receive activity."""

    def __init__(self, path: Path, *, max_entries: int = 2000) -> None:
        self.path = path
        self.max_entries = max_entries
        self._lock = Lock()
        self._last_error: str | None = None
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS events "
                "(id INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL, payload TEXT NOT NULL)"
            )

    def record(self, event: dict[str, Any]) -> None:
        with self._lock:
            try:
                with closing(sqlite3.connect(self.path)) as connection, connection:
                    connection.execute(
                        "INSERT INTO events (recorded_at, payload) VALUES (?, ?)",
                        (datetime.now(timezone.utc).isoformat(), json.dumps(event)),
                    )
                    connection.execute(
                        "DELETE FROM events WHERE id NOT IN "
                        "(SELECT id FROM events ORDER BY id DESC LIMIT ?)",
                        (self.max_entries,),
                    )
            except (OSError, sqlite3.Error) as exc:
                self._last_error = str(exc)
                _LOG.exception("Unable to persist APRS receive history; an event may be missing.")

    def read(self, *, limit: int = 100) -> dict[str, Any]:
        if not 1 <= limit <= MAX_PACKET_LOG_LIMIT:
            raise ValueError(f"Packet log limit must be between 1 and {MAX_PACKET_LOG_LIMIT}.")
        with self._lock, closing(sqlite3.connect(self.path)) as connection:
            rows = connection.execute(
                "SELECT recorded_at, payload FROM events ORDER BY id DESC LIMIT ?", (limit,),
            ).fetchall()
            return {
                "api_version": 1,
                "mode": "kiss",
                "file": str(self.path),
                "entries": [
                    {"recorded_at": recorded_at, **json.loads(payload)}
                    for recorded_at, payload in rows
                ],
                "recording_error": self._last_error,
            }


def read_packet_log(directory: Path | None, *, limit: int) -> dict[str, Any]:
    """Return the newest Dire Wolf LOGDIR entries, newest first."""
    if not 1 <= limit <= MAX_PACKET_LOG_LIMIT:
        raise ValueError(f"Packet log limit must be between 1 and {MAX_PACKET_LOG_LIMIT}.")
    result: dict[str, Any] = {
        "api_version": 1,
        "directory": str(directory) if directory is not None else None,
        "file": None,
        "updated_at_epoch": None,
        "entries": [],
    }
    if directory is None or not directory.is_dir():
        return result
    try:
        files = [path for path in directory.glob("*.log") if path.is_file()]
        newest = max(files, key=lambda path: path.stat().st_mtime, default=None)
    except OSError:
        return result
    if newest is None:
        return result
    try:
        stat = newest.stat()
        with newest.open("rb") as file:
            start = max(0, stat.st_size - _TAIL_BYTES)
            file.seek(start)
            data = file.read()
    except OSError:
        return result
    text = data.decode("utf-8", errors="replace")
    if start > 0:
        # Drop the partial first line when reading from the middle of the file.
        text = text.split("\n", 1)[1] if "\n" in text else ""
    if not text.endswith("\n"):
        # Dire Wolf may be mid-write; ignore an unterminated final line.
        text = text.rsplit("\n", 1)[0] + "\n" if "\n" in text else ""
    # Dire Wolf can write a bare CR inside an unquoted field. Keep LF-delimited records intact.
    text = text.replace("\r\n", "\n").replace("\r", " ")
    entries: list[dict[str, Any]] = []
    for row in csv.reader(io.StringIO(text)):
        if not row or row[0] == "chan":
            continue
        entry: dict[str, Any] = {
            field: (row[index] if index < len(row) else "") for index, field in enumerate(_FIELDS)
        }
        level_match = _LEVEL_RE.match(entry["level"])
        entry["level_value"] = int(level_match.group(1)) if level_match else None
        entries.append(entry)
    result["file"] = str(newest)
    result["updated_at_epoch"] = stat.st_mtime
    result["entries"] = list(reversed(entries[-limit:]))
    return result
