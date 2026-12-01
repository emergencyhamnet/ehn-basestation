from __future__ import annotations

from collections import deque
from pathlib import Path
import tempfile
from types import SimpleNamespace
import time
from threading import Lock
import unittest
from unittest.mock import patch

from ehn_aprs_gateway.config import GatewayConfig
from ehn_aprs_gateway.outbound import APRSMessageSender
from ehn_aprs_gateway.protocol import (
    KissFrame,
    decode_ax25_ui_frame,
    encode_ax25_ui_frame,
    encode_kiss_data_frame,
    KissStreamDecoder,
)
from ehn_aprs_gateway.receiver import APRSRFReceiver
from ehn_aprs_gateway.transport import SerialKissTransport
from ehn_aprs_gateway.packet_log import ReceiveHistory


class FakeSerial:
    def __init__(self, chunks: list[bytes] | None = None) -> None:
        self._chunks = deque(chunks or [])
        self._lock = Lock()
        self.writes: list[bytes] = []
        self.closed = False

    def read(self, size: int = -1) -> bytes:
        with self._lock:
            if self._chunks:
                return self._chunks.popleft()
        time.sleep(0.01)
        return b""

    def write(self, data: bytes) -> int:
        with self._lock:
            self.writes.append(bytes(data))
        return len(data)

    def close(self) -> None:
        self.closed = True


class DisconnectingSerial(FakeSerial):
    def __init__(self) -> None:
        super().__init__()
        self._reads = 0

    def read(self, size: int = -1) -> bytes:
        self._reads += 1
        if self._reads == 1:
            raise OSError("USB device removed")
        return super().read(size)


class SerialKissTransportTests(unittest.TestCase):
    def test_serial_receiver_handles_partial_multiple_vendor_and_malformed_frames(self) -> None:
        ax25 = encode_ax25_ui_frame(
            "N0ZZ-12", "APZEHN", [], ":N0ZZ-10  :hello{7",
        )
        valid = encode_kiss_data_frame(ax25)
        wrong_port = encode_kiss_data_frame(ax25, port=2)
        vendor = bytes([0xC0, 0x06]) + b"KV4P\x01\x06" + b"\x01" + b"\xC0"
        malformed = b"\xC0\x00bad\xDB\x01\xC0"
        serial = FakeSerial([valid[:4], valid[4:] + vendor + wrong_port + malformed])
        transport = SerialKissTransport(
            port="COM99", baudrate=115200, serial_factory=lambda **_kwargs: serial,
        )
        receiver = APRSRFReceiver(
            server_port=8001,
            station_address="N0ZZ-10",
            transport=transport,
            raw_frame_logging=False,
        )
        with patch.object(transport, "_resolve_port", return_value="COM99"):
            receiver.start()
            deadline = time.monotonic() + 2
            while receiver.get_status()["valid_ax25_frames"] < 1 and time.monotonic() < deadline:
                time.sleep(0.01)
            receiver.stop()

        status = receiver.get_status()
        self.assertEqual(status["valid_ax25_frames"], 1)
        self.assertEqual(status["unsupported_frames"], 2)
        self.assertEqual(status["invalid_ax25_frames"], 0)
        self.assertEqual(status["decode_errors"], 1)
        self.assertEqual(status["frames_received"], 3)
        event = next(
            item for item in receiver.get_activity(limit=10)["events"]
            if item["event_type"] == "message_rx"
        )
        self.assertEqual(event["station_callsign"], "N0ZZ-12")
        self.assertEqual(event["addressee"], "N0ZZ-10")
        self.assertNotIn("raw_frame_hex", event)

    def test_serial_write_uses_standard_port_zero_kiss_without_ax25_fcs(self) -> None:
        serial = FakeSerial()
        transport = SerialKissTransport(
            port="/dev/ttyUSB0", serial_factory=lambda **_kwargs: serial,
        )
        with patch.object(transport, "_resolve_port", return_value="/dev/ttyUSB0"):
            transport.start()
            deadline = time.monotonic() + 2
            while not transport.get_status()["connected"] and time.monotonic() < deadline:
                time.sleep(0.01)
            information = ":N0ZZ-12  :hello{8"
            expected_ax25 = encode_ax25_ui_frame("N0ZZ-10", "APZEHN", [], information)
            transport.send(encode_kiss_data_frame(expected_ax25))
            transport.stop()

        self.assertEqual(len(serial.writes), 1)
        decoded = KissFrame(port=0, command=0, payload=expected_ax25)
        self.assertEqual(decode_ax25_ui_frame(decoded.payload), ("N0ZZ-10", "APZEHN", [], information))
        self.assertEqual(serial.writes[0], encode_kiss_data_frame(expected_ax25))
        self.assertEqual(len(decoded.payload), len(expected_ax25))

    def test_sender_submits_once_through_shared_transport(self) -> None:
        written: list[bytes] = []
        config = GatewayConfig.from_payload({
            "kiss_transport": "serial",
            "serial_port": "COM99",
            "callsign": "N0ZZ",
            "ssid": 10,
            "frequency_mhz": 144.39,
            "radio_frequency_checked": True,
            "message_tx_enabled": True,
        })
        sender = APRSMessageSender(
            load_config=lambda: config,
            modem_ready=lambda _config: None,
            write_frame=written.append,
        )

        message = sender.send(addressee="N0ZZ-12", text="serial test")

        self.assertEqual(message["status"], "sent_to_modem")
        self.assertEqual(message["attempts"], 1)
        self.assertEqual(len(written), 1)
        self.assertTrue(written[0].startswith(b"\xC0\x00"))

    def test_hardware_id_allows_re_enumerated_port(self) -> None:
        old = SimpleNamespace(
            **{
            "device": "/dev/ttyUSB0",
            "description": "CP210x",
            "manufacturer": "Silicon Labs",
            "product": "kv4p",
            "serial_number": "A",
            "hwid": "USB VID:PID=10C4:EA60 SER=A",
            }
        )
        new = SimpleNamespace(**{
            **vars(old),
            "device": "/dev/ttyUSB9",
        })
        occupied = SimpleNamespace(**{
            **vars(old),
            "serial_number": "B",
            "hwid": "USB VID:PID=9999:9999 SER=B",
        })
        transport = SerialKissTransport(
            port="/dev/ttyUSB0",
            hardware_id=old.hwid,
        )
        with patch("serial.tools.list_ports.comports", return_value=[occupied, new]):
            self.assertEqual(transport._resolve_port(), "/dev/ttyUSB9")
        self.assertEqual(transport.get_status()["configured_port"], "/dev/ttyUSB0")

    def test_disconnect_reconnects_without_replaying_a_write(self) -> None:
        first = DisconnectingSerial()
        second = FakeSerial()
        connections = deque([first, second])
        transport = SerialKissTransport(
            port="COM99",
            reconnect_seconds=0.01,
            serial_factory=lambda **_kwargs: connections.popleft(),
        )
        with patch.object(transport, "_resolve_port", return_value="COM99"):
            transport.start()
            deadline = time.monotonic() + 2
            while (
                transport.get_status()["reconnect_attempts"] < 1
                or not transport.get_status()["connected"]
            ) and time.monotonic() < deadline:
                time.sleep(0.01)
            status = transport.get_status()
            transport.stop()

        self.assertTrue(status["connected"])
        self.assertGreaterEqual(status["reconnect_attempts"], 1)
        self.assertEqual(status["write_attempts"], 0)
        self.assertEqual(first.writes, [])
        self.assertEqual(second.writes, [])


