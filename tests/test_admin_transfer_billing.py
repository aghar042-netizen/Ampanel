"""Owner moves a client between admins / back to owner; admin password policy; admin coefficient."""
import os, sys, tempfile, time, unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ.setdefault("DB_PATH", os.path.join(_TMP.name, "transfer-panel.db"))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp  # noqa: E402

PID = 78
EMAIL = "xfer-client"


class TransferBillingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with xp.db() as c:
            for aid, name in ((9201, "xfer-a"), (9202, "xfer-b")):
                c.execute("INSERT OR REPLACE INTO admins(id,username,pw,volume,active,coef,can_set_client_coef) "
                          "VALUES(?,?, 'x', 100, 1, 1, 1)", (aid, name))

    def setUp(self):
        self.counters = {"up": 0, "down": 0}
        with xp.db() as c:
            c.execute("DELETE FROM admin_usage_state WHERE email=?", (EMAIL,))
            c.execute("DELETE FROM admin_usage_ledger WHERE email=?", (EMAIL,))
            c.execute("DELETE FROM admin_credit_log WHERE admin_id IN (9201,9202)")
            c.execute("DELETE FROM clients WHERE email=?", (EMAIL,))
            c.execute("UPDATE admins SET volume=100 WHERE id IN (9201,9202)")
            c.execute("INSERT INTO clients(email,admin_id,panel_id,inbound,volume,coef) VALUES(?,0,?,701,10,1)", (EMAIL, PID))
        self.patch = mock.patch.object(xp, "_single_client_snapshot", lambda p, e: self.snap())
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def snap(self):
        return {"status": "connected", "stale": False, "last_sync": time.time(),
                "clients": {EMAIL: dict(self.counters)}}

    def balance(self, aid):
        with xp.db() as c:
            return float(c.execute("SELECT volume FROM admins WHERE id=?", (aid,)).fetchone()[0])

    def move(self, old, new):
        """What clients_edit does: save the new admin, then transfer billing under the usage lock."""
        with xp.db() as c:
            c.execute("UPDATE clients SET admin_id=? WHERE email=?", (new, EMAIL))
        with xp._usage_account_lock:
            touched = xp._transfer_client_billing(PID, EMAIL, old, new, set())
        return touched

    def test_consumed_traffic_is_charged_when_given_to_admin(self):
        self.counters = {"up": 0, "down": 5 * xp.GB}      # used 5 GB while owned by nobody
        xp._account_panel_usage(PID, self.snap())            # poller baseline while unowned
        self.move(0, 9201)
        self.assertAlmostEqual(self.balance(9201), 95.0)

    def test_moving_between_admins_refunds_old_and_charges_new(self):
        self.counters = {"up": 0, "down": 5 * xp.GB}
        self.move(0, 9201)
        self.counters = {"up": 0, "down": 7 * xp.GB}       # 2 GB more while with admin A
        xp._account_panel_usage(PID, self.snap())
        self.assertAlmostEqual(self.balance(9201), 93.0)
        self.move(9201, 9202)
        self.assertAlmostEqual(self.balance(9201), 100.0)   # A gets everything back
        self.assertAlmostEqual(self.balance(9202), 93.0)    # B pays the full 7 GB

    def test_returning_client_to_owner_refunds_admin(self):
        self.counters = {"up": 0, "down": 4 * xp.GB}
        self.move(0, 9201)
        self.assertAlmostEqual(self.balance(9201), 96.0)
        self.move(9201, 0)
        self.assertAlmostEqual(self.balance(9201), 100.0)
        self.assertAlmostEqual(self.balance(9202), 100.0)

    def test_later_traffic_is_charged_once_and_not_double_counted(self):
        self.counters = {"up": 0, "down": 3 * xp.GB}
        self.move(0, 9201)
        xp._account_panel_usage(PID, self.snap())           # same counters again
        self.assertAlmostEqual(self.balance(9201), 97.0)
        self.counters = {"up": 1 * xp.GB, "down": 3 * xp.GB}
        xp._account_panel_usage(PID, self.snap())
        self.assertAlmostEqual(self.balance(9201), 96.0)

    def test_client_coefficient_multiplies_the_charge(self):
        with xp.db() as c:
            c.execute("UPDATE clients SET coef=2 WHERE email=?", (EMAIL,))
        self.counters = {"up": 0, "down": 5 * xp.GB}
        self.move(0, 9201)
        self.assertAlmostEqual(self.balance(9201), 90.0)    # 5 GB real x coefficient 2

    def test_credit_shortfall_is_unfunded_not_negative(self):
        with xp.db() as c:
            c.execute("UPDATE admins SET volume=3 WHERE id=9201")
        self.counters = {"up": 0, "down": 5 * xp.GB}
        self.move(0, 9201)
        self.assertAlmostEqual(self.balance(9201), 0.0)
        with xp.db() as c:
            un = float(c.execute("SELECT COALESCE(SUM(unfunded_gb),0) FROM admin_usage_ledger "
                                 "WHERE admin_id=9201 AND lower(email)=lower(?)", (EMAIL,)).fetchone()[0])
        self.assertAlmostEqual(un, 2.0)


