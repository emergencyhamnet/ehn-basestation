from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import tempfile
from threading import Event, Thread
import time
import unittest
from urllib.request import urlopen

from ehn_aprs_gateway.config import ConfigStore
from ehn_aprs_gateway.server import APRSGatewayServer
from ehn_basestation.app.bootstrap import create_app
from ehn_basestation.app.settings import BasestationSettings
from ehn_basestation.app.workbench_server import build_aprs_rf_gateway_payload


def _ax25_address(callsign: str, *, last: bool = False) -> bytes:
    encoded = bytes(ord(character) << 1 for character in callsign.upper().ljust(6))
    ssid_byte = 0x60 | (0x01 if last else 0)
    return encoded + bytes([ssid_byte])


def _position_frame(callsign: str) -> bytes:
    addresses = (
        _ax25_address("APRS")
        + _ax25_address(callsign)
        + _ax25_address("WIDE2", last=True)
    )
    return addresses + b"\x03\xf0!4230.00N/07130.00W-API integration"


def _kiss_encode(frame: bytes) -> bytes:
    body = b"\x00" + frame
    escaped = body.replace(b"\xdb", b"\xdb\xdd").replace(b"\xc0", b"\xdb\xdc")
    return b"\xc0" + escaped + b"\xc0"


class APRSGatewayAPIIntegrationTests(unittest.TestCase):
    def test_gateway_reads_kiss_frames_and_paginates_received_activity(self) -> None:
        kiss_listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        kiss_listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        kiss_listener.bind(("127.0.0.1", 0))
        kiss_listener.listen(1)
        kiss_listener.settimeout(3)
        kiss_port = kiss_listener.getsockname()[1]
        stop_fixture = Event()
        sent_frames = Event()
        fixture_errors: list[Exception] = []
        client_data: list[bytes] = []

        def serve_kiss_frames() -> None:
            try:
                connection, _ = kiss_listener.accept()
                with connection:
                    connection.sendall(
                        _kiss_encode(_position_frame("N0CALL"))
                        + _kiss_encode(_position_frame("W1ABC"))
                    )
                    connection.settimeout(0.1)
                    try:
                        data = connection.recv(1)
                        if data:
                            client_data.append(data)
                    except socket.timeout:
                        pass
                    sent_frames.set()
                    stop_fixture.wait(4)
            except (OSError, socket.timeout) as exc:
                fixture_errors.append(exc)

        fixture_thread = Thread(target=serve_kiss_frames, daemon=True)
        fixture_thread.start()
        temp_dir = tempfile.TemporaryDirectory()
        config_store = ConfigStore(Path(temp_dir.name) / "config.json")
        config_store.save({"kiss_port": kiss_port})
        api_server = APRSGatewayServer(("127.0.0.1", 0), config_store)
        api_thread = Thread(target=api_server.serve_forever, daemon=True)
        api_thread.start()
        host, port = api_server.server_address
        base_url = f"http://{host}:{port}"
        try:
            self.assertTrue(sent_frames.wait(3))
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                status = self._get_json(base_url, "/api/v1/status")
                if status["packet_count"] == 2:
                    break
                time.sleep(0.01)

            self.assertEqual(status["packet_count"], 2)
            self.assertEqual(status["position_count"], 2)
            self.assertTrue(status["connected"])
            first_page = self._get_json(base_url, "/api/v1/activity?limit=1&cursor=0")
            self.assertEqual(len(first_page["events"]), 1)
            self.assertEqual(first_page["events"][0]["station_callsign"], "N0CALL")
            self.assertEqual(first_page["next_cursor"], "1")
            self.assertTrue(first_page["has_more"])

            second_page = self._get_json(base_url, "/api/v1/activity?limit=1&cursor=1")
            self.assertEqual(len(second_page["events"]), 1)
            self.assertEqual(second_page["events"][0]["station_callsign"], "W1ABC")
            self.assertEqual(second_page["next_cursor"], "2")
            self.assertFalse(second_page["has_more"])
            self.assertEqual(len(second_page["positions"]), 2)
        finally:
            api_server.shutdown()
            api_server.server_close()
            api_thread.join(timeout=3)
            stop_fixture.set()
            kiss_listener.close()
            fixture_thread.join(timeout=3)
            temp_dir.cleanup()
        self.assertFalse(fixture_errors)
        self.assertEqual(client_data, [])

    def test_fake_gateway_api_data_is_exposed_by_the_basestation_panel(self) -> None:
        requests: list[str] = []
        status_payload = {
            "api_version": 1,
            "gateway_id": "aprs-rf-gateway",
            "gateway_type": "aprs_rf",
            "service_status": "running",
            "receiver_status": "connected",
            "connected": True,
            "position_beacon_enabled": True,
            "station_callsign": "W1ABC",
            "ssid": 9,
            "station_address": "W1ABC-9",
            "identity_configured": True,
            "location_configured": True,
            "frequency_mhz": 144.39,
            "latitude": 42.5,
            "longitude": -71.5,
            "packet_count": 1,
            "decode_errors": 0,
            "last_packet_at": "2026-11-03T12:00:00+00:00",
            "position_count": 1,
        }
        event = {
            "event_type": "packet_rx",
            "source_type": "rf",
            "station_callsign": "N0CALL-7",
            "packet_type": "!",
            "packet": "N0CALL-7>APRS:!4230.00N/07130.00W>",
            "received_at_utc": "2026-11-03T12:00:00+00:00",
            "latitude": 42.5,
            "longitude": -71.5,
        }
        next_event = {
            **event,
            "station_callsign": "W2XYZ",
            "packet": "W2XYZ>APRS:!4230.00N/07130.00W>",
        }
        activity_payload = {
            "api_version": 1,
            "stream_id": "fake-stream",
            "activity_available": True,
            "positions": [event],
            "events": [event],
            "next_cursor": "1",
            "has_more": False,
            "cursor_expired": False,
            "limit": 100,
        }
        next_activity_payload = {
            **activity_payload,
            "positions": [event, next_event],
            "events": [next_event],
            "next_cursor": "2",
        }

        class FakeGatewayHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                requests.append(self.path)
                payload = (
                    status_payload
                    if self.path == "/api/v1/status"
                    else activity_payload
                    if self.path == "/api/v1/activity?limit=100&cursor=0"
                    else next_activity_payload
                    if self.path == "/api/v1/activity?limit=100&cursor=1"
                    else {"api_version": 1, "messages": []}
                    if self.path == "/api/v1/messages"
                    else {"error": "Not found"}
                )
                self.send_response(200 if "error" not in payload else 404)
                self.send_header("Content-Type", "application/json")
                body = json.dumps(payload).encode("utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                return

        fake_server = ThreadingHTTPServer(("127.0.0.1", 0), FakeGatewayHandler)
        fake_thread = Thread(target=fake_server.serve_forever, daemon=True)
        fake_thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                settings = BasestationSettings.from_env(
                    env={
                        "EHN_BASESTATION_INSTANCE_ROOT": str(root / "var"),
                        "BASESTATION_APRS_RF_ENABLED": "1",
                        "BASESTATION_APRS_RF_GATEWAY_URL": (
                            f"http://127.0.0.1:{fake_server.server_address[1]}"
                        ),
                        "BASESTATION_MESHCORE_ENABLED": "0",
                        "BASESTATION_SMS_ENABLED": "0",
                    },
                    project_root=root,
                )
                app = create_app(settings=settings)

                self.assertIsNone(app.aprs_rf_gateway)
                self.assertIsNotNone(app.aprs_rf_gateway_api)
                payload = build_aprs_rf_gateway_payload(app)
                first_requests = list(requests)
                updated_payload = build_aprs_rf_gateway_payload(app)

            self.assertTrue(payload["enabled"])
            self.assertTrue(payload["connected"])
            self.assertTrue(payload["position_beacon_enabled"])
            self.assertEqual(payload["station_address"], "W1ABC-9")
            self.assertEqual(payload["frequency_mhz"], 144.39)
            self.assertEqual(payload["positions"], [event])
            self.assertEqual(payload["events"], [event])
            self.assertEqual(payload["outbound_messages"], [])
            self.assertIsNone(payload["outbound_messages_error"])
            self.assertEqual(
                first_requests,
                ["/api/v1/status", "/api/v1/activity?limit=100&cursor=0", "/api/v1/messages"],
            )

            self.assertEqual(updated_payload["positions"], [event, next_event])
            self.assertEqual(updated_payload["events"], [event, next_event])
            self.assertEqual(updated_payload["next_cursor"], "2")
            self.assertEqual(
                requests,
                [
                    "/api/v1/status",
                    "/api/v1/activity?limit=100&cursor=0",
                    "/api/v1/messages",
                    "/api/v1/status",
                    "/api/v1/activity?limit=100&cursor=1",
                    "/api/v1/messages",
                ],
            )
        finally:
            fake_server.shutdown()
            fake_server.server_close()
            fake_thread.join(timeout=3)

    def test_gateway_api_url_must_be_loopback_http(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            for url in ("https://127.0.0.1:18099", "http://example.com:18099"):
                with self.subTest(url=url), self.assertRaisesRegex(ValueError, "loopback HTTP URL"):
                    BasestationSettings.from_env(
                        env={
                            "EHN_BASESTATION_INSTANCE_ROOT": str(root / "var"),
                            "BASESTATION_APRS_RF_GATEWAY_URL": url,
                        },
                        project_root=root,
                    )

    @staticmethod
    def _get_json(base_url: str, path: str) -> dict[str, object]:
        with urlopen(f"{base_url}{path}", timeout=3) as response:
            return json.loads(response.read())


if __name__ == "__main__":
    unittest.main()
