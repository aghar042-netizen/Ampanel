"""Admin sales ledger (isolated from the owner's) and admin self-service API keys."""
import os, sys, json, tempfile, time, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import core  # noqa: E402

OWNER = {"username": "owner", "password": "test-owner-password-123"}


def req(c, method, url, body=None, headers=None):
    return getattr(c, method)(url, data=json.dumps(body or {}), content_type="application/json", headers=headers or {})


def login(creds):
    c = xp.app.test_client()
    r = req(c, "post", "/api/login", creds)
    assert r.status_code == 200, r.get_json()
    return c


def mk(owner, name, **extra):
    r = req(owner, "post", "/api/admins", {"username": name, "password": "AB" + name + "-pass-1!", **extra})
    assert r.status_code in (200, 201), r.get_json()
    return login({"username": name, "password": "AB" + name + "-pass-1!"})


def sale(c, **kw):
    body = dict(customer="ali", volume_gb=10, months=1, coef=1, price_toman=50000)
    body.update(kw)
    return req(c, "post", "/api/sales/orders", body)


class AdminSalesIsolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owner = login(OWNER)
        cls.a = mk(cls.owner, "adminone")
        cls.b = mk(cls.owner, "admintwo")

    def setUp(self):
        with xp.db() as c:
            c.execute("DELETE FROM sales_orders"); c.execute("DELETE FROM sales_order_payments")

    def test_admin_can_record_and_list_own_sales(self):
        r = sale(self.a)
        self.assertEqual(r.status_code, 200, r.get_json())
        j = self.a.get("/api/sales/orders").get_json()
        self.assertEqual(j["summary"]["count"], 1)
        self.assertEqual(j["config"]["scope"], "admin")

    def test_admin_sales_never_reach_owner_ledger_or_reports(self):
        sale(self.a, price_toman=99000)
        sale(self.owner, price_toman=10000)
        o = self.owner.get("/api/sales/orders").get_json()
        self.assertEqual((o["summary"]["count"], o["summary"]["revenue"]), (1, 10000))
        self.assertNotIn("99000", self.owner.get("/api/sales/orders.csv").get_data(as_text=True))
        self.assertEqual(self.owner.get("/api/sales/receivables").get_json()["total"], 0)
        rep = xp._monthly_financial_totals(time.strftime("%Y-%m"))
        self.assertIsNotNone(rep)
        self.assertNotIn("99000", json.dumps(rep, default=str))
        self.assertEqual(xp._sales_report_message("daily") is not None, True)

    def test_admins_do_not_see_each_other_or_the_owner(self):
        sale(self.owner, price_toman=11111)
        sale(self.a, price_toman=22222)
        self.assertEqual(self.b.get("/api/sales/orders").get_json()["summary"]["count"], 0)
        self.assertEqual(self.a.get("/api/sales/orders").get_json()["summary"]["revenue"], 22222)

    def test_cannot_touch_someone_elses_sale_by_id(self):
        oid = sale(self.owner, price_toman=70000, pay_status="unpaid").get_json()["id"]
        aid = sale(self.a, price_toman=30000, pay_status="unpaid").get_json()["id"]
        for c in (self.a, self.b):
            self.assertEqual(req(c, "put", f"/api/sales/orders/{oid}", {"price_toman": 1}).status_code, 404)
            self.assertEqual(req(c, "post", f"/api/sales/orders/{oid}/void").status_code, 404)
            self.assertEqual(req(c, "post", f"/api/sales/orders/{oid}/payments", {"amount_toman": 100}).status_code, 404)
            self.assertEqual(c.get(f"/api/sales/orders/{oid}/payments").status_code, 404)
        self.assertEqual(req(self.b, "put", f"/api/sales/orders/{aid}", {"price_toman": 1}).status_code, 404)
        self.assertEqual(req(self.b, "post", f"/api/sales/orders/{aid}/void").status_code, 404)
        with xp.db() as c:
            self.assertEqual(c.execute("SELECT price_toman,voided FROM sales_orders WHERE id=?", (oid,)).fetchone()[:], (70000, 0))

    def test_settle_only_touches_own_customers(self):
        sale(self.owner, customer="ali", price_toman=1000, pay_status="unpaid")
        sale(self.a, customer="ali", price_toman=500, pay_status="unpaid")
        self.assertEqual(req(self.b, "post", "/api/sales/receivables/settle", {"customer": "ali", "amount_toman": 100}).status_code, 404)
        r = req(self.a, "post", "/api/sales/receivables/settle", {"customer": "ali", "amount_toman": 500})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.owner.get("/api/sales/receivables").get_json()["total"], 1000)

    def test_admin_settings_are_separate_from_owner_settings(self):
        req(self.owner, "post", "/api/sales/config", {"cost_per_gb": 4000, "cost_basis": "real"})
        req(self.a, "post", "/api/sales/config", {"cost_per_gb": 1500, "cost_basis": "sold"})
        self.assertEqual(self.owner.get("/api/sales/config").get_json()["cost_per_gb"], 4000)
        j = self.a.get("/api/sales/config").get_json()
        self.assertEqual((j["cost_per_gb"], j["cost_basis"]), (1500, "sold"))
        self.assertEqual(self.b.get("/api/sales/config").get_json()["cost_per_gb"], xp._bulk_price())

    def test_permission_switch_blocks_admin(self):
        c = mk(self.owner, "nosales")
        with xp.db() as db:
            aid = db.execute("SELECT id FROM admins WHERE username='nosales'").fetchone()[0]
        r = req(self.owner, "put", f"/api/admins/{aid}", {"permissions": {"manage_own_sales": False}})
        self.assertIn(r.status_code, (200, 204), r.get_json())
        d = req(c, "post", "/api/sales/orders", dict(volume_gb=1, price_toman=1))
        self.assertEqual(d.status_code, 403)
        self.assertEqual(d.get_json().get("permission"), "manage_own_sales")

    def test_telegram_settings_stay_owner_only(self):
        self.assertEqual(self.a.get("/api/sales/telegram").status_code, 403)


