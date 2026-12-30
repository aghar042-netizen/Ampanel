import os, sqlite3, tempfile, unittest, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import migrations

LEGACY_SCHEMA = """
CREATE TABLE admins(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE, pw TEXT, coef REAL DEFAULT 1, active INTEGER DEFAULT 1, max_clients INTEGER DEFAULT 0);
CREATE TABLE clients(email TEXT PRIMARY KEY, admin_id INTEGER DEFAULT 0, inbound INTEGER, uid TEXT, volume REAL, coef REAL, expiry INTEGER, sub_id TEXT);
CREATE TABLE panels(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, url TEXT, username TEXT, pw TEXT, verify INTEGER DEFAULT 0);
CREATE TABLE audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, actor TEXT, action TEXT, target TEXT, ip TEXT);
CREATE TABLE admin_usage_ledger(id INTEGER PRIMARY KEY AUTOINCREMENT,event_key TEXT UNIQUE NOT NULL);
"""


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "panel.db")

    def tearDown(self):
        self.dir.cleanup()

    def legacy_db(self):
        c = sqlite3.connect(self.path)
        c.executescript(LEGACY_SCHEMA)
        c.execute("INSERT INTO panels(name,url,username,pw,verify) VALUES('p1','https://10.0.0.1:2053','u','enc:abc',0)")
        c.execute("INSERT INTO admins(username,pw) VALUES('reseller','hash')")
        c.execute("INSERT INTO clients(email,admin_id,volume,expiry,sub_id) VALUES('a@x',1,10,0,'sid1')")
        c.execute("INSERT INTO audit(ts,actor,action,target,ip) VALUES(1,'owner','login','','1.1.1.1')")
        c.commit(); c.close()

    def test_upgrade_preserves_data_and_adds_columns(self):
        self.legacy_db()
        self.assertEqual(migrations.run(self.path), list(range(1, 22)))
        c = sqlite3.connect(self.path)
        self.assertEqual(c.execute("SELECT email,volume,sub_id FROM clients").fetchall(), [("a@x", 10.0, "sid1")])
        self.assertEqual(c.execute("SELECT group_name FROM clients WHERE email='a@x'").fetchone(), ("reseller",))
        self.assertEqual(c.execute("SELECT group_name,sync_status FROM panel_admin_groups").fetchall(), [("reseller", "pending")])
        self.assertEqual(c.execute("SELECT name,url,verify FROM panels").fetchall(), [("p1", "https://10.0.0.1:2053", 0)])
        cols = [r[1] for r in c.execute("PRAGMA table_info(audit)")]
        for needed in ("outcome", "request_id", "detail"):
            self.assertIn(needed, cols)
        # existing audit row keeps its data and gets the default outcome
        self.assertEqual(c.execute("SELECT actor,outcome FROM audit").fetchall(), [("owner", 1)])
        self.assertEqual(c.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], migrations.MIGRATIONS[-1][0])
        history_cols = [r[1] for r in c.execute("PRAGMA table_info(client_admin_history)")]
        self.assertIn("description", history_cols)
        client_cols = [r[1] for r in c.execute("PRAGMA table_info(clients)")]
        self.assertIn("admin_sync_status", client_cols)
        self.assertIn("admin_sync_error", client_cols)
        self.assertIsNotNone(c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='server_metrics_history'").fetchone())
        ledger_cols = [r[1] for r in c.execute("PRAGMA table_info(admin_usage_ledger)")]
        self.assertIn("up_bytes", ledger_cols)
        self.assertIn("down_bytes", ledger_cols)
        # migration 17: multi-provider panels
        panel_cols = [r[1] for r in c.execute("PRAGMA table_info(panels)")]
        for needed in ("ptype", "enabled", "extra", "last_ok_at", "last_error"):
            self.assertIn(needed, panel_cols)
        self.assertEqual(c.execute("SELECT ptype FROM panels").fetchall(), [("xui",)])
        for t in ("panel_resources", "client_panel_bindings", "client_resource_bindings",
                  "client_usage_snapshots", "client_usage_history"):
            self.assertIsNotNone(c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone())
        # migrations 19-20: StableVPN storefront and security indexes
        for t in ("svpn_users", "svpn_sessions", "svpn_plans", "svpn_orders",
                  "svpn_subscriptions", "svpn_settings", "svpn_rate_limits"):
            self.assertIsNotNone(c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone())
        # migration 21: safe StableVPN failed-order recovery metadata
        order_cols = [r[1] for r in c.execute("PRAGMA table_info(svpn_orders)")]
        for needed in ("provider_touched", "attempts"):
            self.assertIn(needed, order_cols)

    def test_m17_backfills_bindings_for_existing_clients(self):
        self.legacy_db()
        c = sqlite3.connect(self.path)
        c.execute("ALTER TABLE clients ADD COLUMN panel_id INTEGER DEFAULT 0")
        c.execute("ALTER TABLE clients ADD COLUMN inbounds TEXT")
        c.execute("UPDATE clients SET panel_id=1, inbound=3, uid='uuid-1', inbounds='[3,7]' WHERE email='a@x'")
        c.commit(); c.close()
        migrations.run(self.path)
        c = sqlite3.connect(self.path)
        b = c.execute("SELECT email,panel_id,remote_id,status FROM client_panel_bindings").fetchall()
        self.assertEqual(b, [("a@x", 1, "uuid-1", "synced")])
        rids = {r[0] for r in c.execute("SELECT rid FROM client_resource_bindings WHERE email='a@x'").fetchall()}
        self.assertEqual(rids, {"3", "7"})

    def test_premigrate_backup_written_for_existing_data(self):
        self.legacy_db()
        migrations.run(self.path)
        baks = [f for f in os.listdir(self.dir.name) if ".premigrate-" in f]
        self.assertEqual(len(baks), 1)
        b = sqlite3.connect(os.path.join(self.dir.name, baks[0]))
        self.assertEqual(b.execute("SELECT COUNT(*) FROM clients").fetchone()[0], 1)
        # the backup is the OLD schema (no request_id yet)
        self.assertNotIn("request_id", [r[1] for r in b.execute("PRAGMA table_info(audit)")])
        self.assertEqual(os.stat(os.path.join(self.dir.name, baks[0])).st_mode & 0o077, 0)

    def test_retired_inbound_multiplier_table_is_dropped_after_backup(self):
        self.legacy_db()
        c = sqlite3.connect(self.path)
        c.execute("CREATE TABLE inbound_multipliers(panel_id INTEGER,inbound_id INTEGER,multiplier REAL)")
        c.execute("INSERT INTO inbound_multipliers VALUES(1,2,5)")
        c.commit(); c.close()
        migrations.run(self.path)
        c = sqlite3.connect(self.path)
        self.assertIsNone(c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='inbound_multipliers'").fetchone())
        c.close()
        bak = next(f for f in os.listdir(self.dir.name) if '.premigrate-' in f)
        old = sqlite3.connect(os.path.join(self.dir.name, bak))
        self.assertEqual(old.execute("SELECT multiplier FROM inbound_multipliers").fetchone(), (5.0,))
        old.close()

    def test_no_backup_for_empty_database(self):
        c = sqlite3.connect(self.path); c.executescript(LEGACY_SCHEMA); c.close()
        migrations.run(self.path)
        self.assertEqual([f for f in os.listdir(self.dir.name) if ".premigrate-" in f], [])

    def test_idempotent(self):
        self.legacy_db()
        migrations.run(self.path)
        self.assertEqual(migrations.run(self.path), [])

    def test_failed_migration_rolls_back_and_is_not_recorded(self):
        self.legacy_db()

        def boom(conn):
            conn.execute("ALTER TABLE clients ADD COLUMN half_done TEXT")
            raise ValueError("simulated failure")
        last = migrations.MIGRATIONS[-1][0]
        ms = migrations.MIGRATIONS + [(last + 1, "boom", boom)]
        with self.assertRaises(migrations.MigrationError):
            migrations.run(self.path, ms)
        c = sqlite3.connect(self.path)
        self.assertNotIn("half_done", [r[1] for r in c.execute("PRAGMA table_info(clients)")])
        self.assertEqual(c.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], last)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM clients").fetchone()[0], 1)

    def test_rejects_unordered_versions(self):
        with self.assertRaises(migrations.MigrationError):
            migrations.run(self.path, [(2, "b", lambda c: None), (1, "a", lambda c: None)])


if __name__ == "__main__":
    unittest.main()
