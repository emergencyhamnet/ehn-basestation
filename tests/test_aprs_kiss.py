from __future__ import annotations

from pathlib import Path
import socket
from threading import Event, Thread
import tempfile
import time
import unittest

from ehn_basestation.app.bootstrap import create_app
from ehn_basestation.app.settings import BasestationSettings
from ehn_basestation.app.workbench_server import build_aprs_rf_gateway_payload
from ehn_basestation.gateways.aprs.kiss_gateway import (
    APRSRFKISSGateway,
    KissStreamDecoder,
    ax25_ui_frame_to_tnc2,
)


def _ax25_address(callsign: str, *, ssid: int = 0, last: bool = False, repeated: bool = False) -> bytes:
    padded = callsign.upper().ljust(6)
    encoded = bytes(ord(character) << 1 for character in padded)
    ssid_byte = 0x60 | (ssid << 1)
    if last:
        ssid_byte |= 0x01
    if repeated:
        ssid_byte |= 0x80
    return encoded + bytes([ssid_byte])


def _ax25_position_frame() -> bytes:
    addresses = (
        _ax25_address("APRS")
        + _ax25_address("W1ABC", ssid=9)
        + _ax25_address("WIDE2", ssid=1, last=True, repeated=True)
    )
    return addresses + b"\x03\xf0!4230.00N/07130.00W-Test station"


def _ax25_third_party_position_frame() -> bytes:
    addresses = (
        _ax25_address("APWW11", ssid=1)
        + _ax25_address("W1XYZ", ssid=1)
        + _ax25_address("WIDE2", ssid=1, last=True, repeated=True)
    )
    information = (
        b"}N0CALL>APRS,TCPIP,W1XYZ-1*:"
        b"@032213z4230.00N/07130.00W_090/000g001t052"
    )
    return addresses + b"\x03\xf0" + information


def _ax25_mice_frame() -> bytes:
    addresses = _ax25_address("APRS") + _ax25_address("N0CALL", last=True)
    return addresses + b"\x03\xf0`12345678"


def _kiss_encode(frame: bytes, *, port: int = 0, command: int = 0) -> bytes:
    body = bytes([(port << 4) | command]) + frame
    escaped = body.replace(b"\xdb", b"\xdb\xdd").replace(b"\xc0", b"\xdb\xdc")
    return b"\xc0" + escaped + b"\xc0"


class APRSKissFrameTests(unittest.TestCase):
    def test_decodes_fragmented_and_escaped_kiss_frames(self) -> None:
        decoder = KissStreamDecoder()
        encoded = _kiss_encode(b"frame\xc0with\xdbescapes", port=2)

        self.assertEqual(decoder.feed(encoded[:4]), [])
        frames = decoder.feed(encoded[4:])

        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].port, 2)
        self.assertEqual(frames[0].command, 0)
        self.assertEqual(frames[0].payload, b"frame\xc0with\xdbescapes")

    def test_converts_ax25_ui_frame_to_tnc2_and_repeated_path(self) -> None:
        packet, path, information = ax25_ui_frame_to_tnc2(_ax25_position_frame())

        self.assertEqual(
            packet,
            "W1ABC-9>APRS,WIDE2-1*:!4230.00N/07130.00W-Test station",
        )
        self.assertEqual(path, ["WIDE2-1*"])
        self.assertTrue(information.startswith("!"))

    def test_rejects_non_ui_ax25_frames(self) -> None:
        frame = _ax25_position_frame()
        invalid = frame[:-len(b"\x03\xf0!4230.00N/07130.00W-Test station")] + b"\x13\xf0"
        with self.assertRaisesRegex(ValueError, "not an APRS UI frame"):
            ax25_ui_frame_to_tnc2(invalid)

    def test_discards_malformed_kiss_escape(self) -> None:
        decoder = KissStreamDecoder()
        self.assertEqual(decoder.feed(b"\xc0\x00bad\xdb\x01\xc0"), [])
        self.assertEqual(decoder.malformed_count, 1)


