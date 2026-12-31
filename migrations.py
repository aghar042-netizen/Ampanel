"""
Versioned, forward-only SQLite migrations for AMPanel.

Rules
-----
* Existing deployments are upgraded in place; nothing is dropped or recreated.
* Every pending migration runs in its own transaction and is recorded in
  `schema_migrations` only if it succeeds. A failure rolls that migration back
  and aborts startup with a clear error (the app never runs on a half-upgraded schema).
* Before the first pending migration is applied to a database that already holds
  data, a consistent copy is written next to it (`<db>.premigrate-<UTC stamp>.bak`).
  The copy is made with SQLite's online backup API, so it is safe while the DB is in use.
* Version 1 is the baseline: the legacy bootstrap in app.py (CREATE IF NOT EXISTS +
  additive columns) still builds the v7 schema; migration 1 only records that point.
"""
import logging
import os
import sqlite3
import time

log = logging.getLogger("ampanel.migrations")


def add_column(conn, table, name, ddl):
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
    if name not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def _m1_baseline(conn):
    # Marker only: the v7 schema is created by the legacy bootstrap in app.py.
    pass


def _m2_audit_context_and_indexes(conn):
    # Audit entries gain outcome, request correlation id and a safe change summary.
    add_column(conn, "audit", "outcome", "INTEGER DEFAULT 1")      # 1 = success, 0 = failure
    add_column(conn, "audit", "request_id", "TEXT DEFAULT ''")
    add_column(conn, "audit", "detail", "TEXT DEFAULT ''")         # never secrets; truncated by caller
    conn.execute("CREATE INDEX IF NOT EXISTS ix_audit_ts ON audit(ts)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_audit_actor ON audit(actor)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_audit_request ON audit(request_id)")
    # Make this migration independent of the legacy bootstrap: ensure the indexed columns exist.
    add_column(conn, "clients", "panel_id", "INTEGER DEFAULT 0")
    add_column(conn, "clients", "sub_id", "TEXT")
    # Indexes for the most common client queries (list by reseller / panel / identifier).
    conn.execute("CREATE INDEX IF NOT EXISTS ix_clients_admin ON clients(admin_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_clients_panel ON clients(panel_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_clients_subid ON clients(sub_id)")


def _m3_admin_remote_groups(conn):
    # Sanaei/3x-ui represents a client group with the native client `group`
    # property; it does not expose a separate group CRUD resource in this API.
    conn.execute("""CREATE TABLE IF NOT EXISTS panel_admin_groups(
        admin_id INTEGER NOT NULL,
        panel_id INTEGER NOT NULL,
        group_name TEXT NOT NULL,
        sync_status TEXT NOT NULL DEFAULT 'pending',
        created_at INTEGER NOT NULL DEFAULT 0,
        updated_at INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(admin_id, panel_id),
        FOREIGN KEY(admin_id) REFERENCES admins(id) ON DELETE CASCADE,
        FOREIGN KEY(panel_id) REFERENCES panels(id) ON DELETE CASCADE
    )""")
    add_column(conn, "clients", "group_name", "TEXT NOT NULL DEFAULT ''")
    conn.execute("""UPDATE clients SET group_name=COALESCE(
        (SELECT username FROM admins WHERE admins.id=clients.admin_id), '')
        WHERE admin_id>0 AND (group_name IS NULL OR group_name='')""")
    now = int(time.time())
    conn.execute("""INSERT OR IGNORE INTO panel_admin_groups
        (admin_id,panel_id,group_name,sync_status,created_at,updated_at)
        SELECT a.id,p.id,a.username,'pending',?,? FROM admins a CROSS JOIN panels p""", (now, now))
    conn.execute("CREATE INDEX IF NOT EXISTS ix_panel_admin_groups_panel ON panel_admin_groups(panel_id)")


