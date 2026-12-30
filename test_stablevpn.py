import io, os, sys, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock
_T = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_T.name, "s.db"), AMPANEL_SYNC_BG="0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp
A, M, GB = "/api/stablevpn/v1", "/api/stablevpn/admin", 1024 ** 3


class Flow(unittest.TestCase):
    def test_flow(self):
        o, u, remote = xp.app.test_client(), xp.app.test_client(), {}
        o.post("/api/login", json={"username": "owner", "password": "test-owner-password-123"})
        with xp.db() as c:
            c.execute("INSERT OR IGNORE INTO panels(id,name,url) VALUES(1,'p','http://x')")

        def add():
            d = xp.g.body_override
            assignment = d["assignments"][0]
            pid, rtype, rid = int(assignment["panel_id"]), assignment["rtype"], str(assignment["ids"][0])
            exp = int(xp.time.time() * 1000) + int(d["days"]) * 86400000
            subid = "sub-" + d["name"]
            with xp.db() as c:
                c.execute("""INSERT INTO clients(email,admin_id,inbound,uid,volume,expiry,panel_id,inbounds,sub_id,sub_token)
                             VALUES(?,0,?,'u',?,?,?,?,?,?)""",
                          (d["name"], 0 if rtype == "group" else int(rid), d["volume"], exp, pid,
                           "[]", subid, "tok-" + d["name"]))
                c.execute("INSERT INTO client_resource_bindings(email,panel_id,rtype,rid) VALUES(?,?,?,?)",
                          (d["name"], pid, rtype, rid))
                c.execute("""INSERT INTO client_panel_bindings(email,panel_id,remote_id,status,synced_at,created_at)
                             VALUES(?,?,?,'synced',?,?)""",
                          (d["name"], pid, d["name"], int(xp.time.time()), int(xp.time.time())))
            remote[(pid, d["name"])] = dict(total=int(d["volume"] * GB), used=GB, expire_ms=exp,
                                             enabled=True, remote_id=d["name"])
            return {"ok": 1, "multi": True}

        def get(pid, method, email):
            return remote.get((int(pid), str(email)))

        class FakeProvider:
            def __init__(self, pid):
                self.pid = int(pid)
            def list_resources(self, fresh=False):
                rtype = "group" if self.pid == 2 else "inbound"
                return ([dict(rid=9 if self.pid == 2 else 1, rtype=rtype, enabled=True)], False)
            def update_user(self, username, remote_id="", *, quota_bytes=None, expire_ms=None,
                            status=None, group_ids=None, note=None):
                row = remote[(self.pid, str(username))]
                if quota_bytes is not None:
                    row["total"] = int(quota_bytes)
                if expire_ms is not None:
                    row["expire_ms"] = int(expire_ms)
                if status is not None:
                    row["enabled"] = status == "active"
                return row

        with mock.patch.object(xp, "clients_add", add), \
                mock.patch.object(xp.PM, "provider", side_effect=lambda pid: FakeProvider(pid)), \
                mock.patch.object(xp, "inbounds", return_value=[dict(id=1, remark="test", protocol="vless", port=443, enable=True)]), \
                mock.patch.object(xp.PM, "call", get):
            plan = dict(title="a", price=5, gb=10, days=30, panel_id=1, inbound=1)
            self.assertEqual(o.post(M + "/plans", json=plan).status_code, 200)
            # Resolve the inserted plan by its actual database ID; IDs are not guaranteed to start at 1.
            with xp.db() as c:
                plan_id = c.execute("SELECT id FROM svpn_plans WHERE title=? AND panel_id=1 AND inbound=1 ORDER BY id DESC LIMIT 1", ("a",)).fetchone()["id"]
            # Customers can register directly without creating a temporary guest account.
            direct = xp.app.test_client()
            registered = direct.post(A + "/register", json={"username": "stable_customer", "password": "secure-pass-123"})
            self.assertEqual(registered.status_code, 200)
            self.assertTrue(registered.get_json().get("token"))
            refresh_token = registered.get_json()["refresh_token"]
            refreshed = direct.post(A + "/auth/refresh", json={"refresh_token": refresh_token})
            self.assertEqual(refreshed.status_code, 200)
            self.assertEqual(direct.post(A + "/auth/refresh", json={"refresh_token": refresh_token}).status_code, 401)
            self.assertEqual(direct.post(A + "/register", json={"username": "stable_customer", "password": "secure-pass-123"}).status_code, 409)
            logged_in = direct.post(A + "/login", json={"username": "stable_customer", "password": "secure-pass-123"})
            self.assertEqual(logged_in.status_code, 200)
            direct_headers = {"Authorization": "Bearer " + logged_in.get_json()["token"]}
            self.assertEqual(direct.post(A + "/logout", headers=direct_headers).status_code, 200)
            self.assertEqual(direct.get(A + "/plans", headers=direct_headers).status_code, 401)
            with xp.db() as c:
                customer_id = c.execute("SELECT id FROM svpn_users WHERE username=?", ("stable_customer",)).fetchone()["id"]
            blocked_login = direct.post(A + "/login", json={"username": "stable_customer", "password": "secure-pass-123"})
            blocked_headers = {"Authorization": "Bearer " + blocked_login.get_json()["token"]}
            blocked_refresh = blocked_login.get_json()["refresh_token"]
            self.assertEqual(o.post(f"{M}/users/{customer_id}/status", json={"active": False}).status_code, 200)
            self.assertEqual(direct.get(A + "/plans", headers=blocked_headers).status_code, 401)
            self.assertEqual(direct.post(A + "/auth/refresh", json={"refresh_token": blocked_refresh}).status_code, 401)
            self.assertEqual(o.post(f"{M}/users/{customer_id}/status", json={"active": True}).status_code, 200)

            self.assertEqual(u.get(A + "/cards").status_code, 401)
            guest_h = {"Authorization": "Bearer " + u.post(A + "/guest", json={}).get_json()["token"]}
            self.assertEqual(u.get(M + "/data", headers=guest_h).status_code, 401)
            self.assertEqual(u.get(A + "/cards", headers=guest_h).status_code, 200)
            self.assertEqual(u.post(A + "/orders", headers=guest_h,
                                    data={"plan_id": str(plan_id), "receipt": (io.BytesIO(b"\xff\xd8\xff0"), "a.jpg")}).status_code, 403)
            buyer = xp.app.test_client()
            h = {"Authorization": "Bearer " + buyer.post(A + "/register", json={"username": "buyer_one", "password": "buyer-pass-123"}).get_json()["token"]}

            def buy(key):
                return buyer.post(A + "/orders", headers={**h, "Idempotency-Key": key},
                              data={"plan_id": str(plan_id), "receipt": (io.BytesIO(b"\xff\xd8\xff0"), "a.jpg")})
            first_response = buy("1")
            self.assertIn(first_response.status_code, (200, 201), f"first purchase rejected: {first_response.status_code} {first_response.get_json()}")
            first = first_response.get_json()["id"]
            # Replaying the same idempotency key returns the original order.
            self.assertEqual(buy("1").get_json()["id"], first)
            self.assertEqual(buy("2").status_code, 409)
            self.assertEqual(o.post(f"{M}/orders/{first}/reject", json={}).status_code, 400)
            self.assertEqual(o.post(f"{M}/orders/{first}/reject", json={"reason": "x"}).status_code, 200)
            self.assertEqual(o.post(f"{M}/orders/{first}/approve", json={}).status_code, 409)
            self.assertFalse(remote)
            second = buy("3").get_json()["id"]
            with mock.patch.object(xp.PM, "call", side_effect=OSError):
                self.assertEqual(o.post(f"{M}/orders/{second}/approve", json={}).status_code, 502)
            visible_orders = buyer.get(A + "/orders", headers=h).get_json()
            self.assertEqual(visible_orders[0]["status"], "failed")
            self.assertTrue(visible_orders[0]["note"])
            self.assertEqual(o.post(f"{M}/orders/{second}/approve", json={}).status_code, 200)
            self.assertEqual(o.post(f"{M}/orders/{second}/approve", json={}).status_code, 409)
            self.assertEqual(len(remote), 1)
            third = buy("4").get_json()["id"]
            self.assertEqual(o.post(f"{M}/orders/{third}/approve", json={}).status_code, 200)

            def concurrent_buy():
                client = xp.app.test_client()
                response = client.post(A + "/orders", headers={**h, "Idempotency-Key": "parallel-retry"},
                                       data={"plan_id": str(plan_id), "receipt": (io.BytesIO(b"\xff\xd8\xff0"), "a.jpg")})
                self.assertIn(response.status_code, (200, 201))
                return response.get_json()["id"]

            with ThreadPoolExecutor(max_workers=2) as pool:
                parallel_ids = list(pool.map(lambda _: concurrent_buy(), range(2)))
            self.assertEqual(parallel_ids[0], parallel_ids[1])
            s = buyer.get(A + "/me/subscription", headers=h).get_json()
            self.assertEqual((s["volume"], s["used"]), (20, 1))
            self.assertAlmostEqual((s["expiry"] / 1000 - xp.time.time()) / 86400, 60, delta=1.1)

            # PasarGuard plans use group resources and the provider lifecycle for renewals.
            with xp.db() as c:
                c.execute("INSERT INTO panels(id,name,url,ptype) VALUES(2,'staging-pg','http://pg','pasarguard')")
            pg_plan = dict(title="pg", price=7, gb=5, days=14, panel_id=2, inbound=9, kind="both")
            self.assertEqual(o.post(M + "/plans", json=pg_plan).status_code, 200)
            # Resolve the PasarGuard plan by its persisted ID; SQLite IDs are not guaranteed to be contiguous.
            with xp.db() as c:
                pg_plan_id = c.execute(
                    "SELECT id FROM svpn_plans WHERE title=? AND panel_id=2 AND inbound=9 ORDER BY id DESC LIMIT 1",
                    ("pg",)
                ).fetchone()["id"]
            pg_customer = xp.app.test_client()
            pg_headers = {"Authorization": "Bearer " + pg_customer.post(A + "/register", json={"username": "pg_buyer", "password": "pg-buyer-pass-123"}).get_json()["token"]}
            pg_order = pg_customer.post(A + "/orders", headers={**pg_headers, "Idempotency-Key": "pg-new"},
                                        data={"plan_id": str(pg_plan_id), "receipt": (io.BytesIO(b"\\xff\\xd8\\xff0"), "p.jpg")})
            self.assertEqual(pg_order.status_code, 201)
            pg_oid = pg_order.get_json()["id"]
            self.assertEqual(o.post(f"{M}/orders/{pg_oid}/approve", json={}).status_code, 200)
            pg_subscription = pg_customer.get(A + "/me/subscription", headers=pg_headers).get_json()
            self.assertEqual(pg_subscription["volume"], 5)
            with xp.db() as c:
                pg_email = c.execute("SELECT client FROM svpn_subscriptions WHERE panel_id=2").fetchone()["client"]
            pg_order2 = pg_customer.post(A + "/orders", headers={**pg_headers, "Idempotency-Key": "pg-renew"},
                                         data={"plan_id": str(pg_plan_id), "receipt": (io.BytesIO(b"\xff\xd8\xff1"), "p2.jpg")})
            self.assertEqual(pg_order2.status_code, 201)
            pg_oid2 = pg_order2.get_json()["id"]
            self.assertEqual(o.post(f"{M}/orders/{pg_oid2}/approve", json={}).status_code, 200)
            self.assertEqual(remote[(2, pg_email)]["total"], 10 * GB)
            with xp.db() as c:
                pg_local = c.execute("SELECT volume FROM clients WHERE email=?", (pg_email,)).fetchone()
            self.assertEqual(pg_local["volume"], 10)

            pre = u.options(A + "/orders", headers={"Origin": "https://appassets.androidplatform.net"})
            self.assertEqual(pre.headers["Access-Control-Allow-Origin"], "https://appassets.androidplatform.net")
            self.assertEqual(o.get(M + "/data").status_code, 200)
            self.assertEqual(o.get("/stablevpn").status_code, 200)


