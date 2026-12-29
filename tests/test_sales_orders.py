"""Owner sales ledger: GB x months x coefficient, cost snapshot, zero cost, void/restore, CSV, permissions."""
import os, sys, tempfile, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "sales-panel.db")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp  # noqa: E402


class SalesOrderTests(unittest.TestCase):
    def setUp(self):
        with xp.db() as c:
            c.execute("DELETE FROM sales_orders")
            c.execute("DELETE FROM app_settings WHERE key IN ('cost_per_gb_toman','sales_cost_basis')")

    def owner(self):
        c = xp.app.test_client()
        with c.session_transaction() as s:
            s["u"] = {"role": "owner", "id": 1, "name": "o"}
        return c

    def sale(self, c, **kw):
        body = dict(customer="ali", volume_gb=10, months=1, coef=1.5, price_toman=60000)
        body.update(kw)
        return c.post("/api/sales/orders", json=body)

    def test_zero_cost_makes_whole_price_profit(self):
        r = self.sale(self.owner()).get_json()
        self.assertEqual((r["cost_toman"], r["profit_toman"]), (0, 60000))

    def test_cost_on_real_traffic_uses_coefficient(self):
        c = self.owner()
        c.post("/api/sales/config", json={"cost_per_gb": 3000, "cost_basis": "real"})
        r = self.sale(c).get_json()                      # 10 / 1.5 = 6.667 GB * 3000 = 20000
        self.assertEqual((r["cost_toman"], r["profit_toman"]), (20000, 40000))
        self.assertAlmostEqual(r["billable_gb"], 6.667, places=3)

    def test_cost_on_sold_volume(self):
        c = self.owner()
        c.post("/api/sales/config", json={"cost_per_gb": 3000, "cost_basis": "sold"})
        self.assertEqual(self.sale(c).get_json()["profit_toman"], 30000)

    def test_old_sales_keep_their_cost_snapshot(self):
        c = self.owner()
        c.post("/api/sales/config", json={"cost_per_gb": 1000})
        self.sale(c)
        c.post("/api/sales/config", json={"cost_per_gb": 9000})
        j = c.get("/api/sales/orders").get_json()
        self.assertEqual(j["rows"][0]["cost_per_gb"], 1000)
        self.assertEqual(j["config"]["cost_per_gb"], 9000)

    def test_per_sale_cost_override_and_summary(self):
        c = self.owner()
        self.sale(c)
        self.sale(c, price_toman=40000, coef=1, cost_per_gb=1000)          # cost 10000, profit 30000
        s = c.get("/api/sales/orders").get_json()["summary"]
        self.assertEqual((s["count"], s["revenue"], s["cost"], s["profit"]), (2, 100000, 10000, 90000))
        self.assertEqual(s["margin"], 90.0)

    def test_validation(self):
        c = self.owner()
        for bad in (dict(volume_gb=0), dict(coef=0), dict(months=0), dict(price_toman=-1), dict(volume_gb="x"), dict(date="nope")):
            self.assertEqual(self.sale(c, **bad).status_code, 400, bad)

    def test_edit_void_restore(self):
        c = self.owner()
        oid = self.sale(c).get_json()["id"]
        r = c.put(f"/api/sales/orders/{oid}", json={"price_toman": 80000, "volume_gb": 20}).get_json()
        self.assertEqual(r["profit_toman"], 80000)
        c.post(f"/api/sales/orders/{oid}/void", json={})
        self.assertEqual(c.get("/api/sales/orders").get_json()["summary"]["count"], 0)
        c.post(f"/api/sales/orders/{oid}/void", json={"voided": False})
        self.assertEqual(c.get("/api/sales/orders").get_json()["summary"]["count"], 1)
        self.assertEqual(c.put("/api/sales/orders/9999", json={}).status_code, 404)

    def test_csv_export_neutralises_formulas(self):
        c = self.owner()
        self.sale(c, customer="=HYPERLINK(1)")
        r = c.get("/api/sales/orders.csv")
        self.assertEqual(r.status_code, 200)
        body = r.get_data(as_text=True)
        self.assertIn("'=HYPERLINK(1)", body)
        self.assertTrue(body.startswith("\ufeffid,"))

    def test_requires_owner(self):
        self.assertEqual(xp.app.test_client().get("/api/sales/orders").status_code, 401)


if __name__ == "__main__":
    unittest.main()
