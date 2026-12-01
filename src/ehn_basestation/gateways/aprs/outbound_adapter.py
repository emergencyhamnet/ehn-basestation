from __future__ import annotations

import hashlib
from typing import Any

from ehn_aprs_gateway.protocol import normalize_aprs_address
from ehn_basestation.core.contracts import DeliveryResult, DirectedPrivateDeliveryRequest
from ehn_basestation.core.router import allows_messaging_mode
from ehn_basestation.directory.delivery_store import DeliveryStore
from ehn_basestation.directory.aprs_delivery import APRSRoutingControl
from ehn_basestation.directory.directory_store import DirectoryStore
from ehn_basestation.directory.registration import RegistrationConflictError, RegistrationResolver
from ehn_basestation.gateways.aprs.api_client import APRSGatewayAPIClient, APRSGatewayAPIError


class APRSOutboundAdapter:
    def __init__(
        self, client: APRSGatewayAPIClient, *, gateway_id: str = "aprs-rf-gateway",
        delivery_store: DeliveryStore | None = None, directory_store: DirectoryStore | None = None,
        routing_control: APRSRoutingControl | None = None,
    ) -> None:
        self.client = client
        self.gateway_id = gateway_id
        self.delivery_store = delivery_store
        self.routing_control = routing_control
        self.resolver = (
            RegistrationResolver(directory_store, network="APRS", normalize_address=normalize_aprs_address)
            if directory_store is not None else None
        )

    @property
    def supported_networks(self) -> set[str]:
        return {"aprs"}

    def get_status(self) -> dict[str, Any]:
        return self.client.get_details()

    def list_inbound_events(self, *, limit: int = 50, cursor: str | None = None) -> list[dict[str, Any]]:
        # RF receipt uses the durable callback; generic message forwarding is disabled.
        del limit, cursor
        return []

    def send_directed_private(self, request: DirectedPrivateDeliveryRequest) -> DeliveryResult:
        if request.metadata.get("message_class") != "system_reply":
            if self.routing_control is not None:
                with self.routing_control.lock:
                    if not self.routing_control.enabled:
                        return DeliveryResult(
                            delivery_id=request.delivery_id, gateway_id=self.gateway_id, network="aprs",
                            accepted=False, status="blocked_aprs_routing_disabled",
                            detail="APRS forwarding is not enabled.",
                        )
                    return self._queue_delivery(request)
            return self._queue_delivery(request)
        address = str(request.destination.get("native_address") or "").strip()
        text = str(request.payload.get("text") or "").strip()
        try:
            message = self.client.send_message(addressee=address, text=text)
        except APRSGatewayAPIError as exc:
            status = "rate_limited" if exc.status_code == 429 else (
                "failed" if exc.status_code in {400, 403, 409} else "uncertain"
            )
            return DeliveryResult(
                delivery_id=request.delivery_id, gateway_id=self.gateway_id, network="aprs",
                accepted=False, status=status, detail=str(exc),
            )
        return DeliveryResult(
            delivery_id=request.delivery_id, gateway_id=self.gateway_id, network="aprs",
            accepted=True, status="submitted", transport_message_id=message["outbound_id"],
        )

    def _queue_delivery(self, request: DirectedPrivateDeliveryRequest) -> DeliveryResult:
        if self.delivery_store is None or self.resolver is None:
            return DeliveryResult(
                delivery_id=request.delivery_id, gateway_id=self.gateway_id, network="aprs",
                accepted=False, status="blocked_aprs_routing_disabled", detail="APRS forwarding is not enabled.",
            )
        address = str(request.destination.get("native_address") or "").strip()
        target = str(request.metadata.get("target_user_id") or "").strip()
        sender = str(request.metadata.get("source_user_id") or "system").strip()
        scope = str(request.metadata.get("conversation_scope") or "single").strip()
        source_network = str(request.metadata.get("source_network") or "unknown").strip()
        source_gateway = str(request.metadata.get("source_gateway_id") or "unknown").strip()
        event_id = str(request.metadata.get("source_event_id") or request.delivery_id).strip()
        if not target or not event_id:
            return DeliveryResult(
                delivery_id=request.delivery_id, gateway_id=self.gateway_id, network="aprs",
                accepted=False, status="blocked_invalid_aprs", detail="APRS delivery requires a recipient and event ID.",
            )
        try:
            resolved = self.resolver.find_eligible_user(address)
            if resolved is None or resolved[0].user.user_id != target or not allows_messaging_mode(resolved[0], scope):
                raise ValueError("APRS recipient is not uniquely eligible for this message.")
            record = self.delivery_store.enqueue_aprs_delivery(
                source_event_id=f"{source_network}:{source_gateway}:{hashlib.sha256(event_id.encode('utf-8')).hexdigest()}",
                sender_user_id=sender, target_user_id=target, addressee=address,
                message_text=str(request.payload.get("text") or ""), conversation_scope=scope,
            )
        except (ValueError, RegistrationConflictError) as exc:
            return DeliveryResult(
                delivery_id=request.delivery_id, gateway_id=self.gateway_id, network="aprs",
                accepted=False, status="blocked_invalid_aprs", detail=str(exc),
            )
        return DeliveryResult(
            delivery_id=request.delivery_id, gateway_id=self.gateway_id, network="aprs",
            accepted=True, status="accepted_but_queued",
            detail="APRS delivery queued; awaiting submission and acknowledgement.",
            transport_message_id=str(record["delivery_id"]),
        )
