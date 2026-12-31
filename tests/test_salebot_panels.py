import os, sys, tempfile, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  COOKIE_SECURE="1", DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402

P1 = dict(panel_id=1, rtype="inbound", ids=["11"])
P2 = dict(panel_id=2, rtype="inbound", ids=["22"])
P3 = dict(panel_id=3, rtype="group", ids=["33", "34"])


class SaleBotPanelsTest(unittest.TestCase):
    def setUp(self):
        self.bot, self.sent, self.created, self.tg = xp.SALEBOT, [], [], {}

        def call(token, method, **kw):
            j = kw.get("json") or {}
            if method == "getChatMember":
                return 200, self.tg.get((j["chat_id"], j["user_id"]), {"ok": False, "description": "Bad Request: chat not found"})
            self.sent.append(j)
            return 200, {"ok": True}
        self.bot.call = call
        self.bot.api = lambda m, p, b=None: ((self.created.append(b) or (201, {})) if (m, p) == ("POST", "/api/clients")
                                              else (200, [] if m == "GET" else {}))
        self.assertIsNone(self.bot.save({"token": "2:zzz", "admins": "42"}))
        self.bot.store("service", P1)                                   # the default panel
        for k in ("orders", "topups"):
            self.bot.store(k, [])
        for k in ("tests", "links", "wallet", "codes", "customers"):
            self.bot.store(k, {})
        self.bot.put({"salebot_chan_err": "", "salebot_warn_ts": ""})
        self.bot.save_sales({})
        self.bot.save_plans([])
        self.bot.waiting.clear(); self.bot.joined.clear()

    def say(self, uid, **m):
        self.bot.handle({"message": dict(m, **{"from": {"id": uid}, "chat": {"type": "private"}})})
        return self.sent[-1]

    def test_zero_gb_product_means_unlimited(self):
        self.assertIsNone(self.bot.save_plans([dict(name="Unlimited", gb=0, days=30, price=1000)]))
        plan = self.bot.plans()[0]
        self.assertEqual(plan["gb"], 0)
        self.assertIn("نامحدود", self.bot.label(plan))
        name, err = self.bot.create("7", plan["gb"], plan["days"], plan["panel"])
        self.assertIsNone(err)
        self.assertEqual(self.created[-1]["volume"], 0)

    def test_unlimited_product_and_display_remain_supported(self):
        self.assertIsNone(self.bot.save_plans([dict(name="نامحدود", gb=0, days=30, price=1000)]))
        plan = self.bot.plans()[0]
        self.assertIn("نامحدود", self.bot.label(plan))
        name, err = self.bot.create("7", 0, 30, plan["panel"])
        self.assertIsNone(err)
        self.assertEqual(self.created[-1]["volume"], 0)

    def test_pending_order_does_not_discard_customer_checkout_state(self):
        plan = dict(gb=10, days=30, amount=1000, price="1,000 تومان")
        self.bot.store("orders", [dict(id="pending1", chat="7", email=None, status="pending", ts=1)])
        self.bot.waiting["7"] = (None, plan)
        self.bot.receipt("7", "receipt-file")
        self.assertIn("7", self.bot.waiting)
        self.assertEqual(len(self.bot.load("orders", [])), 1)

    def test_checkout_cancel_clears_waiting(self):
        self.bot.waiting["7"] = (None, dict(gb=10, days=30, amount=1000, price="1,000 تومان"))
        self.bot.button("7", "buycancel")
        self.assertNotIn("7", self.bot.waiting)
        self.assertIn("لغو شد", self.sent[-1].get("text", ""))

    def test_document_receipt_is_forwarded_as_document(self):
        methods = []
        self.bot.call = lambda token, method, **kw: (methods.append((method, kw.get("json") or {})) or (200, {"ok": True}))
        self.bot.waiting["7"] = (None, dict(gb=10, days=30, amount=1000, price="1,000 تومان"))
        self.bot.receipt("7", "pdf-file", "document")
        forwarded = [x for x in methods if x[0] == "sendDocument"]
        self.assertTrue(forwarded)
        self.assertEqual(forwarded[0][1]["document"], "pdf-file")
        self.assertIn("کد سفارش", forwarded[0][1]["caption"])

    # ----- products choose their own panel -----
    def test_each_product_is_created_on_its_own_panel(self):
        self.assertIsNone(self.bot.save_plans([
            dict(name="A", gb=10, days=30, price=1000, panel=P2),
            dict(name="B", gb=20, days=30, price=2000, panel=P3),
            dict(name="C", gb=30, days=30, price=3000)]))               # no panel -> default
        for i, want in enumerate([P2, P3, P1]):
            self.bot.waiting["7"] = (None, self.bot.plans()[i])
            self.say(7, photo=[{"file_id": "f"}])
            oid = self.bot.load("orders", [])[-1]["id"]
            self.bot.button("42", "ok:" + oid)
            a = self.created[-1]["assignments"][0]
            self.assertEqual((a["panel_id"], a["rtype"], a["ids"]), (want["panel_id"], want["rtype"], want["ids"]))
            self.bot.store("orders", [dict(o, status="approved") for o in self.bot.load("orders", [])])   # allow the next one


    def test_one_product_can_assign_multiple_panels_and_inbounds_and_groups(self):
        routes = [
            dict(panel_id=2, rtype="inbound", ids=["21", "22"]),
            dict(panel_id=2, rtype="group", ids=["23"]),
            dict(panel_id=3, rtype="inbound", ids=["31"]),
            dict(panel_id=3, rtype="group", ids=["32", "33"]),
        ]
        self.assertIsNone(self.bot.save_plans([dict(name="Multi", gb=10, days=30, price=1000, panel=routes)]))
        saved = self.bot.plans()[0]["panel"]
        self.assertEqual(len(self.bot.panel_rows(saved)), 4)
        self.bot.waiting["7"] = (None, self.bot.plans()[0])
        self.say(7, photo=[{"file_id": "receipt-multi"}])
        oid = self.bot.load("orders", [])[-1]["id"]
        self.bot.button("42", "ok:" + oid)
        assignments = self.created[-1]["assignments"]
        self.assertEqual({(x["panel_id"], x["rtype"], tuple(x["ids"])) for x in assignments}, {
            (2, "inbound", ("21", "22")), (2, "group", ("23",)),
            (3, "inbound", ("31",)), (3, "group", ("32", "33")),
        })

    def test_half_filled_panel_is_refused_not_dropped(self):
        err = self.bot.save_plans([dict(name="A", gb=10, days=30, price=1000, panel=dict(panel_id=2, rtype="inbound", ids=[]))])
        self.assertIn("اینباند", err)
        self.assertEqual(self.bot.plan_list(), [])
        bad = dict(enabled=True, plans=[dict(title="T", gb=1, days=1, panel=dict(panel_id=2, ids=[]))])
        self.assertIn("اینباند", self.bot.save_sales(dict(test=bad)))
        self.assertEqual(self.bot.sales()["test"]["plans"], [])

    # ----- free test -----
    def test_test_uses_its_plan_panel_or_tells_the_admin_why_not(self):
        ok = dict(enabled=True, plans=[dict(id="a", title="T", gb=1, days=1, panel=P3, prefix="tt")])
        self.assertIsNone(self.bot.save_sales(dict(test=ok)))
        self.bot.button("7", "test")
        self.assertEqual(self.created[-1]["assignments"][0]["panel_id"], 3)
        self.bot.button("7", "test")
        self.assertIn("قبلاً", self.sent[-1]["text"])
        self.bot.store("service", {})                                   # no default panel and no panel on the plan
        self.bot.save_sales(dict(test=dict(enabled=True, plans=[dict(id="b", title="T", gb=1, days=1)])))
        n = len(self.created)
        self.bot.button("8", "test")
        self.assertEqual(len(self.created), n)
        texts = [m.get("text", "") for m in self.sent if m.get("chat_id") == "42"]
        self.assertTrue(any("ساخت تست" in t and "اینباند" in t for t in texts))     # admin is told the real reason
        self.assertIn("پشتیبانی", self.sent[-1]["text"])                # customer gets a short message

    # ----- forced channels -----
    def test_forced_membership_locks_non_members_and_warns_when_broken(self):
        self.assertIsNone(self.bot.save_sales(dict(channels=dict(enabled=True, list="@mych"))))
        self.tg[("@mych", 7)] = {"ok": True, "result": {"status": "left"}}
        self.say(7, text="/start")
        self.assertIn("@mych", self.sent[-1]["text"])                   # blocked with a join prompt
        self.assertEqual(self.sent[-1]["reply_markup"]["inline_keyboard"][-1][0]["callback_data"], "chk")
        self.tg[("@mych", 7)] = {"ok": True, "result": {"status": "member"}}
        self.bot.button("7", "chk")
        self.say(7, text="/start")
        self.assertIn("خوش آمدید", self.sent[-1]["text"])
        # the bot cannot read the channel -> customers pass, but the admins are warned (once)
        self.bot.joined.clear()
        self.say(8, text="/start")
        warns = [m for m in self.sent if m.get("chat_id") == "42" and "عضویت اجباری کار نمی" in m.get("text", "")]
        self.assertEqual(len(warns), 1)
        self.bot.joined.clear()
        self.say(9, text="/start")
        self.assertEqual(len([m for m in self.sent if "عضویت اجباری کار نمی" in m.get("text", "")]), 1)

    def test_checkch_command(self):
        self.bot.save_sales(dict(channels=dict(enabled=True, list="@goodch\n@badch")))
        self.tg[("@goodch", 42)] = {"ok": True, "result": {"status": "creator"}}
        out = self.say(42, text="/checkch")["text"]
        self.assertIn("✅ @goodch", out)
        self.assertIn("❌ @badch", out)
        self.assertIn("معاف", out)
        self.assertNotIn("@goodch", self.say(7, text="/checkch").get("text", ""))     # customers cannot run it


