"""End-to-end tests for client fetching against a *real HTTP* fake 3x-ui server.

The fake speaks the actual wire protocol AMPanel uses (form login + session cookie, 404 for
unauthenticated API calls, JSON envelopes ``{"success":..,"obj":..}``) and can emulate
old/new 3x-ui APIs, slow/broken panels, invalid JSON, session expiry and duplicated clients.
"""
import os, sys, json, time, socket, tempfile, threading, unittest, logging
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "sync.db")
os.environ["AMPANEL_SYNC_BG"] = "0"          # no background loop thread inside tests
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import panelsync  # noqa: E402

GB = 1024 ** 3
PANEL_PASS = "secret-pass-xyz-987"
OWNER = {"username": os.environ["OWNER_USER"], "password": os.environ["OWNER_PASS"]}


def mk_inbound(iid, emails, usage=None, exp=0, total=10 * GB, enable=True):
    usage = usage or {}
    clients = [dict(id=f"uuid-{e}", email=e, enable=enable, expiryTime=exp, totalGB=total, subId="sub-" + e) for e in emails]
    stats = [dict(id=1, inboundId=iid, enable=enable, email=e, up=usage.get(e, (0, 0))[0], down=usage.get(e, (0, 0))[1],
                  expiryTime=exp, total=total) for e in emails]
    return dict(id=iid, remark=f"in{iid}", protocol="vless", port=1000 + iid, settings=json.dumps(dict(clients=clients)),
                clientStats=stats)


class FakeXui:
    def __init__(self, inbounds=None, api="new", delay=0.0):
        self.inbounds = inbounds if inbounds is not None else []
        self.api, self.delay = api, delay
        self.bad_json = self.http500 = self.ib_fail = self.clients_fail = False
        self.clients_shape = "items"
        self.hide_ib_clients = False
        self.hits, self.sessions, self.logins = Counter(), set(), 0
        self.conns = []
        self.onlines = []
        me = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self):
                super().setup()
                me.conns.append(self.connection)

            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype="application/json", cookie=None):
                data = body if isinstance(body, bytes) else body.encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                # AMPanel asks for a fresh TCP connection. Advertise the close
                # in the HTTP/1.1 response before closing so urllib3 cannot race
                # the fake server and try a socket it already intends to close.
                if self.headers.get("Connection", "").lower() == "close":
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
                    me.hits["login"] += 1
                    if f.get("username", [""])[0] == "u" and f.get("password", [""])[0] == PANEL_PASS:
                        me.logins += 1
                        tok = f"s{me.logins}"
                        me.sessions.add(tok)
                        return self._send(200, json.dumps(dict(success=True, msg="ok")), cookie=tok)
                    return self._send(200, json.dumps(dict(success=False, msg="wrong")))
                ck = self.headers.get("Cookie", "")
                tok = ck.split("3x-ui=")[-1].split(";")[0] if "3x-ui=" in ck else ""
                if tok not in me.sessions:
                    return self._send(404, "404 page not found", "text/plain")   # 3x-ui hides API when unauthenticated
                me.hits[f"{method} {path}"] += 1
                if me.delay:
                    time.sleep(me.delay)
                if me.http500:
                    return self._send(500, "boom", "text/plain")
                if me.bad_json:
                    return self._send(200, "<html>not json</html>", "text/html")
                ok = lambda obj: self._send(200, json.dumps(dict(success=True, msg="", obj=obj)))
                if path == "/panel/api/inbounds/list" and method == "GET" and me.api == "new":
                    if me.ib_fail:
                        return self._send(200, json.dumps(dict(success=False, msg="db locked", obj=None)))
                    if me.hide_ib_clients:
                        return ok([dict(i, settings=json.dumps(dict(clients=[])), clientStats=[]) for i in me.inbounds])
                    return ok(me.inbounds)
                if path == "/panel/inbound/list" and method == "POST" and me.api == "old":
                    return ok(me.inbounds)
                if path == "/panel/api/clients/list" and method == "GET" and me.api == "new":
                    if me.clients_fail:
                        return self._send(500, "clients exploded", "text/plain")
                    items = []
                    for ib in me.inbounds:
                        for c in json.loads(ib["settings"])["clients"]:
                            st = next(s for s in ib["clientStats"] if s["email"] == c["email"])
                            items.append(dict(email=c["email"], enable=c["enable"], expiryTime=c["expiryTime"], totalGB=c["totalGB"],
                                              subId=c["subId"], inboundIds=[ib["id"]], traffic=dict(up=st["up"], down=st["down"])))
                    if me.clients_shape == "list":
                        return ok(items)
                    if me.clients_shape == "wrapped":
                        return ok(dict(data=dict(records=items, total=len(items))))
                    return ok(dict(items=items, total=len(items)))
                if path in ("/panel/api/clients/onlines", "/panel/api/inbounds/onlines") and method == "POST":
                    return ok(me.onlines)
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
        for cn in self.conns:                      # a dead panel also drops keep-alive sockets
            try:
                cn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class Base(unittest.TestCase):
    def setUp(self):
        self.servers = []
        with xp.db() as c:
            c.execute("DELETE FROM clients")
            c.execute("DELETE FROM panels")
        xp._reset_caches()
        xp._IB_PATH.clear(); xp._MODERN.clear()
        xp.SYNC = panelsync.PanelSync(xp._panel_fetch, xp._all_panel_ids, ttl=20, log=xp.log, background=False)
        self.c = xp.app.test_client()
        r = self.c.post("/api/login", json=OWNER)
        self.assertEqual(r.status_code, 200, r.get_json())

    def tearDown(self):
        for s in self.servers:
            try:
                s.stop()
            except Exception:
                pass

    def server(self, **kw):
        s = FakeXui(**kw)
        self.servers.append(s)
        return s

    def add_panel(self, srv, name="main"):
        r = self.c.post("/api/panels", json=dict(name=name, url=srv.url, username="u", password=PANEL_PASS, verify=False))
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()["id"]

    def settle(self, timeout=10):
        end = time.time() + timeout
        while time.time() < end:
            if not xp.SYNC._inflight:
                return
            time.sleep(0.02)
        self.fail("sync did not settle")

    def clients(self, meta=True):
        r = self.c.get("/api/clients" + ("?meta=1" if meta else ""))
        self.assertEqual(r.status_code, 200)
        return r.get_json()

    def synced(self):
        """first call schedules; wait; second call reads the snapshot."""
        self.clients()
        self.settle()
        return self.clients()


