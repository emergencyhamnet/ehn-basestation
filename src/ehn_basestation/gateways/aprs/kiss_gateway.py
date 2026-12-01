from __future__ import annotations

from collections import OrderedDict, deque
from datetime import datetime, timezone
import socket
from threading import Event, RLock, Thread, current_thread
from typing import Any

from ehn_aprs_gateway.protocol import (
    KissFrame,
    KissStreamDecoder,
    ax25_ui_frame_to_tnc2,
    parse_aprs_position,
)


_MAX_POSITIONS = 5000
_LOOPBACK_HOST = "127.0.0.1"


class APRSRFKISSGateway:
    """Receive APRS UI frames from a local KISS TCP server without sending data."""

    def __init__(
        self,
        *,
        gateway_id: str = "aprs-rf-kiss",
        display_name: str = "APRS RF KISS Receiver",
        server_port: int = 8001,
        reconnect_seconds: float = 2.0,
    ) -> None:
        self.gateway_id = str(gateway_id).strip()
        self.display_name = str(display_name).strip() or self.gateway_id
        self.server_port = int(server_port)
        if not 1 <= self.server_port <= 65535:
            raise ValueError("KISS TCP port must be between 1 and 65535.")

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
        self._packet_count = 0
        self._decode_errors = 0
        self._unsupported_frames = 0
        self._last_packet_at: str | None = None

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._status = "connecting"
            self._error = None
            self._thread = Thread(target=self._run, name=f"aprs-rf-{self.gateway_id}", daemon=True)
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
                "gateway_type": "aprs-rf-receiver",
                "network": "aprs",
                "transport": "kiss-tcp-client",
                "server_host": _LOOPBACK_HOST,
                "server_port": self.server_port,
                "connected": self._connected,
                "read_only": True,
                "transmit_enabled": False,
                "status": self._status,
                "error": self._error,
                "packet_count": self._packet_count,
                "decode_errors": self._decode_errors,
                "unsupported_frames": self._unsupported_frames,
                "last_packet_at": self._last_packet_at,
                "position_count": len(self._positions),
            }

    def get_details(self, *, position_limit: int = 100, event_limit: int = 100) -> dict[str, Any]:
        with self._lock:
            status = self.get_status()
            positions = list(self._positions.values())[-max(1, int(position_limit)) :]
            events = list(self._events)[-max(1, int(event_limit)) :]
            return {**status, "positions": positions, "events": events}

    def _record_frame(self, frame: KissFrame) -> None:
        if frame.command != 0:
            with self._lock:
                self._unsupported_frames += 1
            return

        received_at = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._packet_count += 1
            self._last_packet_at = received_at

        try:
            packet, path, information = ax25_ui_frame_to_tnc2(frame.payload)
        except ValueError as exc:
            with self._lock:
                self._decode_errors += 1
                self._events.append(
                    {
                        "event_type": "decode_error",
                        "source_type": "rf",
                        "raw_frame_hex": frame.payload.hex(),
                        "error": str(exc),
                        "received_at_utc": received_at,
                    }
                )
            return

        position_packet = information[1:] if information.startswith("}") else packet
        position = parse_aprs_position(position_packet)
        event: dict[str, Any] = {
            "event_type": "packet_rx",
            "message_class": "packet",
            "network": "aprs",
            "source_type": "rf",
            "gateway_id": self.gateway_id,
            "station_callsign": packet.split(">", 1)[0],
            "path": path,
            "packet_type": information[:1] if information else "",
            "packet": packet,
            "raw_frame_hex": frame.payload.hex(),
            "received_at_utc": received_at,
        }
        if position_packet != packet:
            event["encapsulated_packet"] = position_packet
        if position is not None:
            event.update(position)
            event["source_type"] = "rf"
            event["gateway_id"] = self.gateway_id
            event["path"] = path
            event["packet"] = packet
            event["raw_frame_hex"] = frame.payload.hex()
            event["received_at_utc"] = received_at
            event["rf_source_callsign"] = packet.split(">", 1)[0]
            event["position_packet"] = position_packet

        with self._lock:
            event["event_id"] = f"{event['station_callsign']}:{received_at}"
            self._events.append(event)
            if position is not None:
                callsign = str(position["station_callsign"])
                self._positions[callsign] = event
                self._positions.move_to_end(callsign)
                while len(self._positions) > _MAX_POSITIONS:
                    self._positions.popitem(last=False)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            connection: socket.socket | None = None
            try:
                connection = socket.create_connection(
                    (_LOOPBACK_HOST, self.server_port),
                    timeout=5.0,
                )
                if self._stop_event.is_set():
                    connection.close()
                    break
                connection.settimeout(0.5)
                with self._lock:
                    self._socket = connection
                self._set_connection_state(status="connected", connected=True)
                decoder = KissStreamDecoder()
                while not self._stop_event.is_set():
                    try:
                        chunk = connection.recv(4096)
                    except socket.timeout:
                        continue
                    if not chunk:
                        raise OSError("KISS TCP server closed the connection.")
                    malformed_before = decoder.malformed_count
                    frames = decoder.feed(chunk)
                    malformed_count = decoder.malformed_count - malformed_before
                    if malformed_count:
                        with self._lock:
                            self._decode_errors += malformed_count
                            for _ in range(malformed_count):
                                self._events.append(
                                    {
                                        "event_type": "decode_error",
                                        "source_type": "rf",
                                        "error": "Malformed or oversized KISS frame.",
                                        "received_at_utc": datetime.now(timezone.utc).isoformat(),
                                    }
                                )
                    for frame in frames:
                        self._record_frame(frame)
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
