from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qs, urlsplit

from ehn_aprs_gateway.config import ConfigStore, GatewayConfig
from ehn_aprs_gateway.direwolf import DireWolfController
from ehn_aprs_gateway.outbound import (
    APRSMessageSender, MESSAGE_PATH, MessageRateLimitedError, MessageTxDisabledError, MessageTxUnavailableError,
    MessageTxWriteError,
)
from ehn_aprs_gateway.packet_log import ReceiveHistory, read_packet_log
from .receiver import APRSRFReceiver
from .transport import KissTransport, SerialKissTransport, TCPKissTransport, list_serial_ports
from ehn_aprs_gateway.transmit_log import TransmitHistory, read_transmit_log


_MAX_BODY_BYTES = 16_384
_WEB_ROOT = Path(__file__).with_name("web")
_JSON_CONTENT_TYPE = "application/json; charset=utf-8"
_STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}
_LOG = logging.getLogger("ehn_aprs_gateway")


class APRSGatewayServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple[str, int],
        config_store: ConfigStore,
        *,
        direwolf_controller: DireWolfController | None = None,
        lan_address: str | None = None,
    ) -> None:
        bind_address = ipaddress.ip_address(address[0])
        allowed_hosts = {"127.0.0.1", "localhost"}
        if lan_address is None:
            if not bind_address.is_loopback:
                raise ValueError("A LAN address is required for a non-loopback listener.")
        else:
            lan_ip = ipaddress.ip_address(lan_address)
            if (
                bind_address != ipaddress.ip_address("0.0.0.0")
                or lan_ip.version != 4
                or lan_ip.is_loopback
                or lan_ip.is_unspecified
                or lan_ip.is_multicast
            ):
                raise ValueError("LAN access requires 0.0.0.0 and a non-loopback IPv4 address.")
            allowed_hosts.add(str(lan_ip))
        self.allowed_hosts = frozenset(allowed_hosts)
        self.config_store = config_store
        self.direwolf = direwolf_controller or DireWolfController(
            config_path=config_store.path.with_suffix(".direwolf.conf"),
            log_path=config_store.path.with_suffix(".direwolf.log"),
            packet_log_dir=config_store.path.parent / "direwolf-packets",
        )
        config = config_store.load()
        self.transmit_history = TransmitHistory(config_store.path.with_suffix(".transmit-history.sqlite3"))
        self.receive_history = ReceiveHistory(config_store.path.with_suffix(".receive-history.sqlite3"))
        self.kiss_transport = _build_kiss_transport(config)
        self.message_sender = APRSMessageSender(
            load_config=config_store.load, modem_ready=self._modem_tx_block_reason,
            record_history=self.transmit_history.record,
            write_frame=self.kiss_transport.send,
        )
        self.receiver = APRSRFReceiver(
            server_port=config.kiss_port, station_address=config.station_address,
            control_handler=self.message_sender.handle_control,
            transport=self.kiss_transport, raw_frame_logging=config.raw_frame_logging,
            record_event=self.receive_history.record,
        )
        super().__init__(address, APRSGatewayRequestHandler)

    def _modem_tx_block_reason(self, config: GatewayConfig) -> str | None:
        if config.kiss_transport == "serial":
            if not self.kiss_transport.get_status()["connected"]:
                detail = self.kiss_transport.get_status()["error"]
                suffix = f": {detail}" if detail else ""
                return f"Serial KISS TNC is not connected{suffix}."
            return None
        status = self.direwolf.get_status(config)
        if status.get("status") != "running":
            return "Dire Wolf is not running; start the modem before sending messages."
        if not status.get("configuration_applied"):
            return "Dire Wolf is running an older configuration; restart it before sending messages."
        return None

    def serve_forever(self, poll_interval: float = 0.5) -> None:
        self.receiver.start()
        self.message_sender.start()
        try:
            super().serve_forever(poll_interval=poll_interval)
        finally:
            self.message_sender.stop()
            self.receiver.stop()

    def server_close(self) -> None:
        self.message_sender.stop()
        self.receiver.stop()
        self.direwolf.stop()
        super().server_close()


