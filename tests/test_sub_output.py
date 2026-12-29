import base64, json, os, sys, tempfile, time, unittest
from datetime import datetime
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import subformat as sf  # noqa: E402

OWNER = {"username": "owner", "password": "test-owner-password-123"}
GB = xp.GB
KEYS = ("sub_encode", "sub_remark_model", "sub_remark_template", "sub_show_identity", "sub_dummy_node", "sub_month_end",
        "sub_expired_template", "sub_depleted_template", "sub_update_interval", "sub_rate_limit", "sub_rate_per_min",
        "sub_external_ua", "sub_trusted_proxies", "panel_timezone", "sub_title", "sub_announce", "sub_domain",
        "sub_port", "sub_path")

VLESS = "vless://11111111-2222-3333-4444-555555555555@h.example.com:443?type=tcp&security=none#{}"


def vmess(ps):
    obj = {"v": "2", "ps": ps, "add": "h.example.com", "port": "443", "id": "11111111-2222-3333-4444-555555555555"}
    return "vmess://" + base64.b64encode(json.dumps(obj).encode()).decode()


def post(c, url, body=None):
    return c.post(url, data=json.dumps(body or {}), content_type="application/json")


def make_info(**kw):
    info = dict(email="john", sub_id="abc123", panel="P", volume=50.0, up=2 * GB, down=6.4 * GB, used=8.4,
                expiry=int(time.time() + 11.5 * 86400), enable=True, expired=False, exhausted=False, panel_ok=True,
                title="", announce="")
    info.update(kw)
    return info


class Base(unittest.TestCase):
    links = [VLESS.format("Germany-john"), VLESS.format("Finland-john"), vmess("Dutch-john")]
    info = None

    def setUp(self):
        xp._setting_set({k: "" for k in KEYS})
        xp._SUB_LIMITER.reset()
        self.c = xp.app.test_client()
        self.info = make_info()
        self._p = [mock.patch.object(xp, "_sub_ctx", side_effect=lambda t: ({"id": 1, "name": "P"}, [{"email": "john"}]) if t == "abc123" else None),
                   mock.patch.object(xp, "_sub_info", side_effect=lambda p, rows: dict(self.info)),
                   mock.patch.object(xp, "_sub_links", side_effect=lambda p, rows, info: list(self.links))]
        for m in self._p:
            m.start()
        self.addCleanup(lambda: [m.stop() for m in self._p])

    def fetch(self, path="/s/abc123", **kw):
        return self.c.get(path, headers={"User-Agent": "v2rayNG/1.8.5"}, **kw)

    def body_links(self, r, encoded=True):
        text = r.get_data(as_text=True)
        if encoded:
            text = base64.b64decode(text + "=" * (-len(text) % 4)).decode()
        return [l for l in text.splitlines() if l]

    @staticmethod
    def remarks(links):
        return [sf.get_remark(l) for l in links]

    def login(self):
        self.assertEqual(post(self.c, "/api/login", OWNER).status_code, 200)


class Defaults(Base):
    def test_default_output_is_unchanged(self):
        r = self.fetch()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.body_links(r), self.links)                    # Base64 body, remarks untouched
        self.assertEqual(r.headers["Profile-Update-Interval"], "12")
        self.assertIn(f"expire={self.info['expiry']}", r.headers["Subscription-Userinfo"])

    def test_encode_off_serves_plain_text_and_query_overrides(self):
        xp._setting_set({"sub_encode": "0"})
        r = self.fetch()
        self.assertEqual(r.get_data(as_text=True).splitlines(), self.links)
        self.assertEqual(self.body_links(self.fetch(query_string={"b64": "1"})), self.links)   # ?b64 forces Base64
        xp._setting_set({"sub_encode": "1"})
        self.assertEqual(self.fetch(query_string={"plain": "1"}).get_data(as_text=True).splitlines(), self.links)

    def test_update_interval_header(self):
        xp._setting_set({"sub_update_interval": "3"})
        self.assertEqual(self.fetch().headers["Profile-Update-Interval"], "3")
        self.assertEqual(self.c.get("/raw/abc123").headers["Profile-Update-Interval"], "3")


