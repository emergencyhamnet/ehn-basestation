from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from http import HTTPStatus
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
import json
from urllib.request import Request, urlopen

from ehn_basestation.app.bootstrap import create_app
from ehn_basestation.app.settings import BasestationSettings
from ehn_basestation.app.workbench_server import (
    LocalProcessRegistry, WorkbenchConfig, WorkbenchHandler, WorkbenchServer,
    build_directory_payload, save_aprs_settings_payload,
)
from ehn_basestation.directory.aprs_settings import APRSSettingsConflictError
from ehn_basestation.directory.directory_store import DirectoryStore


class APRSSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings = BasestationSettings.from_env(env={
            "EHN_BASESTATION_INSTANCE_ROOT": directory.name,
            "BASESTATION_STATION_NAME": "test",
        })
        self.store = DirectoryStore(self.settings.active_directory_db_path, origin_station_id="test")
        self.store.initialize()
        self.user = self.store.create_local_user(display_name="Sender", endpoint_network="APRS", endpoint_address="W1ABC")
        self.recipient = self.store.create_local_user(display_name="Recipient")
        self.payload = {
            "revision": 0,
            "messages": [{"input": "CHECK IN", "response": "Team checked in", "recipient1": self.recipient.user.user_id,
                          "recipient2": "", "recipient3": "", "cooldown": "0"}],
            "positions": [],
            "execution_enabled": False,
        }

    def save(self, payload=None):
        return self.store.save_aprs_settings(self.user.user.user_id, payload if payload is not None else self.payload)

    def test_persists_reloads_and_preserves_other_user_data(self) -> None:
        entry = self.save()
        self.assertEqual(entry.profile["aprs"]["revision"], 1)
        self.assertFalse(entry.profile["aprs"]["execution_enabled"])
        self.assertEqual(entry.endpoints, self.user.endpoints)
        reopened = DirectoryStore(self.settings.active_directory_db_path, origin_station_id="test")
        reopened.initialize()
        self.assertEqual(reopened.get_user_by_id(self.user.user.user_id).profile["aprs"], entry.profile["aprs"])
        generic = entry.as_dict()
        self.store.save_directory_user(generic)
        self.assertEqual(self.store.get_user_by_id(self.user.user.user_id).profile["aprs"], entry.profile["aprs"])
        with closing(sqlite3.connect(self.settings.active_directory_db_path)) as connection:
            audit = connection.execute("SELECT details_json FROM audit_log WHERE action='save_aprs_settings'").fetchone()[0]
            self.assertNotIn("Team checked in", audit)
            self.assertIn('"revision": 1', audit)

    def test_rejects_stale_revision_without_overwriting(self) -> None:
        first = self.save()
        with self.assertRaises(APRSSettingsConflictError):
            self.save()
        self.assertEqual(self.store.get_user_by_id(self.user.user.user_id).profile["aprs"], first.profile["aprs"])

    def test_concurrent_saves_do_not_lose_updates(self) -> None:
        def save_once(_):
            try:
                self.save()
                return "saved"
            except APRSSettingsConflictError:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertCountEqual(list(executor.map(save_once, range(2))), ["saved", "conflict"])

    def test_directory_import_does_not_depend_on_core_import_order(self) -> None:
        result = subprocess.run(
            [sys.executable, "-c", "from ehn_basestation.directory.directory_store import DirectoryStore"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_validates_recipients_triggers_text_and_execution_atomically(self) -> None:
        invalid_changes = [
            {"recipient1": ""}, {"recipient1": "missing"}, {"recipient2": self.recipient.user.user_id},
            {"input": ""}, {"input": "A" * 68}, {"input": "bad\ntext"}, {"response": ""},
            {"response": "X" * 1025}, {"response": "\x00bad"}, {"cooldown": "nan"},
            {"cooldown": -1}, {"cooldown": True}, {"recipient4": "someone"},
        ]
        for changes in invalid_changes:
            payload = deepcopy(self.payload)
            payload["messages"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.save(payload)
        for changes in ({"execution_enabled": True}, {"revision": True}, {"messages": {}}, {"unknown": True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.save({**self.payload, **changes})
        duplicate = deepcopy(self.payload)
        duplicate["messages"].append({**duplicate["messages"][0], "input": " check in "})
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.save(duplicate)
        self.assertEqual(self.store.get_user_by_id(self.user.user.user_id).profile["aprs"]["revision"], 0)

    def test_three_recipients_and_multiple_rules(self) -> None:
        second = self.store.create_local_user(display_name="Second")
        third = self.store.create_local_user(display_name="Third")
        self.payload["messages"][0].update(recipient2=second.user.user_id, recipient3=third.user.user_id)
        self.payload["messages"].append({**self.payload["messages"][0], "input": "ARRIVED"})
        self.assertEqual(len(self.save().profile["aprs"]["messages"]), 2)

    def test_position_conditions_and_coordinate_zero(self) -> None:
        common = {"response": "Position notification", "recipient1": self.recipient.user.user_id, "cooldown": 0}
        cases = [
            {"type": "geofence", "latitude": 0, "longitude": 0, "transition": "both", "entry_radius": 100, "exit_radius": 150, "duration": 5},
            {"type": "proximity", "latitude": 0, "longitude": 0, "transition": "entry", "entry_radius": 100, "exit_radius": 150},
            {"type": "movement", "distance": 100, "baseline": "explicit", "baseline_latitude": 0, "baseline_longitude": 0},
            {"type": "stationary", "distance": 10, "duration": 60, "observations": 2},
            {"type": "starts_moving", "distance": 10, "observations": 2},
            {"type": "not_observed", "timeout": 300},
        ]
        self.payload["positions"] = [{**common, **case} for case in cases]
        entry = self.save()
        self.assertEqual(len(entry.profile["aprs"]["positions"]), 6)
        self.assertEqual(entry.profile["aprs"]["positions"][0]["latitude"], 0)
        for changes in ({"latitude": 91}, {"longitude": float("inf")}, {"exit_radius": 90}, {"duration": -1}, {"transition": "invalid"}):
            payload = deepcopy(self.payload)
            payload["revision"] = 1
            payload["positions"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.save(payload)
        payload = deepcopy(self.payload)
        payload["revision"] = 1
        payload["positions"][0]["duration"] = ""
        self.assertEqual(self.save(payload).profile["aprs"]["positions"][0]["duration"], 0)

    def test_delete_reset_and_endpoint_requirement(self) -> None:
        with self.assertRaises(ValueError):
            self.store.save_aprs_settings(self.recipient.user.user_id, self.payload)
        self.save()
        self.store.delete_directory_user(self.user.user.user_id)
        with closing(sqlite3.connect(self.settings.active_directory_db_path)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM aprs_user_settings").fetchone()[0], 0)
        self.store.reset_directory_users()

    def test_api_statuses_and_directory_projection(self) -> None:
        request = {"user_id": self.user.user.user_id, "settings": self.payload}
        status, response = save_aprs_settings_payload(self.settings, request)
        self.assertEqual(status, HTTPStatus.OK)
        self.assertEqual(response["entry"]["profile"]["aprs"]["revision"], 1)
        self.assertEqual(save_aprs_settings_payload(self.settings, request)[0], HTTPStatus.CONFLICT)
        self.assertEqual(save_aprs_settings_payload(self.settings, {})[0], HTTPStatus.BAD_REQUEST)
        self.assertEqual(save_aprs_settings_payload(self.settings, {**request, "user_id": "missing"})[0], HTTPStatus.NOT_FOUND)
        users = build_directory_payload(self.settings)["users"]
        self.assertEqual(next(row for row in users if row["user"]["user_id"] == self.user.user.user_id)["profile"]["aprs"]["revision"], 1)

    def test_http_save_and_get_retain_rules_without_any_gateway(self) -> None:
        config = WorkbenchConfig(
            settings=self.settings, static_dir=self.settings.active_directory_db_path.parent,
            app=create_app(settings=self.settings),
            process_registry=LocalProcessRegistry(self.settings, workbench_host="127.0.0.1", workbench_port=0),
            listen_host="127.0.0.1", listen_port=0, started_at_utc="2026-11-10T00:00:00+00:00",
        )
        server = WorkbenchServer(("127.0.0.1", 0), WorkbenchHandler, config)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            request = Request(
                f"{base}/api/directory/aprs-settings", method="POST",
                data=json.dumps({"user_id": self.user.user.user_id, "settings": self.payload}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urlopen(request, timeout=5) as response:
                self.assertEqual(response.status, 200)
            with urlopen(f"{base}/api/directory", timeout=5) as response:
                rows = json.load(response)["users"]
            saved = next(row for row in rows if row["user"]["user_id"] == self.user.user.user_id)
            self.assertEqual(saved["profile"]["aprs"]["messages"][0]["input"], "CHECK IN")
            self.assertFalse(saved["profile"]["aprs"]["execution_enabled"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
