from __future__ import annotations

from collections import OrderedDict, deque
import re
import socket
from threading import Event, RLock, Thread, current_thread
from time import monotonic
from typing import Any

from ehn_aprs_gateway.protocol import parse_aprs_position

_CALLSIGN_RE = re.compile(r"^[A-Z0-9]{1,6}(?:-[0-9]{1,2})?$")
_MAX_PACKET_BYTES = 2048
_MAX_POSITIONS = 5000


class APRSISGateway:
    def __init__(
        self,
        *,
        gateway_id: str,
        display_name: str,
        server_host: str,
        server_port: int,
        callsign: str,
        filter_expression: str = "",
        reconnect_seconds: float = 5.0,
    ) -> None:
        self.gateway_id = str(gateway_id).strip()
        self.display_name = str(display_name).strip() or self.gateway_id
        self.server_host = str(server_host).strip()
        self.server_port = int(server_port)
        self.callsign = str(callsign).strip().upper()
        self.filter_expression = str(filter_expression).strip()
        if not _CALLSIGN_RE.fullmatch(self.callsign):
            raise ValueError("APRS-IS callsign must be a callsign with an optional SSID.")
        if not self.server_host or not 1 <= self.server_port <= 65535:
            raise ValueError("APRS-IS server host and valid TCP port are required.")
        if (
            len(self.filter_expression) > 128
            or not self.filter_expression.isascii()
            or any(ord(char) < 32 or ord(char) == 127 for char in self.filter_expression)
        ):
            raise ValueError("APRS-IS filter must be printable ASCII and at most 128 characters.")

        self._reconnect_seconds = max(0.1, float(reconnect_seconds))
        self._lock = RLock()
        self._stop_event = Event()
        self._thread: Thread | None = None
        self._socket: socket.socket | None = None
        self._connected = False
        self._status = "stopped"
        self._error: str | None = None
        self._events: deque[dict[str, Any]] = deque(maxlen=500)
        self._positions: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._last_event_at: str | None = None

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._status = "connecting"
            self._error = None
            self._thread = Thread(target=self._run, name=f"aprs-is-{self.gateway_id}", daemon=True)
            self._thread.start()

    def stop(self, *, timeout: float = 3.0) -> None:
        self._stop_event.set()
        with self._lock:
            connection = self._socket
        if connection is not None:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            connection.close()
        thread = self._thread
        if thread is not None and thread is not current_thread():
            thread.join(timeout=max(0.0, timeout))
        with self._lock:
            self._socket = None
            self._connected = False
            self._status = "stopped"

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "gateway_id": self.gateway_id,
                "display_name": self.display_name,
                "gateway_type": "position",
                "network": "aprs",
                "transport": "aprs-is-tcp",
                "server_host": self.server_host,
                "server_port": self.server_port,
                "callsign": self.callsign,
                "connected": self._connected,
                "read_only": True,
                "status": self._status,
                "error": self._error,
                "last_event_at": self._last_event_at,
                "position_count": len(self._positions),
            }

    def get_details(self, *, position_limit: int = 100, event_limit: int = 100) -> dict[str, Any]:
        with self._lock:
            status = self.get_status()
            positions = list(self._positions.values())[-max(1, int(position_limit)):]
            events = list(self._events)[-max(1, int(event_limit)):]
            return {**status, "positions": positions, "events": events}

    def _record_packet(self, line: str) -> None:
        event = parse_aprs_position(line)
        if event is None:
            return
        with self._lock:
            event["event_id"] = f"{event['station_callsign']}:{event['received_at_utc']}"
            self._events.append(event)
            callsign = str(event["station_callsign"])
            self._positions[callsign] = event
            self._positions.move_to_end(callsign)
            while len(self._positions) > _MAX_POSITIONS:
                self._positions.popitem(last=False)
            self._last_event_at = str(event["received_at_utc"])

    def _login_line(self) -> bytes:
        login = f"user {self.callsign} pass -1 vers EHN-Basestation 0.1"
        if self.filter_expression:
            login += f" filter {self.filter_expression}"
        return (login + "\r\n").encode("ascii")

    def _set_connection_state(
        self,
        *,
        status: str,
        connected: bool,
        error: str | None = None,
    ) -> None:
        with self._lock:
            self._status = status
            self._connected = connected
            self._error = error

    def _run(self) -> None:
        while not self._stop_event.is_set():
            connection: socket.socket | None = None
            try:
                connection = socket.create_connection(
                    (self.server_host, self.server_port),
                    timeout=5.0,
                )
                if self._stop_event.is_set():
                    connection.close()
                    break
                connection.settimeout(1.0)
                with self._lock:
                    self._socket = connection
                connection.sendall(self._login_line())
                self._set_connection_state(status="connected", connected=True)
                pending = bytearray()
                while not self._stop_event.is_set():
                    try:
                        chunk = connection.recv(4096)
                    except socket.timeout:
                        continue
                    if not chunk:
                        raise OSError("APRS-IS closed the connection.")
                    pending.extend(chunk)
                    if len(pending) > _MAX_PACKET_BYTES and b"\n" not in pending:
                        raise ValueError("APRS-IS line exceeded the 2048-byte limit.")
                    while b"\n" in pending:
                        raw_line, _, remainder = pending.partition(b"\n")
                        pending = bytearray(remainder)
                        if len(raw_line) > _MAX_PACKET_BYTES:
                            raise ValueError("APRS-IS line exceeded the 2048-byte limit.")
                        line = raw_line.rstrip(b"\r").decode("ascii", errors="replace")
                        if line and not line.startswith("#"):
                            self._record_packet(line)
            except (OSError, ValueError) as exc:
                if self._stop_event.is_set():
                    break
                self._set_connection_state(
                    status="reconnecting",
                    connected=False,
                    error=str(exc) or exc.__class__.__name__,
                )
            finally:
                if connection is not None:
                    connection.close()
                with self._lock:
                    if self._socket is connection:
                        self._socket = None
                    self._connected = False
            if not self._stop_event.is_set():
                self._stop_event.wait(self._reconnect_seconds)
        self._set_connection_state(status="stopped", connected=False)
