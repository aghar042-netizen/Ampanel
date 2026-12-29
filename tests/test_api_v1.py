import os, sys, tempfile, time, unittest, json
from pathlib import Path

_TMP = tempfile.TemporaryDirectory()
os.environ.update(
    OWNER_USER="owner",
    OWNER_PASS="test-owner-password-123",
    SECRET_KEY="k" * 48,
    DB_PATH=os.path.join(_TMP.name, "panel.db"),
)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as xp


def login(client, username="owner", password="test-owner-password-123"):
    r = client.post("/api/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.get_json()
    return client


class ScopedApiKeyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owner = login(xp.app.test_client())

    def create_key(self, permissions, **extra):
        payload = {"name": "test-key", "permissions": permissions, **extra}
        r = self.owner.post("/api/api-keys", json=payload)
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()

    def api_client(self, token):
        c = xp.app.test_client()
        return c, {"Authorization": "Bearer " + token}

    def test_create_and_one_time_secret(self):
        created = self.create_key(["system_read"])
        self.assertTrue(created["api_key"].startswith("amp_"))
        with xp.db() as c:
            row = c.execute("SELECT key_hash,key_prefix FROM api_keys WHERE id=?", (created["id"],)).fetchone()
        self.assertNotEqual(row["key_hash"], created["api_key"])
        self.assertEqual(row["key_prefix"], created["api_key"][:12])
        self.assertEqual(self.owner.get("/api/api-keys").status_code, 200)

    def test_bearer_auth_and_scope_enforcement(self):
        created = self.create_key(["system_read"])
        client, headers = self.api_client(created["api_key"])
        self.assertEqual(client.get("/api/v1/system/info", headers=headers).status_code, 200)
        self.assertEqual(client.get("/api/v1/clients", headers=headers).status_code, 403)

    def test_revocation_is_immediate(self):
        created = self.create_key(["system_read"])
        client, headers = self.api_client(created["api_key"])
        self.assertEqual(self.owner.delete(f"/api/api-keys/{created['id']}", json={}).status_code, 200)
        self.assertEqual(client.get("/api/v1/system/info", headers=headers).status_code, 401)

    def test_expiry_is_enforced(self):
        created = self.create_key(["system_read"])
        self.assertEqual(self.owner.put(f"/api/api-keys/{created['id']}", json={"expires_at": int(time.time()) - 1}).status_code, 400)
        # Force an expired state to exercise the runtime authenticator.
        with xp.db() as c:
            c.execute("UPDATE api_keys SET expires_at=? WHERE id=?", (int(time.time()) - 1, created["id"]))
        client, headers = self.api_client(created["api_key"])
        self.assertEqual(client.get("/api/v1/system/info", headers=headers).status_code, 401)

    def test_rate_limit_and_request_audit(self):
        created = self.create_key(["system_read"], rate_limit=1)
        client, headers = self.api_client(created["api_key"])
        self.assertEqual(client.get("/api/v1/system/info", headers=headers).status_code, 200)
        self.assertEqual(client.get("/api/v1/system/info", headers=headers).status_code, 429)
        with xp.db() as c:
            logs = c.execute("SELECT status_code,ip FROM api_request_logs WHERE api_key_id=? ORDER BY id", (created["id"],)).fetchall()
        self.assertEqual([x["status_code"] for x in logs], [200, 429])

    def test_admin_scoped_key_cannot_read_other_admins(self):
        r = self.owner.post("/api/admins", json={"username":"api_admin_1","password":"Api-Admin-Password-123!"})
        self.assertEqual(r.status_code, 200, r.get_json())
        with xp.db() as c:
            admin_id = c.execute("SELECT id FROM admins WHERE username='api_admin_1'").fetchone()[0]
        created = self.create_key(["admin_read"], owner_admin_id=admin_id)
        client, headers = self.api_client(created["api_key"])
        result = client.get("/api/v1/admins", headers=headers)
        self.assertEqual(result.status_code, 200, result.get_json())
        self.assertEqual([x["id"] for x in result.get_json()["data"]], [admin_id])
        self.owner.post("/api/admins", json={"username":"api_admin_2","password":"Api-Admin-Password-456!"})
        with xp.db() as c:
            other_id = c.execute("SELECT id FROM admins WHERE username='api_admin_2'").fetchone()[0]
            c.execute("INSERT INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id) VALUES(?,?,?,?,?,?,?,?)",
                      ("api-owned-client",admin_id,1,"uid-api-owned",5,1,0,0))
            c.execute("INSERT INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id) VALUES(?,?,?,?,?,?,?,?)",
                      ("other-owned-client",other_id,1,"uid-other-owned",5,1,0,0))
        client_key = self.create_key(["clients_read"], owner_admin_id=admin_id)
        scoped_client, scoped_headers = self.api_client(client_key["api_key"])
        clients = scoped_client.get("/api/v1/clients", headers=scoped_headers)
        self.assertEqual(clients.status_code, 200, clients.get_json())
        self.assertEqual([x["email"] for x in clients.get_json()["data"]], ["api-owned-client"])


if __name__ == "__main__":
    unittest.main()
