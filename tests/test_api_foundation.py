import os, sys, sqlite3, tempfile, unittest, json
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402

OWNER = {"username": "owner", "password": "test-owner-password-123"}


def post(c, url, body=None, **kw):
    return c.post(url, data=json.dumps(body or {}), content_type="application/json", **kw)


def login(c, creds=OWNER):
    r = post(c, "/api/login", creds)
    assert r.status_code == 200, r.get_json()
    return c


class AuthAndRoles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owner = login(xp.app.test_client())
        r = post(cls.owner, "/api/admins", {"username": "reseller1", "password": "ResellerPass-1!", "volume": 100})
        assert r.status_code in (200, 201), r.get_json()
        cls.reseller = login(xp.app.test_client(), {"username": "reseller1", "password": "ResellerPass-1!"})

    def setUp(self):
        xp.FAILS.clear()

    def test_unauthenticated_is_401(self):
        c = xp.app.test_client()
        for path in ("/api/me", "/api/panels", "/api/clients", "/api/audit", "/api/admins"):
            self.assertEqual(c.get(path).status_code, 401, path)

    def test_reseller_cannot_use_owner_endpoints(self):
        for path in ("/api/panels", "/api/admins", "/api/audit"):
            self.assertEqual(self.reseller.get(path).status_code, 403, path)
        self.assertEqual(post(self.reseller, "/api/panels", {"url": "https://10.0.0.1:2053", "api_token": "t"}).status_code, 403)
        self.assertEqual(post(self.reseller, "/api/admins", {"username": "x", "password": "12345678"}).status_code, 403)

    def test_csrf_guard_requires_json_and_same_origin(self):
        r = self.owner.post("/api/panels", data="url=x", content_type="application/x-www-form-urlencoded")
        self.assertEqual(r.status_code, 400)
        r = post(self.owner, "/api/panels", {}, headers={"Origin": "https://evil.example"})
        self.assertEqual(r.status_code, 403)

    def test_csrf_guard_accepts_same_origin_with_non_default_port(self):
        # A browser holds the session cookie for the host it logged in on, so
        # authenticate over the same absolute origin the later request uses.
        c = xp.app.test_client()
        r = post(c, "https://panel.example:2065/api/login", OWNER)
        self.assertEqual(r.status_code, 200, r.get_json())
        r = post(c, "https://panel.example:2065/api/admins",
                 {"username": "port-admin", "password": "PortAdmin-Pass-123!", "volume": 10},
                 headers={"Origin": "https://panel.example:2065"})
        self.assertIn(r.status_code, (200, 201), r.get_json())
        r = post(c, "https://panel.example:2065/api/admins",
                 {"username": "wrong-port-admin", "password": "WrongPort-Pass-123!", "volume": 10},
                 headers={"Origin": "https://panel.example:2066"})
        self.assertEqual(r.status_code, 403)

    def test_login_throttling_after_five_failures(self):
        c = xp.app.test_client()
        codes = [post(c, "/api/login", {"username": "owner", "password": "wrong-%d" % i}).status_code for i in range(6)]
        self.assertEqual(codes[:5], [401] * 5)
        self.assertEqual(codes[5], 429)
        # even the right password is refused while throttled
        self.assertEqual(post(c, "/api/login", OWNER).status_code, 429)

    def test_disabled_reseller_session_is_revoked(self):
        c = login(xp.app.test_client(), {"username": "reseller1", "password": "ResellerPass-1!"})
        self.assertEqual(c.get("/api/me").status_code, 200)
        with xp.db() as d:
            d.execute("UPDATE admins SET active=0 WHERE username='reseller1'")
        try:
            self.assertEqual(c.get("/api/me").status_code, 401)
        finally:
            with xp.db() as d:
                d.execute("UPDATE admins SET active=1 WHERE username='reseller1'")

    def test_security_headers_and_request_id(self):
        r = self.owner.get("/api/me")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertIn("camera=()", r.headers["Permissions-Policy"])
        self.assertEqual(len(r.headers["X-Request-ID"]), 16)
        self.assertNotEqual(r.headers["X-Request-ID"], self.owner.get("/api/me").headers["X-Request-ID"])

    def test_index_keeps_live_session_and_logs_out_anonymous(self):
        # Reloading the Dashboard (GET /) must not sign a logged-in user out.
        c = login(xp.app.test_client())
        self.assertEqual(c.get("/").status_code, 200)
        self.assertEqual(c.get("/api/me").status_code, 200)
        # An unauthenticated entry to / must not inherit any stale session.
        anon = xp.app.test_client()
        self.assertEqual(anon.get("/").status_code, 200)
        self.assertEqual(anon.get("/api/me").status_code, 401)


class PanelSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owner = login(xp.app.test_client())

    def setUp(self):
        xp.FAILS.clear()

    def test_metadata_and_link_local_panel_urls_rejected_without_network(self):
        with mock.patch.object(xp, "_login", side_effect=AssertionError("must not contact the target")):
            for url in ("http://169.254.169.254", "http://[fe80::1]:2053", "http://metadata.google.internal"):
                r = post(self.owner, "/api/panels", {"url": url, "api_token": "t"})
                self.assertEqual(r.status_code, 400, url)
        with xp.db() as d:
            self.assertEqual(d.execute("SELECT COUNT(*) FROM panels WHERE url LIKE '%169.254%'").fetchone()[0], 0)

    def test_rejected_attempt_is_audited_as_failure_with_request_id(self):
        r = post(self.owner, "/api/panels", {"url": "http://169.254.169.254", "api_token": "t"})
        rid = r.headers["X-Request-ID"]
        with xp.db() as d:
            row = d.execute("SELECT action,outcome,detail,request_id FROM audit WHERE request_id=?", (rid,)).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual((row["action"], row["outcome"]), ("panel_add", 0))
        self.assertIn("link-local", row["detail"])

    def test_new_panel_defaults_to_tls_verification_on(self):
        with mock.patch.object(xp, "_login", return_value={}):
            r = post(self.owner, "/api/panels", {"url": "https://10.9.8.7:2053", "api_token": "tok-123", "name": "default-tls"})
        self.assertEqual(r.status_code, 200, r.get_json())
        with xp.db() as d:
            self.assertEqual(d.execute("SELECT verify FROM panels WHERE name='default-tls'").fetchone()[0], 1)

    def test_tls_verification_can_still_be_disabled_explicitly(self):
        with mock.patch.object(xp, "_login", return_value={}):
            r = post(self.owner, "/api/panels", {"url": "https://10.9.8.8:2053", "api_token": "tok-123",
                                                 "name": "self-signed", "verify": False})
        self.assertEqual(r.status_code, 200, r.get_json())
        with xp.db() as d:
            self.assertEqual(d.execute("SELECT verify FROM panels WHERE name='self-signed'").fetchone()[0], 0)

    def test_panel_secrets_encrypted_at_rest_and_never_returned(self):
        with mock.patch.object(xp, "_login", return_value={}):
            post(self.owner, "/api/panels", {"url": "https://10.9.8.9:2053", "api_token": "SECRET-TOKEN-XYZ",
                                             "username": "u", "password": "SECRET-PASS-XYZ", "name": "secrets"})
        with xp.db() as d:
            row = d.execute("SELECT pw,token FROM panels WHERE name='secrets'").fetchone()
        self.assertTrue(row["pw"].startswith("enc:") and row["token"].startswith("enc:"))
        body = self.owner.get("/api/panels").get_data(as_text=True)
        self.assertNotIn("SECRET-TOKEN-XYZ", body)
        self.assertNotIn("SECRET-PASS-XYZ", body)

    def test_edit_to_blocked_url_rejected(self):
        with mock.patch.object(xp, "_login", return_value={}):
            created = post(self.owner, "/api/panels", {"url": "https://10.9.8.10:2053", "api_token": "tok", "name": "edit-target"})
        pid = created.get_json()["id"]
        with mock.patch.object(xp, "_login", side_effect=AssertionError("must not contact the target")):
            r = self.owner.put("/api/panels/%d" % pid, data=json.dumps({"url": "http://169.254.169.254"}),
                               content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_blocked_stored_sub_url_is_not_fetched(self):
        with mock.patch.object(xp.requests, "get", side_effect=AssertionError("must not fetch")):
            body, code, msg = xp._fetch_sub_content({"sub_url": "http://169.254.169.254/sub/", "verify": 1}, "abc")
        self.assertEqual(code, 502)
        self.assertIsNone(body)

    def test_unhandled_error_hides_internals_but_returns_request_id(self):
        with mock.patch.object(xp, "panel_row", side_effect=RuntimeError("db password=hunter2 at /srv/secret")):
            r = post(self.owner, "/api/panels/1/test")
        self.assertEqual(r.status_code, 500)
        self.assertNotIn("hunter2", r.get_data(as_text=True))
        self.assertEqual(r.get_json()["request_id"], r.headers["X-Request-ID"])


class StartupUpgrade(unittest.TestCase):
    """Boot the real app against a v7-style database that already holds data."""

    def test_v7_database_with_data_upgrades_in_place(self):
        import subprocess, textwrap
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "panel.db")
            xp_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            # Build a v7-shaped DB using the ORIGINAL app.py bootstrap (pre-migration code).
            orig = "/tmp/app.py.orig"
            if not os.path.exists(orig):
                self.skipTest("original v7 app.py not available")
            os.makedirs(os.path.join(d, "v7"))
            for f in ("app.py", "sub_template.html"):
                src = orig if f == "app.py" else os.path.join(xp_dir, f)
                open(os.path.join(d, "v7", f), "wb").write(open(src, "rb").read())
            env = dict(os.environ, DB_PATH=path)
            subprocess.run([sys.executable, "-c", textwrap.dedent("""
                import sys; sys.path.insert(0,'.')
                import app
                with app.db() as c:
                    c.execute("INSERT INTO panels(name,url,username,pw,verify) VALUES('old','https://10.0.0.5:2053','u',?,0)",(app.enc('pw'),))
                    c.execute("INSERT INTO admins(username,pw) VALUES('legacy','h')")
                    c.execute("INSERT INTO clients(email,admin_id,volume,expiry,panel_id) VALUES('keep@x',1,5,0,1)")
                    c.execute("INSERT INTO audit(ts,actor,action,target,ip) VALUES(1,'owner','old_event','','1.1.1.1')")
            """)], cwd=os.path.join(d, "v7"), env=env, check=True)
            # Now start the NEW code on the same database.
            out = subprocess.run([sys.executable, "-c", textwrap.dedent("""
                import sys; sys.path.insert(0,%r)
                import app, json
                with app.db() as c:
                    print(json.dumps(dict(
                        clients=[tuple(r) for r in c.execute("SELECT email,volume FROM clients")],
                        panels=[tuple(r) for r in c.execute("SELECT name,verify FROM panels")],
                        audit=[tuple(r) for r in c.execute("SELECT action,outcome FROM audit")],
                        ver=c.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0],
                        dec=app.dec(c.execute("SELECT pw FROM panels").fetchone()[0]))))
            """ % xp_dir)], env=env, capture_output=True, text=True, check=True)
            res = json.loads(out.stdout.strip().splitlines()[-1])
            self.assertEqual(res["clients"], [["keep@x", 5.0]])
            self.assertEqual(res["panels"], [["old", 0]])          # existing panels are NOT silently changed
            self.assertEqual(res["audit"], [["old_event", 1]])
            self.assertEqual(res["ver"], 2)
            self.assertEqual(res["dec"], "pw")                      # stored credentials still decrypt
            self.assertTrue([f for f in os.listdir(d) if ".premigrate-" in f])


