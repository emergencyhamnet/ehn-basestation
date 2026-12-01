from __future__ import annotations

from http import HTTPStatus
import json
from pathlib import Path
import socket
import tempfile
from threading import Thread
import unittest
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from ehn_aprs_gateway.config import ConfigStore, GatewayConfig
from ehn_aprs_gateway.outbound import (
    APRSMessageSender, MessageRateLimitedError, MessageTxDisabledError, MessageTxUnavailableError,
)
from ehn_aprs_gateway.protocol import (
    KissFrame, KissStreamDecoder, decode_ax25_ui_frame, encode_ax25_ui_frame, encode_kiss_data_frame,
    format_aprs_message,
)
from ehn_aprs_gateway.receiver import APRSRFReceiver
from ehn_aprs_gateway.server import APRSGatewayServer
from ehn_aprs_gateway.transmit_log import TransmitHistory
from ehn_basestation.app.workbench_server import send_aprs_rf_message_payload
from ehn_basestation.directory.aprs_delivery import APRSDeliveryDispatcher
from ehn_basestation.directory.delivery_store import DeliveryStore
from ehn_basestation.directory.directory_store import DirectoryStore
from ehn_basestation.gateways.aprs.api_client import APRSGatewayAPIClient, APRSGatewayAPIError


_TX_CONFIG = {
    "callsign": "N0ZZ", "ssid": 10, "frequency_mhz": 144.39, "audio_output_device": "AB13X",
    "radio_frequency_checked": True, "ptt_vox_path_checked": True, "message_tx_enabled": True,
}


