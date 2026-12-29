import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from multi_subscription import MultiSubscriptionService, MultiSubscriptionError


class MultiSubscriptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "multi.db")
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        c.executescript("""
        CREATE TABLE managed_panels(id INTEGER PRIMARY KEY,provider_type TEXT,name TEXT,base_url TEXT,
          enabled INTEGER,health_status TEXT);
        CREATE TABLE multi_subscriptions(id INTEGER PRIMARY KEY AUTOINCREMENT,client_email TEXT UNIQUE,
          admin_id INTEGER,quota_bytes INTEGER,expiry_at INTEGER,token_hash TEXT UNIQUE,status TEXT,
          created_at INTEGER,updated_at INTEGER,last_usage_sync_at INTEGER DEFAULT 0);
        CREATE TABLE multi_subscription_panels(id INTEGER PRIMARY KEY AUTOINCREMENT,subscription_id INTEGER,
          managed_panel_id INTEGER,provider_type TEXT,resource_selection_json TEXT,remote_user_id TEXT DEFAULT '',
          remote_username TEXT DEFAULT '',status TEXT,error_code TEXT DEFAULT '',error_message TEXT DEFAULT '',
          upload_bytes INTEGER DEFAULT 0,download_bytes INTEGER DEFAULT 0,sampled_at INTEGER DEFAULT 0,
          created_at INTEGER,updated_at INTEGER,UNIQUE(subscription_id,managed_panel_id));
        CREATE TABLE multi_subscription_usage_events(id INTEGER PRIMARY KEY AUTOINCREMENT,panel_link_id INTEGER,
          event_key TEXT,sampled_at INTEGER,upload_delta_bytes INTEGER,download_delta_bytes INTEGER,created_at INTEGER,
          UNIQUE(panel_link_id,event_key));
        INSERT INTO managed_panels VALUES(1,'xui','XUI','https://xui.test',1,'healthy');
        INSERT INTO managed_panels VALUES(2,'pasarguard','PG','https://pg.test',1,'healthy');
        """)
        c.commit(); c.close()
        self.service = MultiSubscriptionService()

    def tearDown(self):
        self.tmp.cleanup()

    def _db(self):
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def _create(self):
        targets = [
            {"managed_panel_id": 1, "provider_type": "xui", "resources": [{"id": "10", "type": "inbound", "name": "VLESS"}]},
            {"managed_panel_id": 2, "provider_type": "pasarguard", "resources": [{"id": "g1", "type": "group", "name": "Group 1"}]},
        ]
        with patch("multi_subscription.db", self._db):
            return self.service.create_record(email="alice", admin_id=0, quota_bytes=1000,
                expiry_at=2000000000, token_hash="hash-1", targets=targets)

    def test_create_one_logical_subscription_for_multiple_providers(self):
        with patch("multi_subscription.db", self._db):
            sid = self._create()
            self.assertEqual(len(self.service.panel_attempts(sid)), 2)

    def test_rejects_group_for_xui(self):
        with patch("multi_subscription.db", self._db):
            with self.assertRaises(MultiSubscriptionError):
                self.service.create_record(email="bad", admin_id=0, quota_bytes=100, expiry_at=0,
                    token_hash="bad-hash", targets=[{"managed_panel_id":1,"provider_type":"xui",
                    "resources":[{"id":"g","type":"group"}]}])

    def test_retry_claim_never_reclaims_active_link(self):
        with patch("multi_subscription.db", self._db):
            sid = self._create()
            link_id = self.service.panel_attempts(sid)[0]["id"]
            self.assertTrue(self.service.claim_panel(link_id))
            self.service.mark_panel_active(link_id, "remote-1", "alice")
            self.assertFalse(self.service.claim_panel(link_id))

    def test_usage_event_is_idempotent_and_aggregated(self):
        with patch("multi_subscription.db", self._db):
            sid = self._create()
            links = self.service.panel_attempts(sid)
            self.service.claim_panel(links[0]["id"])
            self.service.mark_panel_active(links[0]["id"], "remote-1", "alice")
            self.service.claim_panel(links[1]["id"])
            self.service.mark_panel_active(links[1]["id"], "remote-2", "alice")
            self.assertTrue(self.service.record_usage_delta(links[0]["id"], event_key="e1",
                upload_delta=100, download_delta=200, sampled_at=10))
            self.assertFalse(self.service.record_usage_delta(links[0]["id"], event_key="e1",
                upload_delta=100, download_delta=200, sampled_at=10))
            self.service.record_usage_delta(links[1]["id"], event_key="e2",
                upload_delta=100, download_delta=100, sampled_at=11)
            result = self.service.summary(sid)
            self.assertEqual(result["used_bytes"], 500)
            self.assertEqual(result["remaining_bytes"], 500)

    def test_only_healthy_enabled_panels_can_be_selected(self):
        with patch("multi_subscription.db", self._db):
            c = self._db()
            c.execute("UPDATE managed_panels SET health_status='offline' WHERE id=2"); c.commit(); c.close()
            with self.assertRaises(MultiSubscriptionError):
                self._create()


if __name__ == "__main__":
    unittest.main()
