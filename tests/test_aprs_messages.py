from __future__ import annotations

from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from ehn_aprs_gateway.config import ConfigStore
from ehn_aprs_gateway.protocol import KissFrame, classify_aprs_message, normalize_aprs_address
from ehn_aprs_gateway.receiver import APRSRFReceiver
from ehn_aprs_gateway.server import APRSGatewayServer
from ehn_basestation.gateways.aprs.api_client import APRSGatewayAPIClient, APRSGatewayAPIError
from ehn_basestation.app.bootstrap import create_app
from ehn_basestation.app.settings import BasestationSettings
from ehn_basestation.app.workbench_server import build_aprs_rf_gateway_payload
from ehn_basestation.directory.delivery_store import DeliveryStore


def message_information(addressee: str, body: str) -> str:
    return f":{addressee:<9}:{body}"


def frame(information: str) -> KissFrame:
    destination = bytes(ord(character) << 1 for character in "APRS  ") + b"\x60"
    source = bytes(ord(character) << 1 for character in "W1ABC ") + b"\x61"
    return KissFrame(0, 0, destination + source + b"\x03\xf0" + information.encode("ascii"))


class APRSMessageTests(unittest.TestCase):
    def test_panel_matches_only_directed_senders_without_creating_users(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = BasestationSettings.from_env(
                env={
                    "EHN_BASESTATION_INSTANCE_ROOT": str(root / "var"),
                    "BASESTATION_APRS_RF_ENABLED": "1",
                    "BASESTATION_APRS_RF_GATEWAY_URL": "http://127.0.0.1:18099",
                    "BASESTATION_MESHCORE_ENABLED": "0", "BASESTATION_SMS_ENABLED": "0",
                }, project_root=root,
            )
            app = create_app(settings=settings)
            entry = app.directory_store.save_directory_user({
                "user": {"display_name": "Operator", "status": "inactive"},
                "endpoints": [{
                    "network": "APRS", "native_address": "w1abc-0",
                    "enabled": False, "verified": False,
                }],
            })
            self.assertEqual(entry.endpoints[0].native_address, "W1ABC")
            self.assertEqual(
                app.directory_store.find_user_by_endpoint(network="aprs", native_address="w1abc-0"), entry,
            )
            before = app.directory_store.list_users()
            message = {"disposition": "ehn_directed", "sender_endpoint": "W1ABC", "message_text": "hello"}
            fixture = {
                "events": [{"station_callsign": "OTHER"}],
                "directed_messages": [
                    message, {**message, "sender_endpoint": "W2XYZ"},
                    {**message, "sender_endpoint": "W1ABC-9"},
                ],
            }
            assert app.aprs_rf_gateway_api is not None
            with patch.object(app.aprs_rf_gateway_api, "get_details", return_value=fixture):
                payload = build_aprs_rf_gateway_payload(app)
                matched, unknown, other_ssid = payload["directed_messages"]
                self.assertEqual(matched["identity_resolution"], "matched")
                self.assertEqual(matched["sender_user_id"], entry.user.user_id)
                self.assertEqual(matched["directory_user_status"], "inactive")
                self.assertFalse(matched["aprs_endpoints"][0]["enabled"])
                self.assertFalse(matched["rf_authenticated"])
                self.assertEqual(unknown["identity_resolution"], "unknown")
                self.assertEqual(other_ssid["identity_resolution"], "unknown")
                self.assertEqual(app.directory_store.list_users(), before)
                app.directory_store.create_local_user(
                    display_name="Duplicate", endpoint_network="APRS", endpoint_address="W1ABC",
                )
                ambiguous = build_aprs_rf_gateway_payload(app)["directed_messages"][0]
                self.assertEqual(ambiguous["identity_resolution"], "ambiguous")
                self.assertNotIn("sender_user_id", ambiguous)
            with self.assertRaises(ValueError):
                app.directory_store.save_directory_user({
                    "user": {"display_name": "Invalid"},
                    "endpoints": [{"network": "APRS", "native_address": "W1ABC-16"}],
                })
            self.assertEqual(len(app.directory_store.list_users()), len(before) + 1)

    def test_failed_later_page_does_not_skip_directed_messages(self) -> None:
        client = APRSGatewayAPIClient("http://127.0.0.1:18099")
        status = {
            "api_version": 1, "gateway_id": "aprs-rf-gateway", "receiver_status": "connected",
            "connected": True, "position_beacon_enabled": False,
        }
        message = {"disposition": "ehn_directed", "message_text": "hello"}
        page = {
            "api_version": 1, "positions": [], "events": [message], "directed_messages": [message],
            "activity_available": True, "next_cursor": "1", "has_more": True,
        }
        with patch.object(client, "_get_json", side_effect=[
            status, page, APRSGatewayAPIError("fixture page failure"),
        ]), self.assertRaises(APRSGatewayAPIError):
            client.get_details()
        final_page = {**page, "events": [], "directed_messages": [], "has_more": False}
        with patch.object(client, "_get_json", side_effect=[status, page, final_page]) as get_json:
            details = client.get_details()
            self.assertEqual(get_json.call_args_list[1].args[0], "api/v1/activity?limit=100")
            self.assertEqual(details["directed_messages"], [message])
            self.assertEqual(details["events"], [message])

    def test_normalization_and_ssid_matching(self) -> None:
        self.assertEqual(normalize_aprs_address("n0zz-0"), "N0ZZ")
        self.assertEqual(normalize_aprs_address("n0zz-09"), "N0ZZ-9")
        for value in ("", "N0ZZ-16", "N0ZZ-*", "TOO_LONG"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_aprs_address(value)
        for address in ("N0ZZ", "N0ZZ-0", "n0zz"):
            result = classify_aprs_message(message_information(address, "hello{12"), "N0ZZ")
            self.assertEqual(result["disposition"], "ehn_directed")
            self.assertEqual(result["message_text"], "hello")
            self.assertEqual(result["message_id"], "12")
        self.assertEqual(
            classify_aprs_message(message_information("N0ZZ", "hello"), "N0ZZ-9")["disposition"],
            "filtered",
        )

    def test_invalid_and_control_messages_do_not_qualify(self) -> None:
        for body in ("", "x" * 68, "hello{", "hello{123456", "hello{1{2", "a|b", "a~b", "a\nb"):
            with self.subTest(body=body):
                self.assertEqual(
                    classify_aprs_message(message_information("N0ZZ", body), "N0ZZ")["filter_reason"],
                    "invalid_message",
                )
        for body in ("ack12", "rejAB"):
            self.assertEqual(
                classify_aprs_message(message_information("N0ZZ", body), "N0ZZ")["filter_reason"],
                "protocol_control",
            )
        for information in (":N0ZZ:hello", message_information("BLN1", "bulletin")):
            self.assertNotEqual(classify_aprs_message(information, "N0ZZ")["disposition"], "ehn_directed")
        for body in ("x" * 67, "hello"):
            result = classify_aprs_message(message_information("N0ZZ", body), "N0ZZ")
            self.assertEqual(result["disposition"], "ehn_directed")
            self.assertIsNone(result["message_id"])
        self.assertEqual(
            classify_aprs_message(message_information("N0ZZ", "hello"), "")["disposition"], "filtered",
        )

    def test_receiver_filters_third_party_and_reconfigures_address(self) -> None:
        receiver = APRSRFReceiver(server_port=8001, station_address="N0ZZ")
        receiver._record_frame(frame("}W2XYZ>APRS:" + message_information("N0ZZ", "hello")))
        receiver._record_frame(frame("!4230.00N/07130.00W-position"))
        receiver._record_frame(frame(message_information("N0ZZ", "hello{1")))
        receiver.configure(server_port=8001, station_address="N0ZZ-9")
        receiver._record_frame(frame(message_information("N0ZZ", "wrong SSID")))
        receiver._record_frame(frame(message_information("N0ZZ-9", "correct")))
        activity = receiver.get_activity(limit=100, cursor=0)
        self.assertEqual(len(activity["events"]), 5)
        self.assertEqual(len(activity["directed_messages"]), 2)
        self.assertEqual(len(activity["positions"]), 1)
        message = activity["directed_messages"][0]
        self.assertEqual(message["sender_endpoint"], "W1ABC")
        self.assertEqual(message["ack_status"], "not_sent")
        self.assertEqual(message["acceptance_status"], "not_implemented")
        self.assertEqual(receiver.get_activity(limit=1, cursor=0)["directed_messages"], [])

    def test_http_api_and_basestation_client_keep_directed_messages_separate(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ConfigStore(Path(directory) / "config.json")
            store.save({"callsign": "N0ZZ"})
            server = APRSGatewayServer(("127.0.0.1", 0), store)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                server.receiver._record_frame(frame(message_information("OTHER", "unrelated")))
                server.receiver._record_frame(frame(message_information("N0ZZ", "hello{1")))
                server.receiver._record_frame(frame(message_information("N0ZZ", "ack1")))
                client = APRSGatewayAPIClient(f"http://127.0.0.1:{server.server_address[1]}")
                details = client.get_details()
                self.assertEqual(len(details["events"]), 3)
                self.assertEqual(len(details["directed_messages"]), 1)
                self.assertTrue(details["directed_messages_available"])
                self.assertEqual(details["directed_messages"][0]["message_text"], "hello")
                self.assertEqual(client.get_details()["directed_messages"], details["directed_messages"])
                delivery = DeliveryStore(Path(directory) / "delivery.db")
                delivery.initialize()
                durable_client = APRSGatewayAPIClient(
                    f"http://127.0.0.1:{server.server_address[1]}",
                    accept_message=lambda message, stream: delivery.accept_aprs_message(
                        message, stream_id=stream,
                    ),
                )
                received = durable_client.get_details()["directed_messages"]
                self.assertEqual(received[0]["acceptance_status"], "accepted")
                server.receiver._record_frame(frame(message_information("N0ZZ", "hello{1")))
                duplicate = durable_client.get_details()["directed_messages"][-1]
                self.assertEqual(duplicate["acceptance_status"], "duplicate")
                self.assertEqual(duplicate["inbound_id"], received[0]["inbound_id"])
                self.assertEqual(len(delivery.list_aprs_inbound_messages()), 1)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
