from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ehn_basestation.gateways.meshtastic.inbox import MeshtasticInbox


class MeshtasticInboxTests(unittest.TestCase):
    def test_events_survive_reopen_until_acknowledged(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "inbox.sqlite3"
            inbox = MeshtasticInbox(path)
            first = inbox.add({"text": "first", "event_id": "old"})
            second = inbox.add({"text": "second"})
            reopened = MeshtasticInbox(path)
            pending = reopened.list_pending(limit=1)
            self.assertEqual(pending[0]["inbox_id"], first)
            self.assertEqual(pending[0]["event_id"], f"inbox-{first}")
            self.assertEqual(reopened.list_pending(limit=1), pending)
            reopened.acknowledge(first)
            reopened.acknowledge(first)
            self.assertEqual(reopened.list_pending()[0]["inbox_id"], second)
            self.assertEqual(reopened.get_status()["pending_count"], 1)

    def test_invalid_limit_is_rejected(self):
        with TemporaryDirectory() as root:
            inbox = MeshtasticInbox(Path(root) / "inbox.sqlite3")
            for limit in (0, 101):
                with self.assertRaises(ValueError):
                    inbox.list_pending(limit=limit)


if __name__ == "__main__":
    unittest.main()
