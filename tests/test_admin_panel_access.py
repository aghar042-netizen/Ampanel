"""Admin panel-access tests (stage 8).

Owner grants per-admin: which panels/inbounds/groups («admins.allowed») and
feature switches («permissions», e.g. manage_panels).  The restrictions are
enforced in the BACKEND: the panel picker feed, the health view, panel
management actions and creation requests are all scoped server-side.
"""
import json
import os
import sys
import tempfile
import unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "access.db")
os.environ["AMPANEL_SYNC_BG"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import panelsync  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_multi_panel_lifecycle import FakeXui, FakePasarGuard, PANEL_PASS, PG_USER, PG_PASS, OWNER  # noqa: E402

GB = 1024 ** 3
ADMIN = {"username": "boss", "password": "Admin-Pass-12345!"}


class AccessBase(unittest.TestCase):
    def setUp(self):
        self.servers = []
        with xp.db() as c:
            for t in ("clients", "panels", "admins", "client_panel_bindings", "client_resource_bindings",
                      "panel_admin_groups"):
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
        self.assertEqual(r.status_code, 200, (r.get_json(), dict(self.pg.hits), self.pg.logins, self.pg.down))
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

    def mk_admin(self, allowed=None, permissions=None):
        body = dict(ADMIN, coef=1, volume=100, max_clients=50)
        if allowed is not None:
            body["allowed"] = allowed
        if permissions is not None:
            body["permissions"] = permissions
        r = self.c.post("/api/admins", json=body)
        self.assertEqual(r.status_code, 200, r.get_json())
        ac = xp.app.test_client()
        r = ac.post("/api/login", json=ADMIN)
        self.assertEqual(r.status_code, 200, r.get_json())
        return ac

    def grant(self, ac, allowed=None, permissions=None):
        """Owner updates the admin's allowance / permission switches."""
        body = {}
        if allowed is not None:
            body["allowed"] = allowed
        if permissions is not None:
            body["permissions"] = permissions
        with xp.db() as c:
            aid = c.execute("SELECT id FROM admins WHERE username=?", (ADMIN["username"],)).fetchone()["id"]
        r = self.c.put(f"/api/admins/{aid}", json=body)
        self.assertEqual(r.status_code, 200, r.get_json())
        return aid


class PanelVisibilityTests(AccessBase):
    def test_01_unrestricted_admin_sees_all_enabled_panels(self):
        ac = self.mk_admin()                                        # allowed=None
        lite = ac.get("/api/panels/lite").get_json()
        self.assertEqual({x["id"] for x in lite}, {self.xui_pid, self.pg_pid})
        my = ac.get("/api/panels/my").get_json()
        self.assertEqual({x["id"] for x in my}, {self.xui_pid, self.pg_pid})
        self.assertTrue(all("sync_status" in x for x in my))

    def test_02_scoped_admin_sees_only_allowed_panel(self):
        ac = self.mk_admin(allowed=[f"{self.xui_pid}:1", f"{self.xui_pid}:2"])
        lite = ac.get("/api/panels/lite").get_json()
        self.assertEqual([x["id"] for x in lite], [self.xui_pid])   # PG panel hidden
        my = ac.get("/api/panels/my").get_json()
        self.assertEqual([x["id"] for x in my], [self.xui_pid])

    def test_03_group_allowance_grants_panel_visibility(self):
        ac = self.mk_admin(allowed=[f"{self.pg_pid}:g1"])
        lite = ac.get("/api/panels/lite").get_json()
        self.assertEqual([x["id"] for x in lite], [self.pg_pid])    # xui hidden

    def test_04_empty_allowance_no_panels(self):
        ac = self.mk_admin(allowed=[])
        self.assertEqual(ac.get("/api/panels/lite").get_json(), [])
        self.assertEqual(ac.get("/api/panels/my").get_json(), [])

    def test_05_owner_still_sees_everything(self):
        lite = self.c.get("/api/panels/lite").get_json()
        self.assertEqual({x["id"] for x in lite}, {self.xui_pid, self.pg_pid})


class PanelManagePermissionTests(AccessBase):
    def test_01_default_admin_cannot_ping_test_refresh(self):
        ac = self.mk_admin()
        for method, url in (("post", f"/api/panels/{self.xui_pid}/ping"),
                            ("post", f"/api/panels/{self.xui_pid}/test"),
                            ("post", f"/api/panels/{self.xui_pid}/resources/refresh")):
            r = getattr(ac, method)(url, json={})
            self.assertEqual(r.status_code, 403, (url, r.status_code, r.get_json()))
            self.assertEqual(r.get_json().get("permission"), "manage_panels")

    def test_02_granted_admin_can_test_and_refresh(self):
        ac = self.mk_admin(permissions={"manage_panels": True})
        r = ac.post(f"/api/panels/{self.xui_pid}/test", json={})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertTrue(r.get_json()["ok"])
        r = ac.post(f"/api/panels/{self.xui_pid}/ping", json={})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json().get("ok"), 1)
        r = ac.post(f"/api/panels/{self.xui_pid}/resources/refresh", json={})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["count"], 2)

    def test_03_add_delete_panel_stays_owner_only_even_with_grant(self):
        ac = self.mk_admin(permissions={"manage_panels": True})
        r = ac.post("/api/panels", json=dict(name="Z2", url="http://127.0.0.1:1", username="u",
                                             password="x"))
        self.assertEqual(r.status_code, 403)
        r = ac.delete(f"/api/panels/{self.xui_pid}", content_type="application/json")
        self.assertEqual(r.status_code, 403)

    def test_04_ungranted_admin_cannot_see_full_panel_list(self):
        ac = self.mk_admin()
        r = ac.get("/api/panels")
        self.assertEqual(r.status_code, 403)


