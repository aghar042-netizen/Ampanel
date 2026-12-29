"""Per-panel connection state and PasarGuard online detection."""
import time
import unittest
from datetime import datetime, timedelta, timezone

from tests.test_panel_sync import xp as app


class ClientPanelLinks(unittest.TestCase):
    def test_pasarguard_online_at(self):
        now = time.time()
        iso = lambda s: (datetime.now(timezone.utc) - timedelta(seconds=s)).isoformat()
        self.assertTrue(app._pg_is_recent(iso(10), now))
        self.assertTrue(app._pg_is_recent(iso(10).replace("+00:00", "Z"), now))
        self.assertTrue(app._pg_is_recent(iso(10).replace("+00:00", ""), now))
        self.assertFalse(app._pg_is_recent(iso(3600), now))
        self.assertFalse(app._pg_is_recent("", now))

    def test_link_state(self):
        good = dict(status="connected", last_sync=1, dirty=False, stale=False)
        users = {"a": {}}
        self.assertEqual(app._link_state(good, users, "a", "synced"), "ok")
        self.assertEqual(app._link_state(good, {}, "a", "synced"), "missing")
        self.assertEqual(app._link_state(good, {}, "a", "pending"), "pending")
        self.assertEqual(app._link_state(good, users, "a", "error"), "error")
        self.assertEqual(app._link_state(dict(good, status="error"), users, "a", "synced"), "unreachable")
        self.assertEqual(app._link_state(dict(good, dirty=True), {}, "a", "synced"), "ok")
        self.assertEqual(app._link_state(None, None, "a", None), "ok")


if __name__ == "__main__":
    unittest.main()
