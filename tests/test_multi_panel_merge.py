"""Bulk "give everyone everything" when users already exist on some panels."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_multi_panel_lifecycle import LifecycleBase  # noqa: E402


class MergeTests(LifecycleBase):
    def bulk(self, name, assigns):
        return self.c.post("/api/clients/bulk-assignments",
                           json=dict(action="add", clients=[dict(email=name)], assignments=assigns)).get_json()

    def test_01_existing_pasarguard_user_is_linked_not_recreated(self):
        self.c.post("/api/clients", json=dict(name="m1_usr", volume=5, days=30, assignments=[
            dict(panel_id=self.xui_pid, rtype="inbound", ids=["1"])]))
        self.pg.users["m1_usr"] = dict(self._pg_user("m1_usr"), group_ids=[1], data_limit=123)
        r = self.bulk("m1_usr", [dict(panel_id=self.pg_pid, rtype="group", ids=["2"])])
        self.assertEqual(r["updated"], 1, r)
        self.assertEqual(sorted(self.pg.users["m1_usr"]["group_ids"]), [1, 2])
        self.assertEqual(self.pg.users["m1_usr"]["data_limit"], 123)     # quota untouched
        self.assertEqual(self.binding("m1_usr", self.pg_pid)["status"], "synced")

    def test_02_panel_only_user_is_registered_and_extended(self):
        self.pg.users["m2_usr"] = dict(self._pg_user("m2_usr"), group_ids=[1], data_limit=5 * 1024 ** 3)
        r = self.bulk("m2_usr", [dict(panel_id=self.xui_pid, rtype="inbound", ids=["1"])])
        self.assertEqual(r["updated"], 1, r)
        self.assertIsNotNone(self.xui.client("m2_usr"))
        self.assertIn("m2_usr", self.pg.users)

    def test_03_merge_all(self):
        import time
        self.pg.users["m3_usr"] = dict(self._pg_user("m3_usr"), group_ids=[1], data_limit=5 * 1024 ** 3)
        self.assertEqual(self.c.post("/api/clients/merge-all", json={}).status_code, 202)  # async job
        for _ in range(100):
            r = self.c.get("/api/clients/merge-all").get_json()
            if not r["running"]:
                break
            time.sleep(0.1)
        import app
        app._setting_set({"mp_auto_merge": "0"})     # the app is shared with other test modules
        self.assertIsNotNone(self.xui.client("m3_usr"), r)
        names = [x["email"] for x in self.c.get("/api/clients").get_json()]
        self.assertEqual(names.count("m3_usr"), 1)
        self.assertEqual(sorted(self.pg.users["m3_usr"]["group_ids"]), [1, 2], r)

    def _pg_user(self, name):
        return dict(id=900 + len(self.pg.users), username=name, status="active", used_traffic=0,
                    lifetime_used_traffic=0, expire=None, subscription_url="/sub/tok" + name)
