"""Multi-panel client creation tests (assignments payload).

One client -> several panels at once: 3x-ui (inbounds) + PasarGuard (groups),
with per-panel validation, all-or-nothing rollback and per-panel results.
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "multi.db")
os.environ["AMPANEL_SYNC_BG"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import panelsync  # noqa: E402

GB = 1024 ** 3
PANEL_PASS = "secret-pass-xyz-987"
PG_USER, PG_PASS = "pgadmin", "pg-secret-9"
OWNER = {"username": "owner", "password": "test-owner-password-123"}


def mk_inbound(iid, emails, total=10 * GB, enable=True):
    clients = [dict(id=f"uuid-{e}", email=e, enable=enable, expiryTime=0, totalGB=total,
                    subId="sub-" + e) for e in emails]
    return dict(id=iid, remark=f"in{iid}", protocol="vless", port=1000 + iid,
                settings=json.dumps(dict(clients=clients)), clientStats=[], enable=enable)


class FakeXui:
    def __init__(self, inbounds=None, delay=0.0):
        self.inbounds = inbounds if inbounds is not None else []
        self.delay = delay
        self.hits, self.sessions, self.logins = Counter(), set(), 0
        self.added, self.deleted = Counter(), Counter()
        self.down = False
        me = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype="application/json", cookie=None):
                data = body if isinstance(body, bytes) else body.encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                # The fake server is restarted between tests; do not let the
                # shared provider session reuse a stale HTTP/1.1 keep-alive socket.
                self.send_header("Connection", "close")
                self.close_connection = True
                if cookie:
                    self.send_header("Set-Cookie", f"3x-ui={cookie}; Path=/")
                self.end_headers()
                self.wfile.write(data)

            def _body(self):
                n = int(self.headers.get("Content-Length") or 0)
                return self.rfile.read(n) if n else b""

            def _dispatch(self, method):
                path = self.path.split("?")[0]
                raw = self._body()
                if path == "/login" and method == "POST":
                    f = parse_qs(raw.decode())
                    if f.get("username", [""])[0] == "u" and f.get("password", [""])[0] == PANEL_PASS:
                        me.logins += 1
                        tok = f"s{me.logins}"
                        me.sessions.add(tok)
                        return self._send(200, json.dumps(dict(success=True, msg="ok")), cookie=tok)
                    return self._send(200, json.dumps(dict(success=False, msg="wrong")))
                if me.down:
                    self.wfile.close()
                    return
                ck = self.headers.get("Cookie", "")
                tok = ck.split("3x-ui=")[-1].split(";")[0] if "3x-ui=" in ck else ""
                if tok not in me.sessions:
                    return self._send(404, "404 page not found", "text/plain")
                me.hits[f"{method} {path}"] += 1
                if me.delay:
                    time.sleep(me.delay)
                ok = lambda obj: self._send(200, json.dumps(dict(success=True, msg="", obj=obj)))
                if path == "/panel/api/inbounds/list" and method == "GET":
                    return ok(me.inbounds)
                if path.startswith("/panel/api/inbounds/get/") and method == "GET":
                    iid = int(path.rsplit("/", 1)[1])
                    ib = next((i for i in me.inbounds if i["id"] == iid), None)
                    return ok(ib) if ib else self._send(404, json.dumps(dict(success=False)))
                if path == "/panel/api/clients/list" and method == "GET":
                    items = []
                    for ib in me.inbounds:
                        for c in json.loads(ib["settings"])["clients"]:
                            items.append(dict(email=c["email"], enable=c["enable"], expiryTime=c["expiryTime"],
                                              totalGB=c["totalGB"], subId=c["subId"], inboundIds=[ib["id"]],
                                              traffic=dict(up=0, down=0)))
                    return ok(dict(items=items, total=len(items)))
                if path == "/panel/api/clients/add" and method == "POST":
                    body = json.loads(raw.decode() or "{}")
                    me.added[body["client"]["email"]] += 1
                    return ok(True)
                if path.startswith("/panel/api/clients/del/") and method == "POST":
                    email = path.rsplit("/", 1)[1]
                    me.deleted[email] += 1
                    return ok(True)
                return self._send(404, "404 page not found", "text/plain")

            def do_GET(self):
                self._dispatch("GET")

            def do_POST(self):
                self._dispatch("POST")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class FakePasarGuard:
    def __init__(self):
        self.groups = [dict(id=1, name="G1", inbound_tags=["VLESS-443"], is_disabled=False, total_users=0),
                       dict(id=2, name="G2", inbound_tags=["VMESS-80"], is_disabled=False, total_users=0)]
        self.users = {}
        self.bad_auth = False
        self.hits, self.logins = Counter(), 0
        me = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send(self, code, body):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                # Match the lifecycle fake: close HTTP/1.1 responses so the
                # shared requests.Session cannot reuse a stale keep-alive socket
                # after the ThreadingHTTPServer test fixture is restarted.
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)

            def _authed(self):
                return self.headers.get("Authorization", "") == "Bearer valid-jwt"

            def do_POST(self):
                path = self.path.split("?")[0]
                me.hits[path] += 1
                if path == "/api/admin/token":
                    ln = int(self.headers.get("Content-Length") or 0)
                    form = dict(x.split("=", 1) for x in self.rfile.read(ln).decode().split("&") if "=" in x)
                    me.logins += 1
                    if form.get("username") == PG_USER and form.get("password") == PG_PASS and not me.bad_auth:
                        self._send(200, {"access_token": "valid-jwt", "token_type": "bearer"})
                    else:
                        self._send(401, {"detail": "WRONG_USERNAME_OR_PASSWORD"})
                    return
                if not self._authed():
                    self._send(401, {"detail": "unauthorized"})
                    return
                if path == "/api/user":
                    payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode() or "{}")
                    uname = str(payload.get("username") or "")
                    if uname in me.users:
                        self._send(400, {"detail": "USER_ALREADY_EXISTS"})
                        return
                    row = dict(payload, id=100 + len(me.users), status=payload.get("status") or "active",
                               used_traffic=0, lifetime_used_traffic=0, data_limit=payload.get("data_limit") or 0,
                               expire=payload.get("expire") or 0, group_ids=payload.get("group_ids") or [],
                               subscription_url=f"http://pg.local:2096/sub/subtok-{uname}")
                    me.users[uname] = row
                    self._send(200, {"obj": row})
                    return
                self._send(404, {"detail": "not found"})

            def do_GET(self):
                path = self.path.split("?")[0]
                me.hits[path] += 1
                if not self._authed():
                    self._send(401, {"detail": "unauthorized"})
                    return
                if path == "/api/admin":
                    self._send(200, {"username": PG_USER, "is_sudo": True})
                    return
                if path in ("/api/groups/simple", "/api/groups"):
                    self._send(200, {"groups": me.groups, "total": len(me.groups)})
                    return
                if path == "/api/users":
                    self._send(200, {"users": list(me.users.values()), "total": len(me.users)})
                    return
                if path.startswith("/api/user/"):
                    uname = path.rsplit("/", 1)[1]
                    if uname in me.users:
                        self._send(200, {"obj": me.users[uname]})
                    else:
                        self._send(404, {"detail": "USER_NOT_FOUND"})
                    return
                self._send(404, {"detail": "not found"})

            def do_DELETE(self):
                path = self.path.split("?")[0]
                me.hits[path] += 1
                if not self._authed():
                    self._send(401, {"detail": "unauthorized"})
                    return
                if path.startswith("/api/user/"):
                    uname = path.rsplit("/", 1)[1]
                    if uname in me.users:
                        del me.users[uname]
                        self._send(204, b"")
                        return
                    self._send(404, {"detail": "USER_NOT_FOUND"})
                    return
                self._send(404, {"detail": "not found"})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class MultiCreateBase(unittest.TestCase):
    def setUp(self):
        self.servers = []
        with xp.db() as c:
            c.execute("DELETE FROM clients")
            c.execute("DELETE FROM panels")
            c.execute("DELETE FROM client_panel_bindings")
            c.execute("DELETE FROM client_resource_bindings")
            c.execute("DELETE FROM client_usage_snapshots")
        xp._reset_caches()
        xp._IB_PATH.clear(); xp._MODERN.clear()
        xp.SYNC = panelsync.PanelSync(xp._panel_fetch, xp._all_panel_ids, ttl=20, log=xp.log, background=False)
        self.c = xp.app.test_client()
        r = self.c.post("/api/login", json=OWNER)
        self.assertEqual(r.status_code, 200, r.get_json())
        # one 3x-ui panel with inbounds 1,2 and one PasarGuard panel with groups 1,2
        self.xui = self._server(FakeXui(inbounds=[mk_inbound(1, []), mk_inbound(2, [])]))
        self.pg = self._server(FakePasarGuard())
        r = self.c.post("/api/panels", json=dict(name="X1", url=self.xui.url, username="u", password=PANEL_PASS))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.xui_pid = r.get_json()["id"]
        r = self.c.post("/api/panels", json=dict(name="P1", url=self.pg.url, username=PG_USER,
                                                 password=PG_PASS, ptype="pasarguard"))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.pg_pid = r.get_json()["id"]

    def tearDown(self):
        for s in self.servers:
            try:
                s.stop()
            except Exception:
                pass

    def _server(self, s):
        self.servers.append(s)
        return s

    def assign(self, pid, rtype, ids):
        return dict(panel_id=pid, rtype=rtype, ids=ids)


class AssignmentValidationTests(MultiCreateBase):
    def test_01_multi_create_ok(self):
        r = self.c.post("/api/clients", json=dict(
            name="multi1", volume=10, days=30, assignments=[
                self.assign(self.xui_pid, "inbound", ["1", "2"]),
                self.assign(self.pg_pid, "group", ["1", "2"]),
            ]))
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        self.assertTrue(j["multi"])
        panels = {p["panel_id"]: p for p in j["panels"]}
        self.assertTrue(panels[self.xui_pid]["ok"])
        self.assertTrue(panels[self.pg_pid]["ok"])
        # local row + bindings
        with xp.db() as c:
            row = c.execute("SELECT * FROM clients WHERE email='multi1'").fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["panel_id"], self.xui_pid)     # primary panel
            self.assertEqual(json.loads(row["inbounds"]), [1, 2])
            bs = {b["panel_id"]: b["status"] for b in c.execute(
                "SELECT panel_id,status FROM client_panel_bindings WHERE email='multi1'").fetchall()}
            self.assertEqual(bs, {self.xui_pid: "synced", self.pg_pid: "synced"})
            rids = {(b["panel_id"], b["rtype"], b["rid"]) for b in c.execute(
                "SELECT panel_id,rtype,rid FROM client_resource_bindings WHERE email='multi1'").fetchall()}
            self.assertEqual(rids, {(self.xui_pid, "inbound", "1"), (self.xui_pid, "inbound", "2"),
                                    (self.pg_pid, "group", "1"), (self.pg_pid, "group", "2")})
        # remote users exist on both panels
        self.assertIn("multi1", self.xui.added)
        self.assertIn("multi1", self.pg.users)
        pgrow = self.pg.users["multi1"]
        self.assertEqual(pgrow["group_ids"], [1, 2])
        self.assertEqual(pgrow["data_limit"], 10 * GB)          # shared quota pushed as-is (coef=1)
        # Expiry is generated during the request; compare the provider's
        # second-resolution timestamp to AMPanel's millisecond timestamp with
        # tolerance instead of comparing against a later wall-clock read.
        self.assertGreater(pgrow["expire"], int(time.time()) + 29 * 86400)
        self.assertAlmostEqual(pgrow["expire"] * 1000, row["expiry"], delta=5000)

    def test_02_invalid_group_rejected_with_panel_name(self):
        r = self.c.post("/api/clients", json=dict(
            name="multi2", volume=5, days=10, assignments=[self.assign(self.pg_pid, "group", ["999"])]))
        self.assertEqual(r.status_code, 400)
        self.assertIn("P1", r.get_json()["error"])

    def test_03_rtype_mismatch_rejected(self):
        r = self.c.post("/api/clients", json=dict(
            name="multi3", volume=5, days=10, assignments=[self.assign(self.pg_pid, "inbound", ["1"])]))
        self.assertEqual(r.status_code, 400)
        r = self.c.post("/api/clients", json=dict(
            name="multi3", volume=5, days=10, assignments=[self.assign(self.xui_pid, "group", ["1"])]))
        self.assertEqual(r.status_code, 400)

    def test_04_duplicate_name_rejected(self):
        body = dict(name="dup", volume=5, days=10,
                    assignments=[self.assign(self.xui_pid, "inbound", ["1"])])
        self.assertEqual(self.c.post("/api/clients", json=body).status_code, 200)
        r = self.c.post("/api/clients", json=body)
        self.assertEqual(r.status_code, 400)
        self.assertIn("وجود دارد", r.get_json()["error"])

    def test_05_no_assignment_rejected(self):
        r = self.c.post("/api/clients", json=dict(name="na", volume=5, days=10, assignments=[]))
        self.assertEqual(r.status_code, 400)
        r = self.c.post("/api/clients", json=dict(name="na2", volume=5, days=10,
                                                  assignments=[self.assign(self.xui_pid, "inbound", [])]))
        self.assertEqual(r.status_code, 400)


class AtomicityTests(MultiCreateBase):
    def test_06_pg_down_rolls_back_xui_and_local(self):
        # stop the PasarGuard fake server first: validation now fails cleanly
        self.pg.stop()
        r = self.c.post("/api/clients", json=dict(
            name="atomic1", volume=7, days=15, assignments=[
                self.assign(self.xui_pid, "inbound", ["1"]),
                self.assign(self.pg_pid, "group", ["1"]),
            ]))
        self.assertEqual(r.status_code, 502, r.get_json())   # unreachable panel -> nothing created
        self.assertIn("اتصال برقرار نشد", r.get_json()["error"])
        with xp.db() as c:
            self.assertIsNone(c.execute("SELECT 1 FROM clients WHERE email='atomic1'").fetchone())
        self.assertEqual(self.xui.added.get("atomic1", 0), 0)

    def test_07_existing_pg_name_is_rejected_before_creating(self):
        # PG already has this user -> rejected up front
        self.pg.users["atomic2"] = dict(id=50, username="atomic2", status="active", used_traffic=0,
                                        data_limit=0, expire=0, group_ids=[1],
                                        subscription_url="http://pg.local:2096/sub/subtok-atomic2")
        r = self.c.post("/api/clients", json=dict(
            name="atomic2", volume=7, days=15, assignments=[
                self.assign(self.xui_pid, "inbound", ["1"]),
                self.assign(self.pg_pid, "group", ["1"]),
            ]))
        self.assertEqual(r.status_code, 409, r.get_json())
        self.assertIn("وجود دارد", r.get_json()["error"])
        with xp.db() as c:
            self.assertIsNone(c.execute("SELECT 1 FROM clients WHERE email='atomic2'").fetchone())
        self.assertEqual(self.xui.added.get("atomic2", 0), 0)    # nothing was created anywhere
        # ...while the pre-existing PasarGuard user (not created by us) stays untouched
        self.assertIn("atomic2", self.pg.users)


class AdminScopeTests(MultiCreateBase):
    def test_08_admin_with_empty_allowance_rejected(self):
        # allowed=[] means "no access at all" (legacy semantics: NULL would be unrestricted)
        r = self.c.post("/api/admins", json=dict(username="res1", password="RE-res1-Pass-1!", volume=10, allowed=[]))
        self.assertIn(r.status_code, (200, 201))
        ac = xp.app.test_client()
        self.assertEqual(ac.post("/api/login", json={"username": "res1", "password": "RE-res1-Pass-1!"}).status_code, 200)
        r = ac.post("/api/clients", json=dict(
            name="adm1", volume=5, days=10, assignments=[
                self.assign(self.xui_pid, "inbound", ["1"]),
                self.assign(self.pg_pid, "group", ["1"]),
            ]))
        self.assertEqual(r.status_code, 403)
        self.assertIn("دسترسی ندارید", r.get_json()["error"])

    def test_09_admin_with_allowance_creates(self):
        r = self.c.post("/api/admins", json=dict(username="res2", password="RE-res2-Pass-1!", volume=10,
                                                 allowed=[f"{self.xui_pid}:1", f"{self.pg_pid}:g1"]))
        self.assertIn(r.status_code, (200, 201))
        ac = xp.app.test_client()
        self.assertEqual(ac.post("/api/login", json={"username": "res2", "password": "RE-res2-Pass-1!"}).status_code, 200)
        r = ac.post("/api/clients", json=dict(
            name="adm2", volume=5, days=10, assignments=[
                self.assign(self.xui_pid, "inbound", ["1"]),
                self.assign(self.pg_pid, "group", ["1"]),
            ]))
        self.assertEqual(r.status_code, 200, r.get_json())
        with xp.db() as c:
            row = c.execute("SELECT admin_id,group_name FROM clients WHERE email='adm2'").fetchone()
            self.assertIsNotNone(row)
        self.assertIn("adm2", self.pg.users)
        self.assertIn("adm2", self.xui.added)

    def test_10_admin_allowed_only_one_panel_rejected_for_other(self):
        r = self.c.post("/api/admins", json=dict(username="res3", password="RE-res3-Pass-1!", volume=10,
                                                 allowed=[f"{self.xui_pid}:1"]))
        self.assertIn(r.status_code, (200, 201))
        ac = xp.app.test_client()
        ac.post("/api/login", json={"username": "res3", "password": "RE-res3-Pass-1!"})
        r = ac.post("/api/clients", json=dict(
            name="adm3", volume=5, days=10, assignments=[
                self.assign(self.xui_pid, "inbound", ["1"]),
                self.assign(self.pg_pid, "group", ["1"]),
            ]))
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()
