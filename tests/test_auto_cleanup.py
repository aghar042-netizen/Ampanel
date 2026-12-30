import json, os, sys, tempfile, time, unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402

OWNER = {"username": "owner", "password": "test-owner-password-123"}
GB = xp.GB
DAY = 86400


def post(c, url, body=None):
    return c.post(url, data=json.dumps(body if body is not None else {}), content_type="application/json")


class FakeSync:
    def __init__(self, snaps):
        self.snaps = snaps

    def ensure(self, pid, timeout=None):
        return self.snaps.get(pid)

    refresh_now = ensure
    refresh_force = ensure

    def invalidate(self, pid):
        pass


def snap(clients, status="connected", stale=False):
    # mirrors a real PanelSync snapshot: _cleanup_evaluate refuses snapshots
    # without a last_sync timestamp, so the fake must carry one too
    return dict(status=status, stale=stale, refreshing=False, last_sync=int(time.time()),
                clients={c["email"].casefold(): c for c in clients})


def cl(email, exp_days=None, used_gb=0, total_gb=10, **kw):
    now = time.time()
    return dict(email=email, total=int(total_gb * GB), up=int(used_gb * GB), down=0,
                expiryTime=int((now + exp_days * DAY) * 1000) if exp_days is not None else 0,
                enable=True, inbound=1, uid="u-" + email, **kw)


class Base(unittest.TestCase):
    def setUp(self):
        self.c = xp.app.test_client()
        self.assertEqual(post(self.c, "/api/login", OWNER).status_code, 200)
        with xp.db() as c:
            c.execute("DELETE FROM clients"); c.execute("DELETE FROM panels"); c.execute("DELETE FROM client_ended_state"); c.execute("DELETE FROM audit")
            c.execute("INSERT INTO panels(id,name,url,username,pw) VALUES(1,'P1','http://x','u','p')")
            for e in ("old_exp", "fresh_exp", "full", "active", "renewed"):
                c.execute("INSERT INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id) VALUES(?,0,1,?,10,1,0,1)", (e, "u-" + e))
        xp._setting_set({"auto_cleanup": "", "auto_cleanup_last": "", "auto_cleanup_lock_until": 0})
        self.deleted = []
        self.p1 = mock.patch.object(xp, "_del_client_remote", side_effect=lambda p, e, ib, uid: self.deleted.append(e))
        self.p1.start()
        self.addCleanup(self.p1.stop)

    def use(self, clients, **kw):
        p = mock.patch.object(xp, "SYNC", FakeSync({1: snap(clients, **kw)}))
        p.start(); self.addCleanup(p.stop)

    def enable(self, **kw):
        body = dict(enabled=True, days=7, expired=True, exhausted=True, include_external=False, max_per_run=50)
        body.update(kw)
        r = post(self.c, "/api/auto-cleanup", body)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()


class Settings(Base):
    def test_defaults_and_validation(self):
        v = self.c.get("/api/auto-cleanup").get_json()
        self.assertFalse(v["settings"]["enabled"]); self.assertEqual(v["settings"]["days"], 7)
        for bad in (dict(days=0), dict(days=400), dict(days="x"), dict(max_per_run=0), dict(expired=False, exhausted=False)):
            body = dict(enabled=True, days=7, expired=True, exhausted=True); body.update(bad)
            self.assertEqual(post(self.c, "/api/auto-cleanup", body).status_code, 400, bad)

    def test_owner_only(self):
        anon = xp.app.test_client()
        self.assertEqual(anon.get("/api/auto-cleanup").status_code, 401)

    def test_run_requires_confirm_and_enabled(self):
        self.assertEqual(post(self.c, "/api/auto-cleanup/run", {}).status_code, 400)
        self.assertEqual(post(self.c, "/api/auto-cleanup/run", {"confirm": True}).status_code, 400)


