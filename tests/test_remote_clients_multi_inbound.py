"""Regression test: legacy 3x-ui traffic counters must be summed across inbounds."""
import os, sys, tempfile, unittest
from unittest.mock import patch

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "multi-inbound.db")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp  # noqa: E402

GB = 1024 ** 3


class MultiInboundCounterTests(unittest.TestCase):
    def test_legacy_client_stats_are_summed_across_all_inbounds(self):
        inbound_rows = [
            {"id": 9, "settings": {"clients": [{"email": "multi-user", "id": "uuid"}]},
             "clientStats": [{"email": "multi-user", "up": GB, "down": 2 * GB}]},
            {"id": 14, "settings": {"clients": [{"email": "multi-user", "id": "uuid"}]},
             "clientStats": [{"email": "multi-user", "up": 3 * GB, "down": 4 * GB}]},
            {"id": 45, "settings": {"clients": [{"email": "multi-user", "id": "uuid"}]},
             "clientStats": [{"email": "multi-user", "up": 5 * GB, "down": 6 * GB}]},
        ]
        panel = {"id": 77, "name": "legacy-test"}
        with patch.object(xp, "inbounds", return_value=inbound_rows) as _inb, patch.object(xp, "modern", return_value=False) as _modern:
            result = xp.remote_clients(panel, fresh=True)
        self.assertEqual(result["multi-user"]["up"], 9 * GB)
        self.assertEqual(result["multi-user"]["down"], 12 * GB)
        self.assertEqual(set(result["multi-user"]["ibs"]), {9, 14, 45})

    def test_modern_client_list_counters_override_inbound_sum_even_when_zero(self):
        inbound_rows = [
            {"id": 9, "settings": {"clients": [{"email": "multi-user"}]},
             "clientStats": [{"email": "multi-user", "up": GB, "down": GB}]},
            {"id": 14, "settings": {"clients": [{"email": "multi-user"}]},
             "clientStats": [{"email": "multi-user", "up": GB, "down": GB}]},
        ]
        panel = {"id": 78, "name": "modern-test"}
        with patch.object(xp, "inbounds", return_value=inbound_rows) as _inb, patch.object(xp, "modern", return_value=True) as _modern, patch.object(xp, "clist", return_value=[{"email": "multi-user", "up": 0, "down": 0,
                                                       "inbounds": [9, 14]}]):
            result = xp.remote_clients(panel, fresh=True)
        self.assertEqual(result["multi-user"]["up"], 0)
        self.assertEqual(result["multi-user"]["down"], 0)


if __name__ == "__main__":
    unittest.main()