class APRSRFKISSGatewayTests(unittest.TestCase):
    def test_receives_position_without_writing_to_kiss_socket(self) -> None:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(3)
        port = listener.getsockname()[1]
        server_done = Event()
        server_errors: list[Exception] = []
        client_bytes: list[bytes] = []

        def serve_one_client() -> None:
            try:
                connection, _ = listener.accept()
                with connection:
                    connection.settimeout(3)
                    encoded = (
                        _kiss_encode(_ax25_position_frame())
                        + _kiss_encode(_ax25_third_party_position_frame())
                        + _kiss_encode(_ax25_mice_frame())
                    )
                    connection.sendall(encoded[:7])
                    connection.sendall(encoded[7:])
                    connection.settimeout(0.25)
                    try:
                        client_bytes.append(connection.recv(1))
                    except socket.timeout:
                        pass
            except (OSError, socket.timeout) as exc:
                server_errors.append(exc)
            finally:
                server_done.set()

        server_thread = Thread(target=serve_one_client, daemon=True)
        server_thread.start()
        gateway = APRSRFKISSGateway(
            gateway_id="aprs-rf-test",
            display_name="Test APRS RF",
            server_port=port,
            reconnect_seconds=0.1,
        )
        try:
            gateway.start()
            deadline = time.monotonic() + 3
            while not gateway.get_details()["positions"] and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(server_done.wait(3))

            details = gateway.get_details()
            self.assertTrue(details["connected"] or details["status"] == "reconnecting")
            self.assertTrue(details["read_only"])
            self.assertFalse(details["transmit_enabled"])
            self.assertEqual(details["packet_count"], 3)
            self.assertEqual(details["positions"][0]["station_callsign"], "W1ABC-9")
            self.assertEqual(details["positions"][0]["source_type"], "rf")
            self.assertAlmostEqual(details["positions"][0]["latitude"], 42.5)
            wrapped_position = details["positions"][1]
            self.assertEqual(wrapped_position["station_callsign"], "N0CALL")
            self.assertEqual(wrapped_position["rf_source_callsign"], "W1XYZ-1")
            self.assertTrue(wrapped_position["packet"].startswith("W1XYZ-1>"))
            self.assertTrue(wrapped_position["position_packet"].startswith("N0CALL>"))
            self.assertEqual(wrapped_position["path"], ["WIDE2-1*"])
            self.assertEqual(details["events"][2]["packet_type"], "`")
            self.assertTrue(details["events"][2]["raw_frame_hex"])
            self.assertEqual(client_bytes, [])
        finally:
            gateway.stop()
            listener.close()
            server_thread.join(timeout=3)

        self.assertEqual(gateway.get_status()["status"], "stopped")
        self.assertFalse(server_errors)

    def test_enabled_by_configuration_and_exposed_in_workbench_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            settings = BasestationSettings.from_env(
                env={
                    "EHN_BASESTATION_INSTANCE_ROOT": str(root / "var"),
                    "BASESTATION_APRS_RF_ENABLED": "1",
                    "BASESTATION_APRS_RF_CALLSIGN": "W1ABC",
                    "BASESTATION_APRS_RF_SSID": "10",
                    "BASESTATION_APRS_RF_LATITUDE": "42.5",
                    "BASESTATION_APRS_RF_LONGITUDE": "-71.5",
                    "BASESTATION_MESHCORE_ENABLED": "0",
                    "BASESTATION_SMS_ENABLED": "0",
                },
                project_root=root,
            )
            app = create_app(settings=settings)

            self.assertIsNotNone(app.aprs_rf_gateway)
            assert app.aprs_rf_gateway is not None
            self.assertEqual(app.aprs_rf_gateway.get_status()["status"], "stopped")
            payload = build_aprs_rf_gateway_payload(app)
            self.assertTrue(payload["enabled"])
            self.assertTrue(payload["read_only"])
            self.assertFalse(payload["transmit_enabled"])
            self.assertEqual(payload["server_port"], 8001)
            self.assertEqual(payload["station_callsign"], "W1ABC")
            self.assertEqual(payload["ssid"], 10)
            self.assertEqual(payload["station_address"], "W1ABC-10")
            self.assertTrue(payload["identity_configured"])
            self.assertEqual(payload["latitude"], 42.5)
            self.assertEqual(payload["longitude"], -71.5)
            self.assertTrue(payload["location_configured"])
            self.assertFalse(payload["transmit_prerequisites"]["transmit_enabled"])
            self.assertEqual(
                settings.with_meshcore_base_url("http://127.0.0.1:8088").aprs_rf_server_port,
                8001,
            )
            self.assertEqual(settings.as_dict()["aprs_rf_enabled"], "True")

    def test_rf_input_disabled_by_default_and_validates_port(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            defaults = BasestationSettings.from_env(
                env={"EHN_BASESTATION_INSTANCE_ROOT": str(root / "var")},
                project_root=root,
            )
            self.assertFalse(defaults.aprs_rf_enabled)
            self.assertEqual(defaults.aprs_rf_server_port, 8001)
            default_payload = build_aprs_rf_gateway_payload(create_app(settings=defaults))
            self.assertFalse(default_payload["identity_configured"])
            self.assertFalse(default_payload["location_configured"])
            self.assertFalse(default_payload["transmit_enabled"])

            with self.assertRaisesRegex(ValueError, "must be between 1 and 65535"):
                BasestationSettings.from_env(
                    env={
                        "EHN_BASESTATION_INSTANCE_ROOT": str(root / "var"),
                        "BASESTATION_APRS_RF_KISS_PORT": "70000",
                    },
                    project_root=root,
                )
            for key, value, message in (
                ("BASESTATION_APRS_RF_CALLSIGN", "TOOLONG7", "without an SSID"),
                ("BASESTATION_APRS_RF_SSID", "16", "between 0 and 15"),
                ("BASESTATION_APRS_RF_FREQUENCY_MHZ", "nan", "positive finite frequency"),
            ):
                with self.subTest(key=key):
                    with self.assertRaisesRegex(ValueError, message):
                        BasestationSettings.from_env(
                            env={
                                "EHN_BASESTATION_INSTANCE_ROOT": str(root / "var"),
                                key: value,
                            },
                            project_root=root,
                        )
            with self.assertRaisesRegex(ValueError, "configured together"):
                BasestationSettings.from_env(
                    env={
                        "EHN_BASESTATION_INSTANCE_ROOT": str(root / "var"),
                        "BASESTATION_APRS_RF_LATITUDE": "42.5",
                    },
                    project_root=root,
                )
            with self.assertRaisesRegex(ValueError, "between -90 and 90"):
                BasestationSettings.from_env(
                    env={
                        "EHN_BASESTATION_INSTANCE_ROOT": str(root / "var"),
                        "BASESTATION_APRS_RF_LATITUDE": "91",
                        "BASESTATION_APRS_RF_LONGITUDE": "0",
                    },
                    project_root=root,
                )


if __name__ == "__main__":
    unittest.main()
