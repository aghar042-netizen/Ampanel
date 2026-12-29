import base64, json, os, socket, sys, tempfile, time, unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import subdomain as sd  # noqa: E402
import requests  # noqa: E402

OWNER = {"username": "owner", "password": "test-owner-password-123"}


def post(c, url, body=None):
    return c.post(url, data=json.dumps(body or {}), content_type="application/json")


def wait(c, key, done, timeout=8):
    end = time.time() + timeout
    while time.time() < end:
        v = c.get("/api/sub-settings").get_json()
        if v[key]["status"] in done:
            return v
        time.sleep(0.05)
    raise AssertionError("timeout waiting for " + key)


class Base(unittest.TestCase):
    def setUp(self):
        xp.FAILS.clear()
        self.c = xp.app.test_client()
        self.assertEqual(post(self.c, "/api/login", OWNER).status_code, 200)
        xp._setting_set({k: "" for k in ("sub_domain", "sub_port", "sub_path", "sub_title", "sub_announce", "sub_ssl_status",
                                         "sub_ssl_error", "sub_applied", "sub_sync", "sub_ssl_steps")})


class DomainAcceptReject(Base):
    def test_link_uses_domain_only_after_ssl_verified(self):
        ok = dict(ok=True, error="", steps=[dict(step="verify", ok=True, msg="x")], expiry=1900000000)
        with mock.patch.object(sd, "provision", return_value=ok) as pv:
            r = post(self.c, "/api/sub-settings", dict(domain="panel.azhdarshop.ir", port="2096", path="/sub/"))
            self.assertEqual(r.status_code, 200)
            v = wait(self.c, "ssl", ("ok", "rejected"))
        self.assertEqual(v["ssl"]["status"], "ok")
        args = pv.call_args
        self.assertEqual(args.args[:3], ("panel.azhdarshop.ir", "https", 2096))
        self.assertEqual(v["example"], "https://panel.azhdarshop.ir:2096/sub/SUB_ID")
        self.assertTrue(v["active"])

    def test_rejected_domain_is_not_used_for_links(self):
        bad = dict(ok=False, error="گواهی SSL معتبر نیست", steps=[], expiry=0)
        with mock.patch.object(sd, "provision", return_value=bad):
            post(self.c, "/api/sub-settings", dict(domain="sub.example.com", port="2096"))
            v = wait(self.c, "ssl", ("ok", "rejected"))
        self.assertEqual(v["ssl"]["status"], "rejected")
        self.assertIn("SSL", v["ssl"]["error"])
        self.assertFalse(v["active"])
        self.assertNotIn("sub.example.com", v["example"])
        self.assertIn("sub.example.com", v["requested"])

    def test_changing_port_reverifies(self):
        ok = dict(ok=True, error="", steps=[], expiry=0)
        with mock.patch.object(sd, "provision", return_value=ok) as pv:
            post(self.c, "/api/sub-settings", dict(domain="a.example.com", port="2096"))
            wait(self.c, "ssl", ("ok",))
            post(self.c, "/api/sub-settings", dict(domain="a.example.com", port="2096", title="x"))   # same → no new job
            time.sleep(0.2)
            self.assertEqual(pv.call_count, 1)
            post(self.c, "/api/sub-settings", dict(domain="a.example.com", port="2097"))
            wait(self.c, "ssl", ("ok",))
            self.assertEqual(pv.call_count, 2)

    def test_clearing_domain_goes_back_to_panel_url(self):
        ok = dict(ok=True, error="", steps=[], expiry=0)
        with mock.patch.object(sd, "provision", return_value=ok):
            post(self.c, "/api/sub-settings", dict(domain="a.example.com"))
            wait(self.c, "ssl", ("ok",))
        v = post(self.c, "/api/sub-settings", dict(domain="")).get_json()["settings"]
        self.assertEqual(v["ssl"]["status"], "none")
        self.assertNotIn("a.example.com", v["example"])

    def test_port_without_domain_requires_domain(self):
        r = post(self.c, "/api/sub-settings", dict(port="2096"))
        self.assertEqual(r.status_code, 400)

    def test_probe_endpoint_answers_on_both_subscription_aliases(self):
        for prefix in ("/s/", "/sub/"):
            with self.subTest(prefix=prefix):
                r = self.c.get(prefix + sd.PROBE_TOKEN)
                self.assertEqual((r.status_code, r.get_data(as_text=True)), (200, sd.PROBE_ANSWER))

    def test_sub_alias_uses_same_subscription_handler(self):
        rules = {r.rule: r.endpoint for r in xp.app.url_map.iter_rules()}
        self.assertEqual(rules["/s/<token>"], rules["/sub/<token>"])
        with (
            mock.patch.object(xp, "_sub_ctx", return_value=(object(), [{"email": "client"}])),
            mock.patch.object(xp, "_sub_info", return_value={"volume": 0, "used": 0, "up": 0, "down": 0,
                "enable": True, "expired": False, "exhausted": False, "expiry": 0, "email": "client",
                "sub_id": "known", "title": "", "announce": ""}),
            mock.patch.object(xp, "_sub_links", return_value=["vless://example"]),
            mock.patch.object(xp, "_wants_html", return_value=False),
            mock.patch.object(xp, "_sub_response", return_value=xp.Response("same-subscription-payload")),
        ):
            r = self.c.get("/sub/known")
        self.assertEqual((r.status_code, r.get_data(as_text=True)), (200, "same-subscription-payload"))

    def test_invalid_subscription_id_returns_404_on_both_aliases(self):
        for prefix in ("/s/", "/sub/"):
            with self.subTest(prefix=prefix):
                r = self.c.get(prefix + "definitely-invalid-token")
                self.assertEqual(r.status_code, 404)

    def test_prefix_middleware_does_not_block_subscription_aliases(self):
        with mock.patch.dict(os.environ, {"PANEL_URI_PATH": "/private-panel/"}):
            for prefix in ("/s/", "/sub/"):
                with self.subTest(prefix=prefix):
                    r = self.c.get(prefix + sd.PROBE_TOKEN)
                    self.assertEqual((r.status_code, r.get_data(as_text=True)),
                                     (200, sd.PROBE_ANSWER))


