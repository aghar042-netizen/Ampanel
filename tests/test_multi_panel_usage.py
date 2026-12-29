"""Shared-volume tests (stage 6): TrafficAggregator semantics.

Usage is read per panel from that panel's own background snapshot, summed in
AMPanel and the *shared remainder* is pushed back onto every panel so hopping
between panels cannot buy extra traffic.  Strict mode: panel quota = its own
usage + the shared remainder.  Exhausted: every panel is frozen at its own
usage.  Snapshots/history are persisted per panel + aggregate.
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
os.environ["DB_PATH"] = os.path.join(_TMP.name, "usage.db")
os.environ["AMPANEL_SYNC_BG"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import panelsync  # noqa: E402

GB = 1024 ** 3
PANEL_PASS = "secret-pass-xyz-987"
PG_USER, PG_PASS = "pgadmin", "pg-secret-9"
OWNER = {"username": "owner", "password": "test-owner-password-123"}

# reuse the protocol fakes from the lifecycle suite
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_multi_panel_lifecycle import FakeXui, FakePasarGuard  # noqa: E402


class StubSync:
    """Stands in for PanelSync: returns pre-seeded per-panel snapshots."""

    def __init__(self, snaps=None):
        self.snaps = snaps if snaps is not None else {}   # keep the caller's dict identity!

    def get(self, pid):
        return self.snaps.get(int(pid))

    def invalidate(self, pid):
        pass

    def forget(self, pid):
        pass

    def is_fresh(self, s):
        return True

    def ensure(self, pid):
        return self.snaps.get(int(pid))

    def request_refresh(self, pid, force=False):
        pass


def snap_client(email, *, used=0, total=0, enable=True, expire=0):
    up, down = used // 2, used - used // 2
    return dict(email=email, enable=enable, expiryTime=expire, total=total, totalGB=total,
                up=up, down=down,                                  # top level: what the reader sums
                subId="s-" + email, inboundIds=[], traffic=dict(up=up, down=down))


class UsageBase(unittest.TestCase):
    def setUp(self):
        self.servers = []
        with xp.db() as c:
            for t in ("clients", "panels", "client_panel_bindings", "client_resource_bindings",
                      "client_usage_snapshots", "client_usage_history"):
                c.execute(f"DELETE FROM {t}")
        xp._reset_caches()
        xp._IB_PATH.clear()
        xp._MODERN.clear()
        self.xui = self._srv(FakeXui(inbounds=[self._inbound(1, []), self._inbound(2, [])]))
        self.pg = self._srv(FakePasarGuard())
        self.c = xp.app.test_client()
        r = self.c.post("/api/login", json=OWNER)
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.c.post("/api/panels", json=dict(name="X1", url=self.xui.url, username="u", password=PANEL_PASS))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.xui_pid = r.get_json()["id"]
        r = self.c.post("/api/panels", json=dict(name="P1", url=self.pg.url, username=PG_USER,
                                                 password=PG_PASS, ptype="pasarguard"))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.pg_pid = r.get_json()["id"]
        self._old_sync = xp.SYNC
        self.snaps = {}
        xp.SYNC = StubSync(self.snaps)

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
        xp.SYNC = self._old_sync
        for s in self.servers:
            try:
                s.stop()
            except Exception:
                pass

    def mk_multi(self, name="ag1", vol=10, days=30):
        r = self.c.post("/api/clients", json=dict(name=name, volume=vol, days=days, assignments=[
            dict(panel_id=self.xui_pid, rtype="inbound", ids=["1"]),
            dict(panel_id=self.pg_pid, rtype="group", ids=["1"]),
        ]))
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def seed(self, email, xui_used, pg_used, total=10 * GB):
        """Prime both panels' snapshots with usage numbers."""
        self.snaps.clear()
        self.snaps[self.xui_pid] = dict(status="connected", last_sync=int(__import__("time").time()),
                                        error="", clients={email.casefold(): snap_client(
                                            email, used=xui_used, total=total)})
        self.snaps[self.pg_pid] = dict(status="connected", last_sync=int(__import__("time").time()),
                                       error="", clients={email.casefold(): snap_client(
                                           email, used=pg_used, total=total)})


