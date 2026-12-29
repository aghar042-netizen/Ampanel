"""Client rename (propagated to 3x-ui) + inbounds that are OFF in 3x-ui are hidden in AMPanel."""
import os, sys, json, tempfile, unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "rename.db")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp  # noqa: E402


class Resp:
    def __init__(self, body, status=200):
        self._b, self.status_code, self.ok = body, status, status < 400

    def json(self):
        return self._b


class FakeXui:
    """Minimal 3x-ui: two inbounds (one disabled) and a per-inbound client list (classic API)."""
    def __init__(self, modern=False):
        self.modern = modern
        self.ibs = [
            {"id": 1, "remark": "on-ib", "protocol": "vless", "port": 443, "enable": True,
             "settings": json.dumps({"clients": [{"id": "uuid-1", "email": "alice", "enable": True, "totalGB": 0, "expiryTime": 0},
                                                 {"id": "uuid-2", "email": "bob", "enable": True, "totalGB": 0, "expiryTime": 0}]}),
             "clientStats": [{"email": "alice", "up": 5, "down": 7, "enable": True}, {"email": "bob", "up": 0, "down": 0, "enable": True}]},
            {"id": 2, "remark": "off-ib", "protocol": "vless", "port": 444, "enable": False,
             "settings": json.dumps({"clients": [{"id": "uuid-1", "email": "alice", "enable": True, "totalGB": 0, "expiryTime": 0}]}),
             "clientStats": [{"email": "alice", "up": 5, "down": 7, "enable": True}]},
        ]
        self.calls = []

    def _rename_everywhere(self, old, new):
        for ib in self.ibs:
            s = json.loads(ib["settings"])
            for c in s["clients"]:
                if c["email"] == old:
                    c["email"] = new
            ib["settings"] = json.dumps(s)
            for st in ib["clientStats"]:
                if st["email"] == old:
                    st["email"] = new

    def __call__(self, p, method, path, **kw):
        self.calls.append((method, path))
        if path == "/panel/api/inbounds/list":
            return Resp({"success": True, "obj": self.ibs})
        if path == "/panel/api/clients/list" and not self.modern:
            raise xp.XNotFound("nf")
        if path == "/panel/api/clients/list":
            seen = {}
            for ib in self.ibs:
                for c in json.loads(ib["settings"])["clients"]:
                    o = seen.setdefault(c["email"], dict(c, inboundIds=[]))
                    o["inboundIds"].append(ib["id"])
            return Resp({"success": True, "obj": list(seen.values())})
        if path.startswith("/panel/api/clients/get/"):
            from urllib.parse import unquote
            em = unquote(path.rsplit("/", 1)[1])
            for ib in self.ibs:
                for c in json.loads(ib["settings"])["clients"]:
                    if c["email"] == em:
                        return Resp({"success": True, "obj": c})
            return Resp({"success": True, "obj": None})
        if path.startswith("/panel/api/clients/update/"):
            from urllib.parse import unquote
            old = unquote(path.rsplit("/", 1)[1])
            new = (kw.get("json") or {}).get("email")
            self._rename_everywhere(old, new)
            return Resp({"success": True})
        if path.startswith("/panel/api/inbounds/updateClient/"):
            cl = json.loads(kw["data"]["settings"])["clients"][0]
            old = next(c["email"] for c in json.loads(self.ibs[0]["settings"])["clients"] if c["id"] == cl["id"])
            self._rename_everywhere(old, cl["email"])
            return Resp({"success": True})
        raise AssertionError("unexpected 3x-ui call " + method + " " + path)


def owner_client():
    c = xp.app.test_client()
    r = c.post("/api/login", data=json.dumps({"username": os.environ["OWNER_USER"], "password": os.environ["OWNER_PASS"]}),
               content_type="application/json")
    assert r.status_code == 200, r.get_json()
    return c


