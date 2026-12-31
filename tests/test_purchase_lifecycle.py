"""Purchase and renewal lifecycle against a fake AMPanel provider.

No real panel or customer data is used. The provider is replaced with an in-memory fake that
records every write, so duplicate operations and false successes are detectable.
"""
import io, os, sys, tempfile, time, unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

_T = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_T.name, "lifecycle.db"), AMPANEL_SYNC_BG="0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402

A, M, GB, DAY = "/api/stablevpn/v1", "/api/stablevpn/admin", 1024 ** 3, 86400000
JPG = b"\xff\xd8\xff" + b"0" * 16


class FakePanel:
    """In-memory AMPanel stand-in. Counts writes so tests can assert no duplicate operations."""

    def __init__(self):
        self.remote = {}
        self.creates = 0
        self.updates = 0
        self.fail_next_create = False
        self.fail_reads = False

    def clients_add(self):
        d = xp.g.body_override
        if self.fail_next_create:
            self.fail_next_create = False
            raise OSError("panel timeout")
        self.creates += 1
        pid, email = int(d["assignments"][0]["panel_id"]), d["name"]
        exp = int(time.time() * 1000) + int(d["days"]) * DAY
        with xp.db() as c:
            c.execute("""INSERT INTO clients(email,admin_id,inbound,uid,volume,expiry,panel_id,inbounds,sub_id,sub_token)
                         VALUES(?,0,1,'u',?,?,?,'[]',?,?)""", (email, d["volume"], exp, pid, "sub-" + email, "tok-" + email))
            c.execute("INSERT INTO client_resource_bindings(email,panel_id,rtype,rid) VALUES(?,?,?,?)",
                      (email, pid, "inbound", "1"))
            c.execute("""INSERT INTO client_panel_bindings(email,panel_id,remote_id,status,synced_at,created_at)
                         VALUES(?,?,?,'synced',?,?)""", (email, pid, email, int(time.time()), int(time.time())))
        self.remote[(pid, email)] = dict(total=int(d["volume"] * GB), used=0, expire_ms=exp, enabled=True, remote_id=email)
        return {"ok": 1}

    def get_user(self, pid, method, email):
        if self.fail_reads:
            raise OSError("panel unreachable")
        return self.remote.get((int(pid), str(email)))

    def provider(self, pid):
        fake = self

        class _P:
            def update_user(self, username, remote_id="", *, quota_bytes=None, expire_ms=None,
                            status=None, group_ids=None, note=None):
                fake.updates += 1
                row = fake.remote[(int(pid), str(username))]
                if quota_bytes is not None:
                    row["total"] = int(quota_bytes)
                if expire_ms is not None:
                    row["expire_ms"] = int(expire_ms)
                if status is not None:
                    row["enabled"] = status == "active"
                return row

            def list_resources(self, fresh=False):
                return ([dict(rid=1, rtype="inbound", enabled=True)], False)

        return _P()