class Provisioning(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = [mock.patch.object(sd, "NGINX_CONF_DIR", self.tmp.name),
                  mock.patch.object(sd, "ACME_ROOT", os.path.join(self.tmp.name, "acme")),
                  mock.patch.object(sd, "LE_LIVE", os.path.join(self.tmp.name, "live")),
                  mock.patch.object(sd, "have", lambda c: True),
                  mock.patch.object(sd.time, "sleep", lambda s: None),
                  mock.patch.object(sd.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("203.0.113.9", 0))]),
                  mock.patch.object(sd.requests, "get", self._get),
                  mock.patch.object(sd, "cert_expiry", lambda d, p: 1900000000)]
        for x in self.p:
            x.start()
        self.calls, self.dump, self.certbot_rc, self.probe_ok, self.nginx_t_rc = [], "", 0, True, 0
        self.probe_paths = []
        self.p.append(mock.patch.object(sd, "_run", self._run)); self.p[-1].start()
        self.p.append(mock.patch.object(sd, "probe", self._probe)); self.p[-1].start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        self.tmp.cleanup()

    def _get(self, url, **k):
        class R: text = "203.0.113.9"
        return R()

    def _probe(self, domain, scheme, port, path, timeout=8):
        self.probe_paths.append(path)
        return (True, "ok") if self.probe_ok else (False, "گواهی SSL معتبر نیست")

    def _run(self, cmd, timeout=60):
        self.calls.append(cmd)
        if cmd[:2] == ["nginx", "-T"]:
            return 0, self.dump
        if cmd[:2] == ["nginx", "-t"]:
            return self.nginx_t_rc, "bad config" if self.nginx_t_rc else "ok"
        if cmd[0] == "certbot":
            if self.certbot_rc == 0:                      # certbot creates the cert files
                d = os.path.join(sd.LE_LIVE, cmd[cmd.index("-d") + 1]); os.makedirs(d, exist_ok=True)
                open(os.path.join(d, "fullchain.pem"), "w").close()
            return self.certbot_rc, "Challenge failed" if self.certbot_rc else "Congratulations"
        if cmd[0] == "openssl":
            return 1, ""
        return 0, ""

    def conf(self, d, port):
        f = sd.conf_path(d, port)
        return open(f).read() if os.path.exists(f) else None

    def test_https_custom_port_gets_certificate_and_vhost(self):
        free = mock.patch.object(sd, "port_is_free", lambda p: True)
        with free:
            r = sd.provision("sub.example.com", "https", 2096, ["/raw/", "/s/"], email="a@b.co")
        self.assertTrue(r["ok"], r)
        cb = [c for c in self.calls if c[0] == "certbot"][0]
        self.assertIn("--webroot", cb); self.assertIn("a@b.co", cb); self.assertIn("sub.example.com", cb)
        text = self.conf("sub.example.com", 2096)
        self.assertIn("listen 2096 ssl;", text)
        self.assertIn("server_name sub.example.com;", text)
        self.assertIn("location ^~ /sub/ {", text)
        self.assertIn("location ^~ /s/ {", text)
        self.assertEqual(sum(1 for path in ("/sub/", "/s/") if f"location ^~ {path} {{" in text), 2)
        self.assertIn("location / { return 404; }", text)           # panel itself not exposed
        self.assertIn("acme-challenge", text)                        # port-80 block kept for renewals
        self.assertIn("proxy_pass http://127.0.0.1:8080;", text)
        self.assertIn("/s/", self.probe_paths)
        self.assertIn("/sub/", self.probe_paths)

    def test_certbot_failure_rolls_back_and_rejects(self):
        self.certbot_rc = 1
        with mock.patch.object(sd, "port_is_free", lambda p: True):
            r = sd.provision("sub.example.com", "https", 2096, ["/raw/", "/s/"])
        self.assertFalse(r["ok"])
        self.assertIn("SSL", r["error"])
        self.assertIsNone(self.conf("sub.example.com", 2096))

    def test_busy_port_is_rejected(self):
        s = socket.socket(); s.bind(("0.0.0.0", 0)); s.listen(1)
        try:
            r = sd.provision("sub.example.com", "https", s.getsockname()[1], ["/raw/", "/s/"])
        finally:
            s.close()
        self.assertFalse(r["ok"])
        self.assertIn("استفاده", r["error"])
        self.assertFalse([c for c in self.calls if c[0] == "certbot"])

    def test_existing_panel_vhost_is_left_alone(self):
        self.dump = "server {\n listen 443 ssl;\n server_name am.example.com;\n location / { proxy_pass http://127.0.0.1:8080; }\n}"
        r = sd.provision("am.example.com", "https", 0, ["/raw/", "/s/"])
        self.assertTrue(r["ok"], r)
        self.assertIsNone(self.conf("am.example.com", 443))
        self.assertFalse([c for c in self.calls if c[0] == "certbot"])

    def test_unreachable_domain_is_rejected_after_setup(self):
        self.probe_ok = False
        with mock.patch.object(sd, "port_is_free", lambda p: True):
            r = sd.provision("sub.example.com", "https", 2096, ["/raw/", "/s/"])
        self.assertFalse(r["ok"])
        self.assertIn("SSL", r["error"])

    def test_nginx_test_failure_rolls_back(self):
        self.nginx_t_rc = 1
        with mock.patch.object(sd, "port_is_free", lambda p: True):
            r = sd.provision("sub.example.com", "http", 2096, ["/raw/", "/s/"])
        self.assertFalse(r["ok"])
        self.assertIsNone(self.conf("sub.example.com", 2096))

    def test_ip_with_https_rejected_and_http_plain_vhost(self):
        self.assertFalse(sd.provision("1.2.3.4", "https", 0, ["/s/"])["ok"])
        with mock.patch.object(sd, "port_is_free", lambda p: True):
            r = sd.provision("1.2.3.4", "http", 2096, ["/raw/", "/s/"])
        self.assertTrue(r["ok"], r)
        self.assertIn("listen 2096;", self.conf("1.2.3.4", 2096))

    def test_old_vhost_removed_when_domain_changes(self):
        with mock.patch.object(sd, "port_is_free", lambda p: True):
            sd.provision("old.example.com", "http", 2096, ["/raw/", "/s/"])
            self.assertIsNotNone(self.conf("old.example.com", 2096))
            sd.provision("new.example.com", "http", 2097, ["/raw/", "/s/"])
        self.assertIsNone(self.conf("old.example.com", 2096))
        self.assertIsNotNone(self.conf("new.example.com", 2097))

    def test_probe_reports_insecure_certificate(self):
        self.p[-1].stop(); self.p.pop()                       # use the real probe
        with mock.patch.object(sd.requests, "get", side_effect=requests.exceptions.SSLError("certificate verify failed")):
            ok, msg = sd.probe("sub.example.com", "https", 2096, "/sub/")
        self.assertFalse(ok); self.assertIn("ناامن", msg)


