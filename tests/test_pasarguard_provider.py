"""PasarGuard provider tests against a *real HTTP* fake PasarGuard server.

The fake speaks the actual PasarGuard wire protocol as documented by the
official sources (OpenAPI 5.x / pasarguard SDK):

* ``POST /api/admin/token`` (form username/password) → ``{"access_token":..}``
* ``GET  /api/admin`` (Bearer auth) → current admin info
* ``GET  /api/groups/simple`` / ``GET /api/groups`` → ``{"groups":[...],"total":n}``
* ``POST /api/user`` / ``GET|PUT|DELETE /api/user/{username}``
* ``GET  /api/users?limit=`` → ``{"users":[...],"total":n}``
* ``GET  /sub/{token}/raw`` (no admin auth) → base64/plain link list

Wrong credentials get 401; unknown routes 404 — exactly like the real panel.
"""
import base64
import json
import os
import sys
import tempfile
import unittest
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "pg.db")
os.environ["AMPANEL_SYNC_BG"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import providers  # noqa: E402
from providers.base import (PanelAuthError, PanelNotFound,  # noqa: E402
                            PanelProviderError, PanelUnreachable)

GB = 1024 ** 3
PG_USER, PG_PASS = "pgadmin", "pg-secret-9"


class FakePasarGuard:
    """Minimal but protocol-faithful PasarGuard panel."""

    def __init__(self):
        self.groups = [dict(id=1, name="Group 1", inbound_tags=["VLESS-443"], is_disabled=False, total_users=3),
                       dict(id=2, name="Group 2", inbound_tags=["VMESS-80"], is_disabled=False, total_users=0),
                       dict(id=3, name="Disabled G", inbound_tags=[], is_disabled=True, total_users=0)]
        self.users = {}
        self.tokens = set()
        self.bad_json_groups = False
        self.groups_404_simple = False     # emulate an old build without /simple
        self.system = None                 # body of GET /api/system (None -> 404, old build)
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
                # Close fake-server connections so later tests never reuse a stale keep-alive socket.
                self.send_header("Connection", "close")
                self.close_connection = True
                self.end_headers()
                self.wfile.write(data)

            def _authed(self):
                h = self.headers.get("Authorization", "") or ""
                k = self.headers.get("X-API-Key", "") or ""
                return h == "Bearer valid-jwt" or (k == "valid-api-key")

            def do_POST(self):
                me.hits[self.path.split("?")[0]] += 1
                if self.path == "/api/admin/token":
                    ln = int(self.headers.get("Content-Length") or 0)
                    form = dict(x.split("=", 1) for x in self.rfile.read(ln).decode().split("&") if "=" in x)
                    me.logins += 1
                    if form.get("username") == PG_USER and form.get("password") == PG_PASS:
                        self._send(200, {"access_token": "valid-jwt", "token_type": "bearer"})
                    else:
                        self._send(401, {"detail": "WRONG_USERNAME_OR_PASSWORD"})
                    return
                if not self._authed():
                    self._send(401, {"detail": "unauthorized"})
                    return
                if self.path == "/api/user":
                    ln = int(self.headers.get("Content-Length") or 0)
                    payload = json.loads(self.rfile.read(ln).decode() or "{}")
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
                if path == "/sub/" + "subtok-" + "unknown":
                    self._send(404, {"detail": "not found"})
                    return
                if path.startswith("/sub/"):
                    tok = path.split("/sub/")[1]
                    parts = tok.split("/")
                    uname = parts[0].replace("subtok-", "", 1)
                    client_type = parts[1] if len(parts) > 1 else ""
                    u = me.users.get(uname, {})
                    if u.get("_links_b64") and client_type == "b64test":
                        body = u["_links_b64"].encode()
                    else:
                        links = u.get("_links") or []
                        body = "\n".join(links).encode()
                    self.send_response(200 if body else 404)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if not self._authed():
                    self._send(401, {"detail": "unauthorized"})
                    return
                if path == "/api/admin":
                    self._send(200, {"username": PG_USER, "is_sudo": True})
                    return
                if path == "/api/system":
                    if me.system is None:
                        self._send(404, {"detail": "not found"})
                    else:
                        self._send(200, me.system)
                    return
                if path in ("/api/groups/simple", "/api/groups"):
                    if me.bad_json_groups:
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", "5")
                        self.end_headers()
                        self.wfile.write(b"notjs")
                        return
                    if path == "/api/groups/simple" and me.groups_404_simple:
                        self._send(404, {"detail": "not found"})
                        return
                    self._send(200, {"groups": me.groups, "total": len(me.groups)})
                    return
                if path == "/api/users":
                    query = parse_qs(urlparse(self.path).query)
                    offset = int((query.get("offset") or [0])[0])
                    limit = int((query.get("limit") or [100])[0])
                    rows = list(me.users.values())
                    self._send(200, {"users": rows[offset:offset + limit], "total": len(rows)})
                    return
                if path.startswith("/api/user/by-id/"):
                    uid = int(path.rsplit("/", 1)[1])
                    for u in me.users.values():
                        if u.get("id") == uid:
                            self._send(200, {"obj": u})
                            return
                    self._send(404, {"detail": "USER_NOT_FOUND"})
                    return
                if path.startswith("/api/user/"):
                    uname = path.rsplit("/", 1)[1]
                    if uname in me.users:
                        self._send(200, {"obj": me.users[uname]})
                    else:
                        self._send(404, {"detail": "USER_NOT_FOUND"})
                    return
                self._send(404, {"detail": "not found"})

            def do_PUT(self):
                path = self.path.split("?")[0]
                me.hits[path] += 1
                if not self._authed():
                    self._send(401, {"detail": "unauthorized"})
                    return
                # dedicated status toggle: PUT /api/user[|by-username/<u>|by-id/<id>]/disabled
                if path.endswith("/disabled"):
                    base = path[:-len("/disabled")]
                    if base.startswith("/api/user/by-id/"):
                        uid = int(base.rsplit("/", 1)[1])
                        target = next((u for u in me.users.values() if u.get("id") == uid), None)
                    elif base.startswith("/api/user/by-username/"):
                        target = me.users.get(base.rsplit("/", 1)[1])
                    else:
                        target = me.users.get(base.rsplit("/", 1)[1])
                    if not target:
                        self._send(404, {"detail": "USER_NOT_FOUND"})
                        return
                    ln = int(self.headers.get("Content-Length") or 0)
                    body = json.loads(self.rfile.read(ln).decode() or "{}")
                    target["status"] = "disabled" if body.get("disabled") else "active"
                    self._send(200, {"obj": target})
                    return
                ln = int(self.headers.get("Content-Length") or 0)
                payload = json.loads(self.rfile.read(ln).decode() or "{}")
                target = None
                if path.startswith("/api/user/by-id/"):
                    uid = int(path.rsplit("/", 1)[1])
                    target = next((u for u in me.users.values() if u.get("id") == uid), None)
                elif path.startswith("/api/user/"):
                    target = me.users.get(path.rsplit("/", 1)[1])
                if not target:
                    self._send(404, {"detail": "USER_NOT_FOUND"})
                    return
                for k, v in payload.items():
                    target[k] = v
                self._send(200, {"obj": target})

            def do_DELETE(self):
                path = self.path.split("?")[0]
                me.hits[path] += 1
                if not self._authed():
                    self._send(401, {"detail": "unauthorized"})
                    return
                if path.startswith("/api/user/by-id/"):
                    uid = int(path.rsplit("/", 1)[1])
                    found = False
                    for uname, u in list(me.users.items()):
                        if u.get("id") == uid:
                            del me.users[uname]
                            found = True
                    if found:
                        self._send(204, b"")
                    else:
                        self._send(404, {"detail": "USER_NOT_FOUND"})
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

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading_daemon = __import__("threading")
        self.t = threading_daemon.Thread(target=self.srv.serve_forever, daemon=True)
        self.t.start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()

    def url(self):
        return f"http://127.0.0.1:{self.port}"


def mk_panel(srv, **over):
    p = dict(id=None, name="PG Test", url=srv.url(), username=PG_USER, pw=PG_PASS,
             token="", verify=0, ptype="pasarguard", enabled=1, sub_url="", host="")
    p.update(over)
    return p


class ProviderProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = FakePasarGuard()

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def _prov(self, **over):
        return providers.get_provider(mk_panel(self.srv, **over))

    def test_01_bad_credentials_raise_auth_error(self):
        with self.assertRaises(PanelAuthError):
            self._prov(username="wrong", password="nope").test_connection()

    def test_02_test_connection_and_groups(self):
        h = self._prov().test_connection()
        self.assertTrue(h["ok"])
        self.assertLess(h["latency_ms"], 5000)
        res, saw_disabled = self._prov().list_resources(fresh=True)
        self.assertEqual({r["rid"] for r in res}, {"1", "2", "3"})
        self.assertEqual(res[0]["rtype"], "group")
        self.assertTrue(saw_disabled)  # group 3 is_disabled
        enabled_names = [r["name"] for r in res if r["enabled"]]
        self.assertEqual(enabled_names, ["Group 1", "Group 2"])

    def test_03_groups_fallback_when_simple_missing(self):
        self.srv.groups_404_simple = True
        try:
            res, _ = self._prov().list_resources(fresh=True)
            self.assertEqual(len(res), 3)
        finally:
            self.srv.groups_404_simple = False

    def test_04_create_user_maps_quota_and_expiry(self):
        p = self._prov()
        u = p.create_user(username="am_user1", quota_bytes=10 * GB, expire_ms=0,
                          group_ids=[1, 2])
        self.assertEqual(u["username"], "am_user1")
        self.assertEqual(u["total"], 10 * GB)
        self.assertTrue(u["enabled"])
        row = self.srv.users["am_user1"]
        self.assertEqual(row["data_limit"], 10 * GB)
        self.assertEqual(row["group_ids"], [1, 2])
        self.assertFalse(row.get("expire"))          # no absolute expiry sent for unlimited
        self.assertTrue(row["subscription_url"].endswith("/sub/subtok-am_user1"))
        # Repeated create is idempotent: adopt the remote account and reconcile
        # requested settings instead of failing on USER_ALREADY_EXISTS.
        again = p.create_user(username="am_user1", quota_bytes=5 * GB, group_ids=[1])
        self.assertEqual(again["username"], "am_user1")
        self.assertEqual(self.srv.users["am_user1"]["data_limit"], 5 * GB)
        self.assertEqual(self.srv.users["am_user1"]["group_ids"], [1])

    def test_05_expiry_in_seconds_and_on_hold(self):
        p = self._prov()
        p.create_user(username="am_user2", quota_bytes=0, expire_ms=1_700_000_000_000, group_ids=[1])
        self.assertEqual(self.srv.users["am_user2"]["expire"], 1_700_000_000)
        p.create_user(username="am_user3", quota_bytes=0, expire_ms=-5 * 86400 * 1000, group_ids=[1])
        row = self.srv.users["am_user3"]
        self.assertEqual(row["status"], "on_hold")
        self.assertEqual(row["on_hold_expire_duration"], 5 * 86400)
        self.assertFalse(row.get("expire"))

    def test_06_get_user_normalization(self):
        p = self._prov()
        u = p.get_user("am_user1")
        self.assertIsNotNone(u)
        self.assertEqual(u["remote_id"], "100")
        self.assertEqual(u["sub_token"], "subtok-am_user1")
        self.assertIsNone(p.get_user("ghost-user"))
        # by-id path
        u2 = p.get_user("am_user1", remote_id="100")
        self.assertEqual(u2["username"], "am_user1")

    def test_07_update_user_partial(self):
        p = self._prov()
        p.update_user("am_user1", "100", quota_bytes=5 * GB, expire_ms=1_800_000_000_000)
        row = self.srv.users["am_user1"]
        self.assertEqual(row["data_limit"], 5 * GB)
        self.assertEqual(row["expire"], 1_800_000_000)
        p.set_enabled("am_user1", "100", enabled=False)
        self.assertEqual(self.srv.users["am_user1"]["status"], "disabled")
        p.set_enabled("am_user1", "100", enabled=True)
        self.assertEqual(self.srv.users["am_user1"]["status"], "active")

    def test_08_delete_user(self):
        p = self._prov()
        p.delete_user("am_user3", self.srv.users["am_user3"]["id"])
        self.assertNotIn("am_user3", self.srv.users)
        with self.assertRaises(PanelNotFound):
            p.delete_user("am_user3", "999")

    def test_09_config_links_via_sub_raw(self):
        p = self._prov()
        self.srv.users.setdefault("am_user1", dict(id=100, username="am_user1", status="active",
                                                   used_traffic=0, data_limit=0, expire=0, group_ids=[1, 2],
                                                   subscription_url="http://pg.local:2096/sub/subtok-am_user1"))
        self.srv.users["am_user1"]["_links"] = ["vless://uuid1@host:443?type=tcp#A", "vmess://b64body"]
        links = p.config_links("am_user1", "100", sub_token="subtok-am_user1")
        self.assertEqual(links, ["vless://uuid1@host:443?type=tcp#A", "vmess://b64body"])
        # dedupe
        self.srv.users["am_user1"]["_links"] = ["vless://x"] * 3
        self.assertEqual(p.config_links("am_user1", "100", sub_token="subtok-am_user1"), ["vless://x"])
        # empty body -> no links, not an error
        self.srv.users["am_user1"]["_links"] = []
        self.assertEqual(p.config_links("am_user1", "100", sub_token="subtok-am_user1"), [])
        # base64 body is decoded like the real subscription endpoint
        raw = base64.b64encode(b"vless://y\nvless://z").decode()
        self.srv.users["am_user1"]["_links_b64"] = raw
        links = p.config_links("am_user1", "100", sub_token="subtok-am_user1", client_type="b64test")
        self.assertEqual(links, ["vless://y", "vless://z"])

    def test_10_list_users_usage_and_pagination(self):
        p = self._prov()
        self.srv.users["am_user1"]["used_traffic"] = 3 * GB
        for i in range(6):
            p.create_user(username=f"page_user_{i}", group_ids=[1])
        users = p.list_users(limit=2)
        names = [u["username"] for u in users]
        self.assertIn("am_user1", names)
        self.assertEqual(len(names), 8)   # am_user1 + am_user2 (am_user3 deleted in test_08) + 6 pages
        u = next(u for u in users if u["username"] == "am_user1")
        self.assertEqual(u["used"], 3 * GB)

    def test_11_api_key_auth_via_x_api_key(self):
        p = self._prov(token="valid-api-key", username="", pw="")
        before = self.srv.hits["/api/admin/token"]
        h = p.test_connection()
        self.assertTrue(h["ok"])
        self.assertEqual(self.srv.hits["/api/admin/token"], before)  # no JWT login attempted

    def test_11b_wrong_stored_api_key_falls_back_to_login(self):
        # A stale API key must not block a panel whose admin login is valid.
        p = self._prov(token="stale-wrong-key")
        before = self.srv.hits["/api/admin/token"]
        h = p.test_connection()
        self.assertTrue(h["ok"])
        self.assertEqual(self.srv.hits["/api/admin/token"], before + 1)   # JWT login used

    def test_11c_wrong_api_key_without_credentials_is_explained(self):
        from providers.pasarguard import PanelAuthError
        p = self._prov(token="stale-wrong-key", username="", pw="")
        with self.assertRaises(PanelAuthError) as cm:
            p.test_connection()
        self.assertIn("کلید API", str(cm.exception))

    def test_09b_raw_disabled_falls_back_to_links(self):
        # PasarGuard returns an empty /raw body when allow_browser_config is off;
        # the configs must still be read from /links.
        from unittest import mock
        p = self._prov()
        calls = []

        class R:
            def __init__(self, text):
                self.text = text

        def fake_call(method, path, **kw):
            calls.append(path)
            if path.endswith("/raw"):
                return R("")
            if path.endswith("/links"):
                return R("vless://uuid@h:443#a\nvmess://xx\n")
            raise AssertionError(path)

        with mock.patch.object(p, "_call", side_effect=fake_call):
            links = p.config_links("am_user1", "100", sub_token="subtok-am_user1")
        self.assertEqual(links, ["vless://uuid@h:443#a", "vmess://xx"])
        self.assertEqual(calls, ["/sub/subtok-am_user1/raw", "/sub/subtok-am_user1/links"])

    def test_12_unreachable_panel(self):
        with self.assertRaises(PanelUnreachable):
            providers.get_provider(mk_panel(self.srv, url="http://127.0.0.1:59977")).test_connection()

    def test_system_traffic_total_matches_pasarguard_dashboard(self):
        self.srv.system = {"incoming_bandwidth": 3 * GB, "outgoing_bandwidth": 5 * GB, "total_user": 7}
        try:
            self.assertEqual(self._prov().system_traffic_total(), 8 * GB)
            self.srv.system = {"obj": {"incoming_bandwidth": 1, "outgoing_bandwidth": 2}}
            self.assertEqual(self._prov().system_traffic_total(), 3)
            self.srv.system = {"total_user": 1}                  # no bandwidth fields
            self.assertIsNone(self._prov().system_traffic_total())
            self.srv.system = None                               # old build -> 404
            self.assertIsNone(self._prov().system_traffic_total())
        finally:
            self.srv.system = None


class AppPanelApiTests(unittest.TestCase):
    """PasarGuard panels through the AMPanel API (add/test/resources endpoints)."""

    @classmethod
    def setUpClass(cls):
        cls.srv = FakePasarGuard()
        cls.c = xp.app.test_client()
        r = cls.c.post("/api/login", json={"username": "owner", "password": "test-owner-password-123"})
        assert r.status_code == 200, r.get_json()
        r = cls.c.post("/api/panels", json=dict(name="PG API", url=cls.srv.url(),
                                                username=PG_USER, password=PG_PASS, ptype="pasarguard"))
        assert r.status_code == 200, r.get_json()
        cls.pid = r.get_json()["id"]

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def test_01_add_and_list(self):
        r = self.c.get("/api/panels")
        rows = {x["id"]: x for x in r.get_json()}
        self.assertEqual(rows[self.pid]["ptype"], "pasarguard")
        self.assertTrue(rows[self.pid]["enabled"])
        self.assertGreater(rows[self.pid]["last_ok_at"], 0)

    def test_02_bad_creds_rejected_at_add(self):
        # different base_path -> distinct panel URL (duplicate-URL guard must not trigger)
        r = self.c.post("/api/panels", json=dict(name="bad", url=self.srv.url(), base_path="/pgx",
                                                 username=PG_USER, password="WRONG", ptype="pasarguard"))
        self.assertEqual(r.status_code, 502)
        self.assertIn("پاسارگارد", r.get_json()["error"])

    def test_03_resources_endpoint(self):
        r = self.c.get(f"/api/panels/{self.pid}/resources")
        self.assertEqual(r.status_code, 200)
        rows = r.get_json()
        self.assertEqual([x["rid"] for x in rows], ["1", "2"])
        self.assertTrue(all(x["rtype"] == "group" for x in rows))

    def test_04_test_endpoint(self):
        r = self.c.post(f"/api/panels/{self.pid}/test", json={})
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertEqual(j["ok"], 1)
        self.assertEqual(j["groups"], 3)

    def test_05_refresh_endpoint(self):
        r = self.c.post(f"/api/panels/{self.pid}/resources/refresh", json={})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["count"], 3)
        with xp.db() as c:
            n = c.execute("SELECT COUNT(*) FROM panel_resources WHERE panel_id=?", (self.pid,)).fetchone()[0]
        self.assertEqual(n, 3)

    def test_06_enabled_toggle(self):
        r = self.c.put(f"/api/panels/{self.pid}", json={"enabled": False})
        self.assertEqual(r.status_code, 200)
        rows = {x["id"]: x for x in self.c.get("/api/panels").get_json()}
        with xp.db() as c:
            stored = c.execute("SELECT enabled,typeof(enabled) AS value_type FROM panels WHERE id=?", (self.pid,)).fetchone()
        self.assertFalse(
            rows[self.pid]["enabled"],
            f"Panel enabled state did not persist: edit_response={r.get_json()!r}, "
            f"api={rows[self.pid]['enabled']!r}, db={stored['enabled']!r}, type={stored['value_type']!r}"
        )
        r = self.c.put(f"/api/panels/{self.pid}", json={"enabled": True})
        self.assertEqual(r.status_code, 200)
        rows = {x["id"]: x for x in self.c.get("/api/panels").get_json()}
        self.assertTrue(rows[self.pid]["enabled"])

    def test_07_sync_snapshot_builds_clients_map(self):
        self.srv.users.setdefault("am_user1", dict(id=900, username="am_user1", status="active",
                                                   used_traffic=0, data_limit=0, expire=0,
                                                   group_ids=[1, 2],
                                                   subscription_url="http://pg.local:2096/sub/subtok-am_user1"))
        self.srv.users["am_user1"]["used_traffic"] = 2 * GB
        self.srv.users["am_user1"]["data_limit"] = 10 * GB
        snap = xp.SYNC.refresh_force(self.pid, timeout=30)
        self.assertEqual(snap["status"], "connected")
        self.assertIn("am_user1", snap["clients"])
        row = snap["clients"]["am_user1"]
        self.assertEqual(row["down"], 2 * GB)
        self.assertEqual(row["ibs"], [1, 2])

    def test_08_xui_guard_blocks_xui_calls_on_pg_panel(self):
        p = xp.panel_row(self.pid)
        with self.assertRaises(xp.XErr):
            xp.xui(p, "GET", "/panel/api/inbounds/list")


