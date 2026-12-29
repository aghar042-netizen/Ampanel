import os, sys, tempfile, time, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  COOKIE_SECURE="1", DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402


class SaleBotTransferTest(unittest.TestCase):
    """Wallet transfer between customers: recipient, amount, confirmation, log and notifications."""

    def setUp(self):
        self.bot, self.sent = xp.SALEBOT, []
        self.bot.call = lambda token, method, **kw: (self.sent.append(kw.get("json")) or (200, {"ok": True}))
        self.assertIsNone(self.bot.save({"token": "2:zzz", "admins": "42"}))
        self.bot.store("customers", {"7": dict(n="Ali", t0=1, t1=1), "8": dict(n="Sara", t0=1, t1=1)})
        self.bot.store("wallet", {"7": 50000, "8": 0})
        self.bot.store("wallet_log", [])
        self.assertIsNone(self.bot.save_sales(dict(wallet=dict(enabled=True, min_topup=20000))))
        self.bot.xfer.clear(); self.bot.tkwait.clear(); self.bot.top.clear()

    def say(self, uid, text):
        self.bot.handle({"message": {"text": text, "from": {"id": uid}, "chat": {"type": "private"}}})

    def press(self, uid, data):
        self.bot.button(str(uid), data)

    def texts(self, chat):
        return [m["text"] for m in self.sent if m and str(m.get("chat_id")) == str(chat) and "text" in m]

    def test_full_transfer_moves_money_logs_and_notifies(self):
        self.press(7, "wx")
        self.say(7, "8")
        self.say(7, "20000")
        self.press(7, "xok")
        self.assertEqual((self.bot.bal("7"), self.bot.bal("8")), (30000, 20000))
        self.assertEqual(self.bot.load("wallet_log", [])[-1]["amount"], 20000)
        self.assertTrue(any("20,000" in t or "۲۰٬۰۰۰" in t or "20000" in t for t in self.texts(8)))

    def test_refusals(self):
        self.press(7, "wx")
        self.say(7, "abc")
        self.assertIn("فقط عدد", self.texts(7)[-1])
        self.say(7, "7")
        self.assertIn("خودتان", self.texts(7)[-1])
        self.say(7, "999")
        self.assertIn("پیدا نشد", self.texts(7)[-1])
        self.say(7, "8")
        self.say(7, "500")
        self.assertIn("حداقل", self.texts(7)[-1])
        self.say(7, "60000")
        self.assertIn("موجودی کافی نیست", self.texts(7)[-1])
        self.assertEqual((self.bot.bal("7"), self.bot.bal("8")), (50000, 0))

    def test_cancel_and_stale_confirm_do_nothing(self):
        self.press(7, "wx"); self.say(7, "8"); self.say(7, "5000")
        self.press(7, "xcancel")
        self.press(7, "xok")                                   # no transfer is pending any more
        self.assertEqual((self.bot.bal("7"), self.bot.bal("8")), (50000, 0))
        self.assertEqual(self.bot.load("wallet_log", []), [])

    def test_other_buttons_cancel_a_pending_transfer(self):
        self.press(7, "wx"); self.say(7, "8")
        self.press(7, "wal")                                   # leaves the transfer
        self.say(7, "5000")                                    # now a plain message, not an amount
        self.assertEqual(self.bot.bal("7"), 50000)
        self.assertNotIn("7", self.bot.xfer)

    def test_wallet_view_shows_own_id_and_transfer_button(self):
        self.press(7, "wal")
        msg = self.sent[-1]
        self.assertIn("آیدی عددی شما", msg["text"])
        cbs = [b["callback_data"] for row in msg["reply_markup"]["inline_keyboard"] for b in row]
        self.assertIn("wx", cbs)


if __name__ == "__main__":
    unittest.main()


class SaleBotExpiryTest(unittest.TestCase):
    """Old pending requests expire, the customer is told, and they stop blocking a new request."""

    def setUp(self):
        self.bot, self.sent = xp.SALEBOT, []
        self.bot.call = lambda token, method, **kw: (self.sent.append(kw.get("json")) or (200, {"ok": True}))
        self.assertIsNone(self.bot.save({"token": "2:zzz", "admins": "42"}))
        now = int(time.time())
        self.bot.store("orders", [dict(id="old", chat="7", email=None, status="pending", ts=now - 25 * 3600, amount=1, gb=1, days=1, price="1"),
                                  dict(id="new", chat="8", email=None, status="pending", ts=now - 60, amount=1, gb=1, days=1, price="1")])
        self.bot.store("topups", [dict(id="t-old", chat="7", amount=5000, status="pending", ts=now - 30 * 3600),
                                  dict(id="t-new", chat="8", amount=5000, status="pending", ts=now - 60)])

    def test_only_old_pending_requests_expire_and_customers_are_told(self):
        self.assertEqual(self.bot.expire_pending(), 2)
        orders = {o["id"]: o["status"] for o in self.bot.load("orders", [])}
        tops = {t["id"]: t["status"] for t in self.bot.load("topups", [])}
        self.assertEqual((orders["old"], orders["new"]), ("expired", "pending"))
        self.assertEqual((tops["t-old"], tops["t-new"]), ("expired", "pending"))
        told = [m for m in self.sent if m and str(m.get("chat_id")) == "7" and "منقضی شد" in m.get("text", "")]
        self.assertEqual(len(told), 2)
        self.assertEqual(self.bot.expire_pending(), 0)          # nothing left to expire

    def test_expired_request_cannot_be_decided_any_more(self):
        self.bot.expire_pending()
        ok, msg = self.bot.review("old", True, "test")
        self.assertFalse(ok)