class RemarkTemplate(Base):
    TPL = "{{INBOUND}}-{{EMAIL}}|📊{{TRAFFIC_LEFT}}|⏳{{DAYS_LEFT}}D"

    def test_usage_only_on_first_link_identity_per_setting(self):
        xp._setting_set({"sub_remark_template": self.TPL})
        rem = self.remarks(self.body_links(self.fetch()))
        self.assertEqual(rem[0], "Germany-john|📊41.60GB|⏳12D")
        self.assertEqual(rem[1:], ["Finland", "Dutch"])                       # identity off -> only first link has it
        xp._setting_set({"sub_show_identity": "1"})
        rem = self.remarks(self.body_links(self.fetch()))
        self.assertEqual(rem, ["Germany-john|📊41.60GB|⏳12D", "Finland-john", "Dutch-john"])

    def test_vmess_remark_is_rewritten_inside_the_json(self):
        xp._setting_set({"sub_remark_template": "{{INBOUND}}|{{TRAFFIC_LEFT}}", "sub_show_identity": "1"})
        links = self.body_links(self.fetch())
        self.assertTrue(links[2].startswith("vmess://"))
        self.assertEqual(sf.get_remark(links[2]), "Dutch")

    def test_unlimited_account(self):
        self.info = make_info(volume=0.0, expiry=0)
        xp._setting_set({"sub_remark_template": self.TPL})
        self.assertEqual(self.remarks(self.body_links(self.fetch()))[0], "Germany-john|📊∞|⏳∞D")

    def test_remark_model_changes_internally_built_links(self):
        ib = {"remark": "Germany"}
        self.assertEqual(xp._remark(ib, "john", "x"), "Germany-john-x")        # default == old behaviour
        xp._setting_set({"sub_remark_model": "_ei"})
        self.assertEqual(xp._remark(ib, "john", "x"), "john_Germany")


class DummyNode(Base):
    def setUp(self):
        super().setUp()
        xp._setting_set({"sub_dummy_node": "1", "sub_remark_template": RemarkTemplate.TPL})

    def test_info_goes_to_a_separate_socks_entry_at_the_top(self):
        links = self.body_links(self.fetch())
        self.assertEqual(len(links), 4)
        self.assertTrue(links[0].startswith("socks://"))
        self.assertEqual(sf.get_remark(links[0]), "john|📊41.60GB|⏳12D")
        self.assertEqual(self.remarks(links[1:]), ["Germany", "Finland", "Dutch"])    # no usage on real links

    def test_expired_returns_only_the_status_config(self):
        self.info = make_info(expired=True, expiry=int(datetime(2026, 9, 1).timestamp()))
        links = self.body_links(self.fetch())
        self.assertEqual(len(links), 1)
        self.assertTrue(sf.get_remark(links[0]).startswith("⛔ john | Expired: 2026-0"))

    def test_expired_status_even_when_no_real_links(self):
        self.info = make_info(expired=True, expiry=int(time.time()) - 5)
        with mock.patch.object(xp, "_sub_links", return_value=[]):
            r = self.fetch()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(self.body_links(r)), 1)

    def test_depleted_template(self):
        self.info = make_info(exhausted=True, used=50.0)
        xp._setting_set({"sub_depleted_template": "STOP {{EMAIL}} {{TRAFFIC_USED}}/{{TRAFFIC_TOTAL}}"})
        links = self.body_links(self.fetch())
        self.assertEqual(len(links), 1)
        self.assertEqual(sf.get_remark(links[0]), "STOP john 50.00GB/50.00GB")

    def test_without_dummy_expired_subscriptions_keep_serving_real_links(self):
        xp._setting_set({"sub_dummy_node": "0"})
        self.info = make_info(expired=True)
        self.assertEqual(len(self.body_links(self.fetch())), 3)

    def test_no_links_and_not_ended_is_still_an_error(self):
        with mock.patch.object(xp, "_sub_links", return_value=[]):
            self.assertEqual(self.fetch().status_code, 404)


class MonthEnd(Base):
    def test_header_reports_previous_month_last_second_only_when_enabled(self):
        tz = sf.get_tz("Asia/Tehran")
        exp = int(datetime(2026, 9, 1, 0, 0, 0, tzinfo=tz).timestamp())
        self.info = make_info(expiry=exp)
        xp._setting_set({"panel_timezone": "Asia/Tehran"})
        self.assertIn(f"expire={exp};", self.fetch().headers["Subscription-Userinfo"] + ";")     # default off
        xp._setting_set({"sub_month_end": "1"})
        self.assertIn(f"expire={exp - 1}", self.fetch().headers["Subscription-Userinfo"])
        self.info = make_info(expiry=exp + 3600)                                                   # not a midnight cutoff
        self.assertIn(f"expire={exp + 3600}", self.fetch().headers["Subscription-Userinfo"])

    def test_actual_expiry_semantics_are_untouched(self):
        self.info = make_info(expiry=int(time.time()) + 100)
        xp._setting_set({"sub_month_end": "1"})
        self.assertFalse(self.info["expired"])


