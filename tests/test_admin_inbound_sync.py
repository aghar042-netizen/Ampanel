"""Owner-chosen inbounds per administrator: API storage, propagation to the admin's clients, bulk restriction."""
import os, sys, json, tempfile, unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "adminsync.db")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp  # noqa: E402


def _ibs(n):
    return [{"id": i, "remark": f"ib{i}", "protocol": "vless", "port": 1000 + i, "enable": True} for i in range(1, n + 1)]


class AdminInboundSync(unittest.TestCase):
    def setUp(self):
        with xp.db() as c:
            c.execute("DELETE FROM clients"); c.execute("DELETE FROM admins"); c.execute("DELETE FROM panels")
            c.execute("INSERT INTO panels(id,name,url,username,pw) VALUES(1,'p','http://x','u','p')")
            c.execute("INSERT INTO admins(id,username,pw,allowed) VALUES(7,'adm','x',?)", (json.dumps(["1:1", "1:2"]),))
            for e, ib in (("u1", [1, 2]), ("u2", [1]), ("u3", [2])):
                c.execute("INSERT INTO clients(email,admin_id,inbound,panel_id,inbounds) VALUES(?,?,?,?,?)",
                          (e, 7, ib[0], 1, json.dumps(ib)))
        self.state = {"u1": [1, 2], "u2": [1], "u3": [2]}
        self.applied = {}

    def _run(self, old, new):
        rem = {e: {"ibs": v, "inbound": v[0]} for e, v in self.state.items()}
        def fake_apply(p, pid, email, desired, ibl, current, remote, local):
            self.applied[email] = desired
        with mock.patch.object(xp, "panel_row", return_value={"id": 1}), \
             mock.patch.object(xp, "inbounds", return_value=_ibs(5)), \
             mock.patch.object(xp, "remote_clients", return_value=rem), \
             mock.patch.object(xp, "_apply_client_inbounds", side_effect=fake_apply):
            return xp._sync_admin_inbounds(7, json.dumps(old), json.dumps(new), "owner")

    def test_added_inbounds_reach_all_clients(self):
        st = self._run(["1:1", "1:2"], ["1:1", "1:2", "1:3", "1:4"])
        self.assertEqual(self.applied, {"u1": [1, 2, 3, 4], "u2": [1, 2, 3, 4], "u3": [1, 2, 3, 4]})
        self.assertEqual(st["updated"], 3)

    def test_clients_end_up_on_exactly_the_admin_inbounds(self):
        st = self._run(["1:1", "1:2"], ["1:1"])
        self.assertEqual(self.applied, {"u1": [1], "u3": [1]})   # u2 already matches
        self.assertEqual(st["skipped"], 1)

    def test_from_unrestricted_only_removes_disallowed(self):
        rem = {e: {"ibs": v, "inbound": v[0]} for e, v in self.state.items()}
        with mock.patch.object(xp, "panel_row", return_value={"id": 1}), \
             mock.patch.object(xp, "inbounds", return_value=_ibs(5)), \
             mock.patch.object(xp, "remote_clients", return_value=rem), \
             mock.patch.object(xp, "_apply_client_inbounds", side_effect=lambda p, pid, e, d, *a: self.applied.__setitem__(e, d)):
            xp._sync_admin_inbounds(7, None, json.dumps(["1:1"]), "owner")
        self.assertEqual(self.applied, {"u1": [1], "u3": [1]})

    def test_admin_allows_and_parse(self):
        self.assertTrue(xp.admin_allows(7, 1, 2))
        self.assertFalse(xp.admin_allows(7, 1, 3))
        with self.assertRaises(ValueError):
            xp.parse_allowed(["bad"])

    def test_allowed_set_preserves_thirteen_inbound_ids(self):
        raw = json.dumps([f"1:{i}" for i in range(1, 14)])
        self.assertEqual(xp._allowed_set(raw), {(1, i) for i in range(1, 14)})

    def test_missing_selected_inbound_ids_are_not_silently_dropped(self):
        rem = {e: {"ibs": v, "inbound": v[0]} for e, v in self.state.items()}
        with mock.patch.object(xp, "panel_row", return_value={"id": 1}), \
             mock.patch.object(xp, "inbounds", return_value=_ibs(5)), \
             mock.patch.object(xp, "remote_clients", return_value=rem), \
             mock.patch.object(xp, "_apply_client_inbounds") as apply:
            st = xp._sync_admin_inbounds(7, None, json.dumps(["1:1", "1:2", "1:13"]), "owner")
        apply.assert_not_called()
        self.assertEqual(st["failed"], 3)
        self.assertTrue(all("13" in e["error"] or 13 in e.get("selected_inbound_ids", []) for e in st["errors"]))

    def test_disabled_inbound_chosen_by_owner_is_attached(self):
        """Owner picked an inbound that is switched off in the main panel: it must still reach the clients."""
        ibs = _ibs(5); ibs[2]["enable"] = False            # inbound 3 is off
        rem = {e: {"ibs": v, "inbound": v[0]} for e, v in self.state.items()}
        with mock.patch.object(xp, "panel_row", return_value={"id": 1}), \
             mock.patch.object(xp, "inbounds", return_value=ibs), \
             mock.patch.object(xp, "remote_clients", return_value=rem), \
             mock.patch.object(xp, "_apply_client_inbounds", side_effect=lambda p, pid, e, d, *a: self.applied.__setitem__(e, d)):
            xp._sync_admin_inbounds(7, None, json.dumps(["1:1", "1:2", "1:3"]), "owner")
        self.assertEqual(self.applied, {"u1": [1, 2, 3], "u2": [1, 2, 3], "u3": [1, 2, 3]})

    def test_owner_picker_hides_disabled_inbounds_even_with_all_flag(self):
        ibs = _ibs(3); ibs[1]["enable"] = False
        with mock.patch.object(xp, "panel_row", return_value={"id": 1, "name": "p"}), \
             mock.patch.object(xp, "inbounds", return_value=ibs):
            c = xp.app.test_client()
            with c.session_transaction() as s:
                s["u"] = {"role": "owner", "name": "owner", "id": 0}
            r = c.get("/api/inbounds?panel=1&all=1")
            self.assertEqual(r.status_code, 200, r.data)
            got = [i["id"] for i in r.get_json()]
            self.assertEqual(got, [1, 3])
            self.assertTrue(all(i["enable"] is True for i in r.get_json()))
            self.assertEqual([i["id"] for i in c.get("/api/inbounds?panel=1").get_json()], [1, 3])


    def test_disabled_hidden_inbound_does_not_force_a_resync(self):
        """Client sits on [1,2] + disabled inbound 3; admin selected [1,2] -> already in sync."""
        ibl = _ibs(5); ibl[2]["enable"] = False
        rem = {"u1": {"ibs": [1, 2, 3], "inbound": 1}}
        with xp.db() as c:
            c.execute("DELETE FROM clients WHERE email<>'u1'")
        with mock.patch.object(xp, "panel_row", return_value={"id": 1}), \
             mock.patch.object(xp, "inbounds", return_value=ibl), \
             mock.patch.object(xp, "remote_clients", return_value=rem), \
             mock.patch.object(xp, "_apply_client_inbounds") as apply:
            st = xp._sync_admin_inbounds(7, None, json.dumps(["1:1", "1:2"]), "owner")
        apply.assert_not_called()
        self.assertEqual((st["failed"], st["skipped"]), (0, 1))


if __name__ == "__main__":
    unittest.main()
