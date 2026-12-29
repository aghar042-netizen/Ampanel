import os, sys, tempfile, time, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  COOKIE_SECURE="1", DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402


class _SaleBotFixture(unittest.TestCase):
    """Roadmap step 2: customers open a support ticket from the bot, admins reply with /reply and close with /closeticket."""

    def setUp(self):
        self.bot, self.sent = xp.SALEBOT, []
        self.bot.call = lambda token, method, **kw: (self.sent.append(kw.get("json")) or (200, {"ok": True}))
        self.assertIsNone(self.bot.save({"token": "2:zzz", "admins": "42"}))
        self.assertIsNone(self.bot.save_plans([dict(gb=30, days=30, price=100000)]))
        self.bot.store("tickets", [])
        self.bot.store("customers", {})
        self.bot.tkwait.clear(); self.bot.top.clear(); self.bot.coding.clear()
        self.bot.waiting.clear(); self.bot.xfer.clear(); self.bot.tkreply.clear()

    def say(self, uid, text, name="Ali"):
        self.bot.handle({"message": {"text": text, "from": {"id": uid, "first_name": name, "username": "ali"},
                                     "chat": {"type": "private"}}})

    def press(self, uid, data):
        self.bot.handle({"callback_query": {"id": "1", "data": data, "from": {"id": uid, "first_name": "Ali"},
                                            "message": {"chat": {"type": "private"}, "from": {"id": uid}}}})

    def texts_to(self, chat):
        return [m["text"] for m in self.sent if str(m.get("chat_id")) == str(chat) and "text" in m]