def _m4_client_admin_transfer_diagnostics(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS client_admin_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL,
        old_admin_id INTEGER NOT NULL DEFAULT 0, new_admin_id INTEGER NOT NULL DEFAULT 0,
        changed_at INTEGER NOT NULL, changed_by TEXT NOT NULL DEFAULT '')""")
    add_column(conn, "client_admin_history", "description", "TEXT NOT NULL DEFAULT ''")
    add_column(conn, "clients", "admin_sync_status", "TEXT NOT NULL DEFAULT 'synced'")
    add_column(conn, "clients", "admin_sync_error", "TEXT NOT NULL DEFAULT ''")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_client_admin_history_email ON client_admin_history(email, changed_at)")


def _table_exists(conn, name):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _m5_inbound_multiplier_accounting_integrity(conn):
    """Make per-inbound multiplier billing idempotent and independent of the legacy flag.

    * admin_usage_state gains ``seq`` (per-client charge sequence -> deterministic ledger
      event keys) and ``snap_ts`` (time of the last snapshot applied -> an older/duplicate
      snapshot can never be mistaken for a counter reset).
    * admin_usage_ledger gains ``inbound_ids`` (every inbound considered) and
      ``multiplier_source`` ('configured' | 'default').
    * The legacy ``inbound_multipliers.selected`` flag is no longer consulted by billing
      (it defaulted to "off" and silently turned a saved multiplier into 1x).  Rows that
      were saved with the flag off but a multiplier other than 1 are switched on, and each
      one is written to the audit table so the owner can review it.  The stored multiplier
      values themselves are never modified, and no historical ledger row or admin balance
      is touched or recalculated.
    """
    if _table_exists(conn, "admin_usage_state"):
        add_column(conn, "admin_usage_state", "seq", "INTEGER NOT NULL DEFAULT 0")
        add_column(conn, "admin_usage_state", "snap_ts", "REAL NOT NULL DEFAULT 0")
    if _table_exists(conn, "admin_usage_ledger"):
        add_column(conn, "admin_usage_ledger", "inbound_ids", "TEXT NOT NULL DEFAULT ''")
        add_column(conn, "admin_usage_ledger", "multiplier_source", "TEXT NOT NULL DEFAULT ''")
    if _table_exists(conn, "inbound_multipliers"):
        add_column(conn, "inbound_multipliers", "selected", "INTEGER NOT NULL DEFAULT 1")
        affected = conn.execute(
            "SELECT panel_id,inbound_id,multiplier FROM inbound_multipliers "
            "WHERE COALESCE(selected,0)=0 AND multiplier IS NOT NULL AND multiplier>0 AND multiplier<>1").fetchall()
        if affected and _table_exists(conn, "audit"):
            for panel_id, inbound_id, mult in affected:
                conn.execute(
                    "INSERT INTO audit(ts,actor,action,target,ip,outcome,request_id,detail) VALUES(?,?,?,?,?,?,?,?)",
                    (int(time.time()), "migration-5", "inbound_multiplier_legacy_flag_cleared",
                     f"{panel_id}:{inbound_id}", "-", 1, "",
                     f"saved multiplier {mult:g}x was ignored because the legacy enable flag was off; now applied"))
                log.warning("migration 5: panel=%s inbound=%s multiplier=%sx was saved with the legacy flag off "
                            "(billed as 1x until now); it will now be applied", panel_id, inbound_id, mult)
        conn.execute("UPDATE inbound_multipliers SET selected=1 WHERE COALESCE(selected,0)<>1")


def _m7_persistent_monitoring_and_directional_traffic(conn):
    """Persist real host telemetry and retain upload/download split per usage event."""
    if _table_exists(conn, "admin_usage_ledger"):
        add_column(conn, "admin_usage_ledger", "up_bytes", "INTEGER NOT NULL DEFAULT 0")
        add_column(conn, "admin_usage_ledger", "down_bytes", "INTEGER NOT NULL DEFAULT 0")
        # Old combined records remain valid; their directional split is explicitly unknown (0).
    conn.execute("""CREATE TABLE IF NOT EXISTS server_metrics_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sampled_at INTEGER NOT NULL,
        cpu_percent REAL, ram_percent REAL, ram_total INTEGER, ram_used INTEGER,
        disk_percent REAL, disk_total INTEGER, disk_used INTEGER,
        upload_bps REAL, download_bps REAL,
        bytes_sent INTEGER, bytes_recv INTEGER, uptime_seconds INTEGER,
        hostname TEXT NOT NULL DEFAULT '', os_name TEXT NOT NULL DEFAULT '',
        cpu_count INTEGER, source TEXT NOT NULL DEFAULT 'psutil'
    )""")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_server_metrics_sampled_at ON server_metrics_history(sampled_at)")


def _m6_retire_inbound_multipliers(conn):
    """Retire multiplier configuration without destroying historical accounting data.

    The configuration table is obsolete and is dropped after the migration runner has
    created its automatic pre-migration backup. Historical ledger columns are preserved.
    """
    conn.execute("DROP TABLE IF EXISTS inbound_multipliers")


# ---------------------------------------------------------------------------
# Versions 8-10 exist in databases written by the previous AMPanel line
# (names recorded in schema_migrations). This source did not ship their code, so
# they are reproduced here as purely ADDITIVE, idempotent column guards: on a
# database that already has the columns nothing happens, on an older one the
# columns are added with the same definitions. No row is read, changed or deleted.
# Version numbers 8, 9 and 10 are therefore taken - new migrations must start at 12.
# ---------------------------------------------------------------------------
def _m8_restore_user_admin_coefficients(conn):
    add_column(conn, "clients", "coef_override", "INTEGER NOT NULL DEFAULT 0")
    add_column(conn, "clients", "enabled", "INTEGER NOT NULL DEFAULT 1")


def _m9_admin_credit_mode(conn):
    add_column(conn, "admins", "credit_unlimited", "INTEGER NOT NULL DEFAULT 0")
    add_column(conn, "admins", "credit_mode", "TEXT NOT NULL DEFAULT 'usage'")


def _m10_admin_multiplier_and_billing_mode(conn):
    add_column(conn, "admins", "last_seen", "INTEGER NOT NULL DEFAULT 0")
    add_column(conn, "admins", "allow_custom_client_multiplier", "INTEGER NOT NULL DEFAULT 0")


def _m11_sales_orders(conn):
    """Owner sales ledger: GB x months x coefficient with a cost snapshot per sale (additive, idempotent)."""
    conn.execute("""CREATE TABLE IF NOT EXISTS sales_orders(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, customer TEXT DEFAULT '',
        volume_gb REAL NOT NULL, months REAL NOT NULL DEFAULT 1, coef REAL NOT NULL DEFAULT 1,
        price_toman INTEGER NOT NULL, cost_per_gb INTEGER NOT NULL DEFAULT 0, cost_basis TEXT NOT NULL DEFAULT 'real',
        billable_gb REAL NOT NULL DEFAULT 0, cost_toman INTEGER NOT NULL DEFAULT 0, profit_toman INTEGER NOT NULL DEFAULT 0,
        method TEXT DEFAULT 'manual', note TEXT DEFAULT '', created_by TEXT DEFAULT '',
        created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL DEFAULT 0, voided INTEGER NOT NULL DEFAULT 0)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sales_orders_ts ON sales_orders(ts)")


def backfill_legacy_order_payments(conn):
    """One payment row for every sale that has paid_toman > 0 but no payment history yet.
    Used by migration 12 and by restores of backups written before payments existed."""
    conn.execute("""INSERT INTO sales_order_payments(order_id,ts,amount_toman,method,note,created_by,created_at)
        SELECT o.id,o.ts,o.paid_toman,'legacy','',  'system', o.created_at FROM sales_orders o
        WHERE o.paid_toman>0 AND NOT EXISTS(SELECT 1 FROM sales_order_payments p WHERE p.order_id=o.id)""")


def _m12_sales_receivables(conn):
    """Payment status for sales: paid / credit (nasiye) / partial, with a per-sale payment history (additive).
    Every sale recorded before this migration was, by definition, fully paid, so it is backfilled that way."""
    conn.execute("""CREATE TABLE IF NOT EXISTS sales_order_payments(
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL, ts INTEGER NOT NULL,
        amount_toman INTEGER NOT NULL, method TEXT DEFAULT 'other', note TEXT DEFAULT '',
        created_by TEXT DEFAULT '', created_at INTEGER NOT NULL, voided INTEGER NOT NULL DEFAULT 0)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sop_order ON sales_order_payments(order_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sop_ts ON sales_order_payments(ts)")
    fresh = "paid_toman" not in [r[1] for r in conn.execute("PRAGMA table_info(sales_orders)")]
    add_column(conn, "sales_orders", "paid_toman", "INTEGER NOT NULL DEFAULT 0")
    add_column(conn, "sales_orders", "due_date", "INTEGER NOT NULL DEFAULT 0")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sales_orders_customer ON sales_orders(customer)")
    if fresh:  # only when the column was just added, so a re-run never marks credit sales as paid
        conn.execute("UPDATE sales_orders SET paid_toman=price_toman")
        backfill_legacy_order_payments(conn)


def _m16_sales_admin_scope(conn):
    """Admins keep their own sales ledger. admin_id=0 is the owner's ledger, so every existing sale stays the owner's."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sales_orders'").fetchone():
        return  # databases that never ran migration 11 (e.g. partially-applied histories) have nothing to scope
    add_column(conn, "sales_orders", "admin_id", "INTEGER NOT NULL DEFAULT 0")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sales_orders_admin ON sales_orders(admin_id,ts)")


