import json, os, subprocess, sys, tempfile, time, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import app as xp  # noqa: E402
import core  # noqa: E402
import totp2fa  # noqa: E402

PASSWORD = "test-owner-password-123"
ADMIN_PASSWORD = "Admin-Password-123!"


def post(c, url, body=None):
    return c.post(url, data=json.dumps(body or {}), content_type="application/json")


class Totp(unittest.TestCase):
    def setUp(self):
        xp.FAILS.clear()
        with xp.db() as c:
            totp2fa._table(c)
            c.execute("DELETE FROM totp")
            c.execute("DELETE FROM admins")
            c.execute("INSERT INTO admins(username,pw,active) VALUES(?,?,1)",
                      ("seller", xp.generate_password_hash(ADMIN_PASSWORD)))

    def client(self):
        return xp.app.test_client()

    def login(self, user="owner", password=PASSWORD, code=None):
        body = dict(username=user, password=password)
        if code is not None:
            body["code"] = code
        return post(self.client(), "/api/login", body)

    def enable(self, user="owner", password=PASSWORD):
        c = self.client()
        self.assertEqual(post(c, "/api/login", dict(username=user, password=password)).status_code, 200)
        secret = post(c, "/api/2fa/setup", dict(password=password)).get_json()["secret"]
        step = int(time.time()) // 30
        r = post(c, "/api/2fa/enable", dict(code=totp2fa.code_at(secret, step - 1)))
        self.assertEqual(r.status_code, 200, r.get_json())
        return c, secret, r.get_json()["recovery_codes"]

    def now_code(self, secret):
        return totp2fa.code_at(secret, int(time.time()) // 30)

    def test_rfc6238_vector(self):
        self.assertEqual(totp2fa.code_at("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", 59 // 30), "287082")

    def test_off_by_default_and_pending_setup_does_not_lock(self):
        c = self.client()
        post(c, "/api/login", dict(username="owner", password=PASSWORD))
        post(c, "/api/2fa/setup", dict(password=PASSWORD))
        self.assertEqual(self.login().status_code, 200)

    def test_owner_and_admin_need_a_code_and_it_works_once(self):
        for user, password in (("owner", PASSWORD), ("seller", ADMIN_PASSWORD)):
            _, secret, _ = self.enable(user, password)
            self.assertEqual(self.login(user, password).get_json()["code"], "totp_required")
            code = self.now_code(secret)
            self.assertEqual(self.login(user, password, code).status_code, 200)
            self.assertEqual(self.login(user, password, code).get_json()["code"], "totp_invalid")

    def test_wrong_password_does_not_reveal_2fa(self):
        self.enable()
        self.assertNotIn("code", self.login(password="wrong-password").get_json())

    def test_secret_and_recovery_codes_are_not_stored_plain(self):
        _, secret, codes = self.enable()
        row = totp2fa._row("owner")
        self.assertTrue(row["secret"].startswith("enc:"))
        self.assertNotIn(secret, row["secret"])
        self.assertEqual(core.dec(row["secret"]), secret)
        self.assertNotIn(codes[0].replace("-", ""), row["recovery"])

    def test_recovery_code_is_single_use(self):
        c, _, codes = self.enable()
        self.assertEqual(len(set(codes)), 10)
        self.assertEqual(self.login(code=codes[0].upper()).status_code, 200)
        self.assertEqual(self.login(code=codes[0]).status_code, 401)
        self.assertEqual(c.get("/api/2fa").get_json(), dict(enabled=True, recovery_left=9))

    def test_wrong_codes_hit_the_existing_rate_limit(self):
        _, secret, _ = self.enable()
        for _ in range(5):
            self.assertEqual(self.login(code="not-a-code").status_code, 401)
        self.assertEqual(self.login(code=self.now_code(secret)).status_code, 429)

    def test_disable_needs_password_and_code_and_never_returns_401(self):
        c, secret, codes = self.enable()
        self.assertEqual(post(c, "/api/2fa/disable", dict(password="nope", code=codes[0])).status_code, 400)
        self.assertEqual(post(c, "/api/2fa/disable", dict(password=PASSWORD, code="bad")).status_code, 400)
        self.assertEqual(post(c, "/api/2fa/disable", dict(password=PASSWORD, code=codes[0])).status_code, 200)
        self.assertEqual(self.login().status_code, 200)

    def test_requires_session(self):
        self.assertEqual(self.client().get("/api/2fa").status_code, 401)

    def test_undecryptable_secret_fails_closed(self):
        self.enable()
        with xp.db() as c:
            c.execute("UPDATE totp SET secret='enc:broken', last_step=0")
        empty_key_code = totp2fa.code_at("", int(time.time()) // 30)
        self.assertEqual(self.login(code=empty_key_code).status_code, 401)

    def test_cli_disables_by_username_even_after_rename(self):
        self.enable("seller", ADMIN_PASSWORD)
        with xp.db() as c:
            c.execute("UPDATE admins SET username='renamed'")
        run = lambda name: subprocess.run([sys.executable, os.path.join(HERE, "totp2fa.py"), "disable", name],
                                          env=dict(os.environ, DB_PATH=xp.DB), capture_output=True, text=True)
        self.assertEqual(run("nobody").returncode, 1)
        r = run("renamed")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.login("renamed", ADMIN_PASSWORD).status_code, 200)
