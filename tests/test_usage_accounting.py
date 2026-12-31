"""Regression tests for admin prepaid-credit accounting from 3x-ui counter deltas."""
import os, sys, tempfile, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "usage-panel.db")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp  # noqa: E402


class UsageAccountingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with xp.db() as c:
            c.execute("INSERT OR IGNORE INTO admins(id,username,pw,volume,active) VALUES(9001,'usage-test','x',100,1)")
            c.execute("INSERT OR REPLACE INTO clients(email,admin_id,panel_id,inbound,volume,coef) VALUES('usage-client',9001,77,701,10,1)")

    def setUp(self):
        with xp.db() as c:
            for pid in (77, 78):
                c.execute("INSERT OR IGNORE INTO panels(id,name,url,enabled) VALUES(?,?,?,1)", (pid, f"usage-test-{pid}", "http://test.invalid"))
                c.execute("UPDATE panels SET enabled=1 WHERE id=?", (pid,))
            c.execute("DELETE FROM admin_usage_state WHERE panel_id=77 AND email='usage-client'")
            c.execute("DELETE FROM admin_usage_ledger WHERE email='usage-client'")
            c.execute("DELETE FROM admin_credit_disabled_clients WHERE admin_id=9001")
            c.execute("DELETE FROM client_panel_bindings WHERE email='usage-client'")
            c.execute("UPDATE admins SET volume=100,active=1,coef=1 WHERE id=9001")
            c.execute("UPDATE clients SET coef=1 WHERE email='usage-client' AND panel_id=77")

    def snap(self, up, down):
        return {"status": "connected", "stale": False,
                "clients": {"usage-client": {"up": up, "down": down}}}

    def balance(self):
        with xp.db() as c:
            return float(c.execute("SELECT volume FROM admins WHERE id=9001").fetchone()[0])

    def test_reports_use_persisted_ledger_and_return_daily_admin_breakdown(self):
        now = int(__import__("time").time())
        with xp.db() as c:
            c.execute("INSERT INTO admin_usage_ledger(event_key,ts,admin_id,email,panel_id,delta_bytes,used_gb,charged_gb,unfunded_gb,reason) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("report-ledger-test", now, 9001, "usage-client", 77, xp.GB, 1.0, 1.0, 0.0, "test"))
        try:
            client = xp.app.test_client()
            with client.session_transaction() as sess:
                sess["u"] = {"role": "owner", "id": 1, "name": "test-owner"}
            response = client.get("/api/reports")
            self.assertEqual(response.status_code, 200)
            payload = response.get_json()
            self.assertEqual(payload["source"], "admin_usage_ledger")
            self.assertGreaterEqual(payload["today"]["gb"], 1.0)
            self.assertTrue(any(x["admin_id"] == 9001 and x["gb"] >= 1.0 for x in payload["by_admin"]))
            self.assertTrue(any(x["date"] for x in payload["daily"]))
        finally:
            with xp.db() as c:
                c.execute("DELETE FROM admin_usage_ledger WHERE event_key='report-ledger-test'")

    def test_first_observation_is_baseline_and_creation_cap_is_not_debited(self):
        xp._account_panel_usage(77, self.snap(0, 0))
        self.assertEqual(self.balance(), 100)

    def test_delta_is_charged_once_not_client_cap(self):
        xp._account_panel_usage(77, self.snap(0, 0))
        xp._account_panel_usage(77, self.snap(0, 2 * xp.GB))
        xp._account_panel_usage(77, self.snap(0, 2 * xp.GB))
        self.assertAlmostEqual(self.balance(), 98)
        with xp.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM admin_usage_ledger WHERE email='usage-client'").fetchone()[0], 1)


    def test_consumed_traffic_is_deducted_from_admin_credit(self):
        # Creating a 10 GB client does not reserve/deduct 10 GB. Only measured
        # traffic is billed: 5 GB consumed -> 5 GB removed from admin credit.
        xp._account_panel_usage(77, self.snap(0, 0))
        xp._account_panel_usage(77, self.snap(0, 5 * xp.GB))
        self.assertAlmostEqual(self.balance(), 95.0)
        with xp.db() as c:
            row = c.execute("SELECT used_gb,charged_gb,inbound_id FROM admin_usage_ledger WHERE email='usage-client'").fetchone()
        self.assertAlmostEqual(row["used_gb"], 5.0)
        self.assertAlmostEqual(row["charged_gb"], 5.0)
        self.assertEqual(row["inbound_id"], 701)

    def test_client_coefficient_is_applied_to_consumed_traffic(self):
        with xp.db() as c:
            c.execute("UPDATE clients SET coef=1.5 WHERE email='usage-client' AND panel_id=77")
        xp._account_panel_usage(77, self.snap(0, 0))
        xp._account_panel_usage(77, self.snap(0, 2 * xp.GB))
        # 2 GB measured x 1.5 client coefficient = 3 GB billed.
        self.assertAlmostEqual(self.balance(), 97.0)
        with xp.db() as c:
            row = c.execute("SELECT used_gb,billable_gb,charged_gb FROM admin_usage_ledger WHERE email='usage-client'").fetchone()
        self.assertAlmostEqual(row["used_gb"], 2.0)
        self.assertAlmostEqual(row["billable_gb"], 3.0)
        self.assertAlmostEqual(row["charged_gb"], 3.0)

    def test_disabled_admin_existing_clients_still_deduct_credit(self):
        with xp.db() as c:
            c.execute("UPDATE admins SET active=0 WHERE id=9001")
        try:
            xp._account_panel_usage(77, self.snap(0, 0))
            xp._account_panel_usage(77, self.snap(0, xp.GB))
            self.assertAlmostEqual(self.balance(), 99.0)
        finally:
            with xp.db() as c:
                c.execute("UPDATE admins SET active=1 WHERE id=9001")

    def test_zero_admin_credit_disables_existing_clients_and_reenables_after_topup(self):
        from unittest.mock import Mock, patch
        with xp.db() as c:
            c.execute("UPDATE admins SET volume=0 WHERE id=9001")
            c.execute("DELETE FROM admin_credit_disabled_clients WHERE admin_id=9001")
        provider = Mock()
        provider.get_user.return_value = {"enabled": True, "status": "active"}
        with patch.object(xp.PM, "provider", return_value=provider):
            disabled = xp._reconcile_admin_credit_clients(9001)
            self.assertEqual(disabled["disabled"], 1)
            provider.set_enabled.assert_called_with("usage-client", "", enabled=False)
            with xp.db() as c:
                self.assertEqual(c.execute("SELECT COUNT(*) FROM admin_credit_disabled_clients WHERE admin_id=9001").fetchone()[0], 1)
                c.execute("UPDATE admins SET volume=10 WHERE id=9001")
            enabled = xp._reconcile_admin_credit_clients(9001)
            self.assertEqual(enabled["enabled"], 1)
            provider.set_enabled.assert_called_with("usage-client", "", enabled=True)
            with xp.db() as c:
                self.assertEqual(c.execute("SELECT COUNT(*) FROM admin_credit_disabled_clients WHERE admin_id=9001").fetchone()[0], 0)

    def test_counter_reset_is_not_negative_or_double_billed(self):
        xp._account_panel_usage(77, self.snap(0, 5 * xp.GB))
        xp._account_panel_usage(77, self.snap(0, 1 * xp.GB))
        self.assertAlmostEqual(self.balance(), 99)

    def test_stale_snapshot_is_ignored_and_credit_never_negative(self):
        xp._account_panel_usage(77, self.snap(0, 0))
        stale = self.snap(0, 50 * xp.GB); stale["stale"] = True
        xp._account_panel_usage(77, stale)
        with xp.db() as c:
            c.execute("UPDATE admins SET volume=0.25 WHERE id=9001")
        xp._account_panel_usage(77, self.snap(0, 2 * xp.GB))
        self.assertGreaterEqual(self.balance(), 0)
        with xp.db() as c:
            row = c.execute("SELECT used_gb,charged_gb,unfunded_gb FROM admin_usage_ledger WHERE email='usage-client'").fetchone()
        self.assertAlmostEqual(row["charged_gb"], 0.25)
        self.assertAlmostEqual(row["unfunded_gb"], 1.75)


    def test_partial_credit_exhaustion_disables_client(self):
        from unittest.mock import Mock, patch
        with xp.db() as c:
            c.execute("UPDATE admins SET volume=1 WHERE id=9001")
            c.execute("DELETE FROM admin_credit_disabled_clients WHERE admin_id=9001")
        xp._account_panel_usage(77, self.snap(0, 0))
        xp._account_panel_usage(77, self.snap(0, 2 * xp.GB))
        self.assertAlmostEqual(self.balance(), 0.0)
        provider = Mock()
        provider.get_user.return_value = {"enabled": True, "status": "active"}
        with patch.object(xp.PM, "provider", return_value=provider):
            result = xp._reconcile_admin_credit_clients(9001)
        self.assertEqual(result["disabled"], 1)
        provider.set_enabled.assert_called_once_with("usage-client", "", enabled=False)

    def test_transferred_client_is_not_reenabled_by_previous_admin_topup(self):
        """Regression: a client disabled under admin A, then moved to admin B (zero credit),
        must not be re-enabled when A is topped up, and must not flap between A and B."""
        from unittest.mock import Mock, patch
        with xp.db() as c:
            c.execute("INSERT OR IGNORE INTO admins(id,username,pw,volume,active) VALUES(9002,'usage-test-b','x',0,1)")
            c.execute("UPDATE admins SET volume=0 WHERE id=9001")
            c.execute("DELETE FROM admin_credit_disabled_clients WHERE admin_id IN (9001,9002)")
            c.execute("UPDATE clients SET admin_id=9001 WHERE email='usage-client'")
        provider = Mock()
        provider.get_user.return_value = {"enabled": True, "status": "active"}
        with patch.object(xp.PM, "provider", return_value=provider):
            xp._reconcile_admin_credit_clients(9001)           # A at zero credit: client disabled + tracked
            with xp.db() as c:                                  # owner moves the client to B (zero credit)
                c.execute("UPDATE clients SET admin_id=9002 WHERE email='usage-client'")
            provider.reset_mock()
            provider.get_user.return_value = {"enabled": False, "status": "disabled"}
            with xp.db() as c:
                c.execute("UPDATE admins SET volume=50 WHERE id=9001")   # A gets credit again
            xp._reconcile_admin_credit_clients(9001)
            provider.set_enabled.assert_not_called()           # must NOT enable a client A no longer owns
            with xp.db() as c:
                owners = [int(r[0]) for r in c.execute(
                    "SELECT admin_id FROM admin_credit_disabled_clients WHERE email='usage-client'")]
            self.assertEqual(owners, [9002])                    # tracking handed over to the current owner
            with xp.db() as c:
                c.execute("UPDATE admins SET volume=0 WHERE id=9001")
                c.execute("UPDATE admins SET volume=0 WHERE id=9002")
        with xp.db() as c:
            c.execute("UPDATE clients SET admin_id=9001 WHERE email='usage-client'")
            c.execute("DELETE FROM admin_credit_disabled_clients WHERE admin_id IN (9001,9002)")
            c.execute("DELETE FROM admins WHERE id=9002")

    def test_failed_panel_disable_is_retried_on_next_reconcile(self):
        from unittest.mock import Mock, patch
        with xp.db() as c:
            c.execute("UPDATE admins SET volume=0 WHERE id=9001")
            c.execute("DELETE FROM admin_credit_disabled_clients WHERE admin_id=9001")
        provider = Mock()
        provider.get_user.return_value = {"enabled": True, "status": "active"}
        provider.set_enabled.side_effect = [RuntimeError("temporary panel outage"), None]
        with patch.object(xp.PM, "provider", return_value=provider):
            first = xp._reconcile_admin_credit_clients(9001)
            second = xp._reconcile_admin_credit_clients(9001)
        self.assertEqual(first["failed"], 1)
        self.assertEqual(second["disabled"], 1)
        self.assertEqual(provider.set_enabled.call_count, 2)

    def test_manual_disabled_client_is_not_claimed_or_reenabled(self):
        from unittest.mock import Mock, patch
        with xp.db() as c:
            c.execute("UPDATE admins SET volume=0 WHERE id=9001")
            c.execute("DELETE FROM admin_credit_disabled_clients WHERE admin_id=9001")
        provider = Mock()
        provider.get_user.return_value = {"enabled": False, "status": "disabled"}
        with patch.object(xp.PM, "provider", return_value=provider):
            result = xp._reconcile_admin_credit_clients(9001)
            self.assertEqual(result["disabled"], 0)
            with xp.db() as c:
                self.assertEqual(c.execute("SELECT COUNT(*) FROM admin_credit_disabled_clients WHERE admin_id=9001").fetchone()[0], 0)
                c.execute("UPDATE admins SET volume=10 WHERE id=9001")
            restored = xp._reconcile_admin_credit_clients(9001)
        self.assertEqual(restored["enabled"], 0)
        provider.set_enabled.assert_not_called()

    def test_all_bound_panels_are_disabled_and_restored(self):
        from unittest.mock import Mock, patch
        providers = {77: Mock(), 78: Mock()}
        for provider in providers.values():
            provider.get_user.return_value = {"enabled": True, "status": "active"}
        with xp.db() as c:
            c.execute("UPDATE admins SET volume=0 WHERE id=9001")
            c.execute("DELETE FROM admin_credit_disabled_clients WHERE admin_id=9001")
            c.execute("DELETE FROM client_panel_bindings WHERE email='usage-client'")
            c.execute("INSERT INTO client_panel_bindings(email,panel_id,remote_id,status) VALUES('usage-client',77,'xui-77','synced')")
            c.execute("INSERT INTO client_panel_bindings(email,panel_id,remote_id,status) VALUES('usage-client',78,'pg-78','synced')")
        with patch.object(xp.PM, "provider", side_effect=lambda pid: providers[pid]):
            disabled = xp._reconcile_admin_credit_clients(9001)
            self.assertEqual(disabled["disabled"], 2)
            providers[77].set_enabled.assert_called_once_with("usage-client", "xui-77", enabled=False)
            providers[78].set_enabled.assert_called_once_with("usage-client", "pg-78", enabled=False)
            with xp.db() as c:
                c.execute("UPDATE admins SET volume=10 WHERE id=9001")
            enabled = xp._reconcile_admin_credit_clients(9001)
        self.assertEqual(enabled["enabled"], 2)
        providers[77].set_enabled.assert_called_with("usage-client", "xui-77", enabled=True)
        providers[78].set_enabled.assert_called_with("usage-client", "pg-78", enabled=True)
        with xp.db() as c:
            c.execute("DELETE FROM client_panel_bindings WHERE email='usage-client'")



    def test_editing_admin_volume_reconciles_remote_clients_immediately(self):
        from unittest.mock import patch
        client = xp.app.test_client()
        with client.session_transaction() as sess:
            sess["u"] = {"role": "owner", "id": 1, "name": "test-owner"}
        with patch.object(xp, "_reconcile_admin_credit_clients", return_value={"disabled": 1, "enabled": 0, "failed": 0}) as reconcile:
            response = client.put("/api/admins/9001", json={"volume": 0})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["credit_sync"]["disabled"], 1)
        reconcile.assert_called_once_with(9001)