if __name__ == "__main__":
    unittest.main()


class SaleBotMultiPanelTest(SaleBotPanelsTest):
    """A product or a test plan may pick several panels; one client is created with one assignment per panel."""

    def test_product_with_two_panels(self):
        self.assertIsNone(self.bot.save_plans([dict(name="M", gb=10, days=30, price=1000, panel=[P2, P3, P2])]))
        saved = self.bot.plan_list()[0]["panel"]
        self.assertEqual([x["panel_id"] for x in saved], [2, 3])         # same panel twice is merged
        self.bot.waiting["7"] = (None, self.bot.plans()[0])
        self.say(7, photo=[{"file_id": "f"}])
        self.bot.button("42", "ok:" + self.bot.load("orders", [])[-1]["id"])
        self.assertEqual([(a["panel_id"], a["rtype"]) for a in self.created[-1]["assignments"]], [(2, "inbound"), (3, "group")])

    def test_single_panel_keeps_the_old_shape(self):
        self.assertEqual(self.bot.panel_ok([P2]), P2)
        self.assertEqual(self.bot.panel_ok(P2), P2)
        self.assertEqual(self.bot.panel_ok([]), {})

    def test_half_filled_row_in_a_list_is_refused(self):
        err = self.bot.save_plans([dict(name="A", gb=1, days=1, price=1, panel=[P2, dict(panel_id=3, rtype="group", ids=[])])])
        self.assertIn("اینباند", err)

    def test_test_plan_with_two_panels(self):
        ok = dict(enabled=True, plans=[dict(id="a", title="T", gb=1, days=1, panel=[P1, P3], prefix="tt")])
        self.assertIsNone(self.bot.save_sales(dict(test=ok)))
        self.bot.button("7", "test")
        self.assertEqual([a["panel_id"] for a in self.created[-1]["assignments"]], [1, 3])