class TestPanelSync(Base):
    # 1
    def test_owner_without_panels(self):
        j = self.clients()
        self.assertEqual(j["clients"], [])
        self.assertEqual(j["panels"], [])
        self.assertEqual(self.clients(meta=False), [])

    # 2 + 10 (new API) + usage/expiry/enable correctness
    def test_single_panel_new_api_values_are_exact(self):
        exp = int((time.time() + 5 * 86400) * 1000)
        srv = self.server(inbounds=[mk_inbound(1, ["alice", "bob"], usage={"alice": (1 * GB, 2 * GB), "bob": (0, 512 * 1024 ** 2)}, exp=exp)])
        srv.onlines = ["alice"]
        pid = self.add_panel(srv)
        j = self.synced()
        self.assertEqual(j["panels"][0]["status"], "connected")
        self.assertEqual(j["panels"][0]["clients_count"], 2)
        self.assertIsNotNone(j["panels"][0]["last_sync"])
        by = {c["email"]: c for c in j["clients"]}
        self.assertEqual(set(by), {"alice", "bob"})
        self.assertAlmostEqual(by["alice"]["used"], 3.0, places=3)
        self.assertAlmostEqual(by["bob"]["used"], 0.5, places=3)
        self.assertEqual(by["alice"]["expiry"], exp)
        self.assertTrue(by["alice"]["enable"])
        self.assertEqual(by["alice"]["volume"], 10.0)
        self.assertTrue(by["alice"]["external"])
        self.assertEqual(by["alice"]["data_state"], "live")
        self.assertIs(by["alice"]["online"], True)
        self.assertIs(by["bob"]["online"], False)
        self.assertEqual(by["alice"]["panel_id"], pid)

    def test_deleted_from_main_panel_is_pruned_from_ampanel_and_stats(self):
        srv = self.server(inbounds=[mk_inbound(1, ["keep", "removed"])])
        pid = self.add_panel(srv)
        self.synced()
        with xp.db() as c:
            for email in ("keep", "removed"):
                c.execute("INSERT INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                          (email, 0, 1, "uuid-" + email, 10, 1, 0, pid, int(time.time())))
        # Simulate deletion in the source 3x-ui panel. Keep an orphan clientStats row:
        # it must not resurrect the deleted account in the panel list or its counts.
        deleted = dict(srv.inbounds[0]["clientStats"][1])
        srv.inbounds = [mk_inbound(1, ["keep"])]
        srv.inbounds[0]["clientStats"].append(deleted)
        xp.SYNC.refresh_now(pid)
        result = self.clients()
        self.assertEqual({x["email"] for x in result["clients"]}, {"keep"})
        self.assertEqual(result["panels"][0]["clients_count"], 1)
        with xp.db() as c:
            remaining = {r["email"] for r in c.execute("SELECT email FROM clients WHERE panel_id=?", (pid,))}
        self.assertEqual(remaining, {"keep"})

    # 9 old API
    def test_old_3xui_api_fallback(self):
        srv = self.server(api="old", inbounds=[mk_inbound(1, ["old1", "old2"])])
        pid = self.add_panel(srv)
        j = self.synced()
        self.assertEqual(j["panels"][0]["status"], "connected")
        self.assertEqual({c["email"] for c in j["clients"]}, {"old1", "old2"})
        self.assertEqual(srv.hits["POST /panel/inbound/list"], 1)
        # the old inbound path and the missing modern API are remembered: no repeated 404 probing
        probes, ib_probes = srv.hits["GET /panel/api/clients/list"], srv.hits["GET /panel/api/inbounds/list"]
        xp.SYNC.refresh_now(pid)
        self.assertEqual(srv.hits["GET /panel/api/clients/list"], probes)
        self.assertEqual(srv.hits["GET /panel/api/inbounds/list"], ib_probes)
        self.assertEqual(srv.hits["POST /panel/inbound/list"], 2)

    # clients/list shape variants
    def test_modern_list_shapes(self):
        for shape in ("items", "list", "wrapped"):
            with self.subTest(shape=shape):
                srv = self.server(inbounds=[mk_inbound(1, ["a", "b", "c"], usage={"a": (1, 2)})])
                srv.clients_shape = shape
                xp._MODERN.clear()
                with xp.db() as c:
                    c.execute("DELETE FROM panels")
                pid = self.add_panel(srv, name="p-" + shape)
                snap = xp.SYNC.refresh_now(pid)
                self.assertEqual(snap["status"], "connected", snap["error"])
                self.assertEqual(len(snap["clients"]), 3)

    # clients exist ONLY in the modern API (inbound payload carries none)
    def test_clients_only_in_modern_api(self):
        srv = self.server(inbounds=[mk_inbound(1, ["x", "y"], usage={"x": (GB, 0)})])
        srv.hide_ib_clients = True
        pid = self.add_panel(srv)
        snap = xp.SYNC.refresh_now(pid)
        self.assertEqual(snap["status"], "connected")
        self.assertEqual(sorted(snap["clients"]), ["x", "y"])
        self.assertAlmostEqual(snap["clients"]["x"]["up"] / GB, 1.0)
        self.assertEqual(snap["source"], "inbounds+clients-api")

    # 3 multiple panels
    def test_multiple_panels(self):
        a = self.server(inbounds=[mk_inbound(1, ["a1", "a2"])])
        b = self.server(inbounds=[mk_inbound(7, ["b1"])])
        self.add_panel(a, "A")
        self.add_panel(b, "B")
        j = self.synced()
        self.assertEqual({p["status"] for p in j["panels"]}, {"connected"})
        self.assertEqual({c["email"] for c in j["clients"]}, {"a1", "a2", "b1"})

    # 4/5/6 main down, secondary down: the other panel still works and the response is immediate
    def test_down_panel_does_not_affect_other_panels(self):
        a = self.server(inbounds=[mk_inbound(1, ["a1"])])
        b = self.server(inbounds=[mk_inbound(2, ["b1"])])
        pa = self.add_panel(a, "A")
        self.add_panel(b, "B")
        self.synced()
        a.stop()
        xp.SYNC.invalidate(pa)
        j = self.synced()
        st = {p["name"]: p for p in j["panels"]}
        self.assertEqual(st["B"]["status"], "connected")
        self.assertEqual(st["A"]["status"], "error")
        self.assertTrue(st["A"]["stale"])                      # old data kept but flagged
        self.assertEqual(st["A"]["data_state"], "stale")
        self.assertIsNotNone(st["A"]["error"])
        self.assertIn(st["A"]["error_type"], ("refused", "network", "timeout"))
        by = {c["email"]: c for c in j["clients"]}
        self.assertEqual(by["a1"]["data_state"], "stale")
        self.assertTrue(by["a1"]["offline"])
        self.assertEqual(by["b1"]["data_state"], "live")

    # 7 slow panel: the HTTP response must not wait for it
    def test_slow_panel_never_blocks_the_request(self):
        fast = self.server(inbounds=[mk_inbound(1, ["fast1"])])
        slow = self.server(inbounds=[mk_inbound(2, ["slow1"])], delay=1.5)
        self.add_panel(fast, "fast")
        self.add_panel(slow, "slow")
        t0 = time.time()
        j = self.clients()                                      # first call: nothing synced yet
        self.assertLess(time.time() - t0, 0.5)
        self.assertTrue(all(p["status"] == "pending" for p in j["panels"]))
        deadline = time.time() + 3
        while time.time() < deadline:                           # fast panel arrives first
            j = self.clients()
            st = {p["name"]: p["status"] for p in j["panels"]}
            if st["fast"] == "connected":
                break
            time.sleep(0.05)
        self.assertEqual(st["fast"], "connected")
        self.assertEqual(st["slow"], "pending")                 # still running, not blocking anybody
        self.assertIn("fast1", {c["email"] for c in j["clients"]})
        self.settle()
        j = self.clients()
        self.assertEqual({p["status"] for p in j["panels"]}, {"connected"})

    # 7b timeout classification (simulated network timeout)
    def test_timeout_is_reported_not_hidden(self):
        srv = self.server(inbounds=[mk_inbound(1, ["t"])])
        pid = self.add_panel(srv)
        real = xp.xui

        def boom(p, method, path, **kw):
            raise xp.XErr("Timeout: پنل پاسخ نداد (فایروال/پورت/آدرس اشتباه)")
        xp.xui = boom
        try:
            snap = xp.SYNC.refresh_now(pid)
        finally:
            xp.xui = real
        self.assertEqual(snap["status"], "error")
        self.assertEqual(snap["error_type"], "timeout")
        j = self.clients()
        self.assertEqual(j["panels"][0]["error_type"], "timeout")
        self.assertIn("Timeout", j["panels"][0]["error"])

    # 8 invalid JSON
    def test_invalid_json_is_an_error(self):
        srv = self.server(inbounds=[mk_inbound(1, ["x"])])
        pid = self.add_panel(srv)
        srv.bad_json = True
        snap = xp.SYNC.refresh_now(pid)
        self.assertEqual(snap["status"], "error")
        self.assertEqual(snap["error_type"], "invalid_json")
        self.assertEqual(snap["clients"], {})

    def test_http_500_is_an_error(self):
        srv = self.server(inbounds=[mk_inbound(1, ["x"])])
        pid = self.add_panel(srv)
        srv.http500 = True
        snap = xp.SYNC.refresh_now(pid)
        self.assertEqual(snap["status"], "error")
        self.assertIn("HTTP 500", snap["error"])

    def test_api_success_false_is_an_error_not_empty_list(self):
        srv = self.server(inbounds=[mk_inbound(1, ["x"])])
        pid = self.add_panel(srv)
        srv.ib_fail = True
        srv.clients_fail = True
        snap = xp.SYNC.refresh_now(pid)
        self.assertEqual(snap["status"], "error")
        self.assertIn("db locked", snap["error"])
        # legacy inbounds() helper no longer converts success:false into []
        p = xp.panel_row(pid)
        xp.IBC.pop(pid, None)
        with self.assertRaises(xp.XErr):
            xp.inbounds(p, fresh=True)

    # one endpoint failing must not remove the user's data
    def test_modern_endpoint_failure_degrades_but_keeps_inbound_users(self):
        srv = self.server(inbounds=[mk_inbound(1, ["keep1", "keep2"])])
        srv.clients_fail = True
        pid = self.add_panel(srv)
        snap = xp.SYNC.refresh_now(pid)
        self.assertEqual(snap["status"], "degraded")
        self.assertEqual(len(snap["clients"]), 2)
        self.assertIn("500", snap["error"])
        j = self.synced()
        self.assertEqual({c["email"] for c in j["clients"]}, {"keep1", "keep2"})
        self.assertEqual(j["panels"][0]["status"], "degraded")

    # 11 many users
    def test_many_clients(self):
        emails = [f"user{i:05d}" for i in range(3000)]
        srv = self.server(inbounds=[mk_inbound(1, emails[:1500]), mk_inbound(2, emails[1500:])])
        pid = self.add_panel(srv)
        t0 = time.time()
        snap = xp.SYNC.refresh_now(pid)
        self.assertEqual(len(snap["clients"]), 3000)
        self.assertLess(time.time() - t0, 5)
        t0 = time.time()
        j = self.clients()
        self.assertEqual(len(j["clients"]), 3000)
        self.assertLess(time.time() - t0, 1.5)

    # 12 repeated refresh: no storm of remote calls
    def test_repeated_page_refresh_does_not_hammer_panel(self):
        srv = self.server(inbounds=[mk_inbound(1, ["r1"])])
        self.add_panel(srv)
        self.synced()
        base = srv.hits["GET /panel/api/inbounds/list"]
        for _ in range(30):
            self.clients()
        self.settle()
        self.assertEqual(srv.hits["GET /panel/api/inbounds/list"], base)    # served from snapshot
        self.assertEqual(srv.logins, 1)

    def test_concurrent_requests_share_one_refresh(self):
        srv = self.server(inbounds=[mk_inbound(1, ["c1"])], delay=0.3)
        pid = self.add_panel(srv)
        results = []
        ths = [threading.Thread(target=lambda: results.append(xp.SYNC.request_refresh(pid))) for _ in range(10)]
        [t.start() for t in ths]; [t.join() for t in ths]
        self.settle()
        self.assertEqual(results.count(True), 1)
        self.assertEqual(srv.hits["GET /panel/api/inbounds/list"], 1)

    # 13 session expiry on the panel side is healed transparently
    def test_expired_panel_session_relogin(self):
        srv = self.server(inbounds=[mk_inbound(1, ["s1"])])
        pid = self.add_panel(srv)
        xp.SYNC.refresh_now(pid)
        srv.sessions.clear()                                    # panel forgot our cookie
        snap = xp.SYNC.refresh_now(pid)
        self.assertEqual(snap["status"], "connected", snap["error"])
        self.assertGreaterEqual(srv.logins, 2)

    def test_wrong_panel_password_reports_auth(self):
        srv = self.server(inbounds=[mk_inbound(1, ["s1"])])
        pid = self.add_panel(srv)
        with xp.db() as c:
            c.execute("UPDATE panels SET pw=? WHERE id=?", (xp.enc("wrong"), pid))
        xp._clear(dict(xp.panel_row(pid), id=pid))
        snap = xp.SYNC.refresh_now(pid)
        self.assertEqual(snap["status"], "error")
        self.assertEqual(snap["error_type"], "auth")

    # 14 duplicates across inbounds
    def test_duplicate_clients_across_inbounds(self):
        srv = self.server(inbounds=[mk_inbound(1, ["dup", "only1"], usage={"dup": (GB, GB)}),
                                    mk_inbound(2, ["dup"], usage={"dup": (GB, GB)})])
        pid = self.add_panel(srv)
        snap = xp.SYNC.refresh_now(pid)
        self.assertEqual(sorted(snap["clients"]), ["dup", "only1"])
        d = snap["clients"]["dup"]
        self.assertEqual(sorted(d["ibs"]), [1, 2])
        self.assertEqual(d["up"] + d["down"], 2 * GB)           # not doubled
        j = self.synced()
        self.assertEqual(len([c for c in j["clients"] if c["email"] == "dup"]), 1)
        self.assertEqual([c for c in j["clients"] if c["email"] == "dup"][0]["inbound_count"], 2)

    # local (SQLite) clients are matched with remote data
    def test_local_clients_get_live_usage(self):
        srv = self.server(inbounds=[mk_inbound(1, ["mine"], usage={"mine": (2 * GB, 0)})])
        pid = self.add_panel(srv)
        with xp.db() as c:
            c.execute("INSERT INTO clients(email,panel_id,admin_id,volume,coef,inbound,expiry,created_at,sub_token,inbounds) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("mine", pid, 0, 20, 2, 1, 0, int(time.time()), "tok123", "[1]"))
        j = self.synced()
        row = [c for c in j["clients"] if c["email"] == "mine"][0]
        self.assertFalse(row["external"])
        # Display usage is coefficient-scaled (4.0 = 2GB real × coef 2) so the
        # usage bar stays proportional to the SOLD volume (20GB), matching
        # _display_quota_used; the real measured bytes stay 1:1 in row["real"]
        # and in the billing ledger.
        self.assertAlmostEqual(row["used"], 4.0, places=3)
        self.assertAlmostEqual(row["real"], 2.0, places=3)     # measured traffic is billed 1:1
        self.assertEqual(row["data_state"], "live")

    # stale data is never presented as fresh; a write invalidates it
    def test_invalidate_marks_dirty_and_refreshes(self):
        srv = self.server(inbounds=[mk_inbound(1, ["a"])])
        pid = self.add_panel(srv)
        xp.SYNC.refresh_now(pid)
        self.assertTrue(xp.SYNC.is_fresh(xp.SYNC.get(pid)))
        srv.inbounds = [mk_inbound(1, ["a", "new"])]
        xp._snap_dirty(pid)
        self.assertFalse(xp.SYNC.is_fresh(xp.SYNC.get(pid)))
        self.clients(); self.settle()
        self.assertIn("new", {c["email"] for c in self.clients()["clients"]})

    def test_write_during_fetch_keeps_snapshot_dirty(self):
        srv = self.server(inbounds=[mk_inbound(1, ["a"])], delay=0.4)
        pid = self.add_panel(srv)
        self.assertTrue(xp.SYNC.request_refresh(pid))
        time.sleep(0.1)
        xp.SYNC.invalidate(pid)                                 # write lands while fetch in flight
        self.settle()
        self.assertTrue(xp.SYNC.get(pid)["dirty"])

    # API surface
    def test_sync_status_is_owner_only_and_matches_real_values(self):
        srv = self.server(inbounds=[mk_inbound(1, ["a", "b", "c"])])
        pid = self.add_panel(srv)
        self.synced()
        r = self.c.get("/api/panels/sync-status")
        self.assertEqual(r.status_code, 200)
        p = r.get_json()["panels"][0]
        self.assertEqual((p["panel_id"], p["status"], p["clients_count"], p["error"]), (pid, "connected", 3, None))
        self.assertIsInstance(p["response_time"], int)
        self.assertRegex(p["last_sync"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertTrue(any(e["endpoint"] == "/panel/api/inbounds/list" and e["ok"] for e in p["endpoints"]))
        # a plain admin is refused
        self.c.post("/api/admins", json=dict(username="adm1", password="Admin-Password-123!", volume=10, coef=1, max_clients=5))
        c2 = xp.app.test_client()
        self.assertEqual(c2.post("/api/login", json=dict(username="adm1", password="Admin-Password-123!")).status_code, 200)
        self.assertEqual(c2.get("/api/panels/sync-status").status_code, 403)
        j = c2.get("/api/clients?meta=1").get_json()
        self.assertEqual(j["clients"], [])                      # admin never sees external users
        self.assertTrue(all(p["error"] is None for p in j["panels"]))

    def test_manual_refresh_endpoint(self):
        srv = self.server(inbounds=[mk_inbound(1, ["a"])])
        pid = self.add_panel(srv)
        r = self.c.post("/api/clients/refresh", json={})
        self.assertEqual(r.status_code, 202)
        self.assertEqual(r.get_json()["scheduled"], [pid])
        self.settle()
        self.assertEqual(srv.hits["GET /panel/api/inbounds/list"], 1)

    def test_logs_never_contain_secrets(self):
        srv = self.server(inbounds=[mk_inbound(1, ["a"])])
        pid = self.add_panel(srv)
        with self.assertLogs("ampanel", level="INFO") as cm:
            xp.SYNC.refresh_now(pid)
            srv.stop()
            xp.SYNC.refresh_now(pid)
        text = "\n".join(cm.output)
        self.assertIn("xui panel=", text)
        self.assertIn("endpoint=/panel/api/inbounds/list", text)
        self.assertNotIn(PANEL_PASS, text)
        self.assertNotIn("3x-ui=", text)
        self.assertNotIn("Cookie", text)

    def test_bot_style_call_still_returns_array(self):
        srv = self.server(inbounds=[mk_inbound(1, ["a"])])
        self.add_panel(srv)
        self.synced()
        self.assertIsInstance(self.c.get("/api/clients").get_json(), list)


class TestSessions(Base):
    # 13b AMPanel's own session expiry: clear 401, never an empty client list
    def test_expired_ampanel_session_returns_401_not_empty_list(self):
        c2 = xp.app.test_client()
        r = c2.get("/api/clients?meta=1")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(c2.get("/api/clients").status_code, 401)
        self.assertEqual(c2.get("/api/panels/sync-status").status_code, 401)
        self.assertEqual(c2.post("/api/clients/refresh", json={}).status_code, 401)

    def test_deactivated_admin_session_is_rejected(self):
        self.c.post("/api/admins", json=dict(username="adm2", password="Admin-Password-123!", volume=10, coef=1, max_clients=5))
        c2 = xp.app.test_client()
        self.assertEqual(c2.post("/api/login", json=dict(username="adm2", password="Admin-Password-123!")).status_code, 200)
        with xp.db() as c:
            c.execute("UPDATE admins SET active=0 WHERE username='adm2'")
        self.assertEqual(c2.get("/api/clients").status_code, 401)


class TestParsers(unittest.TestCase):
    def test_as_list_variants(self):
        self.assertEqual(panelsync.as_list([1]), [1])
        self.assertEqual(panelsync.as_list({"items": [1]}), [1])
        self.assertEqual(panelsync.as_list({"data": {"records": [2]}}), [2])
        self.assertEqual(panelsync.as_list(None), [])
        self.assertEqual(panelsync.as_list("x"), [])

    def test_modern_flat_and_nested_traffic(self):
        out, sk = panelsync.parse_modern_clients([
            {"email": "a", "up": 1, "down": 2, "inboundIds": [3], "enable": False},
            {"email": "b", "traffic": {"up": 5, "down": 6}, "inboundId": 4},
            {"email": ""}, "junk"])
        self.assertEqual(sk, 2)
        self.assertEqual((out[0]["up"], out[0]["down"], out[0]["inbounds"], out[0]["enable"]), (1, 2, [3], False))
        self.assertEqual((out[1]["up"], out[1]["down"], out[1]["inbounds"]), (5, 6, [4]))


    def test_emails_are_merged_case_insensitively(self):
        import json
        inbounds = [
            {"id": 1, "settings": json.dumps({"clients": [{"email": "User@Example.com", "expiryTime": 123}]}),
             "clientStats": [{"email": "user@example.com", "up": 10, "down": 20}]},
            {"id": 2, "settings": json.dumps({"clients": [{"email": "USER@example.com", "expiryTime": 123}]}),
             "clientStats": [{"email": "USER@example.com", "up": 10, "down": 20}]},
        ]
        merged, _ = panelsync.merge_inbound_clients(inbounds)
        self.assertEqual(len(merged), 1)
        row = merged["user@example.com"]
        self.assertEqual(row["email"], "User@Example.com")
        self.assertEqual(row["ibs"], [1, 2])
        modern, _ = panelsync.parse_modern_clients([{"email": "USER@EXAMPLE.COM", "up": 10, "down": 20}])
        combined = panelsync.combine(merged, modern)
        self.assertEqual(len(combined), 1)
        self.assertEqual(combined["user@example.com"]["email"], "User@Example.com")

    def test_invalid_settings_string_does_not_crash(self):
        c, info = panelsync.merge_inbound_clients([{"id": 1, "settings": "{not json"}, {"id": 2, "settings": None}, "x"])
        self.assertEqual(c, {})


if __name__ == "__main__":
    unittest.main()
