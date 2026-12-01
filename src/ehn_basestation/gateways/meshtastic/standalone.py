from __future__ import annotations

import argparse
import base64
import binascii
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
import signal
import sqlite3
import threading
from typing import Any
from urllib.parse import parse_qs, urlsplit

from ehn_basestation.app.settings import BasestationSettings, load_env_file
from ehn_basestation.gateways.meshtastic.broker import MeshtasticGatewayBroker
from ehn_basestation.gateways.meshtastic.inbox import MeshtasticInbox


_LOG = logging.getLogger(__name__)
_MAX_BODY = 128 * 1024


class MeshtasticGatewayServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], broker: MeshtasticGatewayBroker, inbox: MeshtasticInbox) -> None:
        if address[0] != "127.0.0.1":
            raise ValueError("Meshtastic gateway must bind to 127.0.0.1.")
        self.broker = broker
        self.inbox = inbox
        super().__init__(address, MeshtasticHandler)


class MeshtasticHandler(BaseHTTPRequestHandler):
    server: MeshtasticGatewayServer

    def log_message(self, format: str, *args: Any) -> None:
        _LOG.debug("Meshtastic gateway HTTP: " + format, *args)

    def _respond(self, status: HTTPStatus, body: dict[str, Any]) -> None:
        encoded = json.dumps(
            {"gateway_id": self.server.broker.gateway_id, **body}, separators=(",", ":"),
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _read_json(self) -> dict[str, Any]:
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Content-Type must be application/json.")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= _MAX_BODY:
            raise ValueError("Invalid request length.")
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise ValueError("Request body must be an object.")
        return data

    def do_GET(self) -> None:
        if self.headers.get("Host", "").split(":")[0] != "127.0.0.1":
            self._respond(HTTPStatus.BAD_REQUEST, {"error": "Invalid Host header."})
            return
        parsed = urlsplit(self.path)
        try:
            if parsed.path == "/status":
                result = {"gateway": self.server.broker.get_status(), "inbox": self.server.inbox.get_status()}
            elif parsed.path == "/details":
                result = {"details": self.server.broker.get_details()}
            elif parsed.path == "/events":
                result = {"events": self.server.broker.list_events(limit=50)}
            elif parsed.path == "/inbox":
                query = parse_qs(parsed.query)
                limit = int(query.get("limit", ["50"])[0])
                result = {"events": self.server.inbox.list_pending(limit=limit)}
            else:
                self._respond(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint."})
                return
            self._respond(HTTPStatus.OK, result)
        except ValueError as exc:
            self._respond(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except (OSError, sqlite3.Error) as exc:
            _LOG.exception("Meshtastic gateway read failed")
            self._respond(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def do_POST(self) -> None:
        if self.headers.get("Host", "").split(":")[0] != "127.0.0.1" or self.headers.get("Origin"):
            self._respond(HTTPStatus.BAD_REQUEST, {"error": "Invalid request origin."})
            return
        if self.headers.get("X-EHN-Gateway-ID") != self.server.broker.gateway_id:
            self._respond(HTTPStatus.CONFLICT, {"error": "Gateway ID does not match."})
            return
        try:
            body = self._read_json()
            if self.path == "/inbox/ack":
                event_id = body.get("inbox_id")
                if not isinstance(event_id, str) or not event_id:
                    raise ValueError("inbox_id is required.")
                self.server.inbox.acknowledge(event_id)
                result = {"acknowledged": True}
            elif self.path == "/send":
                text = body.get("text")
                destination = body.get("destination_id")
                channel = body.get("channel_index")
                want_ack = body.get("want_ack")
                if not isinstance(text, str) or not isinstance(destination, str) or not isinstance(want_ack, bool):
                    raise ValueError("Invalid text message.")
                if channel is not None and (isinstance(channel, bool) or not isinstance(channel, int) or not 0 <= channel <= 7):
                    raise ValueError("Invalid channel index.")
                result = self.server.broker.send_text(
                    text=text, destination_id=destination, channel_index=channel, want_ack=want_ack,
                )
            elif self.path == "/telemetry":
                result = self._send_telemetry(body)
            else:
                self._respond(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint."})
                return
            self._respond(HTTPStatus.OK, result)
        except (ValueError, UnicodeDecodeError, binascii.Error) as exc:
            self._respond(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except (OSError, sqlite3.Error) as exc:
            _LOG.exception("Meshtastic gateway request failed")
            self._respond(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def _send_telemetry(self, body: dict[str, Any]) -> dict[str, Any]:
        from google.protobuf.message import DecodeError
        from meshtastic.protobuf.telemetry_pb2 import Telemetry

        channel = body.get("channel_index")
        packets = body.get("packets")
        if isinstance(channel, bool) or not isinstance(channel, int) or not 0 <= channel <= 7:
            raise ValueError("Invalid telemetry channel.")
        if not isinstance(packets, list) or not 1 <= len(packets) <= 2:
            raise ValueError("Invalid telemetry packets.")
        decoded = []
        for item in packets:
            if not isinstance(item, dict) or item.get("kind") not in {"environment", "power"} or not isinstance(item.get("payload"), str):
                raise ValueError("Invalid telemetry packet.")
            try:
                packet = Telemetry.FromString(base64.b64decode(item["payload"], validate=True))
            except DecodeError as exc:
                raise ValueError("Invalid telemetry protobuf.") from exc
            if packet.WhichOneof("variant") != f"{item['kind']}_metrics":
                raise ValueError("Telemetry packet kind does not match its payload.")
            decoded.append((item["kind"], packet))
        return self.server.broker.send_telemetry(packets=decoded, channel_index=channel)


def main() -> int:
    parser = argparse.ArgumentParser(description="Standalone loopback Meshtastic gateway.")
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--inbox", type=Path, required=True)
    parser.add_argument("--port", type=int, default=18097)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    load_env_file(args.env_file)
    settings = BasestationSettings.from_env()
    if not settings.meshtastic_enabled:
        parser.error("Meshtastic must be enabled in the profile.")
    logging.basicConfig(level=logging.INFO)
    inbox = MeshtasticInbox(args.inbox)
    broker = MeshtasticGatewayBroker(
        gateway_id=settings.meshtastic_gateway_id, display_name=settings.meshtastic_display_name,
        serial_port=settings.meshtastic_serial_port, group_channel_index=settings.meshtastic_group_channel_index,
        inbound_sink=inbox.add,
    )
    with MeshtasticGatewayServer(("127.0.0.1", args.port), broker, inbox) as server:
        def stop_server(signum: int, frame: Any) -> None:
            del signum, frame
            threading.Thread(target=server.shutdown, daemon=True).start()

        signal.signal(signal.SIGTERM, stop_server)
        broker.start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            broker.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
