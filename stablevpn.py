"""StableVPN sales inside AMPanel. App API: /api/stablevpn/v1, owner: /stablevpn."""
import base64, hashlib, json, math, os, secrets, time, sqlite3
from datetime import datetime, timezone
from flask import Blueprint, g, jsonify, request, send_file, send_from_directory
from werkzeug.security import check_password_hash, generate_password_hash

API, ADM = "/api/stablevpn/v1", "/api/stablevpn/admin"
GB, DAY = 1024 ** 3, 86400000
MAGIC = {b"\xff\xd8\xff": ".jpg", b"\x89PNG\r\n\x1a\n": ".png"}


class Fail(Exception):
    def __init__(self, msg, code=400):
        self.msg, self.code = msg, code


def create_blueprint(xp):
    bp = Blueprint("stablevpn", __name__)
    db, auth = xp.db, xp.auth
    rdir = os.path.join(os.path.dirname(os.path.abspath(xp.DB)), "svpn_receipts")
    os.makedirs(rdir, mode=0o700, exist_ok=True)
    h = lambda t: hashlib.sha256(t.encode()).hexdigest()

    def one(q, *a):
        with db() as c:
            r = c.execute(q, a).fetchone()
        return dict(r) if r else None

    def many(q, *a):
        with db() as c:
            return [dict(r) for r in c.execute(q, a).fetchall()]

    def run(q, *a):
        with db() as c:
            cur = c.execute(q, a)
            return cur.lastrowid, cur.rowcount

    def body():
        d = request.get_json(silent=True)
        return d if isinstance(d, dict) else {}

    def limit(bucket, most):
        # Shared SQLite counter: effective across workers and process restarts.
        now = int(time.time())
        window = now // 60
        ip = (request.remote_addr or "unknown")[:64]
        with db() as c:
            c.execute("INSERT INTO svpn_rate_limits(bucket,ip,window,hits) VALUES(?,?,?,1) "
                      "ON CONFLICT(bucket,ip,window) DO UPDATE SET hits=hits+1",
                      (str(bucket)[:40], ip, window))
            row = c.execute("SELECT hits FROM svpn_rate_limits WHERE bucket=? AND ip=? AND window=?",
                            (str(bucket)[:40], ip, window)).fetchone()
            if now % 300 == 0:
                c.execute("DELETE FROM svpn_rate_limits WHERE window<?", (window - 5,))
        if row and int(row["hits"]) > int(most):
            raise Fail("تعداد درخواست زیاد است", 429)

    @bp.errorhandler(Fail)
    def failed(e):
        return jsonify(error=e.msg), e.code

    def tokens(uid):
        a, r, now = secrets.token_urlsafe(32), secrets.token_urlsafe(32), int(time.time())
        run("DELETE FROM svpn_sessions WHERE refresh_exp<?", now)
        run("INSERT INTO svpn_sessions VALUES(?,?,?,?,?)", h(a), h(r), uid, now + 3600, now + 90 * 86400)
        return dict(token=a, refresh_token=r)

    def user():
        header = request.headers.get("Authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token or len(token) > 256:
            raise Fail("نیاز به ورود", 401)
        s = one("SELECT s.uid FROM svpn_sessions s JOIN svpn_users u ON u.id=s.uid "
                "WHERE s.access=? AND s.access_exp>? AND u.active=1", h(token), int(time.time()))
        if not s:
            raise Fail("نیاز به ورود", 401)
        return s["uid"]

    def registered_user():
        """A valid session that belongs to a registered account (username set).

        Guest accounts (created by /guest, username IS NULL) may browse but may
        not create purchases or renewals. A guest that later registers through
        /register is claimed in place and therefore becomes eligible.
        """
        uid = user()
        if not one("SELECT 1 FROM svpn_users WHERE id=? AND username IS NOT NULL", uid):
            raise Fail("برای خرید یا تمدید ابتدا ثبت‌نام کنید", 403)
        return uid

    def client_of(uid):
        """Primary subscription row retained for compatibility with existing screens."""
        return one("""SELECT s.*,c.volume,c.expiry,c.sub_id FROM svpn_subscriptions s
                      JOIN clients c ON c.email=s.client AND c.panel_id=s.panel_id WHERE s.uid=?""", uid)

    def plan_routes(plan):
        try:
            rows = json.loads(plan.get("routing_json") or "[]")
        except (TypeError, ValueError):
            rows = []
        if not isinstance(rows, list) or not rows:
            pid = int(plan["panel_id"])
            return [{"panel_id": pid, "rtype": _resource_type(pid), "ids": [str(int(plan["inbound"]))]}]
        return rows

    def subscription_routes(uid, fallback=None):
        rows = many("SELECT panel_id,rtype,rid FROM svpn_subscription_routes WHERE uid=? ORDER BY panel_id,rtype,rid", uid)
        if rows:
            grouped = {}
            for row in rows:
                key = (int(row["panel_id"]), str(row["rtype"]))
                grouped.setdefault(key, []).append(str(row["rid"]))
            return [{"panel_id": k[0], "rtype": k[1], "ids": v} for k, v in grouped.items()]
        if fallback:
            pid = int(fallback["panel_id"])
            return [{"panel_id": pid, "rtype": _resource_type(pid), "ids": [str(int(fallback["inbound"]))]}]
        return []

    def store_subscription_routes(uid, routes):
        run("DELETE FROM svpn_subscription_routes WHERE uid=?", uid)
        for route in routes:
            for rid in route["ids"]:
                run("INSERT OR IGNORE INTO svpn_subscription_routes(uid,panel_id,rtype,rid) VALUES(?,?,?,?)",
                    uid, int(route["panel_id"]), str(route["rtype"]), str(rid))

    @bp.after_request
    def cors(res):
        # Android WebView asset origin only. Native clients do not need CORS.
        if request.path.startswith(API):
            origin = request.headers.get("Origin", "")
            allowed = {"https://appassets.androidplatform.net", "http://localhost", "https://localhost"}
            if origin in allowed:
                res.headers["Access-Control-Allow-Origin"] = origin
                res.headers["Vary"] = "Origin"
                res.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, Idempotency-Key"
                res.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            res.headers["Cache-Control"] = "no-store"
            res.headers["Pragma"] = "no-cache"
        return res

    @bp.route(API + "/<path:_unused>", methods=["OPTIONS"])
    def preflight(_unused):
        return ("", 204)

    # ---- app API -----------------------------------------------------------
    @bp.post(API + "/guest")
    def guest():
        limit("guest", 10)
        uid, _ = run("INSERT INTO svpn_users(created) VALUES(?)", int(time.time()))
        return jsonify(tokens(uid))

    def credentials(bucket="login"):
        limit(bucket, 8)
        d = body()
        name, pw = str(d.get("username", "")).strip().lower(), str(d.get("password", ""))
        if not 3 <= len(name) <= 32 or not 8 <= len(pw) <= 128:
            raise Fail("نام کاربری حداقل ۳ و رمز حداقل ۸ نویسه باشد")
        return name, pw

    @bp.post(API + "/register")
    def register():
        # First-time registration is standalone: the customer chooses credentials
        # without needing a temporary guest account. Keep guest-account claiming
        # for older app builds that already created an anonymous account.
        name, pw = credentials("register")
        header = request.headers.get("Authorization", "")
        if header:
            uid = user()
            try:
                changed = run("UPDATE svpn_users SET username=?,pw=? WHERE id=? AND username IS NULL",
                              name, generate_password_hash(pw), uid)[1]
            except sqlite3.IntegrityError:
                raise Fail("این نام کاربری گرفته شده است", 409)
            if not changed:
                raise Fail("این حساب قبلا ثبت شده است", 409)
        else:
            try:
                uid, _ = run("INSERT INTO svpn_users(username,pw,active,created) VALUES(?,?,1,?)",
                             name, generate_password_hash(pw), int(time.time()))
            except sqlite3.IntegrityError:
                raise Fail("این نام کاربری گرفته شده است", 409)
        return jsonify(tokens(uid))

    @bp.post(API + "/login")
    def login():
        name, pw = credentials()
        u = one("SELECT * FROM svpn_users WHERE username=? AND active=1", name)
        if not u or not check_password_hash(u["pw"], pw):
            raise Fail("نام کاربری یا رمز نادرست است", 401)
        return jsonify(tokens(u["id"]))

    @bp.post(API + "/auth/refresh")
    def refresh():
        limit("refresh", 20)
        r = h(str(body().get("refresh_token", "")))
        s = one("SELECT s.uid FROM svpn_sessions s JOIN svpn_users u ON u.id=s.uid WHERE s.refresh=? AND s.refresh_exp>? AND u.active=1", r, int(time.time()))
        if not s or not run("DELETE FROM svpn_sessions WHERE refresh=?", r)[1]:
            raise Fail("نشست منقضی شد", 401)
        return jsonify(tokens(s["uid"]))

    @bp.post(API + "/logout")
    def logout():
        user()  # require a valid, active customer session before revoking it
        header = request.headers.get("Authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise Fail("نیاز به ورود", 401)
        run("DELETE FROM svpn_sessions WHERE access=?", h(token))
        return jsonify(ok=1)

    @bp.get(API + "/plans")
    def plans():
        # Public catalogue: no Authorization header returns the public list.
        # A supplied header is always validated; an invalid or expired token
        # must not silently fall back to the public list.
        supplied = request.headers.get("Authorization")
        s = client_of(user()) if supplied else None
        rows = many("SELECT * FROM svpn_plans WHERE active=1 AND deleted=0 ORDER BY sort,id")
        current_routes = subscription_routes(s["uid"], s) if s else []
        def ok(p):
            if not s:
                return p["kind"] != "renew"
            if p["kind"] == "new":
                return False
            wanted = sorted((int(x["panel_id"]), str(x["rtype"]), tuple(sorted(map(str, x["ids"])))) for x in current_routes)
            offered = sorted((int(x["panel_id"]), str(x["rtype"]), tuple(sorted(map(str, x["ids"])))) for x in plan_routes(p))
            return wanted == offered
        keys = ("id", "title", "description", "price", "gb", "days")
        return jsonify([{k: p[k] for k in keys} for p in rows if ok(p)])

    @bp.get(API + "/cards")
    def cards():
        user()
        c = one("SELECT * FROM svpn_settings WHERE id=1")
        return jsonify([dict(id=1, number=c["card_number"], holder=c["card_holder"], bank=c["bank"])] if c and c["card_number"] else [])

    @bp.get(API + "/payment-methods")
    def methods():
        user()
        return jsonify(online=[])

    @bp.get(API + "/servers")
    def servers():
        user()
        return jsonify([])

    @bp.post(API + "/orders")
    def order():
        uid = registered_user()
        limit("orders", 10)
        d = request.form
        key = request.headers.get("Idempotency-Key", "").strip()
        if len(key) > 128:
            raise Fail("کلید تکرار درخواست بیش از حد طولانی است")
        key = key or secrets.token_hex(16)
        old = one("SELECT id FROM svpn_orders WHERE uid=? AND idem=?", uid, key)
        if old:
            return jsonify(id=old["id"])
        s = client_of(uid)
        p = one("SELECT * FROM svpn_plans WHERE id=? AND active=1 AND deleted=0", d.get("plan_id"))
        if not p or (p["kind"] == "new" if s else p["kind"] == "renew"):
            raise Fail("این پلن در دسترس نیست")
        if s:
            current_routes = subscription_routes(uid, s)
            wanted = sorted((int(x["panel_id"]), str(x["rtype"]), tuple(sorted(map(str, x["ids"])))) for x in current_routes)
            offered = sorted((int(x["panel_id"]), str(x["rtype"]), tuple(sorted(map(str, x["ids"])))) for x in plan_routes(p))
            if wanted != offered:
                raise Fail("این پلن با مسیرهای سرویس فعلی شما مطابقت ندارد")
        f = request.files.get("receipt")
        data = f.read(5_000_001) if f else b""
        ext = next((e for m, e in MAGIC.items() if data.startswith(m)), None)
        if not ext or len(data) > 5_000_000:
            raise Fail("فقط JPG یا PNG تا ۵ مگابایت", 415)
        name = secrets.token_hex(16) + ext
        with os.fdopen(os.open(os.path.join(rdir, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(data)
        now = int(time.time())
        # Serialize the idempotency check and open-order check across workers.
        # A concurrent retry with the same key returns the original order instead
        # of leaking a receipt file or surfacing a UNIQUE(uid, idem) 500 error.
        duplicate_id, inserted_id = None, None
        try:
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                existing = c.execute("SELECT id FROM svpn_orders WHERE uid=? AND idem=?", (uid, key)).fetchone()
                if existing:
                    duplicate_id = int(existing["id"])
                else:
                    cur = c.execute("""INSERT INTO svpn_orders(uid,kind,plan,amount,receipt,idem,status,created,updated)
                        SELECT ?,?,?,?,?,?,'pending',?,? WHERE NOT EXISTS(SELECT 1 FROM svpn_orders
                        WHERE uid=? AND status IN ('pending','provisioning','failed'))""",
                        (uid, "renew" if s else "new", json.dumps(p), p["price"], name, key, now, now, uid))
                    if cur.rowcount:
                        inserted_id = cur.lastrowid
        except Exception:
            try:
                os.remove(os.path.join(rdir, name))
            except FileNotFoundError:
                pass
            raise
        if duplicate_id is not None:
            os.remove(os.path.join(rdir, name))
            return jsonify(id=duplicate_id)
        if inserted_id is None:
            os.remove(os.path.join(rdir, name))
            raise Fail("یک سفارش باز دارید", 409)
        return jsonify(id=inserted_id), 201

    @bp.get(API + "/orders")
    def my_orders():
        rows = many("SELECT id,status,plan,amount,created,note FROM svpn_orders WHERE uid=? ORDER BY id DESC LIMIT 50", user())
        # Expose the real lifecycle state so the app can distinguish review,
        # provisioning and recovery-required orders instead of showing false pending.
        for row in rows:
            try:
                row["plan"] = str(json.loads(row["plan"]).get("title") or "")
            except (TypeError, ValueError, AttributeError):
                pass
        return jsonify(rows)

    @bp.get(API + "/orders/<int:oid>/receipt")
    def my_receipt(oid):
        o = one("SELECT receipt FROM svpn_orders WHERE id=? AND uid=?", oid, user())
        if not o:
            raise Fail("پیدا نشد", 404)
        receipt_name = os.path.basename(str(o["receipt"] or ""))
        if not receipt_name or receipt_name != o["receipt"]:
            raise Fail("رسید پیدا نشد", 404)
        receipt_path = os.path.realpath(os.path.join(rdir, receipt_name))
        receipt_root = os.path.realpath(rdir)
        if not receipt_path.startswith(receipt_root + os.sep) or not os.path.isfile(receipt_path):
            raise Fail("فایل تصویر رسید روی سرور موجود نیست؛ مدیر باید نسخه پشتیبان را بررسی کند", 404)
        return send_file(receipt_path, as_attachment=False, max_age=0)

    def remote_user(panel_id, email):
        result = xp.PM.call(panel_id, "get_user", email)
        # PanelManager returns (panel, ok, value); older test adapters may
        # return the value directly. Never treat a failed provider tuple as a user.
        if isinstance(result, tuple) and len(result) == 3:
            _panel, ok, value = result
            if not ok:
                raise Fail(str(value or "خطای دریافت اطلاعات سرویس")[:240], 502)
            return value
        return result

    @bp.get(API + "/me/subscription")
    def subscription():
        s = client_of(user())
        if not s:
            return jsonify(None)
        try:
            r = remote_user(s["panel_id"], s["client"]) or {}
        except Exception:
            xp.log.warning("svpn: usage unavailable for %s", s["client"])
            r = {}
        exp = s["expiry"]
        return jsonify(link=xp.sub_link(s["sub_id"]), volume=s["volume"], expiry=exp,
                       used=r.get("used", 0) / GB if r else None,
                       status="expired" if 0 < exp < time.time() * 1000 else "active")

    # ---- owner -------------------------------------------------------------
    def amp(fn, payload, *args):
        g.body_override = payload
        try:
            res = xp.app.make_response(fn(*args))
        finally:
            g.body_override = None
        d = res.get_json(silent=True) or {}
        if res.status_code >= 300:
            raise Fail(d.get("error") or "خطای پنل", 502)
        if d.get("pending"):
            raise Fail("پنل هنوز پاسخ نداده؛ کمی بعد دوباره تلاش کنید", 502)
        return d

    def _resource_type(panel_id):
        row = xp.panel_row(panel_id) or {}
        return "group" if str(row.get("ptype") or "xui").strip().lower() == "pasarguard" else "inbound"

    def _verify_remote(panel_id, email, expected_bytes, expected_expiry=None):
        remote = remote_user(panel_id, email)
        if not remote:
            raise Fail("کاربر پس از عملیات در پنل پیدا نشد؛ وضعیت سفارش نیازمند بررسی است", 502)
        if abs(int(remote.get("total") or 0) - int(expected_bytes)) > 1024 ** 2:
            raise Fail("حجم سرویس در پنل با مقدار سفارش مطابقت ندارد", 502)
        if expected_expiry is not None:
            actual_expiry = int(remote.get("expire_ms") or 0)
            if abs(actual_expiry - int(expected_expiry)) > 2000:
                raise Fail("تاریخ انقضای سرویس در پنل با سفارش مطابقت ندارد", 502)
        if remote.get("enabled") is False:
            raise Fail("سرویس در پنل غیرفعال است", 502)
        return remote

    def provision(o):
        p, sub = json.loads(o["plan"]), client_of(o["uid"])
        if o["kind"] == "new":
            email = o["client"] or f"svpn{o['id']}_{secrets.token_hex(3)}"
            want = float(p["gb"])
            routes = plan_routes(p)
            assignments = [{"panel_id": int(r["panel_id"]), "rtype": str(r["rtype"]),
                            "ids": sorted({str(x) for x in r["ids"]})} for r in routes]
            run("UPDATE svpn_orders SET client=? WHERE id=?", email, o["id"])
            complete, locals_by_panel = True, {}
            for route in assignments:
                pid = int(route["panel_id"])
                local = one("SELECT email,panel_id,volume,expiry,coef FROM clients WHERE email=? AND panel_id=?", email, pid)
                locals_by_panel[pid] = local
                if not local:
                    complete = False
                else:
                    for rid in route["ids"]:
                        if not one("SELECT 1 FROM client_resource_bindings WHERE email=? AND panel_id=? AND rtype=? AND rid=?",
                                   email, pid, route["rtype"], rid):
                            complete = False
            if not complete:
                if any(locals_by_panel.values()):
                    raise Fail("ساخت چندپنلی به‌صورت ناقص ثبت شده؛ برای جلوگیری از کاربر تکراری، بررسی دستی لازم است", 409)
                result = amp(xp.clients_add, dict(name=email, volume=want, days=int(p["days"]), assignments=assignments))
                if not result.get("ok"):
                    raise Fail("ساخت کاربر روی همه پنل‌های انتخاب‌شده کامل نشد", 502)
            for route in assignments:
                pid = int(route["panel_id"])
                local = one("SELECT email,panel_id,volume,expiry,coef FROM clients WHERE email=? AND panel_id=?", email, pid)
                if not local:
                    raise Fail(f"رکورد کاربر در پنل {pid} ثبت نشده است", 502)
                for rid in route["ids"]:
                    if not one("SELECT 1 FROM client_resource_bindings WHERE email=? AND panel_id=? AND rtype=? AND rid=?",
                               email, pid, route["rtype"], rid):
                        raise Fail(f"اتصال منبع {rid} در پنل {pid} ثبت نشده است", 502)
                coef = float(local.get("coef") or 1)
                if not math.isfinite(coef) or coef <= 0:
                    raise Fail("ضریب حجم کاربر در AMPanel نامعتبر است", 502)
                expected_bytes, expected_expiry = int((want / coef) * GB), int(local.get("expiry") or 0)
                remote = _verify_remote(pid, email, expected_bytes, expected_expiry)
                if abs(int(remote.get("total") or 0) - expected_bytes) > 1024 ** 2 or abs(int(remote.get("expire_ms") or 0) - expected_expiry) > 2000 or remote.get("enabled") is False:
                    xp.PM.provider(pid).update_user(email, remote.get("remote_id") or "",
                        quota_bytes=expected_bytes, expire_ms=expected_expiry, status="active",
                        group_ids=[int(x) for x in route["ids"]])
                    remote = _verify_remote(pid, email, expected_bytes, expected_expiry)
                run("""UPDATE client_panel_bindings SET remote_id=?,remote_sub_token=COALESCE(NULLIF(?,''),remote_sub_token),
                        status='synced',error='',synced_at=? WHERE email=? AND panel_id=?""",
                    str(remote.get("remote_id") or email), str(remote.get("sub_token") or ""),
                    int(time.time()), email, pid)
            first = assignments[0]
            panel, inbound = int(first["panel_id"]), int(first["ids"][0])
        else:
            if not sub:
                raise Fail("سرویس قبلی دیگر وجود ندارد؛ سفارش را رد کنید", 409)
            email = sub["client"]
            routes = subscription_routes(o["uid"], sub)
            if o["target_gb"] is None:
                o["target_gb"] = float(sub["volume"]) + float(p["gb"])
                o["target_exp"] = int(max(time.time() * 1000, int(sub["expiry"] or 0)) + int(p["days"]) * DAY)
                run("UPDATE svpn_orders SET target_gb=?,target_exp=?,client=? WHERE id=?",
                    o["target_gb"], o["target_exp"], email, o["id"])
            want = float(o["target_gb"])
            for route in routes:
                pid = int(route["panel_id"])
                local = one("SELECT email,panel_id,volume,expiry,coef FROM clients WHERE email=? AND panel_id=?", email, pid)
                if not local:
                    raise Fail(f"رکورد سرویس در پنل {pid} پیدا نشد؛ تمدید متوقف شد", 409)
                coef = float(local.get("coef") or 1)
                if not math.isfinite(coef) or coef <= 0:
                    raise Fail("ضریب حجم کاربر در AMPanel نامعتبر است", 502)
                expected_bytes = int((want / coef) * GB)
                before = remote_user(pid, email)
                if not before:
                    raise Fail(f"کاربر قبلی در پنل {pid} پیدا نشد؛ تمدید متوقف شد", 409)
                xp.PM.provider(pid).update_user(email, before.get("remote_id") or "",
                    quota_bytes=expected_bytes, expire_ms=int(o["target_exp"]), status="active",
                    group_ids=[int(x) for x in route["ids"]])
                verified = _verify_remote(pid, email, expected_bytes, int(o["target_exp"]))
                run("""UPDATE client_panel_bindings SET remote_id=?,remote_sub_token=COALESCE(NULLIF(?,''),remote_sub_token),
                        status='synced',error='',synced_at=? WHERE email=? AND panel_id=?""",
                    str(verified.get("remote_id") or email), str(verified.get("sub_token") or ""),
                    int(time.time()), email, pid)
                if not run("UPDATE clients SET volume=?,expiry=? WHERE email=? AND panel_id=?",
                           want, int(o["target_exp"]), email, pid)[1]:
                    raise Fail(f"تمدید پنل {pid} انجام شد اما ثبت محلی ناموفق بود", 502)
            panel, inbound = int(sub["panel_id"]), int(sub["inbound"])
        run("""INSERT INTO svpn_subscriptions(uid,client,panel_id,inbound) VALUES(?,?,?,?)
               ON CONFLICT(uid) DO UPDATE SET client=excluded.client,panel_id=excluded.panel_id,inbound=excluded.inbound""",
            o["uid"], email, panel, inbound)
        store_subscription_routes(o["uid"], routes)

    @bp.post(ADM + "/orders/<int:oid>/approve")
    @auth(owner=True)
    def approve(oid):
        now = int(time.time())
        if not run("""UPDATE svpn_orders SET status='provisioning',updated=? WHERE id=? AND
                      (status IN ('pending','failed') OR (status='provisioning' AND updated<?))""", now, oid, now - 300)[1]:
            raise Fail("این سفارش قابل تایید نیست", 409)
        try:
            provision(one("SELECT * FROM svpn_orders WHERE id=?", oid))
        except Exception as e:
            msg = e.msg if isinstance(e, Fail) else "خطا در ارتباط با پنل"
            xp.log.warning("svpn order %s failed: %s", oid, type(e).__name__)
            run("UPDATE svpn_orders SET status='failed',note=? WHERE id=?", msg, oid)
            xp.audit("svpn_approve", oid, False, msg)
            raise Fail(msg, 502)
        run("UPDATE svpn_orders SET status='approved',note='' WHERE id=?", oid)
        xp.audit("svpn_approve", oid)
        return jsonify(ok=1)

    @bp.post(ADM + "/orders/<int:oid>/reject")
    @auth(owner=True)
    def reject(oid):
        why = str(body().get("reason", "")).strip()[:300]
        if not why:
            raise Fail("دلیل رد الزامی است")
        # A failed order may be partly applied on the panel, so it can only be rejected if nothing was started.
        if not run("UPDATE svpn_orders SET status='rejected',note=? WHERE id=? AND status='pending'", why, oid)[1]:
            raise Fail("فقط سفارش در انتظار قابل رد است", 409)
        xp.audit("svpn_reject", oid, True, why)
        return jsonify(ok=1)

    @bp.get(ADM + "/orders/<int:oid>/receipt")
    @auth(owner=True)
    def receipt(oid):
        o = one("SELECT receipt FROM svpn_orders WHERE id=?", oid)
        if not o:
            raise Fail("پیدا نشد", 404)
        receipt_name = os.path.basename(str(o["receipt"] or ""))
        if not receipt_name or receipt_name != o["receipt"]:
            raise Fail("رسید پیدا نشد", 404)
        receipt_path = os.path.realpath(os.path.join(rdir, receipt_name))
        receipt_root = os.path.realpath(rdir)
        if not receipt_path.startswith(receipt_root + os.sep) or not os.path.isfile(receipt_path):
            raise Fail("فایل تصویر رسید روی سرور موجود نیست؛ احتمالاً فایل از بکاپ قبلی بازیابی نشده است", 404)
        return send_file(receipt_path, as_attachment=False, max_age=0)

    @bp.get(ADM + "/data")
    @auth(owner=True)
    def data():
        return jsonify(
            orders=many("SELECT o.*,u.username FROM svpn_orders o JOIN svpn_users u ON u.id=o.uid ORDER BY o.id DESC LIMIT 500"),
            plans=[dict(p, routing=plan_routes(p)) for p in many("SELECT * FROM svpn_plans WHERE deleted=0 ORDER BY sort,id")],
            users=many("""SELECT u.id,u.username,u.active,s.client,s.panel_id,s.inbound,c.volume,c.expiry
                FROM svpn_users u LEFT JOIN svpn_subscriptions s ON s.uid=u.id
                LEFT JOIN clients c ON c.email=s.client AND c.panel_id=s.panel_id
                WHERE u.username IS NOT NULL OR s.client IS NOT NULL ORDER BY u.id DESC LIMIT 500"""),
            panels=many("SELECT id,name,ptype,enabled FROM panels"),
            settings=one("SELECT * FROM svpn_settings WHERE id=1") or {})

    @bp.post(ADM + "/plans")
    @auth(owner=True)
    def save_plan():
        d = body()
        try:
            base = [str(d["title"]).strip(), str(d.get("description", ""))[:300], int(d["price"]), float(d["gb"]),
                    int(d["days"]), str(d.get("kind", "both")),
                    int(bool(int(d.get("active", 1)))), int(d.get("sort") or 0),
                    int(bool(int(d.get("deleted") or 0)))]
        except (KeyError, TypeError, ValueError):
            raise Fail("فیلدهای پلن کامل نیست")
        if not base[0] or base[2] <= 0 or not 0 < base[3] <= 1e6 or not 0 < base[4] <= 3650 or base[5] not in ("new", "renew", "both"):
            raise Fail("مقدار پلن نامعتبر است")
        routes = []
        if isinstance(d.get("routing"), list):
            for item in d["routing"]:
                if not isinstance(item, dict):
                    continue
                try:
                    pid = int(item.get("panel_id") or 0)
                except (TypeError, ValueError):
                    continue
                panel = xp.panel_row(pid)
                if not panel or not int(panel.get("enabled", 1)):
                    raise Fail(f"پنل {pid} پیدا نشد یا غیرفعال است")
                try:
                    resources, _ = xp.PM.provider(pid).list_resources(fresh=True)
                except Exception:
                    raise Fail(f"دریافت منابع پنل {pid} ناموفق بود", 502)
                available = {str(x.get("rid")): str(x.get("rtype") or "") for x in resources
                             if isinstance(x, dict) and x.get("enabled", True) and x.get("rtype") in ("inbound", "group")}
                rtype = "group" if str(panel.get("ptype") or "").lower() == "pasarguard" else "inbound"
                ids = sorted({str(x).strip() for x in (item.get("ids") or []) if str(x).strip()})
                if not ids or any(available.get(x) != rtype for x in ids):
                    raise Fail(f"منابع انتخاب‌شده برای پنل {pid} معتبر نیستند")
                routes.append({"panel_id": pid, "rtype": rtype, "ids": ids})
        else:
            try:
                pid, rid = int(d["panel_id"]), str(int(d["inbound"]))
            except (KeyError, TypeError, ValueError):
                raise Fail("حداقل یک پنل و منبع باید انتخاب شود")
            panel = xp.panel_row(pid)
            if not panel or not int(panel.get("enabled", 1)):
                raise Fail("پنل انتخاب‌شده پیدا نشد یا غیرفعال است")
            routes = [{"panel_id": pid, "rtype": _resource_type(pid), "ids": [rid]}]
        if not routes or len(routes) > 10 or len({x["panel_id"] for x in routes}) != len(routes):
            raise Fail("حداقل یک پنل و حداکثر ۱۰ پنل متفاوت انتخاب کنید")
        first = routes[0]
        v = base[:6] + [int(first["panel_id"]), int(first["ids"][0])] + base[6:]
        cols = "title,description,price,gb,days,kind,panel_id,inbound,active,sort,deleted,routing_json"
        values = v + [json.dumps(routes, ensure_ascii=False)]
        if d.get("id"):
            run("UPDATE svpn_plans SET " + ",".join(k + "=?" for k in cols.split(",")) + " WHERE id=?", *values, int(d["id"]))
        else:
            run(f"INSERT INTO svpn_plans({cols}) VALUES({','.join('?' * 12)})", *values)
        xp.audit("svpn_plan", base[0])
        return jsonify(ok=1)

    @bp.post(ADM + "/plans/<int:pid>/delete")
    @auth(owner=True)
    def delete_plan(pid):
        if not run("UPDATE svpn_plans SET deleted=1,active=0 WHERE id=? AND deleted=0", pid)[1]:
            raise Fail("پلن پیدا نشد یا قبلاً حذف شده است", 404)
        xp.audit("svpn_plan_delete", pid)
        return jsonify(ok=1)

    @bp.post(ADM + "/settings")
    @auth(owner=True)
    def settings():
        d = body()
        run("INSERT OR REPLACE INTO svpn_settings VALUES(1,?,?,?)",
            *[str(d.get(k, ""))[:60] for k in ("card_number", "card_holder", "bank")])
        xp.audit("svpn_settings")
        return jsonify(ok=1)

    @bp.get(ADM + "/inbounds")
    @auth(owner=True)
    def admin_inbounds():
        try:
            pid = int(request.args.get("panel_id", "0"))
        except (TypeError, ValueError):
            raise Fail("شناسه پنل نامعتبر است")
        panel = xp.panel_row(pid)
        if not panel:
            raise Fail("پنل پیدا نشد", 404)
        try:
            provider = xp.PM.provider(pid)
            rows, _ = provider.list_resources(fresh=True)
        except Exception:
            raise Fail("دریافت اینباندها ناموفق بود", 502)
        return jsonify([dict(id=int(i["rid"]), name=str(i.get("name") or f"Resource {i['rid']}"),
                             protocol=str(i.get("protocol") or ""), port=i.get("port"), type=i.get("rtype"))
                        for i in rows if isinstance(i, dict) and i.get("rid") is not None and i.get("enabled", True)])

    @bp.get(ADM + "/subscriptions")
    @auth(owner=True)
    def admin_subscriptions():
        rows = many("""SELECT s.uid,u.username,s.client,s.panel_id,s.inbound,c.volume,c.expiry,c.sub_id
            FROM svpn_subscriptions s JOIN svpn_users u ON u.id=s.uid
            LEFT JOIN clients c ON c.email=s.client AND c.panel_id=s.panel_id ORDER BY s.uid DESC LIMIT 1000""")
        for row in rows:
            try:
                row["link"] = xp.sub_link(row["sub_id"]) if row.get("sub_id") else ""
            except Exception:
                row["link"] = ""
        return jsonify(rows)

    @bp.post(ADM + "/users/<int:uid>/status")
    @auth(owner=True)
    def admin_user_status(uid):
        active = body().get("active")
        if active not in (True, False, 0, 1):
            raise Fail("وضعیت کاربر نامعتبر است")
        if not run("UPDATE svpn_users SET active=? WHERE id=?", int(bool(active)), uid)[1]:
            raise Fail("کاربر پیدا نشد", 404)
        if not bool(active):
            run("DELETE FROM svpn_sessions WHERE uid=?", uid)
        xp.audit("svpn_user_status", uid, True, "active" if active else "blocked")
        return jsonify(ok=1)

    @bp.get(ADM + "/stats")
    @auth(owner=True)
    def admin_stats():
        return jsonify(
            users=one("SELECT COUNT(*) n FROM svpn_users WHERE username IS NOT NULL")["n"],
            active_users=one("SELECT COUNT(*) n FROM svpn_users WHERE username IS NOT NULL AND active=1")["n"],
            orders_pending=one("SELECT COUNT(*) n FROM svpn_orders WHERE status='pending'")["n"],
            orders_approved=one("SELECT COUNT(*) n FROM svpn_orders WHERE status='approved'")["n"],
            orders_rejected=one("SELECT COUNT(*) n FROM svpn_orders WHERE status='rejected'")["n"],
            subscriptions=one("SELECT COUNT(*) n FROM svpn_subscriptions")["n"],
            revenue_today=one("SELECT COALESCE(SUM(amount),0) n FROM svpn_orders WHERE status='approved' AND created>=?", int(time.time())//86400*86400)["n"],
            revenue_month=one("SELECT COALESCE(SUM(amount),0) n FROM svpn_orders WHERE status='approved' AND created>=?",
                               int(datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()))["n"])

    @bp.get("/stablevpn")
    @auth(owner=True)
    def page():
        return send_from_directory(xp.HERE, "stablevpn.html")

    return bp
