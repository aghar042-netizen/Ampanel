"""Regression cases for active panel features (no Android or legacy bot)."""
import os
import tempfile
import time
import unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ.setdefault("DB_PATH", os.path.join(_TMP.name, "hardening.db"))
os.environ["AMPANEL_SYNC_BG"] = "0"

import app as xp
import core
import panelsync
from providers.pasarguard import PasarguardProvider
from providers.base import PanelResourceError


class PanelHardening(unittest.TestCase):
    def test_string_false_does_not_grant_permissions(self):
        for value in (False, "false", "0", "no", [], {}, None, 2):
            self.assertFalse(core.sanitize_policy({"view_clients": value}, partial=True)["view_clients"])
        self.assertTrue(core.sanitize_policy({"view_clients": "true"}, partial=True)["view_clients"])

    def test_modern_explicit_zero_is_not_lost(self):
        previous = panelsync._entry("u", 1)
        previous.update(ibs=[1], up=100, down=80, total=1000, expiryTime=1893456000000, enable=False)
        rows, _ = panelsync.parse_modern_clients([dict(email="u", up=0, down=0, expiryTime=0, totalGB=0)])
        r = panelsync.combine({"u": previous}, rows)["u"]
        self.assertEqual([r[k] for k in ("up", "down", "expiryTime", "total")], [0, 0, 0, 0])
        self.assertFalse(r["enable"])
        rows, _ = panelsync.parse_modern_clients([dict(email="u", up=1)])
        r = panelsync.combine({"u": previous}, rows)["u"]
        self.assertEqual((r["up"], r["down"], r["total"]), (1, 80, 1000))

    def test_pg_iso_expiry(self):
        p = object.__new__(PasarguardProvider)
        for value in ("2030-01-01T00:00:00Z", "2030-01-01T00:00:00", 1893456000, 1893456000000):
            self.assertEqual(p.normalize_user({"username":"u", "expire":value})["expire_ms"], 1893456000000)

    def test_pg_incomplete_page_is_an_error_not_an_empty_snapshot(self):
        p = object.__new__(PasarguardProvider)
        p._call = mock.Mock(side_effect=[{"users":[{"username":"u"}], "total":2}, {"users":[], "total":2}])
        p._json = lambda data: data
        with self.assertRaises(PanelResourceError):
            p.list_users(limit=1)
        p._call = mock.Mock(return_value={"unexpected": []})
        with self.assertRaises(PanelResourceError):
            p.list_users()

    def test_missing_backup_table_is_not_treated_as_empty(self):
        with self.assertRaises(ValueError):
            xp._xp_unwrap(dict(app="ampanel", version=4, table_names=["admins","panels","clients"],
                               tables={"admins":[], "panels":[]}), "")
        with mock.patch.object(xp, "_safety_copy") as safe:
            with self.assertRaises(ValueError):
                xp._xp_apply({"__files__":{"receipt.pdf":"not-valid-base64!"}})
            safe.assert_not_called()

    def test_restricted_admin_key_returns_403_not_500(self):
        aid = 98203
        owner = xp.app.test_client()
        with owner.session_transaction() as session:
            session["u"] = {"role": "owner", "id": 1, "name": "owner"}
        try:
            with xp.db() as c:
                c.execute("INSERT INTO admins(id,username,pw,active,permissions) VALUES(?,?,?,?,?)",
                          (aid, "hardening-restricted", "unused", 1, '{"view_clients":false}'))
            key = owner.post("/api/api-keys", json={"name":"hardening-key", "permissions":["clients_read"],
                                                   "owner_admin_id":aid})
            self.assertEqual(key.status_code, 201, key.get_json())
            headers = {"Authorization":"Bearer " + key.get_json()["api_key"]}
            c = xp.app.test_client()
            for path in ("/api/v1/clients", "/api/v1/clients/missing", "/panel/api/clients/list"):
                self.assertEqual(c.get(path, headers=headers).status_code, 403, path)
        finally:
            with xp.db() as c:
                c.execute("DELETE FROM api_keys WHERE owner_admin_id=?", (aid,))
                c.execute("DELETE FROM admins WHERE id=?", (aid,))

    def test_multi_panel_list_counts_secondary_once_for_owner_and_admin(self):
        pid, sid, aid, email = 98204, 98205, 98206, "hardening-multipanel"
        gb = 1024**3
        ts = time.time()
        def snapshot(used, name):
            return dict(status="connected", last_sync=ts, stale=False, refreshing=False, response_ms=1,
                        error_type="", error="", online=[], inbound_names={1:name},
                        clients={email:dict(email=email, up=used, down=0, total=10*gb, expiryTime=0,
                                            enable=True, inbound=1, ibs=[1], uid="uuid", subId="sub")})
        snaps = {pid:snapshot(2*gb,"Inbound"), sid:snapshot(3*gb,"Group")}
        try:
            with xp.db() as c:
                c.execute("INSERT INTO admins(id,username,pw,active,permissions) VALUES(?,?,?,?,?)",
                          (aid,"hardening-owner","unused",1,'{"view_clients":true}'))
                c.execute("INSERT INTO panels(id,name,url,username,pw,ptype) VALUES(?,?,?,?,?,?)",
                          (pid,"X","http://example.invalid","u","x","xui"))
                c.execute("INSERT INTO panels(id,name,url,username,pw,ptype) VALUES(?,?,?,?,?,?)",
                          (sid,"P","http://example.invalid","u","x","pasarguard"))
                c.execute("INSERT INTO clients(email,admin_id,panel_id,inbound,volume,coef,created_at) VALUES(?,?,?,?,?,?,?)",
                          (email,aid,pid,1,10,1,int(ts)-10))
                c.execute("INSERT INTO client_panel_bindings(email,panel_id,status) VALUES(?,?,?)",
                          (email,sid,"synced"))
            for user in ({"role":"owner","id":1,"name":"owner"},
                         {"role":"admin","id":aid,"name":"hardening-owner","v":xp.pwv("unused")}):
                c = xp.app.test_client()
                with c.session_transaction() as session:
                    session["u"] = user
                with mock.patch.object(xp.SYNC, "ensure", side_effect=lambda i: snaps.get(i)):
                    result = c.get("/api/clients")
                self.assertEqual(result.status_code, 200, result.get_json())
                rows = [r for r in result.get_json() if r["email"] == email]
                self.assertEqual(len(rows), 1)
                self.assertEqual((rows[0]["real"],rows[0]["used"]), (5,5))
                self.assertEqual(rows[0]["group_count"], 1)
                self.assertEqual({p["id"] for p in rows[0]["panels"]}, {pid,sid})
        finally:
            with xp.db() as c:
                c.execute("DELETE FROM client_panel_bindings WHERE email=?", (email,))
                c.execute("DELETE FROM clients WHERE email=?", (email,))
                c.execute("DELETE FROM panels WHERE id IN (?,?)", (pid,sid))
                c.execute("DELETE FROM admins WHERE id=?", (aid,))

    def test_reconcile_requires_complete_snapshot_and_preserves_pending_and_recent(self):
        pid = 98201
        now = int(time.time())
        emails = ["hardening-pending", "hardening-recent", "hardening-confirmed"]
        try:
            with xp.db() as c:
                for email, status, age in zip(emails, ["pending", "synced", "synced"], [100, 0, 100]):
                    c.execute("INSERT INTO clients(email,panel_id,created_at) VALUES(?,?,?)",
                              (email,pid,now-age))
                    c.execute("INSERT INTO client_panel_bindings(email,panel_id,status,created_at,synced_at) VALUES(?,?,?,?,?)",
                              (email,pid,status,now-age,now-age))
            snap = dict(status="connected", last_sync=now-1, clients={})
            self.assertEqual(xp._reconcile_deleted_panel_clients(pid, dict(snap, warnings=["partial"])), 0)
            self.assertEqual(xp._reconcile_deleted_panel_clients(pid, dict(snap, clients=None)), 0)
            self.assertEqual(xp._reconcile_deleted_panel_clients(pid, snap), 1)
            with xp.db() as c:
                actual = {r[0] for r in c.execute("SELECT email FROM clients WHERE panel_id=?", (pid,))}
            self.assertEqual(actual, set(emails[:2]))
        finally:
            with xp.db() as c:
                c.execute("DELETE FROM client_panel_bindings WHERE panel_id=?", (pid,))
                c.execute("DELETE FROM clients WHERE panel_id=?", (pid,))


if __name__ == "__main__":
    unittest.main()
