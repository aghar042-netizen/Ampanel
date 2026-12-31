"""Reset-traffic button: zeroes the client's counters but never deducts admin credit."""
import os, sys, tempfile, time, unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "reset.db")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp  # noqa: E402

GB = 1024 ** 3
AID, PID, EMAIL = 9401, 9411, "reset-me"


class _Resp:
    def __init__(self, data): self._d = data
    def json(self): return self._d


class ClientTrafficResetTests(unittest.TestCase):
    def setUp(self):
        with xp.db() as c:
            for t in ("admin_usage_ledger", "admin_usage_state"):
                c.execute(f"DELETE FROM {t}")
            c.execute("DELETE FROM clients WHERE email=?", (EMAIL,))
            c.execute("DELETE FROM admins WHERE id=?", (AID,))
            c.execute("DELETE FROM panels WHERE id=?", (PID,))
            c.execute("INSERT INTO admins(id,username,pw,volume,active,coef) VALUES(?,?,?,?,1,1)", (AID, "rt-admin", "x", 50.0))
            c.execute("INSERT INTO panels(id,name,url,username,pw) VALUES(?,?,?,?,?)", (PID, "p", "http://x", "u", "x"))
            c.execute("INSERT INTO clients(email,admin_id,inbound,panel_id,volume,coef) VALUES(?,?,?,?,?,1)", (EMAIL, AID, 3, PID, 10))
            c.execute("INSERT INTO admin_usage_state(panel_id,email,admin_id,last_up,last_down,last_seen,seq,snap_ts) VALUES(?,?,?,?,?,?,0,?)",
                      (PID, EMAIL, AID, 4 * GB, 6 * GB, 1, 100.0))

    def post(self, resp):
        cl = xp.app.test_client()
        with cl.session_transaction() as s:
            s["u"] = {"role": "owner", "id": 1, "name": "owner"}
        calls = []
        def fake(p, m, path, **kw):
            calls.append(path); return _Resp(resp)
        with mock.patch.object(xp, "xui", fake):
            r = cl.post(f"/api/clients/{EMAIL}/traffic/reset", json={"panel": PID})
        return r, calls

    def test_reset_zeroes_counters_and_does_not_charge(self):
        r, calls = self.post({"success": True})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertTrue(any("resetClientTraffic" in c for c in calls))
        with xp.db() as c:
            st = c.execute("SELECT last_up,last_down,snap_ts FROM admin_usage_state WHERE email=?", (EMAIL,)).fetchone()
            self.assertEqual((st["last_up"], st["last_down"]), (0, 0))
            self.assertGreater(st["snap_ts"], 100.0)
            self.assertEqual(c.execute("SELECT COUNT(*) n FROM admin_usage_ledger").fetchone()["n"], 0)
            self.assertAlmostEqual(c.execute("SELECT volume FROM admins WHERE id=?", (AID,)).fetchone()["volume"], 50.0)

    def test_stale_pre_reset_snapshot_is_never_billed(self):
        self.post({"success": True})
        stale = {"status": "connected", "last_sync": 150.0,   # older than the reset moment
                 "clients": {EMAIL: {"up": 4 * GB, "down": 6 * GB, "ibs": [3]}}}
        xp._account_panel_usage(PID, stale)
        with xp.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) n FROM admin_usage_ledger").fetchone()["n"], 0)
            self.assertAlmostEqual(c.execute("SELECT volume FROM admins WHERE id=?", (AID,)).fetchone()["volume"], 50.0)

    def test_panel_failure_changes_nothing(self):
        r, _ = self.post({"success": False, "msg": "nope"})
        self.assertEqual(r.status_code, 502)
        with xp.db() as c:
            st = c.execute("SELECT last_up FROM admin_usage_state WHERE email=?", (EMAIL,)).fetchone()
            self.assertEqual(st["last_up"], 4 * GB)

    def test_pasarguard_primary_uses_provider(self):
        with xp.db() as c:
            c.execute("UPDATE panels SET ptype='pasarguard' WHERE id=?", (PID,))
        try:
            provider = mock.Mock()
            provider.reset_user_traffic.return_value = True
            with mock.patch.object(xp.PM, "provider", return_value=provider):
                r, calls = self.post({"success": True})
            self.assertEqual(r.status_code, 200, r.get_json())
            self.assertEqual(calls, [])
            provider.reset_user_traffic.assert_called_once_with(EMAIL, "")
        finally:
            with xp.db() as c:
                c.execute("UPDATE panels SET ptype='xui' WHERE id=?", (PID,))

    def test_secondary_xui_fallback_uses_its_own_inbound(self):
        secondary = 9412
        try:
            with xp.db() as c:
                c.execute("INSERT INTO client_resource_bindings(email,panel_id,rtype,rid) VALUES(?,?,?,?)",
                          (EMAIL, secondary, "inbound", "7"))
            calls = []
            def fake(p, method, path, **kwargs):
                calls.append((path, kwargs))
                return _Resp({"success": "/inbounds/7/" in path})
            with mock.patch.object(xp, "xui", fake):
                self.assertTrue(xp._xui_prov_reset({"id": secondary}, EMAIL))
            self.assertEqual(calls[-1][0], f"/panel/api/inbounds/7/resetClientTraffic/{EMAIL}")
            self.assertEqual(calls[1][1]["json"]["inbound_id"], 7)
        finally:
            with xp.db() as c:
                c.execute("DELETE FROM client_resource_bindings WHERE email=? AND panel_id=?", (EMAIL, secondary))

    def test_partial_reset_is_not_reported_as_success(self):
        with mock.patch.object(xp, "_mp_fanout", return_value={9422: {"ok":False, "error":"failed"}}):
            r, _ = self.post({"success": True})
        self.assertEqual(r.status_code, 502)
        self.assertTrue(r.get_json()["partial"])
        with xp.db() as c:
            self.assertEqual(c.execute("SELECT last_up FROM admin_usage_state WHERE email=?", (EMAIL,)).fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
