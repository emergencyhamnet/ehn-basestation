from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from pathlib import Path
import json
import logging
import sqlite3
import subprocess
import sys
import tempfile
from threading import Event, Thread
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from ehn_basestation.app.bootstrap import create_app
from ehn_basestation.app.workbench_server import (
    LocalProcessRegistry, WorkbenchConfig, WorkbenchHandler, WorkbenchServer,
    _queue_group_aprs, build_aprs_rf_gateway_payload, poll_aprs_inbound_routing,
    receive_android_sms_inbound_payload,
)
from ehn_aprs_gateway.receiver import APRSRFReceiver
from ehn_aprs_gateway.config import ConfigStore
from ehn_aprs_gateway.protocol import KissFrame, encode_ax25_ui_frame, validate_aprs_message_text
from ehn_aprs_gateway.server import APRSGatewayServer
from ehn_basestation.app.settings import BasestationSettings
from ehn_basestation.core.contracts import DeliveryResult, DirectedPrivateDeliveryRequest
from ehn_basestation.core.message_policy import InboundTextMessage
from ehn_basestation.directory.delivery_store import DeliveryStore
from ehn_basestation.directory.directory_store import APRSRegistrationConflictError, DirectoryStore
from ehn_basestation.directory.registration import (
    RegistrationConflictError, RegistrationNoticeDispatcher, RegistrationResolver, RegistrationService,
)
from ehn_basestation.gateways.aprs.api_client import APRSGatewayAPIClient, APRSGatewayAPIError
from ehn_basestation.gateways.aprs.outbound_adapter import APRSOutboundAdapter
from ehn_basestation.directory.aprs_registration import APRSRegistration
from ehn_basestation.directory.aprs_delivery import APRSDeliveryDispatcher


class APRSOutboundDeliveryStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "delivery.db"
        self.store = DeliveryStore(self.path)
        self.store.initialize()

    def test_group_recipients_are_independent_and_survive_restart(self) -> None:
        values = {
            "source_event_id": "event-1", "sender_user_id": "sender",
            "target_user_id": "user-1", "addressee": "w1abc-0",
            "message_text": "Sender: Hello", "conversation_scope": "group",
        }
        first = self.store.enqueue_aprs_delivery(**values)
        other = self.store.enqueue_aprs_delivery(**{**values, "target_user_id": "user-2", "addressee": "N0CALL-2"})
        repeated = self.store.enqueue_aprs_delivery(**{**values, "addressee": "W1ABC"})
        self.assertEqual(first["delivery_id"], repeated["delivery_id"])
        self.assertNotEqual(first["delivery_id"], other["delivery_id"])
        self.assertEqual(first["addressee"], "W1ABC")
        restarted = DeliveryStore(self.path)
        restarted.initialize()
        rows = restarted.list_aprs_outbound_deliveries()
        self.assertEqual({row["target_user_id"] for row in rows}, {"user-1", "user-2"})
        self.assertTrue(all(row["state"] == "queued" and "message_text" not in row for row in rows))
        self.assertEqual(len(restarted.list_aprs_outbound_deliveries(include_content=True)), 2)

    def test_concurrent_duplicate_and_conflicting_replay(self) -> None:
        values = {
            "source_event_id": "event-2", "sender_user_id": "sender",
            "target_user_id": "user", "addressee": "W1ABC",
            "message_text": "Hello", "conversation_scope": "single",
        }
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(lambda _: self.store.enqueue_aprs_delivery(**values), range(8)))
        self.assertEqual(len({row["delivery_id"] for row in results}), 1)
        with self.assertRaisesRegex(ValueError, "different content"):
            self.store.enqueue_aprs_delivery(**{**values, "message_text": "Different"})
        self.assertEqual(len(self.store.list_aprs_outbound_deliveries()), 1)

    def test_invalid_messages_are_not_queued(self) -> None:
        values = {
            "source_event_id": "event-3", "sender_user_id": "sender",
            "target_user_id": "user", "addressee": "W1ABC",
            "message_text": "Hello", "conversation_scope": "single",
        }
        for changes in ({"message_text": "x" * 68}, {"message_text": "bad{message"},
                        {"source_event_id": ""}, {"conversation_scope": "broadcast"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.store.enqueue_aprs_delivery(**{**values, **changes})
        self.assertEqual(self.store.list_aprs_outbound_deliveries(), [])

    def test_recent_delivery_list_is_bounded_without_affecting_dispatch_order(self) -> None:
        for index in range(3):
            self.store.enqueue_aprs_delivery(
                source_event_id=f"event-{index}", sender_user_id="sender",
                target_user_id="user", addressee="W1ABC", message_text=f"message {index}",
                conversation_scope="single",
            )
        recent = self.store.list_aprs_outbound_deliveries(include_content=True, limit=2)
        self.assertEqual([row["message_text"] for row in recent], ["message 2", "message 1"])
        self.assertEqual(self.store.claim_aprs_outbound_delivery()["message_text"], "message 0")
        with self.assertRaises(ValueError):
            self.store.list_aprs_outbound_deliveries(limit=0)


class APRSDeliveryDispatcherTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.delivery = DeliveryStore(root / "delivery.db")
        self.delivery.initialize()
        self.directory = DirectoryStore(root / "directory.db", origin_station_id="test")
        self.directory.initialize()
        self.user = self.directory.create_local_user(
            display_name="Recipient", endpoint_network="APRS", endpoint_address="W1ABC-7",
        )
        self.client = Mock(spec=APRSGatewayAPIClient)
        self.client.send_message.return_value = {"outbound_id": "a" * 32}
        self.ready = {"connected": True, "message_tx_enabled": True, "message_tx_block_reason": None}
        self.dispatcher = APRSDeliveryDispatcher(self.delivery, self.directory, self.client)
        self.delivery.enqueue_aprs_delivery(
            source_event_id="sms:event-1", sender_user_id="sender",
            target_user_id=self.user.user.user_id, addressee="W1ABC-7",
            message_text="Sender: hello", conversation_scope="single",
        )

    def row(self) -> dict[str, object]:
        return self.delivery.list_aprs_outbound_deliveries()[0]

    def test_submitted_is_not_acked_until_gateway_reports_ack(self) -> None:
        self.dispatcher.poll({**self.ready, "message_tx_enabled": False})
        self.client.send_message.assert_not_called()
        self.dispatcher.poll(self.ready)
        self.assertEqual(self.row()["state"], "submitted")
        self.client.get_outbound_message.return_value = {
            "source": "live", "message": {"status": "sent_to_modem"},
        }
        restarted = APRSDeliveryDispatcher(self.delivery, self.directory, self.client)
        restarted.poll(self.ready)
        self.assertEqual(self.client.send_message.call_count, 1)
        self.client.get_outbound_message.return_value = {
            "source": "history", "message": {"status": "acked"}, "recording_error": None,
        }
        restarted.poll(self.ready)
        self.assertEqual(self.row()["state"], "acked")
        self.assertEqual(self.client.send_message.call_count, 1)
        APRSDeliveryDispatcher(self.delivery, self.directory, self.client).poll(self.ready)
        self.assertEqual(self.client.send_message.call_count, 1)

    def test_restart_resends_only_when_gateway_no_longer_has_active_message(self) -> None:
        self.dispatcher.poll(self.ready)
        self.client.get_outbound_message.return_value = {
            "source": "history", "message": {"status": "sent_to_modem"}, "recording_error": None,
        }
        self.client.send_message.return_value = {"outbound_id": "b" * 32}
        APRSDeliveryDispatcher(self.delivery, self.directory, self.client).poll(self.ready)
        self.assertEqual(self.row()["gateway_message_id"], "b" * 32)
        self.assertEqual(self.client.send_message.call_count, 2)

    def test_incomplete_history_and_unavailable_gateway_do_not_trigger_resend(self) -> None:
        self.dispatcher.poll(self.ready)
        self.client.get_outbound_message.return_value = {
            "source": "history", "message": None, "recording_error": "disk error",
        }
        restarted = APRSDeliveryDispatcher(self.delivery, self.directory, self.client)
        with self.assertLogs("ehn_basestation.directory.aprs_delivery", level="WARNING"):
            restarted.poll(self.ready)
        self.assertEqual(self.row()["state"], "submitted")
        self.client.get_outbound_message.side_effect = APRSGatewayAPIError("offline")
        with self.assertLogs("ehn_basestation.directory.aprs_delivery", level="WARNING"):
            restarted.poll(self.ready)
        self.assertEqual(self.client.send_message.call_count, 1)

    def test_gateway_no_ack_is_terminal_not_success(self) -> None:
        self.dispatcher.poll(self.ready)
        self.client.get_outbound_message.return_value = {
            "source": "live", "message": {"status": "no_ack"},
        }
        self.dispatcher.poll(self.ready)
        self.assertEqual(self.row()["state"], "no_ack")
        APRSDeliveryDispatcher(self.delivery, self.directory, self.client).poll(self.ready)
        self.assertEqual(self.client.send_message.call_count, 1)

    def test_uncertain_submission_is_requeued_after_restart(self) -> None:
        self.client.send_message.side_effect = APRSGatewayAPIError("connection lost")
        with self.assertLogs("ehn_basestation.directory.aprs_delivery", level="WARNING"):
            self.dispatcher.poll(self.ready)
        self.assertEqual(self.row()["state"], "uncertain")
        self.client.send_message.side_effect = None
        APRSDeliveryDispatcher(self.delivery, self.directory, self.client).poll(self.ready)
        self.assertEqual(self.row()["state"], "submitted")
        self.assertEqual(self.client.send_message.call_count, 2)

    def test_rate_limit_and_interrupted_submission_recover_without_claiming_ack(self) -> None:
        self.client.send_message.side_effect = APRSGatewayAPIError("rate limited", status_code=429)
        with self.assertLogs("ehn_basestation.directory.aprs_delivery", level="WARNING"):
            self.dispatcher.poll(self.ready)
        self.assertEqual(self.row()["state"], "queued")
        self.assertIsNotNone(self.delivery.claim_aprs_outbound_delivery())
        self.client.send_message.side_effect = None
        APRSDeliveryDispatcher(self.delivery, self.directory, self.client).poll(self.ready)
        self.assertEqual(self.row()["state"], "submitted")

    def test_ineligible_recipient_is_not_transmitted(self) -> None:
        payload = self.user.as_dict()
        payload["endpoints"][0]["enabled"] = False
        self.directory.save_directory_user(payload)
        self.dispatcher.poll(self.ready)
        self.assertEqual(self.row()["state"], "failed")
        self.client.send_message.assert_not_called()

    def test_dispatcher_is_opt_in_and_requires_gateway_api(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = {"EHN_BASESTATION_INSTANCE_ROOT": directory, "BASESTATION_MESHCORE_ENABLED": "0"}
            disabled = create_app(settings=BasestationSettings.from_env(env=base))
            self.assertIsNone(disabled.aprs_delivery_dispatcher)
            with self.assertRaisesRegex(ValueError, "requires"):
                BasestationSettings.from_env(env={**base, "BASESTATION_APRS_RF_ROUTING_ENABLED": "1"})
            enabled = create_app(settings=BasestationSettings.from_env(env={
                **base, "BASESTATION_APRS_RF_ENABLED": "1",
                "BASESTATION_APRS_RF_GATEWAY_URL": "http://127.0.0.1:18099",
                "BASESTATION_APRS_RF_ROUTING_ENABLED": "1",
                "BASESTATION_APRS_ENABLED": "1", "BASESTATION_APRS_FILTER": "r/0/0/10",
            }))
            self.assertIsNotNone(enabled.aprs_delivery_dispatcher)
            self.assertIs(enabled.gateway_registry.find_provider_for_network("aprs"), enabled.aprs_outbound_adapter)


class APRSEHNOutboundRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        settings = BasestationSettings.from_env(env={
            "EHN_BASESTATION_INSTANCE_ROOT": temporary.name,
            "BASESTATION_MESHCORE_ENABLED": "0", "BASESTATION_SMS_ENABLED": "1",
            "BASESTATION_APRS_RF_ENABLED": "1",
            "BASESTATION_APRS_RF_GATEWAY_URL": "http://127.0.0.1:18099",
            "BASESTATION_APRS_RF_ROUTING_ENABLED": "1",
        })
        self.settings = settings
        self.app = create_app(settings=settings)
        self.app.directory_store.create_local_user(
            display_name="Sender", endpoint_network="SMS", endpoint_address="+15550100",
        )
        self.recipient = self.app.directory_store.create_local_user(
            display_name="Recipient", endpoint_network="APRS", endpoint_address="W1ABC-7",
        )

    def accept_rf(self, text: str, *, sender: str = "W1ABC-7", event: str = "1",
                  message_id: str = "1", received_at: datetime | None = None) -> dict[str, object]:
        client = self.app.aprs_rf_gateway_api
        assert client is not None and client._accept_message is not None
        return client._accept_message({
            "gateway_id": "aprs-rf-gateway", "event_id": event, "disposition": "ehn_directed",
            "sender_endpoint": sender, "addressee": "N0ZZ-10", "message_text": text,
            "message_id": message_id, "received_at_utc": (received_at or datetime.now(timezone.utc)).isoformat(),
        }, "test-stream")

    def test_aprs_direct_to_sms_is_queued_once_and_retransmission_does_not_repeat(self) -> None:
        first = self.accept_rf("@Sender hello")
        poll_aprs_inbound_routing(self.app)
        duplicate = self.accept_rf("@Sender hello", event="2")
        poll_aprs_inbound_routing(self.app)
        self.assertEqual((first["acceptance_status"], duplicate["acceptance_status"]), ("accepted", "duplicate"))
        sms = self.app.gateway_registry.find_provider_for_network("sms")
        assert sms is not None
        outbound = sms.list_outbound_messages()
        self.assertEqual(len(outbound), 1)
        self.assertIn("APRS", outbound[0]["body"])
        self.assertIn("hello", outbound[0]["body"])
        stored = self.app.delivery_store.list_aprs_inbound_messages()[0]
        self.assertEqual(stored["routing_state"], "submitted")

    def test_aprs_group_fanout_excludes_sender_and_deduplicates(self) -> None:
        self.app.directory_store.create_local_user(
            display_name="Other", endpoint_network="APRS", endpoint_address="W2ABC-3",
        )
        self.app.directory_store.create_local_user(
            display_name="Direct only", endpoint_network="SMS", endpoint_address="+15550101", messaging_mode="DIRECT",
        )
        self.accept_rf("& hello group")
        poll_aprs_inbound_routing(self.app)
        self.accept_rf("& hello group", event="2")
        poll_aprs_inbound_routing(self.app)
        sms = self.app.gateway_registry.find_provider_for_network("sms")
        assert sms is not None
        self.assertEqual(len(sms.list_outbound_messages()), 1)
        outgoing = self.app.delivery_store.list_aprs_outbound_deliveries()
        self.assertEqual(len(outgoing), 1)
        self.assertEqual(outgoing[0]["addressee"], "W2ABC-3")
        self.assertEqual(self.app.delivery_store.list_aprs_inbound_messages()[0]["routing_state"], "submitted")

    def test_group_meshcore_timeout_is_uncertain_even_when_sms_was_queued(self) -> None:
        self.app.settings = replace(self.app.settings, meshcore_enabled=True)
        client = Mock()
        client.send_channel_message.side_effect = TimeoutError("response lost")
        self.accept_rf("& hello group")
        with patch("ehn_basestation.app.workbench_server.MeshCoreRuntimeClient.from_settings", return_value=client), \
             patch("ehn_basestation.app.workbench_server._select_default_private_meshcore_channel", return_value={"index": 1}), \
             self.assertLogs("ehn_basestation.app.workbench_server", level="ERROR"):
            poll_aprs_inbound_routing(self.app)
        item = self.app.delivery_store.list_aprs_inbound_messages()[0]
        self.assertEqual(item["routing_state"], "uncertain")
        self.assertEqual(json.loads(str(item["routing_detail"]))["meshcore"]["status"], "uncertain")
        sms = self.app.gateway_registry.find_provider_for_network("sms")
        assert sms is not None
        self.assertEqual(len(sms.list_outbound_messages()), 1)
        poll_aprs_inbound_routing(self.app)
        self.assertEqual(len(sms.list_outbound_messages()), 1)

    def test_unknown_and_disabled_aprs_senders_are_not_forwarded_or_created(self) -> None:
        self.accept_rf("@Sender hello", sender="N0CALL-2")
        payload = self.recipient.as_dict()
        payload["endpoints"][0]["enabled"] = False
        self.app.directory_store.save_directory_user(payload)
        self.accept_rf("@Sender hello", event="2", message_id="2")
        poll_aprs_inbound_routing(self.app)
        self.assertTrue(all(
            item["routing_state"] == "blocked" for item in self.app.delivery_store.list_aprs_inbound_messages()
        ))
        self.assertIsNone(self.app.directory_store.find_user_by_endpoint(network="APRS", native_address="N0CALL-2"))
        sms = self.app.gateway_registry.find_provider_for_network("sms")
        assert sms is not None
        self.assertEqual(sms.list_outbound_messages(), [])

    def test_disabled_period_is_not_replayed_but_enabled_offline_receipt_is(self) -> None:
        control = self.app.aprs_routing_control
        assert control is not None
        control.set_enabled(False)
        self.accept_rf("@Sender disabled", event="1", message_id="1")
        control.set_enabled(True)
        received_at = datetime.now(timezone.utc)
        self.app = create_app(settings=self.settings)
        self.accept_rf("@Sender buffered", event="2", message_id="2", received_at=received_at)
        poll_aprs_inbound_routing(self.app)
        rows = self.app.delivery_store.list_aprs_inbound_messages()
        by_text = {row["message_text"]: row["routing_state"] for row in rows}
        self.assertIsNone(by_text["@Sender disabled"])
        self.assertEqual(by_text["@Sender buffered"], "submitted")
        sms = self.app.gateway_registry.find_provider_for_network("sms")
        assert sms is not None
        self.assertEqual(len(sms.list_outbound_messages()), 1)

    def test_interrupted_aprs_forwarding_is_visible_and_not_repeated(self) -> None:
        self.accept_rf("@Sender hello")
        self.assertIsNotNone(self.app.delivery_store.claim_aprs_inbound_routing())
        self.app = create_app(settings=self.settings)
        poll_aprs_inbound_routing(self.app)
        self.assertEqual(self.app.delivery_store.list_aprs_inbound_messages()[0]["routing_state"], "uncertain")
        sms = self.app.gateway_registry.find_provider_for_network("sms")
        assert sms is not None
        self.assertEqual(sms.list_outbound_messages(), [])

    def test_conflicting_message_id_does_not_forward_new_text(self) -> None:
        self.accept_rf("@Sender original")
        conflicting = self.accept_rf("@Sender different", event="2")
        self.assertEqual(conflicting["acceptance_status"], "conflict")
        poll_aprs_inbound_routing(self.app)
        sms = self.app.gateway_registry.find_provider_for_network("sms")
        assert sms is not None
        outbound = sms.list_outbound_messages()
        self.assertEqual(len(outbound), 1)
        self.assertIn("original", outbound[0]["body"])

    def test_sms_direct_is_queued_then_submitted_via_gateway(self) -> None:
        status, response = receive_android_sms_inbound_payload(
            self.app, {"from_number": "+15550100", "body": "@Recipient hello", "transport": "sms"},
            settings=self.settings,
        )
        self.assertEqual(status, HTTPStatus.OK)
        self.assertEqual(response["meshcore_delivery"]["status"], "accepted_but_queued")
        records = self.app.delivery_store.list_aprs_outbound_deliveries(include_content=True)
        self.assertEqual(len(records), 1)
        self.assertEqual((records[0]["addressee"], records[0]["state"]), ("W1ABC-7", "queued"))
        self.assertIn("hello", records[0]["message_text"])
        client = self.app.aprs_rf_gateway_api
        dispatcher = self.app.aprs_delivery_dispatcher
        assert client is not None and dispatcher is not None
        with patch.object(client, "send_message", return_value={"outbound_id": "a" * 32}) as send:
            dispatcher.poll({"connected": True, "message_tx_enabled": True, "message_tx_block_reason": None})
            send.assert_called_once_with(addressee="W1ABC-7", text=records[0]["message_text"])
        self.assertEqual(self.app.delivery_store.list_aprs_outbound_deliveries()[0]["state"], "submitted")

    def test_workbench_delivery_records_remain_available_when_gateway_is_offline(self) -> None:
        self.app.delivery_store.enqueue_aprs_delivery(
            source_event_id="sms:one", sender_user_id="sender",
            target_user_id=self.recipient.user.user_id, addressee="W1ABC-7",
            message_text="hello", conversation_scope="group",
        )
        client = self.app.aprs_rf_gateway_api
        assert client is not None
        with patch.object(client, "get_details", side_effect=APRSGatewayAPIError("offline")):
            response = build_aprs_rf_gateway_payload(self.app)
        self.assertEqual(response["status"], "unavailable")
        self.assertTrue(response["ehn_routing_enabled"])
        self.assertIsNone(response["ehn_outbound_deliveries_error"])
        self.assertEqual(response["ehn_outbound_deliveries"][0]["message_text"], "hello")
        self.assertEqual(response["ehn_outbound_deliveries"][0]["state"], "queued")

    def test_workbench_requests_latest_100_deliveries_when_gateway_is_online(self) -> None:
        client = self.app.aprs_rf_gateway_api
        assert client is not None
        with patch.object(client, "get_details", return_value={"connected": True}), \
                patch.object(client, "list_outbound_messages", return_value=[]), \
                patch.object(self.app.delivery_store, "list_aprs_outbound_deliveries", wraps=self.app.delivery_store.list_aprs_outbound_deliveries) as deliveries:
            response = build_aprs_rf_gateway_payload(self.app)
        deliveries.assert_called_once_with(include_content=True, limit=100)
        self.assertEqual(response["ehn_outbound_deliveries"], [])
        self.assertIsNone(response["ehn_outbound_deliveries_error"])

    def test_routing_setting_holds_queue_and_persists_across_restart(self) -> None:
        control = self.app.aprs_routing_control
        dispatcher = self.app.aprs_delivery_dispatcher
        client = self.app.aprs_rf_gateway_api
        assert control is not None and dispatcher is not None and client is not None
        self.app.delivery_store.enqueue_aprs_delivery(
            source_event_id="sms:one", sender_user_id="sender",
            target_user_id=self.recipient.user.user_id, addressee="W1ABC-7",
            message_text="hello", conversation_scope="single",
        )
        control.set_enabled(False)
        with patch.object(client, "send_message", return_value={"outbound_id": "a" * 32}) as send:
            control.poll(dispatcher, {"connected": True, "message_tx_enabled": True})
            send.assert_not_called()
            self.assertEqual(self.app.delivery_store.list_aprs_outbound_deliveries()[0]["state"], "queued")
            restarted = create_app(settings=self.settings)
            assert restarted.aprs_routing_control is not None
            self.assertFalse(restarted.aprs_routing_control.enabled)
            restarted.aprs_routing_control.set_enabled(True)
            control.set_enabled(True)
            control.poll(dispatcher, {"connected": True, "message_tx_enabled": True})
            send.assert_called_once()
            self.assertEqual(self.app.delivery_store.list_aprs_outbound_deliveries()[0]["state"], "submitted")
        self.assertTrue(create_app(settings=self.settings).aprs_routing_control.enabled)

    def test_disabled_routing_blocks_new_direct_messages_without_generic_queue(self) -> None:
        assert self.app.aprs_routing_control is not None
        self.app.aprs_routing_control.set_enabled(False)
        _, response = receive_android_sms_inbound_payload(
            self.app, {"from_number": "+15550100", "body": "@Recipient hello", "transport": "sms"},
            settings=self.settings,
        )
        self.assertEqual(response["meshcore_delivery"]["status"], "blocked_aprs_routing_disabled")
        self.assertEqual(self.app.delivery_store.list_aprs_outbound_deliveries(), [])
        self.assertEqual(self.app.delivery_store.list_pending_messages(), [])

    def test_disabled_routing_still_records_gateway_ack(self) -> None:
        control = self.app.aprs_routing_control
        dispatcher = self.app.aprs_delivery_dispatcher
        client = self.app.aprs_rf_gateway_api
        assert control is not None and dispatcher is not None and client is not None
        self.app.delivery_store.enqueue_aprs_delivery(
            source_event_id="sms:one", sender_user_id="sender",
            target_user_id=self.recipient.user.user_id, addressee="W1ABC-7",
            message_text="hello", conversation_scope="single",
        )
        with patch.object(client, "send_message", return_value={"outbound_id": "a" * 32}), \
                patch.object(client, "get_outbound_message", return_value={
                    "source": "live", "message": {"status": "acked"},
                }):
            control.poll(dispatcher, {"connected": True, "message_tx_enabled": True})
            control.set_enabled(False)
            control.poll(dispatcher, {"connected": True, "message_tx_enabled": True})
        self.assertEqual(self.app.delivery_store.list_aprs_outbound_deliveries()[0]["state"], "acked")

    def test_disabling_waits_for_inflight_submission_and_holds_next_record(self) -> None:
        control = self.app.aprs_routing_control
        dispatcher = self.app.aprs_delivery_dispatcher
        client = self.app.aprs_rf_gateway_api
        assert control is not None and dispatcher is not None and client is not None
        for index in range(2):
            self.app.delivery_store.enqueue_aprs_delivery(
                source_event_id=f"sms:{index}", sender_user_id="sender",
                target_user_id=self.recipient.user.user_id, addressee="W1ABC-7",
                message_text=f"hello {index}", conversation_scope="single",
            )
        started, release, disabled = Event(), Event(), Event()

        def send(**kwargs: object) -> dict[str, str]:
            started.set()
            if not release.wait(5):
                raise TimeoutError("Test did not release submission.")
            return {"outbound_id": "a" * 32}

        def disable() -> None:
            control.set_enabled(False)
            disabled.set()

        with patch.object(client, "send_message", side_effect=send) as sender, \
                patch.object(client, "get_outbound_message", return_value={
                    "source": "live", "message": {"status": "sent_to_modem"},
                }), ThreadPoolExecutor(max_workers=2) as executor:
            submitted = executor.submit(control.poll, dispatcher, {"connected": True, "message_tx_enabled": True})
            self.assertTrue(started.wait(5))
            stopping = executor.submit(disable)
            try:
                self.assertFalse(disabled.wait(0.1))
            finally:
                release.set()
            submitted.result(timeout=5)
            stopping.result(timeout=5)
            control.poll(dispatcher, {"connected": True, "message_tx_enabled": True})
            self.assertEqual(sender.call_count, 1)
        self.assertEqual(
            [row["state"] for row in self.app.delivery_store.list_aprs_outbound_deliveries()],
            ["submitted", "queued"],
        )

    def test_workbench_routing_control_requires_local_json_and_persists(self) -> None:
        config = WorkbenchConfig(
            settings=self.settings, static_dir=self.settings.project_root, app=self.app,
            process_registry=LocalProcessRegistry(self.settings, workbench_host="127.0.0.1", workbench_port=0),
            listen_host="127.0.0.1", listen_port=0, started_at_utc=datetime.now(timezone.utc).isoformat(),
        )
        with WorkbenchServer(("127.0.0.1", 0), WorkbenchHandler, config) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                url = f"http://127.0.0.1:{server.server_address[1]}/api/gateways/aprs-rf/routing"
                headers = {"Content-Type": "application/json"}
                foreign = Request(url, b'{"enabled":false}', {**headers, "Origin": "http://example.test"})
                with self.assertRaises(HTTPError) as forbidden:
                    urlopen(foreign, timeout=5)
                self.assertEqual(forbidden.exception.code, 403)
                forbidden.exception.close()
                invalid = Request(url, b'{"enabled":"false"}', headers)
                with self.assertRaises(HTTPError) as bad:
                    urlopen(invalid, timeout=5)
                self.assertEqual(bad.exception.code, 400)
                bad.exception.close()
                with patch.object(self.app.delivery_store, "set_aprs_routing_enabled", side_effect=sqlite3.OperationalError("disk")), \
                        self.assertLogs("ehn_basestation.app.workbench_server", level="ERROR"):
                    with self.assertRaises(HTTPError) as failed:
                        urlopen(Request(url, b'{"enabled":false}', headers), timeout=5)
                    self.assertEqual(failed.exception.code, 500)
                    failed.exception.close()
                self.assertTrue(self.app.aprs_routing_control.enabled)
                with urlopen(Request(url, b'{"enabled":false}', headers), timeout=5) as response:
                    self.assertFalse(json.load(response)["enabled"])
                self.assertFalse(create_app(settings=self.settings).aprs_routing_control.enabled)
                with urlopen(Request(url, b'{"enabled":true}', headers), timeout=5) as response:
                    self.assertTrue(json.load(response)["enabled"])
                self.assertTrue(self.app.aprs_routing_control.enabled)
                config.listen_host = "0.0.0.0"
                with patch.object(self.app.aprs_rf_gateway_api, "get_details", return_value={"connected": True}), \
                        patch.object(self.app.aprs_rf_gateway_api, "list_outbound_messages", return_value=[]):
                    with urlopen(url.removesuffix("/routing"), timeout=5) as response:
                        self.assertFalse(json.load(response)["ehn_routing_available"])
                with self.assertRaises(HTTPError) as forbidden_lan:
                    urlopen(Request(url, b'{"enabled":false}', headers), timeout=5)
                self.assertEqual(forbidden_lan.exception.code, 403)
                forbidden_lan.exception.close()
                self.assertTrue(self.app.aprs_routing_control.enabled)
                config.settings = replace(self.settings, aprs_rf_routing_lan_control_enabled=True)
                with patch.object(self.app.aprs_rf_gateway_api, "get_details", return_value={"connected": True}), \
                        patch.object(self.app.aprs_rf_gateway_api, "list_outbound_messages", return_value=[]):
                    with urlopen(url.removesuffix("/routing"), timeout=5) as response:
                        self.assertTrue(json.load(response)["ehn_routing_available"])
                with self.assertRaises(HTTPError) as forbidden_origin:
                    urlopen(foreign, timeout=5)
                self.assertEqual(forbidden_origin.exception.code, 403)
                forbidden_origin.exception.close()
                with urlopen(Request(url, b'{"enabled":false}', headers), timeout=5) as response:
                    self.assertFalse(json.load(response)["enabled"])
            finally:
                server.shutdown()
                worker.join(timeout=5)

    def test_workbench_surfaces_delivery_database_errors(self) -> None:
        with patch.object(self.app.delivery_store, "list_aprs_outbound_deliveries", side_effect=sqlite3.OperationalError("disk error")), \
                patch.object(self.app.delivery_store, "list_aprs_inbound_messages", side_effect=sqlite3.OperationalError("disk error")), \
                patch.object(self.app.aprs_rf_gateway_api, "get_details", side_effect=APRSGatewayAPIError("offline")), \
                self.assertLogs("ehn_basestation.app.workbench_server", level="ERROR"):
            response = build_aprs_rf_gateway_payload(self.app)
        self.assertEqual(response["ehn_outbound_deliveries_error"], "disk error")
        self.assertEqual(response["accepted_messages_error"], "disk error")

    def test_oversized_direct_message_is_rejected_not_silently_queued(self) -> None:
        _, response = receive_android_sms_inbound_payload(
            self.app, {"from_number": "+15550100", "body": "@Recipient " + "x" * 67, "transport": "sms"},
            settings=self.settings,
        )
        self.assertFalse(response["meshcore_delivery"]["accepted"])
        self.assertEqual(response["meshcore_delivery"]["status"], "blocked_invalid_aprs")
        self.assertEqual(self.app.delivery_store.list_aprs_outbound_deliveries(), [])
        self.assertEqual(self.app.delivery_store.list_pending_messages(), [])

    def test_repeat_source_event_does_not_create_another_delivery(self) -> None:
        request = DirectedPrivateDeliveryRequest(
            delivery_id="delivery-1", destination={"native_address": "W1ABC-7"},
            payload={"text": "SMS Sender: hello"},
            metadata={
                "source_network": "sms", "source_gateway_id": "phone", "source_event_id": "event-1",
                "source_user_id": "sender", "target_user_id": self.recipient.user.user_id,
                "conversation_scope": "single",
            },
        )
        first = self.app.delivery_orchestrator.send_directed_private(network="aprs", request=request)
        request.delivery_id = "delivery-2"
        second = self.app.delivery_orchestrator.send_directed_private(network="aprs", request=request)
        self.assertTrue(first.accepted and second.accepted)
        self.assertEqual(first.transport_message_id, second.transport_message_id)
        self.assertEqual(len(self.app.delivery_store.list_aprs_outbound_deliveries()), 1)

    def test_sms_group_queues_only_eligible_aprs_users(self) -> None:
        self.app.directory_store.create_local_user(
            display_name="Direct only", endpoint_network="APRS", endpoint_address="W2XYZ",
            messaging_mode="DIRECT",
        )
        self.app.directory_store.create_local_user(
            display_name="Disabled", endpoint_network="APRS", endpoint_address="N1ABC",
            endpoint_enabled=False,
        )
        _, response = receive_android_sms_inbound_payload(
            self.app, {"from_number": "+15550100", "body": "& hello", "transport": "sms"},
            settings=self.settings,
        )
        self.assertEqual(response["group_delivery"]["aprs"]["queued_count"], 1)
        records = self.app.delivery_store.list_aprs_outbound_deliveries(include_content=True)
        self.assertEqual([(row["target_user_id"], row["conversation_scope"]) for row in records],
                         [(self.recipient.user.user_id, "group")])
        self.assertEqual(records[0]["message_text"], "SMS Sender: hello")

    def test_group_replay_is_idempotent_and_excludes_sender(self) -> None:
        other = self.app.directory_store.create_local_user(
            display_name="Other", endpoint_network="APRS", endpoint_address="N1ABC",
        )
        kwargs = {
            "body": "MeshCore Sender: hi", "event_key": "group-1",
            "source_network": "meshcore", "source_gateway_id": "mesh-1",
            "exclude_user_id": self.recipient.user.user_id,
        }
        _queue_group_aprs(self.app, **kwargs)
        _queue_group_aprs(self.app, **kwargs)
        records = self.app.delivery_store.list_aprs_outbound_deliveries()
        self.assertEqual([row["target_user_id"] for row in records], [other.user.user_id])

    def test_group_rejects_oversize_and_ambiguous_endpoints(self) -> None:
        result = _queue_group_aprs(
            self.app, body="x" * 68, event_key="group-oversize",
            source_network="sms", source_gateway_id="sms",
        )
        self.assertEqual(result["rejected_count"], 1)
        self.assertEqual(self.app.delivery_store.list_aprs_outbound_deliveries(), [])
        self.app.directory_store.create_local_user(
            display_name="Duplicate", endpoint_network="APRS", endpoint_address="W1ABC-7",
        )
        result = _queue_group_aprs(
            self.app, body="hello", event_key="group-ambiguous",
            source_network="sms", source_gateway_id="sms",
        )
        self.assertEqual(result["rejected_count"], 2)
        self.assertEqual(self.app.delivery_store.list_aprs_outbound_deliveries(), [])

    def test_group_event_key_does_not_store_fallback_message_text(self) -> None:
        _queue_group_aprs(
            self.app, body="hello", event_key="fallback:private message text",
            source_network="meshcore", source_gateway_id="mesh",
        )
        record = self.app.delivery_store.list_aprs_outbound_deliveries()[0]
        self.assertNotIn("private message text", record["source_event_id"])

    def test_group_includes_authority_only_recipient(self) -> None:
        authority_user = self.app.authority_directory_store.create_local_user(
            display_name="Authority user", endpoint_network="APRS", endpoint_address="N1ABC",
        )
        result = _queue_group_aprs(
            self.app, body="hello", event_key="authority-group",
            source_network="sms", source_gateway_id="sms",
        )
        self.assertEqual(result["queued_count"], 2)
        records = self.app.delivery_store.list_aprs_outbound_deliveries()
        self.assertIn(authority_user.user.user_id, [row["target_user_id"] for row in records])


class APRSRegistrationTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.directory_path = root / "directory.db"
        self.directory = DirectoryStore(self.directory_path, origin_station_id="test")
        self.directory.initialize()
        self.delivery = DeliveryStore(root / "delivery.db")
        self.delivery.initialize()
        self.registration = APRSRegistration(self.directory, self.delivery, station_id="test")

    def accept(self, **changes: object) -> dict[str, object]:
        return self.registration.accept_message({
            "gateway_id": "aprs-rf-gateway", "event_id": "1", "disposition": "ehn_directed",
            "sender_endpoint": "W1ABC-7", "addressee": "N0CALL-10", "message_text": " Register ",
            "message_id": "1", "received_at_utc": datetime.now(timezone.utc).isoformat(),
            **changes,
        }, "stream")

    def test_generic_registration_resolution_rejects_ambiguous_non_aprs_endpoints(self) -> None:
        resolver = RegistrationResolver(
            self.directory, network="sms", normalize_address=str.strip,
        )
        self.assertIsNone(resolver.find_eligible_user("+15550001"))
        user = self.directory.create_local_user(
            display_name="First", endpoint_network="SMS", endpoint_address="+15550001",
        )
        result = resolver.find_eligible_user(" +15550001 ")
        assert result is not None
        self.assertEqual(result[0].user.user_id, user.user.user_id)
        self.directory.create_local_user(
            display_name="Second", endpoint_network="SMS", endpoint_address="+15550001",
        )
        with self.assertRaises(RegistrationConflictError):
            resolver.find_eligible_user("+15550001")

    def test_generic_registration_resolution_refuses_disabled_endpoint(self) -> None:
        self.directory.create_local_user(
            display_name="Pending", endpoint_network="SMS", endpoint_address="+15550002",
            endpoint_enabled=False,
        )
        resolver = RegistrationResolver(
            self.directory, network="SMS", normalize_address=str.strip,
        )
        with self.assertRaisesRegex(RegistrationConflictError, "not eligible"):
            resolver.find_eligible_user("+15550002")

    def test_generic_registration_request_is_separate_per_network_and_reopens(self) -> None:
        now = datetime.now(timezone.utc)
        self.directory.request_registration(
            "SMS", "W1ABC-7", display_name="Phone user", received_at=now,
            new_message=True, request_id="sms-1",
        )
        self.accept()
        requests = self.directory.list_registration_requests()
        self.assertEqual({row["network"] for row in requests}, {"SMS", "APRS"})
        self.directory.decide_registration("SMS", "W1ABC-7", "reject")
        self.directory.request_registration(
            "SMS", "W1ABC-7", display_name="Phone user", received_at=now,
            new_message=True, request_id="sms-2",
        )
        sms = self.directory.find_user_by_endpoint(network="SMS", native_address="W1ABC-7")
        assert sms is not None
        self.assertEqual(sms.user.status, "pending")
        self.assertFalse(sms.endpoints[0].enabled)
        self.directory.decide_registration("SMS", "W1ABC-7", "approve")
        approved = self.directory.get_user_by_id(sms.user.user_id)
        assert approved is not None
        self.assertEqual(approved.user.status, "active")
        self.assertTrue(approved.endpoints[0].enabled)
        self.assertEqual(self.directory.claim_registration_notice("SMS"), ("W1ABC-7", "approved"))
        self.assertEqual(self.directory.claim_registration_notice("APRS"), ("W1ABC-7", "pending"))

    def test_concurrent_requests_create_one_pending_user(self) -> None:
        now = datetime.now(timezone.utc)

        def request(index: int) -> None:
            self.directory.request_registration(
                "SMS", "+15550001", display_name="Phone user", received_at=now,
                new_message=True, request_id=f"request-{index}",
            )

        with ThreadPoolExecutor(max_workers=6) as executor:
            list(executor.map(request, range(12)))
        requests = self.directory.list_registration_requests(network="SMS")
        self.assertEqual(len(requests), 1)
        entry = self.directory.find_user_by_endpoint(
            network="SMS", native_address="+15550001", require_unique=True,
        )
        assert entry is not None
        self.assertEqual(entry.user.status, "pending")
        self.assertEqual(requests[0]["user_id"], entry.user.user_id)

    def test_generic_service_creates_pending_then_observes_approved_user(self) -> None:
        resolver = RegistrationResolver(
            self.directory, network="SMS", normalize_address=str.strip,
        )
        service = RegistrationService(self.directory, self.delivery, station_id="test", resolver=resolver)
        replies: list[tuple[str, str]] = []
        def queue_observed(request_id: str, user_id: str) -> None:
            replies.append((request_id, user_id))
        now = datetime.now(timezone.utc)
        service.request(
            "+15550001", received_at=now, request_id="first", new_message=True,
            display_name="Phone user", queue_observed=queue_observed,
        )
        self.assertEqual(replies, [])
        self.directory.decide_registration("SMS", "+15550001", "approve")
        entry = self.directory.find_user_by_endpoint(network="SMS", native_address="+15550001")
        assert entry is not None
        service.request(
            "+15550001", received_at=now, request_id="second", new_message=True,
            display_name="Phone user", queue_observed=queue_observed,
        )
        self.assertEqual(replies, [("second", entry.user.user_id)])
        presence = self.delivery.get_user_presence(entry.user.user_id)
        assert presence is not None
        self.assertEqual(presence.last_seen_via_network, "sms")
        self.assertEqual(len(self.directory.list_registration_requests(network="SMS")), 1)

    def test_generic_message_handler_requires_direct_matching_network_and_normalizes_address(self) -> None:
        resolver = RegistrationResolver(
            self.directory, network="SMS", normalize_address=lambda address: address.replace(" ", ""),
        )
        service = RegistrationService(self.directory, self.delivery, station_id="test", resolver=resolver)
        options = {
            "received_at": datetime.now(timezone.utc), "request_id": "first", "new_message": True,
            "display_name": "Phone user", "queue_observed": lambda request_id, user_id: None,
        }
        for network, text, is_group in [
            ("sms", "REGISTER please", False), ("sms", "REGISTER", True), ("aprs", "REGISTER", False),
        ]:
            self.assertFalse(service.handle_message(
                InboundTextMessage(
                    gateway_id="test", network=network, sender_endpoint="+1 5550001",
                    text=text, is_ehn_group_channel=is_group,
                ), **options,
            ))
        self.assertEqual(self.directory.list_registration_requests(), [])
        self.assertTrue(service.handle_message(
            InboundTextMessage(
                gateway_id="test", network="sms", sender_endpoint="+1 5550001", text="REGISTER",
            ), **options,
        ))
        self.assertIsNotNone(self.directory.find_user_by_endpoint(network="SMS", native_address="+15550001"))

    def test_generic_notice_dispatcher_uses_directed_sender(self) -> None:
        self.directory.request_registration(
            "SMS", "+15550001", display_name="Phone user", received_at=datetime.now(timezone.utc),
            new_message=True, request_id="first",
        )
        resolver = RegistrationResolver(self.directory, network="SMS", normalize_address=str.strip)
        dispatcher = RegistrationNoticeDispatcher(
            self.directory, resolver, claim_observed=lambda: None,
            finish_observed=lambda inbound_id, state, detail: None,
            render_notice=lambda kind, name, address: f"{kind} for {address}",
            logger=logging.getLogger(__name__), interval_seconds=30,
        )
        adapter = Mock()
        adapter.send_directed_private.return_value = DeliveryResult(
            delivery_id="test", gateway_id="test", network="sms", accepted=True,
            status="queued", transport_message_id="reply-1",
        )
        dispatcher.send_next(adapter, now=100, ready=True)
        request = adapter.send_directed_private.call_args.args[0]
        self.assertEqual(request.destination["native_address"], "+15550001")
        self.assertEqual(request.payload["text"], "pending for +15550001")
        row, = self.directory.list_registration_requests(network="SMS")
        self.assertEqual((row["notice_state"], row["notice_detail"]), ("submitted", "reply-1"))

    def test_registration_receipt_approval_and_restart(self) -> None:
        self.assertTrue(self.accept()["durably_accepted"])
        self.assertEqual(self.accept(event_id="2")["acceptance_status"], "duplicate")
        pending, = self.directory.list_aprs_registrations()
        self.assertEqual((pending["address"], pending["status"], pending["notice_state"]),
                         ("W1ABC-7", "pending", "queued"))
        pending_user = self.directory.find_user_by_endpoint(network="APRS", native_address="W1ABC-7")
        assert pending_user is not None
        self.assertEqual(pending_user.user.status, "pending")
        self.directory.decide_aprs_registration("W1ABC-7", "approve")
        restarted = DirectoryStore(self.directory_path, origin_station_id="test")
        restarted.initialize()
        approved, = restarted.list_aprs_registrations()
        entry = restarted.find_user_by_endpoint(network="APRS", native_address="W1ABC-7")
        assert entry is not None
        self.assertEqual((approved["status"], approved["user_id"], entry.user.display_name),
                         ("approved", entry.user.user_id, "W1ABC"))
        self.assertFalse(entry.endpoints[0].verified)
        with self.assertRaises(ValueError):
            restarted.decide_aprs_registration("W1ABC-7", "revoke")

    def test_interrupted_registration_is_recovered_without_gateway_replay(self) -> None:
        with patch.object(self.registration.registration, "handle_message", side_effect=RuntimeError("crash")):
            with self.assertRaisesRegex(RuntimeError, "crash"):
                self.accept()
        self.assertEqual(self.directory.list_aprs_registrations(), [])
        self.delivery.list_aprs_inbound_messages(
            now=(datetime.now(timezone.utc) + timedelta(days=8)).isoformat(),
        )
        self.assertEqual(len(self.delivery.pending_aprs_registration_work()), 1)
        APRSRegistration(self.directory, self.delivery, station_id="test")
        requests = self.directory.list_aprs_registrations()
        self.assertEqual(len(requests), 1)
        self.assertEqual((requests[0]["address"], requests[0]["status"]), ("W1ABC-7", "pending"))

    def test_recovery_does_not_repeat_decision_after_operator_approval(self) -> None:
        with patch.object(self.delivery, "finish_aprs_registration_work", side_effect=RuntimeError("crash")):
            with self.assertRaisesRegex(RuntimeError, "crash"):
                self.accept()
        self.directory.decide_aprs_registration("W1ABC-7", "approve")
        APRSRegistration(self.directory, self.delivery, station_id="test")
        row, = self.directory.list_aprs_registrations()
        self.assertEqual((row["status"], row["notice_state"]), ("approved", "queued"))
        self.assertIsNone(self.delivery.claim_aprs_observed_reply())
        self.assertEqual(self.delivery.pending_aprs_registration_work(), [])

    def test_recovery_does_not_resend_known_user_reply(self) -> None:
        self.directory.create_local_user(
            display_name="Existing", endpoint_network="APRS", endpoint_address="W1ABC-7",
        )
        with patch.object(self.delivery, "finish_aprs_registration_work", side_effect=RuntimeError("crash")):
            with self.assertRaisesRegex(RuntimeError, "crash"):
                self.accept()
        observed = self.delivery.claim_aprs_observed_reply()
        assert observed is not None
        self.delivery.finish_aprs_observed_reply(observed[0], "submitted", "radio-1")
        APRSRegistration(self.directory, self.delivery, station_id="test")
        self.assertIsNone(self.delivery.claim_aprs_observed_reply())
        self.assertEqual(self.delivery.pending_aprs_registration_work(), [])
        self.assertEqual(self.directory.list_aprs_registrations(), [])

    def test_interrupted_registration_is_recovered_before_acknowledgement(self) -> None:
        message = {
            "gateway_id": "aprs-rf-gateway", "event_id": "one", "disposition": "ehn_directed",
            "sender_endpoint": "W1ABC-7", "addressee": "N0CALL-10", "message_text": "REGISTER",
            "message_id": "1", "received_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        status = {
            "api_version": 1, "gateway_id": "aprs-rf-gateway", "receiver_status": "connected",
            "connected": True, "position_beacon_enabled": False, "auto_ack_enabled": True,
        }
        page = {
            "api_version": 1, "stream_id": "stream", "positions": [], "events": [],
            "directed_messages": [message], "activity_available": True, "next_cursor": "1", "has_more": False,
        }
        client = APRSGatewayAPIClient("http://127.0.0.1:18099", accept_message=self.registration.accept_message)
        with patch.object(client, "_get_json", side_effect=[status, page]), \
                patch.object(client, "_request_json") as ack, \
                patch.object(self.registration.registration, "handle_message", side_effect=RuntimeError("crash")):
            with self.assertRaisesRegex(RuntimeError, "crash"):
                client.get_details()
            ack.assert_not_called()
        restarted = APRSRegistration(self.directory, self.delivery, station_id="test")
        self.assertEqual(len(self.directory.list_aprs_registrations()), 1)
        client = APRSGatewayAPIClient("http://127.0.0.1:18099", accept_message=restarted.accept_message)
        with patch.object(client, "_get_json", side_effect=[status, page]), \
                patch.object(client, "_request_json", return_value={"api_version": 1, "ack_status": "sent_to_modem"}) as ack:
            client.get_details()
            ack.assert_called_once()
        self.assertEqual(len(self.directory.list_aprs_registrations()), 1)

    def test_stale_and_noncommand_messages_do_not_register(self) -> None:
        self.accept(event_id="stale", message_id=None,
                    received_at_utc=(datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat())
        self.accept(event_id="other", message_text="REGISTER please")
        self.assertEqual(len(self.delivery.list_aprs_inbound_messages()), 2)
        self.assertEqual(self.directory.list_aprs_registrations(), [])

    def test_fresh_unnumbered_registration_stays_pending_and_queues_one_reply(self) -> None:
        first = self.accept(message_id=None)
        self.assertTrue(first["durably_accepted"])
        self.assertEqual(first["ack_status"], "not_sent")
        self.assertEqual(self.directory.claim_aprs_registration_notice(), ("W1ABC-7", "pending"))
        self.directory.finish_aprs_registration_notice("W1ABC-7", "submitted")
        self.assertEqual(self.accept(event_id="repeat", message_id=None)["acceptance_status"], "duplicate")
        pending, = self.directory.list_aprs_registrations()
        self.assertEqual((pending["status"], pending["notice_state"]), ("pending", "submitted"))
        self.assertIsNone(self.directory.claim_aprs_registration_notice())
        pending_user = self.directory.find_user_by_endpoint(network="APRS", native_address="W1ABC-7")
        assert pending_user is not None
        self.assertFalse(pending_user.endpoints[0].enabled)

    def test_fresh_retry_of_pre_restart_unnumbered_request_can_register(self) -> None:
        old_timestamp = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        self.accept(event_id="old", message_id=None, received_at_utc=old_timestamp)
        self.registration = APRSRegistration(self.directory, self.delivery, station_id="test")
        self.accept(event_id="old", message_id=None, received_at_utc=old_timestamp)
        self.assertEqual(self.directory.list_aprs_registrations(), [])
        self.assertEqual(self.accept(event_id="fresh", message_id=None)["acceptance_status"], "duplicate")
        self.assertEqual(self.directory.claim_aprs_registration_notice(), ("W1ABC-7", "pending"))

    def test_existing_directory_user_is_observed_without_registration_entry(self) -> None:
        entry = self.directory.create_local_user(
            display_name="N0ZZ-v2", endpoint_network="APRS", endpoint_address="W1ABC-7",
        )
        self.accept()
        self.assertEqual(self.directory.list_aprs_registrations(), [])
        presence = self.delivery.get_user_presence(entry.user.user_id)
        assert presence is not None
        self.assertEqual(presence.last_seen_endpoint_id, entry.endpoints[0].endpoint_id)
        api = APRSGatewayAPIClient("http://127.0.0.1:18099")
        with patch.object(api, "send_message", return_value={"outbound_id": "notice"}) as send:
            self.registration.send_next_notice(APRSOutboundAdapter(api), {"connected": True, "message_tx_enabled": True})
        send.assert_called_once_with(addressee="W1ABC-7", text="N0ZZ-v2 observed")
        self.assertEqual(self.directory.list_aprs_registrations(), [])

    def test_existing_user_with_epoch_presence_can_register(self) -> None:
        entry = self.directory.create_local_user(
            display_name="Existing", endpoint_network="APRS", endpoint_address="W1ABC-7",
        )
        earlier = datetime.now(timezone.utc) - timedelta(days=1)
        self.delivery.upsert_user_presence(
            user_id=entry.user.user_id, last_seen_station_id="test", last_seen_via_network="meshcore",
            last_seen_at=str(int(earlier.timestamp())),
        )
        self.accept()
        presence = self.delivery.get_user_presence(entry.user.user_id)
        assert presence is not None
        self.assertEqual(presence.last_seen_via_network, "aprs")
        self.assertIsNotNone(self.delivery.claim_aprs_observed_reply())
        self.assertEqual(self.delivery.pending_aprs_registration_work(), [])
        future = str(int((datetime.now(timezone.utc) + timedelta(days=1)).timestamp()))
        self.delivery.upsert_user_presence(
            user_id=entry.user.user_id, last_seen_station_id="test", last_seen_via_network="meshcore",
            last_seen_at=future,
        )
        self.accept(event_id="new", message_id="2")
        presence = self.delivery.get_user_presence(entry.user.user_id)
        assert presence is not None
        self.assertEqual((presence.last_seen_at, presence.last_seen_via_network), (future, "meshcore"))

    def test_unparseable_presence_does_not_block_registration_reply(self) -> None:
        entry = self.directory.create_local_user(
            display_name="Existing", endpoint_network="APRS", endpoint_address="W1ABC-7",
        )
        self.delivery.upsert_user_presence(
            user_id=entry.user.user_id, last_seen_station_id="test", last_seen_via_network="meshcore",
            last_seen_at="invalid timestamp",
        )
        with self.assertLogs("ehn_basestation.directory.registration", level="WARNING"):
            self.accept()
        presence = self.delivery.get_user_presence(entry.user.user_id)
        assert presence is not None
        self.assertEqual(presence.last_seen_at, "invalid timestamp")
        self.assertIsNotNone(self.delivery.claim_aprs_observed_reply())
        self.assertEqual(self.delivery.pending_aprs_registration_work(), [])

    def test_unknown_ssid_creates_a_pending_directory_user_and_can_be_rejected_then_reopened(self) -> None:
        self.accept()
        entry = self.directory.find_user_by_endpoint(network="APRS", native_address="W1ABC-7")
        assert entry is not None
        self.assertEqual((entry.user.display_name, entry.user.status, entry.identity.status),
                         ("W1ABC", "pending", "pending"))
        self.assertFalse(entry.endpoints[0].enabled)
        self.directory.decide_aprs_registration("W1ABC-7", "reject")
        rejected = self.directory.get_user_by_id(entry.user.user_id)
        assert rejected is not None
        self.assertEqual(rejected.user.status, "rejected")
        self.accept(event_id="new", message_id="2")
        reopened = self.directory.get_user_by_id(entry.user.user_id)
        assert reopened is not None
        self.assertEqual(reopened.user.status, "pending")
        self.assertFalse(reopened.endpoints[0].enabled)

    def test_known_user_retries_are_coalesced_and_not_replayed_after_restart(self) -> None:
        self.directory.create_local_user(
            display_name="Existing", endpoint_network="APRS", endpoint_address="W1ABC-7",
        )
        self.accept()
        self.accept(event_id="new", message_id="2")
        observed = self.delivery.claim_aprs_observed_reply()
        assert observed is not None
        self.registration = APRSRegistration(self.directory, self.delivery, station_id="test")
        self.assertIsNone(self.delivery.claim_aprs_observed_reply())
        self.accept(event_id="new", message_id="2")
        self.assertIsNone(self.delivery.claim_aprs_observed_reply())
        self.accept(event_id="newer", message_id="3")
        self.assertIsNotNone(self.delivery.claim_aprs_observed_reply())
        self.assertEqual(self.directory.list_aprs_registrations(), [])

    def test_known_user_must_remain_eligible_until_reply(self) -> None:
        entry = self.directory.create_local_user(
            display_name="Existing", endpoint_network="APRS", endpoint_address="W1ABC-7",
        )
        self.accept()
        with closing(sqlite3.connect(self.directory_path)) as connection, connection:
            connection.execute("UPDATE endpoints SET enabled = 0 WHERE endpoint_id = ?", (entry.endpoints[0].endpoint_id,))
        api = APRSGatewayAPIClient("http://127.0.0.1:18099")
        with patch.object(api, "send_message") as send, \
                self.assertLogs("ehn_basestation.directory.aprs_registration", level="WARNING"):
            self.registration.send_next_notice(APRSOutboundAdapter(api), {"connected": True, "message_tx_enabled": True})
            result = self.accept(event_id="new", message_id="2")
        send.assert_not_called()
        self.assertIn("not eligible", str(result["registration_error"]))
        self.assertEqual(self.directory.list_aprs_registrations(), [])

    def test_gateway_acceptance_without_message_id_is_not_replayed(self) -> None:
        self.accept()
        adapter = APRSOutboundAdapter(APRSGatewayAPIClient("http://127.0.0.1:18099"))
        with patch.object(adapter, "send_directed_private", return_value=DeliveryResult(
            delivery_id="test", gateway_id="aprs", network="aprs", accepted=True,
            status="submitted", transport_message_id=None,
        )), self.assertLogs("ehn_basestation.directory.aprs_registration", level="WARNING"):
            self.registration.send_next_notice(adapter, {"connected": True, "message_tx_enabled": True})
        row, = self.directory.list_aprs_registrations()
        self.assertEqual(row["notice_state"], "uncertain")
        self.assertIsNone(self.directory.claim_aprs_registration_notice())

    def test_existing_inbound_table_is_migrated_for_observed_replies(self) -> None:
        path = self.directory_path.parent / "old-delivery.db"
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute(
                """CREATE TABLE aprs_inbound_messages (
                    inbound_id TEXT PRIMARY KEY, gateway_id TEXT NOT NULL, sender_endpoint TEXT NOT NULL,
                    addressee TEXT NOT NULL, aprs_message_id TEXT, message_text TEXT NOT NULL,
                    first_received_at TEXT NOT NULL, accepted_at TEXT NOT NULL,
                    dedup_until TEXT NOT NULL, expires_at TEXT NOT NULL
                )"""
            )
            now = datetime.now(timezone.utc).isoformat()
            future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
            connection.execute(
                "INSERT INTO aprs_inbound_messages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("old", "gateway", "W1ABC-7", "N0CALL-10", "1", "REGISTER", now, now, future, future),
            )
        delivery = DeliveryStore(path)
        delivery.initialize()
        delivery.queue_aprs_observed_reply("old", "user-1")
        self.assertEqual(delivery.claim_aprs_observed_reply(), ("old", "W1ABC-7", "user-1"))

    def test_approval_and_repeat_registration_preserve_observed_shared_identity(self) -> None:
        entry = self.directory.create_provisional_sender(
            display_name="W1ABC", network="MESHCORE", native_address="mesh-key",
            actor_class="person", messaging_mode="BOTH",
        )
        before = entry.endpoints[0]
        self.accept()
        pending = self.directory.find_user_by_endpoint(network="APRS", native_address="W1ABC-7")
        assert pending is not None
        self.directory.decide_aprs_registration("W1ABC-7", "approve", link_user_id=entry.user.user_id)
        approved, = self.directory.list_aprs_registrations()
        self.assertEqual(approved["user_id"], entry.user.user_id)
        self.assertIsNone(self.directory.get_user_by_id(pending.user.user_id))
        updated = self.directory.get_user_by_id(entry.user.user_id)
        assert updated is not None
        self.assertEqual((updated.user.status, updated.identity.status), ("observed", "observed"))
        self.assertIn(before, updated.endpoints)
        self.assertEqual(self.directory.claim_aprs_registration_notice(), ("W1ABC-7", "approved"))
        self.directory.finish_aprs_registration_notice("W1ABC-7", "submitted")
        approved, = self.directory.list_aprs_registrations()
        self.accept(event_id="new", message_id="2")
        self.assertIsNotNone(self.delivery.get_user_presence(entry.user.user_id))
        self.assertEqual(self.directory.list_aprs_registrations(), [approved])
        self.assertIsNotNone(self.delivery.claim_aprs_observed_reply())

    def test_user_with_an_aprs_endpoint_cannot_merge_an_additional_ssid(self) -> None:
        entry = self.directory.create_provisional_sender(
            display_name="W1ABC", network="APRS", native_address="W1ABC-12",
            actor_class="person", messaging_mode="BOTH",
        )
        self.accept()
        with self.assertRaises(APRSRegistrationConflictError):
            self.directory.decide_aprs_registration("W1ABC-7", "approve", link_user_id=entry.user.user_id)
        self.directory.decide_aprs_registration("W1ABC-7", "approve")
        updated = self.directory.get_user_by_id(entry.user.user_id)
        assert updated is not None
        self.assertEqual((updated.user.status, updated.identity.status), ("observed", "observed"))
        self.assertEqual({endpoint.native_address for endpoint in updated.endpoints}, {"W1ABC-12"})

    def test_disabled_endpoint_or_suspended_identity_remains_blocked(self) -> None:
        self.accept()
        entry = self.directory.find_user_by_endpoint(network="APRS", native_address="W1ABC-7")
        assert entry is not None
        with closing(sqlite3.connect(self.directory_path)) as connection, connection:
            connection.execute("UPDATE endpoints SET enabled = 1 WHERE endpoint_id = ?", (entry.endpoints[0].endpoint_id,))
        with self.assertRaises(APRSRegistrationConflictError):
            self.directory.decide_aprs_registration("W1ABC-7", "approve")
        with closing(sqlite3.connect(self.directory_path)) as connection, connection:
            connection.execute("UPDATE endpoints SET enabled = 0 WHERE endpoint_id = ?", (entry.endpoints[0].endpoint_id,))
            connection.execute("UPDATE identities SET status = 'suspended' WHERE identity_id = ?", (entry.identity.identity_id,))
        with self.assertRaises(APRSRegistrationConflictError):
            self.directory.decide_aprs_registration("W1ABC-7", "approve")
        self.assertEqual(self.directory.list_aprs_registrations()[0]["status"], "pending")

    def test_approved_registration_is_unchanged_when_user_registers_again(self) -> None:
        self.accept()
        self.directory.decide_aprs_registration("W1ABC-7", "approve")
        self.assertEqual(self.directory.claim_aprs_registration_notice(), ("W1ABC-7", "approved"))
        self.directory.finish_aprs_registration_notice("W1ABC-7", "submitted")
        approved, = self.directory.list_aprs_registrations()
        user_id = approved["user_id"]
        assert isinstance(user_id, str)
        self.accept(event_id="new", message_id="2")
        presence = self.delivery.get_user_presence(user_id)
        assert presence is not None
        self.assertEqual(
            (presence.last_seen_station_id, presence.last_seen_via_network, presence.presence_evidence),
            ("test", "aprs", "register"),
        )
        observed = self.delivery.claim_aprs_observed_reply()
        assert observed is not None
        self.delivery.finish_aprs_observed_reply(observed[0], "submitted")
        self.assertEqual(self.directory.list_aprs_registrations(), [approved])
        self.accept(event_id="retry", message_id="2")
        self.assertIsNone(self.delivery.claim_aprs_observed_reply())
        self.assertEqual(self.directory.list_aprs_registrations(), [approved])

    def test_rejection_retry_requires_new_message_and_preserves_audit(self) -> None:
        self.accept(message_id=None)
        self.directory.decide_aprs_registration("W1ABC-7", "reject")
        self.accept(message_id=None)
        self.accept(event_id="retry", message_id=None)
        rejected, = self.directory.list_aprs_registrations()
        self.assertEqual((rejected["status"], rejected["notice_state"]), ("rejected", "cancelled"))
        self.assertIsNone(self.directory.claim_aprs_registration_notice())
        self.accept(event_id="new", message_id="2")
        pending, = self.directory.list_aprs_registrations()
        self.assertEqual((pending["status"], pending["notice_state"]), ("pending", "queued"))
        self.assertTrue(any(event["action"] == "aprs_registration_reject" for event in self.directory.list_audit_events()))

    def test_unnumbered_request_after_dedup_window_can_reopen(self) -> None:
        self.accept(message_id=None)
        self.directory.decide_aprs_registration("W1ABC-7", "reject")
        with closing(sqlite3.connect(self.delivery.database_path)) as connection, connection:
            connection.execute(
                "UPDATE aprs_inbound_messages SET dedup_until = ?",
                ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),),
            )
        self.assertEqual(self.accept(event_id="new", message_id=None)["acceptance_status"], "accepted")
        self.assertEqual(self.directory.list_aprs_registrations()[0]["status"], "pending")

    def test_reopened_registration_obeys_pending_queue_limit(self) -> None:
        self.accept()
        self.directory.decide_aprs_registration("W1ABC-7", "reject")
        with closing(sqlite3.connect(self.directory_path)) as connection, connection:
            connection.executemany(
                "INSERT INTO registration_requests "
                "(network, address, status, requested_at, updated_at, notice_state) VALUES ('APRS', ?, 'pending', ?, ?, 'queued')",
                [(f"W{index}ABC", datetime.now(timezone.utc).isoformat(), datetime.now(timezone.utc).isoformat())
                 for index in range(100)],
            )
        with self.assertLogs("ehn_basestation.directory.aprs_registration", level="WARNING"):
            result = self.accept(event_id="new", message_id="2")
        self.assertEqual(result["registration_error"], "APRS registration queue is full.")
        rejected = next(item for item in self.directory.list_aprs_registrations() if item["address"] == "W1ABC-7")
        self.assertEqual(rejected["status"], "rejected")

    def test_existing_registration_table_is_migrated_without_losing_decisions(self) -> None:
        path = self.directory_path.parent / "old.db"
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute(
                "CREATE TABLE aprs_registrations (address TEXT PRIMARY KEY, status TEXT NOT NULL, "
                "requested_at TEXT NOT NULL, updated_at TEXT NOT NULL, user_id TEXT, "
                "notice_state TEXT NOT NULL, notice_detail TEXT)"
            )
            now = datetime.now(timezone.utc).isoformat()
            connection.execute(
                "INSERT INTO aprs_registrations VALUES (?, 'rejected', ?, ?, NULL, 'cancelled', NULL)",
                ("W1ABC-7", now, now),
            )
        directory = DirectoryStore(path, origin_station_id="test")
        directory.initialize()
        self.assertEqual(directory.list_aprs_registrations()[0]["status"], "rejected")
        directory.request_aprs_registration(
            "W1ABC-7", received_at=datetime.now(timezone.utc), new_message=True, request_id="new",
        )
        self.assertEqual(directory.claim_aprs_registration_notice(), ("W1ABC-7", "pending"))

    def test_registration_migration_preserves_notice_states_and_does_not_repeat(self) -> None:
        path = self.directory_path.parent / "legacy-registration.db"
        now = datetime.now(timezone.utc).isoformat()
        rows = [
            ("W1ABC-1", "pending", now, now, "user-1", "queued", None, "repeat", "receipt-1"),
            ("W1ABC-2", "approved", now, now, "user-2", "sending", "in flight", "initial", "receipt-2"),
            ("W1ABC-3", "rejected", now, now, "user-3", "uncertain", "unknown", "initial", "receipt-3"),
        ]
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute(
                "CREATE TABLE aprs_registrations (address TEXT PRIMARY KEY, status TEXT NOT NULL, "
                "requested_at TEXT NOT NULL, updated_at TEXT NOT NULL, user_id TEXT, "
                "notice_state TEXT NOT NULL, notice_detail TEXT, notice_kind TEXT NOT NULL, "
                "last_request_id TEXT NOT NULL)"
            )
            connection.executemany("INSERT INTO aprs_registrations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        directory = DirectoryStore(path, origin_station_id="test")
        directory.initialize()
        with closing(sqlite3.connect(path)) as connection, connection:
            migrated = connection.execute(
                "SELECT address, status, requested_at, updated_at, user_id, notice_state, "
                "notice_detail, notice_kind, last_request_id FROM registration_requests "
                "WHERE network = 'APRS' ORDER BY address"
            ).fetchall()
            self.assertEqual(migrated, rows)
            connection.execute(
                "UPDATE registration_requests SET notice_state = 'submitted' "
                "WHERE network = 'APRS' AND address = 'W1ABC-1'"
            )
        directory.initialize()
        self.assertEqual(
            next(row for row in directory.list_aprs_registrations() if row["address"] == "W1ABC-1")["notice_state"],
            "submitted",
        )
        directory.recover_aprs_registration_notices()
        states = {row["address"]: row["notice_state"] for row in directory.list_aprs_registrations()}
        self.assertEqual(states, {"W1ABC-1": "submitted", "W1ABC-2": "uncertain", "W1ABC-3": "uncertain"})

    def test_registration_migration_failure_rolls_back_and_can_retry(self) -> None:
        path = self.directory_path.parent / "failed-migration.db"
        now = datetime.now(timezone.utc).isoformat()
        directory = DirectoryStore(path, origin_station_id="test")
        directory.initialize()
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("DELETE FROM directory_migrations WHERE name = 'registration_requests_v1'")
            connection.executemany(
                "INSERT INTO aprs_registrations "
                "(address, status, requested_at, updated_at, notice_state) VALUES (?, 'pending', ?, ?, 'queued')",
                [("W1ABC-1", now, now), ("W1ABC-2", now, now)],
            )
            connection.execute(
                "INSERT INTO registration_requests "
                "(network, address, status, requested_at, updated_at, notice_state) "
                "VALUES ('APRS', 'W1ABC-2', 'rejected', ?, ?, 'cancelled')", (now, now),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            directory.initialize()
        with closing(sqlite3.connect(path)) as connection, connection:
            self.assertEqual(connection.execute(
                "SELECT address, status FROM registration_requests"
            ).fetchall(), [("W1ABC-2", "rejected")])
            self.assertIsNone(connection.execute(
                "SELECT name FROM directory_migrations WHERE name = 'registration_requests_v1'"
            ).fetchone())
            connection.execute("DELETE FROM registration_requests WHERE network = 'APRS' AND address = 'W1ABC-2'")
        directory.initialize()
        self.assertEqual(
            {row["address"] for row in directory.list_aprs_registrations()},
            {"W1ABC-1", "W1ABC-2"},
        )

    def test_existing_pending_request_migrates_to_directory_without_replaying_reply(self) -> None:
        self.directory.request_aprs_registration("W1ABC-7", received_at=datetime.now(timezone.utc))
        registration, = self.directory.list_aprs_registrations()
        user_id = registration["user_id"]
        assert isinstance(user_id, str)
        self.directory.finish_aprs_registration_notice("W1ABC-7", "submitted")
        self.directory.delete_directory_user(user_id)
        with closing(sqlite3.connect(self.directory_path)) as connection, connection:
            connection.execute(
                "UPDATE registration_requests SET user_id = NULL, notice_state = 'submitted' "
                "WHERE network = 'APRS' AND address = 'W1ABC-7'"
            )
        restarted = APRSRegistration(self.directory, self.delivery, station_id="test")
        pending = self.directory.find_user_by_endpoint(network="APRS", native_address="W1ABC-7")
        assert pending is not None
        self.assertEqual((pending.user.display_name, pending.user.status), ("W1ABC", "pending"))
        row, = self.directory.list_aprs_registrations()
        self.assertEqual((row["user_id"], row["notice_state"]), (pending.user.user_id, "submitted"))
        api = APRSGatewayAPIClient("http://127.0.0.1:18099")
        with patch.object(api, "send_message") as send:
            restarted.send_next_notice(APRSOutboundAdapter(api), {"connected": True, "message_tx_enabled": True})
        send.assert_not_called()

    def test_merge_refuses_pending_user_with_an_added_endpoint(self) -> None:
        target = self.directory.create_local_user(
            display_name="W1ABC", endpoint_network="SMS", endpoint_address="+12025550123",
        )
        self.accept()
        pending = self.directory.find_user_by_endpoint(network="APRS", native_address="W1ABC-7")
        assert pending is not None
        payload = pending.as_dict()
        endpoints = payload["endpoints"]
        assert isinstance(endpoints, list)
        endpoints.append({"network": "MESHCORE", "native_address": "mesh-key", "enabled": False})
        self.directory.save_directory_user(payload)
        with self.assertRaises(APRSRegistrationConflictError):
            self.directory.decide_aprs_registration("W1ABC-7", "approve", link_user_id=target.user.user_id)
        retained = self.directory.get_user_by_id(pending.user.user_id)
        assert retained is not None
        self.assertEqual({endpoint.network for endpoint in retained.endpoints}, {"APRS", "MESHCORE"})

    def test_migration_preserves_pending_request_if_endpoint_already_exists(self) -> None:
        entry = self.directory.create_local_user(
            display_name="Existing", endpoint_network="APRS", endpoint_address="W1ABC-7",
        )
        now = datetime.now(timezone.utc).isoformat()
        with closing(sqlite3.connect(self.directory_path)) as connection, connection:
            connection.execute(
                "INSERT INTO registration_requests (network, address, status, requested_at, updated_at, notice_state) "
                "VALUES ('APRS', 'W1ABC-7', 'pending', ?, ?, 'submitted')", (now, now),
            )
        self.assertEqual(self.directory.migrate_pending_aprs_registrations(), ["W1ABC-7"])
        self.assertEqual(self.directory.find_user_by_endpoint(network="APRS", native_address="W1ABC-7").user.user_id,
                         entry.user.user_id)
        row, = self.directory.list_aprs_registrations()
        self.assertEqual((row["status"], row["user_id"], row["notice_state"]), ("pending", None, "submitted"))

    def test_new_request_recreates_a_manually_deleted_pending_user(self) -> None:
        self.accept()
        row, = self.directory.list_aprs_registrations()
        self.directory.delete_directory_user(str(row["user_id"]))
        self.accept(event_id="new", message_id="2")
        replacement = self.directory.find_user_by_endpoint(network="APRS", native_address="W1ABC-7")
        assert replacement is not None
        self.assertNotEqual(replacement.user.user_id, row["user_id"])
        self.assertEqual(replacement.user.status, "pending")

    def test_new_request_while_pending_gets_still_pending_but_retry_does_not(self) -> None:
        self.accept()
        self.assertEqual(self.directory.claim_aprs_registration_notice(), ("W1ABC-7", "pending"))
        self.directory.finish_aprs_registration_notice("W1ABC-7", "submitted")
        self.accept(event_id="retry", message_id="1")
        self.assertIsNone(self.directory.claim_aprs_registration_notice())
        self.accept(event_id="new", message_id="2")
        api = APRSGatewayAPIClient("http://127.0.0.1:18099")
        with patch.object(api, "send_message", return_value={"outbound_id": "notice"}) as send:
            self.registration.send_next_notice(APRSOutboundAdapter(api), {"connected": True, "message_tx_enabled": True})
        send.assert_called_once_with(addressee="W1ABC-7", text="Registration still pending approval.")
        self.accept(event_id="new", message_id="2")
        self.assertIsNone(self.directory.claim_aprs_registration_notice())

    def test_approved_registration_with_duplicate_exact_endpoint_does_not_update_presence(self) -> None:
        self.accept()
        self.directory.decide_aprs_registration("W1ABC-7", "approve")
        self.assertEqual(self.directory.claim_aprs_registration_notice(), ("W1ABC-7", "approved"))
        self.directory.finish_aprs_registration_notice("W1ABC-7", "submitted")
        approved, = self.directory.list_aprs_registrations()
        user_id = approved["user_id"]
        assert isinstance(user_id, str)
        self.directory.create_local_user(
            display_name="Duplicate", endpoint_network="APRS", endpoint_address="W1ABC-7",
        )
        with self.assertLogs("ehn_basestation.directory.aprs_registration", level="WARNING"):
            result = self.accept(event_id="new", message_id="2")
        error = result["registration_error"]
        assert isinstance(error, str)
        self.assertIn("exactly one Directory endpoint", error)
        self.assertIsNone(self.delivery.get_user_presence(user_id))
        self.assertIsNone(self.directory.claim_aprs_registration_notice())

    def test_existing_base_callsign_requires_explicit_exact_endpoint(self) -> None:
        existing = self.directory.create_local_user(
            display_name="Test Operator", endpoint_network="APRS", endpoint_address="W1ABC-12",
        )
        self.accept()
        with self.assertRaises(APRSRegistrationConflictError):
            self.directory.decide_aprs_registration("W1ABC-7", "approve", link_user_id=existing.user.user_id)
        self.directory.decide_aprs_registration("W1ABC-7", "approve")
        approved, = self.directory.list_aprs_registrations()
        self.assertNotEqual(approved["user_id"], existing.user.user_id)
        original = self.directory.find_user_by_endpoint(network="APRS", native_address="W1ABC-12")
        assert original is not None
        self.assertIn(existing.endpoints[0].endpoint_id, {endpoint.endpoint_id for endpoint in original.endpoints})

    def test_operator_can_merge_aprs_into_matching_user_without_aprs(self) -> None:
        existing = self.directory.create_local_user(
            display_name="W1ABC", endpoint_network="SMS", endpoint_address="+12025550123",
        )
        self.accept()
        pending = self.directory.find_user_by_endpoint(network="APRS", native_address="W1ABC-7")
        assert pending is not None
        self.directory.decide_aprs_registration("W1ABC-7", "approve", link_user_id=existing.user.user_id)
        approved, = self.directory.list_aprs_registrations()
        self.assertEqual(approved["user_id"], existing.user.user_id)
        self.assertIsNone(self.directory.get_user_by_id(pending.user.user_id))
        merged = self.directory.get_user_by_id(existing.user.user_id)
        assert merged is not None
        self.assertIn(existing.endpoints[0], merged.endpoints)
        self.assertEqual({endpoint.native_address for endpoint in merged.endpoints}, {"+12025550123", "W1ABC-7"})

    def test_notices_respect_tx_and_do_not_repeat_uncertain_send(self) -> None:
        self.accept()
        api = APRSGatewayAPIClient("http://127.0.0.1:18099")
        ready = {"connected": True, "message_tx_enabled": True}
        with patch.object(api, "send_message", side_effect=[
            APRSGatewayAPIError("rate limited", status_code=429),
            {"outbound_id": "pending"},
            APRSGatewayAPIError("timed out"),
        ]) as send, patch("ehn_basestation.directory.aprs_registration.time.monotonic") as clock:
            clock.return_value = 100
            self.registration.send_next_notice(APRSOutboundAdapter(api), {**ready, "message_tx_enabled": False})
            send.assert_not_called()
            self.registration.send_next_notice(APRSOutboundAdapter(api), ready)
            self.assertEqual(self.directory.list_aprs_registrations()[0]["notice_state"], "queued")
            clock.return_value = 130
            self.registration.send_next_notice(APRSOutboundAdapter(api), ready)
            send.assert_called_with(addressee="W1ABC-7", text="Registration pending approval.")
            self.directory.decide_aprs_registration("W1ABC-7", "approve")
            clock.return_value = 160
            self.registration.send_next_notice(APRSOutboundAdapter(api), ready)
            self.assertIn("Registered as W1ABC.", send.call_args.kwargs["text"])
            restarted = APRSRegistration(self.directory, self.delivery, station_id="test")
            restarted.send_next_notice(APRSOutboundAdapter(api), ready)
            self.assertEqual(send.call_count, 3)
            self.assertEqual(self.directory.list_aprs_registrations()[0]["notice_state"], "uncertain")

    def test_approval_and_repeat_reply_use_linked_directory_display_name(self) -> None:
        self.accept()
        pending = self.directory.find_user_by_endpoint(network="APRS", native_address="W1ABC-7")
        assert pending is not None
        with closing(sqlite3.connect(self.directory_path)) as connection, connection:
            connection.execute("UPDATE users SET display_name = 'N0ZZ-v2' WHERE user_id = ?", (pending.user.user_id,))
        self.directory.decide_aprs_registration("W1ABC-7", "approve")
        api = APRSGatewayAPIClient("http://127.0.0.1:18099")
        with patch.object(api, "send_message", return_value={"outbound_id": "notice"}) as send, \
                patch("ehn_basestation.directory.aprs_registration.time.monotonic") as clock:
            clock.return_value = 100
            self.registration.send_next_notice(APRSOutboundAdapter(api), {"connected": True, "message_tx_enabled": True})
            self.assertIn("Registered as N0ZZ-v2.", send.call_args.kwargs["text"])
            self.accept(event_id="new", message_id="2")
            clock.return_value = 130
            self.registration.send_next_notice(APRSOutboundAdapter(api), {"connected": True, "message_tx_enabled": True})
            self.assertEqual(send.call_args.kwargs["text"], "N0ZZ-v2 observed")

    def test_registration_reply_handles_directory_names_unrepresentable_in_aprs(self) -> None:
        entry = self.directory.create_local_user(
            display_name="A" * 40, endpoint_network="APRS", endpoint_address="W1ABC-7",
        )
        self.accept()
        api = APRSGatewayAPIClient("http://127.0.0.1:18099")
        with patch.object(api, "send_message", return_value={"outbound_id": "notice"}) as send, \
                patch("ehn_basestation.directory.aprs_registration.time.monotonic") as clock:
            clock.return_value = 100
            self.registration.send_next_notice(APRSOutboundAdapter(api), {"connected": True, "message_tx_enabled": True})
            text = send.call_args.kwargs["text"]
            validate_aprs_message_text(text)
            self.assertIn("A" * 40, text)
            for index, name in enumerate(("A" * 60, "Ren\u00e9", "bad{name"), start=2):
                with closing(sqlite3.connect(self.directory_path)) as connection, connection:
                    connection.execute("UPDATE users SET display_name = ? WHERE user_id = ?", (name, entry.user.user_id))
                self.accept(event_id=str(index), message_id=str(index))
                clock.return_value += 30
                with self.assertLogs("ehn_basestation.directory.aprs_registration", level="WARNING"):
                    self.registration.send_next_notice(APRSOutboundAdapter(api), {"connected": True, "message_tx_enabled": True})
                text = send.call_args.kwargs["text"]
                validate_aprs_message_text(text)
                self.assertEqual(text, "User observed (name unavailable over APRS)")

    def test_workbench_can_read_and_approve_pending_registration_locally(self) -> None:
        settings = BasestationSettings.from_env(
            env={
                "EHN_BASESTATION_INSTANCE_ROOT": str(self.directory_path.parent / "station"),
                "BASESTATION_APRS_RF_ENABLED": "1",
                "BASESTATION_APRS_RF_GATEWAY_URL": "http://127.0.0.1:18099",
                "BASESTATION_APRS_RF_REGISTRATION_ENABLED": "1",
            },
            project_root=self.directory_path.parent,
        )
        app = create_app(settings=settings)
        assert app.aprs_registration is not None and app.aprs_rf_gateway_api is not None
        app.directory_store.request_aprs_registration("W1ABC-7", received_at=datetime.now(timezone.utc))
        config = WorkbenchConfig(
            settings=settings, static_dir=self.directory_path.parent, app=app,
            process_registry=LocalProcessRegistry(settings, workbench_host="127.0.0.1", workbench_port=0),
            listen_host="127.0.0.1", listen_port=0, started_at_utc=datetime.now(timezone.utc).isoformat(),
        )
        with WorkbenchServer(("127.0.0.1", 0), WorkbenchHandler, config) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                base = f"http://127.0.0.1:{server.server_address[1]}/api/gateways/aprs-rf"
                decision_url = f"http://127.0.0.1:{server.server_address[1]}/api/directory/aprs-registration"
                body = b'{"address":"W1ABC-7","action":"approve"}'
                headers = {"Content-Type": "application/json"}
                generic_url = f"http://127.0.0.1:{server.server_address[1]}/api/directory/registration"
                foreign = Request(decision_url, body, {**headers, "Origin": "http://example.test"})
                with self.assertRaises(HTTPError) as forbidden:
                    urlopen(foreign, timeout=5)
                self.assertEqual(forbidden.exception.code, 403)
                forbidden.exception.close()
                with patch.object(app.aprs_rf_gateway_api, "get_details", return_value={"connected": True}), patch.object(
                    app.aprs_rf_gateway_api, "list_outbound_messages", return_value=[],
                ):
                    with urlopen(base, timeout=5) as response:
                        self.assertEqual(json.load(response)["registrations"][0]["status"], "pending")
                    disabled = Request(generic_url, b'{"network":"SMS","address":"W1ABC-7","action":"approve"}', headers)
                    with self.assertRaises(HTTPError) as forbidden_network:
                        urlopen(disabled, timeout=5)
                    self.assertEqual(forbidden_network.exception.code, 403)
                    forbidden_network.exception.close()
                    generic_body = b'{"network":"APRS","address":"W1ABC-7","action":"approve"}'
                    with urlopen(Request(generic_url, generic_body, headers), timeout=5) as response:
                        self.assertTrue(json.load(response)["ok"])
                    with urlopen(base, timeout=5) as response:
                        self.assertEqual(json.load(response)["registrations"][0]["status"], "approved")
            finally:
                server.shutdown()
                worker.join(timeout=5)

    def test_lan_registration_approval_requires_explicit_opt_in(self) -> None:
        for enabled in (False, True):
            with self.subTest(lan_approval_enabled=enabled):
                settings = BasestationSettings.from_env(
                    env={
                        "EHN_BASESTATION_INSTANCE_ROOT": str(self.directory_path.parent / f"lan-{enabled}"),
                        "BASESTATION_APRS_RF_ENABLED": "1",
                        "BASESTATION_APRS_RF_GATEWAY_URL": "http://127.0.0.1:18099",
                        "BASESTATION_APRS_RF_REGISTRATION_ENABLED": "1",
                        "BASESTATION_APRS_RF_REGISTRATION_LAN_APPROVAL_ENABLED": "1" if enabled else "0",
                    },
                    project_root=self.directory_path.parent,
                )
                self.assertEqual(
                    settings.with_meshcore_base_url("http://127.0.0.1:7463").aprs_rf_registration_lan_approval_enabled,
                    enabled,
                )
                app = create_app(settings=settings)
                app.directory_store.request_aprs_registration("W1ABC-7", received_at=datetime.now(timezone.utc))
                config = WorkbenchConfig(
                    settings=settings, static_dir=self.directory_path.parent, app=app,
                    process_registry=LocalProcessRegistry(settings, workbench_host="0.0.0.0", workbench_port=0),
                    listen_host="0.0.0.0", listen_port=0, started_at_utc=datetime.now(timezone.utc).isoformat(),
                )
                with WorkbenchServer(("127.0.0.1", 0), WorkbenchHandler, config) as server:
                    worker = Thread(target=server.serve_forever, daemon=True)
                    worker.start()
                    try:
                        base = f"http://127.0.0.1:{server.server_address[1]}"
                        url = f"{base}/api/directory/registration"
                        body = b'{"network":"APRS","address":"W1ABC-7","action":"approve"}'
                        headers = {"Content-Type": "application/json"}
                        with self.assertRaises(HTTPError) as foreign:
                            urlopen(Request(url, body, {**headers, "Origin": "http://example.test"}), timeout=5)
                        self.assertEqual(foreign.exception.code, 403)
                        foreign.exception.close()
                        if enabled:
                            with urlopen(Request(url, body, {**headers, "Origin": base}), timeout=5) as response:
                                self.assertTrue(json.load(response)["ok"])
                            self.assertEqual(app.directory_store.list_aprs_registrations()[0]["status"], "approved")
                        else:
                            with self.assertRaises(HTTPError) as forbidden:
                                urlopen(Request(url, body, headers), timeout=5)
                            self.assertEqual(forbidden.exception.code, 403)
                            forbidden.exception.close()
                            self.assertEqual(app.directory_store.list_aprs_registrations()[0]["status"], "pending")
                    finally:
                        server.shutdown()
                        worker.join(timeout=5)

    def test_registered_rf_adapter_handles_receipts_but_cannot_route_messages(self) -> None:
        settings = BasestationSettings.from_env(
            env={
                "EHN_BASESTATION_INSTANCE_ROOT": str(self.directory_path.parent / "adapter-station"),
                "BASESTATION_APRS_RF_ENABLED": "1",
                "BASESTATION_APRS_RF_GATEWAY_URL": "http://127.0.0.1:18099",
                "BASESTATION_APRS_RF_REGISTRATION_ENABLED": "1",
                "BASESTATION_MESHCORE_ENABLED": "0",
                "BASESTATION_SMS_ENABLED": "0",
            },
            project_root=self.directory_path.parent,
        )
        app = create_app(settings=settings)
        client = app.aprs_rf_gateway_api
        gateway = app.gateway_registry.get_gateway("aprs-rf-gateway")
        assert client is not None and gateway is not None
        self.assertIsNone(app.gateway_registry.find_provider_for_network("aprs"))
        message = {
            "gateway_id": "aprs-rf-gateway", "event_id": "one", "disposition": "ehn_directed",
            "sender_endpoint": "W1ABC-7", "addressee": "N0CALL-10", "message_text": "REGISTER",
            "message_id": "1", "received_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        status = {
            "api_version": 1, "gateway_id": "aprs-rf-gateway", "receiver_status": "connected",
            "connected": True, "position_beacon_enabled": False,
        }
        page = {
            "api_version": 1, "stream_id": "test-stream", "positions": [], "events": [],
            "directed_messages": [message], "activity_available": True, "next_cursor": "1", "has_more": False,
        }
        with patch.object(client, "_get_json", side_effect=[status, page]), \
                patch.object(client, "send_message", return_value={"outbound_id": "notice"}) as send:
            gateway.get_status()
            self.assertEqual(len(app.directory_store.list_aprs_registrations()), 1)
            self.assertEqual(gateway.list_inbound_events(), [])
            result = gateway.send_directed_private(DirectedPrivateDeliveryRequest(
                delivery_id="ordinary", destination={"native_address": "W1ABC-7"},
                payload={"text": "ordinary message"},
            ))
            self.assertFalse(result.accepted)
            self.assertIn("not enabled", result.detail or "")
            send.assert_not_called()
            routed = app.delivery_orchestrator.send_directed_private(
                network="aprs", request=DirectedPrivateDeliveryRequest(
                    delivery_id="routed", destination={"native_address": "W1ABC-7"},
                    payload={"text": "ordinary message"},
                ),
            )
            self.assertFalse(routed.accepted)
            send.assert_not_called()
            assert app.aprs_registration is not None
            app.aprs_registration.send_next_notice(
                gateway, {"connected": True, "message_tx_enabled": True},
            )
            send.assert_called_once_with(addressee="W1ABC-7", text="Registration pending approval.")


class APRSAcceptanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = DeliveryStore(Path(self.directory.name) / "delivery.db")
        self.store.initialize()
        self.now = datetime(2026, 11, 5, tzinfo=timezone.utc)
        self.message: dict[str, object] = {
            "gateway_id": "aprs-rf-gateway", "event_id": "1", "disposition": "ehn_directed",
            "sender_endpoint": "w1abc-0", "addressee": "N0ZZ-10", "message_text": "hello",
            "message_id": "12", "received_at_utc": self.now.isoformat(),
        }

    def accept(self, *, seconds: int = 0, **changes: object) -> dict[str, object]:
        return self.store.accept_aprs_message(
            {**self.message, **changes}, stream_id="stream-a",
            now=(self.now + timedelta(seconds=seconds)).isoformat(),
        )

    def test_numbered_duplicate_conflict_restart_and_reuse(self) -> None:
        original = self.accept()
        self.assertEqual(original["acceptance_status"], "accepted")
        self.assertEqual(self.accept(), original)
        duplicate = self.accept(event_id="2", seconds=60)
        self.assertEqual(duplicate["acceptance_status"], "duplicate")
        self.assertEqual(duplicate["inbound_id"], original["inbound_id"])
        conflict = self.accept(event_id="3", message_text="different", seconds=120)
        self.assertEqual(conflict["acceptance_status"], "conflict")
        self.assertFalse(conflict["durably_accepted"])
        history = self.store.list_aprs_inbound_messages(now=self.now.isoformat())
        self.assertEqual(history[0]["duplicate_count"], 1)
        self.assertEqual(history[0]["conflict_count"], 1)
        reloaded = DeliveryStore(self.store.database_path)
        reloaded.initialize()
        replay = reloaded.accept_aprs_message(
            self.message, stream_id="stream-b", now=(self.now + timedelta(hours=1)).isoformat(),
        )
        self.assertEqual(replay["acceptance_status"], "duplicate")
        self.assertEqual(replay["inbound_id"], original["inbound_id"])
        reused = self.accept(event_id="4", seconds=24 * 3600, message_text="different")
        self.assertEqual(reused["acceptance_status"], "accepted")
        self.assertNotEqual(reused["inbound_id"], original["inbound_id"])

    def test_unnumbered_window_and_distinct_keys(self) -> None:
        original = self.accept(message_id=None)
        self.assertEqual(self.accept(message_id=None, event_id="2", seconds=299)["acceptance_status"], "duplicate")
        later = self.accept(message_id=None, event_id="3", seconds=300)
        self.assertEqual(later["acceptance_status"], "accepted")
        self.assertNotEqual(original["inbound_id"], later["inbound_id"])
        for changes in (
            {"sender_endpoint": "W1ABC-9"}, {"addressee": "N0ZZ-9"},
            {"gateway_id": "another-gateway"},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.accept(event_id="new", **changes)["acceptance_status"], "accepted")

    def test_atomic_concurrent_retransmissions_and_retention(self) -> None:
        with ThreadPoolExecutor(max_workers=6) as executor:
            results = list(executor.map(lambda index: self.accept(event_id=str(index)), range(12)))
        self.assertEqual(sum(item["acceptance_status"] == "accepted" for item in results), 1)
        self.assertEqual(len({item["inbound_id"] for item in results}), 1)
        self.assertEqual(len(self.store.list_aprs_inbound_messages(now=self.now.isoformat())), 1)
        expiry = (self.now + timedelta(days=7)).isoformat()
        self.assertEqual(self.store.list_aprs_inbound_messages(now=expiry), [])
        with closing(sqlite3.connect(self.store.database_path)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM aprs_inbound_observations").fetchone()[0], 0)

    def test_invalid_observations_never_write(self) -> None:
        for changes in (
            {"disposition": "observed"}, {"message_text": ""}, {"message_id": ""},
            {"sender_endpoint": "INVALID-99"}, {"received_at_utc": "2026-11-05"},
            {"event_id": ""}, {"message_text": "hello\n"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.accept(**changes)
        self.assertEqual(self.store.list_aprs_inbound_messages(now=self.now.isoformat()), [])

    def test_client_commits_cursor_only_after_storage_and_recovers_restart(self) -> None:
        def accept(message: dict, stream: str) -> dict[str, object]:
            return self.store.accept_aprs_message(message, stream_id=stream, now=self.now.isoformat())

        client = APRSGatewayAPIClient("http://127.0.0.1:18099", accept_message=accept)
        status = {
            "api_version": 1, "gateway_id": "aprs-rf-gateway", "receiver_status": "connected",
            "connected": True, "position_beacon_enabled": False,
        }
        page = {
            "api_version": 1, "stream_id": "stream-a", "positions": [], "events": [self.message],
            "directed_messages": [self.message], "activity_available": True,
            "next_cursor": "1", "has_more": False,
        }
        with patch.object(client, "_get_json", side_effect=[status, page]), patch.object(
            self.store, "_connect", side_effect=sqlite3.OperationalError("fixture disk failure"),
        ), self.assertRaises(sqlite3.OperationalError):
            client.get_details()
        with patch.object(client, "_get_json", side_effect=[status, page]) as request:
            first = client.get_details()
            self.assertEqual(request.call_args_list[1].args[0], "api/v1/activity?limit=100&cursor=0")
            self.assertTrue(first["directed_messages"][0]["durably_accepted"])
        restarted_page = {**page, "stream_id": "stream-b"}
        with patch.object(client, "_get_json", side_effect=[status, restarted_page, restarted_page]) as request:
            second = client.get_details()
            self.assertEqual(request.call_args_list[2].args[0], "api/v1/activity?limit=100&cursor=0")
            self.assertEqual(second["directed_messages"][0]["acceptance_status"], "duplicate")
            self.assertEqual(len(second["directed_messages"]), 1)

    def test_automatic_ack_http_callback_only_after_durable_commit(self) -> None:
        config = ConfigStore(Path(self.directory.name) / "gateway.json")
        config.save({
            "callsign": "N0ZZ", "ssid": 10, "auto_ack_enabled": True,
            "frequency_mhz": 144.39, "radio_frequency_checked": True,
            "audio_output_device": "USB", "ptt_vox_path_checked": True,
        })
        gateway = APRSGatewayServer(("127.0.0.1", 0), config)
        thread = Thread(target=gateway.serve_forever, daemon=True)
        self.addCleanup(gateway.server_close)
        self.addCleanup(thread.join, 3)
        self.addCleanup(gateway.shutdown)
        thread.start()
        client = APRSGatewayAPIClient(
            f"http://127.0.0.1:{gateway.server_address[1]}",
            accept_message=lambda message, stream: self.store.accept_aprs_message(message, stream_id=stream),
        )

        def verify_write(_config, source: str, information: str) -> None:
            self.assertEqual((source, information), ("N0ZZ-10", ":N0ZZ-12  :ack12"))
            self.assertEqual([entry["message_id"] for entry in self.store.list_aprs_inbound_messages()], ["12"])

        for body in ("hello{12", "different{12", "no number", "ack12", "other{13"):
            addressee = "N0CALL   " if body == "other{13" else "N0ZZ-10  "
            gateway.receiver._record_frame(KissFrame(0, 0, encode_ax25_ui_frame(
                "N0ZZ-12", "APRS", [], f":{addressee}:{body}",
            )))
        with patch.object(gateway.direwolf, "get_status", return_value={
            "status": "running", "configuration_applied": True,
        }), patch.object(gateway.message_sender, "_write_frame", side_effect=verify_write) as write:
            with patch.object(self.store, "_connect", side_effect=sqlite3.OperationalError("disk failure")):
                with self.assertRaises(sqlite3.OperationalError):
                    client.get_details()
                write.assert_not_called()
            results = client.get_details()["directed_messages"]
            self.assertEqual([(row["acceptance_status"], row["ack_status"]) for row in results], [
                ("accepted", "sent_to_modem"), ("conflict", "not_sent"), ("accepted", "not_sent"),
            ])
            client.get_details()
            write.assert_called_once()

    def test_receiver_resets_cursor_beyond_current_sequence(self) -> None:
        receiver = APRSRFReceiver(server_port=8001)
        page = receiver.get_activity(limit=100, cursor=999)
        self.assertTrue(page["cursor_expired"])
        self.assertEqual(page["next_cursor"], "0")
        self.assertTrue(page["stream_id"])

    def test_background_ingestion_without_panel_and_basestation_restart(self) -> None:
        root = Path(self.directory.name)
        config = ConfigStore(root / "gateway.json")
        config.save({"callsign": "N0ZZ", "ssid": 10})
        gateway = APRSGatewayServer(("127.0.0.1", 0), config)
        thread = Thread(target=gateway.serve_forever, daemon=True)
        thread.start()
        env = {
            "EHN_BASESTATION_INSTANCE_ROOT": str(root / "station"),
            "BASESTATION_APRS_RF_ENABLED": "1",
            "BASESTATION_APRS_RF_GATEWAY_URL": f"http://127.0.0.1:{gateway.server_address[1]}",
            "BASESTATION_MESHCORE_ENABLED": "0", "BASESTATION_MESHTASTIC_ENABLED": "0",
            "BASESTATION_SMS_ENABLED": "0", "BASESTATION_MAINTENANCE_INTERVAL_SECONDS": "0",
        }
        settings = BasestationSettings.from_env(env=env, project_root=root)
        script = (
            "import json,sys; from pathlib import Path; "
            "from ehn_basestation.app.settings import BasestationSettings; "
            "from ehn_basestation.app.workbench_server import run_workbench_server; "
            "run_workbench_server(settings=BasestationSettings.from_env("
            "env=json.loads(sys.argv[1]),project_root=Path(sys.argv[2])),host='127.0.0.1',port=0)"
        )
        destination = bytes(ord(character) << 1 for character in "APRS  ") + b"\x60"
        source = bytes(ord(character) << 1 for character in "W1ABC ") + b"\x61"
        gateway.receiver._record_frame(KissFrame(
            0, 0, destination + source + b"\x03\xf0:N0ZZ-10  :background test{1",
        ))
        try:
            for restart in range(2):
                with (root / f"worker-{restart}.log").open("wb") as log:
                    process = subprocess.Popen(
                        [sys.executable, "-c", script, json.dumps(env), str(root)],
                        stdout=log, stderr=subprocess.STDOUT,
                    )
                    try:
                        deadline = time.monotonic() + 12
                        while time.monotonic() < deadline:
                            if process.poll() is not None:
                                self.fail(f"Fixture Workbench exited: {(root / f'worker-{restart}.log').read_text()}")
                            if settings.delivery_db_path.exists():
                                with closing(sqlite3.connect(settings.delivery_db_path)) as connection:
                                    tables = connection.execute(
                                        "SELECT name FROM sqlite_master WHERE name='aprs_inbound_messages'",
                                    ).fetchall()
                                    if tables:
                                        rows = connection.execute(
                                            "SELECT inbound_id, message_text FROM aprs_inbound_messages",
                                        ).fetchall()
                                        if rows:
                                            break
                            time.sleep(0.1)
                        else:
                            self.fail("Background ingestion did not durably accept the fixture message.")
                        time.sleep(2.5)
                        history = DeliveryStore(settings.delivery_db_path).list_aprs_inbound_messages()
                        self.assertEqual(len(history), 1)
                        self.assertEqual(history[0]["message_text"], "background test")
                        self.assertEqual(history[0]["duplicate_count"], 0)
                    finally:
                        process.terminate()
                        process.wait(timeout=10)
        finally:
            gateway.shutdown()
            gateway.server_close()
            thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
