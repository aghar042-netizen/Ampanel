import os, sys, json, tempfile, time, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import core  # noqa: E402

OWNER = {"username": "owner", "password": "test-owner-password-123"}


def req(c, method, url, body=None):
    return getattr(c, method)(url, data=json.dumps(body or {}), content_type="application/json")


def login(creds):
    c = xp.app.test_client()
    r = req(c, "post", "/api/login", creds)
    assert r.status_code == 200, r.get_json()
    return c


def mk(owner, name, **extra):
    r = req(owner, "post", "/api/admins", {"username": name, "password": "AB" + name + "-pass-1!", **extra})
    assert r.status_code in (200, 201), r.get_json()
    return login({"username": name, "password": "AB" + name + "-pass-1!"})


class CatalogTests(unittest.TestCase):
    def test_every_enforced_permission_is_in_catalog(self):
        self.assertTrue(set(core.ROLE_PERMISSIONS.values()) <= set(core.PERMISSION_KEYS))

    def test_every_entry_is_bilingual_and_grouped(self):
        groups = {g[0] for g in core.PERMISSION_GROUPS}
        for p in core.PERMISSIONS:
            self.assertIn(p["group"], groups)
            for f in ("fa", "en", "hint_fa", "hint_en"):
                self.assertTrue(p[f], (p["key"], f))
        self.assertGreaterEqual(len(core.PERMISSIONS), 25)

    def test_sanitize_drops_unknown_and_clamps(self):
        out = core.sanitize_policy({"view_clients": 1, "evil": True,
                                    "limits": {"max_bulk_size": 10 ** 9, "bogus": 5, "max_client_days": "x"}}, partial=True)
        self.assertEqual(out["view_clients"], True)
        self.assertNotIn("evil", out)
        self.assertEqual(out["limits"]["max_bulk_size"], 5000)
        self.assertEqual(out["limits"]["max_client_days"], 0)
        self.assertNotIn("bogus", out["limits"])

    def test_resolution_order(self):
        p, l = core.effective_policy("manager", {"delete_clients": True, "limits": {"max_bulk_size": 7}},
                                     {"manager": {"view_reports": False, "limits": {"max_client_days": 30}}})
        self.assertTrue(p["delete_clients"])        # account override beats catalog default (False)
        self.assertFalse(p["view_reports"])         # role default beats catalog default (True)
        self.assertEqual((l["max_bulk_size"], l["max_client_days"]), (7, 30))
        p2, _ = core.effective_policy("admin", {}, {})
        self.assertTrue(all(p2[k] for k in ("view_clients", "delete_clients", "view_sub_links")))


class EnforcementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owner = login(OWNER)

    def tearDown(self):
        req(self.owner, "put", "/api/role-permissions",
            {r: {**core.default_permissions(r), "limits": core.default_limits(r)} for r in core.ACCOUNT_TYPES})

    def test_catalog_endpoint_is_owner_only(self):
        r = self.owner.get("/api/permission-catalog")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()["permissions"]), len(core.PERMISSIONS))
        a = mk(self.owner, "cat_admin")
        self.assertEqual(a.get("/api/permission-catalog").status_code, 403)
        self.assertEqual(a.get("/api/role-permissions").status_code, 403)

    def test_me_returns_effective_permissions_and_limits(self):
        a = mk(self.owner, "me_admin")
        me = a.get("/api/me").get_json()
        self.assertEqual(set(me["permissions"]), set(core.PERMISSION_KEYS))
        self.assertIn("max_bulk_size", me["limits"])
        self.assertTrue(me["inherits_role"])
        o = self.owner.get("/api/me").get_json()
        self.assertTrue(all(o["permissions"].values()))

    def test_role_default_change_applies_to_inheriting_account(self):
        a = mk(self.owner, "inh_admin")
        self.assertNotEqual(a.get("/api/monitoring").status_code, 403)
        roles = self.owner.get("/api/role-permissions").get_json()
        roles["admin"]["view_monitoring"] = False
        self.assertEqual(req(self.owner, "put", "/api/role-permissions", roles).status_code, 200)
        r = a.get("/api/monitoring")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json()["permission"], "view_monitoring")

    def test_account_override_beats_role(self):
        a = mk(self.owner, "ovr_admin", permissions={"view_reports": False})
        r = a.get("/api/reports")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json()["permission"], "view_reports")
        self.assertNotEqual(a.get("/api/monitoring").status_code, 403)

    def test_manager_defaults_differ(self):
        m = mk(self.owner, "mgr1", account_type="manager")
        me = m.get("/api/me").get_json()
        self.assertFalse(me["permissions"]["delete_clients"])
        self.assertEqual(req(m, "delete", "/api/clients/x@y").status_code, 403)

    def test_limits_block_client_creation(self):
        a = mk(self.owner, "lim_admin", permissions={"allow_unlimited_volume": False, "allow_unlimited_days": False,
                                                     "limits": {"max_client_volume_gb": 5, "max_client_days": 30}})
        body = {"name": "u1", "volume": 10, "days": 10, "inbounds": [1]}
        r = req(a, "post", "/api/clients", body)
        self.assertEqual((r.status_code, r.get_json()["permission"]), (403, "max_client_volume_gb"))
        r = req(a, "post", "/api/clients", {**body, "volume": 1, "days": 99})
        self.assertEqual(r.get_json()["permission"], "max_client_days")
        r = req(a, "post", "/api/clients", {**body, "volume": 0})
        self.assertEqual(r.get_json()["permission"], "allow_unlimited_volume")
        r = req(a, "post", "/api/clients", {**body, "volume": 1, "days": 0})
        self.assertEqual(r.get_json()["permission"], "allow_unlimited_days")

    def test_custom_identifiers_blocked(self):
        a = mk(self.owner, "uuid_admin", permissions={"custom_identifiers": False})
        r = req(a, "post", "/api/clients", {"name": "u2", "volume": 1, "days": 1, "inbounds": [1], "sub_id": "abcd1234"})
        self.assertEqual(r.get_json().get("permission"), "custom_identifiers")

    def test_daily_creation_cap(self):
        a = mk(self.owner, "cap_admin", permissions={"limits": {"max_create_per_day": 2}})
        with xp.db() as c:
            for _ in range(2):
                c.execute("INSERT INTO audit(ts,actor,action,target,ip,outcome,request_id,detail) VALUES(?,?,?,?,?,?,?,?)",
                          (int(time.time()), "cap_admin", "client_add", "x", "", 1, "", ""))
        r = req(a, "post", "/api/clients", {"name": "u3", "volume": 1, "days": 1, "inbounds": [1]})
        self.assertEqual(r.get_json().get("permission"), "max_create_per_day")

    def test_bulk_size_cap(self):
        a = mk(self.owner, "bulk_admin", permissions={"limits": {"max_bulk_size": 2}})
        items = [{"email": f"e{i}", "panel_id": 1} for i in range(3)]
        r = req(a, "post", "/api/clients/bulk-coef", {"coef": 1, "clients": items})
        self.assertEqual(r.get_json().get("permission"), "max_bulk_size")
        r = req(a, "post", "/api/clients/bulk-inbounds", {"action": "add", "inbounds": [1], "clients": items})
        self.assertEqual(r.get_json().get("permission"), "max_bulk_size")

    def test_audit_is_scoped_to_caller(self):
        m = mk(self.owner, "aud_mgr", account_type="manager")
        with xp.db() as c:
            for who in ("aud_mgr", "someone_else"):
                c.execute("INSERT INTO audit(ts,actor,action,target,ip,outcome,request_id,detail) VALUES(?,?,?,?,?,?,?,?)",
                          (int(time.time()), who, "probe", "t", "1.2.3.4", 1, "", ""))
        rows = m.get("/api/audit").get_json()
        self.assertTrue(rows and all(r["actor"] == "aud_mgr" for r in rows))
        self.assertTrue(all(r["ip"] == "" for r in rows))
        adm = mk(self.owner, "aud_adm")  # admin default: no access
        self.assertEqual(adm.get("/api/audit").status_code, 403)

    def test_password_change_can_be_disabled(self):
        a = mk(self.owner, "pw_admin", permissions={"change_own_password": False})
        r = req(a, "post", "/api/me/password", {"old": "x", "new": "yyyyyyyy1"})
        self.assertEqual(r.status_code, 403)

    def test_unknown_keys_never_stored(self):
        mk(self.owner, "junk_admin", permissions={"is_owner": True, "view_reports": False})
        row = next(x for x in self.owner.get("/api/admins").get_json() if x["username"] == "junk_admin")
        self.assertEqual(row["permissions"], {"view_reports": False})
        self.assertFalse(row["effective_permissions"]["view_reports"])


if __name__ == "__main__":
    unittest.main()