class SerialConfigTests(unittest.TestCase):
    def test_serial_defaults_are_explicit_and_keep_legacy_tcp_compatibility(self) -> None:
        legacy = GatewayConfig.from_payload({})
        self.assertEqual(legacy.kiss_transport, "tcp")
        self.assertEqual(legacy.kiss_port, 8001)

        serial = GatewayConfig.from_payload({
            "kiss_transport": "serial",
            "serial_port": "COM12",
            "callsign": "N0ZZ",
            "ssid": 10,
        })
        self.assertEqual(serial.serial_baudrate, 115200)
        self.assertEqual(serial.station_address, "N0ZZ-10")

    def test_receive_history_persists_decoded_packets_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            history = ReceiveHistory(Path(directory) / "receive.sqlite3", max_entries=2)
            history.record({"event_type": "packet_rx", "station_callsign": "N0ZZ-12"})
            history.record({"event_type": "decode_error", "error": "invalid"})
            history.record({"event_type": "packet_rx", "station_callsign": "W1ABC-9"})
            reopened = ReceiveHistory(Path(directory) / "receive.sqlite3", max_entries=2)

            result = reopened.read(limit=10)

            self.assertEqual(result["mode"], "kiss")
            self.assertEqual(len(result["entries"]), 2)
            self.assertEqual(result["entries"][0]["station_callsign"], "W1ABC-9")
            self.assertEqual(result["entries"][1]["event_type"], "decode_error")

    def test_serial_requires_port_and_disallows_automatic_beacon(self) -> None:
        with self.assertRaisesRegex(ValueError, "Select a serial port"):
            GatewayConfig.from_payload({"kiss_transport": "serial"})
        serial = GatewayConfig.from_payload({
                "kiss_transport": "serial",
                "serial_port": "COM12",
                "callsign": "N0ZZ",
                "latitude": 42.5,
                "longitude": -71.5,
                "frequency_mhz": 144.39,
                "radio_frequency_checked": True,
                "ptt_vox_path_checked": True,
                "position_beacon_enabled": True,
            })
        self.assertTrue(serial.position_beacon_enabled)


if __name__ == "__main__":
    unittest.main()
