"""Stable Insight module for AMPanel.

The first release provides a real, read-only view of configured panels and
inbounds, plus secure Agent registration/heartbeat/metrics ingestion.
Probe analysis and subscription ranking are intentionally future phases.
"""

import hashlib
import json
import secrets
import time
from functools import wraps

from flask import Blueprint, g, jsonify, request, session


MAX_METRICS_PER_REQUEST = 100
MAX_METRIC_BYTES = 64 * 1024
_FORBIDDEN_KEYS = {"ip", "client_ip", "remote_ip", "source_ip", "email", "uuid", "password", "token"}


def _json_object(value):
    return value if isinstance(value, dict) else {}


def _has_forbidden_key(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).lower() in _FORBIDDEN_KEYS or _has_forbidden_key(child):
                return True
    elif isinstance(value, list):
        return any(_has_forbidden_key(item) for item in value)
    return False


def _token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_insight_bp(auth, db, list_visible_panels, load_panel_inbounds, can_manage_panel, log):
    bp = Blueprint("insight", __name__)

    def agent_required(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            header = request.headers.get("Authorization", "")
            scheme, _, token = header.partition(" ")
            if scheme.lower() != "bearer" or not token or len(token) > 256:
                return jsonify(error="اعتبارنامه Agent معتبر نیست"), 401
            with db() as conn:
                row = conn.execute(
                    "SELECT id,panel_id,enabled FROM insight_agents WHERE token_hash=?",
                    (_token_hash(token),),
                ).fetchone()
            if not row or not row["enabled"]:
                return jsonify(error="Agent غیرفعال یا ناشناخته است"), 401
            g.insight_agent = dict(row)
            return fn(*args, **kwargs)
        return wrapped

    @bp.get("/api/insight/overview")
    @auth()
    def insight_overview():
        panels = list_visible_panels()
        panel_ids = [int(p["id"]) for p in panels]
        with db() as conn:
            agent_count = conn.execute(
                "SELECT COUNT(*) FROM insight_agents WHERE panel_id IN (%s)" % (",".join("?" for _ in panel_ids) or "NULL"),
                panel_ids,
            ).fetchone()[0]
            online_count = conn.execute(
                "SELECT COUNT(*) FROM insight_agents WHERE enabled=1 AND last_seen>=? AND panel_id IN (%s)" % (",".join("?" for _ in panel_ids) or "NULL"),
                [int(time.time()) - 120, *panel_ids],
            ).fetchone()[0]
            path_count = conn.execute(
                "SELECT COUNT(*) FROM insight_paths WHERE panel_id IN (%s)" % (",".join("?" for _ in panel_ids) or "NULL"), panel_ids
            ).fetchone()[0]
            alert_count = conn.execute(
                "SELECT COUNT(*) FROM insight_alerts WHERE status='open' AND (panel_id IS NULL OR panel_id IN (%s))" % (",".join("?" for _ in panel_ids) or "NULL"), panel_ids
            ).fetchone()[0] if panel_ids else 0
        return jsonify(ok=True, nodes=len(panels), inbounds=None, agents=agent_count,
                       agents_online=online_count, paths=path_count, open_alerts=alert_count,
                       data_status="not_collected" if path_count == 0 else "collecting")

    @bp.get("/api/insight/nodes")
    @auth()
    def insight_nodes():
        panels = list_visible_panels()
        ids = [int(p["id"]) for p in panels]
        agents = {}
        if ids:
            with db() as conn:
                rows = conn.execute(
                    "SELECT id,panel_id,name,enabled,created_at,last_seen,version,last_error "
                    "FROM insight_agents WHERE panel_id IN (%s)" % ",".join("?" for _ in ids), ids
                ).fetchall()
            agents = {int(r["panel_id"]): dict(r) for r in rows}
        now = int(time.time())
        out = []
        for panel in panels:
            pid = int(panel["id"])
            agent = agents.get(pid)
            last_seen = int(agent["last_seen"] or 0) if agent else 0
            out.append({
                "id": pid, "name": str(panel.get("name") or f"Panel {pid}"),
                "agent_registered": bool(agent), "agent_enabled": bool(agent and agent["enabled"]),
                "agent_status": ("disabled" if agent and not agent["enabled"] else
                                 "online" if agent and last_seen >= now - 120 else
                                 "offline" if agent else "not_registered"),
                "agent_id": agent["id"] if agent else None,
                "last_seen": last_seen or None, "version": agent["version"] if agent else "",
                "last_error": agent["last_error"] if agent else "",
            })
        return jsonify(out)

    @bp.get("/api/insight/nodes/<int:panel_id>/inbounds")
    @auth()
    def insight_node_inbounds(panel_id):
        panels = {int(p["id"]): p for p in list_visible_panels()}
        if panel_id not in panels:
            return jsonify(error="نود در دسترس نیست"), 404
        try:
            rows = load_panel_inbounds(panel_id)
        except Exception as exc:
            log.warning("Insight inbound read failed for panel %s: %s", panel_id, type(exc).__name__)
            return jsonify(error="دریافت اینباندها از پنل اصلی ناموفق بود", inbounds=[]), 503
        return jsonify([{"id": int(x["id"]), "remark": str(x.get("remark") or ""),
                         "protocol": str(x.get("protocol") or ""), "port": int(x.get("port") or 0)} for x in rows])

    @bp.get("/api/insight/paths")
    @auth()
    def insight_paths():
        panels = [int(p["id"]) for p in list_visible_panels()]
        if not panels:
            return jsonify([])
        with db() as conn:
            rows = conn.execute(
                "SELECT p.id,p.asn,p.panel_id,p.inbound_id,p.first_seen,p.last_seen,p.status,p.score,p.sample_count,"
                "COALESCE(a.name,'') as asn_name,COALESCE(a.country,'') as country "
                "FROM insight_paths p LEFT JOIN insight_asns a ON a.asn=p.asn "
                "WHERE p.panel_id IN (%s) ORDER BY p.last_seen DESC LIMIT 500" % ",".join("?" for _ in panels), panels
            ).fetchall()
        return jsonify([dict(r) for r in rows])

    @bp.get("/api/insight/alerts")
    @auth()
    def insight_alerts():
        panels = [int(p["id"]) for p in list_visible_panels()]
        if not panels:
            return jsonify([])
        with db() as conn:
            rows = conn.execute(
                "SELECT id,path_id,panel_id,alert_type,severity,title,details_json,status,created_at,resolved_at "
                "FROM insight_alerts WHERE panel_id IS NULL OR panel_id IN (%s) "
                "ORDER BY created_at DESC LIMIT 200" % ",".join("?" for _ in panels), panels
            ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["details"] = json.loads(item.pop("details_json") or "{}")
            except (TypeError, ValueError):
                item["details"] = {}
                item.pop("details_json", None)
            out.append(item)
        return jsonify(out)

    @bp.get("/api/insight/settings")
    @auth()
    def insight_settings_get():
        with db() as conn:
            rows = conn.execute("SELECT key,value,updated_at FROM insight_settings ORDER BY key").fetchall()
        return jsonify({r["key"]: {"value": r["value"], "updated_at": r["updated_at"]} for r in rows})

    @bp.put("/api/insight/settings")
    @auth()
    def insight_settings_put():
        payload = _json_object(request.get_json(silent=True))
        if len(payload) > 30:
            return jsonify(error="تعداد تنظیمات بیش از حد مجاز است"), 400
        allowed_keys = {"probe_interval_seconds", "heartbeat_timeout_seconds",
                        "metrics_retention_days", "alert_minimum_samples"}
        normalized = []
        for key, value in payload.items():
            key = str(key)[:80]
            if key not in allowed_keys:
                return jsonify(error="کلید تنظیمات ناشناخته است"), 400
            serialized = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            if len(serialized.encode("utf-8")) > 2000:
                return jsonify(error="مقدار تنظیمات بیش از حد بزرگ است"), 400
            normalized.append((key, serialized))
        now = int(time.time())
        with db() as conn:
            for key, serialized in normalized:
                conn.execute("INSERT INTO insight_settings(key,value,updated_at) VALUES(?,?,?) "
                             "ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
                             (key, serialized, now))
        return jsonify(ok=True)

    @bp.post("/api/insight/agents/register")
    @auth()
    def insight_agent_register():
        payload = _json_object(request.get_json(silent=True))
        try:
            panel_id = int(payload.get("panel_id"))
        except (TypeError, ValueError):
            return jsonify(error="شناسه نود نامعتبر است"), 400
        if not can_manage_panel(panel_id):
            return jsonify(error="دسترسی مدیریت این نود را ندارید"), 403
        name = str(payload.get("name") or "").strip()[:80]
        token = "si_" + secrets.token_urlsafe(36)
        now = int(time.time())
        with db() as conn:
            panel = conn.execute("SELECT id FROM panels WHERE id=?", (panel_id,)).fetchone()
            if not panel:
                return jsonify(error="نود در AMPanel پیدا نشد"), 404
            existing = conn.execute("SELECT id,enabled FROM insight_agents WHERE panel_id=?", (panel_id,)).fetchone()
            if existing and existing["enabled"]:
                return jsonify(error="برای این نود Agent فعال ثبت شده است"), 409
            if existing:
                agent_id = int(existing["id"])
                conn.execute(
                    "UPDATE insight_agents SET name=?,token_hash=?,token_prefix=?,enabled=1,created_at=?,last_seen=0,version='',last_error='' WHERE id=?",
                    (name or f"Node Agent {panel_id}", _token_hash(token), token[:10], now, agent_id),
                )
            else:
                cur = conn.execute(
                    "INSERT INTO insight_agents(panel_id,name,token_hash,token_prefix,enabled,created_at) VALUES(?,?,?,?,1,?)",
                    (panel_id, name or f"Node Agent {panel_id}", _token_hash(token), token[:10], now),
                )
                agent_id = cur.lastrowid
        return jsonify(ok=True, agent_id=agent_id, panel_id=panel_id, token=token,
                       reactivated=bool(existing),
                       warning="این توکن فقط همین یک‌بار نمایش داده می‌شود و باید محرمانه نگهداری شود."), 201

    @bp.post("/api/insight/agents/<int:agent_id>/disable")
    @auth()
    def insight_agent_disable(agent_id):
        with db() as conn:
            row = conn.execute("SELECT panel_id FROM insight_agents WHERE id=?", (agent_id,)).fetchone()
            if not row:
                return jsonify(error="Agent پیدا نشد"), 404
            if not can_manage_panel(int(row["panel_id"])):
                return jsonify(error="دسترسی مدیریت این نود را ندارید"), 403
            conn.execute("UPDATE insight_agents SET enabled=0 WHERE id=?", (agent_id,))
        return jsonify(ok=True)

    @bp.post("/api/insight/agents/heartbeat")
    @agent_required
    def insight_agent_heartbeat():
        payload = _json_object(request.get_json(silent=True))
        version = str(payload.get("version") or "")[:40]
        now = int(time.time())
        with db() as conn:
            conn.execute("UPDATE insight_agents SET last_seen=?,version=?,last_error='' WHERE id=? AND enabled=1",
                         (now, version, g.insight_agent["id"]))
        return jsonify(ok=True, server_time=now, next_heartbeat_seconds=60)

    @bp.post("/api/insight/agents/metrics")
    @agent_required
    def insight_agent_metrics():
        if request.content_length and request.content_length > MAX_METRIC_BYTES:
            return jsonify(error="حجم درخواست بیش از حد مجاز است"), 413
        payload = _json_object(request.get_json(silent=True))
        metrics = payload.get("metrics")
        if not isinstance(metrics, list) or not metrics or len(metrics) > MAX_METRICS_PER_REQUEST:
            return jsonify(error=f"metrics باید آرایه‌ای با ۱ تا {MAX_METRICS_PER_REQUEST} عضو باشد"), 400
        now = int(time.time())
        normalized = []
        for item in metrics:
            if not isinstance(item, dict) or _has_forbidden_key(item):
                return jsonify(error="ساختار Metrics نامعتبر است یا شامل داده حساس است"), 400
            metric_type = str(item.get("type") or "").strip()[:50]
            if not metric_type:
                return jsonify(error="نوع Metric الزامی است"), 400
            try:
                sampled_at = int(item.get("sampled_at") or now)
            except (TypeError, ValueError):
                return jsonify(error="زمان نمونه‌برداری نامعتبر است"), 400
            if sampled_at < now - 7 * 86400 or sampled_at > now + 300:
                return jsonify(error="زمان نمونه‌برداری خارج از محدوده مجاز است"), 400
            safe_payload = {k: v for k, v in item.items() if k not in ("type", "sampled_at", "dedupe_key")}
            serialized = json.dumps(safe_payload, ensure_ascii=False, separators=(",", ":"))
            if len(serialized.encode("utf-8")) > 4000:
                return jsonify(error="هر Metric حداکثر می‌تواند ۴۰۰۰ بایت داده داشته باشد"), 400
            dedupe = str(item.get("dedupe_key") or hashlib.sha256((metric_type + str(sampled_at) + serialized).encode()).hexdigest())[:128]
            normalized.append((metric_type, serialized, sampled_at, dedupe))
        inserted = 0
        with db() as conn:
            for metric_type, serialized, sampled_at, dedupe in normalized:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO insight_metrics(agent_id,panel_id,metric_type,payload_json,sampled_at,received_at,dedupe_key) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (g.insight_agent["id"], g.insight_agent["panel_id"], metric_type, serialized, sampled_at, now, dedupe),
                )
                inserted += max(0, cur.rowcount)
            conn.execute("UPDATE insight_agents SET last_seen=?,last_error='' WHERE id=?",
                         (now, g.insight_agent["id"]))
        return jsonify(ok=True, received=len(metrics), inserted=inserted, duplicates=len(metrics) - inserted)

    return bp

