from __future__ import annotations

from typing import Any

from ehn_basestation.core.contracts import GatewayAdapter


class GatewayRegistry:
    def __init__(self) -> None:
        self._providers: dict[str, GatewayAdapter] = {}
        self._nonroutable: set[str] = set()

    def register(self, provider: GatewayAdapter, *, routable: bool = True) -> None:
        self._providers[provider.gateway_id] = provider
        if routable:
            self._nonroutable.discard(provider.gateway_id)
        else:
            self._nonroutable.add(provider.gateway_id)

    def get_gateway(self, gateway_id: str) -> GatewayAdapter | None:
        return self._providers.get(str(gateway_id or "").strip())

    def set_routable(self, gateway_id: str, routable: bool) -> None:
        if gateway_id not in self._providers:
            raise ValueError(f"Unknown gateway ID: {gateway_id}")
        if routable:
            self._nonroutable.discard(gateway_id)
        else:
            self._nonroutable.add(gateway_id)

    def list_providers(self) -> list[GatewayAdapter]:
        return [provider for gateway_id, provider in self._providers.items() if gateway_id not in self._nonroutable]

    def list_gateways(self) -> list[dict[str, Any]]:
        gateways = [provider.get_status() for provider in self.list_providers()]
        gateways.sort(key=lambda item: str(item.get("gateway_id") or ""))
        return gateways

    def find_provider_for_network(self, network: str) -> GatewayAdapter | None:
        normalized = str(network or "").strip().lower()
        if not normalized:
            return None
        for provider in self.list_providers():
            if normalized in provider.supported_networks:
                return provider
        return None