class FakeOddPanel:
    """Configurable impostor/odd panel for the connection-diagnosis tests:
    token route like Marzban/PasarGuard, configurable 404s on admin/groups,
    optional HTML root page and OpenAPI schema under a custom prefix."""

    def __init__(self, *, admin_ok=True, groups_ok=True, html_root=False,
                 openapi_prefix="", bare_list=False):
        self.admin_ok, self.groups_ok = admin_ok, groups_ok
        self.html_root, self.openapi_prefix, self.bare_list = html_root, openapi_prefix, bare_list
        self.groups = [dict(id=1, name="G1", inbound_tags=["X"], is_disabled=False, total_users=0)]
        me = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _json(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                # This fake HTTP/1.1 server is reused across test cases.
                # Close every response to prevent stale keep-alive sockets.
                self.send_header("Connection", "close")
                self.close_connection = True
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                if self.path == "/api/admin/token":
                    ln = int(self.headers.get("Content-Length") or 0)
                    form = dict(x.split("=", 1) for x in self.rfile.read(ln).decode().split("&") if "=" in x)
                    if form.get("username") == PG_USER and form.get("password") == PG_PASS:
                        self._json(200, {"access_token": "valid-jwt", "token_type": "bearer"})
                    else:
                        self._json(401, {"detail": "WRONG_USERNAME_OR_PASSWORD"})
                    return
                self._json(404, {"detail": "not found"})

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/":
                    if me.html_root:
                        body = b"<html><body>dashboard</body></html>"
                        self.send_response(200)
                        self.send_header("Content-Type", "text/html")
                        self.send_header("Content-Length", str(len(body)))
                        self.send_header("Connection", "close")
                        self.close_connection = True
                        self.end_headers()
                        self.wfile.write(body)
                    else:
                        self._json(404, {"detail": "not found"})
                    return
                if path in ("/api/openapi.json", "/openapi.json"):
                    if me.openapi_prefix:
                        pre = me.openapi_prefix
                        self._json(200, {"paths": {pre + "/api/groups/simple": {"get": {}},
                                                   pre + "/api/user/{username}": {"get": {}}}})
                    else:
                        self._json(404, {"detail": "not found"})
                    return
                if path.startswith("/api/"):
                    h = self.headers.get("Authorization", "") or ""
                    k = self.headers.get("X-API-Key", "") or ""
                    if h != "Bearer valid-jwt" and k != "valid-api-key":
                        self._json(401, {"detail": "unauthorized"})
                        return
                if path == "/api/admin":
                    if me.admin_ok:
                        self._json(200, {"username": PG_USER, "is_sudo": True})
                    else:
                        self._json(404, {"detail": "not found"})
                    return
                if path in ("/api/groups/simple", "/api/groups"):
                    if me.groups_ok:
                        if me.bare_list:
                            self._json(200, me.groups)
                        else:
                            self._json(200, {"groups": me.groups, "total": len(me.groups)})
                    else:
                        self._json(404, {"detail": "not found"})
                    return
                self._json(404, {"detail": "not found"})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading_daemon = __import__("threading")
        self.t = threading_daemon.Thread(target=self.srv.serve_forever, daemon=True)
        self.t.start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()

    def url(self):
        return f"http://127.0.0.1:{self.port}"


class ProviderDiagnosisTests(unittest.TestCase):
    """Connection-test diagnosis: old builds without /api/admin, Marzban-like
    impostors, base-path OpenAPI discovery and bare-list group responses."""

    @classmethod
    def setUpClass(cls):
        cls.odd = FakeOddPanel(html_root=True)          # admin+groups OK (no /api/admin case uses flags)

    @classmethod
    def tearDownClass(cls):
        cls.odd.close()

    def _p(self, srv, **over):
        return providers.get_provider(mk_panel(srv, **over))

    def test_01_no_admin_route_connects_via_group_fallback(self):
        self.odd.admin_ok = False
        self.odd.groups_ok = True
        try:
            h = self._p(self.odd).test_connection()
            self.assertTrue(h["ok"])
            res, _ = self._p(self.odd).list_resources(fresh=True)
            self.assertEqual([r["rid"] for r in res], ["1"])
        finally:
            self.odd.admin_ok = True

    def test_02_marzban_like_panel_reports_diagnosis(self):
        self.odd.groups_ok = False
        try:
            with self.assertRaises(PanelUnreachable) as cm:
                self._p(self.odd).test_connection()
            msg = str(cm.exception)
            self.assertIn("Marzban", msg)
            self.assertIn("گروه", msg)
            self.assertIn("/api/groups/simple", msg)
        finally:
            self.odd.groups_ok = True

    def test_03_base_path_openapi_discovery(self):
        srv = FakeOddPanel(html_root=True, groups_ok=False, openapi_prefix="/pg")
        try:
            with self.assertRaises(PanelUnreachable) as cm:
                self._p(srv).test_connection()
            msg = str(cm.exception)
            self.assertIn("/pg", msg)
            self.assertIn(srv.url() + "/pg", msg)
        finally:
            srv.close()

    def test_04_api_key_mode_tells_user_to_try_credentials(self):
        srv = FakeOddPanel(html_root=True, groups_ok=False, admin_ok=False)
        try:
            with self.assertRaises(PanelUnreachable) as cm:
                self._p(srv, token="valid-api-key", username="", pw="").test_connection()
            self.assertIn("API Key", str(cm.exception))
        finally:
            srv.close()

    def test_05_bare_list_groups_response_tolerated(self):
        self.odd.bare_list = True
        try:
            res, saw = self._p(self.odd).list_resources(fresh=True)
            self.assertEqual(len(res), 1)
            self.assertFalse(saw)
        finally:
            self.odd.bare_list = False


if __name__ == "__main__":
    unittest.main()
