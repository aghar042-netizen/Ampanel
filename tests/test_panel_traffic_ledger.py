"""Panel-level traffic ledger (matches the 3x-ui total) and Telegram message formatting."""
import os, sys, tempfile, time, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ["DB_PATH"] = os.path.join(_TMP.name, "pt-panel.db")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import app as xp  # noqa: E402
import tgfmt  # noqa: E402

GB = 1024 ** 3


class PanelTrafficTests(unittest.TestCase):
    def setUp(self):
        xp._PT_LAST_SNAP.clear()
        with xp.db() as c:
            for t in ("panel_traffic_state", "panel_traffic_ledger", "panel_traffic_base"):
                c.execute(f"DELETE FROM {t}")
            c.execute("DELETE FROM app_settings WHERE key='panel_traffic_since'")
            c.execute("DELETE FROM admin_usage_ledger")

    def tearDown(self):
        self.setUp()          # shared DB: leave no panel-level tracking state for other test modules

    def snap(self, ts, totals):
        return {"status": "connected", "stale": False, "last_sync": ts, "inbound_totals": totals}

    def owner(self):
        c = xp.app.test_client()
        with c.session_transaction() as s:
            s["u"] = {"role": "owner", "id": 1, "name": "o"}
        return c

    def test_baseline_then_delta_includes_clients_not_owned_by_any_admin(self):
        self.assertEqual(xp._record_panel_traffic(5, self.snap(1, {1: (10 * GB, 20 * GB)})), 0)   # baseline: history is never added
        self.assertEqual(xp._record_panel_traffic(5, self.snap(2, {1: (11 * GB, 22 * GB)})), 3 * GB)
        with xp.db() as c:
            self.assertEqual(c.execute("SELECT SUM(up_bytes+down_bytes) FROM panel_traffic_ledger").fetchone()[0], 3 * GB)

    def test_duplicate_snapshot_and_counter_reset(self):
        xp._record_panel_traffic(5, self.snap(1, {1: (5 * GB, 5 * GB)}))
        xp._record_panel_traffic(5, self.snap(2, {1: (6 * GB, 5 * GB)}))
        self.assertEqual(xp._record_panel_traffic(5, self.snap(2, {1: (9 * GB, 9 * GB)})), 0)     # same snapshot is ignored
        self.assertEqual(xp._record_panel_traffic(5, self.snap(3, {1: (1 * GB, 0)})), 1 * GB)      # reset: new value is the delta

    def test_reports_24h_and_long_ranges_use_panel_total(self):
        xp._record_panel_traffic(5, self.snap(1, {1: (0, 0)}))
        xp._record_panel_traffic(5, self.snap(2, {1: (0, 4 * GB)}))
        cl = self.owner()
        for q in ("?hours=24", "", "?from=" + time.strftime("%Y-%m-%d", time.localtime(time.time() - 89 * 86400))):
            j = cl.get("/api/reports" + q).get_json()
            self.assertEqual(j["source"], "panel_traffic_ledger+admin_usage_ledger")
            self.assertAlmostEqual(j["total"]["gb"], 4.0, places=3)
            self.assertTrue(j["daily"])
        j = cl.get("/api/reports?hours=24").get_json()
        self.assertRegex(j["daily"][-1]["date"], r"^\d{4}-\d{2}-\d{2} \d{2}:00$")

    def test_old_admin_ledger_still_counts_before_tracking_started(self):
        old = int(time.time()) - 5 * 86400
        with xp.db() as c:
            c.execute("INSERT INTO admin_usage_ledger(event_key,ts,admin_id,email,panel_id,delta_bytes,used_gb,charged_gb,unfunded_gb,up_bytes,down_bytes) VALUES('old1',?,1,'a',1,?,1,1,0,0,?)", (old, GB, GB))
        xp._record_panel_traffic(5, self.snap(1, {1: (0, 0)}))
        xp._record_panel_traffic(5, self.snap(2, {1: (0, 2 * GB)}))
        j = self.owner().get("/api/reports?from=" + time.strftime("%Y-%m-%d", time.localtime(old - 86400))).get_json()
        self.assertAlmostEqual(j["total"]["gb"], 3.0, places=3)       # 1 GB admin history + 2 GB measured at panel level

    def test_panel_state_exposes_panel_total_and_client_sum(self):
        snap = {"status": "connected", "stale": False, "refreshing": False, "response_ms": 1, "last_sync": time.time(),
                "error": None, "error_type": None, "clients": {"a": {"up": GB, "down": GB}},
                "inbound_totals": {1: (3 * GB, 9 * GB)}}
        d = xp._panel_state(1, "main", snap, True)
        self.assertEqual(d["traffic_bytes"], 12 * GB)
        self.assertEqual(d["client_traffic_bytes"], 2 * GB)


