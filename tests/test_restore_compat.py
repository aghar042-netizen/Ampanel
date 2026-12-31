"""Regression tests for restoring a database written by the previous AMPanel line (schema v10)."""
import json, os, sqlite3, sys, tempfile, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import migrations  # noqa: E402

OWNER = {"username": "owner", "password": "test-owner-password-123"}
URL = "https://panel.example.com:35649/AbCdEf"


def req(c, method, url, body=None):
    return getattr(c, method)(url, data=json.dumps(body or {}), content_type="application/json")


class RestoreCompat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # other test modules may share this process/DB, so start from a clean slate
        with xp.db() as c:
            for t in ("panel_admin_groups", "clients", "panels", "admins"):
                c.execute(f"DELETE FROM {t}")
            cur = c.execute("INSERT INTO panels(name,url,username,pw,verify,token,sub_url,host) VALUES(?,?,?,?,?,?,?,?)",
                            ("main", URL, "owner", xp.enc("pw"), 1, xp.enc("tok"), "", "panel.example.com"))
            cls.pid = cur.lastrowid
            for n in ("taha", "sohail"):
                c.execute("INSERT INTO admins(username,pw,coef,active,account_type,permissions) VALUES(?,?,1.5,1,'admin','{}')",
                          (n, "scrypt:x"))
        cls.c = xp.app.test_client()
        assert req(cls.c, "post", "/api/login", OWNER).status_code == 200

    @classmethod
    def tearDownClass(cls):
        with xp.db() as c:
            for t in ("panel_admin_groups", "clients", "panels", "admins"):
                c.execute(f"DELETE FROM {t}")

    def test_existing_rows_are_listed(self):
        names = [a["username"] for a in self.c.get("/api/admins").get_json()]
        self.assertEqual(sorted(names), ["sohail", "taha"])
        panels = self.c.get("/api/panels").get_json()
        self.assertEqual([p["url"] for p in panels], [URL])

    def test_duplicate_panel_is_detected_even_with_case_and_slash(self):
        for variant in (URL, URL + "/", URL.replace("panel.example.com", "PANEL.example.com")):
            r = req(self.c, "post", "/api/panels", {"url": variant, "username": "u", "password": "p"})
            self.assertEqual(r.status_code, 409, variant)
            self.assertEqual(r.get_json()["existing_id"], self.pid)

    def test_storage_check_reports_database_and_credentials(self):
        j = self.c.get("/api/storage-check").get_json()
        self.assertEqual(j["db_path"], xp.DB)
        self.assertEqual((j["panels"], j["admins"]), (1, 2))
        self.assertTrue(j["panel_credentials_ok"])

    def test_wrong_key_is_reported_not_hidden(self):
        with xp.db() as c:
            c.execute("UPDATE panels SET pw='enc:gAAAAABnotavalidtoken' WHERE id=?", (self.pid,))
        try:
            j = self.c.get("/api/storage-check").get_json()
            self.assertFalse(j["panel_credentials_ok"])
            self.assertEqual(self.c.get("/api/panels").status_code, 200)  # still listed
        finally:
            with xp.db() as c:
                c.execute("UPDATE panels SET pw=? WHERE id=?", (xp.enc("pw"), self.pid))


class MigrationV10(unittest.TestCase):
    def test_v10_database_is_untouched(self):
        d = tempfile.TemporaryDirectory(); p = os.path.join(d.name, "panel.db")
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE panels(id INTEGER PRIMARY KEY, name TEXT)")
        c.execute("INSERT INTO panels VALUES(1,'main')")
        c.execute("CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at INTEGER NOT NULL)")
        for v in range(1, 11):
            c.execute("INSERT INTO schema_migrations VALUES(?,?,0)", (v, f"m{v}"))
        c.commit(); c.close()
        # Only the additive migrations after version 10 are applied; existing rows stay as they were.
        self.assertEqual(migrations.run(p), [11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21])
        self.assertEqual(len([f for f in os.listdir(d.name) if "premigrate" in f]), 1)
        self.assertEqual(sqlite3.connect(p).execute("SELECT name FROM panels").fetchall(), [("main",)])
        self.assertEqual(migrations.run(p), [])
        self.assertEqual([m[0] for m in migrations.MIGRATIONS][-11:], [11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21])
        d.cleanup()


if __name__ == "__main__":
    unittest.main()
