"""Modern 3x-ui inbound membership must use attach/detach endpoints."""
import os, sys, json, tempfile, unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "membership.db")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp


class Resp:
    status_code = 200
    ok = True
    def __init__(self, body): self.body = body
    def json(self): return self.body


class ModernMembershipApi(unittest.TestCase):
    def test_apply_uses_attach_and_detach_then_verifies_exact_membership(self):
        calls = []
        memberships = {"alice": [1, 2]}
        def fake_xui(panel, method, path, **kwargs):
            calls.append((method, path, kwargs.get("json")))
            body = kwargs.get("json") or {}
            if path.endswith("/attach"):
                memberships["alice"] = sorted(set(memberships["alice"]) | set(body["inboundIds"]))
            elif path.endswith("/detach"):
                memberships["alice"] = sorted(set(memberships["alice"]) - set(body["inboundIds"]))
            else:
                raise AssertionError("unexpected path: " + path)
            return Resp({"success": True, "msg": "ok"})
        def fake_remote(panel, fresh=True):
            ids = memberships["alice"]
            return {"alice": {"ibs": ids, "inbound": ids[0] if ids else None}}
        with mock.patch.object(xp, "modern", return_value=True), \
             mock.patch.object(xp, "xui", side_effect=fake_xui), \
             mock.patch.object(xp, "remote_clients", side_effect=fake_remote), \
             mock.patch.object(xp, "_snap_dirty"):
            xp._apply_client_inbounds({"id": 1}, 1, "alice", [2, 3], [], [1, 2], {}, False)
        self.assertEqual(memberships["alice"], [2, 3])
        self.assertEqual(calls, [
            ("POST", "/panel/api/clients/alice/attach", {"inboundIds": [3]}),
            ("POST", "/panel/api/clients/alice/detach", {"inboundIds": [1]}),
        ])

    def test_thirteen_inbounds_are_sent_individually_and_verified(self):
        calls = []
        memberships = {"alice": [1]}
        def fake_xui(panel, method, path, **kwargs):
            body = kwargs.get("json") or {}
            ids = body.get("inboundIds", [])
            calls.append((path.rsplit("/", 1)[-1], ids[:]))
            if path.endswith("/attach"):
                memberships["alice"] = sorted(set(memberships["alice"]) | set(ids))
            elif path.endswith("/detach"):
                memberships["alice"] = sorted(set(memberships["alice"]) - set(ids))
            return Resp({"success": True, "msg": "ok"})
        def fake_remote(panel, fresh=True):
            ids = memberships["alice"]
            return {"alice": {"ibs": ids, "inbound": ids[0] if ids else None}}
        with mock.patch.object(xp, "modern", return_value=True), \
             mock.patch.object(xp, "xui", side_effect=fake_xui), \
             mock.patch.object(xp, "remote_clients", side_effect=fake_remote), \
             mock.patch.object(xp, "_snap_dirty"):
            report = xp._apply_client_inbounds({"id": 1}, 1, "alice", list(range(1, 14)), [], [1], {}, False)
        self.assertEqual(memberships["alice"], list(range(1, 14)))
        self.assertEqual(len([c for c in calls if c[0] == "attach"]), 12)
        self.assertTrue(report["verified"])
        self.assertEqual(report["after"], list(range(1, 14)))

    def test_attach_continues_after_one_inbound_failure(self):
        calls = []
        memberships = {"alice": [1]}
        def fake_xui(panel, method, path, **kwargs):
            ibid = kwargs["json"]["inboundIds"][0]
            calls.append(ibid)
            if ibid == 3:
                return Resp({"success": False, "msg": "denied"})
            memberships["alice"] = sorted(set(memberships["alice"]) | {ibid})
            return Resp({"success": True, "msg": "ok"})
        def fake_remote(panel, fresh=True):
            ids = memberships["alice"]
            return {"alice": {"ibs": ids, "inbound": ids[0]}}
        with mock.patch.object(xp, "modern", return_value=True), \
             mock.patch.object(xp, "xui", side_effect=fake_xui), \
             mock.patch.object(xp, "remote_clients", side_effect=fake_remote), \
             mock.patch.object(xp, "_snap_dirty"):
            with self.assertRaises(xp.XErr):
                xp._apply_client_inbounds({"id": 1}, 1, "alice", [1, 2, 3, 4], [], [1], {}, False)
        self.assertEqual(calls, [2, 3, 4, 3])        # inbound 3 is retried once after re-reading the panel
        self.assertEqual(memberships["alice"], [1, 2, 4])

    def test_modern_api_failure_is_not_reported_as_success(self):
        def fake_xui(panel, method, path, **kwargs):
            return Resp({"success": False, "msg": "inbound 3: denied"})
        with mock.patch.object(xp, "modern", return_value=True), \
             mock.patch.object(xp, "xui", side_effect=fake_xui), \
             mock.patch.object(xp, "remote_clients", return_value={}), \
             mock.patch.object(xp, "_snap_dirty"):
            with self.assertRaises(xp.XErr):
                xp._apply_client_inbounds({"id": 1}, 1, "alice", [1, 2], [], [1], {}, False)


    def _env(self, memberships, detach_works=True, flaky_attach=None):
        flaky = dict(flaky_attach or {})
        def fake_xui(panel, method, path, **kwargs):
            ids = (kwargs.get("json") or {}).get("inboundIds", [])
            if path.endswith("/attach"):
                if flaky.get(ids[0], 0) > 0:
                    flaky[ids[0]] -= 1
                    return Resp({"success": True, "msg": "ok"})   # claims success but does nothing
                memberships["alice"] = sorted(set(memberships["alice"]) | set(ids))
            elif path.endswith("/detach") and detach_works:
                memberships["alice"] = sorted(set(memberships["alice"]) - set(ids))
            return Resp({"success": True, "msg": "ok"})
        def fake_remote(panel, fresh=True):
            ids = memberships["alice"]
            return {"alice": {"ibs": ids, "inbound": ids[0] if ids else None}}
        return fake_xui, fake_remote

    def test_disabled_inbound_leftover_is_not_a_sync_failure(self):
        """Inbound 21 is OFF in 3x-ui (hidden from the picker) and the panel keeps the client on it."""
        memberships = {"alice": [9, 14, 21, 45]}
        ibl = [{"id": i, "enable": i != 21} for i in (9, 14, 21, 45, 48)]
        fake_xui, fake_remote = self._env(memberships, detach_works=False)
        with mock.patch.object(xp, "modern", return_value=True), \
             mock.patch.object(xp, "xui", side_effect=fake_xui), \
             mock.patch.object(xp, "remote_clients", side_effect=fake_remote), \
             mock.patch.object(xp, "_snap_dirty"):
            report = xp._apply_client_inbounds({"id": 1}, 1, "alice", [9, 14, 45, 48], ibl, [9, 14, 21, 45], {}, False)
        self.assertTrue(report["verified"])
        self.assertEqual(report["after"], [9, 14, 45, 48])
        self.assertEqual(report["ignored_disabled_inbounds"], [21])

    def test_disabled_inbound_is_detached_when_panel_allows_it(self):
        memberships = {"alice": [9, 21]}
        ibl = [{"id": 9, "enable": True}, {"id": 21, "enable": False}, {"id": 45, "enable": True}]
        fake_xui, fake_remote = self._env(memberships)
        with mock.patch.object(xp, "modern", return_value=True), \
             mock.patch.object(xp, "xui", side_effect=fake_xui), \
             mock.patch.object(xp, "remote_clients", side_effect=fake_remote), \
             mock.patch.object(xp, "_snap_dirty"):
            xp._apply_client_inbounds({"id": 1}, 1, "alice", [9, 45], ibl, [9, 21], {}, False)
        self.assertEqual(memberships["alice"], [9, 45])

    def test_enabled_extra_inbound_still_fails_when_detach_does_nothing(self):
        memberships = {"alice": [9, 21]}
        ibl = [{"id": 9, "enable": True}, {"id": 21, "enable": True}]
        fake_xui, fake_remote = self._env(memberships, detach_works=False)
        with mock.patch.object(xp, "modern", return_value=True), \
             mock.patch.object(xp, "xui", side_effect=fake_xui), \
             mock.patch.object(xp, "remote_clients", side_effect=fake_remote), \
             mock.patch.object(xp, "_snap_dirty"):
            with self.assertRaises(xp.XErr):
                xp._apply_client_inbounds({"id": 1}, 1, "alice", [9], ibl, [9, 21], {}, False)

    def test_silent_attach_no_op_is_fixed_by_the_retry(self):
        memberships = {"alice": [1]}
        ibl = [{"id": i, "enable": True} for i in (1, 2, 3)]
        fake_xui, fake_remote = self._env(memberships, flaky_attach={3: 1})
        with mock.patch.object(xp, "modern", return_value=True), \
             mock.patch.object(xp, "xui", side_effect=fake_xui), \
             mock.patch.object(xp, "remote_clients", side_effect=fake_remote), \
             mock.patch.object(xp, "_snap_dirty"):
            report = xp._apply_client_inbounds({"id": 1}, 1, "alice", [1, 2, 3], ibl, [1], {}, False)
        self.assertTrue(report["verified"])
        self.assertTrue(report.get("retry"))
        self.assertEqual(memberships["alice"], [1, 2, 3])


    def test_record_not_found_uses_legacy_add_client_and_verifies(self):
        memberships = {"alice": [1]}
        ibl = [{"id": 1, "settings": {"clients": [{"email": "alice", "id": "uuid-a", "totalGB": 5}]}},
               {"id": 17, "settings": {"clients": []}}]
        def fake_xui(panel, method, path, **kwargs):
            if path.endswith("/attach"):
                return Resp({"success": False, "msg": "Something went wrong (inbound 17: record not found)"})
            raise AssertionError("legacy fallback should use _add_client_legacy")
        def fake_legacy(panel, client, inbound_id):
            self.assertEqual(client["email"], "alice")
            self.assertEqual(inbound_id, 17)
            memberships["alice"] = sorted(set(memberships["alice"]) | {inbound_id})
            return {"success": True, "msg": "ok"}
        def fake_remote(panel, fresh=True):
            ids = memberships["alice"]
            return {"alice": {"ibs": ids, "inbound": ids[0]}}
        with mock.patch.object(xp, "modern", return_value=True), \
             mock.patch.object(xp, "xui", side_effect=fake_xui), \
             mock.patch.object(xp, "_add_client_legacy", side_effect=fake_legacy) as legacy, \
             mock.patch.object(xp, "remote_clients", side_effect=fake_remote), \
             mock.patch.object(xp, "_snap_dirty"):
            report = xp._apply_client_inbounds({"id": 1}, 1, "alice", [1, 17], ibl, [1], {}, False)
        self.assertTrue(report["verified"])
        self.assertEqual(report["after"], [1, 17])
        legacy.assert_called_once()

if __name__ == "__main__":
    unittest.main()
