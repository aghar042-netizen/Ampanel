import json, os, sys, tempfile, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  COOKIE_SECURE="1", DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402


class AdminBotTest(unittest.TestCase):
    def setUp(self):
        self.bot, self.sent = xp.ADMINBOT, []
        self.real = self.bot.call
        self.bot.call = lambda token, method, **kw: (self.sent.append((method, kw.get("json"))) or (200, {"ok": True}))

    def tearDown(self):
        self.bot.put({"adminbot_enabled": "0"})
        self.bot.call = self.real

    def msg(self, uid, text):
        self.bot.handle({"message": {"text": text, "from": {"id": uid}, "chat": {"id": uid, "type": "private"}}})
        return self.sent[-1][1]["text"]

    def test_off_by_default_and_owner_api_works_in_process(self):
        self.assertFalse(self.bot.enabled())
        code, j = xp._adminbot_api("GET", "/api/adminbot")
        self.assertEqual((code, j["enabled"]), (200, False))
        code, j = xp._adminbot_api("GET", "/api/clients")
        self.assertEqual((code, type(j)), (200, list))
        self.assertEqual(xp.app.test_client().get("/api/adminbot").status_code, 401)

    def test_settings_and_access(self):
        self.assertIsNotNone(self.bot.save({"enabled": True}))
        self.assertIsNone(self.bot.save({"token": "1:abc", "admins": "42"}))
        self.assertNotIn("abc", xp._setting_get("adminbot_token"))
        self.assertIn("دسترسی ندارید", self.msg(7, "/start"))
        self.assertIn("مدیریت", self.msg(42, "/start"))
        self.assertIn("موردی پیدا نشد", self.msg(42, "nobody"))
        self.bot.put({"adminbot_enabled": "1"})
        self.bot.button("42", "stop")
        self.assertFalse(self.bot.enabled())

    def test_renew_needs_confirmation_and_runs_once(self):
        self.bot.put({"adminbot_admins": "42", "adminbot_token": xp.enc("1:abc")})
        calls, real = [], self.bot.api
        row = dict(seq=5, email="a@x", volume=20, used=1, expiry=0, enable=True)
        self.bot.api = lambda m, p, b=None: (calls.append((m, p, b)) or (200, [row] if m == "GET" else {}))
        try:
            self.bot.button("42", "a:gb:5")
            self.assertFalse([c for c in calls if c[0] == "PUT"])
            ok = self.sent[-1][1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
            self.bot.button("42", ok)
            self.bot.button("42", ok)
            self.assertEqual([c for c in calls if c[0] == "PUT"], [("PUT", "/api/clients/a%40x", {"volume": 30.0})])
        finally:
            self.bot.api = real


if __name__ == "__main__":
    unittest.main()


class SaleBotTest(unittest.TestCase):
    def test_link_renew_approve_once_and_isolation(self):
        bot, sent, puts = xp.SALEBOT, [], []
        row = dict(seq=5, email="a@x", sub="https://s/sub/abcdef123456", volume=20, used=1, expiry=0, enable=True)
        bot.call = lambda token, method, **kw: (sent.append(kw.get("json")) or (200, {"ok": True}))
        bot.api = lambda m, p, b=None: (m == "PUT" and puts.append(b), (200, [row] if m == "GET" else {}))[1]
        self.assertIsNone(bot.save({"token": "2:zzz", "admins": "42"}))
        self.assertIsNone(bot.save_plans([dict(gb=30, days=30, price=100)]))   # save() no longer takes the old 'plans' text
        self.assertFalse(bot.enabled())
        say = lambda uid, **m: bot.handle({"message": dict(m, **{"from": {"id": uid}, "chat": {"type": "private"}})})
        say(7, text="https://s/sub/abcdef123456")
        bot.button("8", "v:5")
        self.assertIn("پیدا نشد", sent[-1]["text"])
        bot.button("7", "plan:5:0")
        say(7, photo=[{"file_id": "f"}])
        oid = bot.load("orders", [])[0]["id"]
        bot.button("7", "ok:" + oid)                 # a customer cannot approve
        self.assertEqual(puts, [])
        bot.button("42", "ok:" + oid)
        bot.button("42", "ok:" + oid)
        self.assertEqual(puts, [{"enable": True, "volume": 50.0}])
        bot.alerts()
