"""Multi-panel lifecycle tests (stage 5): one AMPanel user living on several
panels is edited / enabled / disabled / renamed / deleted / traffic-reset from
AMPanel and every bound panel stays in sync — with per-panel results and
shared expiry/quota semantics.  Legacy single-panel users must be unaffected.

3x-ui fake: modern API (/panel/api/clients/*).  PasarGuard fake: real API
shapes (PUT /api/user/by-id/{id}, PUT .../disabled, POST .../reset; UserModify
cannot rename — the provider migrates via create+delete).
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
from urllib.parse import parse_qs, unquote

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "lifecycle.db")
os.environ["AMPANEL_SYNC_BG"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import panelsync  # noqa: E402

GB = 1024 ** 3
PANEL_PASS = "secret-pass-xyz-987"
PG_USER, PG_PASS = "pgadmin", "pg-secret-9"
OWNER = {"username": "owner", "password": "test-owner-password-123"}


class FakeXui:
    """3x-ui modern API fake with update/rename/reset support."""

    def __init__(self, inbounds=None):
        self.inbounds = inbounds if inbounds is not None else []
        self.hits, self.sessions, self.logins = Counter(), set(), 0
        self.added, self.deleted, self.updates, self.resets = Counter(), Counter(), Counter(), Counter()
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
                # Prevent stale HTTP/1.1 keep-alive sockets from being reused
                # after this ThreadingHTTPServer fixture is stopped/restarted.
                self.send_header("Connection", "close")
                if cookie:
                    self.send_header("Set-Cookie", f"3x-ui={cookie}; Path=/")
                self.end_headers()
                self.wfile.write(data)

            def _body(self):
                n = int(self.headers.get("Content-Length") or 0)
                return self.rfile.read(n) if n else b""

            def _ok_json(self, obj):
                return self._send(200, json.dumps(dict(success=True, msg="", obj=obj)))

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

                def all_clients():
                    out = []
                    for ib in me.inbounds:
                        for c in json.loads(ib["settings"])["clients"]:
                            out.append((ib, c))
                    return out

                def save_client(ib, old_email, newc):
                    clients = json.loads(ib["settings"])["clients"]
                    me2 = []
                    for c in clients:
                        me2.append(newc if c["email"] == old_email else c)
                    ib["settings"] = json.dumps(dict(clients=me2))

                if path == "/panel/api/inbounds/list" and method == "GET":
                    return self._ok_json(me.inbounds)
                if path.startswith("/panel/api/clients/get/") and method == "GET":
                    email = unquote(path.rsplit("/", 1)[1])
                    for _, c in all_clients():
                        if c["email"] == email:
                            return self._ok_json(dict(client=c))
                    return self._send(404, json.dumps(dict(success=False, msg="not found")))
                if path == "/panel/api/clients/list" and method == "GET":
                    items = []
                    for ib in me.inbounds:
                        for c in json.loads(ib["settings"])["clients"]:
                            items.append(dict(email=c["email"], enable=c["enable"], expiryTime=c["expiryTime"],
                                              totalGB=c["totalGB"], subId=c["subId"], inboundIds=[ib["id"]],
                                              traffic=dict(up=0, down=0)))
                    return self._ok_json(dict(items=items, total=len(items)))
                if path == "/panel/api/clients/add" and method == "POST":
                    body = json.loads(raw.decode() or "{}")
                    cl = body["client"]
                    me.added[cl["email"]] += 1
                    for ibid in body.get("inboundIds") or []:
                        ib = next(i for i in me.inbounds if i["id"] == int(ibid))
                        clients = json.loads(ib["settings"])["clients"]
                        clients.append(cl)
                        ib["settings"] = json.dumps(dict(clients=clients))
                    return self._ok_json(True)
                if path.startswith("/panel/api/clients/update/") and method == "POST":
                    old_email = unquote(path.rsplit("/", 1)[1])
                    body = json.loads(raw.decode() or "{}")
                    cl = body.get("client") if isinstance(body.get("client"), dict) else body
                    me.updates[f"{old_email}->{cl.get('email')}"] += 1
                    for ib in me.inbounds:
                        clients = json.loads(ib["settings"])["clients"]
                        if any(c["email"] == old_email for c in clients):
                            newc = dict(next(c for c in clients if c["email"] == old_email))
                            newc.update({k: v for k, v in cl.items() if k != "id"})
                            newc["email"] = cl.get("email") or old_email
                            save_client(ib, old_email, newc)
                            return self._ok_json(True)
                    return self._send(404, json.dumps(dict(success=False, msg="not found")))
                if path.startswith("/panel/api/clients/del/") and method == "POST":
                    email = unquote(path.rsplit("/", 1)[1])
                    me.deleted[email] += 1
                    for ib in me.inbounds:
                        clients = json.loads(ib["settings"])["clients"]
                        ib["settings"] = json.dumps(dict(clients=[c for c in clients if c["email"] != email]))
                    return self._ok_json(True)
                if path.startswith("/panel/api/clients/resetStats/") and method == "POST":
                    email = unquote(path.rsplit("/", 1)[1])
                    me.resets[email] += 1
                    return self._ok_json(True)
                if path.startswith("/panel/api/clients/resetTraffic/") and method == "POST":
                    email = unquote(path.rsplit("/", 1)[1])
                    me.resets[email] += 1
                    return self._ok_json(True)
                if "/resetClientTraffic/" in path and method == "POST":
                    email = unquote(path.rsplit("/", 1)[1])
                    me.resets[email] += 1
                    return self._ok_json(True)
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

    def client(self, email):
        for ib in self.inbounds:
            for c in json.loads(ib["settings"])["clients"]:
                if c["email"] == email:
                    return dict(c, inbound_id=ib["id"])
        return None


class FakePasarGuard:
    """PasarGuard API fake (real route shapes) with modify/disable/reset/rename targets."""

    def __init__(self):
        self.groups = [dict(id=1, name="G1", inbound_tags=["VLESS-443"], is_disabled=False, total_users=0),
                       dict(id=2, name="G2", inbound_tags=["VMESS-80"], is_disabled=False, total_users=0)]
        self.users = {}
        self.bad_auth = False
        self.down = False
        self.sub_bodies = {}          # token -> subscription body (raw lines / base64)
        self.hits, self.logins = Counter(), 0
        me = self

        def _find(path):
            """Resolve /api/user/by-id/<id>, /api/user/by-username/<u>, /api/user/<u>."""
            if path.startswith("/api/user/by-id/"):
                uid = int(path.rsplit("/", 1)[1])
                return next((u for u in me.users.values() if u.get("id") == uid), None)
            tail = path[len("/api/user/by-username/"):] if path.startswith("/api/user/by-username/") \
                else path[len("/api/user/"):]
            return me.users.get(unquote(tail))

        me._find = _find

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send(self, code, body):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)

            def _authed(self):
                return self.headers.get("Authorization", "") == "Bearer valid-jwt"

            def _read(self):
                return self.rfile.read(int(self.headers.get("Content-Length") or 0))

            def do_POST(self):
                path = self.path.split("?")[0]
                me.hits[path] += 1
                if path == "/api/admin/token":
                    ln = int(self.headers.get("Content-Length") or 0)
                    form = dict(x.split("=", 1) for x in self._read().decode().split("&") if "=" in x)
                    me.logins += 1
                    if form.get("username") == PG_USER and form.get("password") == PG_PASS and not me.bad_auth:
                        self._send(200, {"access_token": "valid-jwt", "token_type": "bearer"})
                    else:
                        self._send(401, {"detail": "WRONG_USERNAME_OR_PASSWORD"})
                    return
                if me.down:
                    self.wfile.close()
                    return
                if not self._authed():
                    self._send(401, {"detail": "unauthorized"})
                    return
                if path == "/api/user":
                    payload = json.loads(self._read().decode() or "{}")
                    uname = str(payload.get("username") or "")
                    if uname in me.users:
                        self._send(400, {"detail": "USER_ALREADY_EXISTS"})
                        return
                    row = dict(payload, id=100 + len(me.users), status=payload.get("status") or "active",
                               used_traffic=0, lifetime_used_traffic=0, data_limit=payload.get("data_limit") or 0,
                               expire=payload.get("expire") or 0, group_ids=payload.get("group_ids") or [],
                               note=payload.get("note") or "",
                               subscription_url=f"http://pg.local:2096/sub/subtok-{uname}")
                    me.users[uname] = row
                    self._send(200, {"obj": row})
                    return
                if path.endswith("/reset") and path.startswith("/api/user/"):
                    u = me._find(path[:-len("/reset")])
                    if not u:
                        self._send(404, {"detail": "USER_NOT_FOUND"})
                        return
                    u["used_traffic"] = 0
                    self._send(200, {"obj": u})
                    return
                self._send(404, {"detail": "not found"})

            def do_GET(self):
                path = self.path.split("?")[0]
                me.hits[path] += 1
                if me.down:
                    self.wfile.close()
                    return
                if not self._authed():
                    # public subscription content (real PasarGuard shape: /sub/<token>/<client_type>)
                    if path.startswith("/sub/"):
                        tok = path.split("/")[2] if len(path.split("/")) > 2 else ""
                        body = me.sub_bodies.get(tok, me.sub_bodies.get("*"))
                        if body is None:
                            self._send(404, {"detail": "not found"})
                            return
                        data = body.encode() if isinstance(body, str) else body
                        self.send_response(200)
                        self.send_header("Content-Type", "text/plain; charset=utf-8")
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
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
                    u = me._find(path)
                    self._send(200, {"obj": u}) if u else self._send(404, {"detail": "USER_NOT_FOUND"})
                    return
                self._send(404, {"detail": "not found"})

            def do_PUT(self):
                path = self.path.split("?")[0]
                me.hits[path] += 1
                if not self._authed():
                    self._send(401, {"detail": "unauthorized"})
                    return
                if me.down:
                    self.wfile.close()
                    return
                if path.endswith("/disabled"):
                    u = me._find(path[:-len("/disabled")])
                    if not u:
                        self._send(404, {"detail": "USER_NOT_FOUND"})
                        return
                    body = json.loads(self._read().decode() or "{}")
                    u["status"] = "disabled" if body.get("disabled") else "active"
                    self._send(200, {"obj": u})
                    return
                body = json.loads(self._read().decode() or "{}")
                u = me._find(path)
                if not u:
                    self._send(404, {"detail": "USER_NOT_FOUND"})
                    return
                for k, v in body.items():
                    if v is not None or k in ("data_limit", "expire", "group_ids"):
                        u[k] = v
                self._send(200, {"obj": u})

            def do_DELETE(self):
                path = self.path.split("?")[0]
                me.hits[path] += 1
                if not self._authed():
                    self._send(401, {"detail": "unauthorized"})
                    return
                if me.down:
                    self.wfile.close()
                    return
                u = me._find(path)
                if not u:
                    self._send(404, {"detail": "USER_NOT_FOUND"})
                    return
                del me.users[u["username"]]
                self._send(204, b"")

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


class LifecycleBase(unittest.TestCase):
    def setUp(self):
        self.servers = []
        with xp.db() as c:
            for t in ("clients", "panels", "client_panel_bindings", "client_resource_bindings",
                      "client_usage_snapshots"):
                c.execute(f"DELETE FROM {t}")
        xp._reset_caches()
        xp._IB_PATH.clear()
        xp._MODERN.clear()
        xp.SYNC = panelsync.PanelSync(xp._panel_fetch, xp._all_panel_ids, ttl=20, log=xp.log, background=False)
        self.c = xp.app.test_client()
        r = self.c.post("/api/login", json=OWNER)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.xui = self._srv(FakeXui(inbounds=[self._inbound(1, []), self._inbound(2, [])]))
        self.pg = self._srv(FakePasarGuard())
        r = self.c.post("/api/panels", json=dict(name="X1", url=self.xui.url, username="u", password=PANEL_PASS))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.xui_pid = r.get_json()["id"]
        r = self.c.post("/api/panels", json=dict(name="P1", url=self.pg.url, username=PG_USER,
                                                 password=PG_PASS, ptype="pasarguard"))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.pg_pid = r.get_json()["id"]

    @staticmethod
    def _inbound(iid, emails, total=10 * GB, enable=True):
        clients = [dict(id=f"uuid-{e}", email=e, enable=enable, expiryTime=0, totalGB=total,
                        subId="sub-" + e) for e in emails]
        return dict(id=iid, remark=f"in{iid}", protocol="vless", port=1000 + iid,
                    settings=json.dumps(dict(clients=clients)), clientStats=[], enable=enable)

    def _srv(self, s):
        self.servers.append(s)
        return s

    def tearDown(self):
        for s in self.servers:
            try:
                s.stop()
            except Exception:
                pass

    def mk_multi(self, name="lc1", vol=10, days=30, start_after=None):
        d = dict(name=name, volume=vol, days=days, assignments=[
            dict(panel_id=self.xui_pid, rtype="inbound", ids=["1"]),
            dict(panel_id=self.pg_pid, rtype="group", ids=["1"]),
        ])
        if start_after is not None:
            d["start_after_first_use"] = start_after
        r = self.c.post("/api/clients", json=d)
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def binding(self, email, pid):
        with xp.db() as c:
            row = c.execute("SELECT * FROM client_panel_bindings WHERE email=? AND panel_id=?",
                            (email, pid)).fetchone()
        return dict(row) if row else None


class SharedExpiryAndQuotaTests(LifecycleBase):
    def test_01_create_shared_expiry_same_on_both_panels(self):
        j = self.mk_multi("exp1", days=30)
        self.assertTrue(j["ok"])
        x = self.xui.client("exp1")
        u = self.pg.users["exp1"]
        self.assertGreater(int(x["expiryTime"]), 0)
        self.assertAlmostEqual(int(x["expiryTime"]), int(u["expire"]) * 1000, delta=1000)  # PG keeps seconds
        self.assertEqual(int(x["totalGB"]), 10 * GB)
        self.assertEqual(int(u["data_limit"]), 10 * GB)
        self.assertEqual([int(g) for g in u["group_ids"]], [1])

    def test_02_edit_quota_fanout_all_panels(self):
        self.mk_multi("q1_usr")
        r = self.c.put("/api/clients/q1_usr", json=dict(volume=25))
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        self.assertEqual(j.get("sync_errors", 0), 0)
        self.assertTrue(all(x["ok"] for x in j["panels"]))
        self.assertEqual(int(self.xui.client("q1_usr")["totalGB"]), 25 * GB)
        self.assertEqual(int(self.pg.users["q1_usr"]["data_limit"]), 25 * GB)
        self.assertEqual(self.binding("q1_usr", self.pg_pid)["status"], "synced")

    def test_03_renew_updates_expiry_on_every_panel(self):
        self.mk_multi("renew1", days=30)
        before = int(self.pg.users["renew1"]["expire"])
        r = self.c.put("/api/clients/renew1", json=dict(days=90))
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        self.assertEqual(j.get("sync_errors", 0), 0)
        x = self.xui.client("renew1")
        u = self.pg.users["renew1"]
        self.assertAlmostEqual(int(x["expiryTime"]), int(u["expire"]) * 1000, delta=1000)  # same absolute date
        self.assertGreater(int(u["expire"]), before)
        with xp.db() as c:
            loc = c.execute("SELECT expiry FROM clients WHERE email='renew1'").fetchone()
        self.assertAlmostEqual(int(loc["expiry"]), int(u["expire"]) * 1000, delta=1000)    # local == panels

    def test_04_disable_and_enable_fanout(self):
        self.mk_multi("tog1")
        r = self.c.put("/api/clients/tog1", json=dict(enable=False))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertFalse(bool(self.xui.client("tog1")["enable"]))
        self.assertEqual(self.pg.users["tog1"]["status"], "disabled")
        r = self.c.put("/api/clients/tog1", json=dict(enable=True))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertTrue(bool(self.xui.client("tog1")["enable"]))
        self.assertEqual(self.pg.users["tog1"]["status"], "active")

    def test_05_edit_with_pg_down_reports_sync_errors(self):
        self.mk_multi("dn1")
        self.pg.down = True
        r = self.c.put("/api/clients/dn1", json=dict(volume=15))
        self.pg.down = False
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        self.assertEqual(j.get("sync_errors"), 1)
        panels = {x["panel_id"]: x for x in j["panels"]}                 # fan-out excludes the primary panel
        self.assertNotIn(self.xui_pid, panels)
        self.assertFalse(panels[self.pg_pid]["ok"])
        self.assertTrue(panels[self.pg_pid]["error"])                     # exact error surfaced
        self.assertEqual(int(self.xui.client("dn1")["totalGB"]), 15 * GB)  # primary still applied
        self.assertEqual(self.binding("dn1", self.pg_pid)["status"], "error")

    def test_06_delete_fanout_removes_everywhere(self):
        self.mk_multi("del1")
        self.pg.users["del1"]["id"] = 100
        r = self.c.delete("/api/clients/del1", content_type="application/json")
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        self.assertTrue(all(x["ok"] for x in j.get("panels", [])))
        self.assertIsNone(self.xui.client("del1"))
        self.assertNotIn("del1", self.pg.users)
        with xp.db() as c:
            self.assertIsNone(c.execute("SELECT 1 FROM clients WHERE email='del1'").fetchone())
            for t in ("client_panel_bindings", "client_resource_bindings", "client_usage_snapshots"):
                self.assertIsNone(c.execute(f"SELECT 1 FROM {t} WHERE email='del1'").fetchone())

    def test_06b_delete_reaches_panels_without_binding_row(self):
        self.mk_multi("del2")
        self.pg.users["del2"]["id"] = 101
        with xp.db() as c:                       # the user exists on the PasarGuard panel but has no binding row
            c.execute("DELETE FROM client_panel_bindings WHERE email='del2'")
        for _p in (self.xui_pid, self.pg_pid):
            xp.SYNC.refresh_now(_p)
        r = self.c.delete("/api/clients/del2", content_type="application/json")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIsNone(self.xui.client("del2"))
        self.assertNotIn("del2", self.pg.users)

    def test_07_reset_traffic_fanout(self):
        self.mk_multi("rt1")
        r = self.c.post("/api/clients/rt1/traffic/reset", json={})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.xui.resets["rt1"], 1)
        self.assertEqual(self.pg.hits["/api/user/by-id/" + str(self.pg.users["rt1"]["id"]) + "/reset"], 1)


class StaleSyncBadgeTests(LifecycleBase):
    def _fail(self, email, pid):
        xp._mp_binding_status(email, pid, "error", "TLS/SSL")

    def test_successful_edit_clears_primary_error(self):
        self.mk_multi("bdg1")
        self._fail("bdg1", self.xui_pid)
        r = self.c.put("/api/clients/bdg1", json=dict(volume=12))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.binding("bdg1", self.xui_pid)["status"], "synced")

    def test_resave_unchanged_assignments_clears_error_only_if_panel_matches(self):
        self.mk_multi("bdg2")
        body = dict(assignments=[dict(panel_id=self.xui_pid, rtype="inbound", ids=["1"]),
                                 dict(panel_id=self.pg_pid, rtype="group", ids=["1"])])
        self._fail("bdg2", self.xui_pid)
        r = self.c.put("/api/clients/bdg2/assignments", json=body)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.binding("bdg2", self.xui_pid)["status"], "synced")


class RenameFanoutTests(LifecycleBase):
    def test_01_rename_is_refused_for_pasarguard_users(self):
        self.mk_multi("old1")
        r = self.c.post("/api/clients/old1/rename", json=dict(name="new1"))
        self.assertEqual(r.status_code, 409, r.get_json())
        self.assertIsNotNone(self.xui.client("old1"))
        self.assertIsNone(self.xui.client("new1"))
        self.assertIn("old1", self.pg.users)
        self.assertNotIn("new1", self.pg.users)
        with xp.db() as c:
            self.assertIsNotNone(c.execute("SELECT 1 FROM clients WHERE email='old1'").fetchone())


class LegacyCompatTests(LifecycleBase):
    """کاربران قدیمی تک‌پنلی — بدون جدول اتصال — باید دقیقاً مثل قبل کار کنند."""

    def test_01_legacy_create_edit_delete_unaffected(self):
        r = self.c.post("/api/clients", json=dict(name="leg1", volume=5, days=10, inbound=1,
                                                  panel=self.xui_pid))
        self.assertEqual(r.status_code, 200, r.get_json())
        with xp.db() as c:
            n = c.execute("SELECT COUNT(*) n FROM client_panel_bindings WHERE email='leg1'").fetchone()
        self.assertEqual(n["n"], 0)                                       # no bindings for legacy users
        r = self.c.put("/api/clients/leg1", json=dict(volume=7))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(int(self.xui.client("leg1")["totalGB"]), 7 * GB)
        r = self.c.post("/api/clients/leg1/rename", json=dict(name="leg2"))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIsNotNone(self.xui.client("leg2"))
        r = self.c.delete("/api/clients/leg2", content_type="application/json")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIsNone(self.xui.client("leg2"))

    def test_02_legacy_expiry_still_absolute(self):
        r = self.c.post("/api/clients", json=dict(name="leg3", volume=5, days=10, inbound=1,
                                                  panel=self.xui_pid))
        self.assertEqual(r.status_code, 200, r.get_json())
        x = self.xui.client("leg3")
        self.assertAlmostEqual(int(x["expiryTime"]), (time.time() + 10 * 86400) * 1000, delta=60000)


if __name__ == "__main__":
    unittest.main()
