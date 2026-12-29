import os, sys, tempfile, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  COOKIE_SECURE="1", DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402


class InProcessPrefixTest(unittest.TestCase):
    """With PANEL_URI_PATH set, the sales bot's in-process calls must still reach the API (was: bare 404)."""

    def setUp(self):
        self._old = os.environ.get("PANEL_URI_PATH")

    def tearDown(self):
        if self._old is None:
            os.environ.pop("PANEL_URI_PATH", None)
        else:
            os.environ["PANEL_URI_PATH"] = self._old

    def test_path_helper(self):
        os.environ["PANEL_URI_PATH"] = ""
        self.assertEqual(xp._inproc_path("/api/me"), "/api/me")
        os.environ["PANEL_URI_PATH"] = "/secret"
        self.assertEqual(xp._inproc_path("/api/me"), "/secret/api/me")

    def test_owner_bot_api_reaches_panel(self):
        os.environ["PANEL_URI_PATH"] = "/secret/"
        code, _ = xp._adminbot_api("GET", "/api/me")
        self.assertNotEqual(code, 404)
        self.assertEqual(code, 200)