def _rate_hits(bucket):
    with xp.db() as c:
        return c.execute("SELECT COALESCE(SUM(hits),0) n FROM svpn_rate_limits WHERE bucket=?", (bucket,)).fetchone()["n"]


def _order_count():
    with xp.db() as c:
        return c.execute("SELECT COUNT(*) n FROM svpn_orders").fetchone()["n"]


RECEIPTS = os.path.join(os.path.dirname(os.path.abspath(xp.DB)), "svpn_receipts")


def _receipts():
    return set(os.listdir(RECEIPTS)) if os.path.isdir(RECEIPTS) else set()


class Security(unittest.TestCase):
    """Guest purchase block, registered-account purchase, public plans."""

    def setUp(self):
        with xp.db() as c:
            c.execute("DELETE FROM svpn_rate_limits")
            c.execute("INSERT OR IGNORE INTO panels(id,name,url) VALUES(1,'p','http://x')")
        self.owner = xp.app.test_client()
        self.owner.post("/api/login", json={"username": "owner", "password": "test-owner-password-123"})

    def _plan(self, title, kind):
        # Inserted directly: plan creation through the admin API calls the live panel.
        with xp.db() as c:
            cur = c.execute("""INSERT INTO svpn_plans(title,description,price,gb,days,kind,panel_id,inbound,active,sort,deleted)
                               VALUES(?,'',5,10,30,?,1,1,1,0,0)""", (title, kind))
            return cur.lastrowid

    def _guest_token(self):
        return xp.app.test_client().post(A + "/guest", json={}).get_json()["token"]

    def _registered(self, name):
        client = xp.app.test_client()
        r = client.post(A + "/register", json={"username": name, "password": "pass-" + name + "-123"})
        self.assertEqual(r.status_code, 200)
        return client, {"Authorization": "Bearer " + r.get_json()["token"]}

    def _attach_subscription(self, uid, email):
        """Give uid an active AMPanel client on panel 1 / inbound 1 (what approval would create)."""
        exp = int(xp.time.time() * 1000) + 30 * 86400000
        with xp.db() as c:
            c.execute("""INSERT INTO clients(email,admin_id,inbound,uid,volume,expiry,panel_id,inbounds,sub_id,sub_token)
                         VALUES(?,0,1,'u',10,?,1,'[]',?,?)""", (email, exp, "sub-" + email, "tok-" + email))
            c.execute("INSERT INTO svpn_subscriptions(uid,client,panel_id,inbound) VALUES(?,?,1,1)", (uid, email))

    def _uid(self, username):
        with xp.db() as c:
            return c.execute("SELECT id FROM svpn_users WHERE username=?", (username,)).fetchone()["id"]

    def _receipt(self, marker):
        return {"plan_id": None, "receipt": (io.BytesIO(b"\xff\xd8\xff" + marker), "r.jpg")}

    def test_guest_cannot_create_purchase_and_nothing_is_touched(self):
        plan_id = self._plan("guest-new", "new")
        guest = xp.app.test_client()
        h = {"Authorization": "Bearer " + guest.post(A + "/guest", json={}).get_json()["token"]}
        orders_before, receipts_before = _order_count(), _receipts()
        hits_before = _rate_hits("orders")
        with mock.patch.object(xp, "clients_add") as add, mock.patch.object(xp.PM, "call") as call:
            r = guest.post(A + "/orders", headers={**h, "Idempotency-Key": "guest-1"},
                           data={"plan_id": str(plan_id), "receipt": (io.BytesIO(b"\xff\xd8\xff0"), "a.jpg")})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(_order_count(), orders_before, "guest rejection must not create an order row")
        self.assertEqual(_receipts(), receipts_before, "guest rejection must not save a receipt file")
        self.assertEqual(_rate_hits("orders"), hits_before, "guest rejection must not consume the orders rate limit")
        add.assert_not_called()
        call.assert_not_called()

    def test_guest_cannot_renew_existing_subscription(self):
        renew_id = self._plan("guest-renew", "both")
        guest = xp.app.test_client()
        guest_token = guest.post(A + "/guest", json={}).get_json()["token"]
        h = {"Authorization": "Bearer " + guest_token}
        self._attach_subscription(self._uid_of_token(guest_token), "guest-sub-client")
        orders_before, receipts_before = _order_count(), _receipts()
        with mock.patch.object(xp, "clients_add") as add, mock.patch.object(xp.PM, "call") as call:
            r = guest.post(A + "/orders", headers={**h, "Idempotency-Key": "guest-renew"},
                           data={"plan_id": str(renew_id), "receipt": (io.BytesIO(b"\xff\xd8\xff1"), "r.jpg")})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(_order_count(), orders_before)
        self.assertEqual(_receipts(), receipts_before)
        add.assert_not_called()
        call.assert_not_called()

    def _uid_of_token(self, token):
        import hashlib
        with xp.db() as c:
            return c.execute("SELECT uid FROM svpn_sessions WHERE access=?",
                             (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()["uid"]

    def test_registered_user_can_create_purchase(self):
        plan_id = self._plan("reg-new", "new")
        client, h = self._registered("reg_new_user")
        r = client.post(A + "/orders", headers={**h, "Idempotency-Key": "reg-1"},
                        data={"plan_id": str(plan_id), "receipt": (io.BytesIO(b"\xff\xd8\xff2"), "r.jpg")})
        self.assertEqual(r.status_code, 201)
        self.assertIn("id", r.get_json())

    def test_registered_user_can_renew_existing_subscription(self):
        renew_id = self._plan("reg-renew", "both")
        client, h = self._registered("reg_renew_user")
        self._attach_subscription(self._uid("reg_renew_user"), "reg-renew-client")
        r = client.post(A + "/orders", headers={**h, "Idempotency-Key": "reg-renew"},
                        data={"plan_id": str(renew_id), "receipt": (io.BytesIO(b"\xff\xd8\xff3"), "r.jpg")})
        self.assertEqual(r.status_code, 201)
        with xp.db() as c:
            kind = c.execute("SELECT kind FROM svpn_orders WHERE id=?", (r.get_json()["id"],)).fetchone()["kind"]
        self.assertEqual(kind, "renew")

    def test_guest_that_registers_becomes_eligible_with_same_account(self):
        plan_id = self._plan("claim-new", "new")
        guest = xp.app.test_client()
        guest_token = guest.post(A + "/guest", json={}).get_json()["token"]
        guest_h = {"Authorization": "Bearer " + guest_token}
        self.assertEqual(guest.post(A + "/orders", headers={**guest_h, "Idempotency-Key": "before"},
                                    data={"plan_id": str(plan_id), "receipt": (io.BytesIO(b"\xff\xd8\xff4"), "r.jpg")}).status_code, 403)
        claimed = guest.post(A + "/register", headers=guest_h, json={"username": "claimed_guest", "password": "claimed-pass-123"})
        self.assertEqual(claimed.status_code, 200)
        new_h = {"Authorization": "Bearer " + claimed.get_json()["token"]}
        r = guest.post(A + "/orders", headers={**new_h, "Idempotency-Key": "after"},
                       data={"plan_id": str(plan_id), "receipt": (io.BytesIO(b"\xff\xd8\xff5"), "r.jpg")})
        self.assertEqual(r.status_code, 201)
        with xp.db() as c:
            row = c.execute("SELECT id FROM svpn_users WHERE username='claimed_guest'").fetchone()
        self.assertEqual(self._uid_of_token(new_h["Authorization"].split(" ", 1)[1]), row["id"])

    def test_idempotent_replay_still_returns_original_order(self):
        plan_id = self._plan("idem", "new")
        client, h = self._registered("idem_user")
        first = client.post(A + "/orders", headers={**h, "Idempotency-Key": "same"},
                            data={"plan_id": str(plan_id), "receipt": (io.BytesIO(b"\xff\xd8\xff6"), "r.jpg")})
        again = client.post(A + "/orders", headers={**h, "Idempotency-Key": "same"},
                            data={"plan_id": str(plan_id), "receipt": (io.BytesIO(b"\xff\xd8\xff7"), "r.jpg")})
        self.assertEqual(first.status_code, 201)
        self.assertEqual(again.get_json()["id"], first.get_json()["id"])

    def test_public_plans_without_header_and_validated_tokens(self):
        self._plan("public-new", "new")
        self._plan("public-renew-only", "renew")
        anon = xp.app.test_client()
        public = anon.get(A + "/plans")
        self.assertEqual(public.status_code, 200)
        titles = [p["title"] for p in public.get_json()]
        self.assertIn("public-new", titles)
        self.assertNotIn("public-renew-only", titles)
        self.assertEqual(set(public.get_json()[0].keys()), {"id", "title", "description", "price", "gb", "days"})

        client, h = self._registered("plans_valid_user")
        self.assertEqual(client.get(A + "/plans", headers=h).status_code, 200)

        self.assertEqual(anon.get(A + "/plans", headers={"Authorization": "Bearer not-a-real-token"}).status_code, 401)
        self.assertEqual(anon.get(A + "/plans", headers={"Authorization": "Basic abc"}).status_code, 401)

        with xp.db() as c:
            c.execute("UPDATE svpn_sessions SET access_exp=0 WHERE uid=?", (self._uid("plans_valid_user"),))
        self.assertEqual(client.get(A + "/plans", headers=h).status_code, 401)

    def test_blocked_user_cannot_use_plans_token(self):
        client, h = self._registered("plans_blocked_user")
        with xp.db() as c:
            c.execute("UPDATE svpn_users SET active=0 WHERE username='plans_blocked_user'")
        self.assertEqual(client.get(A + "/plans", headers=h).status_code, 401)


if __name__ == "__main__":
    unittest.main()
