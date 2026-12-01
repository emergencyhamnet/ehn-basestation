from __future__ import annotations

from datetime import datetime, timezone
import logging
from threading import RLock
import time
from typing import Any

from ehn_aprs_gateway.protocol import normalize_aprs_address
from ehn_basestation.core.message_policy import InboundTextMessage, classify_inbound_text_message
from ehn_basestation.core.contracts import DirectedPrivateSender
from ehn_basestation.directory.delivery_store import DeliveryStore
from ehn_basestation.directory.directory_store import DirectoryStore
from ehn_basestation.directory.registration import (
    RegistrationConflictError, RegistrationNoticeDispatcher, RegistrationResolver, RegistrationService,
)


_LOG = logging.getLogger(__name__)


def _render_notice(kind: str, name: str | None, address: str) -> str:
    if kind == "observed":
        text = f"{name} observed"
        fallback = "User observed (name unavailable over APRS)"
    elif kind == "approved":
        text = f"Registered as {name}. Message forwarding not yet available."
        if len(text) > 67:
            text = f"Registered as {name}. No forwarding yet."
        if len(text) > 67:
            text = f"Registered as {name}."
        fallback = "Registration approved. Name unavailable over APRS."
    elif kind in {"pending", "pending_repeat"}:
        return "Registration still pending approval." if kind == "pending_repeat" else "Registration pending approval."
    else:
        raise ValueError(f"Unknown registration notice kind: {kind}")
    if (
        len(text) > 67 or not name
        or any(ord(char) < 32 or ord(char) > 126 or char in "{|~" for char in name)
    ):
        _LOG.warning("APRS registration reply to %s: Directory name cannot be sent over APRS.", address)
        return fallback
    return text


class APRSRegistration:
    def __init__(self, directory: DirectoryStore, delivery: DeliveryStore, *, station_id: str) -> None:
        self.directory = directory
        self.delivery = delivery
        self.station_id = station_id
        self.resolver = RegistrationResolver(
            directory, network="APRS", normalize_address=normalize_aprs_address,
        )
        self.registration = RegistrationService(directory, delivery, station_id=station_id, resolver=self.resolver)
        self._enabled_at = datetime.now(timezone.utc)
        self._lock = RLock()
        self.notices = RegistrationNoticeDispatcher(
            directory, self.resolver, claim_observed=delivery.claim_aprs_observed_reply,
            finish_observed=delivery.finish_aprs_observed_reply,
            render_notice=_render_notice, logger=_LOG, interval_seconds=30.0,
        )
        for address in directory.migrate_pending_aprs_registrations():
            _LOG.warning("Pending APRS request %s could not be migrated: a Directory endpoint already exists.", address)
        directory.recover_aprs_registration_notices()
        delivery.recover_aprs_observed_replies()
        self._recover_registration_work()

    def accept_message(
        self, message: dict[str, Any], stream_id: str, *, routing_candidate: bool = False,
    ) -> dict[str, object]:
        received = datetime.fromisoformat(message["received_at_utc"].replace("Z", "+00:00"))
        if received.tzinfo is None:
            raise ValueError("APRS acceptance requires timezone-aware timestamps.")
        age_seconds = (datetime.now(timezone.utc) - received).total_seconds()
        inbound = InboundTextMessage(
            gateway_id=message["gateway_id"], network="aprs",
            sender_endpoint=message["sender_endpoint"], text=message["message_text"],
        )
        classification = classify_inbound_text_message(inbound)
        candidate = (
            received >= self._enabled_at and 0 <= age_seconds <= 60
            and classification.is_valid_ehn and classification.action == "register"
        )
        with self._lock:
            saved = self.delivery.accept_aprs_message(
                message, stream_id=stream_id, registration_candidate=candidate,
                routing_candidate=routing_candidate,
            )
            errors = self._recover_registration_work()
            error = errors.get(str(saved["inbound_id"]))
            if error is not None:
                return {**saved, "registration_error": error}
        return saved

    def _recover_registration_work(self) -> dict[str, str]:
        errors: dict[str, str] = {}
        for work in self.delivery.pending_aprs_registration_work():
            inbound_id = str(work["inbound_id"])
            address = normalize_aprs_address(str(work["sender_endpoint"]))
            try:
                handled = self.registration.handle_message(
                    InboundTextMessage(
                        gateway_id=str(work["gateway_id"]), network="aprs",
                        sender_endpoint=address, text=str(work["message_text"]),
                    ),
                    received_at=datetime.fromisoformat(str(work["registration_received_at"])),
                    request_id=inbound_id, new_message=bool(work["registration_new_message"]),
                    display_name=address.split("-", 1)[0], queue_observed=self.delivery.queue_aprs_observed_reply,
                    durable=True,
                )
                if not handled:
                    raise RuntimeError("Queued registration is not a valid directed REGISTER message.")
            except RegistrationConflictError as exc:
                errors[inbound_id] = str(exc)
                self.delivery.finish_aprs_registration_work(inbound_id, error=str(exc))
                _LOG.warning("APRS registration from %s refused: %s", address, exc)
                continue
            self.delivery.finish_aprs_registration_work(inbound_id)
            self.directory.forget_registration_receipt("APRS", inbound_id)
        return errors

    def send_next_notice(self, gateway: DirectedPrivateSender, status: dict[str, Any]) -> None:
        self.notices.send_next(
            gateway, now=time.monotonic(),
            ready=status.get("connected") is True
            and status.get("message_tx_enabled") is True
            and not status.get("message_tx_block_reason"),
        )