class RateLimit(Base):
    def test_off_by_default(self):
        for _ in range(5):
            self.assertEqual(self.fetch().status_code, 200)

    def test_429_with_retry_after_then_recovers(self):
        xp._setting_set({"sub_rate_limit": "1", "sub_rate_per_min": "3"})
        self.assertEqual([self.fetch().status_code for _ in range(3)], [200, 200, 200])
        r = self.fetch()
        self.assertEqual(r.status_code, 429)
        self.assertTrue(1 <= int(r.headers["Retry-After"]) <= 60)
        self.assertEqual(self.c.get("/raw/abc123").status_code, 429)         # every subscription route is covered
        xp._SUB_LIMITER.reset()
        self.assertEqual(self.fetch().status_code, 200)

    def test_probe_token_is_never_limited(self):
        import subdomain
        xp._setting_set({"sub_rate_limit": "1", "sub_rate_per_min": "1"})
        for _ in range(4):
            self.assertEqual(self.c.get("/s/" + subdomain.PROBE_TOKEN).status_code, 200)

    def test_clients_are_counted_by_real_ip_behind_trusted_proxy(self):
        xp._setting_set({"sub_rate_limit": "1", "sub_rate_per_min": "1"})
        a = {"X-Forwarded-For": "1.1.1.1"}
        b = {"X-Forwarded-For": "2.2.2.2"}
        self.assertEqual(self.c.get("/s/abc123", headers=a).status_code, 200)
        self.assertEqual(self.c.get("/s/abc123", headers=a).status_code, 429)
        self.assertEqual(self.c.get("/s/abc123", headers=b).status_code, 200)   # a different client is unaffected

    def test_forged_forwarded_for_from_untrusted_peer_is_ignored(self):
        xp._setting_set({"sub_rate_limit": "1", "sub_rate_per_min": "1"})
        env = {"REMOTE_ADDR": "8.8.8.8"}
        codes = [self.c.get("/s/abc123", headers={"X-Forwarded-For": f"9.9.9.{i}"}, environ_overrides=env).status_code
                 for i in range(3)]
        self.assertEqual(codes, [200, 429, 429])                               # rotating the header does not help

    def test_trusted_proxy_cidrs_unwrap_a_cdn_hop(self):
        xp._setting_set({"sub_rate_limit": "1", "sub_rate_per_min": "1", "sub_trusted_proxies": "173.245.48.0/20"})
        h1 = {"X-Forwarded-For": "5.5.5.5, 173.245.48.9"}
        h2 = {"X-Forwarded-For": "6.6.6.6, 173.245.48.9"}
        self.assertEqual(self.c.get("/s/abc123", headers=h1).status_code, 200)
        self.assertEqual(self.c.get("/s/abc123", headers=h1).status_code, 429)
        self.assertEqual(self.c.get("/s/abc123", headers=h2).status_code, 200)   # same CDN edge, other real client


class ExternalUserAgent(Base):
    def _ua(self):
        resp = mock.Mock(status_code=200, content=VLESS.format("x").encode())
        with mock.patch.object(xp.requests, "get", return_value=resp) as g, \
                mock.patch.object(xp.netguard, "check_url", return_value=None):
            xp._fetch_sub_content({"sub_url": "https://up.example.com/sub/", "verify": 1}, "abc123")
        return g.call_args.kwargs["headers"]["User-Agent"]

    def test_default_and_custom(self):
        self.assertEqual(self._ua(), "v2rayNG/1.8.5")
        xp._setting_set({"sub_external_ua": "Hiddify/2.0"})
        self.assertEqual(self._ua(), "Hiddify/2.0")
        xp._setting_set({"sub_external_ua": ""})
        self.assertEqual(self._ua(), "v2rayNG/1.8.5")


