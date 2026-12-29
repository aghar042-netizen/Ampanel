"""Owner admin list uses the usage ledger; manual credit add / subtract / set with a log."""
import os, sys, tempfile, time, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "credit.db")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp  # noqa: E402

GB = 1024 ** 3
AID = 9301


class AdminCreditTests(unittest.TestCase):
    def setUp(self):
        with xp.db() as c:
            c.execute("DELETE FROM admin_usage_ledger"); c.execute("DELETE FROM admin_credit_log")
            c.execute("DELETE FROM admins WHERE id=?", (AID,))
            c.execute("INSERT INTO admins(id,username,pw,volume,active,coef) VALUES(?,?,?,?,1,1.5)", (AID, "cred-admin", "x", 40.0))

    def tearDown(self):
        with xp.db() as c:
            c.execute("DELETE FROM admin_usage_ledger"); c.execute("DELETE FROM admin_credit_log"); c.execute("DELETE FROM admins WHERE id=?", (AID,))

    def client(self, role="owner", uid=1):
        c = xp.app.test_client()
        with c.session_transaction() as s:
            s["u"] = {"role": role, "id": uid, "name": "owner" if role == "owner" else "t"}
        return c

    def row(self):
        return next(x for x in self.client().get("/api/admins").get_json() if x["id"] == AID)

    def test_list_numbers_come_from_the_ledger(self):
        now = int(time.time())
        with xp.db() as c:   # 10 GB real traffic, coefficient 1.5 -> 15 GB billed, 15 charged, 2 beyond the credit
            c.execute("INSERT INTO admin_usage_ledger(event_key,ts,admin_id,email,panel_id,delta_bytes,used_gb,charged_gb,unfunded_gb,billable_gb,up_bytes,down_bytes) VALUES('c1',?,?,'e',1,?,10,15,2,17,0,?)",
                      (now, AID, 10 * GB, 10 * GB))
        r = self.row()
        self.assertAlmostEqual(r["remaining_gb"], 40.0)
        self.assertAlmostEqual(r["charged_gb"], 15.0)
        self.assertAlmostEqual(r["unfunded_gb"], 2.0)
        self.assertAlmostEqual(r["used_gb"], 17.0)
        self.assertAlmostEqual(r["raw_gb"], 10.0)
        self.assertAlmostEqual(r["total_gb"], 55.0)      # credit left + credit already spent
        self.assertAlmostEqual(r["week_gb"], 17.0)

    def test_add_subtract_set_and_log(self):
        cl = self.client()
        j = cl.post(f"/api/admins/{AID}/credit", json={"mode": "add", "amount_gb": 10, "note": "cash"}).get_json()
        self.assertEqual((j["before"], j["after"]), (40.0, 50.0))
        j = cl.post(f"/api/admins/{AID}/credit", json={"mode": "sub", "amount_gb": 5}).get_json()
        self.assertEqual(j["after"], 45.0)
        j = cl.post(f"/api/admins/{AID}/credit", json={"mode": "set", "amount_gb": 7.5}).get_json()
        self.assertEqual(j["after"], 7.5)
        self.assertAlmostEqual(self.row()["remaining_gb"], 7.5)
        log = cl.get(f"/api/admins/{AID}/credit-log").get_json()
        self.assertEqual([x["kind"] for x in log], ["manual_set", "manual_sub", "manual_add"])
        self.assertEqual(log[2]["note"], "cash")
        self.assertAlmostEqual(self.row()["adjusted_gb"], 7.5 - 40.0)

    def test_validation(self):
        cl = self.client()
        p = f"/api/admins/{AID}/credit"
        self.assertEqual(cl.post(p, json={"mode": "sub", "amount_gb": 41}).status_code, 400)      # more than left
        self.assertEqual(cl.post(p, json={"mode": "add", "amount_gb": 0}).status_code, 400)
        self.assertEqual(cl.post(p, json={"mode": "add", "amount_gb": -3}).status_code, 400)
        self.assertEqual(cl.post(p, json={"mode": "add", "amount_gb": "abc"}).status_code, 400)
        self.assertEqual(cl.post(p, json={"mode": "add", "amount_gb": "nan"}).status_code, 400)
        self.assertEqual(cl.post(p, json={"mode": "zzz", "amount_gb": 1}).status_code, 400)
        self.assertEqual(cl.post("/api/admins/999999/credit", json={"mode": "add", "amount_gb": 1}).status_code, 404)
        self.assertAlmostEqual(self.row()["remaining_gb"], 40.0)

    def test_owner_only(self):
        a = self.client("admin", AID)
        with xp.db() as c:
            row = c.execute("SELECT pw FROM admins WHERE id=?", (AID,)).fetchone()
        with a.session_transaction() as s:
            s["u"] = {"role": "admin", "id": AID, "name": "cred-admin", "v": xp.pwv(row["pw"])}
        self.assertNotEqual(a.post(f"/api/admins/{AID}/credit", json={"mode": "add", "amount_gb": 5}).status_code, 200)
        self.assertNotEqual(a.get(f"/api/admins/{AID}/credit-log").status_code, 200)
        self.assertAlmostEqual(self.row()["remaining_gb"], 40.0)


if __name__ == "__main__":
    unittest.main()