class SaleBotCoefTest(SaleBotPanelsTest):
    """Products, test plans and gifts carry a traffic coefficient that goes into the created client."""

    def test_coef_cleaning(self):
        for raw, want in ((None, 1), ("", 1), ("abc", 1), (0, 1), (-2, 1), (5000, 1), ("2", 2), ("1.5", 1.5), ("0,5", 0.5)):
            self.assertEqual(self.bot.coef_ok(raw), want, raw)

    def test_product_coef_reaches_the_client(self):
        self.assertIsNone(self.bot.save_plans([dict(name="A", gb=10, days=30, price=1000, coef="2"),
                                               dict(name="B", gb=10, days=30, price=1000)]))
        self.assertEqual([p["coef"] for p in self.bot.plan_list()], [2, 1])
        self.bot.waiting["7"] = (None, self.bot.plans()[0])
        self.say(7, photo=[{"file_id": "f"}])
        self.bot.button("42", "ok:" + self.bot.load("orders", [])[-1]["id"])
        self.assertEqual(self.created[-1]["coef"], 2)

    def test_test_plan_coef_reaches_the_client(self):
        ok = dict(enabled=True, plans=[dict(id="a", title="T", gb=1, days=1, panel=P1, prefix="tt", coef="3")])
        self.assertIsNone(self.bot.save_sales(dict(test=ok)))
        self.assertEqual(self.bot.sales()["test"]["plans"][0]["coef"], 3)
        self.bot.button("7", "test")
        self.assertEqual(self.created[-1]["coef"], 3)