class RenameAndDisabledInbounds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with xp.db() as c:
            c.execute("INSERT INTO panels(id,name,url,username,pw,verify,token,sub_url,host) VALUES(1,'main','http://x','u',?, 0,'','','')",
                      (xp.enc("p"),))
            for em, ib in (("alice", 1), ("bob", 1)):
                c.execute("INSERT INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id,inbounds,sub_id,sub_token) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          (em, 0, ib, "u-" + em, 0, 1, 0, 1, json.dumps([1, 2] if em == "alice" else [1]), "sub-" + em, "tok-" + em))
            c.execute("INSERT INTO sales_payments(ts,amount_toman,kind,client_email,admin_id,panel_id,created_at) VALUES(1,1000,'sale','alice',0,1,1)")
            c.execute("INSERT INTO admin_usage_state(panel_id,email,admin_id,last_up,last_down,last_seen) VALUES(1,'alice',0,5,7,1)")

    def setUp(self):
        xp.IBC.clear(); xp.CLC.clear(); xp.MODE.clear()
        xp.SYNC._snaps.clear()

    def _run(self, modern):
        fake = FakeXui(modern=modern)
        with mock.patch.object(xp, "xui", fake):
            c = owner_client()
            # disabled inbound is not offered for selection
            lst = c.get("/api/inbounds?panel=1").get_json()
            self.assertEqual([i["id"] for i in lst], [1])
            # snapshot flags it, clients list hides it
            snap = xp._panel_fetch(1)
            self.assertEqual(snap["disabled_inbounds"], [2])
            # rename
            r = c.post("/api/clients/alice/rename", data=json.dumps({"name": "alice-new"}), content_type="application/json")
            self.assertEqual(r.status_code, 200, r.get_json())
            emails = [json.loads(i["settings"])["clients"][0]["email"] for i in fake.ibs]
            self.assertEqual(emails, ["alice-new", "alice-new"])          # renamed in the main panel (all inbounds)
            with xp.db() as d:
                self.assertTrue(d.execute("SELECT 1 FROM clients WHERE email='alice-new'").fetchone())
                self.assertFalse(d.execute("SELECT 1 FROM clients WHERE email='alice'").fetchone())
                self.assertEqual(d.execute("SELECT client_email FROM sales_payments").fetchone()[0], "alice-new")
                self.assertEqual(d.execute("SELECT email FROM admin_usage_state").fetchone()[0], "alice-new")
            # conflicts / validation
            r = c.post("/api/clients/alice-new/rename", data=json.dumps({"name": "BOB"}), content_type="application/json")
            self.assertEqual(r.status_code, 409)
            r = c.post("/api/clients/alice-new/rename", data=json.dumps({"name": "a/b"}), content_type="application/json")
            self.assertEqual(r.status_code, 400)
            # put the fixtures back for the next mode
            r = c.post("/api/clients/alice-new/rename", data=json.dumps({"name": "alice"}), content_type="application/json")
            self.assertEqual(r.status_code, 200, r.get_json())

    def test_classic_api(self):
        self._run(modern=False)

    def test_modern_api(self):
        self._run(modern=True)

    def test_clients_list_hides_disabled_inbound(self):
        fake = FakeXui()
        with mock.patch.object(xp, "xui", fake):
            snap = xp._panel_fetch(1)
            xp.SYNC._snaps[1] = dict(xp.panelsync._empty(1), status="connected", clients=snap["clients"],
                                     inbound_names=snap["inbound_names"], disabled_inbounds=snap["disabled_inbounds"],
                                     online=[], last_sync=__import__("time").time())
            with mock.patch.object(xp.SYNC, "ensure",
                                   side_effect=lambda pid: xp.SYNC._snaps.get(pid)
                                   or xp.panelsync._empty(pid)):   # tolerate leaked panels from earlier modules
                rows = {r["email"]: r for r in owner_client().get("/api/clients").get_json()}
        self.assertEqual(rows["alice"]["inbound_count"], 1)
        self.assertEqual(rows["alice"]["inbound_names"], ["on-ib"])


if __name__ == "__main__":
    unittest.main()
