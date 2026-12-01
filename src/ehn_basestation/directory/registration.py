from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
import logging
import sqlite3
from uuid import uuid4

from ehn_basestation.core.contracts import DirectedPrivateDeliveryRequest, DirectedPrivateSender
from ehn_basestation.core.message_policy import InboundTextMessage, classify_inbound_text_message
from ehn_basestation.core.presence import parse_presence_timestamp
from ehn_basestation.directory.delivery_store import DeliveryStore
from ehn_basestation.directory.directory_store import (
    AmbiguousEndpointError,
    DirectoryStore,
    EndpointRecord,
    LocalUserEntry,
    RegistrationConflictError,
)

_LOG = logging.getLogger(__name__)

class RegistrationResolver:
    def __init__(
        self,
        directory: DirectoryStore,
        *,
        network: str,
        normalize_address: Callable[[str], str],
    ) -> None:
        self.directory = directory
        self.network = network.strip().upper()
        if not self.network:
            raise ValueError("Registration requires a network.")
        self.normalize_address = normalize_address

    def find_eligible_user(
        self, address: str, *, _connection: sqlite3.Connection | None = None,
    ) -> tuple[LocalUserEntry, EndpointRecord] | None:
        normalized = self.normalize_address(address)
        try:
            entry = self.directory.find_user_by_endpoint(
                network=self.network, native_address=normalized, require_unique=True, _connection=_connection,
            )
        except AmbiguousEndpointError as exc:
            raise RegistrationConflictError(
                f"{self.network} address must have exactly one Directory endpoint."
            ) from exc
        if entry is None:
            return None
        endpoints = [
            endpoint for endpoint in entry.endpoints
            if endpoint.network.upper() == self.network
            and self.normalize_address(endpoint.native_address) == normalized
        ]
        if len(endpoints) != 1:
            raise RegistrationConflictError(
                f"{self.network} address must have exactly one Directory endpoint."
            )
        if (
            entry.user.status in {"pending", "rejected"}
            and self.directory.is_pending_registration_user(
                self.network, normalized, entry.user.user_id, _connection=_connection,
            )
        ):
            return None
        if (
            entry.user.status not in {"active", "observed"}
            or entry.identity.status not in {"active", "observed"}
            or not endpoints[0].enabled
        ):
            raise RegistrationConflictError("The matching Directory endpoint is not eligible and enabled.")
        return entry, endpoints[0]


class RegistrationService:
    def __init__(
        self, directory: DirectoryStore, delivery: DeliveryStore, *, station_id: str,
        resolver: RegistrationResolver,
    ) -> None:
        self.directory = directory
        self.delivery = delivery
        self.station_id = station_id
        self.resolver = resolver

    def request(
        self, address: str, *, received_at: datetime, request_id: str, new_message: bool,
        display_name: str, queue_observed: Callable[[str, str], None],
        durable: bool = False,
    ) -> None:
        address = self.resolver.normalize_address(address)

        def decide(connection: sqlite3.Connection | None) -> tuple[str, str | None, str | None]:
            matched = self.resolver.find_eligible_user(address, _connection=connection)
            if matched is None:
                self.directory.request_registration(
                    self.resolver.network, address, display_name=display_name,
                    received_at=received_at, new_message=new_message, request_id=request_id,
                    _connection=connection,
                )
                return "pending", None, None
            entry, endpoint = matched
            return "observed", entry.user.user_id, endpoint.endpoint_id

        outcome, user_id, endpoint_id = (
            self.directory.apply_registration_receipt(self.resolver.network, request_id, decide)
            if durable else decide(None)
        )
        if outcome == "pending":
            return
        if outcome != "observed" or user_id is None or endpoint_id is None:
            raise RuntimeError("Invalid persisted registration decision.")
        if new_message:
            queue_observed(request_id, user_id)
        previous = self.delivery.get_user_presence(user_id)
        previous_at = parse_presence_timestamp(previous.last_seen_at) if previous is not None else None
        if previous is not None and previous_at is None:
            _LOG.warning(
                "Cannot compare prior presence timestamp for user %s; preserving existing presence.", user_id,
            )
            return
        if previous_at is None or received_at > previous_at:
            self.delivery.upsert_user_presence(
                user_id=user_id, last_seen_station_id=self.station_id,
                last_seen_via_network=self.resolver.network.lower(), last_seen_at=received_at.isoformat(),
                last_seen_endpoint_id=endpoint_id, presence_state="registered",
                presence_evidence="register",
            )

    def handle_message(
        self, message: InboundTextMessage, *, received_at: datetime, request_id: str,
        new_message: bool, display_name: str, queue_observed: Callable[[str, str], None],
        durable: bool = False,
    ) -> bool:
        classification = classify_inbound_text_message(message)
        if (
            classification.action != "register"
            or not classification.is_valid_ehn
            or message.is_ehn_group_channel
            or classification.network.upper() != self.resolver.network
        ):
            return False
        self.request(
            classification.sender_endpoint, received_at=received_at, request_id=request_id,
            new_message=new_message, display_name=display_name, queue_observed=queue_observed, durable=durable,
        )
        return True


