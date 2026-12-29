"""Regression tests: client-facing surfaces show the sold volume (no coefficient applied); real traffic is scaled by the coefficient."""
import os, sys, tempfile, unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "effective-quota.db")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp  # noqa: E402

GB = 1024 ** 3


class EffectiveQuotaConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.panel = {"id": 1, "name": "main"}
        self.rows = [{"email": "quota-client", "volume": 10.0, "coef": 1.5,
                      "expiry": 0, "uid": "", "sub_id": "", "admin_id": 0}]

    def test_subscription_shows_sold_volume_and_scaled_usage(self):
        remote = {"quota-client": {"up": int(.5 * GB), "down": int(4.94 * GB),
                                    "total": int((10 / 1.5) * GB), "enable": True}}
        with mock.patch.object(xp, "remote_clients", return_value=remote), \
             mock.patch.object(xp, "_sub_cfg", return_value={"title": "", "announce": ""}), \
             mock.patch.object(xp, "_sub_tokens", side_effect=lambda value, *args: value):
            info = xp._sub_info(self.panel, self.rows)
        self.assertAlmostEqual(info["volume"], 10.0, places=2)          # sold volume, not 10/1.5
        self.assertAlmostEqual(info["used"], 5.44 * 1.5, places=2)      # real usage scaled by the coefficient
        self.assertFalse(info["exhausted"])

    def test_subscription_volume_without_live_quota(self):
        remote = {"quota-client": {"up": int(1 * GB), "down": int(1 * GB),
                                    "total": 0, "enable": True}}
        with mock.patch.object(xp, "remote_clients", return_value=remote), \
             mock.patch.object(xp, "_sub_cfg", return_value={"title": "", "announce": ""}), \
             mock.patch.object(xp, "_sub_tokens", side_effect=lambda value, *args: value):
            info = xp._sub_info(self.panel, self.rows)
        self.assertAlmostEqual(info["volume"], 10.0, places=2)
        self.assertAlmostEqual(info["used"], 3.0, places=2)

    def test_effective_quota_helper_matches_creation_rule(self):
        self.assertEqual(xp._effective_quota_bytes(10, 1.5), int((10 / 1.5) * GB))


if __name__ == "__main__":
    unittest.main()