class APRSGatewayRequestHandler(BaseHTTPRequestHandler):
    server: APRSGatewayServer
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        if not self._valid_host():
            self._send_error(HTTPStatus.BAD_REQUEST, "Invalid Host header.")
            return
        path = urlsplit(self.path).path
        if path == "/api/v1/config":
            try:
                config = self.server.config_store.load()
            except RuntimeError as exc:
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return
            self._send_json(HTTPStatus.OK, {"config": config.as_dict()})
            return
        if path == "/api/v1/serial-ports":
            try:
                ports = list_serial_ports()
            except RuntimeError as exc:
                self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, str(exc))
                return
            self._send_json(HTTPStatus.OK, {"api_version": 1, "ports": ports})
            return
        if path == "/api/v1/kiss/packet-log":
            query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
            if set(query) - {"limit"} or any(len(values) != 1 for values in query.values()):
                self._send_error(HTTPStatus.BAD_REQUEST, "KISS packet log accepts one limit parameter.")
                return
            limit_value = query.get("limit", ["100"])[0]
            if not limit_value.isdecimal():
                self._send_error(HTTPStatus.BAD_REQUEST, "Packet log limit must be an integer.")
                return
            try:
                payload = self.server.receive_history.read(limit=int(limit_value))
            except ValueError as exc:
                self._send_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            except (OSError, sqlite3.Error, json.JSONDecodeError) as exc:
                _LOG.exception("Unable to read APRS KISS receive history.")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, f"Could not read KISS packet log: {exc}")
                return
            self._send_json(HTTPStatus.OK, payload)
            return
        if path == "/api/v1/status":
            try:
                status = self._status_payload()
            except RuntimeError as exc:
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return
            self._send_json(HTTPStatus.OK, status)
            return
        if path == "/api/v1/activity":
            query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
            if set(query) - {"limit", "cursor"} or any(len(values) != 1 for values in query.values()):
                self._send_error(HTTPStatus.BAD_REQUEST, "Activity accepts one limit and one cursor parameter.")
                return
            try:
                limit = int(query.get("limit", ["100"])[0])
            except ValueError:
                self._send_error(HTTPStatus.BAD_REQUEST, "Activity limit must be an integer.")
                return
            if not 1 <= limit <= 100:
                self._send_error(HTTPStatus.BAD_REQUEST, "Activity limit must be between 1 and 100.")
                return
            cursor_value = query.get("cursor", [""])[0]
            if cursor_value and not cursor_value.isdecimal():
                self._send_error(HTTPStatus.BAD_REQUEST, "Activity cursor must be a non-negative integer.")
                return
            try:
                cursor = int(cursor_value) if cursor_value else None
                activity = self.server.receiver.get_activity(limit=limit, cursor=cursor)
            except ValueError as exc:
                self._send_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            self._send_json(HTTPStatus.OK, activity)
            return
        if path == "/api/v1/messages":
            self._send_json(
                HTTPStatus.OK,
                {"api_version": 1, "messages": self.server.message_sender.list_messages()},
            )
            return
        if path.startswith("/api/v1/messages/"):
            outbound_id = path.removeprefix("/api/v1/messages/")
            if not re.fullmatch(r"[0-9a-f]{32}", outbound_id):
                self._send_error(HTTPStatus.BAD_REQUEST, "Invalid outbound message ID.")
                return
            message = self.server.message_sender.get_message(outbound_id)
            if message is not None:
                self._send_json(HTTPStatus.OK, {
                    "api_version": 1, "message": message, "source": "live",
                })
                return
            try:
                message, recording_error = self.server.transmit_history.find_message(outbound_id)
            except (OSError, sqlite3.Error, json.JSONDecodeError, ValueError) as exc:
                _LOG.exception("Unable to read APRS message transmit history.")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, f"Could not read transmit history: {exc}")
                return
            self._send_json(HTTPStatus.OK, {
                "api_version": 1, "message": message, "source": "history",
                "recording_error": recording_error,
            })
            return
        if path == "/api/v1/direwolf/transmit-log":
            query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
            if set(query) - {"limit"} or any(len(values) != 1 for values in query.values()):
                self._send_error(HTTPStatus.BAD_REQUEST, "Transmit log accepts one limit parameter.")
                return
            limit_value = query.get("limit", ["100"])[0]
            if not limit_value.isdecimal():
                self._send_error(HTTPStatus.BAD_REQUEST, "Transmit log limit must be an integer.")
                return
            try:
                payload = read_transmit_log(self.server.direwolf.log_path, limit=int(limit_value))
            except ValueError as exc:
                self._send_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            except OSError as exc:
                _LOG.exception("Unable to read Dire Wolf transmit log.")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, f"Could not read Dire Wolf transmit log: {exc}")
                return
            self._send_json(HTTPStatus.OK, payload)
            return
        if path == "/api/v1/transmit-history":
            query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
            if set(query) - {"limit"} or any(len(values) != 1 for values in query.values()):
                self._send_error(HTTPStatus.BAD_REQUEST, "Transmit history accepts one limit parameter.")
                return
            limit_value = query.get("limit", ["100"])[0]
            if not limit_value.isdecimal():
                self._send_error(HTTPStatus.BAD_REQUEST, "Transmit history limit must be an integer.")
                return
            try:
                payload = self.server.transmit_history.read(limit=int(limit_value))
            except ValueError as exc:
                self._send_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            except (OSError, sqlite3.Error, json.JSONDecodeError) as exc:
                _LOG.exception("Unable to read APRS transmit history.")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, f"Could not read transmit history: {exc}")
                return
            self._send_json(HTTPStatus.OK, payload)
            return
        if path == "/api/v1/direwolf/packet-log":
            query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
            if set(query) - {"limit"} or any(len(values) != 1 for values in query.values()):
                self._send_error(HTTPStatus.BAD_REQUEST, "Packet log accepts one limit parameter.")
                return
            limit_value = query.get("limit", ["50"])[0]
            if not limit_value.isdecimal():
                self._send_error(HTTPStatus.BAD_REQUEST, "Packet log limit must be an integer.")
                return
            try:
                payload = read_packet_log(self.server.direwolf.packet_log_dir, limit=int(limit_value))
            except ValueError as exc:
                self._send_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            config = self.server.config_store.load()
            direwolf_status = self.server.direwolf.get_status(config)
            payload["logging_active"] = direwolf_status["packet_log_active"]
            payload["direwolf_status"] = direwolf_status["status"]
            self._send_json(HTTPStatus.OK, payload)
            return
        static_file = _STATIC_FILES.get(path)
        if static_file is None:
            self._send_error(HTTPStatus.NOT_FOUND, "Not found.")
            return
        filename, content_type = static_file
        try:
            content = (_WEB_ROOT / filename).read_bytes()
        except OSError as exc:
            _LOG.exception("Unable to read APRS Gateway UI asset %s.", filename)
            self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, f"Could not load UI asset: {exc}")
            return
        self.send_response(HTTPStatus.OK)
        self._send_headers(content_type, len(content))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self) -> None:
        if not self._valid_host():
            self._send_error(HTTPStatus.BAD_REQUEST, "Invalid Host header.")
            return
        if not self._valid_origin():
            self._send_error(HTTPStatus.FORBIDDEN, "Request origin is not allowed.")
            return
        path = urlsplit(self.path).path
        if path not in {
            "/api/v1/config",
            "/api/v1/config/validate",
            "/api/v1/direwolf/start",
            "/api/v1/direwolf/stop",
            "/api/v1/messages",
            "/api/v1/acknowledgements",
        }:
            self._send_error(HTTPStatus.NOT_FOUND, "Not found.")
            return
        if path in {"/api/v1/direwolf/start", "/api/v1/direwolf/stop"}:
            if self.headers.get("Content-Length", "0") != "0":
                self._send_error(HTTPStatus.BAD_REQUEST, "Process-control requests do not accept a body.")
                return
            try:
                status = (
                    self.server.direwolf.start(self.server.config_store.load())
                    if path.endswith("/start")
                    else self.server.direwolf.stop()
                )
            except ValueError as exc:
                self._send_error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            except RuntimeError as exc:
                self._send_error(HTTPStatus.CONFLICT, str(exc))
                return
            except OSError as exc:
                _LOG.exception("Dire Wolf process control failed.")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, f"Dire Wolf process control failed: {exc}")
                return
            self._send_json(HTTPStatus.OK, {"direwolf": status, "status": self._status_payload()})
            return
        if self.headers.get_content_type() != "application/json":
            self._send_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Content-Type must be application/json.")
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self._send_error(HTTPStatus.LENGTH_REQUIRED, "A valid Content-Length is required.")
            return
        if not 0 <= size <= _MAX_BODY_BYTES:
            self._send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Configuration request is too large.")
            return
        try:
            payload = json.loads(self.rfile.read(size))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            self._send_error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if path == "/api/v1/messages":
            self._send_message(payload)
            return
        if path == "/api/v1/acknowledgements":
            self._send_acknowledgement(payload)
            return
        try:
            config = GatewayConfig.from_payload(payload)
            if path == "/api/v1/config":
                config = self.server.config_store.save(payload)
                transport = _build_kiss_transport(config)
                self.server.receiver.configure(
                    server_port=config.kiss_port,
                    station_address=config.station_address,
                    transport=transport,
                    raw_frame_logging=config.raw_frame_logging,
                )
                self.server.kiss_transport = transport
                self.server.message_sender.set_frame_writer(transport.send)
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
            self._send_error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        except RuntimeError as exc:
            self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return
        response = {"config": config.as_dict(), "station_address": config.station_address}
        if path.endswith("/validate"):
            response["valid"] = True
        else:
            response["status"] = self._status_payload()
        self._send_json(HTTPStatus.OK, response)

    def _send_acknowledgement(self, payload: object) -> None:
        if (
            not isinstance(payload, dict) or set(payload) != {"stream_id", "event_id"}
            or any(not isinstance(value, str) or not value for value in payload.values())
        ):
            self._send_error(HTTPStatus.BAD_REQUEST, "ACK request requires stream_id and event_id.")
            return
        event = self.server.receiver.get_directed_message(payload["stream_id"], payload["event_id"])
        if event is None:
            self._send_error(HTTPStatus.NOT_FOUND, "Directed APRS observation is no longer available.")
            return
        try:
            status = self.server.message_sender.acknowledge(event)
        except ValueError as exc:
            self._send_error(HTTPStatus.BAD_REQUEST, str(exc))
        except MessageTxDisabledError as exc:
            self._send_error(HTTPStatus.FORBIDDEN, str(exc))
        except MessageTxUnavailableError as exc:
            self._send_error(HTTPStatus.CONFLICT, str(exc))
        except MessageTxWriteError as exc:
            self._send_error(HTTPStatus.BAD_GATEWAY, str(exc))
        else:
            self._send_json(HTTPStatus.OK, {"api_version": 1, "ack_status": status})

    def _send_message(self, payload: object) -> None:
        if not isinstance(payload, dict) or set(payload) != {"addressee", "text"}:
            self._send_error(HTTPStatus.BAD_REQUEST, "Message request must contain only addressee and text.")
            return
        try:
            message = self.server.message_sender.send(addressee=payload["addressee"], text=payload["text"])
        except MessageTxDisabledError as exc:
            self._send_error(HTTPStatus.FORBIDDEN, str(exc))
            return
        except MessageTxUnavailableError as exc:
            self._send_error(HTTPStatus.CONFLICT, str(exc))
            return
        except MessageRateLimitedError as exc:
            self._send_json(
                HTTPStatus.TOO_MANY_REQUESTS,
                {"error": str(exc), "retry_after_seconds": exc.retry_after_seconds},
            )
            return
        except MessageTxWriteError as exc:
            self._send_error(HTTPStatus.BAD_GATEWAY, str(exc))
            return
        except ValueError as exc:
            self._send_error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        except RuntimeError as exc:
            self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return
        _LOG.info(
            "APRS message %s queued to Dire Wolf for %s (id %s).",
            message["outbound_id"], message["addressee"], message["message_id"],
        )
        self._send_json(HTTPStatus.ACCEPTED, {"api_version": 1, "message": message})

    def do_HEAD(self) -> None:
        if not self._valid_host():
            self._send_error(HTTPStatus.BAD_REQUEST, "Invalid Host header.")
            return
        static_file = _STATIC_FILES.get(urlsplit(self.path).path)
        if static_file is None:
            self._send_error(HTTPStatus.NOT_FOUND, "Not found.")
            return
        filename, content_type = static_file
        try:
            content = (_WEB_ROOT / filename).read_bytes()
        except OSError as exc:
            self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, f"Could not load UI asset: {exc}")
            return
        self.send_response(HTTPStatus.OK)
        self._send_headers(content_type, len(content))
        self.end_headers()

    def _status_payload(self) -> dict[str, object]:
        config = self.server.config_store.load()
        direwolf_status = self.server.direwolf.get_status(config)
        receiver_status = self.server.receiver.get_status()
        kiss_status = "reachable" if receiver_status["connected"] else "unreachable"
        transport_status = receiver_status
        return {
            "api_version": 1,
            "gateway_id": "aprs-rf-gateway",
            "gateway_type": "aprs_rf",
            "service_status": "running",
            "receiver_status": receiver_status["status"],
            "connected": receiver_status["connected"],
            "receiver_error": receiver_status["error"],
            "activity_available": receiver_status["activity_available"],
            "read_only": not (config.message_tx_enabled or config.auto_ack_enabled),
            "position_beacon_enabled": config.position_beacon_enabled,
            "position_beacon": self.server.message_sender.get_position_beacon_status(),
            "message_tx_enabled": config.message_tx_enabled,
            "auto_ack_enabled": config.auto_ack_enabled,
            "message_tx_block_reason": (
                None if not config.message_tx_enabled
                else self.server._modem_tx_block_reason(config)
            ),
            "message_path": list(MESSAGE_PATH),
            "direwolf": direwolf_status,
            "can_start": (
                config.kiss_transport == "tcp"
                and bool(config.direwolf_executable and config.station_address)
            ),
            "kiss_listener": {
                "status": kiss_status,
                "endpoint": (
                    transport_status.get("endpoint")
                    or f"{config.kiss_host}:{config.kiss_port}"
                ),
                "detail": receiver_status["error"],
            },
            "kiss_transport": transport_status,
            "transport": config.kiss_transport,
            "station_callsign": config.callsign,
            "ssid": config.ssid,
            "station_address": config.station_address,
            "station_address_configured": bool(config.callsign),
            "identity_configured": bool(config.callsign),
            "location_configured": config.latitude is not None,
            "frequency_mhz": config.frequency_mhz,
            "latitude": config.latitude,
            "longitude": config.longitude,
            "modem_profile": config.modem_profile,
            "audio_input_device": config.audio_input_device,
            "kiss_endpoint": f"{config.kiss_host}:{config.kiss_port}",
            "serial_port": config.serial_port,
            "serial_baudrate": config.serial_baudrate,
            "packet_count": receiver_status["packet_count"],
            "valid_ax25_frames": receiver_status["valid_ax25_frames"],
            "invalid_ax25_frames": receiver_status["invalid_ax25_frames"],
            "decode_errors": receiver_status["decode_errors"],
            "unsupported_frames": receiver_status["unsupported_frames"],
            "last_packet_at": receiver_status["last_packet_at"],
            "position_count": receiver_status["position_count"],
        }

    def _valid_host(self) -> bool:
        raw_host = self.headers.get("Host", "")
        try:
            parsed = urlsplit(f"//{raw_host}")
            host = parsed.hostname
            port = parsed.port
        except ValueError:
            return False
        if (
            host not in self.server.allowed_hosts
            or parsed.username
            or parsed.password
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            return False
        return port in {None, self.server.server_address[1]}

    def _valid_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        try:
            parsed = urlsplit(origin)
            port = parsed.port
        except ValueError:
            return False
        return (
            parsed.scheme == "http"
            and parsed.hostname in self.server.allowed_hosts
            and port in {None, self.server.server_address[1]}
            and not parsed.username
            and not parsed.password
            and parsed.path in {"", "/"}
            and not parsed.query
            and not parsed.fragment
        )

    def _send_json(self, status: HTTPStatus, payload: object) -> None:
        body = json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")
        self.send_response(status)
        self._send_headers(_JSON_CONTENT_TYPE, len(body))
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, status: HTTPStatus, message: str) -> None:
        self._send_json(status, {"error": message})

    def _send_headers(self, content_type: str, content_length: int) -> None:
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(content_length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Connection", "close")

    def log_message(self, format: str, *args: object) -> None:
        _LOG.info("%s - %s", self.address_string(), format % args)


def default_config_path() -> Path:
    configured = Path.home() / ".ehn-aprs-gateway" / "config.json"
    return Path(os.environ.get("EHN_APRS_GATEWAY_CONFIG", configured))


def _build_kiss_transport(config: GatewayConfig) -> KissTransport:
    if config.kiss_transport == "serial":
        return SerialKissTransport(
            port=config.serial_port,
            baudrate=config.serial_baudrate,
            hardware_id=config.serial_hardware_id or None,
        )
    return TCPKissTransport(host=config.kiss_host, port=config.kiss_port)


def main() -> int:
    parser = argparse.ArgumentParser(description="Standalone APRS Gateway setup and status UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--lan-address", help="Allow a specific IPv4 LAN address when binding to 0.0.0.0.")
    parser.add_argument("--port", type=int, default=18099)
    parser.add_argument("--config", type=Path, default=default_config_path())
    args = parser.parse_args()
    try:
        address = ipaddress.ip_address(args.host)
        if not 1 <= args.port <= 65535:
            parser.error("Port must be between 1 and 65535.")
        server = APRSGatewayServer(
            (str(address), args.port), ConfigStore(args.config), lan_address=args.lan_address,
        )
    except ValueError as exc:
        parser.error(str(exc))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(f"APRS Gateway setup UI listening on http://{address}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
