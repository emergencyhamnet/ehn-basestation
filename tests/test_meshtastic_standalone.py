from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock

from meshtastic.protobuf.telemetry_pb2 import Telemetry

from ehn_basestation.gateways.meshtastic.api_client import RemoteMeshtasticBroker
from ehn_basestation.gateways.meshtastic.inbox import MeshtasticInbox
from ehn_basestation.gateways.meshtastic.standalone import MeshtasticGatewayServer


class StandaloneMeshtasticTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.inbox = MeshtasticInbox(Path(self.temp.name) / "inbox.sqlite3")
        self.broker = Mock()
        self.broker.gateway_id = "test-gateway"
        self.broker.get_status.return_value = {"gateway_id": "test-gateway", "connected": True, "status": "connected"}
        self.broker.get_details.return_value = {"observed_nodes": [], "runtime": {"connected": True}}
        self.broker.list_events.return_value = []
        self.broker.send_text.return_value = {"accepted": True, "status": "accepted_by_local_gateway"}
        self.broker.send_telemetry.return_value = {"accepted": True, "status": "accepted_by_local_gateway"}
        self.server = MeshtasticGatewayServer(("127.0.0.1", 0), self.broker, self.inbox)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.client = RemoteMeshtasticBroker(self.url, gateway_id="test-gateway", display_name="Test")

    def tearDown(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.temp.cleanup()

    def test_inbox_replays_until_explicit_acknowledgement(self):
        self.inbox.add({"text": "test", "sender_endpoint": "!abc"})
        first = self.client.drain_inbound_events()
        self.assertEqual(self.client.drain_inbound_events(), first)
        self.assertEqual(self.client.get_status()["inbox"]["pending_count"], 1)
        self.client.acknowledge_inbound_event(first[0])
        self.assertEqual(self.client.drain_inbound_events(), [])

    def test_text_and_telemetry_use_the_broker(self):
        self.assertTrue(self.client.send_text(text="test", destination_id="!abc", channel_index=0, want_ack=True)["accepted"])
        self.broker.send_text.assert_called_once_with(text="test", destination_id="!abc", channel_index=0, want_ack=True)
        packet = Telemetry(time=123)
        packet.environment_metrics.temperature = 20
        self.assertTrue(self.client.send_telemetry(packets=[("environment", packet)], channel_index=1)["accepted"])
        sent = self.broker.send_telemetry.call_args.kwargs
        self.assertEqual(sent["channel_index"], 1)
        self.assertEqual(sent["packets"][0][1], packet)

    def test_wrong_gateway_id_cannot_transmit(self):
        wrong = RemoteMeshtasticBroker(self.url, gateway_id="wrong", display_name="Wrong")
        result = wrong.send_text(text="test", destination_id="^all", want_ack=False)
        self.assertFalse(result["accepted"])
        self.broker.send_text.assert_not_called()

    def test_listener_must_be_loopback(self):
        with self.assertRaises(ValueError):
            MeshtasticGatewayServer(("0.0.0.0", 0), self.broker, self.inbox)


if __name__ == "__main__":
    unittest.main()