class AdminApiKeys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owner = login(OWNER)
        cls.a = mk(cls.owner, "keyadmin")
        cls.b = mk(cls.owner, "keyadmin2")
        for name in ("keyadmin", "keyadmin2"):
            with xp.db() as db:
                aid = db.execute("SELECT id FROM admins WHERE username=?", (name,)).fetchone()[0]
            r = req(cls.owner, "put", f"/api/admins/{aid}", {"permissions": {"manage_own_api_keys": True}})
            assert r.status_code in (200, 204), r.get_json()

    def setUp(self):
        with xp.db() as db:
            db.execute("DELETE FROM api_keys WHERE owner_admin_id<>0")

    def create(self, c, perms=("sales_read", "sales_write"), **kw):
        return req(c, "post", "/api/my-api-keys", {"name": "bot", "permissions": list(perms), **kw})

    def test_on_by_default_and_owner_can_switch_it_off(self):
        c = mk(self.owner, "nokeys")
        self.assertEqual(req(c, "post", "/api/my-api-keys", {"name": "x", "permissions": ["sales_read"]}).status_code, 201)
        with xp.db() as db:
            aid = db.execute("SELECT id FROM admins WHERE username='nokeys'").fetchone()[0]
        req(self.owner, "put", f"/api/admins/{aid}", {"permissions": {"manage_own_api_keys": False}})
        self.assertEqual(req(c, "post", "/api/my-api-keys", {"name": "y", "permissions": ["sales_read"]}).status_code, 403)

    def test_owner_switch_kills_existing_self_made_keys(self):
        c = mk(self.owner, "killsw")
        with xp.db() as db:
            aid = db.execute("SELECT id FROM admins WHERE username='killsw'").fetchone()[0]
        tok = req(c, "post", "/api/my-api-keys", {"name": "k", "permissions": ["sales_read"]}).get_json()["api_key"]
        bot = xp.app.test_client(); h = {"Authorization": "Bearer " + tok}
        self.assertEqual(bot.get("/api/v1/sales", headers=h).status_code, 200)
        self.assertEqual(bot.get("/api/clients", headers=h).status_code, 403)           # scope, not 401
        req(self.owner, "put", f"/api/admins/{aid}", {"permissions": {"manage_own_api_keys": False}})
        self.assertEqual(bot.get("/api/v1/sales", headers=h).status_code, 403)
        self.assertEqual(bot.get("/api/bot/ping", headers=h).status_code, 403)
        req(self.owner, "put", f"/api/admins/{aid}", {"permissions": {"manage_own_api_keys": True}})
        self.assertEqual(bot.get("/api/v1/sales", headers=h).status_code, 200)

    def test_lowering_rate_cap_applies_to_existing_keys(self):
        c = mk(self.owner, "capped")
        with xp.db() as db:
            aid = db.execute("SELECT id FROM admins WHERE username='capped'").fetchone()[0]
        tok = req(c, "post", "/api/my-api-keys", {"name": "k", "permissions": ["sales_read"], "rate_limit": 100}).get_json()["api_key"]
        req(self.owner, "put", f"/api/admins/{aid}", {"permissions": {"limits": {"api_rate_limit_cap": 1}}})
        bot = xp.app.test_client(); h = {"Authorization": "Bearer " + tok}
        self.assertEqual(bot.get("/api/v1/sales", headers=h).status_code, 200)
        self.assertEqual(bot.get("/api/v1/sales", headers=h).status_code, 429)

    def test_deleting_an_admin_revokes_their_keys(self):
        c = mk(self.owner, "goner")
        with xp.db() as db:
            aid = db.execute("SELECT id FROM admins WHERE username='goner'").fetchone()[0]
        kid = req(c, "post", "/api/my-api-keys", {"name": "k", "permissions": ["sales_read"]}).get_json()["id"]
        self.assertEqual(req(self.owner, "delete", f"/api/admins/{aid}").status_code, 200)
        with xp.db() as db:
            self.assertEqual(db.execute("SELECT is_active FROM api_keys WHERE id=?", (kid,)).fetchone()[0], 0)

    def test_admin_key_cannot_reach_owner_panel_routes(self):
        tok = self.create(self.a).get_json()["api_key"]
        bot = xp.app.test_client(); h = {"Authorization": "Bearer " + tok}
        for method, path in (("get", "/api/admins"), ("get", "/api/panels"), ("get", "/api/api-keys"), ("get", "/api/my-api-keys"),
                             ("post", "/api/my-api-keys"), ("get", "/api/settings"), ("get", "/api/backup"), ("get", "/api/audit"),
                             ("get", "/api/role-permissions"), ("get", "/api/sales/telegram"), ("get", "/api/v1/admins"),
                             ("get", "/api/v1/logs"), ("get", "/api/v1/system/info"), ("post", "/api/restore")):
            r = getattr(bot, method)(path, headers=h)
            self.assertIn(r.status_code, (401, 403, 404, 405), (method, path, r.status_code))

    def test_owner_cannot_use_admin_endpoint_and_vice_versa(self):
        self.assertEqual(self.owner.get("/api/my-api-keys").status_code, 403)
        self.assertEqual(self.a.get("/api/api-keys").status_code, 403)

    def test_key_is_bound_to_creating_admin_and_whitelisted(self):
        r = self.create(self.a)
        self.assertEqual(r.status_code, 201, r.get_json())
        with xp.db() as db:
            row = db.execute("SELECT a.username FROM api_keys k JOIN admins a ON a.id=k.owner_admin_id WHERE k.id=?", (r.get_json()["id"],)).fetchone()
        self.assertEqual(row[0], "keyadmin")
        for bad in (["full_access"], ["admin_read"], ["system_read"], ["logs_read"]):
            self.assertEqual(self.create(self.a, perms=bad).status_code, 400, bad)
        # owner may not be spoofed through the body
        r = req(self.a, "post", "/api/my-api-keys", {"name": "x", "permissions": ["sales_read"], "owner_admin_id": 0})
        with xp.db() as db:
            self.assertNotEqual(db.execute("SELECT owner_admin_id FROM api_keys WHERE id=?", (r.get_json()["id"],)).fetchone()[0], 0)

    def test_admins_cannot_manage_each_others_keys(self):
        kid = self.create(self.a).get_json()["id"]
        self.assertEqual(req(self.b, "put", f"/api/my-api-keys/{kid}", {"name": "pwned"}).status_code, 404)
        self.assertEqual(req(self.b, "delete", f"/api/my-api-keys/{kid}").status_code, 404)
        self.assertEqual(self.b.get(f"/api/my-api-keys/{kid}/logs").status_code, 404)
        self.assertNotIn(kid, [k["id"] for k in self.b.get("/api/my-api-keys").get_json()["keys"]])

    def test_limits_apply(self):
        c = mk(self.owner, "limited")
        with xp.db() as db:
            aid = db.execute("SELECT id FROM admins WHERE username='limited'").fetchone()[0]
        req(self.owner, "put", f"/api/admins/{aid}", {"permissions": {"manage_own_api_keys": True, "limits": {"max_api_keys": 1, "api_rate_limit_cap": 30}}})
        self.assertEqual(self.create(c).status_code, 201)
        self.assertEqual(self.create(c).status_code, 400)                         # key count cap
        k2 = self.create(c, rate_limit=500)
        self.assertEqual(k2.status_code, 400)                                       # rate cap

    def test_admin_key_reaches_only_own_sales_over_v1(self):
        sale(self.owner, price_toman=77000); sale(self.a, price_toman=12000)
        tok = self.create(self.a).get_json()["api_key"]
        bot = xp.app.test_client(); h = {"Authorization": "Bearer " + tok}
        j = bot.get("/api/v1/sales", headers=h).get_json()
        self.assertEqual(j["summary"]["revenue"], 12000)
        r = req(bot, "post", "/api/v1/sales", dict(customer="bot-customer", volume_gb=5, price_toman=9000), headers=h)
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(self.a.get("/api/sales/orders").get_json()["summary"]["count"], 2)
        owner_rows = self.owner.get("/api/sales/orders").get_json()["rows"]
        self.assertNotIn("bot-customer", [x["customer"] for x in owner_rows])
        # a read-only key cannot write; an admin key can never reach owner-only API-key management
        ro = self.create(self.a, perms=["sales_read"]).get_json()["api_key"]
        self.assertEqual(req(bot, "post", "/api/v1/sales", dict(volume_gb=1, price_toman=1), headers={"Authorization": "Bearer " + ro}).status_code, 403)
        self.assertEqual(bot.get("/api/api-keys", headers=h).status_code in (401, 403), True)

    def test_revoked_key_stops_working(self):
        r = self.create(self.a).get_json()
        bot = xp.app.test_client(); h = {"Authorization": "Bearer " + r["api_key"]}
        self.assertEqual(bot.get("/api/v1/sales", headers=h).status_code, 200)
        self.assertEqual(req(self.a, "delete", f"/api/my-api-keys/{r['id']}").status_code, 200)
        self.assertEqual(bot.get("/api/v1/sales", headers=h).status_code, 401)


if __name__ == "__main__":
    unittest.main()
