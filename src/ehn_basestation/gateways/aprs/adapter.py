from __future__ import annotations

from typing import Any

from ehn_basestation.core.contracts import DeliveryResult, DirectedPrivateDeliveryRequest
from ehn_basestation.gateways.aprs.gateway import APRSISGateway


class APRSGatewayAdapter:
    def __init__(self, gateway: APRSISGateway) -> None:
        self.gateway = gateway

    @property
    def gateway_id(self) -> str:
        return self.gateway.gateway_id

    @property
    def supported_networks(self) -> set[str]:
        return {"aprs"}

    def get_status(self) -> dict[str, Any]:
        return self.gateway.get_status()

    def list_inbound_events(
        self,
        *,
        limit: int = 50,
        cursor: str | None = None,
    ) -> list[dict[str, Any]]:
        del limit, cursor
        return []

    def send_directed_private(self, request: DirectedPrivateDeliveryRequest) -> DeliveryResult:
        return DeliveryResult(
            delivery_id=request.delivery_id,
            gateway_id=self.gateway_id,
            network="aprs",
            accepted=False,
            status="read_only",
            detail="This APRS-IS gateway receives positions only.",
        )