class PasswordPolicyTests(unittest.TestCase):
    def test_valid_password(self):
        self.assertIsNone(xp.password_policy_error("AB!cdefg1"))
        self.assertIsNone(xp.password_policy_error("XY$zzzzz9"))

    def test_each_rule_is_enforced(self):
        self.assertIsNotNone(xp.password_policy_error("Ab!c1"))             # too short
        self.assertIsNotNone(xp.password_policy_error("Abcdefg1!"))         # only 1 uppercase
        self.assertIsNotNone(xp.password_policy_error("ABCDEFG1!"))         # no lowercase
        self.assertIsNotNone(xp.password_policy_error("ABcdefgh!"))         # no digit
        self.assertIsNotNone(xp.password_policy_error("ABcdefg12"))         # no !@#$ symbol
        self.assertIsNotNone(xp.password_policy_error("ABcdefg1%"))         # % is not in the allowed set

    def test_error_lists_what_is_missing(self):
        msg = xp.password_policy_error("abc")
        self.assertIn("۸ کاراکتر", msg)
        self.assertIn("۲ حرف بزرگ", msg)
        self.assertIn("عدد", msg)
        self.assertIn("!", msg)


class AdminCoefficientTests(unittest.TestCase):
    def test_admin_coefficient_is_pushed_to_its_clients(self):
        with xp.db() as c:
            c.execute("INSERT OR REPLACE INTO admins(id,username,pw,volume,active,coef,can_set_client_coef) VALUES(9203,'xfer-c','x',100,1,2,0)")
            c.execute("DELETE FROM clients WHERE email='xfer-coef'")
            c.execute("INSERT INTO clients(email,admin_id,panel_id,inbound,volume,coef) VALUES('xfer-coef',9203,?,702,10,1)", (PID,))
        pushed = []
        with mock.patch.object(xp, "panel_row", lambda pid: {"id": pid}), \
             mock.patch.object(xp, "push_client", lambda p, email, ib, **kw: pushed.append((email, kw["totalGB"]))):
            out = xp._apply_admin_coef_to_clients(9203, 2.0)
        self.assertEqual(out["updated"], 1)
        self.assertEqual(pushed, [("xfer-coef", xp._effective_quota_bytes(10, 2.0))])
        with xp.db() as c:
            self.assertEqual(float(c.execute("SELECT coef FROM clients WHERE email='xfer-coef'").fetchone()[0]), 2.0)


if __name__ == "__main__":
    unittest.main()


