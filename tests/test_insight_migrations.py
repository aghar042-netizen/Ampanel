import sqlite3

import migrations


def test_stable_insight_migration_is_additive_and_idempotent(tmp_path):
    db_path = tmp_path / "insight.sqlite3"
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("CREATE TABLE panels(id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO panels(id,name) VALUES(7,'test-node')")
    conn.execute("CREATE TABLE clients(email TEXT PRIMARY KEY)")
    conn.execute("INSERT INTO clients(email) VALUES('preserve-me@example.test')")

    migrations._m13_stable_insight(conn)
    migrations._m13_stable_insight(conn)

    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    expected = {
        "insight_agents", "insight_asns", "insight_paths", "insight_metrics",
        "insight_probes", "insight_alerts", "insight_health_history", "insight_settings",
    }
    assert expected <= tables
    assert conn.execute("SELECT name FROM panels WHERE id=7").fetchone()[0] == "test-node"
    assert conn.execute("SELECT email FROM clients").fetchone()[0] == "preserve-me@example.test"

    conn.execute("INSERT INTO insight_asns(asn,name,updated_at) VALUES(12345,'Test ASN',1)")
    conn.execute("INSERT INTO insight_paths(asn,panel_id,inbound_id,first_seen) VALUES(12345,7,9,1)")
    conn.commit()
    conn.close()


def test_stable_insight_migration_is_registered_as_version_13():
    entry = next(m for m in migrations.MIGRATIONS if m[0] == 13)
    assert entry[1] == "stable_insight_foundation"
    assert migrations.MIGRATIONS[-1][0] == 22


def test_stablevpn_migrations_are_registered_after_multi_panel():
    assert migrations.MIGRATIONS[-4][0:2] == (19, "stablevpn")
    assert migrations.MIGRATIONS[-3][0:2] == (20, "stablevpn_security_and_indexes")
    assert migrations.MIGRATIONS[-2][0:2] == (21, "admin_session_epoch")
    assert migrations.MIGRATIONS[-1][0:2] == (22, "stablevpn_multi_panel_plans")


def test_unified_multi_panel_migration_creates_backup_tables_idempotently(tmp_path):
    db_path = tmp_path / "multi-panel.sqlite3"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE panels(id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("CREATE TABLE clients(email TEXT PRIMARY KEY)")
    conn.execute("INSERT INTO clients(email) VALUES('preserve@example.test')")

    migrations._m18_unified_multi_panel_subscriptions(conn)
    migrations._m18_unified_multi_panel_subscriptions(conn)

    expected = {
        "managed_panels", "client_panel_links", "client_panel_resources", "multi_subscriptions",
        "multi_subscription_panels", "multi_subscription_usage_events", "panel_health_checks",
        "panel_operation_logs", "provider_usage_snapshots", "sa_admin_inbounds", "sa_admin_panels",
        "sa_admins", "sa_audit", "sa_clients", "sa_credit_log", "sa_disabled", "sa_ledger",
        "sa_usage_state",
    }
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert expected <= tables
    assert conn.execute("SELECT email FROM clients").fetchone()[0] == "preserve@example.test"
    conn.commit()
    conn.close()