class SanaeiSync(Base):
    PANEL = dict(id=1, name="sanaei", url="https://x:2053", pw="", token="", verify=0)

    def _calls(self, obj, update_ok=True):
        log = []

        def fake(p, method, path, **kw):
            log.append((path, kw.get("json")))
            class R:
                def json(s):
                    if path.endswith("/all"):
                        return {"success": True, "obj": dict(obj)}
                    return {"success": update_ok, "msg": "" if update_ok else "nope"}
            return R()
        return log, fake

    def test_title_and_announce_written_to_3xui(self):
        log, fake = self._calls({"subTitle": "", "subAnnounce": "", "webPort": 2053})
        with mock.patch.object(xp, "xui", fake):
            msg = xp._push_sub_text_one(self.PANEL, "{{EMAIL}} VPN", "Hello {{SUB_ID}}")
        upd = [x for x in log if x[0].endswith("/update")][0]
        self.assertEqual(upd[0], "/panel/setting/update")
        self.assertEqual((upd[1]["subTitle"], upd[1]["subAnnounce"], upd[1]["webPort"]), ("{{EMAIL}} VPN", "Hello {{SUB_ID}}", 2053))
        self.assertIn("subTitle", msg)

    def test_unchanged_does_not_update(self):
        log, fake = self._calls({"subTitle": "T", "subAnnounce": "A"})
        with mock.patch.object(xp, "xui", fake):
            self.assertIn("یکسان", xp._push_sub_text_one(self.PANEL, "T", "A"))
        self.assertFalse([x for x in log if x[0].endswith("/update")])

    def test_old_3xui_without_fields_is_reported(self):
        log, fake = self._calls({"webPort": 1})
        with mock.patch.object(xp, "xui", fake), self.assertRaises(xp.XErr):
            xp._push_sub_text_one(self.PANEL, "T", "A")

    def test_save_triggers_background_sync_and_reports_per_panel(self):
        with xp.db() as c:
            c.execute("DELETE FROM panels")
            c.execute("INSERT INTO panels(id,name,url,username,pw,verify) VALUES(1,'sanaei','https://x:2053','u',?,0)", (xp.enc("pw"),))
        log, fake = self._calls({"subTitle": "", "subAnnounce": ""})
        with mock.patch.object(xp, "xui", fake):
            post(self.c, "/api/sub-settings", dict(title="{{EMAIL}}", announce="hi"))
            v = wait(self.c, "sync", ("done",))
        self.assertEqual([(r["panel"], r["ok"]) for r in v["sync"]["results"]], [("sanaei", True)])