class Evaluation(Base):
    def test_countdown_starts_at_activation_for_already_ended(self):
        self.use([cl("old_exp", exp_days=-30), cl("active", exp_days=30)])
        v = self.enable()
        self.assertEqual(v["preview_total"], 1)
        self.assertFalse(v["preview"][0]["due"])            # ended 30d ago, but countdown starts now
        self.assertEqual(xp._cleanup_run(True)["deleted"], 0)
        self.assertEqual(self.deleted, [])

    def test_deletes_after_grace_and_only_due(self):
        self.use([cl("old_exp", exp_days=-30), cl("fresh_exp", exp_days=-1), cl("active", exp_days=30), cl("full", used_gb=10)])
        self.enable(days=7)
        cfg = xp._cleanup_cfg(); cfg["enabled_at"] = int(time.time()) - 10 * DAY
        xp._setting_set({"auto_cleanup": json.dumps(cfg)})
        with xp.db() as c:   # "full" was first seen 8 days ago
            c.execute("INSERT INTO client_ended_state VALUES(1,'full','exhausted',?)", (int(time.time()) - 8 * DAY,))
        res = xp._cleanup_run(True)
        self.assertEqual(sorted(self.deleted), ["full", "old_exp"])
        self.assertEqual((res["deleted"], res["pending"]), (2, 1))
        with xp.db() as c:
            left = {r[0] for r in c.execute("SELECT email FROM clients")}
        self.assertEqual(left, {"fresh_exp", "active", "renewed"})

    def test_renewal_clears_countdown(self):
        self.use([cl("renewed", exp_days=-2)])
        self.enable(days=3)
        xp._cleanup_run(True)
        with xp.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM client_ended_state").fetchone()[0], 1)
        self.use([cl("renewed", exp_days=20)])
        xp._cleanup_run(True)
        with xp.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM client_ended_state").fetchone()[0], 0)

    def test_condition_flags(self):
        self.use([cl("old_exp", exp_days=-30), cl("full", used_gb=11)])
        self.enable(expired=False, exhausted=True)
        v = self.c.get("/api/auto-cleanup").get_json()
        self.assertEqual([r["email"] for r in v["preview"]], ["full"])
        self.assertEqual(v["preview"][0]["reason"], "exhausted")

    def test_unhealthy_panel_never_deleted(self):
        for kw in (dict(status="degraded"), dict(status="error"), dict(stale=True)):
            self.deleted.clear()
            self.use([cl("old_exp", exp_days=-30)], **kw)
            self.enable(days=1)
            cfg = xp._cleanup_cfg(); cfg["enabled_at"] = 1
            xp._setting_set({"auto_cleanup": json.dumps(cfg)})
            res = xp._cleanup_run(True)
            self.assertEqual((res["deleted"], res["skipped_panels"]), (0, 1), kw)
            self.assertEqual(self.deleted, [])

    def test_external_clients_opt_in(self):
        self.use([cl("stranger", exp_days=-30)])
        self.enable(include_external=False)
        self.assertEqual(self.c.get("/api/auto-cleanup").get_json()["preview_total"], 0)
        self.enable(include_external=True)
        v = self.c.get("/api/auto-cleanup").get_json()
        self.assertEqual(v["preview_total"], 1); self.assertTrue(v["preview"][0]["external"])

    def test_max_per_run_and_failure_keeps_row(self):
        self.use([cl("old_exp", exp_days=-30), cl("fresh_exp", exp_days=-20), cl("full", used_gb=10)])
        self.enable(days=1, max_per_run=1)
        cfg = xp._cleanup_cfg(); cfg["enabled_at"] = 1
        xp._setting_set({"auto_cleanup": json.dumps(cfg)})
        res = xp._cleanup_run(True)
        self.assertEqual(res["deleted"], 1)
        self.assertEqual(len(self.deleted), 1)
        # failing remote delete must keep the local row
        self.p1.stop()
        with mock.patch.object(xp, "_del_client_remote", side_effect=xp.XErr("boom")):
            res = xp._cleanup_run(True)
        self.p1.start()
        self.assertEqual((res["deleted"], res["failed"]), (0, 1))
        with xp.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM clients").fetchone()[0], 4)

    def test_run_endpoint_and_audit(self):
        self.use([cl("old_exp", exp_days=-30)])
        self.enable(days=1)
        cfg = xp._cleanup_cfg(); cfg["enabled_at"] = 1
        xp._setting_set({"auto_cleanup": json.dumps(cfg)})
        r = post(self.c, "/api/auto-cleanup/run", {"confirm": True}).get_json()
        self.assertEqual(r["result"]["deleted"], 1)
        with xp.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM audit WHERE action='client_auto_delete' AND actor='auto-cleanup'").fetchone()[0], 1)

    def overdue(self):
        self.enable(days=1)
        cfg = xp._cleanup_cfg(); cfg["enabled_at"] = 1
        xp._setting_set({"auto_cleanup": json.dumps(cfg)})

    def left(self):
        with xp.db() as c:
            return {r[0] for r in c.execute("SELECT email FROM clients")}

    def test_failing_users_do_not_block_the_queue(self):
        self.use([cl("old_exp", exp_days=-30), cl("fresh_exp", exp_days=-20)])
        self.enable(days=1, max_per_run=1)
        cfg = xp._cleanup_cfg(); cfg["enabled_at"] = 1
        xp._setting_set({"auto_cleanup": json.dumps(cfg)})

        def remote(p, email, ib, uid):
            if email == "old_exp":
                raise xp.XErr("boom")
        with mock.patch.object(xp, "_del_client_remote", side_effect=remote):
            res = xp._cleanup_run(True)
        self.assertEqual((res["deleted"], res["failed"]), (1, 1))
        self.assertIn("old_exp", self.left())
        self.assertNotIn("fresh_exp", self.left())

    def test_unlimited_on_panel_ignores_stale_local_values(self):
        with xp.db() as c:
            c.execute("UPDATE clients SET expiry=1000 WHERE email='renewed'")
        self.use([cl("renewed", used_gb=50, total_gb=0)])
        self.overdue()
        self.assertEqual(xp._cleanup_run(True)["deleted"], 0)

    def two_panels(self, second, **kw):
        with xp.db() as c:
            c.execute("INSERT INTO panels(id,name,url,username,pw) VALUES(2,'P2','http://y','u','p')")
            for pid in (1, 2):
                c.execute("INSERT OR REPLACE INTO client_panel_bindings(email,panel_id,status) VALUES('old_exp',?,'synced')", (pid,))
        self.addCleanup(self.drop_bindings)
        p = mock.patch.object(xp, "SYNC", FakeSync({1: snap([cl("old_exp", exp_days=-30)]), 2: snap(second, **kw)}))
        p.start(); self.addCleanup(p.stop)
        self.overdue()

    def drop_bindings(self):
        with xp.db() as c:
            c.execute("DELETE FROM client_panel_bindings")

    def test_multi_panel_deleted_everywhere(self):
        self.two_panels([cl("old_exp", exp_days=-30)])
        res = xp._cleanup_run(True)
        self.assertEqual((res["deleted"], len(self.deleted)), (1, 2))
        self.assertNotIn("old_exp", self.left())

    def test_multi_panel_kept_while_active_or_unchecked(self):
        for second, kw in (([cl("old_exp", exp_days=30)], {}), ([], dict(status="error"))):
            with self.subTest(kw=kw):
                with xp.db() as c:
                    c.execute("DELETE FROM panels WHERE id=2")
                self.two_panels(second, **kw)
                self.assertEqual(xp._cleanup_run(True)["deleted"], 0)
                self.assertEqual(self.deleted, [])

    def test_multi_panel_partial_failure_keeps_record(self):
        self.two_panels([cl("old_exp", exp_days=-30)])

        def remote(p, email, ib, uid):
            if p["id"] == 2:
                raise xp.XErr("boom")
        with mock.patch.object(xp, "_del_client_remote", side_effect=remote):
            res = xp._cleanup_run(True)
        self.assertEqual((res["deleted"], res["failed"]), (0, 1))
        with xp.db() as c:
            self.assertEqual(c.execute("SELECT panel_id FROM clients WHERE email='old_exp'").fetchone()[0], 2)

    def test_pasarguard_uses_its_own_delete(self):
        with xp.db() as c:
            c.execute("UPDATE panels SET ptype='pasarguard' WHERE id=1")
        self.use([cl("old_exp", exp_days=-30)])
        self.overdue()
        with mock.patch.object(xp, "_delete_on_panel", return_value=True) as pg:
            self.assertEqual(xp._cleanup_run(True)["deleted"], 1)
        pg.assert_called_once()
        self.assertEqual(self.deleted, [])


if __name__ == "__main__":
    unittest.main()
