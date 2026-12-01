from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
import logging
import re
import secrets
import socket
import time
from threading import Event, Lock, RLock, Thread, current_thread
from typing import Any
import uuid

from ehn_aprs_gateway.config import GatewayConfig
from ehn_aprs_gateway.protocol import (
    encode_ax25_ui_frame, encode_kiss_data_frame, format_aprs_message, normalize_aprs_address,
    format_aprs_position, validate_aprs_message_text,
)


_LOOPBACK_HOST = "127.0.0.1"
APRS_TOCALL = "APZEHN"
MESSAGE_PATH: tuple[str, ...] = ()
RETRY_INTERVALS_SECONDS = (30.0, 60.0, 120.0)
FINAL_ACK_WAIT_SECONDS = 120.0
MIN_SEND_INTERVAL_SECONDS = 30.0
_MAX_MESSAGES = 200
_ACK_MAX_AGE_SECONDS = 60
_ACK_MIN_INTERVAL_SECONDS = 2
_ACK_REPEAT_INTERVAL_SECONDS = 15
_ACTIVE = "sent_to_modem"
_LOG = logging.getLogger("ehn_aprs_gateway.outbound")


class MessageTxDisabledError(RuntimeError):
    pass


class MessageTxUnavailableError(RuntimeError):
    pass


class MessageRateLimitedError(RuntimeError):
    def __init__(self, retry_after_seconds: float) -> None:
        self.retry_after_seconds = max(1, int(retry_after_seconds + 0.999))
        super().__init__(f"Message rate limit: wait {self.retry_after_seconds} seconds before sending another message.")


class MessageTxWriteError(RuntimeError):
    pass


def _utc_text(moment: datetime) -> str:
    return moment.isoformat()


