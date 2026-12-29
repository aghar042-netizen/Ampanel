"""Sales receivables: paid / credit (nasiye) / partial, payment history, FIFO settlement, Telegram texts, migration 12, restore."""
import os, sqlite3, sys, tempfile, time, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "recv-panel.db")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp  # noqa: E402
import migrations  # noqa: E402
import tgfmt  # noqa: E402


class ReceivablesTests(unittest.TestCase):
    def setUp(self):
        with xp.db() as c:
            c.execute("DELETE FROM sales_order_payments"); c.execute("DELETE FROM sales_orders")
            c.execute("DELETE FROM app_settings WHERE key LIKE 'sales_%' OR key IN ('cost_per_gb_toman')")
        self.sent = []
        self._send = xp._telegram_send_text
        xp._telegram_send_text = lambda text, html=True: self.sent.append(text) or True

    def tearDown(self):
        xp._telegram_send_text = self._send

    def owner(self):
        c = xp.app.test_client()
        with c.session_transaction() as s:
            s["u"] = {"role": "owner", "id": 1, "name": "o"}
        return c

    def sale(self, c, **kw):
        body = dict(customer="ali", volume_gb=10, months=1, coef=1, price_toman=100000)
        body.update(kw)
        r = c.post("/api/sales/orders", json=body)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    # ---- status on create ----
    def test_default_is_fully_paid_and_backward_compatible(self):
        j = self.sale(self.owner())
        self.assertEqual((j["pay_status"], j["remaining"], j["paid_toman"]), ("paid", 0, 100000))

    def test_credit_sale_is_unpaid(self):
        c = self.owner(); j = self.sale(c, pay_status="unpaid")
        self.assertEqual((j["pay_status"], j["remaining"]), ("unpaid", 100000))
        self.assertEqual(c.get(f"/api/sales/orders/{j['id']}/payments").get_json()["rows"], [])

    def test_partial_sale_and_validation(self):
        c = self.owner()
        j = self.sale(c, pay_status="partial", paid_toman=40000)
        self.assertEqual((j["pay_status"], j["remaining"]), ("partial", 60000))
        for bad in (dict(pay_status="partial"), dict(pay_status="partial", paid_toman=0), dict(pay_status="partial", paid_toman=100000),
                    dict(paid_toman=200000), dict(pay_status="bogus"), dict(pay_status="partial", paid_toman="x")):
            r = c.post("/api/sales/orders", json=dict(customer="z", volume_gb=1, price_toman=100000, **bad))
            self.assertEqual(r.status_code, 400, bad)

    def test_paid_toman_alone_infers_status(self):
        j = self.sale(self.owner(), paid_toman=25000)
        self.assertEqual(j["pay_status"], "partial")

    # ---- payments ----
    def test_payments_settle_the_debt_and_cannot_overpay(self):
        c = self.owner(); oid = self.sale(c, pay_status="unpaid")["id"]
        r = c.post(f"/api/sales/orders/{oid}/payments", json={"amount_toman": 30000, "method": "card"}).get_json()
        self.assertEqual((r["pay_status"], r["remaining"]), ("partial", 70000))
        self.assertEqual(c.post(f"/api/sales/orders/{oid}/payments", json={"amount_toman": 70001}).status_code, 400)
        self.assertEqual(c.post(f"/api/sales/orders/{oid}/payments", json={"amount_toman": 0}).status_code, 400)
        r = c.post(f"/api/sales/orders/{oid}/payments", json={"amount_toman": 70000}).get_json()
        self.assertEqual((r["pay_status"], r["remaining"]), ("paid", 0))
        self.assertEqual(c.post(f"/api/sales/orders/{oid}/payments", json={"amount_toman": 1}).status_code, 400)
        self.assertEqual(len(c.get(f"/api/sales/orders/{oid}/payments").get_json()["rows"]), 2)

    def test_void_and_restore_payment(self):
        c = self.owner(); oid = self.sale(c, pay_status="unpaid")["id"]
        pid = c.post(f"/api/sales/orders/{oid}/payments", json={"amount_toman": 100000}).get_json()["id"]
        r = c.post(f"/api/sales/orders/{oid}/payments/{pid}/void", json={}).get_json()
        self.assertEqual((r["pay_status"], r["remaining"]), ("unpaid", 100000))
        c.post(f"/api/sales/orders/{oid}/payments", json={"amount_toman": 60000})
        self.assertEqual(c.post(f"/api/sales/orders/{oid}/payments/{pid}/void", json={"voided": False}).status_code, 400)  # would overpay
        self.assertEqual(c.post(f"/api/sales/orders/9999/payments/1/void", json={}).status_code, 404)

    def test_cannot_lower_price_below_paid_and_voided_sale_takes_no_payment(self):
        c = self.owner(); oid = self.sale(c, pay_status="partial", paid_toman=60000)["id"]
        self.assertEqual(c.put(f"/api/sales/orders/{oid}", json={"price_toman": 50000}).status_code, 400)
        r = c.put(f"/api/sales/orders/{oid}", json={"price_toman": 80000}).get_json()
        self.assertEqual(r["remaining"], 20000)
        c.post(f"/api/sales/orders/{oid}/void", json={})
        self.assertEqual(c.post(f"/api/sales/orders/{oid}/payments", json={"amount_toman": 1000}).status_code, 400)

    # ---- receivables ----
    def test_receivables_group_by_customer_and_skip_voided(self):
        c = self.owner()
        self.sale(c, customer="Ali", pay_status="unpaid")
        self.sale(c, customer="ali ", pay_status="partial", paid_toman=30000, price_toman=50000)
        self.sale(c, customer="sara", pay_status="unpaid", price_toman=10000)
        gone = self.sale(c, customer="bob", pay_status="unpaid")["id"]; c.post(f"/api/sales/orders/{gone}/void", json={})
        self.sale(c, customer="paid-guy")
        j = c.get("/api/sales/receivables").get_json()
        self.assertEqual((j["total"], j["count"], j["customers_count"]), (130000, 3, 2))
        self.assertEqual((j["customers"][0]["customer"], j["customers"][0]["remaining"], j["customers"][0]["orders"]), ("Ali", 120000, 2))

    def test_orders_api_exposes_summary_and_filters(self):
        c = self.owner()
        self.sale(c); self.sale(c, pay_status="unpaid", customer="x"); self.sale(c, pay_status="partial", paid_toman=1000, customer="y")
        j = c.get("/api/sales/orders").get_json()
        self.assertEqual((j["summary"]["outstanding"], j["summary"]["open_count"], j["receivables"]["total"]), (199000, 2, 199000))
        for pay, n in (("paid", 1), ("unpaid", 1), ("partial", 1), ("open", 2), ("all", 3), ("overdue", 0)):
            self.assertEqual(len(c.get("/api/sales/orders?pay=" + pay).get_json()["rows"]), n, pay)

    def test_overdue_and_default_due_days(self):
        c = self.owner()
        c.post("/api/sales/config", json={"default_due_days": 7})
        j = self.sale(c, pay_status="unpaid")
        row = c.get("/api/sales/orders").get_json()["rows"][0]
        self.assertAlmostEqual(row["due_date"] - row["ts"], 7 * 86400, delta=2)
        self.assertFalse(row["overdue"])
        past = (time.strftime("%Y-%m-%d", time.localtime(time.time() - 3 * 86400)))
        self.sale(c, customer="late", pay_status="unpaid", due_date=past)
        o = c.get("/api/sales/orders?pay=overdue").get_json()
        self.assertEqual([r["customer"] for r in o["rows"]], ["late"])
        self.assertEqual(c.get("/api/sales/receivables").get_json()["overdue_count"], 1)
        self.assertEqual(self.sale(c, due_date="bad", pay_status="unpaid") if False else c.post("/api/sales/orders", json=dict(volume_gb=1, price_toman=1, due_date="bad")).status_code, 400)

    def test_settle_lump_sum_oldest_first(self):
        c = self.owner()
        a = self.sale(c, customer="ali", pay_status="unpaid", price_toman=50000, date="2026-01-01")["id"]
        b = self.sale(c, customer="ali", pay_status="unpaid", price_toman=70000, date="2026-02-01")["id"]
        r = c.post("/api/sales/receivables/settle", json={"customer": "ALI", "amount_toman": 80000}).get_json()
        self.assertEqual([(x["order_id"], x["amount"]) for x in r["applied"]], [(a, 50000), (b, 30000)])
        self.assertEqual(r["remaining"], 40000)
        self.assertEqual(c.post("/api/sales/receivables/settle", json={"customer": "ali", "amount_toman": 40001}).status_code, 400)
        self.assertEqual(c.post("/api/sales/receivables/settle", json={"customer": "nobody", "amount_toman": 1}).status_code, 404)
        self.assertEqual(c.post("/api/sales/receivables/settle", json={"customer": "", "amount_toman": 1}).status_code, 400)

    def test_config_post_keeps_unspecified_values(self):
        c = self.owner()
        c.post("/api/sales/config", json={"cost_per_gb": 3000, "cost_basis": "sold"})
        j = c.post("/api/sales/config", json={"default_due_days": 5}).get_json()
        self.assertEqual((j["cost_per_gb"], j["cost_basis"], j["default_due_days"]), (3000, "sold", 5))
        self.assertEqual(c.post("/api/sales/config", json={"default_due_days": 999}).status_code, 400)

    def test_csv_has_payment_columns(self):
        c = self.owner(); self.sale(c, pay_status="partial", paid_toman=1000)
        lines = c.get("/api/sales/orders.csv").get_data(as_text=True).splitlines()
        self.assertTrue(lines[0].endswith("paid_toman,remaining_toman,pay_status,due_date"))
        self.assertIn(",1000,99000,partial,", lines[1])

    def test_owner_only(self):
        cl = xp.app.test_client()
        for m, u in (("get", "/api/sales/receivables"), ("post", "/api/sales/receivables/settle"), ("get", "/api/sales/telegram"), ("post", "/api/sales/orders/1/payments")):
            r = cl.get(u) if m == "get" else cl.post(u, json={})
            self.assertEqual(r.status_code, 401, u)

    # ---- Telegram ----
    def test_telegram_config_roundtrip_and_validation(self):
        c = self.owner()
        j = c.post("/api/sales/telegram", json={"report": "weekly", "hour": 21, "weekday": 4, "events": True, "overdue": True}).get_json()
        self.assertEqual((j["report"], j["hour"], j["events"], j["overdue"], j["pay_events"]), ("weekly", 21, True, True, False))
        for bad in ({"report": "monthly"}, {"hour": 24}, {"weekday": 7}, {"hour": "x"}):
            self.assertEqual(c.post("/api/sales/telegram", json=bad).status_code, 400, bad)

    def test_report_message_contents(self):
        c = self.owner()
        self.sale(c, price_toman=60000, coef=1.5)
        self.sale(c, customer="debtor", pay_status="unpaid", price_toman=40000)
        text = xp._sales_report_message("daily")
        for needle in ("گزارش روزانه فروش", "100,000 تومان", "60,000 تومان", "debtor", "40,000 تومان"):
            self.assertIn(needle, text)
        self.assertIn("گزارش هفتگی", xp._sales_report_message("weekly"))

    def test_report_collected_counts_payments_received_today(self):
        c = self.owner()
        oid = self.sale(c, customer="old", pay_status="unpaid", price_toman=90000, date="2026-01-01")["id"]
        c.post(f"/api/sales/orders/{oid}/payments", json={"amount_toman": 90000})
        text = xp._sales_report_message("daily")
        self.assertIn("وصولی", text); self.assertIn("90,000 تومان", text)

    def test_tick_sends_once_per_day(self):
        c = self.owner(); self.sale(c)
        c.post("/api/sales/telegram", json={"report": "daily", "hour": 0})
        xp._sales_tg_tick(); xp._sales_tg_tick()
        self.assertEqual(len(self.sent), 1)
        self.assertTrue(xp._sales_tg_state()["last_status"] == "ok")

    def test_overdue_reminder(self):
        c = self.owner()
        self.sale(c, customer="late", pay_status="unpaid", due_date=time.strftime("%Y-%m-%d", time.localtime(time.time() - 5 * 86400)))
        c.post("/api/sales/telegram", json={"overdue": True, "overdue_hour": 0})
        xp._sales_tg_tick(); xp._sales_tg_tick()
        self.assertEqual(len(self.sent), 1); self.assertIn("late", self.sent[0])

    def test_event_messages_are_html_escaped(self):
        t = tgfmt.sale_text(order_id=1, customer="<b>x</b>&", volume_gb=10, months=1, coef=1.5, price=60000, profit=1000,
                            pay_state="unpaid", remaining=60000, due="2026-12-01", today_count=2, today_revenue=90000)
        self.assertNotIn("<b>x</b>&", t); self.assertIn("&lt;b&gt;x&lt;/b&gt;&amp;", t)
        self.assertIn("نسیه", t); self.assertIn("60,000 تومان", t)
        self.assertIn("تسویه کامل", tgfmt.payment_text(order_id=3, customer="a", amount=5, method="card", remaining=0))

    # ---- migration + restore ----
    def test_migration_12_marks_existing_sales_as_paid_and_is_idempotent(self):
        d = tempfile.TemporaryDirectory(); p = os.path.join(d.name, "p.db")
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE panels(id INTEGER PRIMARY KEY, name TEXT)"); c.execute("INSERT INTO panels VALUES(1,'x')")
        migrations._m11_sales_orders(c)
        c.execute("INSERT INTO sales_orders(ts,customer,volume_gb,price_toman,created_at) VALUES(1700000000,'a',5,50000,1700000000)")
        c.execute("CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at INTEGER NOT NULL)")
        for v in range(1, 12): c.execute("INSERT INTO schema_migrations VALUES(?,?,0)", (v, f"m{v}"))
        c.commit(); c.close()
        # versions 1..11 are pre-applied, so every later migration runs (12 first), each exactly once
        self.assertEqual(migrations.run(p), [m[0] for m in migrations.MIGRATIONS if m[0] > 11])
        self.assertEqual(migrations.run(p), [])
        c = sqlite3.connect(p)
        self.assertEqual(c.execute("SELECT paid_toman,due_date FROM sales_orders").fetchone(), (50000, 0))
        self.assertEqual(c.execute("SELECT amount_toman,method FROM sales_order_payments").fetchall(), [(50000, "legacy")])
        c.execute("UPDATE sales_orders SET paid_toman=0"); c.commit()
        migrations._m12_sales_receivables(c)  # re-running must not mark a credit sale as paid
        self.assertEqual(c.execute("SELECT paid_toman FROM sales_orders").fetchone(), (0,))
        c.close(); d.cleanup()

    def test_restore_of_pre_receivables_backup_keeps_sales_fully_paid(self):
        c = self.owner(); self.sale(c, pay_status="unpaid")
        tabs = {"sales_orders": [dict(id=77, ts=1700000000, customer="old", volume_gb=5.0, months=1.0, coef=1.0, price_toman=50000,
                                      cost_per_gb=0, cost_basis="real", billable_gb=5.0, cost_toman=0, profit_toman=50000,
                                      method="manual", note="", created_by="o", created_at=1700000000, updated_at=0, voided=0)]}
        with xp.app.test_request_context():
            xp._xp_apply({"sales_orders": tabs["sales_orders"]})
        j = c.get("/api/sales/orders?state=all").get_json()
        self.assertEqual([(r["id"], r["pay_status"], r["paid_toman"]) for r in j["rows"]], [(77, "paid", 50000)])
        self.assertEqual(len(c.get("/api/sales/orders/77/payments").get_json()["rows"]), 1)


if __name__ == "__main__":
    unittest.main()
