from __future__ import annotations

import logging
import time
from threading import Lock, RLock
from typing import Any

from ehn_aprs_gateway.protocol import normalize_aprs_address
from ehn_basestation.core.message_policy import prepare_ham_plaintext
from ehn_basestation.core.router import allows_messaging_mode
from ehn_basestation.directory.delivery_store import DeliveryStore
from ehn_basestation.directory.directory_store import DirectoryStore
from ehn_basestation.directory.registration import RegistrationConflictError, RegistrationResolver
from ehn_basestation.gateways.aprs.api_client import APRSGatewayAPIClient, APRSGatewayAPIError
from ehn_basestation.gateways.registry import GatewayRegistry


_LOG = logging.getLogger(__name__)
_TERMINAL = {"acked", "rejected", "no_ack", "failed", "cancelled"}


class APRSRoutingControl:
    def __init__(
        self, delivery: DeliveryStore, registry: GatewayRegistry, *, gateway_id: str, default_enabled: bool,
    ) -> None:
        self.delivery = delivery
        self.registry = registry
        self.gateway_id = gateway_id
        self.lock = RLock()
        saved = delivery.get_aprs_routing_enabled()
        self._enabled = default_enabled if saved is None else saved
        self.delivery.ensure_aprs_routing_window(self._enabled)

    @property
    def enabled(self) -> bool:
        with self.lock:
            return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        with self.lock:
            if self.registry.get_gateway(self.gateway_id) is None:
                raise RuntimeError("APRS routing gateway is not registered.")
            self.delivery.set_aprs_routing_enabled(enabled)
            self.registry.set_routable(self.gateway_id, enabled)
            self._enabled = enabled

    def poll(self, dispatcher: APRSDeliveryDispatcher, status: dict[str, Any]) -> None:
        with self.lock:
            dispatcher.poll(status, submit_enabled=self._enabled)


class APRSDeliveryDispatcher:
    def __init__(
        self, delivery: DeliveryStore, directory: DirectoryStore, client: APRSGatewayAPIClient,
    ) -> None:
        self.delivery = delivery
        self.client = client
        self.resolver = RegistrationResolver(directory, network="APRS", normalize_address=normalize_aprs_address)
        self._lock = Lock()
        self._next_submission = 0.0
        self.delivery.recover_aprs_outbound_submissions()

    def poll(self, status: dict[str, Any], *, submit_enabled: bool = True) -> None:
        with self._lock:
            self._reconcile()
            if (
                not submit_enabled
                or status.get("connected") is not True
                or status.get("message_tx_enabled") is not True
                or status.get("message_tx_block_reason")
                or time.monotonic() < self._next_submission
            ):
                return
            item = self.delivery.claim_aprs_outbound_delivery()
            if item is None:
                return
            self._submit(item)

    def _reconcile(self) -> None:
        for item in self.delivery.list_aprs_outbound_deliveries():
            if item["state"] != "submitted":
                continue
            delivery_id = str(item["delivery_id"])
            outbound_id = str(item["gateway_message_id"] or "")
            try:
                result = self.client.get_outbound_message(outbound_id)
            except APRSGatewayAPIError as exc:
                _LOG.warning("Could not reconcile APRS delivery %s: %s", delivery_id, exc)
                continue
            message = result["message"]
            state = message.get("status") if isinstance(message, dict) else None
            if state in _TERMINAL:
                self.delivery.update_aprs_outbound_delivery(
                    delivery_id, expected_state="submitted", state=state,
                    detail=str(message.get("error") or "") or None,
                )
            elif result["source"] == "history":
                if result.get("recording_error"):
                    _LOG.warning("APRS delivery %s history is incomplete: %s", delivery_id, result["recording_error"])
                    continue
                if state not in {None, "sending", "sent_to_modem"}:
                    _LOG.error("APRS delivery %s has unknown historical status %r.", delivery_id, state)
                    continue
                self.delivery.update_aprs_outbound_delivery(
                    delivery_id, expected_state="submitted", state="queued",
                    detail="Gateway no longer has an active retry; resend may duplicate delivery.",
                )
            elif state not in {"sending", "sent_to_modem"}:
                _LOG.error("APRS delivery %s has unknown gateway status %r.", delivery_id, state)

    def _submit(self, item: dict[str, object]) -> None:
        delivery_id = str(item["delivery_id"])
        address = str(item["addressee"])
        text = str(item["message_text"])
        try:
            resolved = self.resolver.find_eligible_user(address)
        except RegistrationConflictError as exc:
            self.delivery.update_aprs_outbound_delivery(
                delivery_id, expected_state="submitting", state="failed", detail=str(exc),
            )
            return
        if (
            resolved is None or resolved[0].user.user_id != item["target_user_id"]
            or not allows_messaging_mode(resolved[0], str(item["conversation_scope"]))
        ):
            self.delivery.update_aprs_outbound_delivery(
                delivery_id, expected_state="submitting", state="failed",
                detail="APRS recipient is no longer uniquely eligible for this message.",
            )
            return
        plaintext = prepare_ham_plaintext(network="aprs", text=text)
        if not plaintext.accepted or plaintext.rendered_text is None:
            self.delivery.update_aprs_outbound_delivery(
                delivery_id, expected_state="submitting", state="failed",
                detail=f"APRS plaintext policy rejected the message: {plaintext.reason}.",
            )
            return
        try:
            message = self.client.send_message(addressee=address, text=plaintext.rendered_text)
        except APRSGatewayAPIError as exc:
            state = "queued" if exc.status_code in {403, 409, 429} else (
                "failed" if exc.status_code == 400 else "uncertain"
            )
            self.delivery.update_aprs_outbound_delivery(
                delivery_id, expected_state="submitting", state=state, detail=str(exc),
            )
            self._next_submission = time.monotonic() + 30.0
            _LOG.warning("APRS delivery %s: %s", delivery_id, exc)
            return
        self.delivery.update_aprs_outbound_delivery(
            delivery_id, expected_state="submitting", state="submitted",
            gateway_message_id=message["outbound_id"], detail="Submitted to APRS Gateway; awaiting ACK.",
        )
        self._next_submission = time.monotonic() + 30.0