class APRSMessageSender:
    def __init__(
        self,
        *,
        load_config: Callable[[], GatewayConfig],
        modem_ready: Callable[[GatewayConfig], str | None],
        retry_intervals: tuple[float, ...] = RETRY_INTERVALS_SECONDS,
        final_ack_wait: float = FINAL_ACK_WAIT_SECONDS,
        min_send_interval: float = MIN_SEND_INTERVAL_SECONDS,
        monotonic: Callable[[], float] = time.monotonic,
        utc_now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        connect_timeout: float = 2.0,
        record_history: Callable[[str, dict[str, Any]], None] | None = None,
        write_frame: Callable[[bytes], None] | None = None,
    ) -> None:
        self._load_config = load_config
        self._modem_ready = modem_ready
        self._retry_intervals = tuple(float(value) for value in retry_intervals)
        self._final_ack_wait = float(final_ack_wait)
        self._min_send_interval = float(min_send_interval)
        self._monotonic = monotonic
        self._utc_now = utc_now
        self._connect_timeout = connect_timeout
        self._record_history = record_history
        self._write_kiss_frame = write_frame
        self._lock = RLock()
        self._io_lock = Lock()
        self._ack_lock = Lock()
        self._acked_events: dict[str, float] = {}
        self._recent_acks: dict[tuple[str, str, str], float] = {}
        self._last_ack = float("-inf")
        self._messages: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._due: dict[str, float] = {}
        self._last_send: float | None = None
        self._next_message_number = secrets.randbelow(99_999) + 1
        self._next_position_beacon: float | None = None
        self._position_beacon_status: dict[str, Any] = {
            "enabled": False,
            "status": "disabled",
            "last_attempt_at_utc": None,
            "last_sent_at_utc": None,
            "next_attempt_at_utc": None,
            "error": None,
            "attempts": 0,
        }
        self._stop_event = Event()
        self._thread: Thread | None = None

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = Thread(target=self._run, name="aprs-gateway-message-tx", daemon=True)
            self._thread.start()

    def stop(self, *, timeout: float = 3.0) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread is not current_thread():
            thread.join(timeout=max(0.0, timeout))
        self._thread = None

    def set_frame_writer(self, writer: Callable[[bytes], None]) -> None:
        with self._lock:
            self._write_kiss_frame = writer

    def get_position_beacon_status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._position_beacon_status)

    def process_position_beacon(self) -> None:
        config = self._load_config()
        now = self._monotonic()
        with self._lock:
            enabled = config.position_beacon_enabled and config.kiss_transport == "serial"
            if not enabled:
                self._next_position_beacon = None
                self._position_beacon_status.update(
                    enabled=False, status="disabled", next_attempt_at_utc=None, error=None,
                )
                return
            if self._next_position_beacon is None:
                self._next_position_beacon = now + 30.0
            self._position_beacon_status["enabled"] = True
            self._position_beacon_status["next_attempt_at_utc"] = _utc_text(
                self._utc_now() + timedelta(seconds=self._next_position_beacon - now),
            )
            if now < self._next_position_beacon:
                self._position_beacon_status["status"] = "scheduled"
                return
            self._next_position_beacon = now + config.position_beacon_interval_minutes * 60.0

        attempted = self._utc_now()
        with self._lock:
            self._position_beacon_status.update(
                status="sending", last_attempt_at_utc=_utc_text(attempted),
                attempts=self._position_beacon_status["attempts"] + 1, error=None,
            )
        try:
            reason = self._modem_ready(config)
            if reason is not None:
                raise MessageTxUnavailableError(reason)
            if (
                config.station_address is None
                or config.latitude is None
                or config.longitude is None
            ):
                raise MessageTxUnavailableError("Position beacon configuration is incomplete.")
            information = format_aprs_position(
                config.latitude, config.longitude, config.position_beacon_comment,
            )
            self._write_frame(config, config.station_address, information, destination="APRS")
        except (MessageTxUnavailableError, MessageTxWriteError, ValueError) as exc:
            with self._lock:
                self._position_beacon_status.update(status="failed", error=str(exc))
            self._record("position_beacon", self._position_beacon_status)
            return
        with self._lock:
            self._position_beacon_status.update(
                status="sent_to_tnc",
                last_sent_at_utc=_utc_text(self._utc_now()),
                next_attempt_at_utc=_utc_text(
                    self._utc_now()
                    + timedelta(seconds=config.position_beacon_interval_minutes * 60),
                ),
                error=None,
            )
        self._record("position_beacon", self._position_beacon_status)

    def send(self, *, addressee: str, text: str) -> dict[str, Any]:
        if not isinstance(addressee, str) or not isinstance(text, str):
            raise ValueError("Addressee and text must be strings.")
        text = text.strip()
        normalized = normalize_aprs_address(addressee)
        validate_aprs_message_text(text)
        config = self._load_config()
        source = self._check_tx_allowed(config)
        if normalized == source:
            raise ValueError("Cannot send an APRS message to the gateway's own address.")
        with self._lock:
            now = self._monotonic()
            if self._last_send is not None and now - self._last_send < self._min_send_interval:
                raise MessageRateLimitedError(self._min_send_interval - (now - self._last_send))
            self._last_send = now
            message_id = str(self._next_message_number)
            self._next_message_number = self._next_message_number % 99_999 + 1
            created = self._utc_now()
            record: dict[str, Any] = {
                "outbound_id": uuid.uuid4().hex,
                "source": source,
                "addressee": normalized,
                "text": text,
                "message_id": message_id,
                "path": list(MESSAGE_PATH),
                "information": format_aprs_message(normalized, text, message_id),
                "status": "sending",
                "attempts": 0,
                "max_attempts": len(self._retry_intervals) + 1,
                "created_at_utc": _utc_text(created),
                "last_attempt_at_utc": None,
                "next_attempt_at_utc": None,
                "completed_at_utc": None,
                "error": None,
            }
            self._messages[record["outbound_id"]] = record
            while len(self._messages) > _MAX_MESSAGES:
                dropped, _ = self._messages.popitem(last=False)
                self._due.pop(dropped, None)
            self._record("message", record)
        self._transmit(record["outbound_id"], config)
        with self._lock:
            return dict(record)

    def acknowledge(self, event: dict[str, Any]) -> str:
        message_id = event.get("message_id")
        if not isinstance(message_id, str) or not re.fullmatch(r"[A-Za-z0-9]{1,5}", message_id):
            raise ValueError("An APRS ACK requires the original numbered message.")
        recipient = normalize_aprs_address(event["sender_endpoint"])
        addressee = normalize_aprs_address(event["addressee"])
        received_at = datetime.fromisoformat(event["received_at_utc"])
        event_id = event["event_id"]
        with self._ack_lock:
            config = self._load_config()
            source = self._check_tx_allowed(config, auto_ack=True)
            if addressee != source or recipient == source:
                raise ValueError("The message is not addressed to this gateway by another station.")
            if not 0 <= (self._utc_now() - received_at).total_seconds() <= _ACK_MAX_AGE_SECONDS:
                return "expired"
            now = self._monotonic()
            self._acked_events = {
                key: at for key, at in self._acked_events.items() if now - at <= _ACK_MAX_AGE_SECONDS
            }
            self._recent_acks = {
                key: at for key, at in self._recent_acks.items() if now - at < _ACK_REPEAT_INTERVAL_SECONDS
            }
            if event_id in self._acked_events:
                return "sent_to_modem"
            key = (source, recipient, message_id)
            if key in self._recent_acks or now - self._last_ack < _ACK_MIN_INTERVAL_SECONDS:
                return "rate_limited"
            self._last_ack = now
            information = format_aprs_message(recipient, f"ack{message_id}", None)
            ack_record: dict[str, Any] = {
                "source": source, "addressee": recipient, "message_id": message_id,
                "status": "sending", "information": information,
            }
            self._record("auto_ack", ack_record)
            try:
                self._write_frame(config, source, information)
            except MessageTxWriteError as exc:
                ack_record.update(status="failed", error=str(exc))
                self._record("auto_ack", ack_record)
                raise
            ack_record["status"] = "sent_to_modem"
            self._record("auto_ack", ack_record)
            self._acked_events[event_id] = now
            self._recent_acks[key] = now
            return "sent_to_modem"

    def list_messages(self, *, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(record) for record in list(self._messages.values())[-limit:]]

    def get_message(self, outbound_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._messages.get(outbound_id)
            return dict(record) if record is not None else None

    def handle_control(self, *, sender: str, addressee: str, message_class: str, message_id: str) -> bool:
        try:
            sender = normalize_aprs_address(sender)
            addressee = normalize_aprs_address(addressee)
        except ValueError:
            return False
        if message_class not in {"ack", "reject"}:
            return False
        with self._lock:
            for outbound_id, record in reversed(self._messages.items()):
                if (
                    record["status"] == _ACTIVE
                    and record["addressee"] == sender
                    and record["source"] == addressee
                    and record["message_id"] == message_id
                ):
                    self._finish(outbound_id, "acked" if message_class == "ack" else "rejected")
                    return True
        return False

    def process_due(self) -> None:
        with self._lock:
            now = self._monotonic()
            due = [outbound_id for outbound_id, when in self._due.items() if when <= now]
        for outbound_id in due:
            with self._lock:
                record = self._messages.get(outbound_id)
                if record is None or record["status"] != _ACTIVE:
                    self._due.pop(outbound_id, None)
                    continue
                if record["attempts"] >= record["max_attempts"]:
                    self._finish(outbound_id, "no_ack")
                    continue
            try:
                config = self._load_config()
                source = self._check_tx_allowed(config)
            except (MessageTxDisabledError, MessageTxUnavailableError, RuntimeError, ValueError) as exc:
                with self._lock:
                    self._finish(outbound_id, "cancelled", error=f"Retry cancelled: {exc}")
                continue
            with self._lock:
                if record["source"] != source:
                    self._finish(outbound_id, "cancelled", error="Retry cancelled: gateway address changed.")
                    continue
            try:
                self._transmit(outbound_id, config)
            except MessageTxWriteError:
                _LOG.warning("APRS message retry %s failed to reach the KISS port.", outbound_id)

    def _check_tx_allowed(self, config: GatewayConfig, *, auto_ack: bool = False) -> str:
        if auto_ack and not config.auto_ack_enabled:
            raise MessageTxDisabledError("Automatic ACKs are disabled in the APRS Gateway configuration.")
        if not auto_ack and not config.message_tx_enabled:
            raise MessageTxDisabledError("Message transmission is disabled in the APRS Gateway configuration.")
        if config.station_address is None:
            raise MessageTxUnavailableError("The APRS Gateway callsign is not configured.")
        reason = self._modem_ready(config)
        if reason is not None:
            raise MessageTxUnavailableError(reason)
        return normalize_aprs_address(config.station_address)

    def _transmit(self, outbound_id: str, config: GatewayConfig) -> None:
        with self._lock:
            record = self._messages[outbound_id]
            source, information = record["source"], record["information"]
        try:
            self._write_frame(config, source, information)
        except MessageTxWriteError as exc:
            with self._lock:
                record["attempts"] += 1
                self._finish(outbound_id, "failed", error=str(exc))
            raise
        with self._lock:
            record["attempts"] += 1
            record["status"] = _ACTIVE
            sent_at = self._utc_now()
            record["last_attempt_at_utc"] = _utc_text(sent_at)
            attempt = record["attempts"]
            wait = (
                self._retry_intervals[attempt - 1]
                if attempt <= len(self._retry_intervals)
                else self._final_ack_wait
            )
            self._due[outbound_id] = self._monotonic() + wait
            record["next_attempt_at_utc"] = (
                _utc_text(sent_at + timedelta(seconds=wait)) if attempt < record["max_attempts"] else None
            )
            self._record("message", record)

    def _write_frame(
        self, config: GatewayConfig, source: str, information: str, *, destination: str = APRS_TOCALL,
    ) -> None:
        frame = encode_kiss_data_frame(
            encode_ax25_ui_frame(source, destination, list(MESSAGE_PATH), information),
        )
        try:
            if self._write_kiss_frame is not None:
                with self._io_lock:
                    self._write_kiss_frame(frame)
                return
            with self._io_lock:
                with socket.create_connection(
                    (_LOOPBACK_HOST, config.kiss_port), timeout=self._connect_timeout,
                ) as connection:
                    connection.sendall(frame)
        except OSError as exc:
            raise MessageTxWriteError(f"Could not submit the frame to the KISS TNC: {exc}") from exc

    def _finish(self, outbound_id: str, status: str, *, error: str | None = None) -> None:
        record = self._messages[outbound_id]
        record["status"] = status
        record["error"] = error
        record["next_attempt_at_utc"] = None
        record["completed_at_utc"] = _utc_text(self._utc_now())
        self._due.pop(outbound_id, None)
        self._record("message", record)

    def _record(self, kind: str, payload: dict[str, Any]) -> None:
        if self._record_history is not None:
            self._record_history(kind, dict(payload))

    def _run(self) -> None:
        while not self._stop_event.wait(0.5):
            try:
                self.process_due()
                self.process_position_beacon()
            except Exception:
                _LOG.exception("APRS message retry processing failed.")
