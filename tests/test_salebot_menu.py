import os, sys, tempfile, time, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  COOKIE_SECURE="1", DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402

CARD1, CARD2 = "6037997212345673", "6219861234567898"          # both pass the Luhn check


class _Fixture(unittest.TestCase):
    def setUp(self):
        self.bot, self.sent = xp.SALEBOT, []
        self.bot.call = lambda token, method, **kw: (self.sent.append(dict(kw.get("json") or {}, _m=method)) or (200, {"ok": True}))
        self.assertIsNone(self.bot.save({"token": "2:zzz", "admins": "42"}))
        self.assertIsNone(self.bot.save_plans([dict(gb=30, days=30, price=100000)]))
        self.bot.put({self.bot.P + "payment": "", self.bot.P + "sales": "", self.bot.P + "menubtn": ""})
        for k in ("tickets", "customers", "wallet", "wheel", "agency", "muted", "links", "orders", "gifts", "tests", "refs"):
            self.bot.store(k, [] if k in ("tickets", "muted", "orders") else {})
        self.bot.tkwait.clear(); self.bot.top.clear(); self.bot.coding.clear()
        self.bot.waiting.clear(); self.bot.xfer.clear(); self.bot.tkreply.clear()
        self.bot.mbtry = 0

    def say(self, uid, text, name="Ali"):
        self.bot.handle({"message": {"text": text, "from": {"id": uid, "first_name": name, "username": "ali"},
                                     "chat": {"type": "private"}}})

    def press(self, uid, data):
        self.bot.handle({"callback_query": {"id": "1", "data": data, "from": {"id": uid, "first_name": "Ali"},
                                            "message": {"chat": {"type": "private"}, "from": {"id": uid}}}})

    def texts_to(self, chat):
        return [m["text"] for m in self.sent if str(m.get("chat_id")) == str(chat) and "text" in m]

    def sales_with(self, **patch):
        s = self.bot.sales()
        for k, v in patch.items():
            s[k] = v
        self.bot.put({self.bot.P + "sales": __import__("json").dumps(s, ensure_ascii=False)})

    def keyboard(self):
        last = next(m for m in reversed(self.sent) if "keyboard" in (m.get("reply_markup") or {}))
        return [[b["text"] for b in row] for row in last["reply_markup"]["keyboard"]]


class CardsTest(_Fixture):
    def test_validation(self):
        ok, err = self.bot.cards_ok([dict(bank="ملی", number="۶۰۳۷ ۹۹۷۲ ۱۲۳۴ ۵۶۷۳", holder=" علی ")])
        self.assertIsNone(err)
        self.assertEqual((ok[0]["number"], ok[0]["holder"], ok[0]["enabled"]), (CARD1, "علی", True))
        self.assertEqual(self.bot.cards_ok([dict(bank="", number="", holder=""), None])[0], [])          # blank rows vanish
        for bad in (dict(bank="ملی", number="1234"), dict(bank="ملی", number="6037997212345678"),          # short / bad checksum
                    dict(bank="", number=CARD1)):
            self.assertIsNotNone(self.bot.cards_ok([bad])[1])
        self.assertIsNotNone(self.bot.cards_ok([dict(bank="a", number=CARD1), dict(bank="b", number=CARD1)])[1])   # duplicate

    def test_customer_sees_bank_number_and_holder(self):
        self.assertIsNone(self.bot.save_cards([dict(bank="بانک ملی", number=CARD1, holder="علی رضایی"),
                                               dict(bank="بانک سپه", number=CARD2, enabled=False)]))
        self.bot.put({self.bot.P + "payment": "بعد از واریز رسید بفرستید"})
        self.press(7, "np:0"); self.press(7, "pm:card")
        t = self.sent[-1]["text"]
        self.assertIn("بانک ملی", t)
        self.assertIn(f"<code>{CARD1}</code>", t)
        self.assertIn("علی رضایی", t)
        self.assertIn("بعد از واریز رسید بفرستید", t)
        self.assertNotIn(CARD2, t)                       # a switched-off card is not shown
        self.assertNotIn("شماره کارت هنوز ثبت نشده", t)

    def test_no_card_and_no_text_still_warns(self):
        self.press(7, "np:0"); self.press(7, "pm:card")
        self.assertIn("شماره کارت هنوز ثبت نشده", self.sent[-1]["text"])
        self.assertTrue(any("خالی است" in t for t in self.texts_to(42)))

    def test_old_payment_text_alone_still_works(self):
        self.bot.put({self.bot.P + "payment": "6037-0000-0000-0000 ملی"})
        self.press(7, "np:0"); self.press(7, "pm:card")
        self.assertIn("6037-0000-0000-0000 ملی", self.sent[-1]["text"])

    def test_topup_uses_cards_too(self):
        self.assertIsNone(self.bot.save_cards([dict(bank="بانک ملی", number=CARD1)]))
        self.sales_with(wallet=dict(enabled=True, min_topup=1000, cashback_pct=0))
        self.press(7, "wt"); self.say(7, "50000")
        self.assertIn(CARD1, self.sent[-1]["text"])

    def test_saving_sales_without_cards_keeps_them(self):
        self.assertIsNone(self.bot.save_cards([dict(bank="ملی", number=CARD1)]))
        self.assertIsNone(self.bot.save_sales({"test": {"enabled": False, "plans": []}}))
        self.assertEqual(self.bot.sales()["cards"][0]["number"], CARD1)

    def test_panel_route(self):
        c = xp.app.test_client()
        self.assertEqual(c.post("/api/login", json={"username": "owner", "password": "test-owner-password-123"}).status_code, 200)
        r = c.post("/api/salebot", json={"cards": [dict(bank="ملی", number="1111")]})
        self.assertEqual(r.status_code, 400)
        r = c.post("/api/salebot", json={"cards": [dict(bank="ملی", number=CARD1, holder="علی")]})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["sales"]["cards"][0]["bank"], "ملی")