if __name__ == "__main__":
    unittest.main()


class SalesBotSubscriptionApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.token = "xpt_test_sales_bot_token_abcdefghijklmnopqrstuvwxyz"
        cls.client = xp.app.test_client()
        with xp.db() as c:
            c.execute("INSERT OR REPLACE INTO api_tokens(name,prefix,hash,created_at,enabled) VALUES(?,?,?,?,1)",
                      ("sales-bot-test", cls.token[:10], xp.hashlib.sha256(cls.token.encode()).hexdigest(), int(xp.time.time())))
            c.execute("INSERT OR REPLACE INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id,inbounds,sub_id,sub_token,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      ("bot-user-test", 0, 1, "00000000-0000-4000-8000-000000000001", 10, 1, 0, 1, "[1]", "sub-test", "real-sub-token-test", int(xp.time.time()*1000)))

    def headers(self):
        return {"X-API-Key": self.token}

    def test_sales_bot_can_ping_and_get_real_subscription_link(self):
        ping = self.client.get("/api/bot/ping", headers=self.headers())
        self.assertEqual(ping.status_code, 200, ping.get_json())
        sub = self.client.get("/api/clients/bot-user-test/sub?panel=1", headers=self.headers())
        self.assertEqual(sub.status_code, 200, sub.get_json())
        # public_base() reads the live request host; compute the expectation
        # inside a request context. The link prefers the upstream 3x-ui subId
        # ("sub-test") over the legacy sub_token ("real-sub-token-test").
        with xp.app.test_request_context("/", base_url="http://localhost"):
            self.assertEqual(sub.get_json()["link"], xp.public_base() + "/s/sub-test")

    def test_sales_bot_token_cannot_access_owner_data(self):
        r = self.client.get("/api/audit", headers=self.headers())
        self.assertEqual(r.status_code, 403)

    def test_subscription_lookup_without_token_is_unauthorized(self):
        r = xp.app.test_client().get("/api/clients/bot-user-test/sub?panel=1")
        self.assertEqual(r.status_code, 401)
