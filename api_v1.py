
"""Scoped, versioned API-key authentication and endpoints for AMPanel."""
import hashlib
import json
import secrets
import threading
import time
from flask import Blueprint, request, jsonify, session, g, current_app

def create_api_v1_bp(*, db, pwv, clients_list, clients_add, clients_edit, clients_del,
                     panel_row, inbounds, admin_allows, xui, audit, has_perm, effective_policy_for, GB, sales=None):
    bp = Blueprint("api_v1", __name__)
    _lock = threading.RLock()
    _last_cleanup = 0

    def _error(message, status):
        return jsonify(ok=False, error=message), status

    def _scope(name):
        perms = set(g.get("api_permissions") or [])
        return "full_access" in perms or name in perms

    def _require(name):
        if not _scope(name):
            return _error("API key does not have the required permission", 403)
        return None

    @bp.before_request
    def authenticate_api_key():
        nonlocal _last_cleanup
        # A rejected API request must be just as cookie-less as a successful one.
        # Mark it before *any* temporary session identity can be installed.
        g.is_bot = True
        raw = request.headers.get("Authorization", "")
        if not raw.lower().startswith("bearer "):
            return _error("Bearer API key required", 401)
        token = raw[7:].strip()
        if len(token) < 24 or len(token) > 256:
            return _error("Invalid API key", 401)
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = int(time.time())
        ip = request.remote_addr or ""
        with db() as c:
            c.execute("BEGIN IMMEDIATE")  # Serialize the per-minute counter update across workers.
            key = c.execute("""SELECT id,name,key_prefix,owner_admin_id,permissions,expires_at,is_active,rate_limit,created_by
                               FROM api_keys WHERE key_hash=?""", (digest,)).fetchone()
            if not key or not key["is_active"]:
                return _error("Invalid or revoked API key", 401)
            if key["expires_at"] and int(key["expires_at"]) <= now:
                return _error("API key has expired", 401)
            owner_admin_id = int(key["owner_admin_id"] or 0)
            if owner_admin_id:
                admin = c.execute("SELECT id,username,pw,active,account_type,permissions FROM admins WHERE id=?",
                                  (owner_admin_id,)).fetchone()
                if not admin or not admin["active"]:
                    return _error("API key owner is unavailable", 401)
                session.clear()
                session["u"] = {"role": "admin", "id": admin["id"], "name": admin["username"],
                                "v": pwv(admin["pw"]), "account_type": admin["account_type"]}
                g.perms, g.limits = effective_policy_for(admin["account_type"], admin["permissions"])
                if str(key["created_by"] or "").startswith("self:") and not g.perms.get("manage_own_api_keys"):
                    return _error("API access has been disabled for this account by the owner", 403)
            else:
                session.clear()
                session["u"] = {"role": "owner", "name": "api:" + key["name"]}
                g.perms, g.limits = None, {}
            g.is_bot = True  # Never issue a browser session cookie to API clients.
            try:
                permissions = json.loads(key["permissions"] or "[]")
                if not isinstance(permissions, list):
                    permissions = []
            except Exception:
                permissions = []
            limit = max(1, min(int(key["rate_limit"] or 120), 10000))
            if str(key["created_by"] or "").startswith("self:") and (g.limits or {}).get("api_rate_limit_cap"):
                limit = min(limit, int(g.limits["api_rate_limit_cap"]))
            g.api_key_id = key["id"]
            g.api_key_name = key["name"]
            g.api_key_ip = ip[:64]
            g.api_permissions = permissions
            g.api_started = time.time()
            g.api_rate_limit = limit
            window = now - (now % 60)
            c.execute("""INSERT INTO api_rate_windows(key_id,window_start,request_count)
                         VALUES(?,?,1)
                         ON CONFLICT(key_id,window_start) DO UPDATE SET request_count=request_count+1""",
                      (key["id"], window))
            count = c.execute("SELECT request_count FROM api_rate_windows WHERE key_id=? AND window_start=?",
                              (key["id"], window)).fetchone()[0]
            if count > limit:
                c.execute("UPDATE api_rate_windows SET request_count=request_count-1 WHERE key_id=? AND window_start=?",
                          (key["id"], window))
                return _error("Rate limit exceeded", 429)
            c.execute("UPDATE api_keys SET last_used_at=?,last_used_ip=? WHERE id=?",
                      (now, ip[:64], key["id"]))
            if now - _last_cleanup > 3600:
                c.execute("DELETE FROM api_rate_windows WHERE window_start<?", (window - 3600,))
                _last_cleanup = now

    @bp.after_request
    def log_api_request(response):
        if response.status_code >= 400 and response.is_json:
            try:
                payload = response.get_json(silent=True)
                if isinstance(payload, dict) and "error" in payload and "ok" not in payload:
                    payload["ok"] = False
                    response.set_data(json.dumps(payload, ensure_ascii=False))
                    response.headers["Content-Type"] = "application/json; charset=utf-8"
            except Exception:
                pass
        key_id = g.get("api_key_id")
        if key_id:
            try:
                elapsed = int((time.time() - g.get("api_started", time.time())) * 1000)
                with db() as c:
                    c.execute("""INSERT INTO api_request_logs
                        (api_key_id,created_at,method,path,status_code,ip,request_id,duration_ms)
                        VALUES(?,?,?,?,?,?,?,?)""",
                        (key_id, int(time.time()), request.method, request.path[:240],
                         int(response.status_code), g.get("api_key_ip", "")[:64],
                         g.get("rid", "")[:64], max(0, elapsed)))
            except Exception:
                # Logging must never turn a successful business operation into a 500.
                pass
        return response

    def _client_rows():
        response = current_app.make_response(clients_list())
        if response.status_code >= 400:
            return None, response
        rows = response.get_json(silent=True)
        if isinstance(rows, dict):
            rows = rows.get("clients")
        if not isinstance(rows, list):
            return None, _error("Client list unavailable", 502)
        return rows, None

    @bp.get("/system/info")
    def system_info():
        denied = _require("system_read")
        if denied: return denied
        u = session["u"]
        with db() as c:
            version = c.execute("SELECT COALESCE(MAX(version),0) FROM schema_migrations").fetchone()[0]
            if u["role"] == "owner":
                panels = c.execute("SELECT COUNT(*) FROM panels").fetchone()[0]
                clients = c.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
                admins = c.execute("SELECT COUNT(*) FROM admins WHERE active=1").fetchone()[0]
            else:
                panels = c.execute("SELECT COUNT(DISTINCT panel_id) FROM clients WHERE admin_id=?", (u["id"],)).fetchone()[0]
                clients = c.execute("SELECT COUNT(*) FROM clients WHERE admin_id=?", (u["id"],)).fetchone()[0]
                admins = 1
        return jsonify(ok=True, name="AMPanel", api_version="v1", schema_version=version,
                       panels=panels, clients=clients, active_admins=admins)

    @bp.get("/system/stats")
    def system_stats():
        denied = _require("statistics")
        if denied: return denied
        u = session["u"]
        if u["role"] != "owner" and not has_perm("view_reports"):
            return _error("The selected admin role cannot view statistics", 403)
        with db() as c:
            if u["role"] == "owner":
                total = c.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
                active = c.execute("SELECT COUNT(*) FROM clients WHERE enabled=1").fetchone()[0] if "enabled" in [r[1] for r in c.execute("PRAGMA table_info(clients)")] else total
                admins = c.execute("SELECT COUNT(*) FROM admins WHERE active=1").fetchone()[0]
                volume = c.execute("SELECT COALESCE(SUM(volume),0) FROM clients").fetchone()[0]
            else:
                total = c.execute("SELECT COUNT(*) FROM clients WHERE admin_id=?", (u["id"],)).fetchone()[0]
                active = total
                admins = 1
                volume = c.execute("SELECT COALESCE(SUM(volume),0) FROM clients WHERE admin_id=?", (u["id"],)).fetchone()[0]
        return jsonify(ok=True, clients_total=total, clients_active=active, admins=admins, allocated_gb=round(float(volume or 0), 3))

    @bp.get("/clients")
    def clients_get():
        denied = _require("clients_read")
        if denied: return denied
        rows, denied = _client_rows()
        if denied is not None: return denied
        return jsonify(ok=True, data=rows)

    @bp.get("/clients/<client_id>")
    def client_get(client_id):
        denied = _require("clients_read")
        if denied: return denied
        rows, denied = _client_rows()
        if denied is not None: return denied
        found = next((r for r in (rows or []) if str(r.get("email") or r.get("id")) == client_id), None)
        if not found:
            return _error("Client not found", 404)
        return jsonify(ok=True, data=found)

    @bp.post("/clients")
    def client_create():
        denied = _require("client_management")
        if denied: return denied
        response = clients_add()
        return response

    @bp.put("/clients/<client_id>")
    def client_update(client_id):
        denied = _require("client_management")
        if denied: return denied
        return clients_edit(client_id)

    @bp.delete("/clients/<client_id>")
    def client_delete(client_id):
        denied = _require("client_management")
        if denied: return denied
        return clients_del(client_id)

    @bp.post("/clients/<client_id>/enable")
    def client_enable(client_id):
        denied = _require("client_management")
        if denied: return denied
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or body.get("enable") is not True:
            return _error("JSON body must contain enable: true", 400)
        return clients_edit(client_id)

    @bp.post("/clients/<client_id>/disable")
    def client_disable(client_id):
        denied = _require("client_management")
        if denied: return denied
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or body.get("enable") is not False:
            return _error("JSON body must contain enable: false", 400)
        return clients_edit(client_id)

    @bp.get("/clients/<client_id>/traffic")
    def client_traffic(client_id):
        denied = _require("traffic_management")
        if denied: return denied
        u = session["u"]
        if u["role"] != "owner" and not has_perm("view_clients"):
            return _error("The selected admin role cannot view client traffic", 403)
        with db() as c:
            if u["role"] == "owner":
                row = c.execute("SELECT email,admin_id,panel_id,inbound,volume,expiry,coef FROM clients WHERE email=?", (client_id,)).fetchone()
            else:
                row = c.execute("SELECT email,admin_id,panel_id,inbound,volume,expiry,coef FROM clients WHERE email=? AND admin_id=?", (client_id,u["id"])).fetchone()
        if not row:
            return _error("Client not found", 404)
        if u["role"] != "owner" and not admin_allows(u["id"], row["panel_id"], row["inbound"]):
            return _error("Forbidden", 403)
        rows, denied = _client_rows()
        if denied is not None: return denied
        live = next((x for x in (rows or []) if str(x.get("email")) == client_id), {})
        detail = dict(row)
        if u["role"] != "owner":
            detail["coef"] = live.get("coef", 1.0)
        return jsonify(ok=True, client=detail, traffic={
            "allocated_gb":row["volume"], "used_gb":live.get("used",0),
            "real_used_gb":live.get("real",0), "expiry_ms":row["expiry"],
            "enabled":live.get("enable",True)})

    @bp.post("/clients/<client_id>/reset-traffic")
    def client_reset_traffic(client_id):
        denied = _require("traffic_management")
        if denied: return denied
        u = session["u"]
        if u["role"] != "owner" and not has_perm("edit_clients"):
            return _error("The selected admin role cannot modify clients", 403)
        with db() as c:
            q = "SELECT * FROM clients WHERE email=?"
            args = [client_id]
            if u["role"] != "owner":
                q += " AND admin_id=?"; args.append(u["id"])
            row = c.execute(q, args).fetchone()
        if not row:
            return _error("Client not found", 404)
        if u["role"] != "owner" and not admin_allows(u["id"], row["panel_id"], row["inbound"]):
            return _error("Forbidden", 403)
        # Reuse the web panel handler so permissions, provider selection, multipanel
        # resets and stale-snapshot accounting protections cannot diverge.
        view = current_app.view_functions.get("client_traffic_reset")
        if view is None:
            return _error("Traffic reset unavailable", 501)
        return view(client_id)

    @bp.get("/clients/<client_id>/configs")
    def client_configs(client_id):
        denied = _require("clients_read")
        if denied: return denied
        # The existing subscription/config endpoint remains the source of truth.
        from flask import current_app
        view = current_app.view_functions.get("client_configs")
        if not view:
            return _error("Config endpoint unavailable", 501)
        return view(client_id)

    @bp.get("/inbounds")
    def inbounds_get():
        denied = _require("inbound_read")
        if denied: return denied
        u = session["u"]
        with db() as c:
            panels = [dict(r) for r in c.execute("SELECT id,name FROM panels ORDER BY id")]
        out = []
        for p in panels:
            panel = panel_row(p["id"])
            if not panel:
                continue
            try:
                for ib in inbounds(panel):
                    if ib.get("id") is None:
                        continue
                    if u["role"] != "owner" and not admin_allows(u["id"], p["id"], ib["id"]):
                        continue
                    out.append({"id":ib["id"],"panel_id":p["id"],"panel":p["name"],
                                "remark":ib.get("remark",""),"protocol":ib.get("protocol",""),"port":ib.get("port")})
            except Exception:
                continue
        return jsonify(ok=True, data=out)

    @bp.get("/inbounds/<int:inbound_id>")
    def inbound_get(inbound_id):
        denied = _require("inbound_read")
        if denied: return denied
        panel_id = request.args.get("panel_id", type=int)
        if not panel_id:
            return _error("panel_id query parameter is required", 400)
        u = session["u"]
        if u["role"] != "owner" and not admin_allows(u["id"], panel_id, inbound_id):
            return _error("Forbidden", 403)
        panel = panel_row(panel_id)
        if not panel:
            return _error("Inbound not found", 404)
        for ib in inbounds(panel):
            if int(ib.get("id") or 0) == inbound_id:
                return jsonify(ok=True, data={"id":inbound_id,"panel_id":panel_id,"remark":ib.get("remark",""),
                                              "protocol":ib.get("protocol",""),"port":ib.get("port")})
        return _error("Inbound not found", 404)

    @bp.get("/admins")
    def admins_get():
        denied = _require("admin_read")
        if denied: return denied
        u = session["u"]
        with db() as c:
            if u["role"] == "owner":
                rows = c.execute("SELECT id,username,active,account_type,created_at,last_login FROM admins ORDER BY id").fetchall()
            else:
                rows = c.execute("SELECT id,username,active,account_type,created_at,last_login FROM admins WHERE id=?", (u["id"],)).fetchall()
        return jsonify(ok=True, data=[dict(r) for r in rows])

    @bp.get("/admins/<int:admin_id>")
    def admin_get(admin_id):
        denied = _require("admin_read")
        if denied: return denied
        u = session["u"]
        if u["role"] != "owner" and admin_id != u["id"]:
            return _error("Forbidden", 403)
        with db() as c:
            row = c.execute("SELECT id,username,active,account_type,created_at,last_login FROM admins WHERE id=?", (admin_id,)).fetchone()
        return (jsonify(ok=True,data=dict(row)) if row else _error("Admin not found",404))

    @bp.get("/logs")
    def logs_get():
        denied = _require("logs_read")
        if denied: return denied
        u = session["u"]
        if u["role"] != "owner" and not has_perm("view_audit_own"):
            return _error("The selected admin role cannot view activity logs", 403)
        with db() as c:
            if u["role"] == "owner":
                rows = c.execute("SELECT ts,actor,action,target,ip,outcome,request_id,detail FROM audit ORDER BY id DESC LIMIT 200").fetchall()
            else:
                rows = c.execute("SELECT ts,actor,action,target,'' ip,outcome,request_id,detail FROM audit WHERE actor=? ORDER BY id DESC LIMIT 200", (u["name"],)).fetchall()
        return jsonify(ok=True,data=[dict(r) for r in rows])

    @bp.get("/transactions")
    def transactions_get():
        denied = _require("transactions_read")
        if denied: return denied
        u = session["u"]
        if u["role"] != "owner" and not has_perm("view_payments"):
            return _error("The selected admin role cannot view transactions", 403)
        with db() as c:
            if u["role"] == "owner":
                rows = c.execute("SELECT id,ts,customer,volume_gb,months,price_toman,profit_toman,method,note,created_by,voided FROM sales_orders ORDER BY id DESC LIMIT 200").fetchall()
            else:
                rows = c.execute("SELECT id,ts,customer,volume_gb,months,price_toman,profit_toman,method,note,created_by,voided FROM sales_orders WHERE created_by=? ORDER BY id DESC LIMIT 200", (u["name"],)).fetchall()
        return jsonify(ok=True,data=[dict(r) for r in rows])

    # ---- sales ledger (scoped to the key's account: an admin key only ever sees that admin's own sales) ----
    def _sales_call(name, scope_name, *args, created=False):
        denied = _require(scope_name)
        if denied: return denied
        if not sales or name not in sales:
            return _error("Sales API is not available", 404)
        result = sales[name](*args)
        if created and not isinstance(result, tuple):
            result.status_code = 201
        return result

    @bp.get("/sales")
    def sales_list():
        return _sales_call("orders", "sales_read")

    @bp.post("/sales")
    def sales_create():
        return _sales_call("orders", "sales_write", created=True)

    @bp.get("/sales/receivables")
    def sales_receivables_list():
        return _sales_call("receivables", "sales_read")

    @bp.put("/sales/<int:order_id>")
    def sales_update(order_id):
        return _sales_call("edit", "sales_write", order_id)

    @bp.post("/sales/<int:order_id>/void")
    def sales_void(order_id):
        return _sales_call("void", "sales_write", order_id)

    @bp.get("/sales/<int:order_id>/payments")
    def sales_payments_list(order_id):
        return _sales_call("payments", "sales_read", order_id)

    @bp.post("/sales/<int:order_id>/payments")
    def sales_payment_add(order_id):
        return _sales_call("payments", "sales_write", order_id, created=True)

    return bp