class FakeKissListener:
    def __init__(self) -> None:
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(8)
        self._listener.settimeout(0.2)
        self.port = self._listener.getsockname()[1]
        self.frames: list[KissFrame] = []
        self._running = True
        self._thread = Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while self._running:
            try:
                connection, _ = self._listener.accept()
            except (socket.timeout, OSError):
                continue
            decoder = KissStreamDecoder()
            with connection:
                connection.settimeout(1)
                while True:
                    try:
                        chunk = connection.recv(4096)
                    except (socket.timeout, OSError):
                        break
                    if not chunk:
                        break
                    self.frames.extend(decoder.feed(chunk))

    def wait_for(self, count: int) -> list[KissFrame]:
        import time
        deadline = time.monotonic() + 3
        while len(self.frames) < count and time.monotonic() < deadline:
            time.sleep(0.01)
        return list(self.frames)

    def close(self) -> None:
        self._running = False
        self._listener.close()
        self._thread.join(timeout=2)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class ProtocolEncodingTests(unittest.TestCase):
    def test_encoded_message_frame_round_trips_through_decoder(self) -> None:
        information = format_aprs_message("n0call-7", "Hello EHN", "42")
        self.assertEqual(information, ":N0CALL-7 :Hello EHN{42")
        frame = encode_ax25_ui_frame("N0ZZ-10", "APZEHN", [], information)
        self.assertEqual(decode_ax25_ui_frame(frame), ("N0ZZ-10", "APZEHN", [], information))
        frames = KissStreamDecoder().feed(encode_kiss_data_frame(frame))
        self.assertEqual(frames, [KissFrame(port=0, command=0, payload=frame)])

    def test_kiss_encoder_escapes_frame_delimiters(self) -> None:
        encoded = encode_kiss_data_frame(bytes([0x01, 0xC0, 0xDB]))
        self.assertEqual(encoded, bytes([0xC0, 0x00, 0x01, 0xDB, 0xDC, 0xDB, 0xDD, 0xC0]))

    def test_message_text_rules_are_enforced(self) -> None:
        for text in ("", "x" * 68, "bad{brace", "pipe|", "tilde~", "caf\u00e9"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                format_aprs_message("N0CALL", text, "1")


class MessageTxConfigTests(unittest.TestCase):
    def test_message_tx_is_off_by_default_and_requires_radio_checks(self) -> None:
        self.assertFalse(GatewayConfig().message_tx_enabled)
        self.assertTrue(GatewayConfig.from_payload(_TX_CONFIG).message_tx_enabled)
        for missing in ("audio_output_device", "radio_frequency_checked", "ptt_vox_path_checked", "callsign"):
            payload = dict(_TX_CONFIG)
            payload[missing] = {"audio_output_device": "null", "callsign": ""}.get(missing, False)
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                GatewayConfig.from_payload(payload)


class APRSMessageSenderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.kiss = FakeKissListener()
        self.addCleanup(self.kiss.close)
        self.config = GatewayConfig.from_payload({**_TX_CONFIG, "kiss_port": self.kiss.port})
        self.block_reason: str | None = None
        self.clock = FakeClock()
        self.sender = APRSMessageSender(
            load_config=lambda: self.config,
            modem_ready=lambda _config: self.block_reason,
            monotonic=self.clock,
        )

    def test_send_writes_one_exact_kiss_frame(self) -> None:
        message = self.sender.send(addressee="n0call-7", text="  Hello EHN  ")
        frames = self.kiss.wait_for(1)
        self.assertEqual(len(frames), 1)
        self.assertEqual(
            decode_ax25_ui_frame(frames[0].payload),
            ("N0ZZ-10", "APZEHN", [], f":N0CALL-7 :Hello EHN{{{message['message_id']}"),
        )
        self.assertEqual(message["status"], "sent_to_modem")
        self.assertEqual((message["attempts"], message["max_attempts"]), (1, 4))

    def test_persistent_history_records_retry_ack_and_does_not_replay(self) -> None:
        from datetime import datetime, timezone

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.sqlite3"
            history = TransmitHistory(path, max_entries=5)
            self.sender = APRSMessageSender(
                load_config=lambda: self.config, modem_ready=lambda _: None,
                monotonic=self.clock, record_history=history.record,
            )
            message = self.sender.send(addressee="N0CALL-7", text="test")
            self.clock.now += 30
            self.sender.process_due()
            self.assertTrue(self.sender.handle_control(
                sender="N0CALL-7", addressee="N0ZZ-10", message_class="ack", message_id=message["message_id"],
            ))
            self.config = GatewayConfig.from_payload({**_TX_CONFIG, "kiss_port": self.kiss.port, "auto_ack_enabled": True})
            self.sender.acknowledge({
                "event_id": "test", "sender_endpoint": "N0CALL-7", "addressee": "N0ZZ-10",
                "received_at_utc": datetime.now(timezone.utc).isoformat(), "message_id": "123",
            })
            restarted_history = TransmitHistory(path, max_entries=5)
            entries = restarted_history.read()["entries"]
            self.assertEqual(len(entries), 5)
            self.assertEqual([entry["kind"] for entry in entries[:2]], ["auto_ack", "auto_ack"])
            self.assertEqual(entries[0]["detail"]["status"], "sent_to_modem")
            self.assertEqual(entries[2]["detail"]["status"], "acked")
            self.assertEqual(entries[3]["detail"]["attempts"], 2)
            restarted = APRSMessageSender(
                load_config=lambda: self.config, modem_ready=lambda _: None,
                monotonic=self.clock, record_history=restarted_history.record,
            )
            restarted.process_due()
            self.assertEqual(restarted.list_messages(), [])
            self.assertEqual(len(self.kiss.wait_for(3)), 3)

    def test_history_write_failure_is_visible_without_repeating_the_send(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            history = TransmitHistory(Path(directory) / "history.sqlite3")
            history.path = Path(directory) / "missing" / "history.sqlite3"
            self.sender = APRSMessageSender(
                load_config=lambda: self.config, modem_ready=lambda _: None,
                monotonic=self.clock, record_history=history.record,
            )
            with self.assertLogs("ehn_aprs_gateway.transmit_log", level="ERROR"):
                message = self.sender.send(addressee="N0CALL-7", text="test")
            self.assertEqual(message["status"], "sent_to_modem")
            self.assertEqual(len(self.kiss.wait_for(1)), 1)
            history.path = Path(directory) / "history.sqlite3"
            self.assertIsNotNone(history.read()["recording_error"])

    def test_automatic_ack_uses_original_id_and_only_reacks_new_observations(self) -> None:
        from datetime import datetime, timedelta, timezone

        received = datetime.now(timezone.utc)
        event = {
            "event_id": "1", "sender_endpoint": "N0ZZ-12", "addressee": "N0ZZ-10",
            "received_at_utc": received.isoformat(), "message_id": "a12",
        }
        with self.assertRaises(MessageTxDisabledError):
            self.sender.acknowledge(event)
        self.config = GatewayConfig.from_payload({
            **_TX_CONFIG, "kiss_port": self.kiss.port, "message_tx_enabled": False, "auto_ack_enabled": True,
        })
        self.block_reason = "Modem stopped"
        with self.assertRaises(MessageTxUnavailableError):
            self.sender.acknowledge(event)
        self.block_reason = None
        self.assertEqual(self.sender.acknowledge(
            {**event, "received_at_utc": (received - timedelta(minutes=2)).isoformat()},
        ), "expired")
        self.assertEqual(self.sender.acknowledge(event), "sent_to_modem")
        self.assertEqual(self.sender.acknowledge({**event, "event_id": "2"}), "rate_limited")
        self.assertEqual(self.sender.acknowledge({**event, "event_id": "3", "message_id": "b13"}), "rate_limited")
        self.clock.now += 16
        self.assertEqual(self.sender.acknowledge(event), "sent_to_modem")
        self.assertEqual(self.sender.acknowledge({**event, "event_id": "4"}), "sent_to_modem")
        frames = self.kiss.wait_for(2)
        self.assertEqual([decode_ax25_ui_frame(frame.payload) for frame in frames], [
            ("N0ZZ-10", "APZEHN", [], ":N0ZZ-12  :acka12"),
            ("N0ZZ-10", "APZEHN", [], ":N0ZZ-12  :acka12"),
        ])
        self.assertEqual(self.sender.list_messages(), [])

    def test_kill_switch_modem_state_self_address_and_rate_limit_block_sends(self) -> None:
        self.config = GatewayConfig.from_payload({**_TX_CONFIG, "kiss_port": self.kiss.port, "message_tx_enabled": False})
        with self.assertRaises(MessageTxDisabledError):
            self.sender.send(addressee="N0CALL", text="hi")
        self.config = GatewayConfig.from_payload({**_TX_CONFIG, "kiss_port": self.kiss.port})
        self.block_reason = "Dire Wolf is not running"
        with self.assertRaises(MessageTxUnavailableError):
            self.sender.send(addressee="N0CALL", text="hi")
        self.block_reason = None
        with self.assertRaises(ValueError):
            self.sender.send(addressee="N0ZZ-10", text="hi")
        self.sender.send(addressee="N0CALL", text="first")
        self.clock.now += 29
        with self.assertRaises(MessageRateLimitedError) as raised:
            self.sender.send(addressee="N0CALL", text="second")
        self.assertEqual(raised.exception.retry_after_seconds, 1)
        self.clock.now += 1
        self.sender.send(addressee="N0CALL", text="second")
        self.assertEqual(len(self.kiss.wait_for(2)), 2)

    def test_retries_on_schedule_then_reports_no_ack(self) -> None:
        message = self.sender.send(addressee="N0CALL", text="retry me")
        for advance, expected_attempts in ((29, 1), (1, 2), (60, 3), (120, 4)):
            self.clock.now += advance
            self.sender.process_due()
            current = self.sender.list_messages()[-1]
            self.assertEqual(current["attempts"], expected_attempts)
            self.assertEqual(current["status"], "sent_to_modem")
        self.clock.now += 120
        self.sender.process_due()
        final = self.sender.list_messages()[-1]
        self.assertEqual(final["status"], "no_ack")
        self.assertEqual(len(self.kiss.wait_for(4)), 4)
        self.assertEqual(final["outbound_id"], message["outbound_id"])

    def test_serial_position_beacon_waits_then_uses_existing_kiss_transport(self) -> None:
        self.config = GatewayConfig.from_payload({
            "callsign": "N0ZZ",
            "ssid": 10,
            "latitude": 42.500000,
            "longitude": -71.50000,
            "frequency_mhz": 144.39,
            "radio_frequency_checked": True,
            "kiss_transport": "serial",
            "serial_port": "COM9",
            "position_beacon_enabled": True,
            "position_beacon_interval_minutes": 5,
            "position_beacon_comment": "EHN test beacon",
        })
        written: list[bytes] = []
        self.sender.set_frame_writer(written.append)
        self.sender.process_position_beacon()
        self.assertEqual(len(written), 0)
        self.clock.now += 29
        self.sender.process_position_beacon()
        self.assertEqual(len(written), 0)
        self.clock.now += 1
        self.sender.process_position_beacon()

        decoder = KissStreamDecoder()
        frames = decoder.feed(b"".join(written))
        self.assertEqual(len(frames), 1)
        self.assertEqual(
            decode_ax25_ui_frame(frames[0].payload),
            ("N0ZZ-10", "APRS", [], "!4230.00N/07130.00W-EHN test beacon"),
        )
        status = self.sender.get_position_beacon_status()
        self.assertEqual(status["status"], "sent_to_tnc")
        self.assertEqual(status["attempts"], 1)
        self.clock.now += 300
        self.sender.process_position_beacon()
        self.assertEqual(len(decoder.feed(b"".join(written[1:]))), 1)

    def test_matching_ack_stops_retries_and_non_matching_ack_is_ignored(self) -> None:
        message = self.sender.send(addressee="N0CALL-7", text="ack me")
        self.assertFalse(self.sender.handle_control(
            sender="W1ABC", addressee="N0ZZ-10", message_class="ack", message_id=message["message_id"],
        ))
        self.assertTrue(self.sender.handle_control(
            sender="N0CALL-7", addressee="N0ZZ-10", message_class="ack", message_id=message["message_id"],
        ))
        self.clock.now += 30
        self.sender.process_due()
        current = self.sender.list_messages()[-1]
        self.assertEqual((current["status"], current["attempts"]), ("acked", 1))

    def test_turning_off_kill_switch_cancels_pending_retries(self) -> None:
        self.sender.send(addressee="N0CALL", text="cancel me")
        self.config = GatewayConfig.from_payload({**_TX_CONFIG, "kiss_port": self.kiss.port, "message_tx_enabled": False})
        self.clock.now += 30
        self.sender.process_due()
        current = self.sender.list_messages()[-1]
        self.assertEqual((current["status"], current["attempts"]), ("cancelled", 1))
        self.assertIn("disabled", current["error"])

    def test_unreachable_kiss_port_marks_message_failed(self) -> None:
        self.kiss.close()
        with self.assertRaises(RuntimeError):
            self.sender.send(addressee="N0CALL", text="nowhere")
        self.assertEqual(self.sender.list_messages()[-1]["status"], "failed")


class ReceiverAckHookTests(unittest.TestCase):
    def test_received_ack_is_passed_to_control_handler(self) -> None:
        calls: list[dict[str, str]] = []

        def handler(**kwargs: str) -> bool:
            calls.append(kwargs)
            return True

        receiver = APRSRFReceiver(server_port=8001, station_address="N0ZZ-10", control_handler=handler)
        frame = encode_ax25_ui_frame("N0CALL-7", "APRS", [], ":N0ZZ-10  :ack42")
        receiver._record_frame(KissFrame(port=0, command=0, payload=frame))
        self.assertEqual(calls, [{
            "sender": "N0CALL-7", "addressee": "N0ZZ-10", "message_class": "ack", "message_id": "42",
        }])
        event = receiver.get_activity(limit=1)["events"][0]
        self.assertTrue(event["outbound_match"])


class GatewayMessageEndpointTests(unittest.TestCase):
    def _server(self, payload: dict[str, Any]) -> tuple[APRSGatewayServer, str]:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        store = ConfigStore(Path(temp_dir.name) / "config.json")
        store.save(payload)
        server = APRSGatewayServer(("127.0.0.1", 0), store)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def close() -> None:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

        self.addCleanup(close)
        host, port = server.server_address
        return server, f"http://{host}:{port}"

    @staticmethod
    def _post(base_url: str, body: object) -> tuple[int, dict[str, Any]]:
        request = Request(
            f"{base_url}/api/v1/messages", data=json.dumps(body).encode(), method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=3) as response:
                return response.status, json.loads(response.read())
        except HTTPError as exc:
            with exc:
                return exc.code, json.loads(exc.read())

    def test_endpoint_refuses_when_kill_switch_off_or_modem_stopped(self) -> None:
        _, base_url = self._server({})
        self.assertEqual(self._post(base_url, {"addressee": "N0CALL", "text": "hi"})[0], 403)
        self.assertEqual(self._post(base_url, {"addressee": "N0CALL", "text": "hi", "extra": 1})[0], 400)
        with urlopen(f"{base_url}/api/v1/messages", timeout=3) as response:
            self.assertEqual(json.loads(response.read()), {"api_version": 1, "messages": []})
        with urlopen(f"{base_url}/api/v1/status", timeout=3) as response:
            status = json.loads(response.read())
        self.assertFalse(status["message_tx_enabled"])
        self.assertTrue(status["read_only"])

        _, tx_url = self._server(_TX_CONFIG)
        code, payload = self._post(tx_url, {"addressee": "N0CALL", "text": "hi"})
        self.assertEqual(code, 409)
        self.assertIn("not running", payload["error"])

    def test_endpoint_sends_when_modem_ready(self) -> None:
        kiss = FakeKissListener()
        self.addCleanup(kiss.close)
        server, base_url = self._server({**_TX_CONFIG, "kiss_port": kiss.port})
        server._modem_tx_block_reason = lambda _config: None  # type: ignore[method-assign]
        server.message_sender._modem_ready = lambda _config: None
        code, payload = self._post(base_url, {"addressee": "N0CALL-7", "text": "bench test"})
        self.assertEqual(code, 202)
        self.assertEqual(payload["message"]["status"], "sent_to_modem")
        self.assertEqual(len(kiss.wait_for(1)), 1)
        self.assertEqual(self._post(base_url, {"addressee": "N0CALL-7", "text": "again"})[0], 429)

    def test_exact_lookup_reports_live_then_saved_ack_after_sender_restart(self) -> None:
        server, base_url = self._server(_TX_CONFIG)
        frames: list[bytes] = []
        server.message_sender._modem_ready = lambda _config: None
        server.message_sender.set_frame_writer(frames.append)
        client = APRSGatewayAPIClient(base_url)
        sent = client.send_message(addressee="N0CALL-7", text="bench test")
        outbound_id = sent["outbound_id"]
        live = client.get_outbound_message(outbound_id)
        self.assertEqual((live["source"], live["message"]["status"]), ("live", "sent_to_modem"))
        self.assertTrue(server.message_sender.handle_control(
            sender="N0CALL-7", addressee="N0ZZ-10", message_class="ack", message_id=sent["message_id"],
        ))
        server.message_sender.stop()
        server.message_sender = APRSMessageSender(
            load_config=server.config_store.load, modem_ready=lambda _config: None,
            record_history=server.transmit_history.record, write_frame=frames.append,
        )
        history = client.get_outbound_message(outbound_id)
        self.assertEqual((history["source"], history["message"]["status"]), ("history", "acked"))
        self.assertIsNone(history["recording_error"])
        self.assertEqual(len(frames), 1)
        missing = client.get_outbound_message("0" * 32)
        self.assertEqual((missing["source"], missing["message"]), ("history", None))
        with self.assertRaises(ValueError):
            client.get_outbound_message("../status")

    def test_durable_dispatch_reconciles_real_gateway_ack_after_restart(self) -> None:
        server, base_url = self._server(_TX_CONFIG)
        frames: list[bytes] = []
        server.message_sender._modem_ready = lambda _config: None
        server.message_sender.set_frame_writer(frames.append)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = DirectoryStore(root / "directory.db", origin_station_id="test")
            directory.initialize()
            delivery = DeliveryStore(root / "delivery.db")
            delivery.initialize()
            recipient = directory.create_local_user(
                display_name="Recipient", endpoint_network="APRS", endpoint_address="N0CALL-7",
            )
            delivery.enqueue_aprs_delivery(
                source_event_id="sms:test", sender_user_id="sender",
                target_user_id=recipient.user.user_id, addressee="N0CALL-7",
                message_text="SMS sender: hello", conversation_scope="single",
            )
            dispatcher = APRSDeliveryDispatcher(delivery, directory, APRSGatewayAPIClient(base_url))
            ready = {"connected": True, "message_tx_enabled": True, "message_tx_block_reason": None}
            dispatcher.poll(ready)
            row = delivery.list_aprs_outbound_deliveries()[0]
            self.assertEqual(row["state"], "submitted")
            outbound = server.message_sender.get_message(str(row["gateway_message_id"]))
            assert outbound is not None
            self.assertTrue(server.message_sender.handle_control(
                sender="N0CALL-7", addressee="N0ZZ-10",
                message_class="ack", message_id=outbound["message_id"],
            ))
            server.message_sender.stop()
            server.message_sender = APRSMessageSender(
                load_config=server.config_store.load, modem_ready=lambda _config: None,
                record_history=server.transmit_history.record, write_frame=frames.append,
            )
            APRSDeliveryDispatcher(delivery, directory, APRSGatewayAPIClient(base_url)).poll(ready)
            self.assertEqual(delivery.list_aprs_outbound_deliveries()[0]["state"], "acked")
            self.assertEqual(len(frames), 1)


class FakeAPIClient:
    def __init__(self, error: APRSGatewayAPIError | None = None) -> None:
        self.error = error
        self.sent: list[tuple[str, str]] = []

    def send_message(self, *, addressee: str, text: str) -> dict[str, Any]:
        if self.error is not None:
            raise self.error
        self.sent.append((addressee, text))
        return {"outbound_id": "x", "addressee": addressee, "message_id": "7"}


class FakeApp:
    def __init__(self, client: FakeAPIClient | None) -> None:
        self.aprs_rf_gateway_api = client


class BasestationSendPayloadTests(unittest.TestCase):
    def test_send_proxies_to_gateway_after_plaintext_gate(self) -> None:
        client = FakeAPIClient()
        status, response = send_aprs_rf_message_payload(FakeApp(client), {"addressee": "n0call-7", "text": " hi "})
        self.assertEqual(status, HTTPStatus.ACCEPTED)
        self.assertTrue(response["ok"])
        self.assertEqual(client.sent, [("N0CALL-7", "hi")])

        status, response = send_aprs_rf_message_payload(FakeApp(client), {"addressee": "N0CALL", "text": "caf\u00e9"})
        self.assertEqual(status, HTTPStatus.BAD_REQUEST)
        self.assertIn("non_plaintext_payload", response["error"])
        self.assertEqual(len(client.sent), 1)

    def test_gateway_errors_map_to_http_status(self) -> None:
        for code, expected in ((403, 403), (409, 409), (429, 429), (502, 502), (None, 502)):
            client = FakeAPIClient(APRSGatewayAPIError("nope", status_code=code))
            status, response = send_aprs_rf_message_payload(FakeApp(client), {"addressee": "N0CALL", "text": "hi"})
            with self.subTest(code=code):
                self.assertEqual(int(status), expected)
                self.assertFalse(response["ok"])
        status, _ = send_aprs_rf_message_payload(FakeApp(None), {"addressee": "N0CALL", "text": "hi"})
        self.assertEqual(status, HTTPStatus.SERVICE_UNAVAILABLE)


if __name__ == "__main__":
    unittest.main()
