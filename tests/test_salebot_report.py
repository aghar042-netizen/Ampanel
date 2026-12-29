import os, sys, tempfile, time, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  COOKIE_SECURE="1", DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402


class SaleBotReportTest(unittest.TestCase):
    """Roadmap step 3: a daily sales report to the admins, plus /report on demand."""

    def setUp(self):
        self.bot, self.sent = xp.SALEBOT, []
        self.bot.call = lambda token, method, **kw: (self.sent.append(kw.get("json")) or (200, {"ok": True}))
        self.assertIsNone(self.bot.save({"token": "2:zzz", "admins": "42"}))
        now = int(time.time())
        self.bot.store("orders", [
            dict(id="o1", chat="7", email="new1", status="approved", ts=now - 100, done=now - 50, created=True, amount=100000, gb=30, days=30, price="100000"),
            dict(id="o2", chat="7", email="new1", status="approved", ts=now - 90, done=now - 40, amount=50000, gb=30, days=30, price="50000"),
            dict(id="o3", chat="8", email="x", status="pending", ts=now - 10, amount=70000, gb=30, days=30, price="70000"),
            dict(id="old", chat="9", email=None, status="approved", ts=now - 5 * 86400, done=now - 5 * 86400, created=True, amount=999999, gb=1, days=1, price="999999"),
        ])
        self.bot.store("topups", [dict(id="t1", chat="7", amount=20000, status="approved", ts=now - 60, done=now - 30),
                                  dict(id="t2", chat="8", amount=30000, status="pending", ts=now - 5)])
        self.bot.store("customers", {"7": dict(n="Ali", t0=now - 60, t1=now), "8": dict(n="Sara", t0=now - 9 * 86400, t1=now)})
        self.bot.store("tickets", [dict(id=1, chat="7", status="open", ts=now, msgs=[]), dict(id=2, chat="8", status="closed", ts=now, msgs=[])])
        self.bot.put({self.bot.P + "report": "", self.bot.P + "report_day": "", self.bot.P + "report_last": ""})

    def test_settings_default_off_and_save(self):
        self.assertEqual(self.bot.report_settings(), (False, 21))
        self.bot.save({"admins": "42", "report": True, "report_hour": "8"})
        self.assertEqual(self.bot.report_settings(), (True, 8))
        self.bot.save({"admins": "42", "report": False, "report_hour": 99})
        self.assertEqual(self.bot.report_settings(), (False, 23))        # clamped

    def test_sales_report_counts_the_window_only(self):
        r = self.bot.sales_report(int(time.time()) - 86400)
        self.assertEqual((r["sales"], r["new"], r["renew"]), (2, 1, 1))
        self.assertEqual(r["revenue"], 150000)                            # the 5-day-old order is outside
        self.assertEqual((r["topups"], r["topup_n"]), (20000, 1))
        self.assertEqual(r["joined"], 1)                                  # Sara joined 9 days ago
        self.assertEqual((r["pending"], r["topup_pending"], r["tickets_open"]), (1, 1, 1))

    def test_daily_send_happens_once_at_or_after_the_hour(self):
        self.bot.save({"admins": "42", "report": True, "report_hour": 21})
        before = time.struct_time((2026, 12, 13, 20, 59, 0, 6, 347, -1))
        after = time.struct_time((2026, 12, 13, 21, 5, 0, 6, 347, -1))
        later = time.struct_time((2026, 12, 13, 23, 0, 0, 6, 347, -1))
        self.assertFalse(self.bot.report_tick(before))
        self.assertTrue(self.bot.report_tick(after))
        self.assertFalse(self.bot.report_tick(later))                    # already sent today
        sent_to_admin = [m for m in self.sent if m and str(m.get("chat_id")) == "42"]
        self.assertEqual(len(sent_to_admin), 1)
        self.assertIn("گزارش روزانه فروش", sent_to_admin[0]["text"])

    def test_disabled_report_sends_nothing(self):
        self.assertFalse(self.bot.report_tick(time.struct_time((2026, 12, 13, 23, 0, 0, 6, 347, -1))))
        self.assertEqual(self.sent, [])

    def test_report_command_is_admin_only(self):
        self.bot.handle({"message": {"text": "/report", "from": {"id": 7}, "chat": {"type": "private"}}})
        self.assertFalse([m for m in self.sent if m and str(m.get("chat_id")) == "7" and "گزارش" in m.get("text", "")])
        self.bot.handle({"message": {"text": "/report", "from": {"id": 42}, "chat": {"type": "private"}}})
        self.assertTrue(any("گزارش ۲۴ ساعت گذشته" in m.get("text", "") for m in self.sent if m and str(m.get("chat_id")) == "42"))


if __name__ == "__main__":
    unittest.main()