class OwnerEndpointTransferTests(unittest.TestCase):
    """Through the real HTTP endpoints: PUT /api/clients/<email> (owner moves the client) and
    PUT /api/admins/<id> (password policy, credit set through the logged endpoint)."""

    @classmethod
    def setUpClass(cls):
        with xp.db() as c:
            c.execute("INSERT OR IGNORE INTO panels(id,name,url,username,pw) VALUES(?,'ep-panel','http://ep.invalid','u','p')", (PID,))
            for aid in (9211, 9212):
                c.execute("INSERT OR REPLACE INTO admins(id,username,pw,volume,active,coef,can_set_client_coef) "
                          "VALUES(?,?,'x',100,1,1,0)", (aid, f"ep-admin-{aid}"))
            c.execute("INSERT OR REPLACE INTO admins(id,username,pw,volume,active,coef,can_set_client_coef) "
                      "VALUES(9213,'ep-admin-9213','x',100,1,3,0)")
            c.execute("DELETE FROM clients WHERE email='ep-client'")
            c.execute("INSERT INTO clients(email,admin_id,panel_id,inbound,volume,coef,uid,expiry,inbounds,sub_id,sub_token) "
                      "VALUES('ep-client',0,?,703,10,1,'uid-ep',0,'[703]','sub-ep','tok-ep')", (PID,))
        cls.owner = xp.app.test_client()
        with cls.owner.session_transaction() as s:
            s["u"] = {"role": "owner", "id": 1, "name": "owner"}

    def setUp(self):
        self.counters = {"up": 0, "down": 4 * xp.GB}
        with xp.db() as c:
            c.execute("DELETE FROM admin_usage_state WHERE email='ep-client'")
            c.execute("DELETE FROM admin_usage_ledger WHERE email='ep-client'")
            c.execute("UPDATE clients SET admin_id=0, coef=1 WHERE email='ep-client'")
            c.execute("UPDATE admins SET volume=100 WHERE id IN (9211,9212,9213)")
        panel = {"id": PID, "name": "ep-panel", "ptype": "xui"}
        patches = [
            mock.patch.object(xp, "panel_row", lambda pid: panel),
            mock.patch.object(xp, "push_client", lambda *a, **k: None),
            mock.patch.object(xp, "modern", lambda p: True),
            mock.patch.object(xp, "_created_client_state", lambda *a, **k: (False, 0)),
            mock.patch.object(xp, "_mp_fanout", lambda *a, **k: {}),
            mock.patch.object(xp, "_mp_binding_status", lambda *a, **k: None),
            mock.patch.object(xp, "_single_client_snapshot", lambda p, e: self.snap()),
        ]
        for p in patches:
            p.start(); self.addCleanup(p.stop)

    def snap(self):
        return {"status": "connected", "stale": False, "last_sync": time.time(),
                "clients": {"ep-client": dict(self.counters)}}

    def balance(self, aid):
        with xp.db() as c:
            return float(c.execute("SELECT volume FROM admins WHERE id=?", (aid,)).fetchone()[0])

    def put_client(self, **body):
        return self.owner.put("/api/clients/ep-client", json=dict(panel=PID, volume=10, coef=1, enable=True, **body))

    def test_owner_gives_client_to_admin_through_endpoint(self):
        self.counters = {"up": 0, "down": 4 * xp.GB}
        r = self.put_client(admin_id=9211)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertAlmostEqual(self.balance(9211), 96.0)

    def test_endpoint_moves_client_between_admins_and_coefficient_follows_target(self):
        self.counters = {"up": 0, "down": 4 * xp.GB}
        self.put_client(admin_id=9211)
        self.counters = {"up": 0, "down": 6 * xp.GB}
        r = self.put_client(admin_id=9213)                 # 9213 may not set its own coef: coef = 3
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertAlmostEqual(self.balance(9211), 100.0)  # A refunded
        self.assertAlmostEqual(self.balance(9213), 100.0 - 6 * 3)  # B: 6 GB real x its coefficient 3
        with xp.db() as c:
            self.assertEqual(float(c.execute("SELECT coef FROM clients WHERE email='ep-client'").fetchone()[0]), 3.0)

    def test_endpoint_returns_client_to_owner_refunds_admin(self):
        self.counters = {"up": 0, "down": 4 * xp.GB}
        self.put_client(admin_id=9211)
        r = self.put_client(admin_id=0)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertAlmostEqual(self.balance(9211), 100.0)

    def test_admin_password_policy_is_enforced_on_update(self):
        weak = self.owner.put("/api/admins/9211", json={"password": "weakpass", "max_clients": 0, "coef": 1})
        self.assertEqual(weak.status_code, 400)
        self.assertIn("حداقل ۲ حرف بزرگ", weak.get_json()["error"])
        ok = self.owner.put("/api/admins/9211", json={"password": "Strong-Pass-1!", "max_clients": 0, "coef": 1})
        self.assertEqual(ok.status_code, 200, ok.get_json())
        from werkzeug.security import check_password_hash
        with xp.db() as c:
            pw = c.execute("SELECT pw FROM admins WHERE id=9211").fetchone()[0]
        self.assertTrue(check_password_hash(pw, "Strong-Pass-1!"))

    def test_admin_credit_set_is_logged_and_applied(self):
        r = self.owner.post("/api/admins/9212/credit", json={"mode": "set", "amount_gb": 42, "note": "t"})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertAlmostEqual(self.balance(9212), 42.0)


class AdminDeleteMovesClientsTests(OwnerEndpointTransferTests):
    """Deleting an administrator hands its clients to the owner and settles the credit."""

    def test_deleting_admin_moves_clients_to_owner_and_refunds_it(self):
        with xp.db() as c:
            c.execute("INSERT OR REPLACE INTO admins(id,username,pw,volume,active,coef,can_set_client_coef) "
                      "VALUES(9215,'ep-admin-9215','x',100,1,1,0)")
        self.counters = {"up": 0, "down": 4 * xp.GB}
        self.assertEqual(self.put_client(admin_id=9215).status_code, 200)
        self.assertAlmostEqual(self.balance(9215), 96.0)

        r = self.owner.delete("/api/admins/9215", content_type="application/json")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["moved"], 1)

        with xp.db() as c:
            self.assertIsNone(c.execute("SELECT id FROM admins WHERE id=9215").fetchone())
            owner_of = c.execute("SELECT admin_id FROM clients WHERE email='ep-client'").fetchone()[0]
            hist = c.execute("SELECT old_admin_id,new_admin_id FROM client_admin_history "
                             "WHERE email='ep-client' AND old_admin_id=9215 AND new_admin_id=0").fetchone()
            net = c.execute("SELECT COALESCE(SUM(charged_gb),0) FROM admin_usage_ledger "
                            "WHERE admin_id=9215 AND lower(email)='ep-client'").fetchone()[0]
        self.assertEqual(owner_of, 0)
        self.assertIsNotNone(hist)
        self.assertAlmostEqual(float(net), 0.0)

    def test_deleting_admin_with_no_clients_still_works(self):
        with xp.db() as c:
            c.execute("INSERT OR REPLACE INTO admins(id,username,pw,volume,active,coef,can_set_client_coef) "
                      "VALUES(9216,'ep-admin-9216','x',10,1,1,0)")
        r = self.owner.delete("/api/admins/9216", content_type="application/json")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["moved"], 0)