class SettingsApi(Base):
    def setUp(self):
        super().setUp()
        xp.FAILS.clear()
        self.login()

    def save(self, **kw):
        return post(self.c, "/api/sub-settings", kw)

    def test_state_has_defaults_and_preview_matching_the_spec_samples(self):
        v = self.c.get("/api/sub-settings").get_json()
        self.assertTrue(v["encode"])
        self.assertEqual((v["update_interval"], v["rate_limit"], v["rate_per_min"]), (12, False, 60))
        self.assertEqual(v["defaults"]["external_ua"], "v2rayNG/1.8.5")
        self.assertEqual(v["preview"]["expired"], "⛔ john | Expired: 2026-09-01")
        self.assertEqual(v["preview"]["depleted"], "🚫 john | Traffic Depleted | 8.40GB/50.00GB")
        self.assertEqual(v["preview"]["model"], "Germany-john")

    def test_save_and_roundtrip(self):
        r = self.save(encode=False, remark_template="{{INBOUND}}-{{EMAIL}}|📊{{TRAFFIC_LEFT}}|⏳{{DAYS_LEFT}}D",
                      show_identity=True, dummy_node=True, month_end=True, update_interval="6", rate_limit=True,
                      rate_per_min="30", external_ua="Hiddify/2.0", trusted_proxies="10.0.0.0/8, 173.245.48.0/20",
                      timezone="Asia/Tehran", remark_model="_ei")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        v = r.get_json()["settings"]
        self.assertFalse(v["encode"])
        self.assertTrue(v["show_identity"] and v["dummy_node"] and v["month_end"] and v["rate_limit"])
        self.assertEqual((v["update_interval"], v["rate_per_min"], v["external_ua"], v["timezone"], v["remark_model"]),
                         (6, 30, "Hiddify/2.0", "Asia/Tehran", "_ei"))
        self.assertEqual(v["trusted_proxies"].split(), ["10.0.0.0/8", "173.245.48.0/20"])
        self.assertEqual(v["preview"]["remark"], "Germany-john")                 # dummy on: usage lives on the dummy node
        self.assertEqual(v["preview"]["dummy"], "john|📊41.60GB|⏳12D")
        v = self.save(dummy_node=False).get_json()["settings"]
        self.assertEqual(v["preview"]["remark"], "Germany-john|📊41.60GB|⏳12D")
        self.assertEqual(v["preview"]["remark_other"], "Germany-john")             # identity on -> every link keeps it

    def test_partial_save_keeps_other_options(self):
        self.save(update_interval="4", rate_limit=True)
        self.save(title="hello")                                                 # older clients of the API send no options
        v = self.c.get("/api/sub-settings").get_json()
        self.assertEqual((v["update_interval"], v["rate_limit"], v["title"]), (4, True, "hello"))

    def test_validation(self):
        for body in (dict(update_interval="0"), dict(update_interval="9999"), dict(update_interval="x"),
                     dict(rate_per_min="0"), dict(remark_model="ieo"), dict(remark_model="-iie"), dict(remark_model="-x"),
                     dict(timezone="Mars/Base"), dict(trusted_proxies="not-a-cidr"), dict(external_ua="bad\r\nHeader: 1"),
                     dict(external_ua="ü" * 3), dict(external_ua="a" * 201)):
            r = self.save(**body)
            self.assertEqual(r.status_code, 400, body)
            self.assertTrue(r.get_json()["error"])
        v = self.c.get("/api/sub-settings").get_json()                          # nothing half-saved
        self.assertEqual((v["update_interval"], v["timezone"], v["external_ua"]), (12, "", ""))

    def test_blank_values_fall_back_to_defaults(self):
        self.save(update_interval="5", expired_template="X {{EMAIL}}", external_ua="Foo/1")
        self.save(update_interval="", expired_template="", external_ua="")
        v = self.c.get("/api/sub-settings").get_json()
        self.assertEqual(v["update_interval"], 12)
        self.assertEqual(v["expired_template"], sf.DEFAULT_EXPIRED_TEMPLATE)
        self.assertEqual(v["external_ua"], "")

    def test_preview_endpoint_does_not_save(self):
        r = post(self.c, "/api/sub-settings/preview", dict(remark_template="{{EMAIL}}:{{DAYS_LEFT}}", dummy_node=False))
        self.assertEqual(r.get_json()["preview"]["remark"], "john:12")
        self.assertEqual(self.c.get("/api/sub-settings").get_json()["remark_template"], "")
        self.assertEqual(post(self.c, "/api/sub-settings/preview", dict(remark_model="zz")).status_code, 400)

    def test_owner_only(self):
        anon = xp.app.test_client()
        self.assertIn(anon.get("/api/sub-settings").status_code, (401, 403))
        self.assertIn(post(anon, "/api/sub-settings/preview", {}).status_code, (401, 403))


if __name__ == "__main__":
    unittest.main()
