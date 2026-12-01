from __future__ import annotations

import json
from pathlib import Path
import socket
import tempfile
from threading import Thread
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from ehn_aprs_gateway.config import ConfigStore, GatewayConfig, render_direwolf_config
from ehn_aprs_gateway.direwolf import DireWolfController
from ehn_aprs_gateway.server import APRSGatewayServer
from ehn_aprs_gateway.protocol import KissFrame, encode_ax25_ui_frame


class GatewayConfigTests(unittest.TestCase):
    def test_tx_delay_roundtrips_and_renders_only_when_configured(self) -> None:
        self.assertNotIn("TXDELAY", render_direwolf_config(GatewayConfig(callsign="N0ZZ")))
        for value in (0, 140, 255):
            with self.subTest(value=value):
                config = GatewayConfig.from_payload({"callsign": "N0ZZ", "tx_delay": value})
                self.assertEqual(config.as_dict()["tx_delay"], value)
                self.assertIn(f"\nTXDELAY {value}\n", render_direwolf_config(config))
        for value in (-1, 256, True, 1.5, "140"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                GatewayConfig.from_payload({"tx_delay": value})

    def test_normalizes_identity_and_validates_position(self) -> None:
        config = GatewayConfig.from_payload(
            {
                "callsign": "w1abc",
                "ssid": 9,
                "latitude": 42.5,
                "longitude": -71.5,
            }
        )

        self.assertEqual(config.callsign, "W1ABC")
        self.assertEqual(config.station_address, "W1ABC-9")
        self.assertEqual(config.latitude, 42.5)
        self.assertEqual(config.longitude, -71.5)
        self.assertFalse(config.radio_frequency_checked)
        self.assertFalse(config.ptt_vox_path_checked)

    def test_rejects_invalid_callsign_position_and_non_loopback_kiss(self) -> None:
        with self.subTest("callsign"):
            with self.assertRaisesRegex(ValueError, "without an SSID"):
                GatewayConfig.from_payload({"callsign": "W1ABC-9"})
        with self.subTest("partial position"):
            with self.assertRaisesRegex(ValueError, "configured together"):
                GatewayConfig.from_payload({"latitude": 42.5})
        with self.subTest("out-of-range position"):
            with self.assertRaisesRegex(ValueError, "between -90 and 90"):
                GatewayConfig.from_payload({"latitude": 91, "longitude": 0})
        with self.subTest("non-loopback KISS"):
            with self.assertRaisesRegex(ValueError, "loopback"):
                GatewayConfig.from_payload({"kiss_host": "192.168.1.10"})
        with self.subTest("audio identifier injection"):
            with self.assertRaisesRegex(ValueError, "control characters"):
                GatewayConfig.from_payload({"audio_input_device": "AB13X\nPTT GPIO 1"})
        with self.subTest("audio output identifier injection"):
            with self.assertRaisesRegex(ValueError, "Audio output device"):
                GatewayConfig.from_payload({"audio_output_device": "AB13X\nPTT GPIO 1"})
        with self.subTest("unsupported modem profile"):
            with self.assertRaisesRegex(ValueError, "supported Dire Wolf modem"):
                GatewayConfig.from_payload({"modem_profile": "custom"})
        with self.subTest("serial PTT requires a port"):
            with self.assertRaisesRegex(ValueError, "COM port"):
                GatewayConfig.from_payload({"ptt_mode": "serial_rts"})
        with self.subTest("invalid serial PTT port"):
            with self.assertRaisesRegex(ValueError, "such as COM3"):
                GatewayConfig.from_payload(
                    {"ptt_mode": "serial_dtr", "ptt_serial_port": "USB1"}
                )
        with self.subTest("CAT is unavailable in this Windows setup"):
            with self.assertRaisesRegex(ValueError, "supported by this Windows"):
                GatewayConfig.from_payload({"ptt_mode": "hamlib"})

    def test_position_comment_is_saved_and_rendered_without_enabling_beacon(self) -> None:
        payload = {
            "callsign": "N0ZZ", "latitude": 42.5, "longitude": -71.5,
            "frequency_mhz": 144.39, "audio_output_device": "USB",
            "radio_frequency_checked": True, "ptt_vox_path_checked": True,
            "position_beacon_comment": "emergencyham.net NNJ Gateway",
        }
        config = GatewayConfig.from_payload(payload)
        self.assertNotIn("PBEACON", render_direwolf_config(config))
        restored = GatewayConfig.from_payload({**config.as_dict(), "position_beacon_enabled": True})
        self.assertIn('comment="emergencyham.net NNJ Gateway"\n', render_direwolf_config(restored))
        for value in ('"\nPTT COM1 RTS', "bad\rcomment", "bad\\comment", "\u00e9", "x" * 44, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                GatewayConfig.from_payload({"position_beacon_comment": value})

    def test_position_beacon_is_opt_in_and_requires_transmit_readiness(self) -> None:
        disabled = GatewayConfig.from_payload(
            {
                "callsign": "W1ABC",
                "latitude": 42.5,
                "longitude": -71.5,
            }
        )
        self.assertFalse(disabled.position_beacon_enabled)
        self.assertNotIn("PBEACON", render_direwolf_config(disabled))

        ready = GatewayConfig.from_payload(
            {
                "callsign": "W1ABC",
                "ssid": 9,
                "latitude": 42.5,
                "longitude": -71.5,
                "frequency_mhz": 144.39,
                "audio_output_device": "AB13X",
                "radio_frequency_checked": True,
                "ptt_vox_path_checked": True,
                "position_beacon_enabled": True,
                "position_beacon_interval_minutes": 15,
            }
        )
        generated = render_direwolf_config(ready)
        self.assertIn(
            'PBEACON delay=0:30 every=15:00 symbol="-" '
            'lat=42^30.00N long=071^30.00W comment="EHN APRS Gateway"',
            generated,
        )

        with self.subTest("missing coordinates"):
            with self.assertRaisesRegex(ValueError, "latitude and longitude"):
                GatewayConfig.from_payload(
                    {
                        "position_beacon_enabled": True,
                        "frequency_mhz": 144.39,
                        "audio_output_device": "AB13X",
                        "radio_frequency_checked": True,
                        "ptt_vox_path_checked": True,
                    }
                )
        with self.subTest("missing transmit audio output"):
            with self.assertRaisesRegex(ValueError, "audio output"):
                GatewayConfig.from_payload(
                    {
                        **ready.as_dict(),
                        "audio_output_device": "null",
                    }
                )
        with self.subTest("missing radio check"):
            with self.assertRaisesRegex(ValueError, "radio frequency"):
                GatewayConfig.from_payload(
                    {
                        **ready.as_dict(),
                        "radio_frequency_checked": False,
                    }
                )
        with self.subTest("missing PTT check"):
            with self.assertRaisesRegex(ValueError, "audio/PTT path"):
                GatewayConfig.from_payload(
                    {
                        **ready.as_dict(),
                        "ptt_vox_path_checked": False,
                    }
                )
        with self.subTest("interval below minimum"):
            with self.assertRaisesRegex(ValueError, "between 5 and 1440"):
                GatewayConfig.from_payload(
                    {
                        **ready.as_dict(),
                        "position_beacon_interval_minutes": 4,
                    }
                )

    def test_persists_only_validated_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            store = ConfigStore(path)
            saved = store.save({"callsign": "N0CALL", "ssid": 2})

            self.assertEqual(store.load(), saved)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["callsign"], "N0CALL")

            with self.assertRaisesRegex(ValueError, "SSID"):
                store.save({"callsign": "N0CALL", "ssid": 16})
            self.assertEqual(store.load(), saved)

    def test_generates_direwolf_config_from_gateway_settings(self) -> None:
        config = GatewayConfig.from_payload(
            {
                "callsign": "W1ABC",
                "ssid": 9,
                "audio_input_device": "AB13X",
                "modem_profile": "1200-afsk",
                "kiss_port": 8001,
            }
        )

        generated = render_direwolf_config(config)
        self.assertIn("MYCALL W1ABC-9", generated)
        self.assertIn("ADEVICE AB13X null", generated)
        self.assertIn("MODEM 1200", generated)
        self.assertIn("KISSPORT 8001", generated)
        self.assertNotIn("\nPTT", generated)
        self.assertNotIn("LOGDIR", generated)

        logged = render_direwolf_config(config, packet_log_dir=Path("C:/gateway/direwolf-packets"))
        self.assertIn(f"LOGDIR {Path('C:/gateway/direwolf-packets')}\n", logged)
        for unusable in (Path("C:/My Gateway/packets"), Path("C:/" + "x" * 80)):
            with self.subTest(path=str(unusable)):
                self.assertNotIn("LOGDIR", render_direwolf_config(config, packet_log_dir=unusable))

        serial_config = GatewayConfig.from_payload(
            {
                **config.as_dict(),
                "audio_output_device": "AB13X",
                "modem_profile": "9600-g3ruh",
                "ptt_mode": "serial_rts",
                "ptt_serial_port": "com12",
            }
        )
        generated = render_direwolf_config(serial_config)
        self.assertIn("ADEVICE AB13X AB13X", generated)
        self.assertIn("MODEM 9600", generated)
        self.assertIn("PTT COM12 RTS", generated)

        dtr_config = GatewayConfig.from_payload(
            {
                **config.as_dict(),
                "modem_profile": "2400-qpsk",
                "ptt_mode": "serial_dtr",
                "ptt_serial_port": "COM3",
            }
        )
        generated = render_direwolf_config(dtr_config)
        self.assertIn("MODEM 2400", generated)
        self.assertIn("PTT COM3 DTR", generated)

        with self.assertRaisesRegex(ValueError, "callsign"):
            render_direwolf_config(GatewayConfig())


class FakeProcess:
    def __init__(self) -> None:
        self.pid = 4321
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.returncode = 0

    def wait(self, *, timeout: float) -> int:
        return 0 if self.returncode is not None else -1

    def kill(self) -> None:
        self.returncode = -9


class DireWolfControllerTests(unittest.TestCase):
    def test_starts_stops_and_tracks_applied_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            executable = root / "direwolf.exe"
            executable.write_bytes(b"test executable placeholder")
            config = GatewayConfig.from_payload(
                {
                    "callsign": "W1ABC",
                    "ssid": 9,
                    "direwolf_executable": str(executable),
                    "audio_output_device": "USB",
                    "frequency_mhz": 144.39,
                    "radio_frequency_checked": True,
                    "ptt_vox_path_checked": True,
                }
            )
            processes: list[FakeProcess] = []
            commands: list[tuple[list[str], dict[str, object]]] = []

            def popen_factory(command: list[str], **kwargs: object) -> FakeProcess:
                commands.append((command, kwargs))
                process = FakeProcess()
                processes.append(process)
                return process

            controller = DireWolfController(
                config_path=root / "gateway.direwolf.conf",
                log_path=root / "direwolf.log",
                packet_log_dir=root / "direwolf-packets",
                popen_factory=popen_factory,
            )
            started = controller.start(config)

            self.assertEqual(started["status"], "running")
            self.assertTrue(started["configuration_applied"])
            self.assertTrue(started["packet_log_active"])
            self.assertTrue((root / "direwolf-packets").is_dir())
            self.assertIn(
                f"LOGDIR {root / 'direwolf-packets'}",
                (root / "gateway.direwolf.conf").read_text(encoding="utf-8"),
            )
            self.assertIn("MYCALL W1ABC-9", (root / "gateway.direwolf.conf").read_text(encoding="utf-8"))
            self.assertEqual(commands[0][0][0], str(executable.resolve()))
            self.assertEqual(commands[0][0][1], "-c")
            self.assertNotIn("shell", commands[0][1])
            with self.assertRaisesRegex(RuntimeError, "already running"):
                controller.start(config)

            ack_enabled = GatewayConfig.from_payload({**config.as_dict(), "auto_ack_enabled": True})
            self.assertTrue(controller.get_status(ack_enabled)["configuration_applied"])

            edited = GatewayConfig.from_payload(
                {
                    **config.as_dict(),
                    "audio_input_device": "AB13X2",
                }
            )
            self.assertFalse(controller.get_status(edited)["configuration_applied"])
            stopped = controller.stop()
            self.assertEqual(stopped["status"], "stopped")
            self.assertFalse(stopped["packet_log_active"])
            self.assertEqual(stopped["exit_code"], 0)
            self.assertEqual(processes[0].returncode, 0)


class GatewaySetupServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        kiss_port = probe.getsockname()[1]
        probe.close()
        config_store = ConfigStore(Path(self.temp_dir.name) / "config.json")
        config_store.save({"kiss_port": kiss_port})
        self.server = APRSGatewayServer(
            ("127.0.0.1", 0),
            config_store,
        )
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.base_url = f"http://{host}:{port}"
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if self._get_json("/api/v1/status")["activity_available"]:
                break
            time.sleep(0.01)

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.temp_dir.cleanup()

    def test_serves_standalone_ui_and_honest_modem_status(self) -> None:
        with urlopen(self.base_url, timeout=3) as response:
            html = response.read().decode("utf-8")
            self.assertEqual(response.headers.get_content_type(), "text/html")
            self.assertEqual(response.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("APRS Gateway", html)
        self.assertIn("Dire Wolf controls", html)
        self.assertIn("APRS station address", html)
        self.assertIn("Automatic position beacon", html)
        self.assertIn("position_beacon_enabled", html)
        self.assertIn('value="serial_rts"', html)
        self.assertIn('id="kissTransport"', html)
        self.assertIn('value="serial"', html)
        self.assertIn("Discover serial ports", html)
        self.assertIn("CAT / Hamlib (not supported by this Windows Dire Wolf build)", html)
        self.assertIn('value="19200-g3ruh"', html)

        status = self._get_json("/api/v1/status")
        self.assertEqual(status["service_status"], "running")
        self.assertEqual(status["api_version"], 1)
        self.assertEqual(status["gateway_id"], "aprs-rf-gateway")
        self.assertIn(status["receiver_status"], {"connecting", "reconnecting"})
        self.assertFalse(status["position_beacon_enabled"])
        self.assertEqual(status["direwolf"]["status"], "stopped")
        self.assertEqual(status["kiss_listener"]["status"], "unreachable")
        self.assertFalse(status["can_start"])
        self.assertTrue(status["activity_available"])
        self.assertEqual(status["packet_count"], 0)
        self.assertEqual(status["transport"], "tcp")
        self.assertEqual(status["kiss_transport"]["transport"], "tcp")

    def test_activity_api_is_versioned_and_supports_event_cursors(self) -> None:
        activity = self._get_json("/api/v1/activity?limit=25")
        self.assertEqual(activity["api_version"], 1)
        self.assertTrue(activity["activity_available"])
        self.assertEqual(activity["positions"], [])
        self.assertEqual(activity["events"], [])
        self.assertEqual(activity["next_cursor"], "0")
        self.assertFalse(activity["has_more"])
        self.assertEqual(activity["limit"], 25)

        cursor = self._get_json("/api/v1/activity?limit=25&cursor=0")
        self.assertEqual(cursor["next_cursor"], "0")

        with self.assertRaises(HTTPError) as error:
            urlopen(f"{self.base_url}/api/v1/activity?limit=101", timeout=3)
        self.assertEqual(error.exception.code, 400)
        error.exception.close()

    def test_kiss_packet_log_persists_receive_activity(self) -> None:
        frame = encode_ax25_ui_frame("N0ZZ-12", "APZEHN", [], ":N0ZZ-10  :hello{7")
        self.server.receiver._record_frame(KissFrame(port=0, command=0, payload=frame))

        payload = self._get_json("/api/v1/kiss/packet-log?limit=10")

        self.assertEqual(payload["mode"], "kiss")
        self.assertEqual(payload["entries"][0]["station_callsign"], "N0ZZ-12")
        self.assertEqual(payload["entries"][0]["addressee"], "N0ZZ-10")
        self.assertEqual(payload["entries"][0]["message_id"], "7")
        self.assertTrue(payload["file"].endswith("receive-history.sqlite3"))
        self.assertEqual(
            payload["entries"][0]["packet"],
            "N0ZZ-12>APZEHN::N0ZZ-10  :hello{7",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(f"{self.base_url}/api/v1/activity?cursor=not-a-number", timeout=3)
        self.assertEqual(error.exception.code, 400)
        error.exception.close()

    def test_saves_gateway_owned_config_and_reports_station_address(self) -> None:
        result = self._post_json(
            "/api/v1/config",
            {
                "callsign": "w1abc",
                "ssid": 9,
                "latitude": 42.5,
                "longitude": -71.5,
                "frequency_mhz": 144.39,
                "audio_input_device": "AB13X",
                "audio_output_device": "null",
                "modem_profile": "9600-g3ruh",
                "kiss_host": "127.0.0.1",
                "kiss_port": 8001,
                "direwolf_executable": "",
                "radio_frequency_checked": True,
                "ptt_vox_path_checked": True,
                "ptt_mode": "serial_dtr",
                "ptt_serial_port": "COM8",
            },
        )

        self.assertEqual(result["station_address"], "W1ABC-9")
        self.assertEqual(result["config"]["callsign"], "W1ABC")
        self.assertEqual(result["config"]["audio_output_device"], "null")
        self.assertTrue(result["config"]["ptt_vox_path_checked"])
        self.assertEqual(result["config"]["modem_profile"], "9600-g3ruh")
        self.assertEqual(result["config"]["ptt_mode"], "serial_dtr")
        self.assertEqual(result["config"]["ptt_serial_port"], "COM8")
        self.assertEqual(
            self._get_json("/api/v1/config")["config"]["longitude"],
            -71.5,
        )

    def test_enabling_beacon_preserves_previously_saved_comment(self) -> None:
        saved = self._post_json("/api/v1/config", {
            "callsign": "N0ZZ", "latitude": 42.5, "longitude": -71.5,
            "frequency_mhz": 144.39, "audio_output_device": "USB",
            "radio_frequency_checked": True, "ptt_vox_path_checked": True,
            "position_beacon_comment": "Local gateway",
        })["config"]
        saved["position_beacon_enabled"] = True
        self._post_json("/api/v1/config", saved)
        config = self._get_json("/api/v1/config")["config"]
        self.assertTrue(config["position_beacon_enabled"])
        self.assertEqual(config["position_beacon_comment"], "Local gateway")

    def test_start_requires_configured_executable_and_stop_is_idempotent(self) -> None:
        with self.assertRaises(HTTPError) as error:
            self._post_control("/api/v1/direwolf/start")
        self.assertEqual(error.exception.code, 400)
        error.exception.close()

        stopped = self._post_control("/api/v1/direwolf/stop")
        self.assertEqual(stopped["direwolf"]["status"], "stopped")

    def test_api_controls_managed_direwolf_process(self) -> None:
        executable = Path(self.temp_dir.name) / "direwolf.exe"
        executable.write_bytes(b"test executable placeholder")
        self.server.config_store.save(
            {
                "callsign": "N0CALL",
                "direwolf_executable": str(executable),
            }
        )
        self.server.direwolf = DireWolfController(
            config_path=Path(self.temp_dir.name) / "gateway.direwolf.conf",
            log_path=Path(self.temp_dir.name) / "direwolf.log",
            popen_factory=lambda *args, **kwargs: FakeProcess(),
        )

        started = self._post_control("/api/v1/direwolf/start")
        self.assertEqual(started["direwolf"]["status"], "running")
        self.assertTrue(started["direwolf"]["configuration_applied"])

        stopped = self._post_control("/api/v1/direwolf/stop")
        self.assertEqual(stopped["direwolf"]["status"], "stopped")

    def test_validation_does_not_save_and_invalid_config_is_rejected(self) -> None:
        validated = self._post_json(
            "/api/v1/config/validate",
            {"callsign": "N0CALL", "ssid": 0},
        )
        self.assertTrue(validated["valid"])
        self.assertEqual(self._get_json("/api/v1/config")["config"]["callsign"], "")

        error = self._post_error(
            "/api/v1/config",
            {"callsign": "N0CALL-1", "ssid": 0},
        )
        try:
            self.assertEqual(error.code, 400)
            self.assertIn("without an SSID", json.loads(error.read())["error"])
        finally:
            error.close()

    def test_packet_log_endpoint_reads_newest_direwolf_logdir_entries(self) -> None:
        empty = self._get_json("/api/v1/direwolf/packet-log")
        self.assertEqual(empty["entries"], [])
        self.assertFalse(empty["logging_active"])
        self.assertEqual(empty["direwolf_status"], "stopped")

        log_dir = Path(self.temp_dir.name) / "direwolf-packets"
        log_dir.mkdir()
        (log_dir / "2020-01-01.log").write_text(
            "chan,utime,isotime,source,heard,level,error,dti,name,symbol,latitude,longitude,"
            "speed,course,altitude,frequency,offset,tone,system,status,telemetry,comment\n"
            '0,1577836800,2020-01-01T00:00:00Z,N0ZZ-12,N0ZZ-12,5(2/1),0,!,,/>,42.500000,'
            '-71.500000,,,,,,,PinPoint,,,"PinPoint APRS, v2.2"\n'
            "0,1577836860,2020-01-01T00:01:00Z,W1XYZ-10,N0CALL-1,34(9/8),0,>,,,,,,,,,,,,,,status\n",
            encoding="utf-8",
        )
        payload = self._get_json("/api/v1/direwolf/packet-log?limit=1")
        self.assertEqual(len(payload["entries"]), 1)
        self.assertEqual(payload["entries"][0]["source"], "W1XYZ-10")
        self.assertEqual(payload["entries"][0]["level_value"], 34)

        both = self._get_json("/api/v1/direwolf/packet-log")
        self.assertEqual([entry["source"] for entry in both["entries"]], ["W1XYZ-10", "N0ZZ-12"])
        self.assertEqual(both["entries"][1]["comment"], "PinPoint APRS, v2.2")
        self.assertEqual(both["entries"][1]["level_value"], 5)

        with (log_dir / "2020-01-01.log").open("a", encoding="utf-8") as file:
            file.write("0,1577836920,2020-01-01T00:02:00Z,PARTIAL")
        partial = self._get_json("/api/v1/direwolf/packet-log")
        self.assertEqual(partial["entries"][0]["source"], "W1XYZ-10")

        for query in ("limit=0", "limit=201", "limit=x", "other=1"):
            with self.subTest(query=query):
                with self.assertRaises(HTTPError) as error:
                    urlopen(f"{self.base_url}/api/v1/direwolf/packet-log?{query}", timeout=3)
                self.assertEqual(error.exception.code, 400)
                error.exception.close()

    def test_packet_log_endpoint_handles_bare_carriage_return_in_csv_field(self) -> None:
        log_dir = Path(self.temp_dir.name) / "direwolf-packets"
        log_dir.mkdir()
        (log_dir / "2020-01-02.log").write_bytes(
            b"0,1577923200,2020-01-02T00:00:00Z,N0ZZ-12,N0ZZ-12,7(2/1),0,:,"
            b",/>,,,,,,,,,PinPoint\rAPRS,,,test from local\r\n"
            b"0,1577923260,2020-01-02T00:01:00Z,W1XYZ-10,N0CALL-1,34(9/8),0,>,"
            b",,,,,,,,,,,,,status\r\n"
        )

        payload = self._get_json("/api/v1/direwolf/packet-log")

        self.assertEqual([entry["source"] for entry in payload["entries"]], ["W1XYZ-10", "N0ZZ-12"])
        self.assertEqual(payload["entries"][1]["system"], "PinPoint APRS")
        self.assertEqual(payload["entries"][1]["comment"], "test from local")

    def test_transmit_log_returns_persistent_local_frames_without_inventing_timestamps(self) -> None:
        self.assertEqual(self._get_json("/api/v1/direwolf/transmit-log")["entries"], [])
        path = self.server.direwolf.log_path
        path.write_text(
            "[0.5] RX>APRS:received\n"
            "[0L] N0CALL>APDW18:!1234.56N/12345.67W test beacon\n"
            "[0L] N0CALL>APZEHN::W1ABC-7  :ack2\n"
            "[0L] N0CALL>APZEHN::W1ABC-7  :hello{3\n"
            "[0L] incomplete",
            encoding="utf-8",
        )
        entries = self._get_json("/api/v1/direwolf/transmit-log?limit=2")["entries"]
        self.assertEqual(entries, [
            {"frame": "N0CALL>APZEHN::W1ABC-7  :hello{3"},
            {"frame": "N0CALL>APZEHN::W1ABC-7  :ack2"},
        ])
        self.assertEqual(len(self._get_json("/api/v1/direwolf/transmit-log")["entries"]), 3)
        for query in ("limit=0", "limit=201", "limit=x", "other=1"):
            with self.subTest(query=query), self.assertRaises(HTTPError) as error:
                urlopen(f"{self.base_url}/api/v1/direwolf/transmit-log?{query}", timeout=3)
            self.assertEqual(error.exception.code, 400)
            error.exception.close()

    def test_transmit_history_endpoint_surfaces_persistent_events(self) -> None:
        self.server.transmit_history.record("auto_ack", {"status": "sent_to_modem", "addressee": "N0CALL"})
        history = self._get_json("/api/v1/transmit-history")
        self.assertIsNone(history["recording_error"])
        self.assertEqual(history["entries"][0]["kind"], "auto_ack")
        self.assertEqual(history["entries"][0]["detail"]["status"], "sent_to_modem")
        with self.assertRaises(HTTPError) as error:
            urlopen(f"{self.base_url}/api/v1/transmit-history?limit=201", timeout=3)
        self.assertEqual(error.exception.code, 400)
        error.exception.close()

    def test_rejects_non_local_origin_and_host(self) -> None:
        origin_error = self._post_error(
            "/api/v1/config",
            {"callsign": "N0CALL"},
            headers={"Origin": "http://example.com"},
        )
        self.assertEqual(origin_error.code, 403)
        origin_error.close()

        request = Request(f"{self.base_url}/api/v1/status", headers={"Host": "example.com"})
        with self.assertRaises(HTTPError) as error:
            urlopen(request, timeout=3)
        self.assertEqual(error.exception.code, 400)
        error.exception.close()

    def test_explicit_lan_access_keeps_loopback_available(self) -> None:
        config_store = ConfigStore(Path(self.temp_dir.name) / "lan.json")
        with self.assertRaisesRegex(ValueError, "LAN address"):
            APRSGatewayServer(("0.0.0.0", 0), config_store)
        server = APRSGatewayServer(("0.0.0.0", 0), config_store, lan_address="192.168.1.96")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            base_url = f"http://127.0.0.1:{port}"
            with urlopen(f"{base_url}/api/v1/status", timeout=3) as response:
                self.assertEqual(response.status, 200)
            request = Request(
                f"{base_url}/api/v1/config/validate",
                data=b'{"callsign":"N0CALL"}',
                headers={
                    "Host": f"192.168.1.96:{port}",
                    "Origin": f"http://192.168.1.96:{port}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urlopen(request, timeout=3) as response:
                self.assertTrue(json.load(response)["valid"])
            request.add_header("Origin", "http://example.com")
            with self.assertRaises(HTTPError) as error:
                urlopen(request, timeout=3)
            self.assertEqual(error.exception.code, 403)
            error.exception.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

    def _get_json(self, path: str) -> dict[str, object]:
        with urlopen(f"{self.base_url}{path}", timeout=3) as response:
            return json.loads(response.read())

    def _post_json(self, path: str, payload: dict[str, object]) -> dict[str, object]:
        request = Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=3) as response:
            return json.loads(response.read())

    def _post_error(
        self,
        path: str,
        payload: dict[str, object],
        *,
        headers: dict[str, str] | None = None,
    ) -> HTTPError:
        request_headers = {"Content-Type": "application/json", **(headers or {})}
        request = Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers=request_headers,
            method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request, timeout=3)
        return error.exception

    def _post_control(self, path: str) -> dict[str, object]:
        request = Request(f"{self.base_url}{path}", method="POST")
        with urlopen(request, timeout=3) as response:
            return json.loads(response.read())


if __name__ == "__main__":
    unittest.main()
