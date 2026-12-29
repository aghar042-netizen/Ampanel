import os, sys, tempfile, time, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  COOKIE_SECURE="1", DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402


class SaleBotCodesTest(unittest.TestCase):
    def setUp(self):
        self.bot, self.sent = xp.SALEBOT, []
        self.bot.call = lambda token, method, **kw: (self.sent.append(kw.get("json")) or (200, {"ok": True}))
        self.bot.api = lambda m, p, b=None: (200, [] if m == "GET" else {})
        self.assertIsNone(self.bot.save({"token": "2:zzz", "admins": "42"}))
        self.assertIsNone(self.bot.save_plans([dict(gb=30, days=30, price=100000)]))
        self.bot.store("codes", {})
        self.bot.store("orders", [])
        self.bot.waiting.clear()

    def say(self, uid, **m):
        self.bot.handle({"message": dict(m, **{"from": {"id": uid}, "chat": {"type": "private"}})})
        return self.sent[-1]

    def test_admin_commands(self):
        self.assertIn("ثبت شد", self.say(42, text="/code Eid20 20 5 7")["text"])
        self.assertEqual(self.bot.code_rows()[0]["code"], "EID20")
        self.assertIn("EID20", self.say(42, text="/codes")["text"])
        self.assertIn("فرمت", self.say(42, text="/code")["text"])
        self.assertIn("۱ تا ۹۰", self.say(42, text="/code BIG 95")["text"])
        self.say(7, text="/code HACK 90")                        # customers cannot create codes
        self.assertEqual([r["code"] for r in self.bot.code_rows()], ["EID20"])
        self.assertIn("حذف", self.say(42, text="/delcode eid20")["text"])
        self.assertEqual(self.bot.code_rows(), [])

    def test_apply_once_per_customer_and_release_on_reject(self):
        self.bot.code_add("OFF20", 20, max_uses=1)
        self.bot.button("7", "np:0")
        self.assertIn("dc", [b["callback_data"] for row in self.sent[-1]["reply_markup"]["inline_keyboard"] for b in row])
        self.bot.button("7", "dc")
        self.say(7, text="off20")
        self.assertIn("80,000", self.sent[-1]["text"])
        self.say(7, photo=[{"file_id": "f"}])
        o = self.bot.load("orders", [])[0]
        self.assertEqual((o["amount"], o["code"]), (80000, "OFF20"))
        self.assertEqual(self.bot.code_rows()[0]["used"], 1)
        self.bot.button("8", "np:0")                              # limit of 1 use reached
        self.bot.button("8", "dc")
        self.say(8, text="OFF20")
        self.assertIn("ظرفیت", self.sent[-1]["text"])
        self.bot.button("42", "no:" + o["id"])                    # reject -> the use is given back
        self.assertEqual(self.bot.code_rows()[0]["used"], 0)

    def test_expired_and_unknown_code(self):
        self.bot.code_add("OLD", 10)
        codes = self.bot.load("codes", {})
        codes["OLD"]["exp"] = int(time.time()) - 5
        self.bot.store("codes", codes)
        self.bot.button("7", "np:0")
        self.assertNotIn("dc", [b["callback_data"] for row in self.sent[-1]["reply_markup"]["inline_keyboard"] for b in row])  # no live code -> no button
        self.bot.coding.add("7")
        self.say(7, text="OLD")
        self.assertIn("مهلت", self.sent[-1]["text"])
        self.bot.coding.add("7")
        self.say(7, text="NOPE")
        self.assertIn("معتبر نیست", self.sent[-1]["text"])

    def test_panel_codes_op(self):
        self.assertIsNone(self.bot.codes_op(dict(op="add", code="vip10", pct="۱۰", max="3", days="2")))
        r = self.bot.code_rows()[0]
        self.assertEqual((r["code"], r["pct"], r["max"]), ("VIP10", 10, 3))
        self.assertTrue(r["exp"] > time.time())
        self.assertIn("۹۰", self.bot.codes_op(dict(op="add", code="X1", pct=0)))
        self.assertIn("نیست", self.bot.codes_op(dict(op="del", code="NOPE")))
        self.assertIsNone(self.bot.codes_op(dict(op="del", code="VIP10")))
        self.assertEqual(self.bot.code_rows(), [])

    def test_panel_api_route(self):
        c = xp.app.test_client()
        self.assertEqual(c.post("/api/salebot", json={"codes": {"op": "add", "code": "A1", "pct": 5}}).status_code, 401)
        r = c.post("/api/login", json={"username": "owner", "password": "test-owner-password-123"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = c.post("/api/salebot", json={"codes": {"op": "add", "code": "A1", "pct": 5}})
        self.assertEqual([x["code"] for x in r.get_json()["codes"]], ["A1"])
        self.assertEqual(c.post("/api/salebot", json={"codes": {"op": "add", "code": "A1", "pct": 99}}).status_code, 400)
        r = c.post("/api/salebot", json={"codes": {"op": "del", "code": "A1"}})
        self.assertEqual(r.get_json()["codes"], [])


if __name__ == "__main__":
    unittest.main()