if __name__ == "__main__":
    unittest.main()


class AssignmentAndLookupTests(UsageAccountingTests):
    """Usage billed to an admin: consumed traffic at assignment, and e-mail case-insensitive lookup."""

    def test_traffic_consumed_before_assignment_is_billed_to_new_admin(self):
        # Client already used 10 GB; it is assigned to the admin now -> 10 GB leaves admin credit.
        xp._account_panel_usage(77, self.snap(0, 10 * xp.GB), assign_bill=True)
        self.assertAlmostEqual(self.balance(), 90.0)

    def test_plain_first_observation_still_baselines(self):
        # Without an assignment, pre-existing counters are not billed (unchanged behaviour).
        xp._account_panel_usage(77, self.snap(0, 10 * xp.GB))
        self.assertEqual(self.balance(), 100)

    def test_email_case_mismatch_is_still_billed(self):
        xp._account_panel_usage(77, self.snap(0, 0))
        mixed = {"status": "connected", "stale": False,
                 "clients": {"Usage-Client": {"up": 0, "down": 3 * xp.GB}}}
        xp._account_panel_usage(77, mixed)
        self.assertAlmostEqual(self.balance(), 97.0)

    def test_assignment_billing_is_idempotent_on_repeated_snapshot(self):
        snap = self.snap(0, 4 * xp.GB)
        xp._account_panel_usage(77, snap, assign_bill=True)
        xp._account_panel_usage(77, snap, assign_bill=True)
        self.assertAlmostEqual(self.balance(), 96.0)


