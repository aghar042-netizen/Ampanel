import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core
from providers.panel_manager import PanelManager


class PanelManagerSecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "test.db")
        core.init_crypto("test-secret-key-for-unit-tests")
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("""CREATE TABLE managed_panels(
            id INTEGER PRIMARY KEY AUTOINCREMENT, provider_type TEXT, name TEXT, base_url TEXT,
            credentials_enc TEXT, settings_json TEXT, enabled INTEGER, health_status TEXT,
            last_checked_at INTEGER, last_success_at INTEGER, last_error TEXT,
            legacy_panel_id INTEGER, created_at INTEGER, updated_at INTEGER)""")
        conn.commit(); conn.close()

    def tearDown(self):
        self.tmp.cleanup()

    def _db(self, path=None):
        c = sqlite3.connect(path or self.path)
        c.row_factory = sqlite3.Row
        return c

    def test_credentials_and_settings_are_encrypted_and_not_public(self):
        manager = PanelManager()
        with patch("providers.panel_manager.db", self._db), patch("providers.panel_manager.netguard.check_url", return_value=None):
            panel_id = manager.create_panel(
                "pasarguard", "PG test", "https://pg.example.test",
                {"api_token": "secret-token"}, {"verify_tls": True})
            public = manager.list_panels()[0]
            self.assertNotIn("credentials_enc", public)
            self.assertNotIn("api_token", json.dumps(public))
            row, credentials, settings = manager.load_private_config(panel_id)
            self.assertEqual(credentials["api_token"], "secret-token")
            self.assertEqual(settings["verify_tls"], True)
            self.assertTrue(row["credentials_enc"].startswith("enc:"))
            self.assertTrue(row["settings_json"].startswith("enc:"))

    def test_rejects_duplicate_provider_url(self):
        manager = PanelManager()
        with patch("providers.panel_manager.db", self._db), patch("providers.panel_manager.netguard.check_url", return_value=None):
            manager.create_panel("pasarguard", "PG", "https://pg.example.test/",
                                 {"api_token": "one"})
            with self.assertRaises(ValueError):
                manager.create_panel("pasarguard", "PG duplicate", "https://pg.example.test",
                                     {"api_token": "two"})

    def test_rejects_url_with_embedded_credentials(self):
        with self.assertRaises(ValueError):
            PanelManager._normalize_url("https://user:pass@pg.example.test")


if __name__ == "__main__":
    unittest.main()