class KeyboardTest(_Fixture):
    def test_start_sends_bottom_keyboard_with_core_buttons(self):
        self.say(7, "/start")
        self.assertEqual(self.keyboard(), [["🧾 حساب کاربری", "🛒 خرید سرویس", "📞 پشتیبانی"], ["✨ مینی‌اپ فروشگاه"],
                                           ["🪙 نمایندگی"], ["⚙️ تنظیمات ربات"]])

    def test_full_layout_matches_the_screenshot(self):
        self.sales_with(test=dict(enabled=True, plans=[dict(id="t", title="t", enabled=True, prefix="t", panel={}, gb=1, days=1, coef=1)]),
                        referral=dict(self.bot.sales()["referral"], enabled=True),
                        menu=dict(miniapp_url="", agency=dict(enabled=True, text=""),
                                  tutorial=dict(enabled=True, items=[dict(id="a", title="اتصال", text="x")]),
                                  wheel=dict(enabled=True, cooldown=24, prizes=[dict(label="p", kind="none", value=0, days=0, weight=1)])))
        self.say(7, "/start")
        self.assertEqual(self.keyboard(), [["🧪 تست رایگان"], ["🧾 حساب کاربری", "🛒 خرید سرویس", "📞 پشتیبانی"],
                                           ["✨ مینی‌اپ فروشگاه", "🤝 دعوت"], ["🎡 گردونه شانس", "📚 آموزش", "🪙 نمایندگی"],
                                           ["⚙️ تنظیمات ربات"]])

    def test_pressing_a_label_runs_the_button_and_ends_pending_input(self):
        self.press(7, "tk_new")
        self.assertIn("7", self.bot.tkwait)
        self.say(7, "🛒 خرید سرویس")
        self.assertNotIn("7", self.bot.tkwait)             # it was not sent to support as a ticket
        self.assertEqual(self.bot.load("tickets", []), [])
        self.assertIn("پلن مورد نظر", self.sent[-1]["text"])
        self.say(7, "📞 پشتیبانی")
        self.assertIn("ارسال پیام به پشتیبانی", self.sent[-1]["text"])

    def test_label_of_a_hidden_button_is_just_text(self):
        self.say(7, "🎡 گردونه شانس")                      # wheel is off: plain text, so the menu is shown again
        self.assertIn("keyboard", self.sent[-1]["reply_markup"])

    def test_variation_selector_does_not_matter(self):
        self.say(7, "⚙ تنظیمات ربات")
        self.assertIn("تنظیمات ربات", self.sent[-1]["text"])


