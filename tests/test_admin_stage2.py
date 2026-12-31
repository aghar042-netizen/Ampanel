"""Admin-focused regression tests. All external panel operations are mocked."""
import json
import os
import tempfile
import time
import unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ.setdefault("DB_PATH", os.path.join(_TMP.name, "admin-stage2.db"))
os.environ["AMPANEL_SYNC_BG"] = "0"

import app as xp  # noqa: E402
import migrations  # noqa: E402
from werkzeug.security import generate_password_hash

AID, BID, PID, SID = 98301, 98302, 98311, 98312
EMAIL, OTHER = "stage2-alice", "stage2-bob"
ANAME, BNAME, PASSWORD = "stage2-admin-a", "stage2-admin-b", "STage2-Pass-123!"
GB = xp.GB


class AdminStage2Tests(unittest.TestCase):
    def setUp(self):
        self.cleanup()
        self.owner = xp.app.test_client()
        with self.owner.session_transaction() as s:
            s["u"] = {"role":"owner","name":"owner"}
        pw = generate_password_hash(PASSWORD)
        with xp.db() as c:
            for aid, name in ((AID, ANAME),(BID,BNAME)):
                c.execute("INSERT INTO admins(id,username,pw,volume,active,coef,permissions) VALUES(?,?,?,?,1,1,?)",
                          (aid,name,pw,100,json.dumps({"manage_own_api_keys":True,"custom_identifiers":True})))
            for pid,pt in ((PID,"xui"),(SID,"pasarguard")):
                c.execute("INSERT INTO panels(id,name,url,username,pw,ptype) VALUES(?,?,?,?,?,?)",
                          (pid,pt,"http://127.0.0.1:1","demo","demo",pt))
            for email,aid in ((EMAIL,AID),(OTHER,BID)):
                c.execute("INSERT INTO clients(email,admin_id,panel_id,inbound,inbounds,volume,coef,sub_id,sub_token,uid) VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (email,aid,PID,1,"[1]",10,1,"shared-collision","private-"+email,"uuid-"+email))
        self.admin = xp.app.test_client()
        with self.admin.session_transaction() as s:
            s["u"] = {"role":"admin","id":AID,"name":ANAME,"v":xp.pwv(pw),"epoch":0}
        self.addCleanup(self.cleanup)

    def cleanup(self):
        with xp.db() as c:
            for t in ("admin_usage_ledger","admin_usage_state","client_panel_bindings","client_resource_bindings",
                      "admin_credit_disabled_clients","client_usage_snapshots"):
                c.execute(f"DELETE FROM {t} WHERE email IN (?,?)",(EMAIL,OTHER))
            c.execute("DELETE FROM admin_credit_log WHERE admin_id IN (?,?)",(AID,BID))
            c.execute("DELETE FROM panel_admin_groups WHERE admin_id IN (?,?)",(AID,BID))
            c.execute("DELETE FROM api_keys WHERE owner_admin_id IN (?,?)",(AID,BID))
            c.execute("DELETE FROM clients WHERE email IN (?,?)",(EMAIL,OTHER))
            c.execute("DELETE FROM admins WHERE id IN (?,?) OR username=?",(AID,BID,"stage2-case"))
            c.execute("DELETE FROM panels WHERE id IN (?,?)",(PID,SID))
            c.execute("DELETE FROM audit WHERE actor IN (?,?)",(ANAME,BNAME))

    def test_denied_api_key_never_installs_browser_session(self):
        created = self.admin.post("/api/my-api-keys", json={"name":"stage2-key","permissions":["clients_read"]})
        self.assertEqual(created.status_code,201,created.get_json())
        token = created.get_json()["api_key"]
        self.assertEqual(self.owner.put(f"/api/admins/{AID}",json={"permissions":{"manage_own_api_keys":False}}).status_code,200)
        c = xp.app.test_client()
        r = c.get("/api/v1/clients",headers={"Authorization":"Bearer "+token})
        self.assertEqual(r.status_code,403)
        self.assertNotIn("Set-Cookie",r.headers)
        self.assertEqual(c.get("/api/me").status_code,401)

    def test_disable_then_enable_requires_fresh_login(self):
        self.assertEqual(self.admin.get("/api/me").status_code,200)
        self.assertEqual(self.owner.put(f"/api/admins/{AID}",json={"active":"false"}).status_code,200)
        self.assertEqual(self.owner.put(f"/api/admins/{AID}",json={"active":True}).status_code,200)
        self.assertEqual(self.admin.get("/api/me").status_code,401)
        self.assertEqual(self.admin.post("/api/login",json={"username":ANAME,"password":PASSWORD},
                                         environ_overrides={"REMOTE_ADDR":"127.0.0.19"}).status_code,200)
        self.assertEqual(self.admin.get("/api/me").status_code,200)

    def test_strict_admin_edit_is_atomic_and_records_credit_change(self):
        r = self.owner.put(f"/api/admins/{AID}",json={"volume":"invalid","active":False})
        self.assertEqual(r.status_code,400)
        with xp.db() as c:
            self.assertEqual(tuple(c.execute("SELECT volume,active FROM admins WHERE id=?",(AID,)).fetchone()),(100,1))
        with mock.patch.object(xp,"_reconcile_admin_credit_clients",return_value={"enabled":0,"disabled":0,"failed":0}):
            r = self.owner.put(f"/api/admins/{AID}",json={"volume":45,"can_set_client_coef":"false"})
        self.assertEqual(r.status_code,200,r.get_json())
        with xp.db() as c:
            self.assertEqual(tuple(c.execute("SELECT volume,can_set_client_coef FROM admins WHERE id=?",(AID,)).fetchone()),(45,0))
            self.assertEqual(tuple(c.execute("SELECT balance_before,balance_after,delta_gb FROM admin_credit_log WHERE admin_id=?",(AID,)).fetchone()),(100,45,-55))

    def test_case_insensitive_duplicate_and_reserved_user(self):
        body = {"username":"stage2-case","password":PASSWORD}
        self.assertEqual(self.owner.post("/api/admins",json=body).status_code,200)
        self.assertEqual(self.owner.post("/api/admins",json={**body,"username":"STAGE2-CASE"}).status_code,400)
        self.assertEqual(self.owner.post("/api/admins",json={**body,"username":xp.OWNER_USER.upper()}).status_code,400)

    def test_malformed_allowance_is_fail_closed(self):
        with xp.db() as c:
            c.execute("UPDATE admins SET allowed=? WHERE id=?",('{"98311:1":true}',AID))
        self.assertFalse(xp.admin_allows(AID,PID,1))
        self.assertEqual(self.admin.get("/api/panels/lite").get_json(),[])
        self.assertEqual(xp._admin_allowed_raw(99999999),set())
        self.assertEqual(self.owner.put(f"/api/admins/{AID}",json={"allowed":["00098311:01"]}).status_code,200)
        self.assertTrue(xp.admin_allows(AID,PID,1))

    def test_colliding_subscription_id_never_groups_two_admins(self):
        with xp.db() as c:
            row=c.execute("SELECT * FROM clients WHERE email=?",(EMAIL,)).fetchone()
        self.assertEqual([x["email"] for x in xp._group(row)],[EMAIL])
        self.assertIsNone(xp._sub_ctx("shared-collision"))
        self.assertEqual(self.admin.get(f"/api/clients/{OTHER}/sub").status_code,404)
        self.assertEqual(self.admin.get(f"/api/clients/{EMAIL}/configs").status_code,404)

    def test_multiplanel_transfer_rebills_both_panels(self):
        with xp.db() as c:
            c.execute("INSERT INTO client_panel_bindings(email,panel_id,status) VALUES(?,?, 'synced')",(EMAIL,SID))
            c.execute("UPDATE clients SET admin_id=0 WHERE email=?",(EMAIL,))
        def snap(pid,email):
            return {"status":"connected","last_sync":time.time(),"clients":{email:{"ibs":[1],"up":0,"down":(2 if pid==PID else 3)*GB}}}
        with mock.patch.object(xp,"_single_client_snapshot",side_effect=snap):
            with xp._usage_account_lock:
                with xp.db() as c:
                    c.execute("UPDATE clients SET admin_id=? WHERE email=?",(AID,EMAIL))
                xp._transfer_client_billing(PID,EMAIL,0,AID)
                with xp.db() as c:
                    self.assertAlmostEqual(c.execute("SELECT volume FROM admins WHERE id=?",(AID,)).fetchone()[0],95)
                    c.execute("UPDATE clients SET admin_id=? WHERE email=?",(BID,EMAIL))
                xp._transfer_client_billing(PID,EMAIL,AID,BID)
        with xp.db() as c:
            self.assertEqual([x[0] for x in c.execute("SELECT volume FROM admins WHERE id IN (?,?) ORDER BY id",(AID,BID))],[100,95])
            self.assertEqual({x[0] for x in c.execute("SELECT admin_id FROM admin_usage_state WHERE email=?",(EMAIL,))},{BID})
        xp._account_panel_usage(PID,snap(PID,EMAIL))
        xp._account_panel_usage(SID,snap(SID,EMAIL))
        with xp.db() as c:
            self.assertAlmostEqual(c.execute("SELECT volume FROM admins WHERE id=?",(BID,)).fetchone()[0],95)

    def test_same_name_on_unbound_panel_is_not_billed(self):
        snap={"status":"connected","last_sync":time.time(),"clients":{EMAIL:{"ibs":[1],"up":0,"down":5*GB}}}
        xp._account_panel_usage(SID,snap,assign_bill=True)
        with xp.db() as c:
            self.assertEqual(c.execute("SELECT volume FROM admins WHERE id=?",(AID,)).fetchone()[0],100)
            self.assertIsNone(c.execute("SELECT 1 FROM admin_usage_state WHERE panel_id=? AND email=?",(SID,EMAIL)).fetchone())

    def test_zero_credit_prevents_activation_and_failed_provider_is_retried(self):
        with xp.db() as c:
            c.execute("UPDATE admins SET volume=0 WHERE id=?",(AID,))
            c.execute("INSERT INTO admin_credit_disabled_clients(admin_id,email,panel_id) VALUES(?,?,?)",(AID,EMAIL,PID))
        self.assertEqual(self.admin.put(f"/api/clients/{EMAIL}",json={"enable":True}).status_code,403)
        r=self.admin.post("/api/clients",json={"name":"stage2-credit-zero","volume":1,"days":1,"panel":PID,"inbounds":[1]})
        self.assertEqual(r.status_code,403)
        provider=mock.Mock()
        provider.get_user.return_value={"enabled":True,"status":"active"}
        provider.set_enabled.side_effect=[False,True]
        with mock.patch.object(xp.PM,"provider",return_value=provider):
            self.assertEqual(xp._reconcile_admin_credit_clients(AID)["failed"],1)
            self.assertEqual(xp._reconcile_admin_credit_clients(AID)["disabled"],1)
        self.assertEqual(provider.set_enabled.call_count,2)

    def test_owner_created_key_cannot_be_modified_by_admin(self):
        r=self.owner.post("/api/api-keys",json={"name":"owner-key","permissions":["clients_read"],"owner_admin_id":AID})
        self.assertEqual(r.status_code,201,r.get_json())
        kid=r.get_json()["id"]
        personal=self.admin.post("/api/my-api-keys",json={"name":"personal-key","permissions":["clients_read"]})
        self.assertEqual(personal.status_code,201,personal.get_json())
        response=self.admin.get("/api/my-api-keys")
        self.assertEqual(response.status_code,200,response.get_json())
        listed={k["id"]:k for k in response.get_json()["keys"]}
        self.assertIs(listed[kid]["owner_managed"],True)
        self.assertIs(listed[personal.get_json()["id"]]["owner_managed"],False)
        self.assertEqual(self.admin.put(f"/api/my-api-keys/{kid}",json={"name":"changed"}).status_code,404)
        self.assertEqual(self.admin.delete(f"/api/my-api-keys/{kid}",json={}).status_code,404)
        self.assertEqual(self.admin.delete(f"/api/my-api-keys/{kid}/permanent",json={}).status_code,404)
        with xp.db() as c:
            self.assertEqual(tuple(c.execute("SELECT name,is_active FROM api_keys WHERE id=?",(kid,)).fetchone()),("owner-key",1))

    def test_direct_admin_routes_respect_permissions(self):
        r=self.owner.put(f"/api/admins/{AID}",json={"permissions":{"view_clients":False,"bulk_change_inbounds":False,"manage_own_api_keys":False}})
        self.assertEqual(r.status_code,200,r.get_json())
        self.assertEqual(self.admin.get(f"/api/clients/{EMAIL}/usage").status_code,403)
        self.assertEqual(self.admin.get(f"/api/clients/{EMAIL}/assignments").status_code,403)
        self.assertEqual(self.admin.post("/api/clients/bulk-assignments",json={}).status_code,403)
        self.assertEqual(self.admin.delete("/api/my-api-keys/1/permanent",json={}).status_code,403)

    def test_admin_delete_never_probes_unrelated_panel(self):
        with mock.patch.object(xp,"_delete_on_panel",return_value=True) as delete, mock.patch.object(xp,"_panels_listing",return_value=[PID,SID]) as listing:
            r=self.admin.delete(f"/api/clients/{EMAIL}",json={})
        self.assertEqual(r.status_code,200,r.get_json())
        self.assertEqual([x.args[0] for x in delete.call_args_list],[PID])
        listing.assert_not_called()

    def test_secondary_delete_failure_keeps_local_record(self):
        with xp.db() as c:
            c.execute("INSERT INTO client_panel_bindings(email,panel_id,status) VALUES(?,?, 'synced')",(EMAIL,SID))
        with mock.patch.object(xp,"_delete_on_panel",side_effect=[True,xp.XErr("test outage")]):
            r=self.admin.delete(f"/api/clients/{EMAIL}",json={})
        self.assertEqual(r.status_code,502,r.get_json())
        self.assertTrue(r.get_json()["partial"])
        with xp.db() as c:
            self.assertIsNotNone(c.execute("SELECT 1 FROM clients WHERE email=?",(EMAIL,)).fetchone())
            self.assertEqual(c.execute("SELECT status FROM client_panel_bindings WHERE panel_id=? AND email=?",(SID,EMAIL)).fetchone()[0],"error")

    def test_pasarguard_primary_edit_uses_provider(self):
        with xp.db() as c:
            c.execute("UPDATE clients SET panel_id=?,inbound=0 WHERE email=?",(SID,EMAIL))
            c.execute("INSERT INTO client_panel_bindings(email,panel_id,remote_id,status) VALUES(?,?,?,'synced')",(EMAIL,SID,"17"))
        provider=mock.Mock()
        provider.update_user.return_value=True
        with mock.patch.object(xp.PM,"provider",return_value=provider), mock.patch.object(xp,"push_client") as xui:
            r=self.admin.put(f"/api/clients/{EMAIL}",json={"volume":20})
        self.assertEqual(r.status_code,200,r.get_json())
        provider.update_user.assert_called_once_with(EMAIL,"17",quota_bytes=20*GB,expire_ms=None,status=None,note=None)
        xui.assert_not_called()

    def test_daily_counter_counts_successful_multiplanel_creation(self):
        with xp.db() as c:
            for action,ok in (("client_add_multi",1),("client_add_multi",0),("client_add",1)):
                c.execute("INSERT INTO audit(ts,actor,action,target,ip,outcome) VALUES(?,?,?,?,?,?)",
                          (int(time.time()),ANAME,action,"stage2","",ok))
        self.assertEqual(xp._created_last_24h(ANAME),2)


if __name__ == "__main__":
    unittest.main()