class RegistrationNoticeDispatcher:
    def __init__(
        self, directory: DirectoryStore, resolver: RegistrationResolver, *,
        claim_observed: Callable[[], tuple[str, str, str] | None],
        finish_observed: Callable[[str, str, str], None],
        render_notice: Callable[[str, str | None, str], str],
        logger: logging.Logger, interval_seconds: float,
    ) -> None:
        self.directory = directory
        self.resolver = resolver
        self.claim_observed = claim_observed
        self.finish_observed = finish_observed
        self.render_notice = render_notice
        self.logger = logger
        self.interval_seconds = interval_seconds
        self.next_notice_at = 0.0

    def send_next(self, gateway: DirectedPrivateSender, *, now: float, ready: bool) -> None:
        if not ready or now < self.next_notice_at:
            return
        network = self.resolver.network
        observed = self.claim_observed()
        name: str | None = None
        if observed is not None:
            inbound_id, address, user_id = observed
            kind = "observed"
            finish: Callable[[str, str], None] = (
                lambda state, detail: self.finish_observed(inbound_id, state, detail)
            )
            try:
                matched = self.resolver.find_eligible_user(address)
                if matched is None or matched[0].user.user_id != user_id:
                    raise RegistrationConflictError(f"Directory user for the {network} address has changed.")
            except RegistrationConflictError as exc:
                finish("failed", str(exc))
                self.logger.warning("%s observed reply to %s: %s", network, address, exc)
                return
            name = matched[0].user.display_name
        else:
            notice = self.directory.claim_registration_notice(network)
            if notice is None:
                return
            address, kind = notice
            finish = lambda state, detail: self.directory.finish_registration_notice(network, address, state, detail)
            if kind == "approved":
                name = self.directory.registration_display_name(network, address)
                if name is None:
                    detail = "Approved registration has no matching Directory user."
                    finish("failed", detail)
                    self.logger.warning("%s registration reply to %s: %s", network, address, detail)
                    return
        try:
            text = self.render_notice(kind, name, address)
        except ValueError as exc:
            finish("failed", str(exc))
            self.logger.warning("%s registration reply to %s: %s", network, address, exc)
            return
        self.next_notice_at = now + self.interval_seconds
        result = gateway.send_directed_private(DirectedPrivateDeliveryRequest(
            delivery_id=f"registration-{uuid4().hex}",
            destination={"native_address": address},
            payload={"text": text},
            metadata={"message_class": "system_reply"},
        ))
        if result.accepted and result.transport_message_id:
            finish("submitted", result.transport_message_id)
        else:
            state = "queued" if not result.accepted and result.status == "rate_limited" else (
                "failed" if not result.accepted and result.status == "failed" else "uncertain"
            )
            detail = result.detail or (
                "Gateway accepted the reply without a transport message ID." if result.accepted else result.status
            )
            finish(state, detail)
            self.logger.warning("%s registration reply to %s: %s", network, address, detail)
