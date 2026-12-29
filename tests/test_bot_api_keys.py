"""amp_ API keys (Settings → API) must also authenticate the sales-bot endpoints (/api/bot/ping, /api/clients …)."""
import os, sys, sqlite3, tempfile, unittest, json, time

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402

OWNER = {"username": "owner", "password": "test-owner-password-123"}


def post(c, url, body=None, **kw):
    return c.post(url, data=json.dumps(body or {}), content_type="application/json", **kw)


class BotApiKeys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owner = xp.app.test_client()
        assert post(cls.owner, "/api/login", OWNER).status_code == 200

    def setUp(self):
        xp.FAILS.clear()
        with xp.db() as c:      # the app/DB is shared across modules: drop panels left by other tests
            c.execute("DELETE FROM panels")
        xp._reset_caches()

    def _make(self, perms, **extra):
        r = post(self.owner, "/api/api-keys", dict(name="bot-" + str(time.time_ns()), permissions=perms, **extra))
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["id"], r.get_json()["api_key"]

    def test_new_key_works_on_ping_with_both_headers(self):
        _, key = self._make(["clients_read"])
        c = xp.app.test_client()
        for hdr in ({"X-API-Key": key}, {"Authorization": "Bearer " + key}):
            r = c.get("/api/bot/ping", headers=hdr)
            self.assertEqual(r.status_code, 200, r.get_json())
            self.assertEqual(r.get_json()["auth"], "api_key")

    def test_missing_key_gives_actionable_401(self):
        r = xp.app.test_client().get("/api/bot/ping")
        self.assertEqual(r.status_code, 401)
        j = r.get_json()
        self.assertEqual(j["code"], "auth_required")
        self.assertIn("X-API-Key", j["hint"])
        self.assertIn("Bearer", r.headers.get("WWW-Authenticate", ""))

    def test_basic_auth_is_explained(self):
        r = xp.app.test_client().get("/api/bot/ping", headers={"Authorization": "Basic b3duZXI6cGFzcw=="})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json()["code"], "basic_auth_unsupported")

    def test_invalid_key(self):
        r = xp.app.test_client().get("/api/bot/ping", headers={"X-API-Key": "amp_" + "x" * 40})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json()["code"], "api_key_invalid")

    def test_revoked_key_is_rejected_with_reason(self):
        kid, key = self._make(["clients_read"])
        self.assertEqual(self.owner.delete(f"/api/api-keys/{kid}", data="{}", content_type="application/json").status_code, 200)
        r = xp.app.test_client().get("/api/bot/ping", headers={"X-API-Key": key})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json()["code"], "api_key_revoked")

    def test_permissions_are_enforced_on_legacy_endpoints(self):
        _, ro = self._make(["clients_read"])
        c = xp.app.test_client()
        r = c.post("/api/clients", data=json.dumps({"name": "u1"}), content_type="application/json",
                   headers={"X-API-Key": ro})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json()["code"], "permission_denied")
        # outside the bot scope entirely
        r = c.get("/api/admins", headers={"X-API-Key": ro})
        self.assertEqual(r.status_code, 403)

    def test_full_access_and_usage_logged(self):
        kid, key = self._make(["full_access"])
        c = xp.app.test_client()
        self.assertEqual(c.get("/api/panels/lite", headers={"X-API-Key": key}).status_code, 200)
        logs = self.owner.get(f"/api/api-keys/{kid}/logs").get_json()
        self.assertTrue(any(x["path"] == "/api/panels/lite" and x["status_code"] == 200 for x in logs))

    def test_xui_style_inbounds_list_probe(self):
        _, key = self._make(["inbound_read"])
        r = xp.app.test_client().get("/panel/api/inbounds/list", headers={"Authorization": "Bearer " + key})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertTrue(r.get_json()["success"])
        _, bad = self._make(["statistics"])
        r = xp.app.test_client().get("/panel/api/inbounds/list", headers={"Authorization": "Bearer " + bad})
        self.assertEqual(r.status_code, 403)

    def test_rate_limit(self):
        _, key = self._make(["full_access"], rate_limit=2)
        c = xp.app.test_client()
        codes = [c.get("/api/bot/ping", headers={"X-API-Key": key}).status_code for _ in range(4)]
        self.assertEqual(codes[:2], [200, 200])
        self.assertIn(429, codes[2:])


if __name__ == "__main__":
    unittest.main()