class ResourceScopingTests(AccessBase):
    def test_01_resources_scoped_per_admin(self):
        ac = self.mk_admin(allowed=[f"{self.xui_pid}:1"])           # only inbound 1
        r = ac.get(f"/api/panels/{self.xui_pid}/resources")
        self.assertEqual(r.status_code, 200, r.get_json())
        rids = [x["rid"] for x in r.get_json()]
        self.assertEqual(rids, ["1"])                               # inbound 2 filtered server-side

    def test_02_group_resource_scoping(self):
        ac = self.mk_admin(allowed=[f"{self.pg_pid}:g2"])
        r = ac.get(f"/api/panels/{self.pg_pid}/resources")
        self.assertEqual(r.status_code, 200, r.get_json())
        rids = [x["rid"] for x in r.get_json()]
        self.assertEqual(rids, ["2"])

    def test_03_create_on_disallowed_group_rejected_in_backend(self):
        ac = self.mk_admin(allowed=[f"{self.pg_pid}:g1"])           # group 2 NOT granted
        r = ac.post("/api/clients", json=dict(name="bad1", volume=5, days=10, assignments=[
            dict(panel_id=self.pg_pid, rtype="group", ids=["2"])]))
        self.assertEqual(r.status_code, 403, r.get_json())
        self.assertIn("دسترسی ندارید", r.get_json()["error"])
        # and the allowed group works
        r = ac.post("/api/clients", json=dict(name="ok1", volume=5, days=10, assignments=[
            dict(panel_id=self.pg_pid, rtype="group", ids=["1"])]))
        self.assertEqual(r.status_code, 200, r.get_json())


class AdminLifecycleIntegrationTests(AccessBase):
    def test_credit_and_admin_controls_across_both_http_panels(self):
        ac = self.mk_admin(allowed=[f"{self.xui_pid}:1", f"{self.pg_pid}:g1"])
        aid = self.grant(ac)
        name = "stage2-live"
        r = ac.post("/api/clients", json=dict(name=name, volume=10, days=30, assignments=[
            dict(panel_id=self.pg_pid, rtype="group", ids=["1"]),
            dict(panel_id=self.xui_pid, rtype="inbound", ids=["1"])]))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.pg.users[name]["status"],"active")
        self.assertTrue(self.xui.client(name)["enable"])
        r = ac.put("/api/clients/"+name,json={"volume":20})
        self.assertEqual(r.status_code,200,r.get_json())
        self.assertEqual(self.pg.users[name]["data_limit"],20*GB)
        self.assertEqual(self.xui.client(name)["totalGB"],20*GB)
        r = self.c.post(f"/api/admins/{aid}/credit",json={"mode":"set","amount_gb":0})
        self.assertEqual(r.status_code,200,r.get_json())
        self.assertEqual(r.get_json()["client_sync"]["disabled"],2,r.get_json())
        self.assertEqual(self.pg.users[name]["status"],"disabled")
        self.assertFalse(self.xui.client(name)["enable"])
        self.assertEqual(ac.put("/api/clients/"+name,json={"enable":True}).status_code,403)
        # Editing the expiration while credit is exhausted must not enable either remote client.
        r=ac.put("/api/clients/"+name,json={"days":15})
        self.assertEqual(r.status_code,200,r.get_json())
        self.assertEqual(self.pg.users[name]["status"],"disabled")
        self.assertFalse(self.xui.client(name)["enable"])
        r=self.c.post(f"/api/admins/{aid}/credit",json={"mode":"add","amount_gb":5})
        self.assertEqual(r.status_code,200,r.get_json())
        self.assertEqual(r.get_json()["client_sync"]["enabled"],2,r.get_json())
        self.assertEqual(self.pg.users[name]["status"],"active")
        self.assertTrue(self.xui.client(name)["enable"])
        # Explicitly inactive creation with no credit is really inactive on both providers.
        self.c.post(f"/api/admins/{aid}/credit",json={"mode":"set","amount_gb":0})
        r=ac.post("/api/clients",json=dict(name="stage2-inactive",volume=1,days=1,enable=False,
            assignments=[dict(panel_id=self.pg_pid,rtype="group",ids=["1"]),
                         dict(panel_id=self.xui_pid,rtype="inbound",ids=["1"])]))
        self.assertEqual(r.status_code,200,r.get_json())
        self.assertEqual(self.pg.users["stage2-inactive"]["status"],"disabled")
        self.assertFalse(self.xui.client("stage2-inactive")["enable"])
        # A manual disable while credit is depleted must survive a later top-up.
        r=ac.put("/api/clients/"+name,json={"enable":False})
        self.assertEqual(r.status_code,200,r.get_json())
        r=self.c.post(f"/api/admins/{aid}/credit",json={"mode":"add","amount_gb":5})
        self.assertEqual(r.status_code,200,r.get_json())
        for client_name in (name,"stage2-inactive"):
            self.assertEqual(self.pg.users[client_name]["status"],"disabled")
            self.assertFalse(self.xui.client(client_name)["enable"])



if __name__ == "__main__":
    unittest.main()