class TelegramFormatTests(unittest.TestCase):
    def test_everything_is_escaped_and_fits_telegram_limits(self):
        cap = tgfmt.backup_caption(when="2026-01-01 10:00:00", name="b<1>.json", size_bytes=10 * 1024 * 1024, encrypted=True,
                                   manual=False, host="h&x", counts={"admins": 2, "clients": 72, "panels": 1}, next_run="2026-01-01 16:00")
        self.assertIn("&lt;1&gt;", cap)
        self.assertIn("10.00 MB", cap)
        self.assertLessEqual(len(cap), 1024)
        self.assertNotIn("<script", tgfmt.event_text("cpu_high", "<script>"))

    def test_report_and_bulk_and_review(self):
        r = tgfmt.report_text(when="t", cpu=95.0, mem=10.0, disk=None, panels_ok=1, panels_total=2, traffic_total=72 * GB)
        self.assertIn("🔴", r)
        self.assertIn("72.00 GB", r)
        self.assertIn("▰", r)
        b = tgfmt.bulk_caption(order_id=3, admin="a<b", admin_id=2, volume_gb=50, unit_price=1000, total=50000, note="x")
        self.assertIn("a&lt;b", b)
        self.assertIn("50,000", b)
        self.assertIn("❌", tgfmt.review_text(order_id=3, approved=False, reason="r"))
        self.assertEqual(tgfmt.strip_html("<b>hi &amp; bye</b>"), "hi & bye")


if __name__ == "__main__":
    unittest.main()


class ProfitForecastHealthTests(unittest.TestCase):
    def setUp(self):
        with xp.db() as c:
            c.execute("DELETE FROM admin_usage_ledger"); c.execute("DELETE FROM sales_payments"); c.execute("DELETE FROM bulk_traffic_orders")
            c.execute("DELETE FROM panel_traffic_state"); c.execute("DELETE FROM panel_traffic_ledger"); c.execute("DELETE FROM app_settings WHERE key IN('panel_traffic_since','cost_per_gb_toman')")
            c.execute("INSERT OR REPLACE INTO admins(id,username,pw,volume,active) VALUES(9101,'fa-low','x',20,1)")
            c.execute("INSERT OR REPLACE INTO admins(id,username,pw,volume,active) VALUES(9102,'fa-idle','x',500,1)")

    def tearDown(self):
        self.setUp()
        with xp.db() as c:
            c.execute("DELETE FROM admins WHERE id IN(9101,9102)")

    def client(self, role="owner", uid=1):
        c = xp.app.test_client()
        with c.session_transaction() as s:
            s["u"] = {"role": role, "id": uid, "name": "t"}
        return c

    def test_health_is_owner_only(self):
        with xp.db() as c:
            c.execute("UPDATE admins SET pw=? WHERE id=9101", ("x",))
        for path in ("/api/data-health",):
            self.assertNotEqual(self.client("admin", 9101).get(path).status_code, 200)

    def test_forecast_days_left_status_and_suggestion(self):
        now = int(time.time())
        with xp.db() as c:
            for k in range(3):   # 6 GB/day for 3 days -> 20 GB lasts ~3.3 days
                c.execute("INSERT INTO admin_usage_ledger(event_key,ts,admin_id,email,panel_id,delta_bytes,used_gb,charged_gb,unfunded_gb,billable_gb,up_bytes,down_bytes) VALUES(?,?,9101,'e',1,?,6,6,0,6,0,?)",
                          (f"f{k}", now - k * 86400 + 60, 6 * GB, 6 * GB))
            c.execute("INSERT OR REPLACE INTO app_settings(key,value) VALUES('bulk_traffic_price_gb','1000')")
        j = self.client().get("/api/forecast?days=7&target_days=30").get_json()
        low = next(x for x in j["rows"] if x["admin_id"] == 9101)
        idle = next(x for x in j["rows"] if x["admin_id"] == 9102)
        self.assertEqual(idle["status"], "idle")
        self.assertIn(low["status"], ("critical", "warning"))
        self.assertGreater(low["avg_daily_gb"], 3)
        self.assertGreater(low["suggested_gb"], 0)
        self.assertEqual(low["suggested_cost"], low["suggested_gb"] * 1000)
        mine = [x["admin_id"] for x in j["rows"] if x["admin_id"] in (9101, 9102)]   # shared DB: ignore other modules' admins
        self.assertEqual(mine[0], 9101)          # most urgent first

    def test_health_flags_gap_external_and_missing(self):
        with xp.db() as c:
            c.execute("INSERT OR REPLACE INTO panels(id,name,url) VALUES(9201,'hp','http://x')")
            c.execute("INSERT OR REPLACE INTO clients(email,admin_id,panel_id,inbound,volume,coef) VALUES('mine',9101,9201,1,1,1)")
            c.execute("INSERT OR REPLACE INTO clients(email,admin_id,panel_id,inbound,volume,coef) VALUES('gone',9101,9201,1,1,1)")
        xp.SYNC._snaps[9201] = {"panel_id": 9201, "status": "connected", "stale": False, "last_sync": time.time(), "error": None,
                                "clients": {"mine": {"email": "mine", "up": GB, "down": 0}, "stranger": {"email": "stranger", "up": 0, "down": 2 * GB, "enable": True}},
                                "inbound_totals": {1: (GB, 20 * GB)}}
        try:
            j = self.client().get("/api/data-health").get_json()
            p = next(x for x in j["panels"] if x["panel_id"] == 9201)
            self.assertEqual(p["panel_total_bytes"], 21 * GB)
            self.assertEqual(p["gap_bytes"], 18 * GB)
            self.assertEqual((p["external_clients"], p["missing_clients"]), (1, 1))
            self.assertEqual(p["top_external"][0]["email"], "stranger")
            self.assertTrue(any("حذف‌شده" in i["text"] for i in j["issues"]))
            self.assertLess(j["score"], 100)
        finally:
            xp.SYNC._snaps.pop(9201, None)
            with xp.db() as c:
                c.execute("DELETE FROM clients WHERE panel_id=9201"); c.execute("DELETE FROM panels WHERE id=9201")
