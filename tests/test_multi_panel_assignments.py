"""Editing a multi-panel client's panels/resources after creation (PUT + bulk).

Uses the lifecycle fakes (3x-ui modern API + PasarGuard real shapes).  The fake 3x-ui does
not implement attach/detach, so inbound *changes* on a 3x-ui panel are not exercised here;
adding / removing panels and PasarGuard group changes are.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_multi_panel_lifecycle import LifecycleBase, xp  # noqa: E402


class AssignmentEditTests(LifecycleBase):
    def test_01_get_lists_current_assignments(self):
        self.mk_multi("as1")
        r = self.c.get("/api/clients/as1/assignments")
        self.assertEqual(r.status_code, 200, r.get_json())
        got = {(p["panel_id"], p["rtype"], tuple(p["ids"])) for p in r.get_json()["panels"]}
        self.assertIn((self.xui_pid, "inbound", ("1",)), got)
        self.assertIn((self.pg_pid, "group", ("1",)), got)

    def test_02_put_adds_pasarguard_panel_to_xui_only_client(self):
        self.c.post("/api/clients", json=dict(name="as2", volume=5, days=30, assignments=[
            dict(panel_id=self.xui_pid, rtype="inbound", ids=["1"])]))
        self.assertIsNone(self.binding("as2", self.pg_pid))
        r = self.c.put("/api/clients/as2/assignments", json=dict(assignments=[
            dict(panel_id=self.xui_pid, rtype="inbound", ids=["1"]),
            dict(panel_id=self.pg_pid, rtype="group", ids=["1"])]))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertTrue(r.get_json()["ok"], r.get_json())
        self.assertIn("as2", self.pg.users)
        self.assertEqual([int(g) for g in self.pg.users["as2"]["group_ids"]], [1])
        self.assertEqual(self.binding("as2", self.pg_pid)["status"], "synced")

    def test_03_put_changes_pasarguard_groups(self):
        self.mk_multi("as3")
        r = self.c.put("/api/clients/as3/assignments", json=dict(assignments=[
            dict(panel_id=self.xui_pid, rtype="inbound", ids=["1"]),
            dict(panel_id=self.pg_pid, rtype="group", ids=["1", "2"])]))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertTrue(r.get_json()["ok"], r.get_json())
        self.assertEqual(sorted(int(g) for g in self.pg.users["as3"]["group_ids"]), [1, 2])

    def test_04_put_without_pasarguard_removes_it_and_keeps_xui(self):
        self.mk_multi("as4")
        r = self.c.put("/api/clients/as4/assignments", json=dict(assignments=[
            dict(panel_id=self.xui_pid, rtype="inbound", ids=["1"])]))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertTrue(r.get_json()["ok"], r.get_json())
        self.assertNotIn("as4", self.pg.users)
        self.assertIsNone(self.binding("as4", self.pg_pid))
        self.assertIsNotNone(self.xui.client("as4"))

    def test_05_empty_assignment_is_rejected(self):
        self.mk_multi("as5")
        r = self.c.put("/api/clients/as5/assignments", json=dict(assignments=[]))
        self.assertEqual(r.status_code, 400)

    def test_06_mixed_rtype_on_one_panel_is_rejected(self):
        self.mk_multi("as6")
        r = self.c.put("/api/clients/as6/assignments", json=dict(assignments=[
            dict(panel_id=self.pg_pid, rtype="inbound", ids=["1"]),
            dict(panel_id=self.pg_pid, rtype="group", ids=["1"])]))
        self.assertEqual(r.status_code, 400)

    def test_07_bulk_add_group_to_many_clients(self):
        self.mk_multi("b1_usr")
        self.c.post("/api/clients", json=dict(name="b2_usr", volume=5, days=30, assignments=[
            dict(panel_id=self.xui_pid, rtype="inbound", ids=["1"])]))
        r = self.c.post("/api/clients/bulk-assignments", json=dict(
            action="add", clients=[dict(email="b1_usr"), dict(email="b2_usr")],
            assignments=[dict(panel_id=self.pg_pid, rtype="group", ids=["2"])]))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["updated"], 2, r.get_json())
        self.assertEqual(sorted(int(g) for g in self.pg.users["b1_usr"]["group_ids"]), [1, 2])
        self.assertEqual([int(g) for g in self.pg.users["b2_usr"]["group_ids"]], [2])

    def test_08_bulk_remove_panel_by_removing_its_last_group(self):
        self.mk_multi("b3_usr")
        r = self.c.post("/api/clients/bulk-assignments", json=dict(
            action="remove", clients=[dict(email="b3_usr")],
            assignments=[dict(panel_id=self.pg_pid, rtype="group", ids=["1"])]))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertNotIn("b3_usr", self.pg.users)
        self.assertIsNone(self.binding("b3_usr", self.pg_pid))

    def test_09_bulk_rejects_unknown_action(self):
        r = self.c.post("/api/clients/bulk-assignments", json=dict(action="x", clients=[dict(email="a")],
                                                                    assignments=[dict(panel_id=1, rtype="group", ids=["1"])]))
        self.assertEqual(r.status_code, 400)

    def test_10_disabled_inbound_is_rejected_only_when_newly_added(self):
        # inbound 2 switched OFF on the 3x-ui panel
        self.xui.inbounds[1]["enable"] = False
        self.mk_multi("d1_usr")                                   # d1 keeps inbound 1 on xui
        r = self.c.post("/api/clients/bulk-assignments", json=dict(
            action="add", clients=[dict(email="d1_usr")],
            assignments=[dict(panel_id=self.xui_pid, rtype="inbound", ids=["2"])]))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["updated"], 0)
        self.assertIn("2", r.get_json()["rejected"][0]["error"])
        # an unrelated bulk change on the same client must still work
        r = self.c.post("/api/clients/bulk-assignments", json=dict(
            action="add", clients=[dict(email="d1_usr")],
            assignments=[dict(panel_id=self.pg_pid, rtype="group", ids=["2"])]))
        self.assertEqual(r.get_json()["updated"], 1, r.get_json())

    def test_11_removing_a_group_is_not_blocked_by_an_already_disabled_group(self):
        # group 3 is enabled while the client is created, then switched OFF on PasarGuard
        self.pg.groups.append(dict(id=3, name="G3", inbound_tags=[], is_disabled=False, total_users=0))
        self.c.post("/api/clients", json=dict(name="d2_usr", volume=5, days=30, assignments=[
            dict(panel_id=self.pg_pid, rtype="group", ids=["1", "3"])]))
        self.pg.groups[-1]["is_disabled"] = True
        r = self.c.post("/api/clients/bulk-assignments", json=dict(
            action="remove", clients=[dict(email="d2_usr")],
            assignments=[dict(panel_id=self.pg_pid, rtype="group", ids=["1"])]))
        self.assertEqual(r.get_json()["updated"], 1, r.get_json())
        self.assertEqual([int(g) for g in self.pg.users["d2_usr"]["group_ids"]], [3])
