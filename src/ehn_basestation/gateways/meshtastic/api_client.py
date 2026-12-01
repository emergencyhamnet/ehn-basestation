from __future__ import annotations

import base64
import json
import logging
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


_LOG = logging.getLogger(__name__)


class MeshtasticGatewayError(RuntimeError):
    pass


class RemoteMeshtasticBroker:
    def __init__(self, base_url: str, *, gateway_id: str, display_name: str, timeout: float = 3.0) -> None:
        self._base_url = base_url.rstrip("/")
        self.gateway_id = gateway_id
        self.display_name = display_name
        self._timeout = timeout
        self._opener = build_opener(ProxyHandler({}))

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def _request(self, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = Request(
            self._base_url + path, data=data,
            headers={"Content-Type": "application/json", "X-EHN-Gateway-ID": self.gateway_id},
        )
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise MeshtasticGatewayError("Meshtastic gateway response is too large.")
            payload = json.loads(raw)
        except HTTPError as exc:
            exc.close()
            raise MeshtasticGatewayError(f"Meshtastic gateway returned HTTP {exc.code}.") from exc
        except (URLError, OSError, ValueError) as exc:
            raise MeshtasticGatewayError(f"Meshtastic gateway request failed: {exc}") from exc
        if not isinstance(payload, dict):
            raise MeshtasticGatewayError("Meshtastic gateway returned an invalid response.")
        if payload.get("gateway_id") != self.gateway_id:
            raise MeshtasticGatewayError("Meshtastic gateway ID does not match the configured gateway.")
        return payload

    def get_status(self) -> dict[str, Any]:
        try:
            response = self._request("/status")
            gateway, inbox = response.get("gateway"), response.get("inbox")
            if not isinstance(gateway, dict) or not isinstance(inbox, dict):
                raise MeshtasticGatewayError("Meshtastic gateway status is invalid.")
            if gateway.get("gateway_id") != self.gateway_id:
                raise MeshtasticGatewayError("Meshtastic gateway ID does not match the configured gateway.")
            if not isinstance(gateway.get("connected"), bool):
                raise MeshtasticGatewayError("Meshtastic gateway connection status is invalid.")
            return {**gateway, "inbox": inbox}
        except MeshtasticGatewayError as exc:
            _LOG.warning("%s", exc)
            return {
                "gateway_id": self.gateway_id, "display_name": self.display_name,
                "connected": False, "status": "unavailable", "error": str(exc),
            }

    def get_details(self) -> dict[str, Any]:
        try:
            value = self._request("/details").get("details")
            if not isinstance(value, dict):
                raise MeshtasticGatewayError("Meshtastic gateway details are invalid.")
            return value
        except MeshtasticGatewayError as exc:
            _LOG.warning("%s", exc)
            return {"runtime": {"connected": False, "status": "unavailable", "error": str(exc)}, "observed_nodes": []}

    def list_events(self, *, limit: int = 50) -> list[dict[str, Any]]:
        try:
            events = self._request("/events").get("events")
            if not isinstance(events, list) or any(not isinstance(item, dict) for item in events):
                raise MeshtasticGatewayError("Meshtastic event history is invalid.")
            return events[-max(1, int(limit)):]
        except MeshtasticGatewayError as exc:
            _LOG.warning("%s", exc)
            return []

    def drain_inbound_events(self, *, limit: int = 50) -> list[dict[str, Any]]:
        events = self._request(f"/inbox?limit={max(1, min(int(limit), 100))}").get("events")
        if not isinstance(events, list) or any(
            not isinstance(event, dict) or not isinstance(event.get("inbox_id"), str)
            for event in events
        ):
            raise MeshtasticGatewayError("Meshtastic inbox response is invalid.")
        return events

    def acknowledge_inbound_event(self, event: dict[str, Any]) -> None:
        result = self._request("/inbox/ack", {"inbox_id": event["inbox_id"]})
        if result.get("acknowledged") is not True:
            raise MeshtasticGatewayError("Meshtastic inbox acknowledgement failed.")

    def send_text(
        self, *, text: str, destination_id: str = "^all",
        channel_index: int | None = None, want_ack: bool = False,
    ) -> dict[str, Any]:
        try:
            result = self._request("/send", {
                "text": text, "destination_id": destination_id,
                "channel_index": channel_index, "want_ack": want_ack,
            })
            if not isinstance(result.get("accepted"), bool) or not isinstance(result.get("status"), str):
                raise MeshtasticGatewayError("Meshtastic send response is invalid.")
            return result
        except MeshtasticGatewayError as exc:
            _LOG.warning("%s", exc)
            return {"accepted": False, "status": "timeout", "detail": f"Send outcome uncertain: {exc}"}

    def send_telemetry(self, *, packets: list[tuple[str, Any]], channel_index: int) -> dict[str, Any]:
        body = {
            "channel_index": channel_index,
            "packets": [
                {"kind": kind, "payload": base64.b64encode(packet.SerializeToString()).decode("ascii")}
                for kind, packet in packets
            ],
        }
        try:
            result = self._request("/telemetry", body)
            if not isinstance(result.get("accepted"), bool) or not isinstance(result.get("status"), str):
                raise MeshtasticGatewayError("Meshtastic telemetry response is invalid.")
            return result
        except MeshtasticGatewayError as exc:
            _LOG.warning("%s", exc)
            return {"accepted": False, "status": "failed", "packets": [], "detail": f"Telemetry outcome uncertain; do not retry automatically: {exc}"}
