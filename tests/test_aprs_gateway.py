from __future__ import annotations

from pathlib import Path
import socket
from threading import Event, Thread
import tempfile
import time
import unittest

from ehn_basestation.app.settings import BasestationSettings
from ehn_basestation.app.bootstrap import create_app
from ehn_basestation.app.workbench_server import build_aprs_gateway_payload
from ehn_basestation.gateways.aprs.gateway import APRSISGateway, parse_aprs_position


class APRSPositionParserTests(unittest.TestCase):
    def test_parses_uncompressed_position(self) -> None:
        event = parse_aprs_position(
            "W1ABC-9>APRS,TCPIP*:!4230.00N/07130.00W-Test station"
        )

        self.assertIsNotNone(event)
        assert event is not None
        self.assertEqual(event["station_callsign"], "W1ABC-9")
        self.assertAlmostEqual(event["latitude"], 42.5)
        self.assertAlmostEqual(event["longitude"], -71.5)
        self.assertEqual(event["symbol_table"], "/")
        self.assertEqual(event["symbol_code"], "-")
        self.assertEqual(event["comment"], "Test station")

    def test_parses_timestamped_position(self) -> None:
        event = parse_aprs_position(
            "N0CALL>APRS:@011230z4903.50N/07201.75W>comment"
        )

        self.assertIsNotNone(event)
        assert event is not None
        self.assertEqual(event["position_timestamp"], "011230z")
        self.assertAlmostEqual(event["latitude"], 49.0583333)
        self.assertAlmostEqual(event["longitude"], -72.0291667)

    def test_ignores_non_position_and_invalid_coordinates(self) -> None:
        self.assertIsNone(parse_aprs_position("N0CALL>APRS::W1ABC    :hello"))
        self.assertIsNone(parse_aprs_position("N0CALL>APRS:!9960.00N/18100.00W-"))
        self.assertIsNone(parse_aprs_position("N0CALL>APRS:!/5L!!<*e7>"))


class APRSISGatewayTests(unittest.TestCase):
    def test_disabled_by_default_and_reads_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            settings = BasestationSettings.from_env(
                env={"EHN_BASESTATION_INSTANCE_ROOT": str(root / "var")},
                project_root=root,
            )
            self.assertFalse(settings.aprs_enabled)
            self.assertEqual(settings.aprs_server_port, 14580)

            enabled = BasestationSettings.from_env(
                env={
                    "EHN_BASESTATION_INSTANCE_ROOT": str(root / "var"),
                    "BASESTATION_APRS_ENABLED": "1",
                    "BASESTATION_APRS_CALLSIGN": "W1ABC-2",
                    "BASESTATION_APRS_FILTER": "r/42.5/-71.5/50",
                },
                project_root=root,
            )
            self.assertTrue(enabled.aprs_enabled)
            self.assertEqual(enabled.aprs_callsign, "W1ABC-2")

    def test_rejects_login_line_injection_in_filter(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            with self.assertRaisesRegex(ValueError, "printable ASCII"):
                BasestationSettings.from_env(
                    env={
                        "EHN_BASESTATION_INSTANCE_ROOT": str(root / "var"),
                        "BASESTATION_APRS_FILTER": "r/42.5/-71.5\npass 12345",
                    },
                    project_root=root,
                )

    def test_requires_filter_before_enabling_gateway(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            with self.assertRaisesRegex(ValueError, "FILTER is required"):
                BasestationSettings.from_env(
                    env={
                        "EHN_BASESTATION_INSTANCE_ROOT": str(root / "var"),
                        "BASESTATION_APRS_ENABLED": "1",
                        "BASESTATION_APRS_CALLSIGN": "W1ABC",
                    },
                    project_root=root,
                )

    def test_bootstrap_registers_gateway_without_starting_it(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            settings = BasestationSettings.from_env(
                env={
                    "EHN_BASESTATION_INSTANCE_ROOT": str(root / "var"),
                    "BASESTATION_APRS_ENABLED": "1",
                    "BASESTATION_APRS_CALLSIGN": "W1ABC",
                    "BASESTATION_APRS_FILTER": "r/42.5/-71.5/50",
                    "BASESTATION_MESHCORE_ENABLED": "0",
                    "BASESTATION_SMS_ENABLED": "0",
                },
                project_root=root,
            )
            app = create_app(settings=settings)

            self.assertIsNotNone(app.aprs_gateway)
            self.assertEqual(app.aprs_gateway.get_status()["status"], "stopped")
            payload = build_aprs_gateway_payload(app)
            self.assertTrue(payload["enabled"])
            self.assertEqual(payload["positions"], [])
            provider = app.gateway_registry.find_provider_for_network("aprs")
            self.assertIsNotNone(provider)
            self.assertTrue(provider.get_status()["read_only"])

    def test_connects_read_only_and_records_latest_positions(self) -> None:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(3)
        port = listener.getsockname()[1]
        packet_received = Event()
        login_lines: list[str] = []
        server_errors: list[Exception] = []

        def serve_one_client() -> None:
            try:
                connection, _ = listener.accept()
                with connection:
                    connection.settimeout(3)
                    login_lines.append(connection.recv(1024).decode("ascii"))
                    connection.sendall(
                        b"W1ABC>APRS,TCPIP*:!4230.00N/07130.00W-test\r\n"
                    )
                    packet_received.set()
                    while connection.recv(1024):
                        pass
            except (OSError, socket.timeout) as exc:
                server_errors.append(exc)

        server_thread = Thread(target=serve_one_client, daemon=True)
        server_thread.start()
        gateway = APRSISGateway(
            gateway_id="aprs-test",
            display_name="Test APRS-IS",
            server_host="127.0.0.1",
            server_port=port,
            callsign="W1ABC",
            filter_expression="r/42.5/-71.5/50",
            reconnect_seconds=0.1,
        )
        try:
            gateway.start()
            self.assertTrue(packet_received.wait(3))
            deadline = time.monotonic() + 3
            while not gateway.get_details()["positions"] and time.monotonic() < deadline:
                time.sleep(0.01)

            details = gateway.get_details()
            self.assertTrue(details["connected"])
            self.assertTrue(details["read_only"])
            self.assertEqual(details["positions"][0]["station_callsign"], "W1ABC")
            self.assertIn("user W1ABC pass -1", login_lines[0])
            self.assertIn("filter r/42.5/-71.5/50", login_lines[0])
        finally:
            gateway.stop()
            listener.close()
            server_thread.join(timeout=3)

        self.assertEqual(gateway.get_status()["status"], "stopped")
        self.assertFalse(server_errors)


if __name__ == "__main__":
    unittest.main()