class SaleBotSupportTest(_SaleBotFixture):
    def test_help_offers_ticket_button(self):
        self.press(7, "help")
        last = self.sent[-1]
        self.assertIn("ارسال پیام به پشتیبانی", last["text"])
        self.assertEqual(last["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "tk_new")

    def test_customer_message_creates_ticket_and_notifies_admin(self):
        self.press(7, "tk_new")
        self.assertIn("پیام خود را بنویسید", self.sent[-1]["text"])
        self.say(7, "سرویسم وصل نمی‌شود")
        t = self.bot.load("tickets", [])[0]
        self.assertEqual((t["id"], t["chat"], t["status"], t["name"]), (1, "7", "open", "Ali"))
        self.assertEqual(t["msgs"][0]["f"], "c")
        to_admin = [m for m in self.sent if m and str(m.get("chat_id")) == "42" and "text" in m]
        self.assertTrue(any("سرویسم وصل نمی‌شود" in m["text"] for m in to_admin))
        buttons = [b["callback_data"] for m in to_admin for row in m["reply_markup"]["inline_keyboard"] for b in row]
        self.assertIn("tkr:1", buttons)                                 # reply button
        self.assertIn("tkc:1", buttons)                                 # close button
        self.assertNotIn(7, self.bot.tkwait)

    def test_follow_up_appends_to_open_ticket(self):
        self.press(7, "tk_new"); self.say(7, "اول")
        self.press(7, "tk_new"); self.say(7, "دوم")          # the "پیام دیگر" button keeps the same ticket open
        self.assertEqual(len(self.bot.load("tickets", [])), 1)
        self.assertEqual(len(self.bot.load("tickets", [])[0]["msgs"]), 2)

    def test_reply_by_button_then_text(self):
        self.press(7, "tk_new"); self.say(7, "کمک می‌خواهم")
        self.press(42, "tkr:1")
        self.assertIn("پاسخ خود را برای تیکت #1", self.sent[-1]["text"])
        self.say(42, "این لینک را دوباره بگیرید")
        self.assertIn("این لینک را دوباره بگیرید", self.texts_to(7)[-1])
        self.assertNotIn(42, self.bot.tkreply)
        self.assertEqual(self.bot.load("tickets", [])[0]["msgs"][-1]["f"], "a")

    def test_close_by_button_and_tickets_list(self):
        self.press(7, "tk_new"); self.say(7, "مشکل")
        self.say(42, "/tickets")
        self.assertIn("تیکت‌های باز (1)", self.sent[-1]["text"])
        self.press(42, "tkc:1")
        self.assertEqual(self.bot.load("tickets", [])[0]["status"], "closed")
        self.say(42, "/tickets")
        self.assertIn("تیکت باز ندارید", self.sent[-1]["text"])

    def test_button_reply_cancel_and_non_admin_cannot_press(self):
        self.press(7, "tk_new"); self.say(7, "مشکل")
        self.press(7, "tkr:1")                                           # not an admin: ignored
        self.assertNotIn(7, self.bot.tkreply)
        self.press(42, "tkr:1"); self.press(42, "tkx:0")
        self.say(42, "این نباید برود")
        self.assertFalse(any("این نباید برود" in t for t in self.texts_to(7)))

    def test_admin_reply_reaches_customer_and_is_stored(self):
        self.press(7, "tk_new"); self.say(7, "کمک می‌خواهم")
        self.say(42, "/reply 1 لینک را دوباره بگیرید")
        self.assertIn("لینک را دوباره بگیرید", self.texts_to(7)[-1])
        t = self.bot.load("tickets", [])[0]
        self.assertEqual(t["msgs"][-1]["f"], "a")

    def test_only_admins_can_reply_or_close(self):
        self.press(7, "tk_new"); self.say(7, "سلام")
        before = self.bot.load("tickets", [])[0]["msgs"][:]
        self.say(7, "/reply 1 hack")
        self.assertEqual(self.bot.load("tickets", [])[0]["msgs"], before)
        self.say(7, "/closeticket 1")
        self.assertEqual(self.bot.load("tickets", [])[0]["status"], "open")

    def test_close_then_new_message_opens_a_new_ticket(self):
        self.press(7, "tk_new"); self.say(7, "مشکل اول")
        self.say(42, "/closeticket 1")
        self.assertEqual(self.bot.load("tickets", [])[0]["status"], "closed")
        self.assertIn("بسته شد", self.texts_to(7)[-1])
        self.say(42, "/reply 1 دیر شد")                     # closed tickets refuse replies
        self.assertIn("بسته است", self.texts_to(42)[-1])
        self.press(7, "tk_new"); self.say(7, "مشکل دوم")
        tickets = self.bot.load("tickets", [])
        self.assertEqual([(x["id"], x["status"]) for x in tickets], [(1, "closed"), (2, "open")])

    def test_bad_commands_and_unknown_ids(self):
        self.say(42, "/reply")
        self.assertIn("فرمت", self.texts_to(42)[-1])
        self.say(42, "/reply 999 سلام")
        self.assertIn("پیدا نشد", self.texts_to(42)[-1])
        self.say(42, "/closeticket abc")
        self.assertIn("فرمت", self.texts_to(42)[-1])

    def test_empty_and_long_messages_are_bounded(self):
        self.press(7, "tk_new"); self.say(7, "   ")
        self.assertEqual(self.bot.load("tickets", []), [])
        self.press(7, "tk_new"); self.say(7, "x" * 5000)
        self.assertEqual(len(self.bot.load("tickets", [])[0]["msgs"][0]["text"]), self.bot.TK_MAX_LEN)

    def test_panel_state_lists_tickets(self):
        self.press(7, "tk_new"); self.say(7, "پیام تست")
        rows = self.bot.tk_rows()
        self.assertEqual(rows[0]["id"], 1)
        self.assertEqual((rows[0]["status"], rows[0]["count"], rows[0]["last_from"]), ("open", 1, "c"))
        self.assertIn("tickets", self.bot.state())


class SaleBotWelcomeAndQrTest(_SaleBotFixture):
    """Welcome text is editable; the subscription link is delivered as a QR card with the link as caption."""

    def test_default_and_custom_welcome(self):
        self.bot.put({self.bot.P + "welcome": ""})
        self.bot.menu("7")
        self.assertIn("خوش آمدید", self.sent[-1]["text"])
        self.bot.put({self.bot.P + "welcome": "سلام <b>عزیز</b>، خوش آمدید"})
        self.bot.menu("7")
        self.assertTrue(self.sent[-1]["text"].startswith("سلام &lt;b&gt;عزیز&lt;/b&gt;"))   # escaped, plain text
        self.assertIn("لینک ساب", self.sent[-1]["text"])                                # hint stays
        self.assertEqual(self.bot.state()["welcome"], "سلام <b>عزیز</b>، خوش آمدید")
        self.assertIsNone(self.bot.save({"welcome": "متن جدید"}))
        self.assertEqual(self.bot.get(self.bot.P + "welcome"), "متن جدید")

    def test_default_welcome_is_shown_when_empty(self):
        self.bot.put({self.bot.P + "welcome": ""})
        self.assertEqual(self.bot.state()["welcome"], xp.salebot.DEFAULT_WELCOME)
        self.bot.menu("7")
        self.assertIn("خوش آمدید", self.sent[-1]["text"])

    def test_sub_button_sends_qr_card(self):
        calls = []
        self.bot.api = lambda m, p, b=None: (200, {"link": "https://sub.example.com/s/abc"})
        self.bot.call = lambda token, method, **kw: (calls.append(method) or (200, {"ok": True}))
        self.bot.clients = lambda: [dict(email="svc1", seq=3)]
        self.bot.store("links", {"7": ["svc1"]})
        self.bot.button("7", "sub:3")
        self.assertEqual(calls, ["sendPhoto"])

    def test_qr_card_is_a_png(self):
        png = self.bot.qr_card("https://sub.example.com/s/abc")
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")

    def test_deliver_sends_photo_with_link_caption(self):
        calls = []
        self.bot.api = lambda m, p, b=None: (200, {"link": "https://sub.example.com/s/abc"})
        self.bot.call = lambda token, method, **kw: (calls.append((method, kw)) or (200, {"ok": True}))
        self.bot.deliver("7", "svc1")
        self.assertEqual([c[0] for c in calls], ["sendPhoto"])
        kw = calls[0][1]
        self.assertEqual(kw["data"]["chat_id"], "7")
        self.assertIn("https://sub.example.com/s/abc", kw["data"]["caption"])
        self.assertEqual(kw["files"]["photo"][2], "image/png")
        self.assertEqual(kw["files"]["photo"][1][:8], b"\x89PNG\r\n\x1a\n")

    def test_deliver_falls_back_to_text_when_photo_fails(self):
        calls = []
        self.bot.api = lambda m, p, b=None: (200, {"link": "https://sub.example.com/s/abc"})
        self.bot.call = lambda token, method, **kw: (calls.append((method, kw)) or (200, {"ok": False}))
        self.bot.deliver("7", "svc1")
        self.assertEqual([c[0] for c in calls], ["sendPhoto", "sendMessage"])
        self.assertIn("https://sub.example.com/s/abc", calls[-1][1]["json"]["text"])


if __name__ == "__main__":
    unittest.main()


class SaleBotWaitlistTest(_SaleBotFixture):
    """Product waitlist (roadmap step 4): an inactive product can be waited for; turning it on notifies those users."""

    def test_inactive_product_offers_waitlist_and_release_notifies(self):
        self.bot.save_plans([dict(pid="p1", name="اقتصادی", gb=20, days=30, price=100000, active=False)])
        self.bot.button("7", "newbuy")
        rows = self.sent[-1]["reply_markup"]["inline_keyboard"]
        self.assertTrue(any(b["callback_data"] == "wl:p1" for row in rows for b in row))
        self.bot.button("7", "wl:p1")
        self.assertIn("ثبت شد", self.sent[-1]["text"])
        self.assertEqual(self.bot.load("waitlist", {}).get("p1"), ["7"])
        self.bot.save_plans([dict(pid="p1", name="اقتصادی", gb=20, days=30, price=100000, active=True)])
        time.sleep(0.5)                                       # the notification runs in a background thread
        msg = [m for m in self.sent if m and str(m.get("chat_id")) == "7" and "دوباره موجود شد" in m.get("text", "")]
        self.assertEqual(len(msg), 1)
        self.assertEqual(msg[0]["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "bp:p1")
        self.assertNotIn("p1", self.bot.load("waitlist", {}))  # list cleared after sending

    def test_quick_buy_button_starts_the_order(self):
        self.bot.save_plans([dict(pid="p2", name="x", gb=20, days=30, price=100000, active=True)])
        self.bot.button("7", "bp:p2")
        self.assertIn("روش پرداخت", self.sent[-1]["text"])
        self.assertEqual(self.bot.waiting["7"][1]["pid"], "p2")

    def test_wait_for_unknown_product_is_refused(self):
        self.bot.button("7", "wl:nope")
        self.assertIn("پیدا نشد", self.sent[-1]["text"])
        self.assertEqual(self.bot.load("waitlist", {}), {})


class SaleBotPanelTicketsTest(_SaleBotFixture):
    """Panel side of tickets: the same reply and close as the bot buttons, plus a thread view."""

    def test_panel_reply_and_close_reach_the_customer(self):
        self.press(7, "tk_new"); self.say(7, "کمک")
        d = self.bot.tk_detail("1")
        self.assertEqual((d["id"], d["status"], d["msgs"][0]["f"]), (1, "open", "c"))
        ok, msg = self.bot.tk_panel("1", "reply", "پاسخ از پنل")
        self.assertTrue(ok)
        self.assertIn("پاسخ از پنل", self.texts_to(7)[-1])
        self.assertEqual(self.bot.tk_detail("1")["msgs"][-1]["f"], "a")
        self.assertEqual(self.bot.tk_panel("1", "reply", "   ")[0], False)
        ok, _ = self.bot.tk_panel("1", "close")
        self.assertTrue(ok)
        self.assertIn("بسته شد", self.texts_to(7)[-1])
        self.assertEqual(self.bot.tk_panel("1", "reply", "دیر")[0], False)   # closed: no more replies
        self.assertEqual(self.bot.tk_panel("1", "close")[0], False)

    def test_detail_and_unknown_ids(self):
        self.assertIsNone(self.bot.tk_detail("99"))
        self.assertIsNone(self.bot.tk_detail("abc"))
        self.assertEqual(self.bot.tk_panel("abc", "reply", "x"), (False, "تیکت پیدا نشد."))
        self.press(7, "tk_new"); self.say(7, "سلام")
        self.assertEqual(self.bot.tk_detail("1")["chat"], "7")


class SaleBotPaymentMethodTest(_SaleBotFixture):
    """Customers choose how to pay; the card screen shows the saved card number, or a warning when it is empty."""

    def test_method_choice_then_card_number_then_receipt(self):
        self.bot.put({self.bot.P + "payment": "6037-0000-1111-2222\nبه نام علی"})
        self.bot.button("7", "np:0")
        msg = self.sent[-1]
        self.assertIn("روش پرداخت", msg["text"])
        self.assertNotIn("6037", msg["text"])
        self.assertIn("pm:card", [b["callback_data"] for row in msg["reply_markup"]["inline_keyboard"] for b in row])
        self.bot.button("7", "pm:card")
        card = self.sent[-1]
        self.assertIn("6037-0000-1111-2222", card["text"])
        self.assertIn("عکس رسید", card["text"])
        self.bot.button("7", "pm:back")
        self.assertIn("روش پرداخت", self.sent[-1]["text"])

    def test_empty_card_number_warns_customer_and_admin(self):
        self.bot.put({self.bot.P + "payment": ""})
        self.bot.button("7", "np:0")
        self.bot.button("7", "pm:card")
        self.assertIn("شماره کارت هنوز ثبت نشده", self.sent[-1]["text"])
        admin_warn = [m for m in self.sent if m and str(m.get("chat_id")) == "42" and "خالی است" in m.get("text", "")]
        self.assertEqual(len(admin_warn), 1)

    def test_pm_without_a_pending_order_goes_to_menu(self):
        self.bot.button("7", "pm:card")
        self.assertIn("خوش آمدید", self.sent[-1]["text"])