def _m17_multi_provider_panels(conn):
    """Multi-provider panel support (3x-ui + PasarGuard).

    * ``panels`` gains the provider identity and health columns.  Every legacy
      row stays a 3x-ui panel (ptype='xui') and keeps working untouched.
    * ``panel_resources``          — cached inbound/group list per panel.
    * ``client_panel_bindings``    — per-panel user mirror (sync status, remote
      id, remote subscription token).  The legacy ``clients`` row remains the
      source of truth; bindings only add multi-panel state on top.
    * ``client_resource_bindings`` — which inbound/group of which panel a user
      is attached to.
    * ``client_usage_snapshots``   — last known used/total/expire per panel.
    * ``client_usage_history``     — periodic samples (per panel + aggregate)
      so per-panel and total history are both preserved.
    """
    if _table_exists(conn, "panels"):
        add_column(conn, "panels", "ptype", "TEXT NOT NULL DEFAULT 'xui'")
        add_column(conn, "panels", "enabled", "INTEGER NOT NULL DEFAULT 1")
        add_column(conn, "panels", "extra", "TEXT NOT NULL DEFAULT '{}'")
        add_column(conn, "panels", "last_ok_at", "INTEGER NOT NULL DEFAULT 0")
        add_column(conn, "panels", "last_error", "TEXT NOT NULL DEFAULT ''")
        conn.execute("UPDATE panels SET ptype='xui' WHERE COALESCE(ptype,'')=''")
    else:
        # Minimal databases created by external tools may not have panels yet;
        # build the complete table so app.py's CREATE IF NOT EXISTS stays a no-op.
        conn.execute("""CREATE TABLE IF NOT EXISTS panels(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, url TEXT,
            username TEXT, pw TEXT, verify INTEGER DEFAULT 0, token TEXT DEFAULT '',
            sub_url TEXT DEFAULT '', host TEXT DEFAULT '', ptype TEXT NOT NULL DEFAULT 'xui',
            enabled INTEGER NOT NULL DEFAULT 1, extra TEXT NOT NULL DEFAULT '{}',
            last_ok_at INTEGER NOT NULL DEFAULT 0, last_error TEXT NOT NULL DEFAULT '')""")
    conn.execute("""CREATE TABLE IF NOT EXISTS panel_resources(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        panel_id INTEGER NOT NULL,
        rtype TEXT NOT NULL DEFAULT 'inbound',
        rid TEXT NOT NULL,
        name TEXT NOT NULL DEFAULT '',
        protocol TEXT NOT NULL DEFAULT '',
        port INTEGER NOT NULL DEFAULT 0,
        enabled INTEGER NOT NULL DEFAULT 1,
        updated_at INTEGER NOT NULL DEFAULT 0,
        UNIQUE(panel_id, rtype, rid))""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_panel_resources_panel ON panel_resources(panel_id, rtype)")
    conn.execute("""CREATE TABLE IF NOT EXISTS client_panel_bindings(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT NOT NULL,
        panel_id INTEGER NOT NULL,
        remote_id TEXT NOT NULL DEFAULT '',
        remote_sub_token TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'pending',
        error TEXT NOT NULL DEFAULT '',
        synced_at INTEGER NOT NULL DEFAULT 0,
        created_at INTEGER NOT NULL DEFAULT 0,
        UNIQUE(email, panel_id))""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_cpb_panel ON client_panel_bindings(panel_id)")
    conn.execute("""CREATE TABLE IF NOT EXISTS client_resource_bindings(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT NOT NULL,
        panel_id INTEGER NOT NULL,
        rtype TEXT NOT NULL DEFAULT 'inbound',
        rid TEXT NOT NULL,
        UNIQUE(email, panel_id, rtype, rid))""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_crb_panel ON client_resource_bindings(panel_id)")
    conn.execute("""CREATE TABLE IF NOT EXISTS client_usage_snapshots(
        email TEXT NOT NULL,
        panel_id INTEGER NOT NULL,
        used_bytes INTEGER NOT NULL DEFAULT 0,
        total_bytes INTEGER NOT NULL DEFAULT 0,
        expire_ms INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT '',
        remote_id TEXT NOT NULL DEFAULT '',
        snap_ts INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(email, panel_id))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS client_usage_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts INTEGER NOT NULL,
        email TEXT NOT NULL,
        panel_id INTEGER NOT NULL DEFAULT 0,
        used_bytes INTEGER NOT NULL DEFAULT 0,
        total_bytes INTEGER NOT NULL DEFAULT 0,
        aggregate INTEGER NOT NULL DEFAULT 0)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_cuh_email_ts ON client_usage_history(email, ts)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_cuh_agg_ts ON client_usage_history(aggregate, ts)")
    _m17_backfill(conn)


def _m17_multi_provider_panels_schema(conn):
    """m17 without the data backfill (used by heal_schema, which backfills separately)."""
    _real = globals()["_m17_backfill"]
    globals()["_m17_backfill"] = lambda c: None
    try:
        _m17_multi_provider_panels(conn)
    finally:
        globals()["_m17_backfill"] = _real


def _m17_backfill(conn):
    # Backfill: every existing client already owns a binding to its (3x-ui) panel.
    # Guarded per column because very old databases miss some clients columns
    # (the app.py bootstrap adds them only when it runs).
    cols = {r[1] for r in conn.execute("PRAGMA table_info(clients)")}
    if {"email", "panel_id"} <= cols:
        uid_expr = "COALESCE(uid,'')" if "uid" in cols else "''"
        synced_at = "COALESCE(created_at,0)" if "created_at" in cols else "0"
        conn.execute(f"""INSERT OR IGNORE INTO client_panel_bindings(email,panel_id,remote_id,status,synced_at,created_at)
            SELECT email, panel_id, {uid_expr}, 'synced', {synced_at}, {synced_at}
            FROM clients WHERE COALESCE(panel_id,0)>0""")
        if "inbound" in cols:
            conn.execute("""INSERT OR IGNORE INTO client_resource_bindings(email,panel_id,rtype,rid)
                SELECT email, panel_id, 'inbound', CAST(inbound AS TEXT)
                FROM clients WHERE COALESCE(panel_id,0)>0 AND COALESCE(inbound,0)>0""")
        if "inbounds" in cols:
            try:
                # The migration runner connection has no row_factory: index access only.
                rows = conn.execute("SELECT email, panel_id, inbounds FROM clients WHERE COALESCE(panel_id,0)>0").fetchall()
                for em, pidx, raw in rows:
                    try:
                        ids = _json_loads_list(raw)
                    except Exception:
                        ids = []
                    for v in ids:
                        try:
                            conn.execute("INSERT OR IGNORE INTO client_resource_bindings(email,panel_id,rtype,rid) VALUES(?,?,'inbound',?)",
                                         (em, pidx, str(int(v))))
                        except (TypeError, ValueError):
                            continue
            except Exception:
                pass  # legacy DBs without the column: the single-inbound backfill above already ran


def _json_loads_list(raw):
    import json
    v = json.loads(raw or "[]")
    return v if isinstance(v, list) else []


def _m14_operating_expenses(conn):
    """Track one-time and monthly recurring operating expenses without touching sales history."""
    conn.execute("""CREATE TABLE IF NOT EXISTS operating_expenses(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'other',
        amount_toman INTEGER NOT NULL CHECK(amount_toman > 0),
        expense_date TEXT NOT NULL,
        recurrence TEXT NOT NULL DEFAULT 'once' CHECK(recurrence IN ('once','monthly')),
        end_date TEXT,
        note TEXT NOT NULL DEFAULT '',
        active INTEGER NOT NULL DEFAULT 1,
        archived_at INTEGER NOT NULL DEFAULT 0,
        created_by TEXT NOT NULL DEFAULT '',
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_operating_expenses_active_date ON operating_expenses(active,expense_date)")


def _m15_scoped_api_keys(conn):
    """Additive API-key registry, request audit and atomic per-minute rate windows."""
    conn.execute("""CREATE TABLE IF NOT EXISTS api_keys(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        key_hash TEXT NOT NULL UNIQUE,
        key_prefix TEXT NOT NULL,
        owner_admin_id INTEGER NOT NULL DEFAULT 0,
        permissions TEXT NOT NULL DEFAULT '[]',
        created_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL DEFAULT 0,
        last_used_at INTEGER NOT NULL DEFAULT 0,
        last_used_ip TEXT NOT NULL DEFAULT '',
        is_active INTEGER NOT NULL DEFAULT 1,
        rate_limit INTEGER NOT NULL DEFAULT 120,
        created_by TEXT NOT NULL DEFAULT 'owner'
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_api_keys_owner ON api_keys(owner_admin_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_api_keys_active ON api_keys(is_active,expires_at)")
    conn.execute("""CREATE TABLE IF NOT EXISTS api_request_logs(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        api_key_id INTEGER NOT NULL,
        created_at INTEGER NOT NULL,
        method TEXT NOT NULL,
        path TEXT NOT NULL,
        status_code INTEGER NOT NULL,
        ip TEXT NOT NULL DEFAULT '',
        request_id TEXT NOT NULL DEFAULT '',
        duration_ms INTEGER NOT NULL DEFAULT 0
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_api_request_logs_key_ts ON api_request_logs(api_key_id,created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_api_request_logs_ts ON api_request_logs(created_at)")
    conn.execute("""CREATE TABLE IF NOT EXISTS api_rate_windows(
        key_id INTEGER NOT NULL,
        window_start INTEGER NOT NULL,
        request_count INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(key_id,window_start),
        FOREIGN KEY(key_id) REFERENCES api_keys(id) ON DELETE CASCADE
    )""")


def _m13_stable_insight(conn):
    """Create the persistent Insight schema used by AMPanel backups (additive/idempotent)."""
    statements = [
        """CREATE TABLE IF NOT EXISTS insight_agents(
            id INTEGER PRIMARY KEY AUTOINCREMENT, panel_id INTEGER NOT NULL UNIQUE,
            name TEXT NOT NULL DEFAULT '', token_hash TEXT NOT NULL UNIQUE,
            token_prefix TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1,
            created_at INTEGER NOT NULL, last_seen INTEGER NOT NULL DEFAULT 0,
            version TEXT NOT NULL DEFAULT '', last_error TEXT NOT NULL DEFAULT '',
            FOREIGN KEY(panel_id) REFERENCES panels(id) ON DELETE CASCADE)""",
        """CREATE TABLE IF NOT EXISTS insight_asns(
            asn INTEGER PRIMARY KEY, name TEXT NOT NULL DEFAULT '', country TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '', updated_at INTEGER NOT NULL DEFAULT 0)""",
        """CREATE TABLE IF NOT EXISTS insight_paths(
            id INTEGER PRIMARY KEY AUTOINCREMENT, asn INTEGER NOT NULL, panel_id INTEGER NOT NULL,
            inbound_id INTEGER NOT NULL, first_seen INTEGER NOT NULL, last_seen INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'unknown', score REAL, sample_count INTEGER NOT NULL DEFAULT 0,
            UNIQUE(asn,panel_id,inbound_id),
            FOREIGN KEY(asn) REFERENCES insight_asns(asn) ON DELETE RESTRICT,
            FOREIGN KEY(panel_id) REFERENCES panels(id) ON DELETE CASCADE)""",
        """CREATE TABLE IF NOT EXISTS insight_metrics(
            id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id INTEGER NOT NULL, panel_id INTEGER NOT NULL,
            metric_type TEXT NOT NULL, payload_json TEXT NOT NULL, sampled_at INTEGER NOT NULL,
            received_at INTEGER NOT NULL, dedupe_key TEXT NOT NULL, UNIQUE(agent_id,dedupe_key),
            FOREIGN KEY(agent_id) REFERENCES insight_agents(id) ON DELETE CASCADE,
            FOREIGN KEY(panel_id) REFERENCES panels(id) ON DELETE CASCADE)""",
        """CREATE TABLE IF NOT EXISTS insight_probes(
            id INTEGER PRIMARY KEY AUTOINCREMENT, path_id INTEGER, source_agent_id INTEGER,
            result TEXT NOT NULL, latency_ms REAL, error_code TEXT NOT NULL DEFAULT '',
            sampled_at INTEGER NOT NULL, received_at INTEGER NOT NULL, details_json TEXT NOT NULL DEFAULT '{}',
            FOREIGN KEY(path_id) REFERENCES insight_paths(id) ON DELETE SET NULL,
            FOREIGN KEY(source_agent_id) REFERENCES insight_agents(id) ON DELETE SET NULL)""",
        """CREATE TABLE IF NOT EXISTS insight_alerts(
            id INTEGER PRIMARY KEY AUTOINCREMENT, path_id INTEGER, panel_id INTEGER,
            alert_type TEXT NOT NULL, severity TEXT NOT NULL DEFAULT 'info', title TEXT NOT NULL,
            details_json TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'open',
            created_at INTEGER NOT NULL, resolved_at INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(path_id) REFERENCES insight_paths(id) ON DELETE SET NULL,
            FOREIGN KEY(panel_id) REFERENCES panels(id) ON DELETE SET NULL)""",
        """CREATE TABLE IF NOT EXISTS insight_health_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT, path_id INTEGER NOT NULL, score REAL,
            status TEXT NOT NULL, sample_count INTEGER NOT NULL DEFAULT 0, sampled_at INTEGER NOT NULL,
            FOREIGN KEY(path_id) REFERENCES insight_paths(id) ON DELETE CASCADE)""",
        """CREATE TABLE IF NOT EXISTS insight_settings(
            key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '', updated_at INTEGER NOT NULL)""",
    ]
    for sql in statements: conn.execute(sql)
    indexes = [
        "CREATE INDEX IF NOT EXISTS ix_insight_agents_enabled_seen ON insight_agents(enabled,last_seen)",
        "CREATE INDEX IF NOT EXISTS ix_insight_paths_panel_inbound ON insight_paths(panel_id,inbound_id)",
        "CREATE INDEX IF NOT EXISTS ix_insight_paths_status ON insight_paths(status,last_seen)",
        "CREATE INDEX IF NOT EXISTS ix_insight_metrics_panel_sampled ON insight_metrics(panel_id,sampled_at)",
        "CREATE INDEX IF NOT EXISTS ix_insight_metrics_type_sampled ON insight_metrics(metric_type,sampled_at)",
        "CREATE INDEX IF NOT EXISTS ix_insight_probes_path_sampled ON insight_probes(path_id,sampled_at)",
        "CREATE INDEX IF NOT EXISTS ix_insight_alerts_status_created ON insight_alerts(status,created_at)",
        "CREATE INDEX IF NOT EXISTS ix_insight_health_path_sampled ON insight_health_history(path_id,sampled_at)",
    ]
    for sql in indexes: conn.execute(sql)


def _m18_unified_multi_panel_subscriptions(conn):
    """Create the complete unified multi-panel schema present in v18 backups.

    This is deliberately additive: existing rows/tables are never dropped or renamed.
    Legacy sa_* tables are retained for backup compatibility; they are not migrated
    into the newer admin tables because their semantics differ.
    """
    statements = [
        """CREATE TABLE IF NOT EXISTS managed_panels(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider_type TEXT NOT NULL CHECK(provider_type IN ('xui','pasarguard')),
            name TEXT NOT NULL, base_url TEXT NOT NULL, credentials_enc TEXT NOT NULL DEFAULT '',
            settings_json TEXT NOT NULL DEFAULT '{}', enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
            health_status TEXT NOT NULL DEFAULT 'unknown' CHECK(health_status IN ('unknown','healthy','degraded','offline','disabled','not_tested')),
            last_checked_at INTEGER NOT NULL DEFAULT 0, last_success_at INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '', legacy_panel_id INTEGER UNIQUE,
            created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
            FOREIGN KEY(legacy_panel_id) REFERENCES panels(id) ON DELETE CASCADE)""",
        """CREATE TABLE IF NOT EXISTS client_panel_links(
            id INTEGER PRIMARY KEY AUTOINCREMENT, client_email TEXT NOT NULL,
            managed_panel_id INTEGER NOT NULL, remote_user_id TEXT NOT NULL DEFAULT '',
            remote_username TEXT NOT NULL DEFAULT '',
            sync_status TEXT NOT NULL DEFAULT 'pending' CHECK(sync_status IN ('pending','synced','failed','disabled','deleting')),
            last_synced_at INTEGER NOT NULL DEFAULT 0, last_error TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
            UNIQUE(client_email,managed_panel_id),
            FOREIGN KEY(client_email) REFERENCES clients(email) ON DELETE CASCADE,
            FOREIGN KEY(managed_panel_id) REFERENCES managed_panels(id) ON DELETE CASCADE)""",
        """CREATE TABLE IF NOT EXISTS client_panel_resources(
            id INTEGER PRIMARY KEY AUTOINCREMENT, link_id INTEGER NOT NULL,
            resource_type TEXT NOT NULL CHECK(resource_type IN ('inbound','group')),
            remote_resource_id TEXT NOT NULL, resource_name TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL, UNIQUE(link_id,resource_type,remote_resource_id),
            FOREIGN KEY(link_id) REFERENCES client_panel_links(id) ON DELETE CASCADE)""",
        """CREATE TABLE IF NOT EXISTS multi_subscriptions(
            id INTEGER PRIMARY KEY AUTOINCREMENT, client_email TEXT NOT NULL UNIQUE,
            admin_id INTEGER NOT NULL DEFAULT 0, quota_bytes INTEGER NOT NULL CHECK(quota_bytes>=0),
            expiry_at INTEGER NOT NULL DEFAULT 0, token_hash TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL DEFAULT 'provisioning' CHECK(status IN ('provisioning','active','partial','failed','disabled','expired','exhausted')),
            created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, last_usage_sync_at INTEGER NOT NULL DEFAULT 0)""",
        """CREATE TABLE IF NOT EXISTS multi_subscription_panels(
            id INTEGER PRIMARY KEY AUTOINCREMENT, subscription_id INTEGER NOT NULL,
            managed_panel_id INTEGER NOT NULL, provider_type TEXT NOT NULL CHECK(provider_type IN ('xui','pasarguard')),
            resource_selection_json TEXT NOT NULL DEFAULT '[]', remote_user_id TEXT NOT NULL DEFAULT '',
            remote_username TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','creating','active','failed','disabled','deleting')),
            error_code TEXT NOT NULL DEFAULT '', error_message TEXT NOT NULL DEFAULT '',
            upload_bytes INTEGER NOT NULL DEFAULT 0 CHECK(upload_bytes>=0),
            download_bytes INTEGER NOT NULL DEFAULT 0 CHECK(download_bytes>=0), sampled_at INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, UNIQUE(subscription_id,managed_panel_id),
            FOREIGN KEY(subscription_id) REFERENCES multi_subscriptions(id) ON DELETE CASCADE,
            FOREIGN KEY(managed_panel_id) REFERENCES managed_panels(id) ON DELETE RESTRICT)""",
        """CREATE TABLE IF NOT EXISTS multi_subscription_usage_events(
            id INTEGER PRIMARY KEY AUTOINCREMENT, panel_link_id INTEGER NOT NULL, event_key TEXT NOT NULL,
            sampled_at INTEGER NOT NULL, upload_delta_bytes INTEGER NOT NULL DEFAULT 0 CHECK(upload_delta_bytes>=0),
            download_delta_bytes INTEGER NOT NULL DEFAULT 0 CHECK(download_delta_bytes>=0), created_at INTEGER NOT NULL,
            UNIQUE(panel_link_id,event_key),
            FOREIGN KEY(panel_link_id) REFERENCES multi_subscription_panels(id) ON DELETE CASCADE)""",
        """CREATE TABLE IF NOT EXISTS panel_health_checks(
            id INTEGER PRIMARY KEY AUTOINCREMENT, managed_panel_id INTEGER NOT NULL, checked_at INTEGER NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('healthy','degraded','offline','disabled','not_tested')),
            latency_ms REAL, api_version TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
            FOREIGN KEY(managed_panel_id) REFERENCES managed_panels(id) ON DELETE CASCADE)""",
        """CREATE TABLE IF NOT EXISTS panel_operation_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT, managed_panel_id INTEGER NOT NULL,
            client_email TEXT NOT NULL DEFAULT '', operation TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('started','success','failed','partial')),
            request_key TEXT NOT NULL DEFAULT '', error_code TEXT NOT NULL DEFAULT '',
            error_message TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, finished_at INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(managed_panel_id) REFERENCES managed_panels(id) ON DELETE CASCADE)""",
        """CREATE TABLE IF NOT EXISTS provider_usage_snapshots(
            id INTEGER PRIMARY KEY AUTOINCREMENT, link_id INTEGER NOT NULL, sampled_at INTEGER NOT NULL,
            upload_bytes INTEGER NOT NULL DEFAULT 0 CHECK(upload_bytes>=0),
            download_bytes INTEGER NOT NULL DEFAULT 0 CHECK(download_bytes>=0),
            total_bytes INTEGER NOT NULL DEFAULT 0 CHECK(total_bytes>=0), source_event_key TEXT NOT NULL DEFAULT '',
            is_authoritative INTEGER NOT NULL DEFAULT 1 CHECK(is_authoritative IN (0,1)),
            FOREIGN KEY(link_id) REFERENCES client_panel_links(id) ON DELETE CASCADE)""",
        # Legacy sa_* schema is included because it is present in historical backups.
        """CREATE TABLE IF NOT EXISTS sa_admins(id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE, pw_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
            coef REAL NOT NULL DEFAULT 1.0, credit_gb REAL NOT NULL DEFAULT 0,
            max_clients INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL)""",
        "CREATE TABLE IF NOT EXISTS sa_admin_inbounds(admin_id INTEGER NOT NULL,panel_id INTEGER NOT NULL,inbound_id INTEGER NOT NULL,PRIMARY KEY(admin_id,panel_id,inbound_id))",
        "CREATE TABLE IF NOT EXISTS sa_admin_panels(admin_id INTEGER NOT NULL,panel_id INTEGER NOT NULL,PRIMARY KEY(admin_id,panel_id))",
        """CREATE TABLE IF NOT EXISTS sa_audit(id INTEGER PRIMARY KEY AUTOINCREMENT,ts INTEGER NOT NULL,
            actor TEXT NOT NULL,action TEXT NOT NULL,target TEXT NOT NULL,detail TEXT NOT NULL DEFAULT '')""",
        "CREATE TABLE IF NOT EXISTS sa_clients(panel_id INTEGER NOT NULL,email TEXT NOT NULL,admin_id INTEGER NOT NULL,inbound_id INTEGER NOT NULL,coef REAL,assigned_at INTEGER NOT NULL,PRIMARY KEY(panel_id,email))",
        """CREATE TABLE IF NOT EXISTS sa_credit_log(id INTEGER PRIMARY KEY AUTOINCREMENT,ts INTEGER NOT NULL,
            admin_id INTEGER NOT NULL,delta_gb REAL NOT NULL,before_gb REAL NOT NULL,after_gb REAL NOT NULL,
            kind TEXT NOT NULL,note TEXT NOT NULL DEFAULT '',actor TEXT NOT NULL DEFAULT '')""",
        "CREATE TABLE IF NOT EXISTS sa_disabled(panel_id INTEGER NOT NULL,email TEXT NOT NULL,admin_id INTEGER NOT NULL,PRIMARY KEY(panel_id,email))",
        """CREATE TABLE IF NOT EXISTS sa_ledger(id INTEGER PRIMARY KEY AUTOINCREMENT,event_key TEXT NOT NULL UNIQUE,
            ts INTEGER NOT NULL,admin_id INTEGER NOT NULL,panel_id INTEGER NOT NULL,email TEXT NOT NULL,kind TEXT NOT NULL,
            delta_bytes INTEGER NOT NULL DEFAULT 0,coef REAL NOT NULL DEFAULT 1,billable_gb REAL NOT NULL DEFAULT 0,
            charged_gb REAL NOT NULL DEFAULT 0,unfunded_gb REAL NOT NULL DEFAULT 0)""",
        "CREATE TABLE IF NOT EXISTS sa_usage_state(panel_id INTEGER NOT NULL,email TEXT NOT NULL,last_up INTEGER NOT NULL,last_down INTEGER NOT NULL,snap_ts INTEGER NOT NULL,seq INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(panel_id,email))",
    ]
    for sql in statements: conn.execute(sql)
    indexes = [
        "CREATE INDEX IF NOT EXISTS ix_managed_panels_provider_enabled ON managed_panels(provider_type,enabled)",
        "CREATE INDEX IF NOT EXISTS ix_managed_panels_health ON managed_panels(health_status,last_checked_at)",
        "CREATE INDEX IF NOT EXISTS ix_client_panel_links_panel_status ON client_panel_links(managed_panel_id,sync_status)",
        "CREATE INDEX IF NOT EXISTS ix_client_panel_links_email ON client_panel_links(client_email)",
        "CREATE INDEX IF NOT EXISTS ix_client_panel_resources_link ON client_panel_resources(link_id)",
        "CREATE INDEX IF NOT EXISTS ix_multi_subscriptions_admin ON multi_subscriptions(admin_id,status)",
        "CREATE INDEX IF NOT EXISTS ix_multi_sub_panel_status ON multi_subscription_panels(managed_panel_id,status)",
        "CREATE INDEX IF NOT EXISTS ix_multi_usage_panel_ts ON multi_subscription_usage_events(panel_link_id,sampled_at)",
        "CREATE INDEX IF NOT EXISTS ix_panel_health_checks_panel_ts ON panel_health_checks(managed_panel_id,checked_at)",
        "CREATE INDEX IF NOT EXISTS ix_panel_operation_logs_panel_ts ON panel_operation_logs(managed_panel_id,created_at)",
        "CREATE INDEX IF NOT EXISTS ix_panel_operation_logs_client_ts ON panel_operation_logs(client_email,created_at)",
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_provider_usage_event ON provider_usage_snapshots(link_id,source_event_key) WHERE source_event_key<>''",
        "CREATE INDEX IF NOT EXISTS ix_provider_usage_link_ts ON provider_usage_snapshots(link_id,sampled_at)",
        "CREATE INDEX IF NOT EXISTS sa_ledger_owner ON sa_ledger(admin_id,panel_id,email)",
    ]
    for sql in indexes: conn.execute(sql)


def _m_stablevpn(conn):
    for sql in (
        "CREATE TABLE IF NOT EXISTS svpn_users(id INTEGER PRIMARY KEY AUTOINCREMENT,username TEXT UNIQUE,pw TEXT,active INTEGER NOT NULL DEFAULT 1,created INTEGER)",
        "CREATE TABLE IF NOT EXISTS svpn_sessions(access TEXT PRIMARY KEY,refresh TEXT UNIQUE,uid INTEGER,access_exp INTEGER,refresh_exp INTEGER)",
        "CREATE TABLE IF NOT EXISTS svpn_plans(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT,description TEXT,price INTEGER,gb REAL,days INTEGER,kind TEXT,panel_id INTEGER,inbound INTEGER,active INTEGER,sort INTEGER,deleted INTEGER)",
        "CREATE TABLE IF NOT EXISTS svpn_orders(id INTEGER PRIMARY KEY AUTOINCREMENT,uid INTEGER,kind TEXT,plan TEXT,amount INTEGER,receipt TEXT,idem TEXT,status TEXT,note TEXT DEFAULT '',client TEXT,target_gb REAL,target_exp INTEGER,created INTEGER,updated INTEGER,UNIQUE(uid,idem))",
        "CREATE TABLE IF NOT EXISTS svpn_subscriptions(uid INTEGER PRIMARY KEY,client TEXT,panel_id INTEGER,inbound INTEGER)",
        "CREATE TABLE IF NOT EXISTS svpn_settings(id INTEGER PRIMARY KEY,card_number TEXT,card_holder TEXT,bank TEXT)",
    ):
        conn.execute(sql)


def _m_stablevpn_security_and_indexes(conn):
    # Persistent rate limits work across Gunicorn workers/restarts.  These tables
    # are additive and never touch AMPanel's existing business tables.
    for sql in (
        "CREATE TABLE IF NOT EXISTS svpn_rate_limits(bucket TEXT NOT NULL,ip TEXT NOT NULL,window INTEGER NOT NULL,hits INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(bucket,ip,window))",
        "CREATE INDEX IF NOT EXISTS ix_svpn_sessions_uid ON svpn_sessions(uid)",
        "CREATE INDEX IF NOT EXISTS ix_svpn_orders_status_created ON svpn_orders(status,created)",
        "CREATE INDEX IF NOT EXISTS ix_svpn_orders_uid_created ON svpn_orders(uid,created)",
        "CREATE INDEX IF NOT EXISTS ix_svpn_subscriptions_panel_client ON svpn_subscriptions(panel_id,client)",
    ):
        conn.execute(sql)


def _m21_admin_session_epoch(conn):
    # Force existing admin browser sessions to reauthenticate once. The owner
    # remains independent, and fresh admins start at generation zero.
    if _table_exists(conn, "admins"):
        add_column(conn, "admins", "session_epoch", "INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE admins SET session_epoch=COALESCE(session_epoch,0)+1")


def _m22_stablevpn_multi_panel_plans(conn):
    add_column(conn, "svpn_plans", "routing_json", "TEXT NOT NULL DEFAULT '[]'")
    conn.execute("""CREATE TABLE IF NOT EXISTS svpn_subscription_routes(
        uid INTEGER NOT NULL, panel_id INTEGER NOT NULL, rtype TEXT NOT NULL,
        rid TEXT NOT NULL, PRIMARY KEY(uid,panel_id,rtype,rid))""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_svpn_subscription_routes_uid ON svpn_subscription_routes(uid)")


MIGRATIONS = [
    (1, "baseline_v7", _m1_baseline),
    (2, "audit_context_and_indexes", _m2_audit_context_and_indexes),
    (3, "admin_remote_groups", _m3_admin_remote_groups),
    (4, "client_admin_transfer_diagnostics", _m4_client_admin_transfer_diagnostics),
    (5, "inbound_multiplier_accounting_integrity", _m5_inbound_multiplier_accounting_integrity),
    (6, "retire_inbound_multipliers", _m6_retire_inbound_multipliers),
    (7, "persistent_monitoring_and_directional_traffic", _m7_persistent_monitoring_and_directional_traffic),
    (8, "restore_user_admin_coefficients", _m8_restore_user_admin_coefficients),
    (9, "admin_credit_mode", _m9_admin_credit_mode),
    (10, "admin_multiplier_and_billing_mode", _m10_admin_multiplier_and_billing_mode),
    (11, "sales_orders", _m11_sales_orders),
    (12, "sales_receivables", _m12_sales_receivables),
    (13, "stable_insight_foundation", _m13_stable_insight),
    (14, "operating_expenses", _m14_operating_expenses),
    (15, "scoped_api_keys", _m15_scoped_api_keys),
    (16, "sales_admin_scope", _m16_sales_admin_scope),
    (17, "multi_provider_panels", _m17_multi_provider_panels),
    (18, "unified_multi_panel_subscriptions", _m18_unified_multi_panel_subscriptions),
    (19, "stablevpn", _m_stablevpn),
    (20, "stablevpn_security_and_indexes", _m_stablevpn_security_and_indexes),
    (21, "admin_session_epoch", _m21_admin_session_epoch),
    (22, "stablevpn_multi_panel_plans", _m22_stablevpn_multi_panel_plans),
]


# Columns the multi-provider tables must have (name, ddl). Used only by heal_schema to
# top up tables that exist from another AMPanel line with a different column set.
_M17_COLUMNS = {
    "panels": (("ptype", "TEXT NOT NULL DEFAULT 'xui'"), ("enabled", "INTEGER NOT NULL DEFAULT 1"),
               ("extra", "TEXT NOT NULL DEFAULT '{}'"), ("last_ok_at", "INTEGER NOT NULL DEFAULT 0"),
               ("last_error", "TEXT NOT NULL DEFAULT ''")),
    "panel_resources": (("panel_id", "INTEGER NOT NULL DEFAULT 0"), ("rtype", "TEXT NOT NULL DEFAULT 'inbound'"),
                        ("rid", "TEXT NOT NULL DEFAULT ''"), ("name", "TEXT NOT NULL DEFAULT ''"),
                        ("protocol", "TEXT NOT NULL DEFAULT ''"), ("port", "INTEGER NOT NULL DEFAULT 0"),
                        ("enabled", "INTEGER NOT NULL DEFAULT 1"), ("updated_at", "INTEGER NOT NULL DEFAULT 0")),
    "client_panel_bindings": (("email", "TEXT NOT NULL DEFAULT ''"), ("panel_id", "INTEGER NOT NULL DEFAULT 0"),
                              ("remote_id", "TEXT NOT NULL DEFAULT ''"), ("remote_sub_token", "TEXT NOT NULL DEFAULT ''"),
                              ("status", "TEXT NOT NULL DEFAULT 'pending'"), ("error", "TEXT NOT NULL DEFAULT ''"),
                              ("synced_at", "INTEGER NOT NULL DEFAULT 0"), ("created_at", "INTEGER NOT NULL DEFAULT 0")),
    "client_resource_bindings": (("email", "TEXT NOT NULL DEFAULT ''"), ("panel_id", "INTEGER NOT NULL DEFAULT 0"),
                                 ("rtype", "TEXT NOT NULL DEFAULT 'inbound'"), ("rid", "TEXT NOT NULL DEFAULT ''")),
    "client_usage_snapshots": (("email", "TEXT NOT NULL DEFAULT ''"), ("panel_id", "INTEGER NOT NULL DEFAULT 0"),
                               ("used_bytes", "INTEGER NOT NULL DEFAULT 0"), ("total_bytes", "INTEGER NOT NULL DEFAULT 0"),
                               ("expire_ms", "INTEGER NOT NULL DEFAULT 0"), ("status", "TEXT NOT NULL DEFAULT ''"),
                               ("remote_id", "TEXT NOT NULL DEFAULT ''"), ("snap_ts", "INTEGER NOT NULL DEFAULT 0")),
    "client_usage_history": (("ts", "INTEGER NOT NULL DEFAULT 0"), ("email", "TEXT NOT NULL DEFAULT ''"),
                             ("panel_id", "INTEGER NOT NULL DEFAULT 0"), ("used_bytes", "INTEGER NOT NULL DEFAULT 0"),
                             ("total_bytes", "INTEGER NOT NULL DEFAULT 0"), ("aggregate", "INTEGER NOT NULL DEFAULT 0")),
}
# Replayed by heal_schema (all additive/idempotent). 5 and 6 are NOT replayed: they rewrite/drop legacy data.
_HEAL_REPLAY = (2, 3, 4, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18)


def _schema_gaps(conn):
    gaps = []
    for t, cols in _M17_COLUMNS.items():
        if not _table_exists(conn, t):
            if t != "panels":
                gaps.append(t)
            continue
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({t})")}
        gaps.extend(f"{t}.{c}" for c, _ in cols if c not in have)
    required_v13 = ("insight_agents", "insight_asns", "insight_paths", "insight_metrics",
                    "insight_probes", "insight_alerts", "insight_health_history", "insight_settings")
    required_v18 = ("managed_panels", "client_panel_links", "client_panel_resources", "multi_subscriptions",
                    "multi_subscription_panels", "multi_subscription_usage_events", "panel_health_checks",
                    "panel_operation_logs", "provider_usage_snapshots", "sa_admin_inbounds", "sa_admin_panels",
                    "sa_admins", "sa_audit", "sa_clients", "sa_credit_log", "sa_disabled", "sa_ledger", "sa_usage_state")
    gaps.extend(t for t in required_v13 + required_v18 if not _table_exists(conn, t))
    return gaps


def heal_schema(db_path):
    """Self-heal a database whose ``schema_migrations`` says "applied" while tables or
    columns are missing (restored/mixed databases from another AMPanel line).

    Strictly additive and it NEVER raises: every step is isolated, failures are only
    logged and startup continues.  Returns True when something was repaired."""
    try:
        conn = sqlite3.connect(db_path, timeout=30, isolation_level=None)
    except sqlite3.Error as e:
        log.error("schema self-heal skipped: %s", e)
        return False
    try:
        gaps = _schema_gaps(conn)
        if not gaps:
            return False
        try:
            if _has_user_data(conn):
                _premigrate_copy(db_path)
        except Exception as e:
            log.warning("schema self-heal: backup copy failed (%s); continuing", e)
        log.warning("schema self-heal: missing %s", gaps)

        def step(label, fn):
            try:
                conn.execute("BEGIN IMMEDIATE")
                fn(conn)
                conn.execute("COMMIT")
            except Exception as e:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                log.warning("schema self-heal: %s skipped: %s", label, e)

        by_version = {m[0]: m for m in MIGRATIONS}
        for v in _HEAL_REPLAY:
            step(f"migration {v}", by_version[v][2])
        def topup(c):
            for t, cols in _M17_COLUMNS.items():
                if _table_exists(c, t):
                    for name, ddl in cols:
                        add_column(c, t, name, ddl)
            if _table_exists(c, "panels"):
                c.execute("UPDATE panels SET ptype='xui' WHERE COALESCE(ptype,'')=''")
        step("column top-up", topup)                       # fix existing tables first (indexes need the columns)
        step("multi-provider tables", _m17_multi_provider_panels_schema)
        step("column top-up", topup)
        step("binding backfill", _m17_backfill)
        left = _schema_gaps(conn)
        if left:
            log.error("schema self-heal: still missing %s", left)
        return True
    except Exception as e:
        log.error("schema self-heal failed: %s", e)
        return False
    finally:
        conn.close()


class MigrationError(RuntimeError):
    pass


def current_version(conn):
    try:
        row = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
    except sqlite3.OperationalError:
        return 0
    return row[0] or 0


def _has_user_data(conn):
    for t in ("panels", "clients", "admins"):
        try:
            if conn.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone():
                return True
        except sqlite3.OperationalError:
            continue
    return False


def _premigrate_copy(db_path):
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    dst = f"{db_path}.premigrate-{stamp}.bak"
    n = 1
    while os.path.exists(dst):
        n += 1
        dst = f"{db_path}.premigrate-{stamp}-{n}.bak"
    src = sqlite3.connect(db_path)
    try:
        out = sqlite3.connect(dst)
        try:
            src.backup(out)
        finally:
            out.close()
    finally:
        src.close()
    try:
        os.chmod(dst, 0o600)  # the copy contains encrypted panel credentials and admin hashes
    except OSError:
        pass
    return dst


def run(db_path, migrations=None):
    """Apply pending migrations. Returns the list of versions applied."""
    migrations = MIGRATIONS if migrations is None else migrations
    versions = [m[0] for m in migrations]
    if versions != sorted(set(versions)):
        raise MigrationError("migration versions must be unique and ascending")

    conn = sqlite3.connect(db_path, timeout=30, isolation_level=None)  # manual transaction control
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations("
            "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at INTEGER NOT NULL)")
        done = current_version(conn)
        pending = [m for m in migrations if m[0] > done]
        if not pending:
            return []
        if _has_user_data(conn):
            bak = _premigrate_copy(db_path)
            log.info("pre-migration copy written: %s", bak)
        applied = []
        for version, name, fn in pending:
            try:
                conn.execute("BEGIN IMMEDIATE")
                fn(conn)
                conn.execute("INSERT INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                             (version, name, int(time.time())))
                conn.execute("COMMIT")
            except Exception as e:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise MigrationError(f"migration {version} ({name}) failed and was rolled back: {e}") from e
            applied.append(version)
            log.info("applied migration %s (%s)", version, name)
        return applied
    finally:
        conn.close()