class FeaturesTest(_Fixture):
    def test_account(self):
        self.sales_with(wallet=dict(enabled=True, min_topup=1000, cashback_pct=0))
        self.bot.wallet_add("7", 25000)
        self.say(7, "🧾 حساب کاربری")
        t = self.sent[-1]["text"]
        self.assertIn("<code>7</code>", t)
        self.assertIn("25,000", t)
        self.assertEqual([b["callback_data"] for row in self.sent[-1]["reply_markup"]["inline_keyboard"] for b in row], ["my", "wal"])

    def test_my_without_services_does_not_reset_the_menu(self):
        self.press(7, "my")
        self.assertIn("سرویسی", self.sent[-1]["text"])

    def test_mini_app_button_and_menu_button(self):
        self.say(7, "✨ مینی‌اپ فروشگاه")                  # no address yet: the in-chat shop
        self.assertIn("پلن مورد نظر", self.sent[-1]["text"])
        self.sales_with(menu=dict(self.bot.sales()["menu"], miniapp_url="https://shop.example.com/app"))
        self.say(7, "✨ مینی‌اپ فروشگاه")
        self.assertEqual(self.sent[-1]["reply_markup"]["inline_keyboard"][0][0]["web_app"], {"url": "https://shop.example.com/app"})
        self.sent.clear()
        self.bot.menu_button_sync(); self.bot.mbtry = 0; self.bot.menu_button_sync()
        calls = [m for m in self.sent if m["_m"] == "setChatMenuButton"]
        self.assertEqual(len(calls), 1)                  # only once, then it is remembered
        self.assertEqual(calls[0]["menu_button"]["web_app"]["url"], "https://shop.example.com/app")

    def test_menu_validation(self):
        base = self.bot.sales()["menu"]
        self.assertIsNotNone(self.bot.menu_ok(dict(base, miniapp_url="http://x.com"))[1])
        self.assertIsNotNone(self.bot.menu_ok(dict(base, tutorial=dict(enabled=True, items=[])))[1])
        self.assertIsNotNone(self.bot.menu_ok(dict(base, wheel=dict(enabled=True, prizes=[])))[1])
        self.assertIsNotNone(self.bot.menu_ok(dict(base, wheel=dict(enabled=True, prizes=[dict(kind="wallet", value=0)])))[1])
        ok, err = self.bot.menu_ok(dict(base, wheel=dict(enabled=True, cooldown=0, prizes=[dict(kind="gb", value="2", days="")])))
        self.assertIsNone(err)
        self.assertEqual((ok["wheel"]["cooldown"], ok["wheel"]["prizes"][0]["days"]), (1, 7))

    def test_tutorial(self):
        m = self.bot.sales()["menu"]
        self.sales_with(menu=dict(m, tutorial=dict(enabled=True, items=[dict(id="a", title="اندروید", text="برنامه را نصب کنید"),
                                                                       dict(id="b", title="آیفون", text="<b>x</b>")])))
        self.say(7, "📚 آموزش")
        self.assertEqual([b["callback_data"] for row in self.sent[-1]["reply_markup"]["inline_keyboard"] for b in row], ["edi:a", "edi:b"])
        self.press(7, "edi:b")
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", self.sent[-1]["text"])          # admin text is escaped

    def test_wheel_wallet_prize_and_cooldown(self):
        m = self.bot.sales()["menu"]
        self.sales_with(wallet=dict(enabled=True, min_topup=1000, cashback_pct=0),
                        menu=dict(m, wheel=dict(enabled=True, cooldown=24, prizes=[dict(label="۵ هزار", kind="wallet", value=5000, days=0, weight=5)])))
        self.say(7, "🎡 گردونه شانس")
        self.assertEqual(self.sent[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "spin")
        self.press(7, "spin")
        self.assertEqual(self.bot.bal("7"), 5000)
        self.press(7, "spin")                                                # still cooling down
        self.assertEqual(self.bot.bal("7"), 5000)
        self.assertIn("چرخش بعدی", self.sent[-1]["text"])
        w = self.bot.load("wheel", {}); w["7"] = int(time.time()) - 25 * 3600; self.bot.store("wheel", w)
        self.press(7, "spin")
        self.assertEqual(self.bot.bal("7"), 10000)

    def test_wheel_wallet_prize_hidden_while_wallet_is_off(self):
        m = self.bot.sales()["menu"]
        self.sales_with(menu=dict(m, wheel=dict(enabled=True, cooldown=24, prizes=[dict(label="x", kind="wallet", value=5000, days=0, weight=5)])))
        self.assertEqual(self.bot.wheel_prizes(), [])
        self.say(7, "/start")
        self.assertNotIn("🎡 گردونه شانس", [b for row in self.keyboard() for b in row])

    def test_wheel_failed_gb_prize_does_not_use_up_the_spin(self):
        m = self.bot.sales()["menu"]
        self.sales_with(menu=dict(m, wheel=dict(enabled=True, cooldown=24, prizes=[dict(label="۱ گیگ", kind="gb", value=1, days=7, weight=1)])))
        self.bot.grant = lambda *a, **k: False
        self.press(7, "spin")
        self.assertEqual(self.bot.load("wheel", {}).get("7", 0), 0)
        self.assertTrue(any("ثبت نشد" in t for t in self.texts_to(42)))

    def test_bot_settings_toggle_reminders_and_unlink(self):
        self.say(7, "⚙️ تنظیمات ربات")
        self.assertIn("روشن", self.sent[-1]["text"])
        self.press(7, "bs:rem")
        self.assertEqual(self.bot.load("muted", []), ["7"])
        self.assertIn("خاموش", self.sent[-1]["text"])
        self.press(7, "bs:rem")
        self.assertEqual(self.bot.load("muted", []), [])
        self.bot.store("links", {"7": ["a@x"], "8": ["b@x"]})
        self.press(7, "bs:unl")
        self.assertEqual(self.bot.load("links", {})["7"], ["a@x"])           # needs the confirmation
        self.press(7, "bs:unl2")
        self.assertEqual(self.bot.load("links", {}), {"8": ["b@x"]})

    def test_admin_sees_commands_customer_does_not(self):
        self.say(42, "⚙️ تنظیمات ربات")
        self.assertIn("/tickets", self.sent[-1]["text"])
        self.say(7, "⚙️ تنظیمات ربات")
        self.assertNotIn("/tickets", self.sent[-1]["text"])


if __name__ == "__main__":
    unittest.main()