class LifecycleTests(unittest.TestCase):
    PANEL_ID = 9101

    @classmethod
    def tearDownClass(cls):
        with xp.db() as c:
            c.execute("DELETE FROM svpn_orders WHERE uid IN (SELECT id FROM svpn_users WHERE username LIKE 'lc\\_%' ESCAPE '\\')")
            c.execute("DELETE FROM svpn_sessions WHERE uid IN (SELECT id FROM svpn_users WHERE username LIKE 'lc\\_%' ESCAPE '\\')")
            c.execute("DELETE FROM svpn_subscriptions WHERE uid IN (SELECT id FROM svpn_users WHERE username LIKE 'lc\\_%' ESCAPE '\\')")
            c.execute("DELETE FROM svpn_users WHERE username LIKE 'lc\\_%' ESCAPE '\\'")
            c.execute("DELETE FROM svpn_plans WHERE panel_id=9101")
            c.execute("DELETE FROM clients WHERE panel_id=9101")
            c.execute("DELETE FROM client_resource_bindings WHERE panel_id=9101")
            c.execute("DELETE FROM client_panel_bindings WHERE panel_id=9101")
            c.execute("DELETE FROM panels WHERE id=9101")

    def setUp(self):
        self.fake = FakePanel()
        self.patches = [
            mock.patch.object(xp, "clients_add", self.fake.clients_add),
            mock.patch.object(xp.PM, "call", self.fake.get_user),
            mock.patch.object(xp.PM, "provider", side_effect=self.fake.provider),
            mock.patch.object(xp, "inbounds", return_value=[dict(id=1, remark="t", protocol="vless", port=443, enable=True)]),
        ]
        for p in self.patches:
            p.start()
        self.owner = xp.app.test_client()
        self.owner.post("/api/login", json={"username": "owner", "password": "test-owner-password-123"})
        with xp.db() as c:
            c.execute("INSERT OR IGNORE INTO panels(id,name,url) VALUES(9101,'lifecycle-test','http://x')")
        self.new_plan = self._plan("new-plan", "new")
        self.renew_plan = self._plan("renew-plan", "renew")
        self.counter = 0
        with xp.db() as c:
            c.execute("DELETE FROM svpn_rate_limits")

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def _plan(self, title, kind):
        r = self.owner.post(M + "/plans", json=dict(title=title, price=5, gb=10, days=30, kind=kind, panel_id=9101, inbound=1))
        self.assertEqual(r.status_code, 200)
        with xp.db() as c:
            return c.execute("SELECT id FROM svpn_plans WHERE title=?", (title,)).fetchone()["id"]

    def _customer(self, name):
        client = xp.app.test_client()
        name = "lc_" + name
        tok = client.post(A + "/register", json={"username": name, "password": "secure-pass-123"}).get_json()["token"]
        return client, {"Authorization": "Bearer " + tok}

    def _order(self, client, h, plan_id, key=None):
        self.counter += 1
        return client.post(A + "/orders", headers={**h, "Idempotency-Key": key or f"k{self.counter}-{time.time_ns()}"},
                           data={"plan_id": str(plan_id), "receipt": (io.BytesIO(JPG), "r.jpg")})

    def _order_row(self, oid):
        with xp.db() as c:
            return dict(c.execute("SELECT * FROM svpn_orders WHERE id=?", (oid,)).fetchone())

    def _uid(self, name):
        with xp.db() as c:
            return c.execute("SELECT id FROM svpn_users WHERE username=?", (name,)).fetchone()["id"]

    def test_concurrent_approve_creates_exactly_one_client(self):
        client, h = self._customer("conc_user")
        oid = self._order(client, h, self.new_plan).get_json()["id"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.owner.post(f"{M}/orders/{oid}/approve", json={}).status_code, range(4)))
        self.assertEqual(sorted(results), [200, 409, 409, 409])
        self.assertEqual(self.fake.creates, 1)
        self.assertEqual(self._order_row(oid)["status"], "approved")
        self.assertEqual(self._order_row(oid)["attempts"], 1)

    def test_stale_provisioning_order_is_not_reclaimed_by_approve(self):
        client, h = self._customer("stale_user")
        oid = self._order(client, h, self.new_plan).get_json()["id"]
        with xp.db() as c:
            c.execute("UPDATE svpn_orders SET status='provisioning',updated=? WHERE id=?", (int(time.time()) - 3600, oid))
        self.assertEqual(self.owner.post(f"{M}/orders/{oid}/approve", json={}).status_code, 409)
        self.assertEqual(self.fake.creates, 0)

    def test_recover_stale_provisioning_then_retry(self):
        client, h = self._customer("recover_user")
        oid = self._order(client, h, self.new_plan).get_json()["id"]
        with xp.db() as c:
            c.execute("UPDATE svpn_orders SET status='provisioning',updated=? WHERE id=?", (int(time.time()) - 3600, oid))
        self.assertEqual(self.owner.post(f"{M}/orders/{oid}/recover", json={}).status_code, 200)
        self.assertEqual(self._order_row(oid)["status"], "failed")
        self.assertEqual(self.owner.post(f"{M}/orders/{oid}/approve", json={}).status_code, 200)
        self.assertEqual(self.fake.creates, 1)

    def test_recover_refuses_fresh_provisioning_order(self):
        client, h = self._customer("fresh_user")
        oid = self._order(client, h, self.new_plan).get_json()["id"]
        with xp.db() as c:
            c.execute("UPDATE svpn_orders SET status='provisioning',updated=? WHERE id=?", (int(time.time()), oid))
        self.assertEqual(self.owner.post(f"{M}/orders/{oid}/recover", json={}).status_code, 409)
        self.assertEqual(self._order_row(oid)["status"], "provisioning")

    def test_failed_before_panel_write_can_be_cancelled(self):
        client, h = self._customer("cancel_user")
        oid = self._order(client, h, self.new_plan).get_json()["id"]
        self.fake.fail_reads = True
        self.assertEqual(self.owner.post(f"{M}/orders/{oid}/approve", json={}).status_code, 502)
        self.fake.fail_reads = False
        self.assertEqual(self._order_row(oid)["provider_touched"], 0)
        self.assertEqual(self._order(client, h, self.new_plan).status_code, 409)
        self.assertEqual(self.owner.post(f"{M}/orders/{oid}/cancel", json={}).status_code, 400)
        self.assertEqual(self.owner.post(f"{M}/orders/{oid}/cancel", json={"reason": "customer request"}).status_code, 200)
        self.assertEqual(self._order(client, h, self.new_plan).status_code, 201)

    def test_failed_after_panel_write_cannot_be_cancelled(self):
        client, h = self._customer("partial_user")
        oid = self._order(client, h, self.new_plan).get_json()["id"]
        self.fake.fail_next_create = True
        self.assertEqual(self.owner.post(f"{M}/orders/{oid}/approve", json={}).status_code, 502)
        self.assertEqual(self._order_row(oid)["provider_touched"], 1)
        r = self.owner.post(f"{M}/orders/{oid}/cancel", json={"reason": "try anyway"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self._order_row(oid)["status"], "failed")

    def test_renewal_updates_existing_client_without_new_subscription(self):
        client, h = self._customer("renew_user")
        oid = self._order(client, h, self.new_plan).get_json()["id"]
        self.assertEqual(self.owner.post(f"{M}/orders/{oid}/approve", json={}).status_code, 200)
        uid = self._uid("lc_renew_user")
        with xp.db() as c:
            before_sub = dict(c.execute("SELECT * FROM svpn_subscriptions WHERE uid=?", (uid,)).fetchone())
            before_clients = c.execute("SELECT COUNT(*) n FROM clients").fetchone()["n"]
        rid = self._order(client, h, self.renew_plan).get_json()["id"]
        self.assertEqual(self.owner.post(f"{M}/orders/{rid}/approve", json={}).status_code, 200)
        self.assertEqual(self.fake.creates, 1)
        with xp.db() as c:
            after_sub = dict(c.execute("SELECT * FROM svpn_subscriptions WHERE uid=?", (uid,)).fetchone())
            after_clients = c.execute("SELECT COUNT(*) n FROM clients").fetchone()["n"]
        self.assertEqual(before_sub, after_sub)
        self.assertEqual(before_clients, after_clients)
        remote = self.fake.remote[(9101, before_sub["client"])]
        self.assertEqual(remote["total"], int(20 * GB))

    def test_renewal_retry_after_failure_is_idempotent(self):
        client, h = self._customer("retry_renew")
        oid = self._order(client, h, self.new_plan).get_json()["id"]
        self.owner.post(f"{M}/orders/{oid}/approve", json={})
        rid = self._order(client, h, self.renew_plan).get_json()["id"]
        with mock.patch.object(xp.PM, "provider", side_effect=OSError("boom")):
            self.assertEqual(self.owner.post(f"{M}/orders/{rid}/approve", json={}).status_code, 502)
        self.assertEqual(self.owner.post(f"{M}/orders/{rid}/approve", json={}).status_code, 200)
        self.assertEqual(self.owner.post(f"{M}/orders/{rid}/approve", json={}).status_code, 409)
        self.assertEqual(self.fake.creates, 1)
        remote = next(v for (pid, e), v in self.fake.remote.items() if e.startswith("svpn"))
        self.assertEqual(remote["total"], int(20 * GB))


if __name__ == "__main__":
    unittest.main()
