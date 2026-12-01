from __future__ import annotations

from collections import deque
import json
import logging
import re
from threading import RLock
from typing import Any
from collections.abc import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen


_LOG = logging.getLogger(__name__)


class APRSGatewayAPIError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class APRSGatewayAPIClient:
    def __init__(
        self, base_url: str, *, timeout_seconds: float = 2.0,
        accept_message: Callable[[dict[str, Any], str], dict[str, object]] | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/") + "/"
        self._timeout_seconds = timeout_seconds
        self._lock = RLock()
        self._activity_cursor: str | None = None
        self._events: deque[dict[str, Any]] = deque(maxlen=500)
        self._directed_messages: deque[dict[str, Any]] = deque(maxlen=500)
        self._accept_message = accept_message
        self._stream_id: str | None = None

    def get_details(self) -> dict[str, Any]:
        with self._lock:
            status = self._get_json("api/v1/status")
            self._validate_version(status, "status")
            if (
                not isinstance(status.get("gateway_id"), str)
                or not isinstance(status.get("receiver_status"), str)
                or not isinstance(status.get("connected"), bool)
                or not isinstance(status.get("position_beacon_enabled"), bool)
            ):
                raise APRSGatewayAPIError("APRS Gateway status response is missing required status fields.")

            activity = self._get_activity_page(
                self._activity_cursor if self._activity_cursor is not None or self._accept_message is None else "0"
            )
            stream_id = activity.get("stream_id")
            if self._stream_id is not None and stream_id != self._stream_id:
                activity = self._get_activity_page("0")
                stream_id = activity.get("stream_id")
            positions = activity["positions"]
            cursor_expired = activity.get("cursor_expired") is True or (
                self._stream_id is not None and stream_id != self._stream_id
            )
            new_events = list(activity["events"])
            new_messages = list(activity.get("directed_messages", []))
            cursor = self._activity_cursor
            pages = 1
            while activity["has_more"] and pages < 5:
                next_cursor = activity["next_cursor"]
                if next_cursor == cursor:
                    raise APRSGatewayAPIError("APRS Gateway activity cursor did not advance.")
                cursor = next_cursor
                activity = self._get_activity_page(cursor)
                if activity.get("stream_id") != stream_id:
                    raise APRSGatewayAPIError("APRS Gateway restarted while reading activity; retrying is required.")
                positions = activity["positions"]
                page_cursor_expired = activity.get("cursor_expired") is True
                if page_cursor_expired:
                    cursor_expired = True
                    new_events = list(activity["events"])
                    new_messages = list(activity.get("directed_messages", []))
                else:
                    new_events.extend(activity["events"])
                    new_messages.extend(activity.get("directed_messages", []))
                pages += 1

            if self._accept_message is not None:
                if not isinstance(stream_id, str) or not stream_id:
                    raise APRSGatewayAPIError("APRS durable acceptance requires a gateway stream identifier.")
                accepted = []
                for message in new_messages:
                    saved = {**message, **self._accept_message(message, stream_id)}
                    if (
                        status.get("auto_ack_enabled") is True
                        and saved.get("durably_accepted") is True
                        and saved.get("acceptance_status") in {"accepted", "duplicate"}
                        and saved.get("message_id")
                    ):
                        self._acknowledge(saved, stream_id)
                    accepted.append(saved)
                new_messages = accepted
            self._activity_cursor = activity["next_cursor"]
            self._stream_id = stream_id
            if cursor_expired:
                self._events.clear()
                self._directed_messages.clear()
            self._events.extend(new_events)
            self._directed_messages.extend(new_messages)
            return {
                **status,
                "enabled": True,
                "status": status.get("receiver_status", "unknown"),
                "connected": status.get("connected") is True,
                "read_only": status.get("read_only") is not False,
                "activity_available": activity["activity_available"],
                "positions": positions,
                "events": list(self._events),
                "directed_messages": list(self._directed_messages),
                "directed_messages_available": "directed_messages" in activity,
                "next_cursor": self._activity_cursor,
                "activity_cursor_expired": cursor_expired,
                "activity_has_more": activity["has_more"],
            }

    def _acknowledge(self, message: dict[str, Any], stream_id: str) -> None:
        try:
            result = self._request_json(
                "api/v1/acknowledgements", method="POST",
                body={"stream_id": stream_id, "event_id": message["event_id"]},
            )
            self._validate_version(result, "acknowledgement")
            status = result.get("ack_status")
            if status not in ("sent_to_modem", "rate_limited", "expired"):
                raise APRSGatewayAPIError("APRS Gateway returned an unknown acknowledgement status.")
            message["ack_status"] = status
        except APRSGatewayAPIError as exc:
            message["ack_status"] = "request_failed"
            _LOG.warning("Could not confirm APRS ACK for observation %s: %s", message["event_id"], exc)

    def _get_activity_page(self, cursor: str | None) -> dict[str, Any]:
        path = "api/v1/activity?limit=100"
        if cursor is not None:
            path += f"&cursor={cursor}"
        activity = self._get_json(path)
        self._validate_version(activity, "activity")
        positions = activity.get("positions")
        events = activity.get("events")
        next_cursor = activity.get("next_cursor")
        messages = activity.get("directed_messages", [])
        if (
            not isinstance(activity.get("activity_available"), bool)
            or not isinstance(positions, list)
            or not isinstance(events, list)
            or not isinstance(next_cursor, str)
            or not next_cursor.isdecimal()
            or not isinstance(activity.get("has_more"), bool)
            or not isinstance(messages, list)
            or any(
                not isinstance(message, dict) or message.get("disposition") != "ehn_directed"
                for message in messages
            )
        ):
            raise APRSGatewayAPIError(
                "APRS Gateway activity response is missing valid activity, event, or cursor fields."
            )
        return activity

    def send_message(self, *, addressee: str, text: str) -> dict[str, Any]:
        payload = self._request_json(
            "api/v1/messages", method="POST", body={"addressee": addressee, "text": text},
        )
        self._validate_version(payload, "message send")
        message = payload.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("outbound_id"), str):
            raise APRSGatewayAPIError("APRS Gateway message response is missing the outbound message.")
        return message

    def list_outbound_messages(self) -> list[dict[str, Any]]:
        payload = self._get_json("api/v1/messages")
        self._validate_version(payload, "messages")
        messages = payload.get("messages")
        if not isinstance(messages, list) or any(not isinstance(item, dict) for item in messages):
            raise APRSGatewayAPIError("APRS Gateway messages response is missing the message list.")
        return messages

    def get_outbound_message(self, outbound_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"[0-9a-f]{32}", outbound_id):
            raise ValueError("Invalid APRS outbound message ID.")
        payload = self._get_json(f"api/v1/messages/{outbound_id}")
        self._validate_version(payload, "message lookup")
        message = payload.get("message")
        source = payload.get("source")
        if (
            source not in {"live", "history"}
            or (message is not None and (
                not isinstance(message, dict) or message.get("outbound_id") != outbound_id
                or not isinstance(message.get("status"), str)
            ))
            or (source == "live" and message is None)
            or (source == "history" and (
                "recording_error" not in payload
                or (payload["recording_error"] is not None and not isinstance(payload["recording_error"], str))
            ))
        ):
            raise APRSGatewayAPIError("APRS Gateway returned an invalid message lookup response.")
        return payload

    def _get_json(self, path: str) -> dict[str, Any]:
        return self._request_json(path)

    def _request_json(
        self, path: str, *, method: str = "GET", body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = urljoin(self._base_url, path)
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        http_request = Request(url, data=data, headers=headers, method=method)
        try:
            with urlopen(http_request, timeout=self._timeout_seconds) as response:
                body_bytes = response.read()
        except HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", errors="replace").strip()
            finally:
                exc.close()
            try:
                parsed = json.loads(detail)
                if isinstance(parsed, dict) and isinstance(parsed.get("error"), str):
                    detail = parsed["error"]
            except json.JSONDecodeError:
                pass
            suffix = f": {detail}" if detail else ""
            raise APRSGatewayAPIError(
                f"APRS Gateway API returned HTTP {exc.code}{suffix}", status_code=exc.code,
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise APRSGatewayAPIError(f"Could not reach APRS Gateway API at {url}: {exc}") from exc
        try:
            payload = json.loads(body_bytes)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise APRSGatewayAPIError(f"APRS Gateway API returned invalid JSON at {url}.") from exc
        if not isinstance(payload, dict):
            raise APRSGatewayAPIError(f"APRS Gateway API returned a non-object JSON payload at {url}.")
        return payload

    @staticmethod
    def _validate_version(payload: dict[str, Any], endpoint: str) -> None:
        if type(payload.get("api_version")) is not int or payload["api_version"] != 1:
            raise APRSGatewayAPIError(
                f"APRS Gateway {endpoint} response has an unsupported API version."
            )
