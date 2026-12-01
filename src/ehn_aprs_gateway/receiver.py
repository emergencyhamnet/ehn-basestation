from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Callable
from datetime import datetime, timezone
import uuid
from threading import RLock
from typing import Any, Protocol

from ehn_aprs_gateway.protocol import (
    KissFrame, ax25_ui_frame_to_tnc2, classify_aprs_message,
    normalize_aprs_address, parse_aprs_position,
)
from ehn_aprs_gateway.transport import TCPKissTransport


_LOOPBACK_HOST = "127.0.0.1"
_MAX_EVENTS = 1000
_MAX_POSITIONS = 5000


class ReceiverTransport(Protocol):
    def set_handlers(
        self, *, frame_handler: Callable[[KissFrame], None],
        malformed_handler: Callable[[int], None],
    ) -> None: ...
    def start(self) -> None: ...
    def stop(self, *, timeout: float = 3.0) -> None: ...
    def get_status(self) -> dict[str, Any]: ...


class APRSRFReceiver:
    def __init__(
        self, *, server_port: int, reconnect_seconds: float = 1.0, station_address: str | None = None,
        control_handler: Callable[..., bool] | None = None,
        transport: ReceiverTransport | None = None, raw_frame_logging: bool = True,
        record_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        if not 1 <= int(server_port) <= 65535:
            raise ValueError("KISS TCP port must be between 1 and 65535.")
        self._server_port = int(server_port)
        self._transport = transport or TCPKissTransport(
            host=_LOOPBACK_HOST, port=self._server_port, reconnect_seconds=reconnect_seconds,
        )
        self._raw_frame_logging = bool(raw_frame_logging)
        self._record_event = record_event
        self._control_handler = control_handler
        self._station_address = normalize_aprs_address(station_address) if station_address else ""
        self._reconnect_seconds = max(0.1, float(reconnect_seconds))
        self._lock = RLock()
        self._connected = False
        self._status = "stopped"
        self._error: str | None = None
        self._events: deque[tuple[int, dict[str, Any]]] = deque(maxlen=_MAX_EVENTS)
        self._positions: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._event_sequence = 0
        self._stream_id = uuid.uuid4().hex
        self._packet_count = 0
        self._valid_ax25_frames = 0
        self._invalid_ax25_frames = 0
        self._decode_errors = 0
        self._unsupported_frames = 0
        self._last_packet_at: str | None = None
        self._set_transport_handlers()

    def start(self) -> None:
        self._transport.start()

    def stop(self, *, timeout: float = 3.0) -> None:
        self._transport.stop(timeout=timeout)

    def configure(
        self,
        *,
        server_port: int,
        station_address: str | None = None,
        transport: ReceiverTransport | None = None,
        raw_frame_logging: bool = True,
    ) -> None:
        port = int(server_port)
        if not 1 <= port <= 65535:
            raise ValueError("KISS TCP port must be between 1 and 65535.")
        with self._lock:
            self._station_address = normalize_aprs_address(station_address) if station_address else ""
            self._raw_frame_logging = bool(raw_frame_logging)
            replacement = transport
            if replacement is None and self._server_port == port:
                return
        if replacement is None:
            replacement = TCPKissTransport(host=_LOOPBACK_HOST, port=port)
        self.stop()
        with self._lock:
            self._server_port = port
            self._transport = replacement
        self._set_transport_handlers()
        self.start()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            transport = self._transport.get_status()
            return {
                **transport,
                "status": transport["status"],
                "connected": transport["connected"],
                "error": transport["error"],
                "server_host": _LOOPBACK_HOST,
                "server_port": self._server_port,
                "packet_count": self._packet_count,
                "valid_ax25_frames": self._valid_ax25_frames,
                "invalid_ax25_frames": self._invalid_ax25_frames,
                "decode_errors": self._decode_errors,
                "unsupported_frames": self._unsupported_frames,
                "last_packet_at": self._last_packet_at,
                "position_count": len(self._positions),
                "event_sequence": self._event_sequence,
                "stream_id": self._stream_id,
            }

    def get_activity(self, *, limit: int, cursor: int | None = None) -> dict[str, Any]:
        if not 1 <= int(limit) <= 100:
            raise ValueError("Activity limit must be between 1 and 100.")
        with self._lock:
            current_sequence = self._event_sequence
            if cursor is not None and cursor < 0:
                raise ValueError("Activity cursor cannot be negative.")
            restarted = cursor is not None and cursor > current_sequence
            if restarted:
                cursor = 0
            if cursor is None:
                selected = list(self._events)[-limit:]
                cursor_expired = False
            else:
                first_sequence = self._events[0][0] if self._events else current_sequence + 1
                cursor_expired = restarted or cursor < first_sequence - 1
                selected = [
                    item for item in self._events
                    if item[0] > cursor
                ][:limit]
            events = [event for _, event in selected]
            next_cursor = selected[-1][0] if selected else current_sequence
            has_more = bool(
                selected
                and any(sequence > next_cursor for sequence, _ in self._events)
            )
            positions = list(self._positions.values())[-100:]
            return {
                "api_version": 1,
                "stream_id": self._stream_id,
                "activity_available": self._transport.get_status()["activity_available"],
                "status": self._transport.get_status()["status"],
                "positions": positions,
                "events": events,
                "directed_messages": [event for event in events if event.get("disposition") == "ehn_directed"],
                "next_cursor": str(next_cursor),
                "has_more": has_more,
                "cursor_expired": cursor_expired,
                "limit": limit,
            }

    def get_directed_message(self, stream_id: str, event_id: str) -> dict[str, Any] | None:
        with self._lock:
            if stream_id != self._stream_id:
                return None
            for _, event in reversed(self._events):
                if event["event_id"] == event_id and event.get("disposition") == "ehn_directed":
                    return dict(event)
            return None

    def _append_event(self, event: dict[str, Any]) -> None:
        with self._lock:
            self._event_sequence += 1
            event["event_id"] = str(self._event_sequence)
            self._events.append((self._event_sequence, event))
            recorded = dict(event)
        if self._record_event is not None:
            self._record_event(recorded)

    def _record_frame(self, frame: KissFrame) -> None:
        if frame.port != 0 or frame.command != 0:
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
                self._invalid_ax25_frames += 1
            error_event = {
                "event_type": "decode_error",
                "source_type": "rf",
                "error": str(exc),
                "received_at_utc": received_at,
            }
            if self._raw_frame_logging:
                error_event["raw_frame_hex"] = frame.payload.hex()
            self._append_event(error_event)
            return

        with self._lock:
            self._valid_ax25_frames += 1
        position_packet = information[1:] if information.startswith("}") else packet
        position = parse_aprs_position(position_packet)
        event: dict[str, Any] = {
            "event_type": "packet_rx",
            "message_class": "packet",
            "network": "aprs",
            "source_type": "rf",
            "gateway_id": "aprs-rf-gateway",
            "station_callsign": packet.split(">", 1)[0],
            "path": path,
            "packet_type": information[:1] if information else "",
            "packet": packet,
            "received_at_utc": received_at,
        }
        if self._raw_frame_logging:
            event["raw_frame_hex"] = frame.payload.hex()
        with self._lock:
            event.update(classify_aprs_message(information, self._station_address))
        if event.get("disposition") == "ehn_directed":
            event["event_type"] = "message_rx"
            event["sender_endpoint"] = event["station_callsign"]
            event["acceptance_status"] = "not_implemented"
            event["ack_status"] = "not_sent"
        if (
            self._control_handler is not None
            and event.get("filter_reason") == "protocol_control"
            and self._control_handler(
                sender=event["station_callsign"], addressee=event["addressee"],
                message_class=event["message_class"], message_id=event["message_id"],
            )
        ):
            event["outbound_match"] = True
        if position_packet != packet:
            event["encapsulated_packet"] = position_packet
        if position is not None:
            event.update(position)
            event["source_type"] = "rf"
            event["gateway_id"] = "aprs-rf-gateway"
            event["path"] = path
            event["packet"] = packet
            if self._raw_frame_logging:
                event["raw_frame_hex"] = frame.payload.hex()
            event["received_at_utc"] = received_at
            event["rf_source_callsign"] = packet.split(">", 1)[0]
            event["position_packet"] = position_packet
            with self._lock:
                callsign = str(position["station_callsign"])
                self._positions[callsign] = event
                self._positions.move_to_end(callsign)
                while len(self._positions) > _MAX_POSITIONS:
                    self._positions.popitem(last=False)
        self._append_event(event)

    def _set_transport_handlers(self) -> None:
        self._transport.set_handlers(
            frame_handler=self._record_frame,
            malformed_handler=self._record_malformed_frames,
        )

    def _record_malformed_frames(self, count: int) -> None:
        for _ in range(count):
            with self._lock:
                self._decode_errors += 1
            self._append_event(
                {
                    "event_type": "decode_error",
                    "source_type": "rf",
                    "error": "Malformed or oversized KISS frame.",
                    "received_at_utc": datetime.now(timezone.utc).isoformat(),
                }
            )

    def replace_transport(self, transport: ReceiverTransport) -> None:
        self.stop()
        with self._lock:
            self._transport = transport
        self._set_transport_handlers()
        self.start()
