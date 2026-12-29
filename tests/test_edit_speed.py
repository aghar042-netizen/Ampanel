"""Editing a client must not re-download the whole panel / wipe the login session."""
import os, sys, json, tempfile, unittest, gzip
from unittest import mock
from urllib.parse import unquote

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "speed.db")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp  # noqa: E402

GB = 1024 ** 3


class Resp:
    def __init__(self, body, status=200):
        self._b, self.status_code, self.ok = body, status, status < 400
    def json(self): return self._b


class Fake:
    def __init__(self, modern):
        self.modern, self.calls = modern, []
        self.client = {"id": "uuid-1", "email": "carol", "enable": True, "totalGB": 0, "expiryTime": 0}

    def ib(self):
        return {"id": 1, "remark": "ib", "protocol": "vless", "port": 443, "enable": True,
                "settings": json.dumps({"clients": [self.client]}),
                "clientStats": [{"email": "carol", "up": 1, "down": 2, "enable": True}]}

    def __call__(self, p, method, path, **kw):
        self.calls.append((method, path))
        if path == "/panel/api/inbounds/list":
            return Resp({"success": True, "obj": [self.ib()]})
        if path == "/panel/api/inbounds/get/1":
            return Resp({"success": True, "obj": self.ib()})
        if path == "/panel/api/clients/list":
            if not self.modern:
                raise xp.XNotFound("nf")
            return Resp({"success": True, "obj": [dict(self.client, inboundIds=[1])]})
        if path.startswith("/panel/api/clients/get/"):
            return Resp({"success": True, "obj": self.client})
        if path.startswith("/panel/api/clients/update/"):
            self.client.update({k: v for k, v in kw["json"].items() if k in ("totalGB", "expiryTime", "enable")})
            return Resp({"success": True})
        if path.startswith("/panel/api/inbounds/updateClient/"):
            self.client.update(json.loads(kw["data"]["settings"])["clients"][0])
            return Resp({"success": True})
        raise AssertionError("unexpected 3x-ui call " + method + " " + path)


def owner():
    c = xp.app.test_client()
    r = c.post("/api/login", data=json.dumps({"username": os.environ["OWNER_USER"], "password": os.environ["OWNER_PASS"]}),
               content_type="application/json")
    assert r.status_code == 200
    return c


class EditSpeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with xp.db() as c:
            c.execute("INSERT OR REPLACE INTO panels(id,name,url,username,pw,verify,token,sub_url,host) VALUES(7701,'speed-main','http://x','u',?,0,'','','')", (xp.enc("p"),))
            c.execute("DELETE FROM clients WHERE email='carol'")
            c.execute("INSERT INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id,inbounds,sub_id,sub_token) VALUES('carol',0,1,'uuid-1',0,1,0,7701,'[1]','s','t')")

    def setUp(self):
        xp.IBC.clear(); xp.CLC.clear(); xp.MODE.clear(); xp.SYNC._snaps.clear()

    def _edit(self, modern):
        fake = Fake(modern)
        cleared = []
        with mock.patch.object(xp, "xui", fake), mock.patch.object(xp, "_clear", side_effect=lambda p: cleared.append(1)):
            r = owner().put("/api/clients/carol", json={"panel": 7701, "volume": 20, "coef": 1})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(fake.client["totalGB"], 20 * GB)
        self.assertEqual(cleared, [], "session/cache wipe must not happen on a normal edit")
        return fake

    def test_modern_edit_never_downloads_whole_panel(self):
        fake = self._edit(True)
        lists = [c for c in fake.calls if c[1] == "/panel/api/inbounds/list"]
        self.assertEqual(lists, [])

    def test_legacy_edit_reads_single_inbound_only(self):
        fake = self._edit(False)
        self.assertFalse([c for c in fake.calls if c[1] == "/panel/api/inbounds/list"])
        self.assertTrue(any(c[1] == "/panel/api/inbounds/get/1" for c in fake.calls))

    def test_timeout_is_not_retried(self):
        calls = []
        def boom(p, m, path, **kw):
            calls.append(path); raise xp.XErr("Timeout: پنل پاسخ نداد")
        with mock.patch.object(xp, "xui", boom), self.assertRaises(xp.XErr):
            xp.push_client({"id": 7701, "name": "x"}, "carol", 1, totalGB=1)
        n_first = len(calls)
        calls.clear()
        with mock.patch.object(xp, "xui", boom), self.assertRaises(xp.XErr):
            xp.push_client({"id": 7701, "name": "x"}, "carol", 1, totalGB=1)
        self.assertEqual(len(calls), n_first)          # deterministic, and no second full attempt

    def test_read_timeouts_by_endpoint(self):
        self.assertGreater(xp._xui_read_timeout("/panel/api/inbounds/list"), xp._xui_read_timeout("/panel/api/inbounds/get/1"))

    def test_index_and_json_are_gzipped(self):
        c = xp.app.test_client()
        r = c.get("/", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(r.headers.get("Content-Encoding"), "gzip")
        self.assertIn(b"<html", gzip.decompress(r.data).lower())
        r2 = c.get("/", headers={"Accept-Encoding": "gzip", "If-None-Match": r.headers["ETag"]})
        self.assertEqual(r2.status_code, 304)
        r3 = c.get("/")
        self.assertIsNone(r3.headers.get("Content-Encoding"))


class TransportTests(unittest.TestCase):
    def test_write_timeout_is_longer_than_read(self):
        self.assertGreater(xp._xui_read_timeout("/panel/api/clients/update/x", "POST"),
                           xp._xui_read_timeout("/panel/api/clients/get/x", "GET"))

    def test_timeout_does_not_close_shared_session(self):
        import requests, time as _t
        class Sess:
            closed = False
            def request(self, *a, **k): raise requests.exceptions.ReadTimeout("slow")
            def close(self): Sess.closed = True
        ent = [Sess(), _t.time(), None]
        p = {"id": 7702, "name": "slow", "url": "http://x", "username": "u", "pw": xp.enc("p"), "token": "", "verify": 0}
        ent[2] = xp._sig(dict(p, pw=xp.dec(p["pw"])))
        xp.SESS[7702] = ent
        with self.assertRaises(xp.XErr) as cm:
            xp.xui(p, "POST", "/panel/api/clients/update/x", json={})
        self.assertFalse(Sess.closed)                       # other threads still use this session
        self.assertIn("Timeout", str(cm.exception))
        self.assertIn("/panel/api/clients/update/x", str(cm.exception))   # tells which call was slow
        xp.SESS.pop(7702, None)

    def test_write_applied_but_response_timed_out_counts_as_success(self):
        with xp.db() as c:
            c.execute("INSERT OR REPLACE INTO panels(id,name,url,username,pw,verify,token,sub_url,host) VALUES(7701,'speed-main','http://x','u',?,0,'','','')", (xp.enc("p"),))
        xp.IBC.clear(); xp.CLC.clear(); xp.MODE.clear()
        fake = Fake(True)
        def flaky(p, m, path, **kw):
            if path.startswith("/panel/api/clients/update/"):
                fake.client.update({k: v for k, v in kw["json"].items() if k in ("totalGB", "expiryTime", "enable")})
                raise xp.XErr("«main»: Timeout: پنل پاسخ نداد")
            return fake(p, m, path, **kw)
        with mock.patch.object(xp, "xui", flaky):
            xp.push_client({"id": 7701, "name": "main"}, "carol", 1, totalGB=5 * GB)
        self.assertEqual(fake.client["totalGB"], 5 * GB)


class SlowWriteTests(unittest.TestCase):
    """3x-ui accepts the update but answers after our fast write timeout."""
    P = {"id": 7701, "name": "main"}

    def setUp(self):
        with xp.db() as c:
            c.execute("INSERT OR REPLACE INTO panels(id,name,url,username,pw,verify,token,sub_url,host) VALUES(7701,'speed-main','http://x','u',?,0,'','','')", (xp.enc("p"),))
        xp.IBC.clear(); xp.CLC.clear(); xp.MODE.clear(); xp.SYNC._snaps.clear(); xp._RECON.clear()
        self._env = mock.patch.dict(os.environ, {"XUI_WRITE_CONFIRM_SECONDS": "0"})
        self._env.start()

    def tearDown(self):
        self._env.stop()

    def _slow(self, fake, apply):
        seen = {}
        def flaky(p, m, path, **kw):
            if path.startswith("/panel/api/clients/update/"):
                seen["fast"] = kw.get("_read_timeout")
                if apply:
                    fake.client.update({k: v for k, v in kw["json"].items() if k in ("totalGB", "expiryTime", "enable")})
                raise xp.XErr("«main»: Timeout: پنل پاسخ نداد")
            kw.pop("_read_timeout", None)
            return fake(p, m, path, **kw)
        return flaky, seen

    def test_click_never_waits_for_a_slow_panel(self):
        import time as _t
        fake = Fake(True)
        def slow(p, m, path, **kw):
            if path.startswith("/panel/api/clients/update/"):
                _t.sleep(1.5)                      # 3x-ui is slow to answer
            kw.pop("_read_timeout", None)
            return fake(p, m, path, **kw)
        with mock.patch.dict(os.environ, {"XUI_WRITE_WAIT": "0.2"}), mock.patch.object(xp, "xui", slow), \
                mock.patch.object(xp, "_reconcile_later"):
            t0 = _t.time()
            r = xp.push_client(self.P, "carol", 1, totalGB=5 * GB)
            took = _t.time() - t0
        self.assertEqual(r, "pending")
        self.assertLess(took, 1.0)
        _t.sleep(1.6)                              # the write itself still completes in the background
        self.assertEqual(fake.client["totalGB"], 5 * GB)

    def test_applied_but_slow_is_ok_not_pending(self):
        fake = Fake(True)
        flaky, _ = self._slow(fake, True)
        with mock.patch.object(xp, "xui", flaky):
            self.assertIsNone(xp.push_client(self.P, "carol", 1, totalGB=5 * GB))

    def test_not_yet_applied_is_delivered_as_pending_without_error(self):
        fake = Fake(True)
        flaky, _ = self._slow(fake, False)
        with mock.patch.object(xp, "xui", flaky), mock.patch.object(xp, "_reconcile_later") as rec:
            self.assertEqual(xp.push_client(self.P, "carol", 1, totalGB=5 * GB), "pending")
        rec.assert_called_once()

    def test_rename_timeout_is_never_pending(self):
        fake = Fake(True)
        flaky0, _ = self._slow(fake, False)
        def flaky(p, m, path, **kw):                       # the new name does not exist on the panel yet
            if path.endswith("/clients/get/carol2"):
                return Resp({"success": False})
            return flaky0(p, m, path, **kw)
        with mock.patch.object(xp, "xui", flaky), self.assertRaises(xp.XErr):
            xp.push_client(self.P, "carol", 1, rename_to="carol2")

    def test_endpoint_returns_200_pending_and_saves_db(self):
        with xp.db() as c:
            c.execute("DELETE FROM clients WHERE email='carol'")
            c.execute("INSERT INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id,inbounds,sub_id,sub_token) VALUES('carol',0,1,'uuid-1',0,1,0,7701,'[1]','s','t')")
        fake = Fake(True)
        flaky, _ = self._slow(fake, False)
        with mock.patch.object(xp, "xui", flaky), mock.patch.object(xp, "_reconcile_later"):
            r = owner().put("/api/clients/carol", json={"panel": 7701, "volume": 20, "coef": 1})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertTrue(r.get_json().get("pending"))
        with xp.db() as c:
            self.assertEqual(float(c.execute("SELECT volume FROM clients WHERE email='carol'").fetchone()[0]), 20.0)

    def test_slow_single_read_does_not_fall_back_to_full_list(self):
        calls = []
        def slow_get(p, m, path, **kw):
            calls.append(path)
            if path == "/panel/api/clients/list":
                return Resp({"success": True, "obj": []})
            raise xp.XErr("«main»: Timeout: پنل پاسخ نداد")
        with mock.patch.object(xp, "xui", slow_get), self.assertRaises(xp.XErr):
            xp.push_client(self.P, "carol", 1, totalGB=1)
        self.assertEqual([c for c in calls if c == "/panel/api/inbounds/list"], [])


class CreateTests(unittest.TestCase):
    """Creating a client must not wipe the session / download the whole panel, and must not undo itself
    just because the panel was slow to be re-read."""

    def setUp(self):
        with xp.db() as c:
            c.execute("INSERT OR REPLACE INTO panels(id,name,url,username,pw,verify,token,sub_url,host) VALUES(7701,'speed-main','http://x','u',?,0,'','','')", (xp.enc("p"),))
            c.execute("DELETE FROM clients WHERE email LIKE 'newbie%'")
        xp.IBC.clear(); xp.CLC.clear(); xp.MODE.clear(); xp.SYNC._snaps.clear()
        xp.MODE[7701] = True
        self.created, self.calls, self.deleted = {}, [], []

    def fake(self, add_timeout=False, get_timeout=False, wrong_total=False):
        def f(p, m, path, **kw):
            kw.pop("_read_timeout", None)
            self.calls.append((m, path))
            if path == "/panel/api/inbounds/get/1":
                return Resp({"success": True, "obj": {"id": 1, "remark": "ib", "protocol": "vmess", "port": 1, "settings": "{}"}})
            if path == "/panel/api/clients/add":
                cl = dict(kw["json"]["client"])
                if wrong_total:
                    cl["totalGB"] = 1
                self.created[cl["email"]] = cl
                if add_timeout:
                    raise xp.XErr("«main»: Timeout: پنل پاسخ نداد")
                return Resp({"success": True})
            if path.startswith("/panel/api/clients/get/"):
                if get_timeout:
                    raise xp.XErr("«main»: Timeout: پنل پاسخ نداد")
                em = path.rsplit("/", 1)[1]
                if em in self.created:
                    return Resp({"success": True, "obj": self.created[em]})
                return Resp({"success": False})
            if path.startswith("/panel/api/clients/del/"):
                self.deleted.append(path.rsplit("/", 1)[1]); self.created.pop(path.rsplit("/", 1)[1], None)
                return Resp({"success": True})
            raise AssertionError("unexpected 3x-ui call " + m + " " + path)
        return f

    def _create(self, name, **kw):
        cleared = []
        with mock.patch.object(xp, "xui", self.fake(**kw)), mock.patch.object(xp, "_clear", side_effect=lambda p: cleared.append(1)):
            r = owner().post("/api/clients", json={"name": name, "volume": 10, "days": 30, "inbounds": [1], "panel": 7701})
        return r, cleared

    def test_create_is_light(self):
        r, cleared = self._create("newbie1")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(cleared, [])
        paths = [c[1] for c in self.calls]
        self.assertNotIn("/panel/api/inbounds/list", paths)
        self.assertNotIn("/panel/api/clients/list", paths)

    def test_slow_panel_create_answers_fast_and_finishes_in_background(self):
        import time as _t
        inner = self.fake()
        def slow(p, m, path, **kw):
            if path == "/panel/api/clients/add":
                _t.sleep(1.5)
            return inner(p, m, path, **kw)
        with mock.patch.dict(os.environ, {"XUI_WRITE_WAIT": "0.2"}), mock.patch.object(xp, "xui", slow):
            t0 = _t.time()
            r = owner().post("/api/clients", json={"name": "newbie5", "volume": 10, "days": 30, "inbounds": [1], "panel": 7701})
            took = _t.time() - t0
            self.assertEqual(r.status_code, 200, r.get_json())
            self.assertTrue(r.get_json().get("pending"))
            self.assertLess(took, 1.0)
            _t.sleep(2.0)
        self.assertIn("newbie5", self.created)         # the panel did get the client
        self.assertEqual(self.deleted, [])

    def test_unreadable_after_create_does_not_roll_back(self):
        r, _ = self._create("newbie2", get_timeout=True)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.deleted, [])
        with xp.db() as c:
            self.assertTrue(c.execute("SELECT 1 FROM clients WHERE email='newbie2'").fetchone())

    def test_confirmed_wrong_quota_rolls_back(self):
        r, _ = self._create("newbie3", wrong_total=True)
        self.assertNotEqual(r.status_code, 200)
        self.assertEqual(self.deleted, ["newbie3"])

    def test_add_timeout_but_client_exists_is_success(self):
        r, _ = self._create("newbie4", add_timeout=True)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.deleted, [])


class ModeCacheTests(unittest.TestCase):
    def test_clear_keeps_api_mode(self):
        xp.MODE[7703] = True
        xp._clear({"id": 7703, "name": "m"})
        self.assertTrue(xp.MODE.get(7703))
        xp.MODE.pop(7703, None)

    def test_modern_uses_sync_probe_without_network(self):
        xp.MODE.pop(7704, None)
        xp._MODERN[7704] = ("ok", __import__("time").time())
        with mock.patch.object(xp, "xui", side_effect=AssertionError("must not download clients/list")):
            self.assertTrue(xp.modern({"id": 7704, "name": "m"}))
        xp.MODE.pop(7704, None); xp._MODERN.pop(7704, None)


if __name__ == "__main__":
    unittest.main()