class UsageAggregationTests(UsageBase):
    def test_01_breakdown_sums_every_panel(self):
        self.mk_multi("ag1")
        self.seed("ag1", xui_used=2 * GB, pg_used=3 * GB)
        r = self.c.get("/api/clients/ag1/usage")
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        self.assertEqual(j["used_bytes"], 5 * GB)
        self.assertEqual(j["quota_bytes"], 10 * GB)
        self.assertEqual(j["remaining_bytes"], 5 * GB)
        self.assertFalse(j["exhausted"])
        self.assertTrue(j["reachable"])
        by_pid = {x["panel_id"]: x for x in j["panels"]}
        self.assertEqual(by_pid[self.xui_pid]["used_bytes"], 2 * GB)
        self.assertEqual(by_pid[self.pg_pid]["used_bytes"], 3 * GB)
        self.assertTrue(by_pid[self.xui_pid]["reachable"])
        self.assertEqual(j["shared_mode"], "strict")

    def test_02_strict_enforce_pushes_remainder_to_every_panel(self):
        self.mk_multi("st1")
        self.seed("st1", xui_used=2 * GB, pg_used=3 * GB)
        acts = xp._mp_quota_enforce("st1", "strict")
        by_pid = {a["panel_id"]: a for a in acts}
        self.assertIn(self.xui_pid, by_pid)          # both panels re-quota'd
        self.assertIn(self.pg_pid, by_pid)
        self.assertEqual(int(self.xui.client("st1")["totalGB"]), 7 * GB)   # 2 + remaining 5
        self.assertEqual(int(self.pg.users["st1"]["data_limit"]), 8 * GB)  # 3 + remaining 5
        with xp.db() as c:
            row = c.execute("SELECT status FROM client_panel_bindings WHERE email='st1' AND panel_id=?",
                            (self.pg_pid,)).fetchone()
        self.assertEqual(row["status"], "synced")

    def test_03_enforce_is_idempotent_within_tolerance(self):
        self.mk_multi("id1")
        self.seed("id1", xui_used=2 * GB, pg_used=3 * GB)
        xp._mp_quota_enforce("id1", "strict")
        n_upd_x = dict(self.xui.updates)
        pg_hits = "/api/user/by-id/" + str(self.pg.users["id1"]["id"])
        n_upd_pg = self.pg.hits.get(pg_hits, 0)
        # the background snapshot refreshes: panels now report their new (pushed) quota
        self.seed("id1", xui_used=2 * GB, pg_used=3 * GB, total=7 * GB)
        self.snaps[self.pg_pid]["clients"]["id1"]["total"] = 8 * GB      # refreshed snapshot
        acts = xp._mp_quota_enforce("id1", "strict")     # panels already in sync → no writes
        self.assertEqual(acts, [])
        self.assertEqual(self.xui.updates, n_upd_x)
        self.assertEqual(self.pg.hits.get(pg_hits, 0), n_upd_pg)

    def test_04_exhausted_freezes_every_panel_at_its_usage(self):
        self.mk_multi("ex1")
        self.seed("ex1", xui_used=6 * GB, pg_used=6 * GB)      # 12GB used on a 10GB plan
        acts = xp._mp_quota_enforce("ex1", "strict")
        self.assertEqual(len(acts), 2)
        self.assertEqual(int(self.xui.client("ex1")["totalGB"]), 6 * GB)   # frozen at usage
        self.assertEqual(int(self.pg.users["ex1"]["data_limit"]), 6 * GB)

    def test_05_snapshots_and_history_persisted(self):
        self.mk_multi("h1_usr")
        self.seed("h1_usr", xui_used=2 * GB, pg_used=3 * GB)
        xp._mp_quota_enforce("h1_usr", "strict")
        with xp.db() as c:
            snaps = {r["panel_id"]: dict(r) for r in c.execute(
                "SELECT * FROM client_usage_snapshots WHERE email='h1_usr'").fetchall()}
            hist = [dict(r) for r in c.execute(
                "SELECT * FROM client_usage_history WHERE email='h1_usr' ORDER BY ts,panel_id").fetchall()]
        self.assertEqual(snaps[self.xui_pid]["used_bytes"], 2 * GB)
        self.assertEqual(snaps[self.pg_pid]["used_bytes"], 3 * GB)
        per_panel = [h for h in hist if not h["aggregate"]]
        agg = [h for h in hist if h["aggregate"]]
        self.assertEqual(len(per_panel), 2)
        self.assertEqual(len(agg), 1)
        self.assertEqual(agg[0]["used_bytes"], 5 * GB)
        self.assertEqual(agg[0]["panel_id"], 0)
        # same usage again → no duplicate history sample (change + heartbeat rule)
        xp._mp_quota_enforce("h1_usr", "strict")
        with xp.db() as c:
            hist2 = [dict(r) for r in c.execute(
                "SELECT * FROM client_usage_history WHERE email='h1_usr'").fetchall()]
        self.assertEqual(len(hist2), len(hist))

    def test_06_unlimited_user_not_enforced(self):
        self.mk_multi("unl1", vol=0)
        self.seed("unl1", xui_used=99 * GB, pg_used=99 * GB)
        self.assertEqual(xp._mp_quota_enforce("unl1", "strict"), [])
        self.assertEqual(int(self.xui.client("unl1")["totalGB"]), 0)        # untouched (unlimited)

    def test_07_full_mode_gives_whole_quota_to_each_panel(self):
        self.mk_multi("fm1")
        self.seed("fm1", xui_used=2 * GB, pg_used=3 * GB)
        xp._mp_quota_enforce("fm1", "full")
        self.assertEqual(int(self.xui.client("fm1")["totalGB"]), 10 * GB)
        self.assertEqual(int(self.pg.users["fm1"]["data_limit"]), 10 * GB)

    def test_08_history_endpoint_includes_aggregate_series(self):
        self.mk_multi("hs1")
        self.seed("hs1", xui_used=1 * GB, pg_used=1 * GB)
        xp._mp_quota_enforce("hs1", "strict")
        self.seed("hs1", xui_used=2 * GB, pg_used=2 * GB)                   # usage grew
        xp._mp_quota_enforce("hs1", "strict")
        r = self.c.get("/api/clients/hs1/usage")
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        agg = [h for h in j["history"] if h["aggregate"]]
        self.assertGreaterEqual(len(agg), 2)                                # two distinct samples
        self.assertEqual(j["used_bytes"], 4 * GB)
        self.assertEqual(j["remaining_bytes"], 6 * GB)


if __name__ == "__main__":
    unittest.main()
