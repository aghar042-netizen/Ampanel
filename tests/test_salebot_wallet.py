import os, sys, tempfile, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  COOKIE_SECURE="1", DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402


class SaleBotWalletTest(unittest.TestCase):
    def setUp(self):
        self.bot, self.sent, self.calls = xp.SALEBOT, [], []
        self.bot.call = lambda token, method, **kw: (self.sent.append(kw.get("json")) or (200, {"ok": True}))
        self.api_ok = True

        def api(m, p, b=None):
            self.calls.append((m, p))
            if m == "POST" and p == "/api/clients":
                return (201, {}) if self.api_ok else (400, {"error": "boom"})
            return 200, ([] if m == "GET" else {})
        self.bot.api = api
        self.assertIsNone(self.bot.save({"token": "2:zzz", "admins": "42"}))
        self.assertIsNone(self.bot.save_plans([dict(gb=30, days=30, price=100000)]))
        self.bot.save_sales(dict(wallet=dict(enabled=True, min_topup=20000)))
        self.bot.store("service", dict(panel_id=1, rtype="inbound", ids=["1"]))
        for k in ("wallet", "orders", "topups", "codes"):
            self.bot.store(k, {} if k in ("wallet", "codes") else [])
        self.bot.waiting.clear(); self.bot.top.clear()

    def say(self, uid, **m):
        self.bot.handle({"message": dict(m, **{"from": {"id": uid}, "chat": {"type": "private"}})})
        return self.sent[-1]

    def test_settings_survive_save_and_default_off(self):
        self.assertEqual(self.bot.sales()["wallet"], dict(enabled=True, min_topup=20000, cashback_pct=0))
        self.bot.save_sales(dict(wallet=dict(enabled=False, min_topup="5")))
        self.assertEqual(self.bot.sales()["wallet"], dict(enabled=False, min_topup=1000, cashback_pct=0))   # min is clamped
        self.bot.button("7", "wal")                                                         # disabled -> plain menu
        self.assertIn("خوش آمدید", self.sent[-1]["text"])

    def test_topup_flow_and_single_approval(self):
        self.bot.button("7", "wt")
        self.assertIn("حداقل", self.say(7, text="500")["text"])          # below the minimum, keeps waiting
        self.assertIn("عکس رسید", self.say(7, text="۵۰,۰۰۰")["text"])
        self.say(7, photo=[{"file_id": "f"}])
        t = self.bot.load("topups", [])[0]
        self.assertEqual((t["amount"], t["status"]), (50000, "pending"))
        self.bot.button("7", "tok:" + t["id"])                             # a customer cannot approve
        self.assertEqual(self.bot.bal("7"), 0)
        self.bot.button("42", "tok:" + t["id"])
        self.bot.button("42", "tok:" + t["id"])                            # second tap does nothing
        self.assertEqual(self.bot.bal("7"), 50000)

    def test_pay_from_wallet_buys_once_and_refunds_on_failure(self):
        self.bot.wallet_add("7", 120000)
        self.bot.button("7", "np:0")
        self.assertEqual(self.sent[-1]["reply_markup"]["inline_keyboard"][-1][0]["callback_data"], "wp")
        self.api_ok = False
        self.bot.button("7", "wp")                                          # panel fails -> money comes back
        self.assertEqual(self.bot.bal("7"), 120000)
        self.assertEqual(self.bot.load("orders", [])[0]["status"], "rejected")
        self.api_ok = True
        self.bot.button("7", "np:0")
        self.bot.button("7", "wp")
        self.bot.button("7", "wp")                                          # nothing waiting any more
        self.assertEqual(self.bot.bal("7"), 20000)
        done = [o for o in self.bot.load("orders", []) if o["status"] == "approved"]
        self.assertEqual((len(done), done[0]["paid"]), (1, "wallet"))

    def test_not_enough_money_and_code_discount(self):
        self.bot.wallet_add("7", 85000)
        self.bot.button("7", "np:0")
        cbs = [b["callback_data"] for row in self.sent[-1]["reply_markup"]["inline_keyboard"] for b in row]
        self.assertNotIn("wp", cbs)                                         # 85k < 100k: no pay-from-wallet button
        self.bot.code_add("OFF20", 20)
        self.bot.button("7", "dc"); self.say(7, text="off20")               # 80k now fits the balance
        self.assertEqual(self.sent[-1]["reply_markup"]["inline_keyboard"][-1][0]["callback_data"], "wp")
        self.bot.button("7", "wp")
        self.assertEqual(self.bot.bal("7"), 5000)

    def test_admin_wallet_command(self):
        self.say(42, text="/wallet 7 +50000")                               # answer to the admin, then a note to the customer
        self.assertIn("50,000", self.sent[-2]["text"])
        self.assertEqual(self.bot.bal("7"), 50000)
        self.assertIn("کافی نیست", self.say(42, text="/wallet 7 -90000")["text"])
        self.say(8, text="/wallet 8 +99999")                                # customers cannot
        self.assertEqual(self.bot.bal("8"), 0)
        self.assertEqual(self.bot.state()["wallet_info"]["total"], 50000)

    def test_panel_can_approve_and_reject_topups(self):
        for amount in ("30000", "40000"):
            self.bot.top[amount] = int(amount)
        self.bot.top.clear()
        for chat, amount in (("7", 30000), ("8", 40000)):
            self.bot.top[chat] = amount
            self.bot.topup_receipt(chat, "file" + chat)
        rows = self.bot.state()["topups"]
        self.assertEqual({r["chat"] for r in rows}, {"7", "8"})
        self.assertTrue(all("file" not in r and r["receipt"] for r in rows))      # Telegram file id stays on the server
        self.assertEqual(self.bot.receipt_file_id(rows[0]["id"]), "file" + rows[0]["chat"])
        a, b = rows
        self.assertEqual(self.bot.decide_topup(a["id"], True, "panel:x")[0], True)
        self.assertEqual(self.bot.decide_topup(b["id"], False, "panel:x")[0], True)
        self.assertEqual(self.bot.decide_topup(a["id"], True, "panel:x")[0], False)  # second decision does nothing
        self.assertEqual((self.bot.bal(a["chat"]), self.bot.bal(b["chat"])), (a["amount"], 0))
        self.assertEqual({r["status"] for r in self.bot.state()["topups"]}, {"approved", "rejected"})

    def test_cashback_goes_to_wallet_once_and_not_when_rejected(self):
        self.bot.save_sales(dict(wallet=dict(enabled=True, min_topup=20000, cashback_pct=10)))
        self.assertEqual(self.bot.sales()["wallet"]["cashback_pct"], 10)
        self.bot.save_sales(dict(wallet=dict(enabled=True, cashback_pct=99)))
        self.assertEqual(self.bot.sales()["wallet"]["cashback_pct"], 50)        # clamped
        self.bot.save_sales(dict(wallet=dict(enabled=True, min_topup=20000, cashback_pct=10)))
        for oid, approve in (("o1", True), ("o2", False)):
            self.bot.store("orders", self.bot.load("orders", []) + [dict(
                id=oid, chat="7", email=None, status="pending", ts=1, file="", amount=100000, gb=30, days=30)])
            self.bot.review(oid, approve, "panel")
        self.assertEqual(self.bot.bal("7"), 10000)                               # only the approved order pays back
        o1 = next(o for o in self.bot.load("orders", []) if o["id"] == "o1")
        self.assertEqual(o1["cashback"], 10000)
        self.bot.cashback(o1)                                                    # calling again changes nothing
        self.assertEqual(self.bot.bal("7"), 10000)

    def test_panel_route_for_topups(self):
        self.bot.top["7"] = 30000
        self.bot.topup_receipt("7", "fileX")
        tid = self.bot.load("topups", [])[0]["id"]
        c = xp.app.test_client()
        self.assertEqual(c.post("/api/salebot/topups/%s/approve" % tid, json={}).status_code, 401)
        self.assertEqual(c.post("/api/login", json={"username": "owner", "password": "test-owner-password-123"}).status_code, 200)
        self.assertEqual(c.post("/api/salebot/topups/%s/nope" % tid, json={}).status_code, 400)
        r = c.post("/api/salebot/topups/%s/approve" % tid, json={})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["state"]["topups"][0]["status"], "approved")
        self.assertEqual(self.bot.bal("7"), 30000)
        self.assertEqual(c.post("/api/salebot/topups/%s/approve" % tid, json={}).status_code, 400)   # already decided


if __name__ == "__main__":
    unittest.main()