class Headers(Base):
    def test_title_announce_headers_and_tokens(self):
        xp._setting_set({"sub_title": "{{EMAIL}} | VPN", "sub_announce": "id {{SHORT_ID}} tg {{TELEGRAM_ID}}"})
        with xp.db() as c:
            c.execute("DELETE FROM clients"); c.execute("DELETE FROM panels")
            c.execute("INSERT INTO panels(id,name,url,username,pw,verify) VALUES(1,'p','https://10.0.0.5:2053','u',?,0)", (xp.enc("pw"),))
            c.execute("INSERT INTO clients(email,admin_id,volume,expiry,panel_id,sub_id,uid) VALUES('cust1',0,5,0,1,'SID1','aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee')")
        rc = lambda p, fresh=True: {"cust1": dict(email="cust1", up=0, down=0, expiryTime=0, enable=True, uid="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", subId="SID1", tgId=777, ibs=[])}
        with mock.patch.object(xp, "remote_clients", rc), mock.patch.object(xp, "_sub_links", lambda *a: ["vless://x@h:1#n"]):
            r = self.c.get("/s/SID1", headers={"User-Agent": "v2rayNG"})
        dec = lambda h: base64.b64decode(h[7:]).decode()
        self.assertEqual(dec(r.headers["Profile-Title"]), "cust1 | VPN")
        self.assertEqual(dec(r.headers["Announce"]), "id aaaaaaaa tg 777")


if __name__ == "__main__":
    unittest.main()
