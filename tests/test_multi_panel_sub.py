"""Aggregated subscription tests (stage 7).

One AMPanel subscription URL must deliver the configs of EVERY bound panel:
3x-ui links are built by AMPanel itself, PasarGuard links come from the user's
own subscription body through the provider (the PasarGuard URL is never
exposed).  Exact duplicates and same-identity configs merge; a failing panel
degrades the response but the other panels keep serving.
"""
import base64
import json
import os
import sys
import tempfile
import unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "subs.db")
os.environ["AMPANEL_SYNC_BG"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import panelsync  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_multi_panel_lifecycle import FakeXui, FakePasarGuard, PANEL_PASS, PG_USER, PG_PASS, OWNER  # noqa: E402

GB = 1024 ** 3
PG_SUB_TOKEN = "subtok-subpg"
XUI_LINK = "vless://11111111-2222-3333-4444-555555555555@pg-node.example.com:8443?security=none#PG-Germany"
XUI_LINK_DUP = XUI_LINK + "&x=1"          # same identity, different query → merged


class SubBase(unittest.TestCase):
    def setUp(self):
        self.servers = []
        with xp.db() as c:
            for t in ("clients", "panels", "client_panel_bindings", "client_resource_bindings"):
                c.execute(f"DELETE FROM {t}")
        xp._reset_caches()
        xp._IB_PATH.clear()
        xp._MODERN.clear()
        xp.SYNC = panelsync.PanelSync(xp._panel_fetch, xp._all_panel_ids, ttl=20, log=xp.log, background=False)
        self.c = xp.app.test_client()
        r = self.c.post("/api/login", json=OWNER)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.xui = self._srv(FakeXui(inbounds=[self._inbound(1, [])]))
        self.pg = self._srv(FakePasarGuard())
        self.pg.sub_bodies["*"] = "\n".join([XUI_LINK, XUI_LINK_DUP, XUI_LINK])  # dup set (any sub token)
        r = self.c.post("/api/panels", json=dict(name="X1", url=self.xui.url, username="u", password=PANEL_PASS))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.xui_pid = r.get_json()["id"]
        r = self.c.post("/api/panels", json=dict(name="P1", url=self.pg.url, username=PG_USER,
                                                 password=PG_PASS, ptype="pasarguard"))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.pg_pid = r.get_json()["id"]

    @staticmethod
    def _inbound(iid, emails, total=10 * GB):
        clients = [dict(id=f"uuid-{e}", email=e, enable=True, expiryTime=0, totalGB=total,
                        subId="sub-" + e) for e in emails]
        return dict(id=iid, remark=f"in{iid}", protocol="vless", port=1000 + iid,
                    settings=json.dumps(dict(clients=clients)), clientStats=[], enable=True)

    def _srv(self, s):
        self.servers.append(s)
        return s

    def tearDown(self):
        for s in self.servers:
            try:
                s.stop()
            except Exception:
                pass

    def mk_multi(self, name="sub1"):
        r = self.c.post("/api/clients", json=dict(name=name, volume=10, days=30, assignments=[
            dict(panel_id=self.xui_pid, rtype="inbound", ids=["1"]),
            dict(panel_id=self.pg_pid, rtype="group", ids=["1"]),
        ]))
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        return j

    def mk_legacy(self, name="leg"):
        r = self.c.post("/api/clients", json=dict(name=name, volume=10, days=30, inbound=1,
                                                  panel=self.xui_pid))
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def fetch_sub(self, token):
        r = self.c.get(f"/s/{token}", headers={"User-Agent": "v2rayNG/1.8.5"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:200])
        text = r.get_data(as_text=True)
        try:
            text = base64.b64decode(text + "=" * (-len(text) % 4)).decode()
        except Exception:
            pass
        return [l.strip() for l in text.splitlines() if l.strip()]


class AggregatedSubscriptionTests(SubBase):
    def test_01_merges_links_from_both_panels(self):
        j = self.mk_multi("sub1")
        token = j["link"].rsplit("/", 1)[1]
        links = self.fetch_sub(token)
        self.assertEqual(len(links), 2, links)            # 1 xui-built + 1 unique PG link (3 dup → 1)
        joined = "\n".join(links)
        self.assertIn(XUI_LINK, joined)                   # PG config served through AMPanel
        self.assertNotIn("pg.local", joined)              # PasarGuard URL is never exposed
        self.assertNotIn("/sub/", joined)
        # identity merge: the dup variant (same scheme+host+port+user) must not appear twice
        pg_links = [l for l in links if l.startswith("vless://11111111")]
        self.assertEqual(len(pg_links), 1)

    def test_02_pg_down_degrades_but_xui_still_serves(self):
        j = self.mk_multi("sub2")
        token = j["link"].rsplit("/", 1)[1]
        self.pg.down = True
        links = self.fetch_sub(token)
        r = self.c.get("/api/clients/sub2/configs")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(len(r.get_json()["configs"]), 1)     # only the xui config while PG is down
        self.pg.down = False
        self.assertEqual(len(links), 1)                       # xui config only
        links2 = self.fetch_sub(token)
        self.assertEqual(len(links2), 2)                      # recovers: both panels again

    def test_03_xui_down_pg_still_serves(self):
        j = self.mk_multi("sub3")
        token = j["link"].rsplit("/", 1)[1]
        # Prime the last-known-good cache with one successful subscription fetch
        # before simulating an outage; a cold cache cannot serve unknown configs.
        initial_links = self.fetch_sub(token)
        self.assertEqual(len(initial_links), 2, initial_links)
        self.xui.down = True
        links = self.fetch_sub(token)
        self.xui.down = False
        # resilience: the cached xui config keeps serving AND the live PG config is merged
        self.assertEqual(len(links), 2, links)
        self.assertIn(XUI_LINK, links)
        self.assertTrue(any(l.startswith("vless://") and "localhost" in l for l in links))
        r = self.c.get(f"/api/clients/sub3/configs")
        self.assertEqual(r.status_code, 200, r.get_json())

    def test_04_configs_api_lists_merged(self):
        j = self.mk_multi("sub4")
        r = self.c.get("/api/clients/sub4/configs")
        self.assertEqual(r.status_code, 200, r.get_json())
        j2 = r.get_json()
        self.assertEqual(len(j2["configs"]), 2)           # one per panel
        names = [x["name"] for x in j2["configs"]]
        self.assertEqual(names, ["Configuration 1", "Configuration 2"])

    def test_05_info_reports_both_panels_and_shared_volume(self):
        j = self.mk_multi("sub5")
        token = j["link"].rsplit("/", 1)[1]
        p, rows = xp._sub_ctx(token)
        info = xp._sub_info(p, rows)
        self.assertEqual(len(info["panels"]), 2)
        self.assertTrue(info["panel_ok"])
        self.assertEqual(info["volume"], 10.0)            # shared quota shown once (not 2×)


class LegacySubscriptionTests(SubBase):
    def test_01_legacy_user_sub_unchanged(self):
        j = self.mk_legacy("legx")
        token = j["link"].rsplit("/", 1)[1]
        links = self.fetch_sub(token)
        self.assertEqual(len(links), 1)                   # exactly the xui-built config
        self.assertIn("vless://", links[0])
        p, rows = xp._sub_ctx(token)
        info = xp._sub_info(p, rows)
        self.assertEqual(len(info["panels"]), 1)
        self.assertEqual(info["panel_errors"], [])


if __name__ == "__main__":
    unittest.main()