class RefundOnRemovalTests(UsageAccountingTests):
    """Credit consumed by a client is returned to its admin when the client leaves that admin."""

    def _remove_from_admin(self, new_admin_id=0):
        with xp.db() as c:
            c.execute("UPDATE clients SET admin_id=? WHERE email='usage-client'", (new_admin_id,))

    def test_refund_returns_consumed_credit_and_figures_net_to_zero(self):
        xp._account_panel_usage(77, self.snap(0, 0))
        xp._account_panel_usage(77, self.snap(0, 6 * xp.GB))
        self.assertAlmostEqual(self.balance(), 94.0)
        with xp.db() as c:
            refunded = xp._refund_client_usage(c, 9001, "usage-client", "test")
        self.assertAlmostEqual(refunded, 6.0)
        self.assertAlmostEqual(self.balance(), 100.0)
        with xp.db() as c:
            net = c.execute("SELECT SUM(charged_gb),SUM(unfunded_gb) FROM admin_usage_ledger "
                            "WHERE admin_id=9001 AND lower(email)='usage-client'").fetchone()
        self.assertAlmostEqual(net[0], 0.0)
        self.assertAlmostEqual(net[1], 0.0)

    def test_refund_is_not_repeated(self):
        xp._account_panel_usage(77, self.snap(0, 0))
        xp._account_panel_usage(77, self.snap(0, 3 * xp.GB))
        with xp.db() as c:
            xp._refund_client_usage(c, 9001, "usage-client", "first")
            again = xp._refund_client_usage(c, 9001, "usage-client", "second")
        self.assertEqual(again, 0.0)
        self.assertAlmostEqual(self.balance(), 100.0)

    def test_unfunded_usage_is_removed_from_consumed_without_credit(self):
        with xp.db() as c:
            c.execute("UPDATE admins SET volume=2 WHERE id=9001")
        xp._account_panel_usage(77, self.snap(0, 0))
        xp._account_panel_usage(77, self.snap(0, 5 * xp.GB))   # 2 charged, 3 unfunded
        with xp.db() as c:
            xp._refund_client_usage(c, 9001, "usage-client", "test")
        self.assertAlmostEqual(self.balance(), 2.0)              # only the charged part comes back
        with xp.db() as c:
            consumed = c.execute("SELECT COALESCE(SUM(charged_gb+unfunded_gb),0) FROM admin_usage_ledger "
                                 "WHERE admin_id=9001 AND lower(email)='usage-client'").fetchone()[0]
        self.assertAlmostEqual(consumed, 0.0)

    def test_traffic_while_unowned_is_not_billed_to_next_admin(self):
        xp._account_panel_usage(77, self.snap(0, 0))
        xp._account_panel_usage(77, self.snap(0, 2 * xp.GB))      # billed to admin 9001
        self._remove_from_admin(0)
        xp._account_panel_usage(77, self.snap(0, 10 * xp.GB))     # 8 GB used while unowned
        with xp.db() as c:
            c.execute("UPDATE clients SET admin_id=9001 WHERE email='usage-client'")
        xp._account_panel_usage(77, self.snap(0, 10 * xp.GB))     # reassigned, no new traffic
        self.assertAlmostEqual(self.balance(), 98.0)
