"""
AMPanel v3 - پنل چند‌ادمینه روی 3x-ui (بازنویسی کامل)
"""
import ipaddress
import os, sys, math, time, json, uuid, sqlite3, secrets, functools, base64, hashlib, logging, io, re, threading, csv
import tarfile, gzip, zlib, shutil, zipfile, subprocess
import socket, ssl
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
import html as _html
from urllib.parse import urlparse, quote, unquote, parse_qs
import requests
import urllib3
try:
    import psutil
except ImportError:
    psutil = None
from cryptography.fernet import Fernet, InvalidToken
from flask import Flask, request, jsonify, session, g, send_file, Response, render_template_string, abort, has_request_context
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix
import migrations
import netguard
import subdomain
import subformat
import subbranding
import subbranding_admin
import wireguard_conf as wgconf
import panelsync
import usage_billing
import tgfmt
import botupdate
import update_cleanup
import totp2fa

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
OWNER_USER = os.getenv("OWNER_USER", "owner")
OWNER_PASS = os.getenv("OWNER_PASS", "").strip()
if len(OWNER_PASS) < 10 or OWNER_PASS.lower() in ("change-me", "admin", "password123"):
    sys.exit("OWNER_PASS الزامی است (حداقل ۱۰ کاراکتر و غیر پیش‌فرض).")
DB = os.path.abspath(os.path.expanduser(os.getenv("DB_PATH", "panel.db")))
BOT_API_KEY = os.getenv("BOT_API_KEY", "").strip()
GB = 1024 ** 3
HERE = os.path.dirname(os.path.abspath(__file__))
PUBLIC_URL = os.getenv("PUBLIC_URL", "").strip().rstrip("/")
SUB_BRAND = os.getenv("SUB_BRAND", "Stable VPN").strip()
SUB_SUPPORT = os.getenv("SUB_SUPPORT_URL", "").strip()
SUB_TELEGRAM = os.getenv("SUB_TELEGRAM_URL", "").strip()
SUB_ANNOUNCE = os.getenv("SUB_ANNOUNCE", "").strip()

# Shared infrastructure lives in core.py (WAL-aware db, panel-credential
# encryption, error types, logger, RBAC map). Imported after the environment
# block so core captures DB_PATH exactly like the DB constant below.
import core
from tlsutil import PanelSession, is_transient, tls_message
from core import XErr, XNotFound, ROLE_PERMISSIONS, db, dec, enc, init_crypto, log


def load_secret():
    if os.getenv("SECRET_KEY"):
        return os.getenv("SECRET_KEY")
    p = os.path.join(HERE, ".secret_key")
    if not os.path.exists(p):
        fd = os.open(p, os.O_WRONLY | os.O_CREAT, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    return open(p).read().strip()


app = Flask(__name__)

class _PanelPathPrefix:
    """Require the configured secret URL prefix and strip it before Flask routing."""
    def __init__(self, app):
        self.app = app
    def __call__(self, environ, start_response):
        prefix = (os.getenv("PANEL_URI_PATH", "") or "").strip()
        if prefix and prefix != "/":
            if not prefix.startswith("/"): prefix = "/" + prefix
            if not prefix.endswith("/"): prefix += "/"
            path = environ.get("PATH_INFO", "/") or "/"
            # Public subscription URLs and signed Telegram webhook must remain routable.
            if path.startswith(("/s/", "/sub/", "/raw/", "/api/telegram/bulk-traffic/webhook")):
                return self.app(environ, start_response)
            if path == prefix[:-1]:
                from werkzeug.wrappers import Response as _WResponse
                return _WResponse("", status=308, headers={"Location": prefix})(environ, start_response)
            if not path.startswith(prefix):
                from werkzeug.wrappers import Response as _WResponse
                return _WResponse("Not Found", status=404)(environ, start_response)
            environ["SCRIPT_NAME"] = environ.get("SCRIPT_NAME", "") + prefix[:-1]
            environ["PATH_INFO"] = "/" + path[len(prefix):]
        return self.app(environ, start_response)

app.secret_key = load_secret()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1",
                  PERMANENT_SESSION_LIFETIME=86400,
                  MAX_CONTENT_LENGTH=56 * 1024 * 1024)
from flask.sessions import SecureCookieSessionInterface


class _NoCookieForBot(SecureCookieSessionInterface):
    def save_session(self, app, session, response):
        if g.get("is_bot") or request.path.startswith("/api/v1/"):
            return None
        return super().save_session(app, session, response)


app.session_interface = _NoCookieForBot()
if os.getenv("TRUST_PROXY") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.wsgi_app = _PanelPathPrefix(app.wsgi_app)
# Fernet key for stored panel credentials, derived from the Flask secret.
init_crypto(app.secret_key)


def num(v, default=0.0, lo=None, hi=None):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(x):
        return default
    if lo is not None:
        x = max(x, lo)
    if hi is not None:
        x = min(x, hi)
    return x


def norm_url(u, port=None, base=None):
    u = str(u or "").strip()
    if not u:
        return ""
    if "://" not in u:
        u = "http://" + u
    u = u.rstrip("/")
    for suf in ("/login", "/panel"):
        if u.lower().endswith(suf):
            u = u[: -len(suf)].rstrip("/")
    pr = urlparse(u)
    if pr.scheme not in ("http", "https") or not pr.hostname:
        return ""
    host = pr.hostname or ""
    if not host:
        return ""
    if ":" in host:  # bracket IPv6 literals when rebuilding netloc
        host = "[" + host + "]"
    selected_port = pr.port
    if port is not None and str(port).strip():
        if not str(port).strip().isdigit() or not 0 < int(port) < 65536:
            return ""
        selected_port = int(port)
    netloc = host + ((":" + str(selected_port)) if selected_port else "")
    path = pr.path
    # An explicitly supplied Base Path replaces the previous path instead of
    # being appended to it (e.g. /old-prefix -> /new-prefix).
    if base is not None:
        clean_base = str(base).strip().strip("/")
        path = ("/" + clean_base) if clean_base else ""
    from urllib.parse import urlunparse
    return urlunparse((pr.scheme, netloc, path.rstrip("/"), "", pr.query, pr.fragment))


def norm_sub(u):
    u = str(u or "").strip()
    if not u:
        return ""
    if "://" not in u:
        u = "http://" + u
    pr = urlparse(u)
    if pr.scheme not in ("http", "https") or not pr.hostname:
        return ""
    return u.rstrip("/") + "/"


def col(c, table, name, ddl):
    if name not in [r[1] for r in c.execute(f"PRAGMA table_info({table})")]:
        c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


_DB_EXISTED_AT_START = os.path.isfile(DB) and os.path.getsize(DB) > 0
if not _DB_EXISTED_AT_START:
    log.warning("DB_PATH=%s does not exist (or is empty): a NEW EMPTY database will be created. "
                "If you are migrating, DB_PATH is wrong or panel.db was not copied.", DB)
else:
    log.info("using existing database %s (%d bytes)", DB, os.path.getsize(DB))

with db() as c:
    c.executescript("""
    CREATE TABLE IF NOT EXISTS admins(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE, pw TEXT,
        coef REAL DEFAULT 1, active INTEGER DEFAULT 1, max_clients INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS clients(email TEXT PRIMARY KEY, admin_id INTEGER DEFAULT 0,
        inbound INTEGER, uid TEXT, volume REAL, coef REAL, expiry INTEGER);
    CREATE TABLE IF NOT EXISTS external_client_coefficients(
        panel_id INTEGER NOT NULL, email TEXT NOT NULL, base_volume REAL NOT NULL,
        coef REAL NOT NULL DEFAULT 1, updated_at INTEGER NOT NULL,
        PRIMARY KEY(panel_id,email));
    CREATE TABLE IF NOT EXISTS panels(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, url TEXT,
        username TEXT, pw TEXT, verify INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, actor TEXT,
        action TEXT, target TEXT, ip TEXT);
    CREATE TABLE IF NOT EXISTS coef_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, admin_id INTEGER,
        old REAL, new REAL, actor TEXT);
    CREATE TABLE IF NOT EXISTS app_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '');
    CREATE TABLE IF NOT EXISTS domains(id INTEGER PRIMARY KEY AUTOINCREMENT, domain TEXT UNIQUE NOT NULL,
        panel_id INTEGER DEFAULT 0, is_default INTEGER DEFAULT 0, active INTEGER DEFAULT 1,
        created_at INTEGER NOT NULL, last_check INTEGER DEFAULT 0, dns_ok INTEGER DEFAULT 0,
        ssl_ok INTEGER DEFAULT 0, ssl_expiry INTEGER DEFAULT 0, check_error TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS api_tokens(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
        prefix TEXT, hash TEXT UNIQUE NOT NULL, created_at INTEGER, last_used INTEGER DEFAULT 0,
        enabled INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS sales_payments(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, amount_toman INTEGER NOT NULL,
        kind TEXT NOT NULL DEFAULT 'sale', client_email TEXT DEFAULT '', admin_id INTEGER DEFAULT 0,
        panel_id INTEGER DEFAULT 0, method TEXT DEFAULT 'manual', note TEXT DEFAULT '',
        created_by TEXT DEFAULT '', created_at INTEGER NOT NULL, voided INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS idx_sales_payments_ts ON sales_payments(ts);
    CREATE INDEX IF NOT EXISTS idx_sales_payments_client ON sales_payments(client_email);
    CREATE TABLE IF NOT EXISTS bulk_traffic_orders(
        id INTEGER PRIMARY KEY AUTOINCREMENT, admin_id INTEGER NOT NULL, volume_gb REAL NOT NULL,
        unit_price_toman INTEGER NOT NULL, total_toman INTEGER NOT NULL, receipt_name TEXT NOT NULL,
        receipt_path TEXT NOT NULL, note TEXT DEFAULT '', status TEXT NOT NULL DEFAULT 'pending',
        created_at INTEGER NOT NULL, reviewed_at INTEGER DEFAULT 0, reviewed_by TEXT DEFAULT '',
        reject_reason TEXT DEFAULT '', callback_token TEXT NOT NULL, telegram_message_id INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS idx_bulk_traffic_status ON bulk_traffic_orders(status,created_at);
    CREATE TABLE IF NOT EXISTS admin_usage_state(
        panel_id INTEGER NOT NULL, email TEXT NOT NULL, admin_id INTEGER NOT NULL,
        last_up INTEGER NOT NULL DEFAULT 0, last_down INTEGER NOT NULL DEFAULT 0,
        last_seen INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(panel_id,email));
    CREATE TABLE IF NOT EXISTS admin_usage_ledger(
        id INTEGER PRIMARY KEY AUTOINCREMENT, event_key TEXT UNIQUE NOT NULL,
        ts INTEGER NOT NULL, admin_id INTEGER NOT NULL, email TEXT NOT NULL,
        panel_id INTEGER NOT NULL, delta_bytes INTEGER NOT NULL,
        used_gb REAL NOT NULL, charged_gb REAL NOT NULL, unfunded_gb REAL NOT NULL,
        reason TEXT NOT NULL DEFAULT 'usage_sync');
    CREATE INDEX IF NOT EXISTS idx_usage_ledger_admin_ts ON admin_usage_ledger(admin_id,ts);
    CREATE TABLE IF NOT EXISTS admin_credit_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, admin_id INTEGER NOT NULL,
        delta_gb REAL NOT NULL, balance_before REAL NOT NULL, balance_after REAL NOT NULL,
        kind TEXT NOT NULL DEFAULT 'manual', note TEXT NOT NULL DEFAULT '', by_user TEXT NOT NULL DEFAULT '');
    CREATE INDEX IF NOT EXISTS idx_credit_log_admin_ts ON admin_credit_log(admin_id,ts);
    CREATE TABLE IF NOT EXISTS admin_credit_disabled_clients(
        admin_id INTEGER NOT NULL, email TEXT NOT NULL, panel_id INTEGER NOT NULL,
        remote_id TEXT NOT NULL DEFAULT '', disabled_at INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(admin_id,email,panel_id));
    CREATE INDEX IF NOT EXISTS idx_credit_disabled_admin ON admin_credit_disabled_clients(admin_id);
    CREATE TABLE IF NOT EXISTS panel_disabled_clients(
        panel_id INTEGER NOT NULL, email TEXT NOT NULL,
        remote_id TEXT NOT NULL DEFAULT '', disabled_at INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(panel_id,email));
    CREATE TABLE IF NOT EXISTS panel_traffic_state(
        panel_id INTEGER NOT NULL, inbound_id INTEGER NOT NULL,
        last_up INTEGER NOT NULL DEFAULT 0, last_down INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(panel_id,inbound_id));
    CREATE TABLE IF NOT EXISTS panel_traffic_ledger(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, panel_id INTEGER NOT NULL,
        up_bytes INTEGER NOT NULL DEFAULT 0, down_bytes INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX IF NOT EXISTS idx_panel_traffic_ledger_ts ON panel_traffic_ledger(ts);
    CREATE INDEX IF NOT EXISTS idx_panel_traffic_ledger_panel ON panel_traffic_ledger(panel_id);
    CREATE TABLE IF NOT EXISTS panel_traffic_base(
        panel_id INTEGER PRIMARY KEY, base_bytes INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS client_ended_state(
        panel_id INTEGER NOT NULL, email TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '',
        first_seen INTEGER NOT NULL, PRIMARY KEY(panel_id,email));
    CREATE TABLE IF NOT EXISTS client_admin_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL,
        old_admin_id INTEGER NOT NULL DEFAULT 0, new_admin_id INTEGER NOT NULL DEFAULT 0,
        changed_at INTEGER NOT NULL, changed_by TEXT NOT NULL DEFAULT '');
    """)
    col(c, "clients", "panel_id", "INTEGER DEFAULT 0")
    col(c, "clients", "created_at", "INTEGER DEFAULT 0")
    col(c, "admins", "volume", "REAL DEFAULT 0")
    col(c, "bulk_traffic_orders", "telegram_error", "TEXT DEFAULT ''")
    # v13 stored Telegram failures in reject_reason of pending orders; move them to the dedicated column.
    c.execute("UPDATE bulk_traffic_orders SET telegram_error=reject_reason, reject_reason='' WHERE status='pending' AND reject_reason LIKE 'خطای ارسال تلگرام:%' AND COALESCE(telegram_error,'')=''")
    col(c, "admins", "created_at", "INTEGER")
    col(c, "admins", "last_login", "INTEGER")
    col(c, "panels", "token", "TEXT DEFAULT ''")
    col(c, "clients", "inbounds", "TEXT")
    col(c, "panels", "sub_url", "TEXT DEFAULT ''")
    col(c, "panels", "host", "TEXT DEFAULT ''")
    col(c, "clients", "sub_id", "TEXT")
    col(c, "clients", "sub_token", "TEXT")
    col(c, "admin_usage_ledger", "inbound_id", "INTEGER DEFAULT 0")
    col(c, "admin_usage_ledger", "billable_gb", "REAL DEFAULT 0")
    c.execute("UPDATE admin_usage_ledger SET billable_gb=COALESCE(charged_gb,0)+COALESCE(unfunded_gb,0) WHERE billable_gb=0 AND (COALESCE(charged_gb,0)+COALESCE(unfunded_gb,0))>0")
    c.execute("CREATE INDEX IF NOT EXISTS ix_clients_sub ON clients(sub_token)")
    for r in c.execute("SELECT email FROM clients WHERE sub_token IS NULL OR sub_token=''").fetchall():
        c.execute("UPDATE clients SET sub_token=? WHERE email=?", (secrets.token_urlsafe(16), r["email"]))
    col(c, "admins", "allowed", "TEXT")
    col(c, "admins", "can_set_client_coef", "INTEGER NOT NULL DEFAULT 0")
    col(c, "admins", "account_type", "TEXT NOT NULL DEFAULT 'admin'")
    col(c, "admins", "permissions", "TEXT NOT NULL DEFAULT '{}'")
    for r in c.execute("SELECT id,pw FROM panels").fetchall():
        if not r["pw"].startswith("enc:"):
            c.execute("UPDATE panels SET pw=? WHERE id=?", (enc(r["pw"]), r["id"]))
    ps = c.execute("SELECT id FROM panels").fetchall()
    if len(ps) == 1:
        c.execute("UPDATE clients SET panel_id=? WHERE panel_id=0", (ps[0]["id"],))


migrations.run(DB)
migrations.heal_schema(DB)
with db() as c:
    col(c, "admins", "session_epoch", "INTEGER NOT NULL DEFAULT 0")


def storage_report():
    """Read-only diagnosis of which database is open and whether its secrets open with SECRET_KEY."""
    out = dict(db_path=DB, db_existed_at_start=_DB_EXISTED_AT_START, panels=0, admins=0, clients=0,
               schema_version=0, panel_credentials_ok=None, panel_credentials_failed=[])
    with db() as c:
        out["panels"] = c.execute("SELECT COUNT(*) FROM panels").fetchone()[0]
        out["admins"] = c.execute("SELECT COUNT(*) FROM admins").fetchone()[0]
        out["clients"] = c.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
        out["schema_version"] = migrations.current_version(c)
        rows = c.execute("SELECT id,pw,token FROM panels").fetchall()
    bad = []
    for r in rows:
        for fld in ("pw", "token"):
            v = r[fld] or ""
            if v.startswith("enc:"):
                try:
                    dec(v)
                except XErr:
                    bad.append(dict(panel_id=r["id"], field=fld))
    out["panel_credentials_ok"] = (not bad) if rows else None
    out["panel_credentials_failed"] = bad
    return out


try:
    _sr = storage_report()
    log.info("storage: db=%s panels=%d admins=%d clients=%d schema=v%d credentials_ok=%s",
             _sr["db_path"], _sr["panels"], _sr["admins"], _sr["clients"], _sr["schema_version"],
             _sr["panel_credentials_ok"])
    if _sr["panel_credentials_ok"] is False:
        log.critical("SECRET_KEY does not match the key that encrypted the stored panel credentials "
                     "(%d fields). The panel rows are intact but cannot connect. Set the ORIGINAL SECRET_KEY "
                     "from the old server's .env (never replace it with .env.example).", len(_sr["panel_credentials_failed"]))
    if not os.getenv("SECRET_KEY"):
        log.warning("SECRET_KEY is not set in the environment; using the auto-generated %s. "
                    "A migrated database requires the ORIGINAL key.", os.path.join(HERE, ".secret_key"))
except Exception:  # diagnostics must never block startup
    log.exception("storage diagnostics failed")


def audit(action, target="", ok=True, detail=""):
    """Append an audit row. `detail` must be a short, secret-free summary of the change."""
    u = session.get("u") or {}
    with db() as c:
        c.execute("INSERT INTO audit(ts,actor,action,target,ip,outcome,request_id,detail) VALUES(?,?,?,?,?,?,?,?)",
                  (int(time.time()), u.get("name", "-"), action, str(target)[:200], request.remote_addr,
                   1 if ok else 0, g.get("rid", ""), str(detail)[:500]))


def _sync_diagnostic(action, target, detail, ok=False, actor="system"):
    """Persist a concise, secret-free sync diagnostic in the owner's visible Audit log."""
    try:
        payload = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False, default=str)
        with db() as c:
            c.execute("INSERT INTO audit(ts,actor,action,target,ip,outcome,request_id,detail) VALUES(?,?,?,?,?,?,?,?)",
                      (int(time.time()), str(actor or "system")[:80], "sync_diagnostic:" + str(action)[:80],
                       str(target)[:200], "", 1 if ok else 0, "", payload[:1800]))
    except Exception:
        log.exception("could not persist sync diagnostic action=%s target=%s", action, target)


def panel_row(pid):
    with db() as c:
        r = c.execute("SELECT * FROM panels WHERE id=?", (pid,)).fetchone()
    return dict(r) if r else None


def resolve_panel(v):
    """Accept a panel id, a numeric string, or a panel name; fall back to the only panel."""
    with db() as c:
        rows = [dict(x) for x in c.execute("SELECT * FROM panels ORDER BY id").fetchall()]
    if isinstance(v, dict):
        v = v.get("id", v.get("name"))
    sv = str(v if v is not None else "").strip()
    if sv:
        for r in rows:
            if str(r["id"]) == sv:
                return r
        for r in rows:
            if str(r["name"]).strip().casefold() == sv.casefold():
                return r
    if len(rows) == 1 and not sv:
        return rows[0]
    return None


def first_panel():
    with db() as c:
        r = c.execute("SELECT * FROM panels ORDER BY id LIMIT 1").fetchone()
    return dict(r) if r else None


SESS, IBC, MODE, CLC = {}, {}, {}, {}
ONLC = {}  # short-lived cache for live online status
ONLERR = {}  # sanitized diagnostics for latest online API failure
_LOCK = threading.RLock()
_PLOCKS = {}


def _plock(pid):
    with _LOCK:
        return _PLOCKS.setdefault(pid, threading.RLock())


def _sig(p):
    return (p["url"], p["username"], p["pw"], p.get("token") or "", int(p.get("verify") or 0))


def _clear(p):
    if not p or not p.get("id"):
        return
    pid = p["id"]
    ent = SESS.get(pid)
    for d in (SESS, IBC, CLC, ONLC, ONLERR):      # MODE stays: it only changes when 3x-ui is upgraded, and re-probing = full list download
        d.pop(pid, None)
    _snap_dirty(pid)
    if ent:
        try:
            ent[0].close()
        except Exception:
            pass


SYNC = None


def _snap_dirty(pid):
    if SYNC is not None:
        SYNC.invalidate(pid)


def _snap_forget(pid):
    if SYNC is not None:
        SYNC.forget(pid)


def classify(e):
    t = str(e).lower()
    if isinstance(e, requests.exceptions.SSLError):
        return tls_message(e)
    if isinstance(e, (requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout)):
        return "Timeout: پنل پاسخ نداد (فایروال/پورت/آدرس اشتباه)"
    if any(k in t for k in ("name or service", "getaddrinfo", "nodename", "failed to resolve", "name resolution")):
        return "خطای DNS: نام دامنه پیدا نشد"
    if "refused" in t:
        return "اتصال رد شد (Connection refused)"
    return "اتصال به پنل برقرار نشد"


def _transient(e):
    """خطای شبکه‌ای که با یک اتصال تازه معمولاً درست می‌شود (مثلاً سوکت keep-alive مرده)."""
    return is_transient(e)


def _new_session(p):
    s = PanelSession()
    s.verify = bool(p.get("verify"))
    return s


def _try_net(fn):
    """یک بار تلاش مجدد برای خطاهای گذرای شبکه؛ بقیه به XErr تبدیل می‌شوند."""
    for k in (0, 1):
        try:
            return fn()
        except requests.RequestException as e:
            if k == 0 and _transient(e):
                time.sleep(0.4)
                continue
            raise XErr(classify(e))


def _store(p, ent):
    if p.get("id"):
        SESS[p["id"]] = ent
    return ent


def _probe_token(p):
    s = _new_session(p)
    s.headers["Authorization"] = "Bearer " + p["token"]
    hd = {"Connection": "close"}
    # Probe with a tiny endpoint: the old probe downloaded the FULL inbound list with a 15s limit,
    # so on a big panel every (re)login failed with "Timeout" and took every request down with it.
    r = _try_net(lambda: s.get(p["url"] + "/panel/api/server/status", timeout=(8, 15), allow_redirects=False, headers=hd))
    if r.status_code in (404, 405):
        r = _try_net(lambda: s.get(p["url"] + "/panel/api/inbounds/list", timeout=(8, 75), allow_redirects=False, headers=hd))
    if r.status_code in (301, 302, 307, 308):
        raise XErr(f"پنل ریدایرکت می‌کند به «{r.headers.get('Location', '?')}»")
    if r.status_code in (401, 403):
        raise XErr("API Token نامعتبر است")
    if r.status_code == 404:
        raise XErr("مسیر API پیدا نشد؛ Web Base Path را بررسی کنید")
    try:
        ok = r.json().get("success")
    except ValueError:
        raise XErr("پاسخ پنل JSON نیست")
    if not ok:
        raise XErr("API Token پذیرفته نشد")
    return _store(p, [s, time.time(), _sig(p)])


def _login(p, totp=None):
    if p.get("token"):
        return _probe_token(p)
    s = _new_session(p)
    data = {"username": p["username"], "password": p["pw"]}
    if totp:
        data["twoFactorCode"] = str(totp).strip()
    r = _try_net(lambda: s.post(p["url"] + "/login", data=data, timeout=(10, 25), allow_redirects=False,
                                headers={"Connection": "close"}))
    if r.status_code in (301, 302, 307, 308):
        raise XErr("پنل ریدایرکت می‌کند؛ آدرس را با پروتکل درست (http/https) و Web Base Path بررسی کنید")
    if r.status_code == 404:
        raise XErr("مسیر ورود پیدا نشد؛ Web Base Path را بررسی کنید")
    try:
        j = r.json()
    except ValueError:
        raise XErr("پاسخ پنل JSON نیست")
    if not j.get("success"):
        raise XErr("ورود 3x-ui ناموفق: نام کاربری/رمز اشتباه یا 2FA" +
                   (f" ({str(j.get('msg'))[:80]})" if j.get("msg") else ""))
    return _store(p, [s, time.time(), _sig(p)])


_AUTH_LIKE = (301, 302, 303, 307, 308, 401, 403, 404)


_LIST_LOCKS = {}


def _list_lock(pid):
    with _LOCK:
        return _LIST_LOCKS.setdefault(pid, threading.Lock())


def _is_big_path(path):
    return path.rstrip("/").endswith(("/list", "/onlines"))


def _xui_read_timeout(path, method="GET"):
    """Read timeout (s). Full list endpoints on big panels are slow (75s); writes can be slow too
    because 3x-ui may hot-reload xray inside the request (60s); single reads fail fast (25s)."""
    try:
        big = float(os.environ.get("XUI_LIST_TIMEOUT", "75"))
        small = float(os.environ.get("XUI_READ_TIMEOUT", "25"))
        write = float(os.environ.get("XUI_WRITE_TIMEOUT", "60"))
    except ValueError:
        big, small, write = 75.0, 25.0, 60.0
    if _is_big_path(path):
        return big
    return write if str(method).upper() not in ("GET", "HEAD") else small


_WRITING = {}


def _write_begin(pid):
    with _LOCK:
        _WRITING[pid] = _WRITING.get(pid, 0) + 1


def _write_end(pid):
    with _LOCK:
        n = _WRITING.get(pid, 0) - 1
        if n > 0:
            _WRITING[pid] = n
        else:
            _WRITING.pop(pid, None)
    _WRITE_DONE[pid] = time.monotonic()


_WRITE_DONE = {}


def _wait_writes_quiet(pid, max_wait=25.0):
    """Background syncs/usage polls step aside while a user's create/edit is being written, and for a
    couple of seconds after it: they used to download the entire panel in parallel with the write."""
    end = time.monotonic() + max_wait
    while time.monotonic() < end:
        with _LOCK:
            busy = _WRITING.get(pid, 0) > 0
        if not busy and time.monotonic() - _WRITE_DONE.get(pid, 0) > 2.0:
            return
        time.sleep(0.5)


class _NoLock:
    def __enter__(self): return self
    def __exit__(self, *a): return False


class _PanelListGate:
    """At most one full-list download per panel at a time: UI requests, the background sync and
    edits used to pile identical heavy downloads onto the same 3x-ui, which then answered
    everything (including the user's edit) too slowly -> 'panel did not respond'."""
    def __init__(self, pid): self.lk = _list_lock(pid); self.got = False
    def __enter__(self): self.got = self.lk.acquire(timeout=80); return self
    def __exit__(self, *a):
        if self.got: self.lk.release()
        return False


def xui(p, method, path, **kw):
    """درخواست به 3x-ui با نشست کش‌شده. اگر نشست مرده یا سوکت keep-alive خراب بود،
    خودکار با ورود/اتصال تازه تکرار می‌شود تا کاربر مجبور به «بار دوم زدن» نباشد.

    هر درخواست اتصال تازه می‌گیرد (Connection: close): سوکت‌های keep-alive که فایروال/NAT/Cloudflare
    بی‌صدا قطع کرده بودند تا آخر timeout بدون پاسخ می‌ماندند. همچنین timeout یک درخواست دیگر
    نشست مشترک را نمی‌بندد (قبلاً یک timeout روی لیست بزرگ، ویرایش‌های هم‌زمان را هم خراب می‌کرد)."""
    if str(p.get("ptype") or "xui").strip().lower() != "xui":
        raise XErr(f"«{p.get('name')}»: این عملیات فقط روی پنل‌های 3x-ui تعریف شده است")
    p = dict(p, pw=dec(p["pw"]), token=dec(p["token"]) if p.get("token") else "")
    pid, force = p["id"], False
    hdrs = dict(kw.pop("headers", None) or {})
    hdrs.setdefault("Connection", "close")
    _ro = kw.pop("_read_timeout", None)
    read_to = float(_ro) if _ro else _xui_read_timeout(path, method)
    gate = _PanelListGate(pid) if (_is_big_path(path) and str(method).upper() == "GET") else _NoLock()
    for attempt in range(3):
        with _plock(pid):
            ent = SESS.get(pid)
            fresh = force or not ent or time.time() - ent[1] > 900 or ent[2] != _sig(p)
            if fresh:
                ent = _login(p)
        t0 = time.time()
        is_write = str(method).upper() not in ("GET", "HEAD")
        if is_write:
            _write_begin(pid)
        try:
            with gate:
                r = ent[0].request(method, p["url"] + path, timeout=(10, read_to), allow_redirects=False,
                                   headers=hdrs, **kw)
        except requests.RequestException as e:
            timed_out = isinstance(e, (requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout))
            if not timed_out:
                with _plock(pid):
                    if SESS.get(pid) is ent:
                        SESS.pop(pid, None)       # بستن نشست مشترک ممنوع: درخواست‌های هم‌زمان دیگر هنوز از آن استفاده می‌کنند
            if _transient(e) and attempt < 2:
                time.sleep(0.4 * (attempt + 1))
                force = True
                continue
            msg = classify(e)
            if timed_out:
                msg += f" [{str(method).upper()} {path.split('?')[0][:70]} بعد از {time.time() - t0:.0f} ثانیه]"
            raise XErr(f"«{p['name']}»: " + msg)
        finally:
            if is_write:
                _write_end(pid)
        if r.status_code in _AUTH_LIKE:
            if not fresh and attempt < 2:      # احتمالاً نشست منقضی شده؛ یک‌بار ورود تازه
                force = True
                continue
            if r.status_code == 404:
                raise XNotFound(f"مسیر API «{path}» پیدا نشد")
            if r.status_code in (401, 403):
                raise XErr(f"دسترسی به پنل رد شد (HTTP {r.status_code}) — نام کاربری/رمز یا API Token را بررسی کنید")
            raise XErr("پنل ریدایرکت می‌کند؛ آدرس (http↔https) یا Web Base Path را بررسی کنید")
        return r
    raise XErr(f"«{p['name']}»: پاسخ پایدار از پنل نگرفتیم")


def jx(r):
    try:
        return r.json()
    except ValueError:
        raise XErr("پاسخ غیر JSON از 3x-ui")


def _settings_clients(i):
    s = i.get("settings")
    if isinstance(s, str):
        try:
            s = json.loads(s or "{}")
        except ValueError:
            return []
    if not isinstance(s, dict):
        return []
    cl = s.get("clients")
    return cl if isinstance(cl, list) else []


def modern(p):
    """آیا 3x-ui از API جدید کلاینت‌ها (/panel/api/clients/*) پشتیبانی می‌کند؟"""
    pid = p["id"]
    if pid in MODE:
        return MODE[pid]
    st = _MODERN.get(pid)                      # the background sync already probed it: no extra full-list download
    if st and st[0] in ("ok", "unsupported") and time.time() - st[1] < 3600:
        MODE[pid] = (st[0] == "ok")
        return MODE[pid]
    try:
        r = xui(p, "GET", "/panel/api/clients/list")
        try:
            ok = bool(r.ok and r.json().get("success"))
        except ValueError:
            ok = False
    except XNotFound:
        ok = False
    MODE[pid] = ok          # خطای شبکه (XErr) کش نمی‌شود؛ فقط پاسخ قطعی
    return ok


def clist(p):
    t, d = CLC.get(p["id"], (0, None))
    if d is not None and time.time() - t < 15:
        return d
    r = xui(p, "GET", "/panel/api/clients/list")
    if r.status_code >= 400:
        raise XErr(f"«{p['name']}»: clients/list ناموفق (HTTP {r.status_code})")
    j = jx(r)
    if isinstance(j, dict) and j.get("success") is False:
        raise XErr(f"«{p['name']}»: clients/list ناموفق: {str(j.get('msg') or '')[:120]}")
    d, skipped = panelsync.parse_modern_clients(j.get("obj") if isinstance(j, dict) else None)
    if skipped:
        log.warning("panel %s: %s rows in clients/list had no usable email", p["id"], skipped)
    CLC[p["id"]] = (time.time(), d)
    return d


def inbounds(p, fresh=False):
    t, d = IBC.get(p["id"], (0, None))
    if not fresh and d is not None and time.time() - t < 15:
        return d
    r = xui(p, "GET", "/panel/api/inbounds/list")
    if r.status_code >= 400:
        raise XErr(f"«{p['name']}»: دریافت اینباندها ناموفق (HTTP {r.status_code})")
    j = jx(r)
    if isinstance(j, dict) and j.get("success") is False:
        raise XErr(f"«{p['name']}»: API اینباندها ناموفق: {str(j.get('msg') or '')[:120]}")
    d = panelsync.as_list(j.get("obj") if isinstance(j, dict) else None)
    IBC[p["id"]] = (time.time(), d)
    return d


def ib_disabled(i):
    """اینباندی که در پنل اصلی (3x-ui) خاموش شده است."""
    if not isinstance(i, dict):
        return False
    v = i.get("enable", True)
    return v is False or (not isinstance(v, bool) and str(v).strip().lower() in ("0", "false", "off", "no"))


FAILS = {}


def blocked(*keys):
    now = time.time()
    for k in keys:
        n, t0 = FAILS.get(k, (0, 0))
        if now - t0 >= 300:
            FAILS.pop(k, None)
        elif n >= 5:
            return True
    return False


def fail(*keys):
    for k in keys:
        n, t0 = FAILS.get(k, (0, time.time()))
        FAILS[k] = (n + 1, t0)


def pwv(h):
    return h[-16:]


def _is_bcrypt(h):
    return str(h or "").startswith(("$2a$", "$2b$", "$2y$"))


def _pw_ok(h, p):
    """werkzeug hashes + bcrypt hashes imported from HMPanel backups."""
    h = str(h or "")
    if _is_bcrypt(h):
        try:
            import bcrypt
            return bcrypt.checkpw(str(p).encode()[:72], h.encode())
        except Exception:
            return False
    try:
        return check_password_hash(h, p)
    except Exception:
        return False


def role_defaults():
    """Owner-configured per-role defaults (Settings -> Role capabilities)."""
    try:
        v = json.loads(_setting_get("role_permissions", "{}") or "{}")
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def effective_policy_for(account_type, stored_json):
    try:
        stored = json.loads(stored_json or "{}") if isinstance(stored_json, str) or stored_json is None else dict(stored_json)
    except Exception:
        stored = {}
    return core.effective_policy(account_type, stored, role_defaults())


def has_perm(key):
    """True for the owner; for admins/managers the resolved flag cached by @auth()."""
    perms = g.get("perms")
    return True if perms is None else bool(perms.get(key, False))


def limit_of(key):
    """0 == unlimited (always 0 for the owner)."""
    return int((g.get("limits") or {}).get(key, 0) or 0)


def deny(perm, msg=None):
    return jsonify(error=msg or "این قابلیت برای حساب شما فعال نیست", permission=perm), 403


def auth(owner=False):
    def deco(f):
        @functools.wraps(f)
        def w(*a, **k):
            u = session.get("u")
            if not u:
                r401 = jsonify(error="نیاز به ورود", code="auth_required",
                               hint="ربات‌ها باید کلید API را در هدر X-API-Key یا Authorization: Bearer بفرستند (نه نام‌کاربری/رمز).")
                r401.status_code = 401
                r401.headers["WWW-Authenticate"] = 'Bearer realm="AMPanel API"'
                return r401
            g.perms = None; g.limits = {}  # owner: unrestricted
            if u["role"] == "admin":
                with db() as c:
                    r = c.execute("SELECT active,pw,account_type,permissions,username,session_epoch FROM admins WHERE id=?", (u["id"],)).fetchone()
                if (not r or not r["active"] or u.get("v") != pwv(r["pw"]) or
                        (not g.get("is_bot") and u.get("epoch", 0) != r["session_epoch"])):
                    session.clear()
                    return jsonify(error="نشست منقضی شد"), 401
                if owner:
                    return jsonify(error="دسترسی ندارید"), 403
                # Refresh the actor name and role after owner changes; never use
                # stale names for audit logs or daily creation limits.
                if u.get("name") != r["username"] or u.get("account_type") != r["account_type"]:
                    session["u"] = dict(u, name=r["username"], account_type=r["account_type"])
                # Fine-grained RBAC: catalog default -> owner's role defaults -> account overrides.
                # Resolved once per request and cached on `g` for field-level checks in handlers.
                g.perms, g.limits = effective_policy_for(r["account_type"], r["permissions"])
                perm = core.permission_for(f.__name__)
                if perm and not g.perms.get(perm, False):
                    return jsonify(error="این قابلیت برای حساب شما فعال نیست", permission=perm), 403
            elif u["role"] != "owner":
                session.clear()
                return jsonify(error="دسترسی ندارید"), 403
            return f(*a, **k)
        return w
    return deco


_TOKEN_TOUCH = {}


# مسیرهای سازگار با 3x-ui که رباتِ متصل به AMPanel صدا می‌زند (پیاده‌سازی: بخش «سازگاری 3x-ui»).
_XUI_COMPAT_ROUTES = (
    ("GET", r"/panel/api/clients/list", {"clients_read", "client_management"}),
    ("GET", r"/panel/api/clients/get/[^/]+", {"clients_read", "client_management"}),
    ("GET", r"/panel/api/inbounds/getClientTraffics/[^/]+", {"clients_read", "client_management"}),
    ("POST", r"/panel/api/clients/add", {"client_management"}),
    ("POST", r"/panel/api/clients/update/[^/]+", {"client_management"}),
    ("POST", r"/panel/api/clients/del/[^/]+", {"client_management"}),
    ("POST", r"/panel/api/inbounds/addClient", {"client_management"}),
    ("POST", r"/panel/api/inbounds/updateClient/[^/]+", {"client_management"}),
    ("POST", r"/panel/api/inbounds/\d+/delClient/[^/]+", {"client_management"}),
    ("POST", r"/panel/api/inbounds/\d+/delClientByEmail/[^/]+", {"client_management"}),
)


def _xui_compat_perms(method, path):
    for m, rx, perms in _XUI_COMPAT_ROUTES:
        if m == method and re.fullmatch(rx, path):
            return perms
    return None


def _bot_scope_ok(method, path):
    """Panel-issued API tokens may only use the endpoints a sales bot needs."""
    if path in ("/api/me", "/api/bot/ping", "/api/panels/lite", "/api/inbounds", "/api/admin-usage", "/api/online-clients",
                "/panel/api/inbounds/list"):
        return method == "GET"
    if path == "/api/clients":
        return method in ("GET", "POST")
    m = re.fullmatch(r"/api/clients/([^/]+)(?:/(sub/reset|sub|configs|qr))?", path)
    if m:
        sub = m.group(2)
        if sub is None:
            return method in ("PUT", "DELETE")
        return method == ("POST" if sub == "sub/reset" else "GET")
    return _xui_compat_perms(method, path) is not None


@app.before_request
def _request_id():
    """Correlation id for logs, audit rows and error responses (client-supplied ids are ignored)."""
    g.rid = secrets.token_hex(8)


# حداقل مجوزِ لازم (هرکدام کافی است) برای endpointهای قدیمیِ ربات وقتی با کلید API جدید (amp_…) فراخوانی می‌شوند.
_LEGACY_ANY = ("full_access",)


def _legacy_needed_perms(method, path):
    """مجوزهای قابل‌قبول برای یک endpoint ربات؛ None یعنی هر کلید معتبر کافی است (ping/me)."""
    if path in ("/api/me", "/api/bot/ping"):
        return None
    if path == "/api/panels/lite":
        return {"system_read", "clients_read", "client_management", "inbound_read"}
    if path in ("/api/inbounds", "/panel/api/inbounds/list"):
        return {"inbound_read", "client_management", "clients_read"}
    if path == "/api/admin-usage":
        return {"admin_read", "statistics", "traffic_management"}
    if path == "/api/online-clients":
        return {"clients_read", "statistics"}
    if path == "/api/clients":
        return {"clients_read"} if method == "GET" else {"client_management"}
    m = re.fullmatch(r"/api/clients/([^/]+)(?:/(sub/reset|sub|configs|qr))?", path)
    if m:
        sub = m.group(2)
        if sub is None or sub == "sub/reset":
            return {"client_management"}
        return {"clients_read", "client_management"}
    xp = _xui_compat_perms(method, path)
    if xp is not None:
        return xp
    return {"__none__"}


def _api_auth_error(code, message, status=401, hint=""):
    """پاسخ استاندارد خطای احراز هویت API (قابل‌فهم برای ربات‌ها و انسان‌ها)."""
    body = {"ok": False, "error": message, "code": code}
    if hint:
        body["hint"] = hint
    r = jsonify(body)
    r.status_code = status
    if status == 401:
        r.headers["WWW-Authenticate"] = 'Bearer realm="AMPanel API"'
    return r


_KEY_HINT = ("برای اتصال ربات از «تنظیمات ← API» یک کلید بسازید و آن را در هدر "
             "X-API-Key یا Authorization: Bearer <API_KEY> بفرستید. API نام‌کاربری/رمز پنل را نمی‌خواهد.")


def _amp_key_legacy_auth(k, digest):
    """احراز هویت کلید API جدید (amp_…) روی endpointهای ربات. None = موفق، در غیر این صورت پاسخ خطا."""
    now = int(time.time())
    with db() as c:
        row = c.execute("""SELECT id,name,key_prefix,owner_admin_id,permissions,expires_at,is_active,rate_limit,created_by
                           FROM api_keys WHERE key_hash=?""", (digest,)).fetchone()
        if not row:
            return False
        if not row["is_active"]:
            return _api_auth_error("api_key_revoked", "این کلید API غیرفعال یا باطل شده است", hint=_KEY_HINT)
        if row["expires_at"] and int(row["expires_at"]) <= now:
            return _api_auth_error("api_key_expired", "این کلید API منقضی شده است", hint=_KEY_HINT)
        admin = None
        if int(row["owner_admin_id"] or 0):
            admin = c.execute("SELECT id,username,pw,active,account_type,permissions FROM admins WHERE id=?",
                              (int(row["owner_admin_id"]),)).fetchone()
            if not admin or not admin["active"]:
                return _api_auth_error("api_key_owner_unavailable", "حساب مرتبط با این کلید API غیرفعال یا حذف شده است")
        self_cap = 0
        if admin and str(row["created_by"] or "").startswith("self:"):
            # Keys an admin made for themselves live only as long as the owner allows that admin to have API access.
            p_, l_ = effective_policy_for(admin["account_type"], admin["permissions"])
            if not p_.get("manage_own_api_keys"):
                return _api_auth_error("api_disabled", "مالک دسترسی API این حساب را غیرفعال کرده است", 403)
            self_cap = int(l_.get("api_rate_limit_cap") or 0)
        try:
            perms = json.loads(row["permissions"] or "[]")
            perms = perms if isinstance(perms, list) else []
        except Exception:
            perms = []
        # از اینجا به بعد کلید معتبر است؛ حتی درخواست‌های ردشده در گزارش کلید ثبت شوند.
        g.legacy_key_id = row["id"]
        g.legacy_key_name = row["name"]
        g.legacy_key_perms = perms
        g.legacy_started = time.time()
        where = f"{request.method} {request.path}"
        if not _bot_scope_ok(request.method, request.path):
            return _api_auth_error("api_key_scope",
                                   f"این مسیر برای کلید API مجاز نیست: {where}", 403,
                                   hint="ربات باید از endpointهای مستند (تنظیمات ← API و ربات ← مستندات) یا /api/v1 استفاده کند.")
        need = _legacy_needed_perms(request.method, request.path)
        if need is not None and "full_access" not in perms and not (need & set(perms)):
            return _api_auth_error("permission_denied",
                                   f"مجوز لازم برای {where}: " + " یا ".join(sorted(need)), 403,
                                   hint="در تنظیمات ← API و ربات، کلید را ویرایش کنید یا با پریست «ربات فروش» کلید جدید بسازید.")
        limit = max(1, min(int(row["rate_limit"] or 120), 10000))
        if self_cap: limit = min(limit, self_cap)
        window = now - (now % 60)
        c.execute("""INSERT INTO api_rate_windows(key_id,window_start,request_count) VALUES(?,?,1)
                     ON CONFLICT(key_id,window_start) DO UPDATE SET request_count=request_count+1""",
                  (row["id"], window))
        count = c.execute("SELECT request_count FROM api_rate_windows WHERE key_id=? AND window_start=?",
                          (row["id"], window)).fetchone()[0]
        if count > limit:
            return _api_auth_error("rate_limited", "تعداد درخواست‌ها از سقف مجاز کلید بیشتر شد", 429)
        c.execute("UPDATE api_keys SET last_used_at=?,last_used_ip=? WHERE id=?",
                  (now, (request.remote_addr or "")[:64], row["id"]))
    session.clear()
    if admin:
        session["u"] = {"role": "admin", "id": admin["id"], "name": admin["username"],
                        "v": pwv(admin["pw"]), "account_type": admin["account_type"]}
    else:
        session["u"] = {"role": "owner", "name": "api:" + row["name"]}
    g.is_bot = True
    g.legacy_key_id = row["id"]
    g.legacy_key_name = row["name"]
    g.legacy_key_perms = perms
    g.legacy_started = time.time()
    return None


@app.after_request
def _log_legacy_key_request(r):
    kid = g.get("legacy_key_id")
    if kid:
        try:
            with db() as c:
                c.execute("""INSERT INTO api_request_logs(api_key_id,created_at,method,path,status_code,ip,request_id,duration_ms)
                             VALUES(?,?,?,?,?,?,?,?)""",
                          (kid, int(time.time()), request.method, request.path[:240], int(r.status_code),
                           (request.remote_addr or "")[:64], g.get("rid", "")[:64],
                           max(0, int((time.time() - g.get("legacy_started", time.time())) * 1000))))
        except Exception:
            pass
    return r


@app.before_request
def bot_key_auth():
    """Sales-bot access: `X-API-Key: <key>` or `Authorization: Bearer <key>`.
    - BOT_API_KEY from .env  → full owner access (legacy behaviour).
    - key created in Settings → API (amp_…) → scoped by its permissions/expiry/rate-limit.
    - old panel token (xpt_…) → owner identity but limited to the bot endpoints."""
    if request.path.startswith(("/api/v1/", "/api/stablevpn/v1/")):
        return None  # Versioned API keys are authenticated by the api_v1 blueprint.
    k = request.headers.get("X-API-Key", "").strip()
    if not k:
        a = request.headers.get("Authorization", "")
        if a[:7].lower() == "bearer ":
            k = a[7:].strip()
        elif a[:6].lower() == "basic ":
            # ربات‌هایی که نام‌کاربری/رمز می‌فرستند: پنل با رمز مالک/ادمین برای API کار نمی‌کند؛ پیام شفاف بدهیم.
            return _api_auth_error("basic_auth_unsupported",
                                   "ورود با نام‌کاربری و رمز برای API پشتیبانی نمی‌شود", hint=_KEY_HINT)
    if not k:
        return None
    if BOT_API_KEY and len(BOT_API_KEY) >= 24 and secrets.compare_digest(k.encode(), BOT_API_KEY.encode()):
        session.clear()
        session["u"] = {"role": "owner", "name": "sales-bot"}
        g.is_bot = True
        return None
    h = hashlib.sha256(k.encode()).hexdigest()
    with db() as c:
        t = c.execute("SELECT id,name,enabled FROM api_tokens WHERE hash=?", (h,)).fetchone()
    if not t:
        res = _amp_key_legacy_auth(k, h)
        if res is None:
            return None
        if res is False:
            return _api_auth_error("api_key_invalid", "کلید API نامعتبر است", hint=_KEY_HINT)
        return res
    if not t["enabled"]:
        return _api_auth_error("api_key_revoked", "این توکن غیرفعال شده است", hint=_KEY_HINT)
    if not _bot_scope_ok(request.method, request.path):
        return jsonify(error="این توکن به این بخش دسترسی ندارد"), 403
    session.clear()
    session["u"] = {"role": "owner", "name": "bot:" + t["name"]}
    g.is_bot = True
    now = int(time.time())
    if now - _TOKEN_TOUCH.get(t["id"], 0) > 60:
        _TOKEN_TOUCH[t["id"]] = now
        with db() as c:
            c.execute("UPDATE api_tokens SET last_used=? WHERE id=?", (now, t["id"]))
    return None


@app.before_request
def csrf():
    if request.path.startswith("/api/stablevpn/v1/"):
        return None  # cookie-less bearer API (StableVPN app)
    if request.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.path == "/api/restore/upload" and (request.content_type or "").startswith("multipart/form-data"):
            o = request.headers.get("Origin")
            if o and urlparse(o).netloc != request.host:
                return jsonify(error="مبدأ غیرمجاز"), 403
            return None
        if request.path == "/api/bulk-traffic" and request.method == "POST" and (request.content_type or "").startswith("multipart/form-data"):
            # Receipt upload (FormData). Same-origin proof is mandatory: Origin, else Referer, else Fetch-Metadata.
            o = request.headers.get("Origin") or request.headers.get("Referer")
            if o:
                same = urlparse(o).netloc == request.host
            else:
                same = request.headers.get("Sec-Fetch-Site", "") in ("same-origin", "none")
            if not same:
                return jsonify(error="مبدأ غیرمجاز"), 403
            return None
        if not (request.content_type or "").startswith("application/json"):
            return jsonify(error="درخواست نامعتبر"), 400
        o = request.headers.get("Origin")
        if o and urlparse(o).netloc != request.host:
            return jsonify(error="مبدأ غیرمجاز"), 403


@app.after_request
def hdr(r):
    r.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                      "Referrer-Policy": "same-origin",
                      "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
                      "Cross-Origin-Opener-Policy": "same-origin",
                      "X-Request-ID": g.get("rid", "")})
    if app.config.get("SESSION_COOKIE_SECURE"):
        r.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    return _maybe_gzip(r)


def _maybe_gzip(r):
    """gzip برای JSON/HTML بزرگ (لیست کاربران، داشبورد...). بدون nginx هم حجم انتقال چند برابر کمتر می‌شود."""
    try:
        if (r.direct_passthrough or r.status_code < 200 or r.status_code in (204, 304) or "Content-Encoding" in r.headers
                or "gzip" not in (request.headers.get("Accept-Encoding") or "").lower()):
            return r
        mt = (r.mimetype or "").lower()
        if not (mt.startswith("text/") or mt in ("application/json", "application/javascript")):
            return r
        data = r.get_data()
        if len(data) < 1024:
            return r
        r.set_data(gzip.compress(data, 5))
        r.headers["Content-Encoding"] = "gzip"
        r.headers.add("Vary", "Accept-Encoding")
    except Exception:           # فشرده‌سازی هرگز نباید پاسخ را خراب کند
        pass
    return r


@app.errorhandler(Exception)
def on_err(e):
    if isinstance(e, HTTPException):
        return jsonify(error=e.description), e.code
    if isinstance(e, XErr):
        return jsonify(error=str(e)), 502
    log.exception("unhandled error (request %s)", g.get("rid", "-"))
    return jsonify(error="خطای داخلی سرور", request_id=g.get("rid", "")), 500


_INDEX_CACHE = {}


@app.get("/")
def index():
    # A fresh, unauthenticated entry must require credentials; clearing an existing
    # session here would also log out a logged-in user who reloads the Dashboard
    # (or clicks the brand) and force a new login. Only reset when nobody is
    # signed in, so the SPA can re-hydrate an active session via /api/me.
    if not session.get("u"):
        session.clear()
    path = os.path.join(HERE, "index.html")
    mt = os.path.getmtime(path)
    ent = _INDEX_CACHE.get(path)
    if not ent or ent[0] != mt:                      # فایل ۸۵۰KB فقط یک‌بار خوانده و فشرده می‌شود
        with open(path, "rb") as _f:
            raw = _f.read()
        ent = (mt, raw, gzip.compress(raw, 6), '"' + hashlib.sha1(raw).hexdigest()[:20] + '"')
        _INDEX_CACHE[path] = ent
    if request.headers.get("If-None-Match") == ent[3]:
        resp = Response(status=304)
    else:
        use_gz = "gzip" in (request.headers.get("Accept-Encoding") or "").lower()
        resp = Response(ent[2] if use_gz else ent[1], mimetype="text/html")
        if use_gz:
            resp.headers["Content-Encoding"] = "gzip"
        resp.headers["Vary"] = "Accept-Encoding"
    resp.headers["ETag"] = ent[3]
    resp.headers["Cache-Control"] = "no-cache"
    return resp


_PANEL_PAGE_SLUGS = {
    "overview", "monitoring", "clients", "admins", "panels",
    "trafficHistory", "bulkTraffic", "sales", "dataHealth", "settings",
}


@app.get("/<path:panel_page>")
def panel_page(panel_page):
    """Serve the SPA for known client-side routes without resetting login sessions."""
    slug = (panel_page or "").strip("/")
    if slug not in _PANEL_PAGE_SLUGS:
        abort(404)
    path = os.path.join(HERE, "index.html")
    mt = os.path.getmtime(path)
    ent = _INDEX_CACHE.get(path)
    if not ent or ent[0] != mt:
        with open(path, "rb") as _f:
            raw = _f.read()
        ent = (mt, raw, gzip.compress(raw, 6), '"' + hashlib.sha1(raw).hexdigest()[:20] + '"')
        _INDEX_CACHE[path] = ent
    if request.headers.get("If-None-Match") == ent[3]:
        resp = Response(status=304)
    else:
        use_gz = "gzip" in (request.headers.get("Accept-Encoding") or "").lower()
        resp = Response(ent[2] if use_gz else ent[1], mimetype="text/html")
        if use_gz:
            resp.headers["Content-Encoding"] = "gzip"
        resp.headers["Vary"] = "Accept-Encoding"
    resp.headers["ETag"] = ent[3]
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.post("/api/login")
def login():
    ip, d = request.remote_addr, request.get_json(silent=True) or {}
    u, p = str(d.get("username", "")).strip(), str(d.get("password", ""))
    keys = (f"ip:{ip}", f"u:{u.lower()}")
    if blocked(*keys):
        return jsonify(error="تلاش ناموفق زیاد؛ ۵ دقیقه بعد امتحان کنید"), 429
    ok_owner = secrets.compare_digest(u.encode(), OWNER_USER.encode()) and \
        secrets.compare_digest(p.encode(), OWNER_PASS.encode())
    with db() as c:
        r = c.execute("SELECT * FROM admins WHERE username=?", (u,)).fetchone()
    ok_admin = bool(r) and bool(r["active"]) and _pw_ok(r["pw"], p)
    subject = "owner" if ok_owner else "admin:%s" % r["id"] if ok_admin and u != OWNER_USER else None
    second = totp2fa.check_login(subject, d.get("code")) if subject else None
    if second:
        if second == "totp_invalid":
            fail(*keys)
            with db() as c:
                c.execute("INSERT INTO audit(ts,actor,action,target,ip,outcome,request_id) VALUES(?,?,?,?,?,0,?)",
                          (int(time.time()), u[:60], "login_failed", "2fa", ip, g.get("rid", "")))
        msg = "کد تأیید اشتباه است" if second == "totp_invalid" else "کد ورود دومرحله‌ای را وارد کنید"
        return jsonify(error=msg, code=second), 401
    if ok_owner:
        session.clear(); session.permanent = False
        session["u"] = {"role": "owner", "name": u}
    elif ok_admin and u != OWNER_USER:
        if _is_bcrypt(r["pw"]):  # رمز واردشده از HMPanel → هش داخلی پنل (فقط یک‌بار، با رمز درست)
            newh = generate_password_hash(p)
            with db() as c:
                c.execute("UPDATE admins SET pw=? WHERE id=?", (newh, r["id"]))
            r = dict(r, pw=newh)
        session.clear(); session.permanent = False
        session["u"] = {"role": "admin", "id": r["id"], "name": u, "v": pwv(r["pw"]), "epoch": int(r["session_epoch"] or 0), "account_type": r["account_type"]}
        with db() as c:
            c.execute("UPDATE admins SET last_login=? WHERE id=?", (int(time.time()), r["id"]))
    else:
        fail(*keys)
        with db() as c:
            c.execute("INSERT INTO audit(ts,actor,action,target,ip,outcome,request_id) VALUES(?,?,?,?,?,0,?)",
                      (int(time.time()), u[:60], "login_failed", "", ip, g.get("rid", "")))
        return jsonify(error="نام کاربری یا رمز اشتباه است"), 401
    for k in keys:
        FAILS.pop(k, None)
    audit("login")
    return jsonify(ok=1)


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=1)


@app.get("/api/me")
@auth()
def me():
    u = session["u"]
    out = dict(role=u["role"], name=u["name"], volume=0, sold=0, consumed=0, max_clients=0, n=0, coef=1, can_set_client_coef=False, account_type="owner" if u["role"] == "owner" else u.get("account_type", "admin"), permissions={})
    if u["role"] == "admin":
        with db() as c:
            r = c.execute("""SELECT volume,max_clients,coef,can_set_client_coef,account_type,permissions,
                (SELECT COALESCE(SUM(charged_gb),0) FROM admin_usage_ledger WHERE admin_id=a.id) sold,
                (SELECT COALESCE(SUM(charged_gb+unfunded_gb),0) FROM admin_usage_ledger WHERE admin_id=a.id) consumed,
                (SELECT COUNT(*) FROM clients WHERE admin_id=a.id) n FROM admins a WHERE id=?""",
                          (u["id"],)).fetchone()
        out.update(dict(r))
        # The owner's admin-level coefficient is an internal billing setting.
        # Admins without per-client coefficient permission must not be able to
        # inspect that value through /api/me (the value remains intact in DB
        # and is still applied server-side for usage accounting).
        if not bool(out.get("can_set_client_coef")):
            out["coef"] = 1
        stored = out.get("permissions") or "{}"
        try:
            parsed = json.loads(stored)
        except (TypeError, ValueError):
            parsed = {}
        out["inherits_role"] = not bool(parsed)
        out["permissions"], out["limits"] = effective_policy_for(out.get("account_type"), stored)
    else:
        out["permissions"], out["limits"] = {k: True for k in core.PERMISSION_KEYS}, {}
    return jsonify(out)


@app.post("/api/me/password")
@auth()
def me_pw():
    u, d = session["u"], request.get_json(silent=True) or {}
    if u["role"] != "admin":
        return jsonify(error="رمز مالک از OWNER_PASS تغییر می‌کند"), 400
    new = str(d.get("new") or "")
    with db() as c:
        r = c.execute("SELECT pw FROM admins WHERE id=?", (u["id"],)).fetchone()
        if not _pw_ok(r["pw"], str(d.get("old") or "")):
            return jsonify(error="رمز فعلی اشتباه"), 400
        pw_error = password_policy_error(new)
        if pw_error:
            return jsonify(error=pw_error), 400
        h = generate_password_hash(new)
        c.execute("UPDATE admins SET pw=? WHERE id=?", (h, u["id"]))
    session["u"] = dict(u, v=pwv(h))
    audit("password_change")
    return jsonify(ok=1)


def panel_pub(r, n=0):
    enabled_value = r["enabled"] if "enabled" in r.keys() else 1
    # SQLite legacy databases may contain textual "0"/"false" values; bool("0")
    # is True in Python, so normalize explicitly before exposing panel state.
    enabled = str(enabled_value).strip().lower() not in ("", "0", "false", "off", "no", "none")
    return dict(id=r["id"], name=r["name"], url=r["url"], username=r["username"],
                verify=bool(r["verify"]), token=bool(r["token"]),
                sub_url=r["sub_url"] or "", host=r["host"] or "", n=n,
                ptype=str(r["ptype"] or "xui"), enabled=enabled,
                last_ok_at=int(r["last_ok_at"] or 0) if "last_ok_at" in r.keys() else 0,
                last_error=str(r["last_error"] or "") if "last_error" in r.keys() else "")


@app.get("/api/panels")
@auth(owner=True)
def panels_list():
    with db() as c:
        rows = c.execute("""SELECT p.*, (SELECT COUNT(*) FROM clients WHERE panel_id=p.id) n
                            FROM panels p ORDER BY p.id""").fetchall()
    out = []
    with db() as c:
        held = {int(r[0]): int(r[1]) for r in c.execute(
            "SELECT panel_id,COUNT(*) FROM panel_disabled_clients GROUP BY panel_id")}
    for r in rows:
        x = panel_pub(r, r["n"])
        j = PANEL_TOGGLE.get(int(r["id"])) or {}
        x["held_users"] = held.get(int(r["id"]), 0)
        x["toggle"] = dict(running=bool(j.get("running")), mode=j.get("mode", ""), total=int(j.get("total", 0)),
                           done=int(j.get("done", 0)), failed=int(j.get("failed", 0)), error=j.get("error", ""))
        out.append(x)
    return jsonify(out)


@app.get("/api/panels/lite")
@auth()
def panels_lite():
    """Panel picker feed.  Admins only see the panels their allowance grants
    (``admins.allowed``); None = unrestricted -> every enabled panel."""
    with db() as c:
        rows = c.execute("SELECT id,name,ptype,enabled FROM panels ORDER BY id").fetchall()
    out = [dict(r) for r in rows]
    if session["u"]["role"] != "owner":
        allowed = _admin_allowed_raw(session["u"]["id"])
        if allowed is not None:
            pids = {int(k.split(":", 1)[0]) for k in allowed}
            out = [x for x in out if int(x["id"]) in pids]
        out = [x for x in out if int(x.get("enabled", 1))]
    return jsonify(out)


@app.get("/api/panels/my")
@auth()
def panels_my():
    """Panel Connections / Panel Health for the current account: the panels this
    admin may actually use, with connection status from the background syncs."""
    with db() as c:
        rows = c.execute("SELECT id,name,ptype,enabled,last_ok_at,last_error FROM panels ORDER BY id").fetchall()
    panels = [dict(r) for r in rows]
    if session["u"]["role"] != "owner":
        allowed = _admin_allowed_raw(session["u"]["id"])
        if allowed is not None:
            pids = {int(k.split(":", 1)[0]) for k in allowed}
            panels = [x for x in panels if int(x["id"]) in pids]
        panels = [x for x in panels if int(x.get("enabled", 1))]
    out = []
    for p in panels:
        pid = int(p["id"])
        snap = SYNC.get(pid) or {}
        out.append(dict(id=pid, name=p["name"], ptype=str(p.get("ptype") or "xui"),
                        enabled=int(p.get("enabled", 1)),
                        last_ok_at=int(p.get("last_ok_at") or 0),
                        last_error=str(p.get("last_error") or "")[:200],
                        sync_status=str(snap.get("status") or "unknown"),
                        sync_error=str(snap.get("error") or "")[:200],
                        synced_at=int(snap.get("last_sync") or 0)))
    return jsonify(out)


def _norm_panel_key(u):
    """Comparison key: scheme/host case and trailing slashes do not make a panel 'different'."""
    pr = urlparse(str(u or "").strip())
    return (pr.scheme.lower(), (pr.hostname or "").lower(), pr.port or 0, pr.path.rstrip("/"))


def _find_panel_by_url(url, conn=None):
    key = _norm_panel_key(url)
    def scan(c):
        for r in c.execute("SELECT id,name,url FROM panels ORDER BY id").fetchall():
            if _norm_panel_key(r["url"]) == key:
                return dict(r)
        return None
    if conn is not None:
        return scan(conn)
    with db() as c:
        return scan(c)


@app.get("/api/storage-check")
@auth(owner=True)
def storage_check():
    return jsonify(storage_report())


@app.post("/api/panels")
@auth(owner=True)
def panels_add():
    try:
        return _panels_add_impl()
    except Exception as e:      # never show a bare «internal error»: log the traceback, return the cause
        log.exception("panels_add failed")
        return jsonify(error=f"ثبت پنل با خطا مواجه شد ({type(e).__name__}): {str(e)[:200]}"), 500


def _panels_add_impl():
    d = request.get_json(silent=True) or {}
    url = norm_url(d.get("url"), d.get("port"), d.get("base_path"))
    user, pw = str(d.get("username") or "").strip(), str(d.get("password") or "")
    tok = str(d.get("api_token") or "").strip()
    if not url:
        return jsonify(error="آدرس پنل نامعتبر"), 400
    if not tok and (not user or not pw):
        return jsonify(error="API Token یا نام کاربری+رمز لازم است"), 400
    try:
        ptype = _providers.normalize_ptype(d.get("ptype"), default="xui")
    except _providers.PanelProviderError as e:
        return jsonify(error=str(e)), 400
    name = str(d.get("name") or "").strip() or urlparse(url).hostname
    sub_url = norm_sub(d.get("sub_url"))
    if d.get("sub_url") and not sub_url:
        return jsonify(error="آدرس ساب نامعتبر"), 400
    # Reject a repeated URL before performing network login; this prevents accidental duplicate rows.
    existing = _find_panel_by_url(url)
    if existing:
        return jsonify(error=f"این پنل از قبل با نام «{existing['name']}» (ID: {existing['id']}) ثبت شده است. "
                             "برای اصلاح رمز/توکن یا آدرس، همان پنل را ویرایش کنید؛ اگر در فهرست دیده نمی‌شود، "
                             "DB_PATH یا بارگذاری فهرست را بررسی کنید.",
                       existing_id=existing["id"]), 409
    host = norm_host(d.get("host"))
    bad = netguard.check_url(url) or (netguard.check_url(sub_url) if sub_url else None)
    if bad:
        audit("panel_add", urlparse(url).hostname or "", ok=False, detail="url rejected: " + bad)
        return jsonify(error="آدرس مجاز نیست: " + bad), 400

    enabled = 0 if d.get("enabled") in (False, 0, "0", "false", "off") else 1
    p = dict(id=None, name=name, url=url, username=user, pw=pw, token=tok,
             verify=int(bool(d.get("verify", True))), ptype=ptype, enabled=enabled)
    ent = None
    if ptype == "pasarguard":
        try:
            health = _providers.get_provider(dict(p)).test_connection()
        except _providers.PanelProviderError as e:
            audit("panel_add", urlparse(url).hostname or "", ok=False, detail=str(e)[:200])
            return jsonify(error=f"اتصال پاسارگارد برقرار نشد: {e}"), 502
        except Exception as e:
            return jsonify(error=f"اتصال پاسارگارد برقرار نشد: {type(e).__name__}"), 502
        # test_connection may have corrected the address (e.g. «/dashboard» removed)
        url = health.get("base_url") or url
        p["url"] = url
    else:
        ent = _login(p, d.get("totp"))
    # Serialize the final check + insert to prevent simultaneous duplicate submissions.
    with _LOCK:
        with db() as c:
            existing = _find_panel_by_url(url, c)
            if existing:
                return jsonify(error=f"این پنل هم‌زمان با نام «{existing['name']}» ثبت شده است (ID: {existing['id']})",
                               existing_id=existing["id"]), 409
            cur = c.execute("INSERT INTO panels(name,url,username,pw,verify,token,sub_url,host,ptype,enabled) VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (name, url, user, enc(pw), p["verify"], enc(tok) if tok else "", sub_url, host, ptype, enabled))
            pid = cur.lastrowid
            if c.execute("SELECT COUNT(*) FROM panels").fetchone()[0] == 1:
                c.execute("UPDATE clients SET panel_id=? WHERE panel_id=0", (pid,))
            for admin in c.execute("SELECT id,username FROM admins").fetchall():
                ensure_admin_group_mapping(c, admin["id"], pid, admin["username"])
    _clear(dict(p, id=pid))
    if ent:
        SESS[pid] = ent         # نشستِ تأییدشده (حتی با 2FA) تا ۱۵ دقیقه دوباره استفاده می‌شود
    if ptype == "pasarguard":
        with db() as c:
            c.execute("UPDATE panels SET last_ok_at=? WHERE id=?", (int(health.get("checked_at") or time.time()), pid))
    audit("panel_add", f"{url} ({ptype})")
    if _setting_get("mp_auto_merge", "0") == "1":
        _mp_merge_start()
    return jsonify(ok=1, id=pid)


@app.put("/api/panels/<int:i>")
@auth(owner=True)
def panels_edit(i):
    p = panel_row(i)
    if not p:
        return jsonify(error="پنل پیدا نشد"), 404
    d = request.get_json(force=True, silent=True)
    if not isinstance(d, dict):
        d = {}
    new = dict(p, pw=dec(p["pw"]), token=dec(p["token"]) if p.get("token") else "")
    # Panel type can only change while nothing is bound to this panel (users would break).
    if "ptype" in d:
        try:
            new_ptype = _providers.normalize_ptype(d.get("ptype"), default="xui")
        except _providers.PanelProviderError as e:
            return jsonify(error=str(e)), 400
        if new_ptype != str(p.get("ptype") or "xui"):
            with db() as c:
                ncl = c.execute("SELECT COUNT(*) FROM clients WHERE panel_id=?", (i,)).fetchone()[0]
            if ncl:
                return jsonify(error=f"تغییر نوع پنل با {ncl} کاربر متصل ممکن نیست؛ ابتدا کاربران این پنل را منتقل یا حذف کنید"), 400
            new["ptype"] = new_ptype
    if "enabled" in d:
        # Normalize both JSON booleans and legacy/string form values.  Do not
        # rely on tuple membership: values can arrive as "False" from clients.
        enabled_value = d.get("enabled")
        enabled_text = str(enabled_value).strip().lower()
        new["enabled"] = 0 if enabled_value is False or enabled_text in ("", "0", "false", "off", "no", "none") else 1
    if d.get("api_token"):
        new["token"] = str(d["api_token"]).strip()
    elif d.get("clear_token"):
        if not (new["username"] and new["pw"]):
            return jsonify(error="برای حذف توکن، نام کاربری و رمز 3x-ui را وارد کنید"), 400
        new["token"] = ""
    if "name" in d:
        new["name"] = str(d["name"]).strip() or p["name"]
    if "url" in d:
        new["url"] = norm_url(d["url"], d.get("port"), d.get("base_path"))
        if not new["url"]:
            return jsonify(error="آدرس پنل معتبر نیست"), 400
    if d.get("username"):
        new["username"] = str(d["username"]).strip()
    if d.get("password"):
        new["pw"] = str(d["password"])
    if "verify" in d:
        new["verify"] = int(bool(d["verify"]))
    if "sub_url" in d:
        new["sub_url"] = norm_sub(d["sub_url"])
    if "host" in d:
        new["host"] = norm_host(d["host"])
    if new["url"] != p["url"] or (new.get("sub_url") or "") != (p.get("sub_url") or ""):
        bad = netguard.check_url(new["url"]) or (netguard.check_url(new["sub_url"]) if new.get("sub_url") else None)
        if bad:
            audit("panel_edit", i, ok=False, detail="url rejected: " + bad)
            return jsonify(error="آدرس مجاز نیست: " + bad), 400
    ent = None
    health_ok_at = None
    creds_changed = _sig(new) != _sig(dict(p, pw=dec(p["pw"]), token=dec(p["token"]) if p.get("token") else ""))
    url_or_type_changed = new["url"] != p["url"] or new.get("ptype") != p.get("ptype")
    if str(new.get("ptype") or "xui") == "pasarguard":
        if creds_changed or url_or_type_changed:
            try:
                health = _providers.get_provider(dict(new, id=None)).test_connection()
                health_ok_at = int(health.get("checked_at") or time.time())
                new["url"] = health.get("base_url") or new["url"]
            except _providers.PanelProviderError as e:
                return jsonify(error=f"اعتبارسنجی پاسارگارد ناموفق: {e}"), 502
    else:
        if creds_changed or url_or_type_changed:
            ent = _login(dict(new, id=None), d.get("totp"))
    with db() as c:
        c.execute("UPDATE panels SET name=?,url=?,username=?,pw=?,verify=?,token=?,sub_url=?,host=?,ptype=?,enabled=? WHERE id=?",
                  (new["name"], new["url"], new["username"], enc(new["pw"]), new["verify"],
                   enc(new["token"]) if new["token"] else "", new.get("sub_url") or "", new.get("host") or "",
                   str(new.get("ptype") or "xui"), int(new.get("enabled", 1)), i))
        if health_ok_at:
            c.execute("UPDATE panels SET last_ok_at=? WHERE id=?", (health_ok_at, i))
    _clear(dict(new, id=i))
    _snap_forget(i)
    if ent:
        SESS[i] = ent
    # Keep an explicit enable/disable request authoritative after cache/snapshot
    # invalidation. The value is persisted again after those hooks complete.
    if "enabled" in d:
        with db() as c:
            c.execute("UPDATE panels SET enabled=? WHERE id=?", (int(new["enabled"]), i))
    audit("panel_edit", i)
    return jsonify(ok=1, enabled=int(new.get("enabled", 1)), request_fields=sorted(d.keys()))


def _panel_is_on(pid):
    with db() as c:
        r = c.execute("SELECT enabled FROM panels WHERE id=?", (int(pid),)).fetchone()
    return bool(r and int(r["enabled"] if r["enabled"] is not None else 1))


PANEL_TOGGLE = {}            # panel_id -> وضعیت آخرین عملیات خاموش/روشن (برای نمایش در UI)
_PANEL_TOGGLE_LOCK = threading.Lock()


def _panel_toggle_targets(pid):
    """(email, remote_id) of every user that lives on this panel."""
    out = {}
    with db() as c:
        for r in c.execute("SELECT email,remote_id FROM client_panel_bindings WHERE panel_id=?", (pid,)):
            out[str(r["email"])] = str(r["remote_id"] or "")
        for r in c.execute("SELECT email,uid FROM clients WHERE panel_id=?", (pid,)):
            out.setdefault(str(r["email"]), str(r["uid"] or ""))
    return out


def _panel_toggle_worker(pid, turn_on):
    st = PANEL_TOGGLE[pid]
    try:
        prov = PM.provider(pid)
        if turn_on:
            with db() as c:
                todo = [(str(r["email"]), str(r["remote_id"] or "")) for r in c.execute(
                    "SELECT email,remote_id FROM panel_disabled_clients WHERE panel_id=?", (pid,))]
                # کاربری که به‌خاطر اعتبار ادمین غیرفعال شده، با روشن شدن پنل فعال نمی‌شود
                credit_off = {str(r["email"]) for r in c.execute(
                    "SELECT email FROM admin_credit_disabled_clients WHERE panel_id=?", (pid,))}
            st["total"] = len(todo)
            for email, rid in todo:
                try:
                    if email not in credit_off:
                        prov.set_enabled(email, rid, enabled=True)
                    with db() as c:
                        c.execute("DELETE FROM panel_disabled_clients WHERE panel_id=? AND email=?", (pid, email))
                    st["done"] += 1
                except _PPNotFound:
                    with db() as c:
                        c.execute("DELETE FROM panel_disabled_clients WHERE panel_id=? AND email=?", (pid, email))
                    st["done"] += 1
                except Exception as e:
                    st["failed"] += 1
                    log.warning("panel enable: user=%s panel=%s error=%s", email, pid, str(e)[:160])
        else:
            targets = _panel_toggle_targets(pid)
            with db() as c:
                mine = {str(r["email"]) for r in c.execute(
                    "SELECT email FROM panel_disabled_clients WHERE panel_id=?", (pid,))}
            snap = (SYNC.get(pid) or {}).get("clients") or {}
            st["total"] = len(targets)
            for email, rid in targets.items():
                if email in mine:
                    st["done"] += 1
                    continue
                try:
                    cur = snap.get(email.casefold())
                    if cur is not None:
                        was_on = bool(cur.get("enable", True))
                    else:
                        ru = prov.get_user(email, rid)
                        if ru is None:
                            st["done"] += 1
                            continue
                        stt = str(ru.get("status") or "active").lower()
                        was_on = bool(ru.get("enabled", stt not in ("disabled", "disable", "inactive")))
                    if was_on:                # کاربری که از قبل دستی غیرفعال بوده، به نام ما ثبت نمی‌شود
                        prov.set_enabled(email, rid, enabled=False)
                        with db() as c:
                            c.execute("INSERT OR REPLACE INTO panel_disabled_clients(panel_id,email,remote_id,disabled_at) VALUES(?,?,?,?)",
                                      (pid, email, rid, int(time.time())))
                    st["done"] += 1
                except Exception as e:
                    st["failed"] += 1
                    log.warning("panel disable: user=%s panel=%s error=%s", email, pid, str(e)[:160])
    except Exception as e:
        st["error"] = str(e)[:200]
        log.warning("panel toggle failed panel=%s on=%s error=%s", pid, turn_on, str(e)[:200])
    finally:
        st["running"] = False
        st["finished_at"] = int(time.time())
        _snap_forget(pid)


@app.post("/api/panels/<int:i>/toggle")
@auth(owner=True)
def panels_toggle(i):
    """خاموش/روشن کردن پنل (3x-ui یا پاسارگارد).

    خاموش: پنل از لینک ساب همه کاربران حذف می‌شود و همه کاربران همان پنل روی خود پنل
    غیرفعال می‌شوند. روشن: فقط کاربرانی که خودِ این قابلیت غیرفعال کرده بود دوباره فعال می‌شوند.
    """
    p = panel_row(i)
    if not p:
        return jsonify(error="پنل پیدا نشد"), 404
    d = request.get_json(silent=True) or {}
    turn_on = d.get("enabled") not in (False, 0, "0", "false", "off")
    with _PANEL_TOGGLE_LOCK:
        if (PANEL_TOGGLE.get(i) or {}).get("running"):
            return jsonify(error="عملیات قبلی این پنل هنوز در حال اجراست"), 409
        with db() as c:
            c.execute("UPDATE panels SET enabled=? WHERE id=?", (1 if turn_on else 0, i))
        PANEL_TOGGLE[i] = dict(running=True, mode="on" if turn_on else "off", total=0, done=0,
                               failed=0, error="", started_at=int(time.time()), finished_at=0)
        threading.Thread(target=_panel_toggle_worker, args=(i, turn_on), daemon=True,
                         name=f"panel-toggle-{i}").start()
    audit("panel_enable" if turn_on else "panel_disable", i)
    return jsonify(ok=1, enabled=turn_on, started=True)


@app.get("/api/panels/<int:i>/toggle-status")
@auth(owner=True)
def panels_toggle_status(i):
    st = dict(PANEL_TOGGLE.get(i) or {})
    with db() as c:
        st["pending_users"] = c.execute("SELECT COUNT(*) FROM panel_disabled_clients WHERE panel_id=?", (i,)).fetchone()[0]
    return jsonify(st)




@app.delete("/api/panels/<int:i>")
@auth(owner=True)
def panels_del(i):
    with db() as c:
        c.execute("DELETE FROM clients WHERE panel_id=?", (i,))
        c.execute("DELETE FROM panels WHERE id=?", (i,))
        c.execute("DELETE FROM panel_traffic_base WHERE panel_id=?", (i,))
        c.execute("DELETE FROM panel_traffic_state WHERE panel_id=?", (i,))
        # multi-provider bookkeeping for this panel
        for t in ("panel_resources", "client_panel_bindings", "client_resource_bindings",
                  "client_usage_snapshots"):
            try:
                c.execute(f"DELETE FROM {t} WHERE panel_id=?", (i,))
            except sqlite3.OperationalError:
                pass  # table only exists after migration 17
    _clear(dict(id=i))
    _snap_forget(i)
    audit("panel_delete", i)
    return jsonify(ok=1)


@app.post("/api/panels/<int:i>/ping")
@auth()
def panels_ping(i):
    """Check DNS + TCP reachability of a configured panel without changing it.
    Admins need the «manage_panels» grant (RBAC catalog); owner always allowed."""
    p = panel_row(i)
    if not p:
        return jsonify(error="پنل پیدا نشد"), 404
    raw = str(p.get("url") or "").strip()
    parsed = urlparse(raw if "://" in raw else "https://" + raw)
    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if not host:
        return jsonify(ok=0, error="آدرس پنل معتبر نیست"), 400
    started = time.monotonic()
    try:
        addresses = sorted({x[4][0] for x in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})
    except Exception as e:
        audit("panel_ping", str(i), ok=False, detail="DNS: " + str(e)[:250])
        return jsonify(ok=0, host=host, port=port, dns_ok=False, tcp_ok=False, error="DNS: " + str(e)[:250]), 200
    try:
        with socket.create_connection((host, port), timeout=4):
            elapsed = round((time.monotonic() - started) * 1000, 1)
        audit("panel_ping", str(i), ok=True, detail=f"TCP {host}:{port} {elapsed}ms")
        return jsonify(ok=1, host=host, port=port, dns_ok=True, tcp_ok=True,
                       addresses=addresses, latency_ms=elapsed, checked_at=int(time.time()))
    except Exception as e:
        audit("panel_ping", str(i), ok=False, detail="TCP: " + str(e)[:250])
        return jsonify(ok=0, host=host, port=port, dns_ok=True, tcp_ok=False,
                       addresses=addresses, error="TCP: " + str(e)[:250], checked_at=int(time.time()))


@app.post("/api/panels/<int:i>/test")
@auth()
def panels_test(i):
    """Full connection test (auth + resource listing). Admins need «manage_panels»."""
    p = panel_row(i)
    if not p:
        return jsonify(error="پنل پیدا نشد"), 404
    if str(p.get("ptype") or "xui").strip().lower() == "pasarguard":
        dp = _decrypted_panel(i)
        try:
            prov = _providers.get_provider(dp)
            health = prov.test_connection()
            if health.get("groups_restricted"):
                resources = []      # role-limited admin: connection OK, groups not readable
            else:
                resources, _saw = prov.list_resources(fresh=True)
        except _providers.PanelProviderError as e:
            audit("panel_test", i, ok=False, detail=str(e)[:200])
            return jsonify(ok=0, error=str(e), checked_at=int(time.time())), 200
        with db() as c:
            c.execute("UPDATE panels SET last_ok_at=? WHERE id=?", (int(health.get("checked_at") or time.time()), i))
        audit("panel_test", i, detail=f"pasarguard groups={len(resources)}")
        return jsonify(ok=1, groups=len(resources), latency_ms=health.get("latency_ms"),
                       mode="pasarguard", checked_at=int(time.time()))
    _clear(p)
    ibs = inbounds(p, fresh=True)
    mod = modern(p)
    ncl = len(remote_clients(p, fresh=False))
    return jsonify(ok=1, inbounds=len(ibs), clients=ncl, mode="modern" if mod else "legacy",
                   checked_at=int(time.time()))


@app.get("/api/panels/<int:i>/resources")
@auth()
def panel_resources_list(i):
    """Normalized inbound/group list of one panel, permission-scoped.

    Owner: everything that is not disabled on the remote side.
    Admin: only the resources granted by admins.allowed ("pid:inbound" for 3x-ui,
    "pid:g<gid>" for PasarGuard groups).
    """
    u = session["u"]
    p = panel_row(i)
    if not p:
        return jsonify(error="پنل پیدا نشد"), 404
    if u["role"] != "owner":
        with db() as c:
            ar = c.execute("SELECT active,allowed FROM admins WHERE id=?", (u["id"],)).fetchone()
        if not ar or not ar["active"]:
            return jsonify(error="حساب ادمین فعال نیست"), 403
        if ar["allowed"] is not None:
            try:
                allowed = set(json.loads(ar["allowed"] or "[]"))
            except (TypeError, ValueError):
                allowed = set()
            if not allowed:
                return jsonify([])
    ptype = str(p.get("ptype") or "xui").strip().lower()
    try:
        dp = _decrypted_panel(i)
        resources, _saw = _providers.get_provider(dp).list_resources(fresh=True)
    except _providers.PanelProviderError as e:
        return jsonify(error=str(e)), 502
    except Exception as e:
        return jsonify(error=f"{type(e).__name__}: {str(e)[:160]}"), 502
    out = []
    for r in resources:
        if not r["enabled"]:
            continue
        if u["role"] != "owner" and ar["allowed"] is not None:
            key = f"{i}:g{r['rid']}" if r["rtype"] == "group" else f"{i}:{r['rid']}"
            if key not in allowed:
                continue
        out.append(dict(panel_id=i, ptype=ptype, rtype=r["rtype"], rid=r["rid"], name=r["name"],
                        protocol=r["protocol"], port=r["port"], enabled=True))
    with db() as c:
        now = int(time.time())
        for r in resources:
            c.execute("""INSERT INTO panel_resources(panel_id,rtype,rid,name,protocol,port,enabled,updated_at)
                         VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(panel_id,rtype,rid) DO UPDATE SET
                         name=excluded.name,protocol=excluded.protocol,port=excluded.port,
                         enabled=excluded.enabled,updated_at=excluded.updated_at""",
                      (i, r["rtype"], r["rid"], r["name"], r["protocol"], r["port"],
                       1 if r["enabled"] else 0, now))
    return jsonify(out)


@app.post("/api/panels/<int:i>/resources/refresh")
@auth()
def panel_resources_refresh(i):
    p = panel_row(i)
    if not p:
        return jsonify(error="پنل پیدا نشد"), 404
    dp = _decrypted_panel(i)
    try:
        resources, _saw = _providers.get_provider(dp).list_resources(fresh=True)
    except _providers.PanelProviderError as e:
        return jsonify(error=str(e)), 502
    except Exception as e:
        return jsonify(error=f"{type(e).__name__}: {str(e)[:160]}"), 502
    now = int(time.time())
    with db() as c:
        for r in resources:
            c.execute("""INSERT INTO panel_resources(panel_id,rtype,rid,name,protocol,port,enabled,updated_at)
                         VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(panel_id,rtype,rid) DO UPDATE SET
                         name=excluded.name,protocol=excluded.protocol,port=excluded.port,
                         enabled=excluded.enabled,updated_at=excluded.updated_at""",
                      (i, r["rtype"], r["rid"], r["name"], r["protocol"], r["port"],
                       1 if r["enabled"] else 0, now))
    audit("panel_resources_refresh", i, detail=f"{len(resources)} resources")
    return jsonify(ok=1, count=len(resources),
                   resources=[dict(rtype=r["rtype"], rid=r["rid"], name=r["name"], enabled=r["enabled"]) for r in resources])


@app.get("/api/status")
@auth(owner=True)
def status():
    pid = int(num(request.args.get("panel")))
    p = panel_row(pid) if pid else first_panel()
    if not p:
        return jsonify(error="پنلی اضافه نشده"), 400
    errors = []
    for method, path in (("GET", "/panel/api/server/status"), ("POST", "/panel/api/server/status"),
                         ("POST", "/server/status"), ("GET", "/server/status")):
        try:
            r = xui(p, method, path)
            payload = jx(r)
            if r.ok and isinstance(payload, dict) and payload.get("success", True):
                obj = payload.get("obj")
                if isinstance(obj, dict):
                    return jsonify(obj)
                errors.append(f"{method} {path}: پاسخ فاقد obj معتبر است")
            else:
                errors.append(f"{method} {path}: HTTP {r.status_code} / API ناموفق")
        except XNotFound:
            errors.append(f"{method} {path}: مسیر پشتیبانی نمی‌شود")
        except XErr as e:
            errors.append(f"{method} {path}: {str(e)[:160]}")
            if any(k in str(e).lower() for k in ("دسترسی", "timeout", "dns", "ssl", "اتصال رد")):
                break
    log.warning("server status unavailable for panel %s: %s", p.get("id"), " | ".join(errors))
    return jsonify(error="دریافت وضعیت سرور از API این نسخه ناموفق بود", details=errors), 502


# ---- مانیتورینگ ---------------------------------------------------------
# نمونه‌گیر پس‌زمینه: CPU و نرخ شبکه با فاصله‌ی ثابت ۲ ثانیه اندازه‌گیری و کمی هموار می‌شوند؛
# هر درخواست فقط آخرین مقدار را می‌خواند (دیگر با تعداد تب‌ها/درخواست‌ها نمی‌پرد).
_MON = {"cpu": None, "up": None, "down": None, "ts": 0, "ready": False}
_mon_started = False


_TG_MON_STATE = {'cpu': False, 'memory': False, 'xray': None, 'last_service_check': 0, 'last_xray_check': 0, 'nodes': {}, 'last_node_check': 0}


# ---- Node (panel) reachability alerts -------------------------------------------------
# Every connected panel is probed once per NODE_CHECK_INTERVAL seconds. Telegram gets one
# "down" message when a panel stops answering and one "recovered" message when it answers
# again; nothing is repeated while the state stays the same. The last known state is kept
# in settings, so a restart of AMPanel does not announce a panel that is still down again.
# Alerts only: nothing here restarts a panel or a service.
NODE_CHECK_INTERVAL = 180
NODE_PROBE_TIMEOUT = 3


def _node_probe(url):
    """True if the panel's host:port accepts a TCP connection, False if not, None if no host."""
    parsed = urlparse(str(url or "").strip())
    host = parsed.hostname
    if not host:
        return None
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return None
    try:
        with socket.create_connection((host, port), timeout=NODE_PROBE_TIMEOUT):
            return True
    except OSError:
        return False


def _node_state_load():
    try:
        raw = json.loads(_setting_get("node_health_state", "{}") or "{}")
    except ValueError:
        return {}
    return raw if isinstance(raw, dict) else {}


def _node_state_save(states):
    keep = {k: {"down": bool(v.get("down"))} for k, v in states.items()}
    _setting_set({"node_health_state": json.dumps(keep, separators=(",", ":"))})


def _node_health_tick():
    """One pass over all panels. Returns the list of (event, panel_name) that were sent."""
    with db() as conn:
        rows = [dict(r) for r in conn.execute("SELECT id, name, url FROM panels").fetchall()]
    limit = int(num(_setting_get("telegram_failed_checks", "1"), 1, 1, 20))
    states = _TG_MON_STATE.setdefault("nodes", {})
    if not _TG_MON_STATE.get("nodes_loaded"):          # once per process: restore last known state
        _TG_MON_STATE["nodes_loaded"] = True
        for k, v in _node_state_load().items():
            if isinstance(v, dict):
                states.setdefault(k, {"failures": 0, "down": bool(v.get("down"))})
    sent, changed = [], False
    present = set()
    for node in rows:
        key = str(node["id"])
        present.add(key)
        reachable = _node_probe(node.get("url"))
        if reachable is None:
            continue
        name = str(node.get("name") or key)
        st = states.setdefault(key, {"failures": 0, "down": False})
        if reachable:
            st["failures"] = 0
            if st.get("down") is True:
                st["down"] = False
                changed = True
                _telegram_notify_event("nodes_up", "Node recovered: " + name)
                sent.append(("nodes_up", name))
        else:
            st["failures"] = int(st.get("failures") or 0) + 1
            if st["failures"] >= limit and st.get("down") is not True:
                st["down"] = True
                changed = True
                _telegram_notify_event("nodes_down", "Node is unreachable: " + name)
                sent.append(("nodes_down", name))
    for key in list(states):
        if key not in present:          # panel was deleted
            states.pop(key, None)
            changed = True
    if changed:
        _node_state_save(states)
    return sent


def _mon_loop():
    prev = None
    ema = None
    last_persist = 0
    if psutil:
        try:
            psutil.cpu_percent(interval=None)
        except Exception:
            pass
    while True:
        time.sleep(2)
        try:
            if psutil:
                c = psutil.cpu_percent(interval=None)
                ema = c if ema is None else (0.6 * c + 0.4 * ema)
                net = psutil.net_io_counters()
                nowm = time.monotonic()
                if prev:
                    dt = max(nowm - prev[0], 0.001)
                    _MON["up"] = max(0, net.bytes_sent - prev[1]) / dt
                    _MON["down"] = max(0, net.bytes_recv - prev[2]) / dt
                prev = (nowm, net.bytes_sent, net.bytes_recv)
                _MON["cpu"] = round(ema, 1)
                _MON["ts"] = int(time.time())
                _MON["ready"] = True
                # Telegram threshold alerts are edge-triggered to avoid repeated spam.
                try:
                    vm_alert = psutil.virtual_memory()
                    cpu_limit = int(num(_setting_get("telegram_cpu_threshold", "80"), 80, 1, 100))
                    mem_limit = int(num(_setting_get("telegram_memory_threshold", "80"), 80, 1, 100))
                    cpu_high = ema is not None and ema >= cpu_limit
                    mem_high = vm_alert.percent >= mem_limit
                    if cpu_high and not _TG_MON_STATE["cpu"]:
                        _telegram_notify_event("cpu_high", "CPU usage is high: %.1f%% (threshold %d%%)" % (ema, cpu_limit))
                    if mem_high and not _TG_MON_STATE["memory"]:
                        _telegram_notify_event("memory_high", "Memory usage is high: %.1f%% (threshold %d%%)" % (vm_alert.percent, mem_limit))
                    _TG_MON_STATE["cpu"], _TG_MON_STATE["memory"] = cpu_high, mem_high
                    now_service = time.time()
                    if now_service - float(_TG_MON_STATE.get("last_service_check") or 0) >= 30:
                        _TG_MON_STATE["last_service_check"] = now_service
                        xray = botupdate.service_state("x-ui")
                        if xray.get("exists"):
                            active = bool(xray.get("active"))
                            previous = _TG_MON_STATE.get("xray")
                            if previous is True and not active:
                                _telegram_notify_event("xray_crash", "Xray Core service x-ui is no longer active")
                            _TG_MON_STATE["xray"] = active
                    if psutil and now_service - float(_TG_MON_STATE.get("last_xray_check") or 0) >= 10:
                        _TG_MON_STATE["last_xray_check"] = now_service
                        xray_running = False
                        try:
                            for proc in psutil.process_iter(["name", "cmdline"]):
                                pname = (proc.info.get("name") or "").lower()
                                pcmd = " ".join(proc.info.get("cmdline") or []).lower()
                                if pname.startswith("xray") or "/xray" in pcmd or "xray-linux" in pcmd:
                                    xray_running = True; break
                        except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                            pass
                        previous_xray = _TG_MON_STATE.get("xray_process")
                        if previous_xray is True and not xray_running:
                            _telegram_notify_event("xray_crash", "Xray Core process stopped unexpectedly")
                        _TG_MON_STATE["xray_process"] = xray_running
                    if now_service - float(_TG_MON_STATE.get("last_node_check") or 0) >= NODE_CHECK_INTERVAL:
                        _TG_MON_STATE["last_node_check"] = now_service
                        try:
                            _node_health_tick()
                        except Exception:
                            log.exception("node health check failed")
                except Exception:
                    log.debug("Telegram threshold check skipped", exc_info=True)
                # Durable history: sample every 60s (not on every HTTP request) to bound DB writes.
                wall_now = int(time.time())
                sample_ts = (wall_now // 60) * 60  # shared 60-second bucket prevents multi-worker duplicates
                if sample_ts - last_persist >= 60:
                    try:
                        import platform, shutil
                        vm = psutil.virtual_memory()
                        disk = shutil.disk_usage(HERE)
                        boot = psutil.boot_time()
                        with db() as conn:
                            conn.execute("INSERT OR IGNORE INTO server_metrics_history(sampled_at,cpu_percent,ram_percent,ram_total,ram_used,disk_percent,disk_total,disk_used,upload_bps,download_bps,bytes_sent,bytes_recv,uptime_seconds,hostname,os_name,cpu_count,source) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                (sample_ts, _MON["cpu"], vm.percent, vm.total, vm.used,
                                 round(disk.used / max(disk.total, 1) * 100, 2), disk.total, disk.used,
                                 _MON["up"], _MON["down"], net.bytes_sent, net.bytes_recv,
                                 max(0, int(wall_now - boot)), socket.gethostname(), platform.platform(),
                                 psutil.cpu_count(), "psutil"))
                            conn.execute("DELETE FROM server_metrics_history WHERE sampled_at < ?", (wall_now - 30 * 86400,))
                        last_persist = sample_ts
                    except Exception:
                        log.exception("persist host metrics")
        except Exception:
            log.exception("monitor sampler")


def _start_monitor():
    global _mon_started
    if _mon_started or not psutil:
        return
    _mon_started = True
    threading.Thread(target=_mon_loop, daemon=True, name="xp-monitor").start()


def _local_metrics():
    import shutil
    now = int(time.time())
    disk = shutil.disk_usage(HERE)
    if psutil:
        _start_monitor()
        vm = psutil.virtual_memory()
        la = list(os.getloadavg()) if hasattr(os, "getloadavg") else None
        return dict(ok=True, source="local-host", label="AMPanel host", sampled_at=now,
                    cpu_percent=_MON["cpu"], ram_percent=round(vm.percent, 1),
                    ram_total=vm.total, ram_used=vm.total - vm.available, ram_available=vm.available,
                    disk_percent=round(disk.used / max(disk.total, 1) * 100, 1),
                    disk_total=disk.total, disk_free=disk.free,
                    uptime_seconds=int(time.time() - psutil.boot_time()), load_average=la,
                    network_upload_bps=round(_MON["up"], 1) if _MON["up"] is not None else None,
                    network_download_bps=round(_MON["down"], 1) if _MON["down"] is not None else None,
                    monitoring_available=True, server_available=True,
                    health="healthy" if _MON["ready"] else "warming", warming=not _MON["ready"])
    mem = {}
    try:
        for line in open("/proc/meminfo", encoding="ascii"):
            k, v = line.split(":", 1)
            mem[k] = int(v.strip().split()[0]) * 1024
    except (OSError, ValueError):
        pass
    total = mem.get("MemTotal", 0)
    avail = mem.get("MemAvailable", mem.get("MemFree", 0))
    up = None
    try:
        up = int(float(open("/proc/uptime", encoding="ascii").read().split()[0]))
    except (OSError, ValueError, IndexError):
        pass
    return dict(ok=True, source="local-host", label="AMPanel host", sampled_at=now, cpu_percent=None,
                ram_percent=round((total - avail) / total * 100, 1) if total else None,
                ram_total=total or None, ram_used=(total - avail) if total else None, ram_available=avail or None,
                disk_percent=round(disk.used / max(disk.total, 1) * 100, 1), disk_total=disk.total, disk_free=disk.free,
                uptime_seconds=up, load_average=list(os.getloadavg()) if hasattr(os, "getloadavg") else None,
                network_upload_bps=None, network_download_bps=None,
                monitoring_available=False, server_available=True, health="partial",
                note="برای CPU و نرخ شبکه، psutil را نصب کنید (pip install psutil).")


def _f(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _remote_metrics(p):
    """معیارهای واقعی خودِ سرور 3x-ui (همان چیزی که داشبورد خود 3x-ui نشان می‌دهد)."""
    errors = []
    obj = None
    for method, path in (("GET", "/panel/api/server/status"), ("POST", "/panel/api/server/status"),
                         ("POST", "/server/status"), ("GET", "/server/status")):
        try:
            r = xui(p, method, path)
            j = jx(r)
            if r.ok and isinstance(j, dict) and j.get("success", True) and isinstance(j.get("obj"), dict):
                obj = j["obj"]
                break
            errors.append(f"{method} {path}: HTTP {r.status_code}")
        except XNotFound:
            errors.append(f"{method} {path}: 404")
        except XErr as e:
            errors.append(str(e)[:160])
            if any(k in str(e).lower() for k in ("دسترسی", "timeout", "dns", "ssl", "اتصال رد")):
                break
    if obj is None:
        log.warning("remote status unavailable for panel %s: %s", p.get("id"), " | ".join(errors))
        return None, errors
    mem, disk, net = obj.get("mem") or {}, obj.get("disk") or {}, obj.get("netIO") or {}
    swap = obj.get("swap") or obj.get("swapMem") or obj.get("swap_memory") or {}
    if not isinstance(swap, dict): swap = {}
    mt, mc = _f(mem.get("total")), _f(mem.get("current"))
    st, sc = _f(swap.get("total")), _f(swap.get("current"))
    dt, dc = _f(disk.get("total")), _f(disk.get("current"))
    loads = obj.get("loads")
    xr = obj.get("xray") or {}
    return dict(ok=True, source="panel", label=p.get("name"), sampled_at=int(time.time()),
                cpu_percent=round(_f(obj.get("cpu")), 1) if _f(obj.get("cpu")) is not None else None,
                ram_percent=round(mc / mt * 100, 1) if mt else None,
                ram_total=mt, ram_used=mc, ram_available=(mt - mc) if mt and mc is not None else None,
                swap_total=st, swap_used=sc, swap_percent=round(sc / st * 100, 1) if st and sc is not None else None,
                disk_percent=round(dc / dt * 100, 1) if dt else None,
                disk_total=dt, disk_free=(dt - dc) if dt and dc is not None else None,
                uptime_seconds=int(obj["uptime"]) if _f(obj.get("uptime")) is not None else None,
                load_average=[float(x) for x in loads] if isinstance(loads, list) else None,
                network_upload_bps=_f(net.get("up")), network_download_bps=_f(net.get("down")),
                tcp_count=obj.get("tcpCount"), udp_count=obj.get("udpCount"),
                xray_state=xr.get("state"), xray_version=xr.get("version"),
                monitoring_available=True, server_available=True, health="healthy"), errors


_HOST_OVERVIEW_NET_PREV = {}
_HOST_OVERVIEW_NET_LOCK = threading.Lock()


@app.get("/api/server-overview")
@auth()
def server_overview():
    """Return real telemetry for the AMPanel host; never expose process arguments or secrets."""
    _start_monitor()
    import platform
    import socket
    import shutil
    now = int(time.time())
    try:
        if not psutil:
            return jsonify(ok=False, error="psutil is not installed; host telemetry is unavailable"), 503
        vm = psutil.virtual_memory()
        sw = psutil.swap_memory()
        cpu_freq = None
        try:
            f = psutil.cpu_freq()
            if f:
                cpu_freq = {"current_mhz": f.current, "min_mhz": f.min, "max_mhz": f.max}
        except (AttributeError, OSError):
            pass
        disks = []
        for part in psutil.disk_partitions(all=False):
            # read-only images (snap/squashfs, ISO) are always 100% full and would raise false alarms
            if part.fstype in ("squashfs", "iso9660", "udf", "erofs") or "ro" in (part.opts or "").split(","):
                continue
            try:
                u = psutil.disk_usage(part.mountpoint)
                disks.append({"device": part.device, "mountpoint": part.mountpoint,
                              "filesystem": part.fstype, "total": u.total, "used": u.used,
                              "free": u.free, "percent": u.percent})
            except (PermissionError, OSError):
                continue
        counters = psutil.net_io_counters(pernic=True)
        stats = psutil.net_if_stats()
        interfaces = []
        sample_time = time.monotonic()
        with _HOST_OVERVIEW_NET_LOCK:
            previous = _HOST_OVERVIEW_NET_PREV
            for name, c in counters.items():
                st = stats.get(name)
                old = previous.get(name)
                elapsed = sample_time - old["at"] if old else 0
                rx_bps = max(0, c.bytes_recv - old["rx"]) / elapsed if old and elapsed > 0 and c.bytes_recv >= old["rx"] else None
                tx_bps = max(0, c.bytes_sent - old["tx"]) / elapsed if old and elapsed > 0 and c.bytes_sent >= old["tx"] else None
                interfaces.append({"name": name, "is_up": bool(st.isup) if st else None,
                                   "speed_mbps": st.speed if st else None,
                                   "bytes_sent": c.bytes_sent, "bytes_recv": c.bytes_recv,
                                   "upload_bps": tx_bps, "download_bps": rx_bps,
                                   "packets_sent": c.packets_sent, "packets_recv": c.packets_recv,
                                   "errin": c.errin, "errout": c.errout,
                                   "dropin": c.dropin, "dropout": c.dropout})
            _HOST_OVERVIEW_NET_PREV.clear()
            _HOST_OVERVIEW_NET_PREV.update({name: {"at": sample_time, "rx": c.bytes_recv, "tx": c.bytes_sent}
                                            for name, c in counters.items()})
        procs = []
        for proc in psutil.process_iter(["pid", "name", "status", "create_time", "memory_percent"]):
            try:
                info = proc.info
                procs.append({"pid": info.get("pid"), "name": info.get("name"),
                              "status": info.get("status"), "started_at": info.get("create_time"),
                              "memory_percent": round(float(info.get("memory_percent") or 0), 2),
                              "cpu_percent": round(float(proc.cpu_percent(None) or 0), 2)})
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
                continue
        procs.sort(key=lambda x: (x["cpu_percent"], x["memory_percent"]), reverse=True)
        boot = psutil.boot_time()
        uname = platform.uname()
        try:
            load = list(os.getloadavg())
        except (AttributeError, OSError):
            load = None
        cpu_temperature = None
        try:
            sensors = psutil.sensors_temperatures(fahrenheit=False) or {}
            readings = [float(x.current) for group in sensors.values() for x in group
                        if getattr(x, "current", None) is not None]
            cpu_temperature = max(readings) if readings else None
        except (AttributeError, OSError, NotImplementedError, PermissionError):
            cpu_temperature = None
        return jsonify(ok=True, sampled_at=now, hostname=socket.gethostname(),
                       os=platform.system(), os_release=platform.release(), os_version=platform.version(),
                       kernel=uname.release, architecture=platform.machine(),
                       uptime_seconds=max(0, int(now - boot)), current_time=datetime.now().astimezone().isoformat(),
                       cpu_count_logical=psutil.cpu_count(), cpu_count_physical=psutil.cpu_count(logical=False),
                       cpu_model=platform.processor() or platform.machine(), cpu_temperature_c=cpu_temperature,
                       cpu_percent=_MON["cpu"] if _MON["ready"] else psutil.cpu_percent(None), cpu_per_core=psutil.cpu_percent(None, percpu=True),
                       cpu_frequency=cpu_freq, load_average=load,
                       memory={"total": vm.total, "available": vm.available, "used": vm.used,
                               "free": vm.free, "percent": vm.percent},
                       swap={"total": sw.total, "used": sw.used, "free": sw.free, "percent": sw.percent},
                       disks=disks, network=interfaces, processes=procs[:30],
                       process_count=len(procs), monitoring_source="psutil",
                       services=_monitored_services(), connections=_conn_summary(),
                       app=_app_info(), python_version=platform.python_version(),
                       boot_time=int(boot))
    except Exception:
        log.exception("server overview collection failed")
        return jsonify(ok=False, error="Host metrics collection failed"), 503


@app.get("/api/server-overview/history")
@auth()
def server_overview_history():
    """Persisted real host telemetry; historical values are never synthesized."""
    try:
        hours = int(request.args.get("hours", "24"))
    except (TypeError, ValueError):
        return jsonify(error="hours must be an integer"), 400
    if hours not in (1, 6, 24, 168, 720):
        return jsonify(error="unsupported history window"), 400
    since = int(time.time()) - hours * 3600
    # Downsample to ≈360 points: AVG per bucket (plus MAX for CPU/RAM) so long ranges cover the whole window.
    bucket = max(10, (hours * 3600 // 360) // 10 * 10)
    with db() as conn:
        rows = conn.execute(
            "SELECT (sampled_at/?)*? AS sampled_at, AVG(cpu_percent) cpu_percent, AVG(ram_percent) ram_percent,"
            " AVG(disk_percent) disk_percent, AVG(upload_bps) upload_bps, AVG(download_bps) download_bps,"
            " MAX(cpu_percent) cpu_max, MAX(ram_percent) ram_max, MAX(uptime_seconds) uptime_seconds, COUNT(*) n"
            " FROM server_metrics_history WHERE sampled_at>=? GROUP BY sampled_at/? ORDER BY sampled_at ASC",
            (bucket, bucket, since, bucket)).fetchall()
    return jsonify(ok=True, source="server_metrics_history", hours=hours, bucket_seconds=bucket,
                   samples=[dict(r) for r in rows])


# ---- سرویس‌ها / اتصالات / اطلاعات پنل (برای صفحهٔ مانیتورینگ) -------------
_SVC_CACHE = {"at": 0, "data": []}


def _panel_service_name():
    forced = botupdate.valid_service(os.getenv("AMPANEL_SERVICE", ""))
    if forced:
        return forced
    for cand in ("xpanel", "ampanel"):
        if os.path.exists(f"/etc/systemd/system/{cand}.service"):
            return cand
    return "ampanel"


def _bot_cfg():
    """Effective bot-updater settings: owner-saved values win over .env defaults."""
    forbid = (HERE,)
    d = botupdate.valid_dir(_setting_get("bot_update_dir") or os.getenv("BOT_DIR", ""), forbid)
    svc = botupdate.valid_service(_setting_get("bot_update_service") or os.getenv("BOT_SERVICE", ""))
    if svc and svc == _panel_service_name():
        svc = None
    return {"dir": d, "service": svc, "cmd": os.getenv("BOT_UPDATE_CMD", "").strip() or None,
            "venv": os.getenv("BOT_VENV", "").strip() or None}


def _monitored_services():
    """systemd units worth watching. Cached 8s so a 5s page poll never forks per request."""
    now = time.time()
    if now - _SVC_CACHE["at"] < 8:
        return _SVC_CACHE["data"]
    names = [("panel", _panel_service_name()), ("web", "nginx"), ("xui", "x-ui")]
    bot = _bot_cfg()["service"]
    if bot:
        names.append(("bot", bot))
    extra = [botupdate.valid_service(x) for x in os.getenv("MONITOR_SERVICES", "").split(",")]
    names += [("other", x) for x in extra if x]
    out, seen = [], set()
    for role, n in names:
        if n in seen:
            continue
        seen.add(n)
        st = botupdate.service_state(n)
        if st.get("exists") or role in ("panel", "bot"):
            st["role"] = role
            out.append(st)
    _SVC_CACHE.update(at=now, data=out)
    return out


def _conn_summary():
    try:
        conns = psutil.net_connections(kind="inet")
    except (psutil.AccessDenied, OSError, AttributeError):
        return None
    c = {"established": 0, "listen": 0, "time_wait": 0, "total": len(conns)}
    for x in conns:
        if x.status == "ESTABLISHED": c["established"] += 1
        elif x.status == "LISTEN": c["listen"] += 1
        elif x.status == "TIME_WAIT": c["time_wait"] += 1
    return c


def _app_info():
    try:
        pr = psutil.Process(os.getpid())
        return {"pid": pr.pid, "rss": pr.memory_info().rss, "threads": pr.num_threads(),
                "started_at": int(pr.create_time()), "service": _panel_service_name()}
    except Exception:
        return None


# ---- به‌روزرسانی ربات ------------------------------------------------------
def _bot_status_payload(check=False):
    cfg = _bot_cfg()
    out = {"ok": True, "configured": bool(cfg["dir"]), "dir": cfg["dir"], "service": cfg["service"],
           "custom_cmd": bool(cfg["cmd"]), "running": botupdate.is_running(),
           "env_dir": os.getenv("BOT_DIR", ""), "env_service": os.getenv("BOT_SERVICE", "")}
    if cfg["dir"]:
        out["repo"] = botupdate.repo_info(cfg["dir"], fetch=check)
    if cfg["service"]:
        out["service_state"] = botupdate.service_state(cfg["service"])
    try:
        last = json.loads(_setting_get("bot_update_last") or "null")
    except ValueError:
        last = None
    out["last"] = last
    return out


def _update_keep():
    try:
        keep = int(_setting_get("update_keep_zips"))
    except (TypeError, ValueError):
        return update_cleanup.DEFAULT_KEEP
    return keep if keep in update_cleanup.CHOICES else update_cleanup.DEFAULT_KEEP


def _cleanup_after_update(last):
    """Once per successful update, delete old update ZIPs and record the result."""
    if not last or last.get("state") != "ok" or not last.get("ok") or last.get("cleaned"):
        return
    try:
        count, freed = update_cleanup.prune(last.get("zip"), _update_keep())
        last.update(cleaned=True, removed=count, freed=freed)
        _setting_set({"panel_update_last": json.dumps(last)})
        if count:
            audit("panel_update_cleanup", last.get("zip"), ok=True,
                  detail="removed %d old update zip(s), %d bytes" % (count, freed))
    except Exception:
        log.exception("update zip cleanup failed")


@app.post("/api/panel-update/retention")
@auth(owner=True)
def panel_update_retention():
    keep = (request.get_json(silent=True) or {}).get("keep")
    if type(keep) is not int or keep not in update_cleanup.CHOICES:
        return jsonify(error="مقدار نامعتبر است"), 400
    _setting_set({"update_keep_zips": str(keep)})
    audit("panel_update_retention", str(keep), ok=True)
    return jsonify(ok=True, keep=keep)



# ---- GitHub-backed AMPanel updater -------------------------------------------------
# A background thread checks the public GitHub branch every AMPANEL_UPDATE_CHECK_HOURS hours
# (default 3). Checking never installs anything; the owner installs with one click from Monitoring.
AMPANEL_GITHUB_REPO = os.getenv("AMPANEL_GITHUB_REPO", "aghar042-netizen/Ampanel").strip()
AMPANEL_GITHUB_BRANCH = os.getenv("AMPANEL_GITHUB_BRANCH", "main").strip()
try:
    AMPANEL_UPDATE_CHECK_HOURS = min(72, max(1, int(os.getenv("AMPANEL_UPDATE_CHECK_HOURS", "3"))))
except ValueError:
    AMPANEL_UPDATE_CHECK_HOURS = 3
AMPANEL_VERSION_FILE = os.path.join(HERE, ".ampanel-version")
_PANEL_REQUIRED_FILES = ("app.py", "requirements.txt", "index.html", "install.sh", "providers/__init__.py",
                         "blueprints/__init__.py", "static/js/panel-app.js", "static/css/panel.css")
_SHA_RE = re.compile(r"[0-9a-f]{40}")
_GH_RETRY_SECONDS = 900  # after a failed check, try again in 15 minutes (not 3 hours)
_GH_UPDATE_LOCK = threading.Lock()
_GH_UPDATE_CACHE = {"next_check": 0, "checked_at": 0, "ok": False, "sha": "", "message": "",
                    "error": None, "repo": "", "branch": ""}


def _panel_github_source():
    repo = AMPANEL_GITHUB_REPO
    branch = AMPANEL_GITHUB_BRANCH
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("تنظیم مخزن GitHub معتبر نیست")
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", branch) or branch.startswith("-") or ".." in branch:
        raise ValueError("تنظیم شاخه GitHub معتبر نیست")
    return repo, branch


def _installed_sha():
    """Commit SHA installed now. The installer and the update worker write AMPANEL_VERSION_FILE;
    the database setting is only a fallback for installs made before that file existed."""
    try:
        with open(AMPANEL_VERSION_FILE, encoding="utf-8") as fh:
            sha = fh.read().strip()
        if _SHA_RE.fullmatch(sha):
            return sha
    except OSError:
        pass
    try:
        sha = (_setting_get("panel_update_installed_sha") or "").strip()
    except Exception:
        sha = ""
    return sha if _SHA_RE.fullmatch(sha) else ""


def _github_update_check(force=False):
    now = int(time.time())
    try:
        repo, branch = _panel_github_source()
    except ValueError as exc:
        return {"ok": False, "configured": False, "available": False, "check_error": str(exc),
                "checked_at": now, "repo": "", "branch": "", "sha": "", "short_sha": "",
                "installed_sha": _installed_sha(), "message": ""}
    with _GH_UPDATE_LOCK:
        same_source = _GH_UPDATE_CACHE.get("repo") == repo and _GH_UPDATE_CACHE.get("branch") == branch
        if force or not same_source or now >= int(_GH_UPDATE_CACHE.get("next_check") or 0):
            try:
                url = "https://api.github.com/repos/%s/commits/%s" % (repo, quote(branch, safe=""))
                response = requests.get(url, headers={"Accept": "application/vnd.github+json",
                                                      "User-Agent": "AMPanel-Updater"}, timeout=15)
                response.raise_for_status()
                commit = response.json()
                sha = str(commit.get("sha") or "")
                if not _SHA_RE.fullmatch(sha):
                    raise RuntimeError("GitHub پاسخ معتبر نسخه را برنگرداند")
                lines = str((commit.get("commit") or {}).get("message") or "").strip().splitlines()
                _GH_UPDATE_CACHE.update(ok=True, error=None, sha=sha, checked_at=now, repo=repo, branch=branch,
                                        message=(lines[0] if lines else "")[:180],
                                        next_check=now + AMPANEL_UPDATE_CHECK_HOURS * 3600)
            except Exception as exc:
                _GH_UPDATE_CACHE.update(ok=False, error=str(exc)[:220], checked_at=now, repo=repo, branch=branch,
                                        next_check=now + _GH_RETRY_SECONDS)
        cache = dict(_GH_UPDATE_CACHE)
    installed = _installed_sha()
    latest = cache.get("sha") or ""
    # Compare with the CURRENT installed SHA on every call, so a finished update clears the badge at once.
    available = bool(cache.get("ok") and latest and (not installed or latest != installed))
    return {"ok": bool(cache.get("ok")), "configured": True, "available": available,
            "sha": latest, "short_sha": latest[:7], "installed_sha": installed,
            "installed_short_sha": installed[:7], "message": cache.get("message") or "",
            "checked_at": cache.get("checked_at") or now, "repo": repo, "branch": branch,
            "check_error": cache.get("error")}


def _github_update_scheduler():
    while True:
        try:
            _github_update_check(force=True)
        except Exception:
            log.exception("scheduled GitHub update check failed")
        wait = int(_GH_UPDATE_CACHE.get("next_check") or 0) - int(time.time())
        time.sleep(min(max(wait, 60), AMPANEL_UPDATE_CHECK_HOURS * 3600))


if not globals().get("_GH_UPDATE_SCHEDULER_STARTED"):
    _GH_UPDATE_SCHEDULER_STARTED = True
    threading.Thread(target=_github_update_scheduler, name="ampanel-github-update-check", daemon=True).start()


@app.get("/api/panel-update")
@auth(owner=True)
def panel_update_status():
    gh = _github_update_check()
    try:
        last = json.loads(_setting_get("panel_update_last") or "null")
    except (TypeError, ValueError):
        last = None
    try:
        worker_state = json.load(open("/run/ampanel-panel-update-job.json", encoding="utf-8"))
        if worker_state.get("state") in ("ok", "failed") and (not last or last.get("state") == "running"):
            last = {"at": worker_state.get("finished", worker_state.get("updated", int(time.time()))),
                    "state": worker_state["state"], "ok": bool(worker_state.get("ok")),
                    "error": worker_state.get("error"), "rolled_back": bool(worker_state.get("rolled_back")),
                    "recovered": True}
            _setting_set({"panel_update_last": json.dumps(last)})
    except (OSError, ValueError, TypeError):
        pass
    service = _panel_service_name()
    try:
        service_state = botupdate.service_state(service)
    except Exception:
        service_state = None
    return jsonify(ok=bool(gh.get("ok")), configured=bool(gh.get("configured")), repo=gh,
                   available=bool(gh.get("available")), last=last, keep=_update_keep(),
                   service_state=service_state, service=service, error=gh.get("check_error"),
                   check_hours=AMPANEL_UPDATE_CHECK_HOURS)


@app.post("/api/panel-update/check")
@auth(owner=True)
def panel_update_check():
    return jsonify(_github_update_check(force=True))


@app.post("/api/panel-update/run")
@auth(owner=True)
def panel_update_run():
    import subprocess
    gh = _github_update_check(force=True)
    if not gh.get("ok"):
        return jsonify(error="بررسی GitHub ناموفق بود: " + str(gh.get("check_error") or "خطای نامشخص")), 502
    if not gh.get("available"):
        return jsonify(error="نسخه جدیدی در GitHub پیدا نشد"), 409
    service = _panel_service_name()
    if not service:
        return jsonify(error="نام سرویس AMPanel مشخص نیست؛ امکان ری‌استارت امن وجود ندارد"), 400
    worker = os.path.join(HERE, "panel_update_worker.py")
    if not os.path.isfile(worker):
        return jsonify(error="فایل مستقل به‌روزرسانی نصب نشده است"), 500
    status_path = "/run/ampanel-panel-update-job.json"
    try:
        old = json.load(open(status_path, encoding="utf-8"))
        if old.get("state") == "running":
            rc, active = botupdate.run(["systemctl", "is-active", "ampanel-panel-update.service"], timeout=5)
            if rc == 0 and active.strip() == "active":
                return jsonify(error="یک به‌روزرسانی در حال اجراست"), 409
    except (OSError, ValueError):
        pass
    actor = (session.get("u") or {}).get("name", "-")
    now = int(time.time())
    # Full 40-char SHA in the name: the worker reads it back to record the installed version.
    archive = "/root/ampanel-github-%s.zip" % gh["sha"]
    download_url = "https://api.github.com/repos/%s/zipball/%s" % (gh["repo"], quote(gh["sha"], safe=""))
    try:
        r = requests.get(download_url, headers={"Accept": "application/vnd.github+json",
                                                "User-Agent": "AMPanel-Updater"}, timeout=(15, 120), stream=True)
        r.raise_for_status()
        total = 0
        with open(archive, "wb") as out:
            for chunk in r.iter_content(1024 * 1024):
                if chunk:
                    total += len(chunk)
                    if total > 100 * 1024 * 1024:
                        raise RuntimeError("بسته GitHub بزرگ‌تر از ۱۰۰ مگابایت است")
                    out.write(chunk)
        with zipfile.ZipFile(archive) as zf:
            names = [x.filename.replace("\\", "/") for x in zf.infolist()]
            missing = [req for req in _PANEL_REQUIRED_FILES
                       if not any(n == req or n.endswith("/" + req) for n in names)]
            if missing:
                raise RuntimeError("مخزن GitHub ناقص است و نصب متوقف شد؛ فایل‌های گم‌شده: " + ", ".join(missing[:5]))
    except Exception as exc:
        try:
            os.remove(archive)
        except OSError:
            pass
        return jsonify(error="دریافت نسخه از GitHub ناموفق بود: " + str(exc)[:200]), 502
    initial = {"state": "running", "started": now, "updated": now, "step": 0, "steps": 7,
               "lines": [{"t": now, "m": "Downloaded commit %s from GitHub." % gh["sha"][:7]}],
               "zip": os.path.basename(archive), "sha": gh["sha"]}
    with open(status_path, "w", encoding="utf-8") as f:
        json.dump(initial, f)
    _setting_set({"panel_update_last": json.dumps({"at": now, "state": "running", "ok": None, "by": actor,
                                                    "zip": os.path.basename(archive), "sha": gh["sha"]})})
    try:
        launch = subprocess.run(["systemd-run", "--unit=ampanel-panel-update", "--collect", "--no-block",
                                 sys.executable, worker, archive, HERE, service, sys.prefix, status_path],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                close_fds=True, timeout=15)
        if launch.returncode != 0:
            raise RuntimeError((launch.stdout or b"").decode("utf-8", "replace")[-350:])
    except Exception as exc:
        _setting_set({"panel_update_last": json.dumps({"at": now, "state": "failed", "ok": False, "by": actor,
                                                        "error": str(exc)[:250]})})
        return jsonify(error="اجرای Worker ناموفق بود: " + str(exc)[:200]), 500
    audit("panel_update", gh["sha"][:12], ok=True, detail="GitHub update started by " + actor)
    return jsonify(ok=True, job=initial)


@app.get("/api/panel-update/job")
@auth(owner=True)
def panel_update_job():
    status_path = "/run/ampanel-panel-update-job.json"
    try:
        job = json.load(open(status_path, encoding="utf-8"))
    except (OSError, ValueError):
        job = None
    if job and job.get("state") in ("ok", "failed"):
        try:
            last = json.loads(_setting_get("panel_update_last") or "null") or {}
            if last.get("state") == "running" or last.get("at", 0) < job.get("finished", job.get("updated", 0)):
                actor = last.get("by", (session.get("u") or {}).get("name", "-"))
                last.update(at=job.get("finished", job.get("updated", int(time.time()))),
                            state=job["state"], ok=bool(job.get("ok")), zip=job.get("zip"),
                            error=job.get("error"), rolled_back=bool(job.get("rolled_back")))
                if job.get("ok") and job.get("sha"):
                    _setting_set({"panel_update_installed_sha": job["sha"]})
                _setting_set({"panel_update_last": json.dumps(last)})
            _cleanup_after_update(last)
        except Exception:
            log.exception("persist detached panel update result")
    since = int(num(request.args.get("since"), 0, 0, 100000))
    if job:
        job = dict(job)
        job["lines"] = (job.get("lines") or [])[since:]
        job["next"] = len(job.get("lines") or [])
    return jsonify(ok=True, job=job)


@app.get("/api/bot-update")
@auth(owner=True)
def bot_update_status():
    return jsonify(_bot_status_payload(check=request.args.get("check") == "1"))


@app.post("/api/bot-update/config")
@auth(owner=True)
def bot_update_config():
    d = request.get_json(silent=True) or {}
    raw_dir, raw_svc = str(d.get("dir", "")).strip(), str(d.get("service", "")).strip()
    values = {}
    if raw_dir:
        v = botupdate.valid_dir(raw_dir, (HERE,))
        if not v:
            return jsonify(error="مسیر ربات معتبر نیست (باید مسیر مطلق و موجود باشد و داخل پوشهٔ پنل نباشد)"), 400
        values["bot_update_dir"] = v
    else:
        values["bot_update_dir"] = ""
    if raw_svc:
        v = botupdate.valid_service(raw_svc)
        if not v:
            return jsonify(error="نام سرویس systemd معتبر نیست"), 400
        if v == _panel_service_name():
            return jsonify(error="سرویس خودِ پنل را نمی‌توان به‌عنوان ربات تعیین کرد"), 400
        values["bot_update_service"] = v
    else:
        values["bot_update_service"] = ""
    _setting_set(values)
    _SVC_CACHE["at"] = 0
    audit("bot_update_config", values.get("bot_update_service") or "-", ok=True,
          detail="dir=%s service=%s" % (values.get("bot_update_dir") or "-", values.get("bot_update_service") or "-"))
    return jsonify(_bot_status_payload())


@app.post("/api/bot-update/run")
@auth(owner=True)
def bot_update_run():
    cfg = _bot_cfg()
    if not cfg["dir"]:
        return jsonify(error="مسیر ربات تنظیم نشده است"), 400
    actor = (session.get("u") or {}).get("name", "-")

    def done(job):
        try:
            _setting_set({"bot_update_last": json.dumps({
                "at": job.get("finished"), "ok": bool(job.get("ok")), "by": actor,
                "from": job.get("from_commit"), "to": job.get("to_commit"),
                "rolled_back": bool(job.get("rolled_back")),
                "seconds": (job.get("finished") or 0) - (job.get("started") or 0)})})
            _SVC_CACHE["at"] = 0
        except Exception:
            log.exception("persist bot update result")

    job, err = botupdate.start(cfg, on_finish=done)
    if err:
        return jsonify(error="یک به‌روزرسانی در حال اجراست"), 409
    audit("bot_update", cfg["service"] or cfg["dir"], ok=True, detail="started by " + actor)
    return jsonify(ok=True, job=job)


@app.get("/api/bot-update/job")
@auth(owner=True)
def bot_update_job():
    since = int(num(request.args.get("since"), 0, 0, 100000))
    return jsonify(ok=True, job=botupdate.current_job(since))



@app.get("/api/panel-address")
@auth(owner=True)
def panel_address_get():
    public_url = (os.getenv("PUBLIC_URL", "") or "").strip().rstrip("/")
    parsed = urlparse(public_url)
    port = int(num(os.getenv("PANEL_PUBLIC_PORT", str(parsed.port or (443 if parsed.scheme == "https" else 80))), 443, 1024, 65535))
    return jsonify(listen_port=port,
                   uri_path=_setting_get("panel_uri_path", os.getenv("PANEL_URI_PATH", "")) or "",
                   public_url=public_url)


@app.post("/api/panel-address")
@auth(owner=True)
def panel_address_save():
    d = request.get_json(silent=True) or {}
    port = int(num(d.get("listen_port"), 0, 1024, 65535))
    path = str(d.get("uri_path") or "").strip()
    if not port:
        return jsonify(error="پورت عمومی باید بین 1024 تا 65535 باشد"), 400
    if path.lower().startswith(("/api/", "/s/", "/sub/", "/raw/")):
        return jsonify(error="این مسیر رزرو شده است؛ یک Base Path اختصاصی انتخاب کنید"), 400
    if not path.startswith("/") or not path.endswith("/") or len(path) < 8 or len(path) > 100:
        return jsonify(error="URI Path باید با / شروع و تمام شود و حداقل ۸ نویسه داشته باشد"), 400
    if not re.fullmatch(r"/[A-Za-z0-9_-]+/", path):
        return jsonify(error="URI Path فقط می‌تواند شامل حروف انگلیسی، عدد، _ و - باشد"), 400
    old_url = (os.getenv("PUBLIC_URL", "") or "").strip().rstrip("/")
    parsed = urlparse(old_url)
    if not parsed.scheme or not parsed.hostname:
        return jsonify(error="PUBLIC_URL در فایل تنظیمات معتبر نیست؛ ابتدا دامنه پنل را تنظیم کنید"), 400
    current = int(num(os.getenv("PANEL_PUBLIC_PORT", str(parsed.port or 443)), 443, 1024, 65535))
    if port != current:
        probe = socket.socket()
        try:
            probe.bind(("0.0.0.0", port))
        except OSError:
            return jsonify(error="این پورت روی سرور آزاد نیست؛ یک پورت استفاده‌نشده انتخاب کنید"), 409
        finally:
            probe.close()
    svc = _panel_service_name()
    rc, unit_path = botupdate.run(["systemctl", "show", svc + ".service", "-p", "FragmentPath", "--value"], timeout=8)
    unit_path = unit_path.strip() if rc == 0 else ""
    if not unit_path or not os.path.isfile(unit_path):
        return jsonify(error="فایل سرویس systemd پیدا نشد؛ تغییر آدرس اعمال نشد"), 500
    worker = os.path.join(HERE, "panel_address_worker.py")
    if not os.path.isfile(worker):
        return jsonify(error="فایل panel_address_worker.py نصب نشده است؛ بسته را دوباره آپدیت کنید"), 500
    status_path = "/run/ampanel-panel-address-job.json"
    job_path = "/run/ampanel-panel-address-job-in.json"
    new_url = f"{parsed.scheme}://{parsed.hostname}:{port}"
    try:
        with open(job_path, "w", encoding="utf-8") as f:
            json.dump({"service": svc, "unit_path": unit_path, "port": port, "old_port": current,
                       "path": path, "public_url": old_url, "new_url": new_url,
                       "env_path": os.path.join(HERE, ".env"), "status_path": status_path,
                       "db_path": os.path.abspath(DB)}, f)
        launch = subprocess.run(["systemd-run", "--unit=ampanel-panel-address", "--collect", "--no-block",
                                 sys.executable, worker, job_path], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, close_fds=True, timeout=15)
        if launch.returncode != 0:
            raise RuntimeError((launch.stdout or b"").decode("utf-8", "replace")[-300:])
    except Exception as e:
        log.exception("panel address worker launch failed")
        return jsonify(error="اجرای تغییر آدرس ناموفق بود: " + str(e)[:220]), 500
    audit("panel_address_update", str(port), ok=True, detail="detached public HTTPS port worker started")
    return jsonify(ok=True, restarting=True, listen_port=port, uri_path=path, panel_url_path=path,
                   public_url=new_url, note="پورت عمومی HTTPS و مسیر پنل در حال تغییر است؛ چند ثانیه دیگر به آدرس جدید منتقل می‌شوید.")


@app.get("/api/monitoring")
@auth()
def monitoring():
    """وضعیت سرور پنل 3x-ui متصل (نه سرور AMPanel). مالک: هر پنل؛ ادمین: فقط پنل‌هایی که به آن‌ها دسترسی دارد."""
    now = int(time.time())
    u = session["u"]
    pid = int(num(request.args.get("panel"), 0, 0, 1e9))
    with db() as c:
        allp = [r["id"] for r in c.execute("SELECT id FROM panels ORDER BY id").fetchall()]
        if u["role"] != "owner":
            row = c.execute("SELECT allowed FROM admins WHERE id=?", (u["id"],)).fetchone()
            al = None if not row else row["allowed"]
            if row and al is not None:
                ok = {int(str(x).split(":")[0]) for x in json.loads(al)}
                allp = [x for x in allp if x in ok]
    if not allp:
        return jsonify(ok=False, source="panel", sampled_at=now, server_available=False, health="unavailable",
                       error="پنلی برای نمایش مانیتورینگ وجود ندارد"), 404
    if not pid:
        pid = allp[0]
    if pid not in allp:
        return jsonify(ok=False, error="دسترسی ندارید"), 403
    try:
        p = panel_row(pid)
        if not p:
            return jsonify(ok=False, error="پنل پیدا نشد"), 404
        data, errs = _remote_metrics(p)
        if data is None:
            return jsonify(ok=False, source="panel", sampled_at=now, server_available=False, health="unavailable",
                           error="دریافت وضعیت سرور از این پنل 3x-ui ناموفق بود", details=errs), 502
        return jsonify(data)
    except Exception:
        log.exception("monitoring failed")
        return jsonify(ok=False, source="panel", sampled_at=now, server_available=False,
                       health="unavailable", error="دریافت معیارهای سیستم ناموفق بود"), 503


@app.get("/api/audit")
@auth()
def audit_list():
    u = session["u"]
    with db() as c:
        if u["role"] == "owner":
            rows = c.execute("SELECT ts,actor,action,target,ip,outcome,request_id,detail FROM audit ORDER BY id DESC LIMIT 200").fetchall()
        else:  # delegated: strictly the caller's own actions
            rows = c.execute("SELECT ts,actor,action,target,'' AS ip,outcome,request_id,detail FROM audit WHERE actor=? ORDER BY id DESC LIMIT 200", (u.get("name", "-"),)).fetchall()
    return jsonify([dict(r) for r in rows])


def ensure_admin_group_mapping(conn, admin_id, panel_id, username):
    """Persist the mapping; Sanaei stores groups as the native client `group` field."""
    now = int(time.time())
    conn.execute("""INSERT INTO panel_admin_groups
        (admin_id,panel_id,group_name,sync_status,created_at,updated_at)
        VALUES(?,?,?,'pending',?,?)
        ON CONFLICT(admin_id,panel_id) DO UPDATE SET
          group_name=excluded.group_name,
          sync_status=CASE WHEN panel_admin_groups.group_name=excluded.group_name
                           THEN panel_admin_groups.sync_status ELSE 'pending' END,
          updated_at=excluded.updated_at""", (admin_id, panel_id, username, now, now))


def parse_allowed(v):
    if v is None:
        return None
    if not isinstance(v, list):
        raise ValueError
    keys = set()
    for x in v:
        if not isinstance(x, str) or x.count(":") != 1:
            raise ValueError
        pid, rid = x.split(":")
        prefix, raw = ("g", rid[1:]) if rid.startswith("g") else ("", rid)
        if not pid.isascii() or not raw.isascii() or not pid.isdigit() or not raw.isdigit():
            raise ValueError
        if not 0 < int(pid) <= 2_000_000_000 or not 0 < int(raw) <= 2_000_000_000:
            raise ValueError
        keys.add(f"{int(pid)}:{prefix}{int(raw)}")
    return json.dumps(sorted(keys))


def _decoded_allowed(raw):
    """NULL is unrestricted; malformed stored JSON is denied, never unrestricted."""
    if raw is None:
        return None
    try:
        value = json.loads(raw)
        if not isinstance(value, list):
            return []
        return json.loads(parse_allowed(value))
    except (ValueError, TypeError, OverflowError):
        return []


_ADMIN_SYNC_LOCK = threading.Lock()


def _allowed_set(raw):
    """JSON text from admins.allowed -> set of (panel_id, inbound_id), or None when unrestricted.

    PasarGuard group keys ("pid:g<gid>") are NOT 3x-ui inbounds and are skipped here, so
    they can never be mistaken for an inbound list (which would detach every client)."""
    if raw is None:
        return None
    try:
        items = json.loads(raw or "[]")
    except (TypeError, ValueError, json.JSONDecodeError):
        return set()
    out = set()
    for x in items if isinstance(items, list) else []:
        a, _, b = str(x).partition(":")
        if a.isdigit() and b.isdigit():
            out.add((int(a), int(b)))
    return out


def _sync_admin_inbounds(admin_id, old_raw, new_raw, actor="-"):
    """Reconcile every client of the administrator with the administrator's inbound list:
    each client ends up on exactly the inbounds the owner allowed for that admin (per panel).
    It does not depend on what the list was before, so saving again (or the manual sync button)
    fixes clients that were left behind. A client always keeps at least one inbound. Every chosen
    inbound that exists on the panel is attached, also when it is switched off in the main panel."""
    new = _allowed_set(new_raw)
    stats = {"updated": 0, "skipped": 0, "failed": 0, "errors": [], "client_reports": [],
             "admin_id": int(admin_id), "started_at": int(time.time()),
             "selected_inbound_by_panel": {}, "verified_clients": 0, "verified_inbound_assignments": 0}
    if new is None:
        return stats
    with _ADMIN_SYNC_LOCK:
        with db() as c:
            rows = [dict(r) for r in c.execute(
                "SELECT email,panel_id FROM clients WHERE admin_id=? AND panel_id>0 ORDER BY panel_id,email", (admin_id,))]
        by_panel = {}
        for r in rows:
            by_panel.setdefault(int(r["panel_id"]), []).append(r["email"])
        for pid, emails in by_panel.items():
            p = panel_row(pid)
            if p and str(p.get("ptype") or "xui").strip().lower() == "pasarguard":
                # PasarGuard access is group-based (pid:g<gid>), not 3x-ui inbound IDs.
                # The separate admin-groups workflow owns these assignments.
                stats["skipped"] += len(emails)
                stats.setdefault("panel_skips", []).append({"panel_id": pid, "count": len(emails),
                    "reason": "PasarGuard uses groups; skipped by 3x-ui inbound synchronizer"})
                continue
            new_p = {b for (pp, b) in new if pp == pid}
            stats["selected_inbound_by_panel"][str(pid)] = sorted(new_p)
            if not new_p:
                stats["failed"] += len(emails)
                stats["errors"].append({
                    "panel_id": pid,
                    "count": len(emails),
                    "error": "برای این پنل هیچ inbound مجازی در تنظیمات ادمین انتخاب نشده است"
                })
                continue
            try:
                p = panel_row(pid)
                if not p:
                    raise XErr("پنل پیدا نشد")
                ibl = inbounds(p, fresh=True)
                # remote_clients(fresh=True) also consults clist's short cache;
                # invalidate it explicitly so "already matches" is based on the
                # current server state, not a prior clients/list response.
                CLC.pop(pid, None)
                rem = remote_clients(p, fresh=True)
            except Exception as exc:
                log.exception("admin inbound sync: panel %s unavailable", pid)
                stats["failed"] += len(emails)
                stats["errors"].append({"panel_id": pid, "count": len(emails),
                                        "selected_inbound_ids": sorted(new_p),
                                        "error": str(exc)[:300]})
                continue
            available = {int(i["id"]) for i in ibl
                         if str(i.get("id", "")).isdigit() and int(i.get("id", 0)) > 0}
            for email in emails:
                current = []
                try:
                    remote = rem.get(email)
                    if not remote:
                        raise XErr("کاربر در پنل واقعی پیدا نشد")
                    current = sorted({int(x) for x in (remote.get("ibs") or [remote.get("inbound")]) if str(x).isdigit()})
                    # Never silently intersect away invalid IDs: that was capable
                    # of turning a 13-item selection into a smaller "successful" set.
                    missing_ids = sorted(new_p - available)
                    if missing_ids:
                        raise XErr(
                            f"اینباندهای انتخاب‌شده روی پنل {pid} پیدا نشدند: {missing_ids} "
                            f"(selected={sorted(new_p)}, available={sorted(available)})"
                        )
                    desired = sorted(new_p)
                    # Disabled (hidden) inbounds the owner never selected do not count as a difference.
                    hidden_extra = _disabled_inbound_ids(ibl) - set(desired)
                    if desired == sorted(set(current) - hidden_extra):
                        stats["skipped"] += 1
                        stats["verified_clients"] += 1
                        stats["verified_inbound_assignments"] += len(desired)
                        continue
                    with db() as c:
                        local = c.execute("SELECT 1 FROM clients WHERE email=? AND panel_id=?", (email, pid)).fetchone()
                    report = _apply_client_inbounds(p, pid, email, desired, ibl, current, remote, local)
                    stats["updated"] += 1
                    stats["client_reports"].append(report)
                    stats["verified_clients"] += 1
                    stats["verified_inbound_assignments"] += len(report.get("after", []))
                except Exception as e:
                    stats["failed"] += 1
                    detail = {"email": email, "panel_id": pid, "selected_inbound_ids": sorted(new_p),
                              "current_inbound_ids": current if "current" in locals() else [],
                              "error": str(e)[:300]}
                    stats["errors"].append(detail)
                    log.warning("admin inbound sync failed admin=%s email=%s panel=%s selected=%s error=%s",
                                admin_id, email, pid, sorted(new_p), str(e)[:200])
    stats["selected_inbound_count"] = sum(len(v) for v in stats["selected_inbound_by_panel"].values())
    stats["status"] = "failed" if stats["failed"] and not (stats["updated"] or stats["skipped"]) else ("partial" if stats["failed"] else "success")
    stats["finished_at"] = int(time.time())
    try:
        with db() as c:
            c.execute("INSERT INTO audit(ts,actor,action,target,ip,outcome,request_id,detail) VALUES(?,?,?,?,?,?,?,?)",
                      (int(time.time()), actor, "admin_inbound_sync", str(admin_id), "", 0 if stats["failed"] else 1, "",
                       f"updated={stats['updated']}; skipped={stats['skipped']}; failed={stats['failed']}"))
    except Exception:
        log.exception("admin inbound sync audit failed")
    return stats


def _start_admin_inbound_sync(admin_id, old_raw, new_raw):
    actor = (session.get("u") or {}).get("name", "-")
    threading.Thread(target=_sync_admin_inbounds, args=(admin_id, old_raw, new_raw, actor),
                     name="admin-inbound-sync", daemon=True).start()


@app.get("/api/permission-catalog")
@auth(owner=True)
def permission_catalog():
    """Every switch/limit the UI can render, with per-role factory defaults."""
    return jsonify(core.catalog())


def _role_payload():
    saved = role_defaults()
    out = {}
    for role in core.ACCOUNT_TYPES:
        perms, limits = core.effective_policy(role, None, saved)
        out[role] = {**perms, "limits": limits}
    return out


@app.get("/api/role-permissions")
@auth(owner=True)
def role_permissions_get():
    return jsonify(_role_payload())


@app.put("/api/role-permissions")
@auth(owner=True)
def role_permissions_put():
    d = request.get_json(silent=True) or {}
    clean = {role: core.sanitize_policy(d.get(role), partial=False) for role in core.ACCOUNT_TYPES}
    _setting_set({"role_permissions": json.dumps(clean, ensure_ascii=False)})
    audit("role_permissions_update", ",".join(core.ACCOUNT_TYPES))
    return jsonify(ok=1, permissions=_role_payload())


@app.get("/api/admins")
@auth(owner=True)
def admins_list():
    with db() as c:
        rows = c.execute("""SELECT a.id,a.username,a.active,a.max_clients,a.volume,a.coef,a.can_set_client_coef,a.created_at,a.last_login,a.allowed,a.account_type,a.permissions,
            (SELECT COUNT(*) FROM clients WHERE admin_id=a.id) n,
            (SELECT COALESCE(SUM(volume),0) FROM clients WHERE admin_id=a.id) sold
            FROM admins a ORDER BY a.id DESC""").fetchall()
        # Real accounting comes from the usage ledger (what was actually deducted from the admin's
        # credit), never from the clients' current counters: those shrink when a client is deleted or
        # reset and use a different (per-client) coefficient, so they can't be added to the credit.
        led = {int(r["admin_id"]): r for r in c.execute(
            "SELECT admin_id, COALESCE(SUM(charged_gb),0) charged, COALESCE(SUM(unfunded_gb),0) unfunded, "
            "COALESCE(SUM(delta_bytes),0) raw_bytes, MAX(ts) last_ts, COUNT(*) events "
            "FROM admin_usage_ledger GROUP BY admin_id")}
        week = {int(r["admin_id"]): float(r["b"] or 0) for r in c.execute(
            "SELECT admin_id, COALESCE(SUM(charged_gb+unfunded_gb),0) b FROM admin_usage_ledger WHERE ts>=? GROUP BY admin_id",
            (int(time.time()) - 7 * 86400,))}
        adj = {int(r["admin_id"]): float(r["d"] or 0) for r in c.execute(
            "SELECT admin_id, COALESCE(SUM(delta_gb),0) d FROM admin_credit_log GROUP BY admin_id")}
    out = []
    for r in rows:
        x = dict(r)
        x["allowed"] = _decoded_allowed(x["allowed"])
        x["inbound_count"] = len(x["allowed"]) if isinstance(x["allowed"], list) else None   # None = همه اینباندها
        try: x["permissions"] = json.loads(x.get("permissions") or "{}")
        except Exception: x["permissions"] = {}
        x["inherits_role"] = not x["permissions"]
        x["effective_permissions"], x["effective_limits"] = effective_policy_for(x.get("account_type"), x["permissions"])
        lr = led.get(int(x["id"]))
        charged = float(lr["charged"]) if lr else 0.0
        unfunded = float(lr["unfunded"]) if lr else 0.0
        remaining = max(0.0, float(x.get("volume") or 0))
        x["remaining_gb"] = round(remaining, 3)
        x["used_gb"] = round(charged + unfunded, 3)             # everything billed to this admin (with coefficient)
        x["charged_gb"] = round(charged, 3)                      # the part that was covered by credit
        x["unfunded_gb"] = round(unfunded, 3)                    # usage beyond the credit
        x["raw_gb"] = round((int(lr["raw_bytes"]) / GB) if lr else 0.0, 3)   # real 3x-ui traffic, no coefficient
        x["total_gb"] = round(remaining + charged, 3)            # credit ever available = left + spent
        x["week_gb"] = round(week.get(int(x["id"]), 0.0), 3)
        x["last_usage"] = int(lr["last_ts"]) if lr and lr["last_ts"] else None
        x["adjusted_gb"] = round(adj.get(int(x["id"]), 0.0), 3)
        out.append(x)
    return jsonify(out)


@app.post("/api/admins/<int:i>/credit")
@auth(owner=True)
def admins_credit_adjust(i):
    """Owner adds to / subtracts from / sets an admin's remaining credit (GB) and keeps a log entry."""
    d = request.get_json(silent=True) or {}
    mode = str(d.get("mode") or "add").strip().lower()
    if mode not in ("add", "sub", "set"):
        return jsonify(error="نوع عملیات نامعتبر است"), 400
    try:
        amount = float(str(d.get("amount_gb", d.get("amount", ""))).replace(",", "").strip())
    except (TypeError, ValueError):
        return jsonify(error="مقدار حجم باید عدد باشد"), 400
    if not math.isfinite(amount) or amount < 0 or amount > 1e7 or (mode != "set" and amount <= 0):
        return jsonify(error="مقدار حجم نامعتبر است"), 400
    note = str(d.get("note") or "").strip()[:200]
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        a = c.execute("SELECT volume FROM admins WHERE id=?", (i,)).fetchone()
        if not a:
            c.rollback()
            return jsonify(error="ادمین پیدا نشد"), 404
        before = max(0.0, float(a["volume"] or 0))
        if mode == "add":
            after = before + amount
        elif mode == "sub":
            if amount > before + 1e-9:
                c.rollback()
                return jsonify(error=f"اعتبار فعلی ({before:.2f} GB) کمتر از مقداری است که می‌خواهید کم کنید"), 400
            after = max(0.0, before - amount)
        else:
            after = amount
        after = round(after, 6)
        c.execute("UPDATE admins SET volume=? WHERE id=?", (after, i))
        c.execute("INSERT INTO admin_credit_log(ts,admin_id,delta_gb,balance_before,balance_after,kind,note,by_user) VALUES(?,?,?,?,?,?,?,?)",
                  (int(time.time()), i, round(after - before, 6), before, after, "manual_" + mode, note, str(session.get("u", {}).get("name") or "")))
        c.commit()
    audit("admin_credit_" + mode, str(i), True, f"{before:.3f} -> {after:.3f} GB; {note}")
    sync_state = _reconcile_admin_credit_clients(i)
    return jsonify(ok=1, before=before, after=after, delta=round(after - before, 6),
                   client_sync=sync_state)


@app.get("/api/admins/<int:i>/credit-log")
@auth(owner=True)
def admins_credit_log(i):
    with db() as c:
        if not c.execute("SELECT 1 FROM admins WHERE id=?", (i,)).fetchone():
            return jsonify(error="ادمین پیدا نشد"), 404
        rows = c.execute("SELECT id,ts,delta_gb,balance_before,balance_after,kind,note,by_user FROM admin_credit_log WHERE admin_id=? ORDER BY id DESC LIMIT 50", (i,)).fetchall()
    return jsonify([dict(r) for r in rows])


@app.get("/api/admin-groups")
@auth(owner=True)
def admin_groups_list():
    with db() as c:
        rows = c.execute("""SELECT g.admin_id,a.username,g.panel_id,p.name AS panel_name,
                                   g.group_name,g.sync_status,g.updated_at
                            FROM panel_admin_groups g
                            JOIN admins a ON a.id=g.admin_id
                            JOIN panels p ON p.id=g.panel_id
                            ORDER BY a.username,p.name""").fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/api/admin-groups/sync")
@auth(owner=True)
def admin_groups_sync():
    # Sanaei/3x-ui has no separate group-create API here: group membership is
    # represented by the native `group` property on each client record.
    with db() as c:
        rows = [dict(r) for r in c.execute("""SELECT cl.email,cl.admin_id,cl.inbound,cl.panel_id,
                                                   cl.group_name,a.username
                                            FROM clients cl JOIN admins a ON a.id=cl.admin_id
                                            WHERE cl.admin_id>0 ORDER BY cl.panel_id,cl.admin_id,cl.email""")]
    results = []
    for row in rows:
        group_name = str(row.get("group_name") or row.get("username") or "")
        pid = int(row["panel_id"] or 0)
        try:
            panel = panel_row(pid)
            if not panel:
                raise XErr("پنل پیدا نشد")
            push_client(panel, row["email"], row["inbound"], group=group_name)
            with db() as c:
                c.execute("UPDATE clients SET group_name=? WHERE email=? AND admin_id=?",
                          (group_name, row["email"], row["admin_id"]))
                ensure_admin_group_mapping(c, row["admin_id"], pid, group_name)
                c.execute("""UPDATE panel_admin_groups SET sync_status='synced',updated_at=?
                             WHERE admin_id=? AND panel_id=?""", (int(time.time()), row["admin_id"], pid))
            results.append(dict(email=row["email"], admin_id=row["admin_id"], panel_id=pid, ok=True))
        except Exception as exc:
            with db() as c:
                ensure_admin_group_mapping(c, row["admin_id"], pid, group_name)
                c.execute("""UPDATE panel_admin_groups SET sync_status='error',updated_at=?
                             WHERE admin_id=? AND panel_id=?""", (int(time.time()), row["admin_id"], pid))
            results.append(dict(email=row["email"], admin_id=row["admin_id"], panel_id=pid,
                                ok=False, error=str(exc)[:240]))
    return jsonify(ok=all(x["ok"] for x in results), total=len(results),
                   synced=sum(1 for x in results if x["ok"]), results=results)


PASSWORD_SPECIALS = "!@#$"


def password_policy_error(pw):
    """Admin password rules: at least 8 characters, 2 uppercase letters, 1 lowercase letter,
    1 digit and 1 of ! @ # $. Returns a Persian error message, or None when the password is valid."""
    s = "" if pw is None else str(pw)
    missing = []
    if len(s) < 8:
        missing.append("حداقل ۸ کاراکتر")
    if sum(1 for ch in s if "A" <= ch <= "Z") < 2:
        missing.append("حداقل ۲ حرف بزرگ انگلیسی")
    if not any("a" <= ch <= "z" for ch in s):
        missing.append("حداقل ۱ حرف کوچک انگلیسی")
    if not any("0" <= ch <= "9" for ch in s):
        missing.append("حداقل ۱ عدد")
    if not any(ch in PASSWORD_SPECIALS for ch in s):
        missing.append("حداقل یکی از علامت‌های ! @ # $")
    return ("رمز باید این شرایط را داشته باشد: " + "، ".join(missing)) if missing else None


def _admin_write_fields(d):
    if not isinstance(d, dict):
        raise ValueError("ساختار درخواست نامعتبر است")
    out = dict(d)
    for key, lo, hi in (("volume", 0, 1e9), ("coef", 0.000001, 1000), ("max_clients", 0, 1e6)):
        if key in d:
            try:
                if isinstance(d[key], bool):
                    raise ValueError
                v = float(d[key])
                if not math.isfinite(v) or not lo <= v <= hi or (key == "max_clients" and not v.is_integer()):
                    raise ValueError
            except (TypeError, ValueError, OverflowError):
                raise ValueError(f"مقدار {key} نامعتبر است")
            out[key] = int(v) if key == "max_clients" else v
    for key in ("active", "can_set_client_coef"):
        if key in d:
            v = d[key]
            if isinstance(v, str):
                v = v.strip().lower()
                if v in ("true", "1", "on", "yes"):
                    v = True
                elif v in ("false", "0", "off", "no"):
                    v = False
            if type(v) not in (int, bool, float) or v not in (0, 1):
                raise ValueError(f"مقدار {key} نامعتبر است")
            out[key] = bool(v)
    if "permissions" in d and not isinstance(d["permissions"], dict):
        raise ValueError("سطح دسترسی نامعتبر است")
    if "account_type" in d and d["account_type"] not in core.ACCOUNT_TYPES:
        raise ValueError("نوع حساب نامعتبر است")
    return out


@app.post("/api/admins")
@auth(owner=True)
def admins_add():
    try:
        d = _admin_write_fields(request.get_json(silent=True))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    name = str(d.get("username") or "").strip()
    if not name or len(name) > 40:
        return jsonify(error="نام کاربری لازم است (حداکثر ۴۰ کاراکتر)"), 400
    pw_error = password_policy_error(d.get("password"))
    if pw_error:
        return jsonify(error=pw_error), 400
    if name.casefold() == OWNER_USER.casefold():
        return jsonify(error="نام کاربری رزرو شده"), 400
    try:
        allowed = parse_allowed(d.get("allowed"))
    except ValueError:
        return jsonify(error="فرمت اینباندهای مجاز نامعتبر"), 400
    try:
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM admins WHERE username=? COLLATE NOCASE", (name,)).fetchone():
                return jsonify(error="نام کاربری تکراری"), 400
            cur = c.execute("INSERT INTO admins(username,pw,coef,max_clients,volume,created_at,allowed,can_set_client_coef,account_type,permissions,active) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (name, generate_password_hash(str(d["password"])),
                       num(d.get("coef", 1), 1, 0.000001, 1000), int(num(d.get("max_clients"), 0, 0, 1e6)), num(d.get("volume"), 0, 0, 1e9),
                       int(time.time()), allowed, int(bool(d.get("can_set_client_coef", False))), "manager" if d.get("account_type") == "manager" else "admin", json.dumps(core.sanitize_policy(d.get("permissions"), partial=True), ensure_ascii=False), int(d.get("active", True))))
            for panel in c.execute("SELECT id FROM panels").fetchall():
                ensure_admin_group_mapping(c, cur.lastrowid, panel["id"], name)
    except sqlite3.IntegrityError:
        return jsonify(error="نام کاربری تکراری"), 400
    audit("admin_add", name)
    return jsonify(ok=1)


def _apply_admin_coef_to_clients(aid, coef):
    """An admin that may not set per-client coefficients uses its own. When that coefficient changes,
    every client of the admin gets the new 3x-ui quota (base volume / coefficient) and the stored coefficient."""
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT email,panel_id,inbound,volume FROM clients WHERE admin_id=?", (int(aid),))]
    out = {"total": len(rows), "updated": 0, "failed": []}
    for r in rows:
        try:
            p = panel_row(int(r["panel_id"] or 0))
            if not p:
                raise XErr("پنل کاربر پیدا نشد")
            quota = _effective_quota_bytes(float(r["volume"] or 0), coef)
            if str(p.get("ptype") or "xui").lower() == "pasarguard":
                bindings = _mp_bound_panels(r["email"])
                remote_id = next((b["remote_id"] for b in bindings if b["panel_id"] == p["id"]), "")
                if PM.provider(p["id"]).update_user(r["email"], remote_id, quota_bytes=quota) is False:
                    raise XErr("تغییر حجم پاسارگارد تأیید نشد")
            elif push_client(p, r["email"], int(r["inbound"] or 0), totalGB=quota) == "pending":
                raise XErr("تغییر حجم پنل هنوز تأیید نشده است")
            fanout = _mp_fanout(r["email"], exclude_pid=p["id"], quota_bytes=quota)
            with db() as c:
                c.execute("UPDATE clients SET coef=? WHERE email=? AND admin_id=?", (coef, r["email"], aid))
            failed = {k:v.get("error","") for k,v in fanout.items() if not v["ok"]}
            if failed:
                out["failed"].append({"email":r["email"], "panels":failed, "error":"بعضی پنل‌های فرعی به‌روزرسانی نشدند"})
                continue
            out["updated"] += 1
        except Exception as e:
            out["failed"].append({"email": r["email"], "error": str(e)[:200]})
    return out


@app.put("/api/admins/<int:i>")
@auth(owner=True)
def admins_edit(i):
    try:
        d = _admin_write_fields(request.get_json(silent=True))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    # Password is immutable during ordinary edits. Only a non-empty, explicitly
    # supplied new password may replace the stored hash. Never hash blank/autofill data.
    new_password = str(d.get("password") or "").strip() if "password" in d else ""
    if new_password:
        pw_error = password_policy_error(new_password)
        if pw_error:
            return jsonify(error=pw_error), 400
    new_username = str(d.get("username") or "").strip() if "username" in d else None
    if new_username is not None and (not new_username or len(new_username) > 40 or new_username.casefold() == OWNER_USER.casefold()):
        return jsonify(error="نام کاربری نامعتبر یا رزرو شده است"), 400
    try:
        allowed = parse_allowed(d["allowed"]) if "allowed" in d else False
    except ValueError:
        return jsonify(error="فرمت نامعتبر"), 400
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        old = c.execute("SELECT username,allowed,coef,can_set_client_coef,volume,active FROM admins WHERE id=?", (i,)).fetchone()
        if not old:
            return jsonify(error="ادمین پیدا نشد"), 404
        if new_username is not None and new_username != old["username"]:
            if c.execute("SELECT 1 FROM admins WHERE username=? COLLATE NOCASE AND id<>?", (new_username, i)).fetchone():
                return jsonify(error="نام کاربری تکراری است"), 400
            c.execute("UPDATE admins SET username=? WHERE id=?", (new_username, i))
            c.execute("UPDATE clients SET group_name=? WHERE admin_id=?", (new_username, i))
            now = int(time.time())
            c.execute("""UPDATE panel_admin_groups SET group_name=?,sync_status='pending',updated_at=?
                         WHERE admin_id=?""", (new_username, now, i))
        if "volume" in d:
            before, after = float(old["volume"] or 0), round(d["volume"], 6)
            c.execute("UPDATE admins SET volume=? WHERE id=?", (after, i))
            if abs(after - before) > 1e-9:
                c.execute("INSERT INTO admin_credit_log(ts,admin_id,delta_gb,balance_before,balance_after,kind,note,by_user) VALUES(?,?,?,?,?,?,?,?)",
                          (int(time.time()), i, round(after-before,6), before, after, "manual_set", "admin_edit", session["u"]["name"]))
        if "coef" in d:
            c.execute("UPDATE admins SET coef=? WHERE id=?", (num(d["coef"], 1, 0.000001, 1000), i))
        if "active" in d:
            # Deactivation revokes all old browser sessions even if the account is later re-enabled.
            c.execute("UPDATE admins SET active=?,session_epoch=session_epoch+? WHERE id=?",
                      (int(d["active"]), int(bool(old["active"]) and not d["active"]), i))
        if "can_set_client_coef" in d:
            c.execute("UPDATE admins SET can_set_client_coef=? WHERE id=?", (int(bool(d["can_set_client_coef"])), i))
        if "account_type" in d:
            c.execute("UPDATE admins SET account_type=? WHERE id=?", ("manager" if d["account_type"] == "manager" else "admin", i))
        if "permissions" in d and isinstance(d["permissions"], dict):
            c.execute("UPDATE admins SET permissions=? WHERE id=?", (json.dumps(core.sanitize_policy(d["permissions"], partial=True), ensure_ascii=False), i))
        if "max_clients" in d:
            c.execute("UPDATE admins SET max_clients=? WHERE id=?", (int(num(d["max_clients"], 0, 0, 1e6)), i))
        if allowed is not False:
            c.execute("UPDATE admins SET allowed=? WHERE id=?", (allowed, i))
        if new_password:
            c.execute("UPDATE admins SET pw=? WHERE id=?", (generate_password_hash(new_password), i))
    audit("admin_edit", str(i))
    # Apply the change before returning. A daemon-thread sync could fail after the
    # HTTP response and the UI would report success without exposing the panel error.
    sync_result = None
    if allowed is not False and allowed is not None:
        sync_result = _sync_admin_inbounds(
            i, old["allowed"], allowed, session["u"].get("name", "-")
        )
    # The owner can also change an admin's prepaid balance from the ordinary
    # edit form. Apply the same remote-client state reconciliation used by the
    # dedicated credit endpoint so a manual set-to-zero disables clients now,
    # and a manual top-up restores only clients disabled by this mechanism.
    coef_sync = None
    new_can = bool(d["can_set_client_coef"]) if "can_set_client_coef" in d else bool(old["can_set_client_coef"])
    coef_changed = "coef" in d and abs(num(d["coef"], 1, 0.000001, 1000) - float(old["coef"] or 1)) > 1e-12
    if not new_can and (coef_changed or bool(old["can_set_client_coef"])):
        with db() as c:
            cur = c.execute("SELECT coef FROM admins WHERE id=?", (i,)).fetchone()
        coef_sync = _apply_admin_coef_to_clients(i, float(cur["coef"] or 1))
    credit_sync = _reconcile_admin_credit_clients(i) if "volume" in d else None
    return jsonify(ok=1, inbound_sync=sync_result, credit_sync=credit_sync, coef_sync=coef_sync)


@app.post("/api/admins/<int:i>/sync-inbounds")
@auth(owner=True)
def admins_sync_inbounds(i):
    """Apply the admin's inbound list to all of the admin's existing clients right now."""
    with db() as c:
        row = c.execute("SELECT allowed FROM admins WHERE id=?", (i,)).fetchone()
    if not row:
        return jsonify(error="ادمین پیدا نشد"), 404
    if row["allowed"] is None:
        return jsonify(error="این ادمین روی «همه اینباندها» است؛ ابتدا اینباندهای مجاز را مشخص کنید"), 400
    stats = _sync_admin_inbounds(i, None, row["allowed"], session["u"].get("name", "-"))
    return jsonify(ok=1 if stats["failed"] == 0 else 0, **stats)


@app.delete("/api/admins/<int:i>")
@auth(owner=True)
def admins_del(i):
    with db() as c:
        target = c.execute("SELECT id,active FROM admins WHERE id=?", (i,)).fetchone()
        if not target:
            return jsonify(error="ادمین پیدا نشد"), 404
        if i == session.get("u", {}).get("id"):
            return jsonify(error="نمی‌توانید حساب فعلی را حذف کنید"), 400
        if target["active"] and c.execute("SELECT COUNT(*) FROM admins WHERE active=1").fetchone()[0] <= 1:
            return jsonify(error="حذف آخرین ادمین فعال مجاز نیست"), 400
        owned_rows = [dict(r) for r in c.execute("SELECT email,panel_id,inbound FROM clients WHERE admin_id=?", (i,))]
    # The admin's clients go to the owner (no admin). Under the usage lock, so the poller cannot
    # bill them to the deleted admin in between: the admin gets back every charge for its clients,
    # the owner takes them over without charge, then the admin row is removed.
    moved, touched = 0, set()
    with _usage_account_lock:
        with db() as c:
            now = int(time.time())
            for r in owned_rows:
                c.execute("UPDATE clients SET admin_id=0, group_name='' WHERE email=? AND admin_id=?", (r["email"], i))
                c.execute("INSERT INTO client_admin_history(email,old_admin_id,new_admin_id,changed_at,changed_by) VALUES(?,?,?,?,?)",
                          (r["email"], i, 0, now, str(session.get("u", {}).get("name") or "owner")))
        for r in owned_rows:
            try:
                _transfer_client_billing(int(r["panel_id"] or 0), r["email"], i, 0, touched)
                moved += 1
            except Exception:
                log.exception("admin delete: moving client %s to owner failed", r["email"])
        with db() as c:
            c.execute("DELETE FROM panel_admin_groups WHERE admin_id=?", (i,))
            c.execute("UPDATE api_keys SET is_active=0 WHERE owner_admin_id=?", (i,))   # a deleted admin's keys never come back to life
            c.execute("DELETE FROM admins WHERE id=?", (i,))
    # Clear the admin group on the panels so the users no longer appear under the deleted admin.
    panel_failed = []
    for r in owned_rows:
        try:
            p = panel_row(int(r["panel_id"] or 0))
            if p and str(p.get("ptype") or "xui").lower() != "pasarguard":
                push_client(p, r["email"], int(r["inbound"] or 0), group="")
        except Exception as e:
            panel_failed.append({"email": r["email"], "error": str(e)[:200]})
    audit("admin_delete", i, True, f"clients_moved_to_owner={moved}")
    return jsonify(ok=1, moved=moved, panel_failed=panel_failed)



def admin_allows(admin_id, panel_id, inbound_id):
    """Return whether an administrator may use this panel inbound.

    NULL means unrestricted (legacy accounts); an empty list means no access.
    """
    with db() as conn:
        row = conn.execute("SELECT allowed,active FROM admins WHERE id=?", (int(admin_id),)).fetchone()
    if not row or not row["active"]:
        return False
    if row["allowed"] is None:
        return True
    try:
        allowed = _decoded_allowed(row["allowed"])
        return f"{int(panel_id)}:{int(inbound_id)}" in allowed
    except (TypeError, ValueError, json.JSONDecodeError):
        return False


def admin_allows_group(admin_id, panel_id, group_id):
    """Whether an administrator may use this PasarGuard panel group ("pid:g<gid>")."""
    with db() as conn:
        row = conn.execute("SELECT allowed,active FROM admins WHERE id=?", (int(admin_id),)).fetchone()
    if not row or not row["active"]:
        return False
    if row["allowed"] is None:
        return True
    try:
        allowed = _decoded_allowed(row["allowed"])
        return f"{int(panel_id)}:g{int(group_id)}" in allowed
    except (TypeError, ValueError, json.JSONDecodeError):
        return False


# ---- حجم مشترک بین پنل‌ها (TrafficAggregator) ------------------------------
# مصرف هر پنل از اسنپ‌شات پس‌زمینه خوانده می‌شود؛ جمع مصرف واقعی با سهمیه واقعی
# (پس از ضریب) مقایسه و سهمیه باقی‌مانده به‌صورت امن روی هر پنل توزیع می‌شود.
# strict: سهمیه هر پنل = مصرف همان پنل + باقی‌مانده تجمیعی (هیچ پنلی بیشتر از
#         باقی‌مانده سرویس نمی‌دهد؛ هم‌زمانیِ مصرف بین پنل‌ها تا یک بازهٔ همگام‌سازی
#         همگرا می‌شود). full: سهمیه کامل روی هر پنل + قفل همگانی هنگام اتمام.

def _mp_shared_mode():
    try:
        v = _setting_get("mp_shared_quota_mode", "strict") or "strict"
    except Exception:
        v = "strict"
    return v if v in ("strict", "full", "off") else "strict"


def _mp_multi_clients():
    with db() as c:
        rows = c.execute("""SELECT email FROM client_panel_bindings GROUP BY email
                            HAVING COUNT(DISTINCT panel_id) > 1""").fetchall()
    return [r["email"] for r in rows]


def _mp_usage_store(email, usage, used_sum, real_total):
    """Persist per-panel usage snapshots + history samples (per panel + aggregate).

    ``client_usage_snapshots`` keeps the last known state per (email, panel);
    ``client_usage_history`` keeps a time series — one row per panel plus an
    aggregate row (panel_id=0, aggregate=1) — so per-panel and total history
    are both preserved without re-reading the panels.
    """
    now = int(time.time())
    with db() as c:
        for pid, u in usage.items():
            used_i = int(max(0, num(u.get("used"), 0)))
            total_i = int(max(0, num(u.get("total"), 0)))
            c.execute("""INSERT INTO client_usage_snapshots(email,panel_id,used_bytes,total_bytes,expire_ms,status,remote_id,snap_ts)
                         VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(email,panel_id) DO UPDATE SET
                         used_bytes=excluded.used_bytes,total_bytes=excluded.total_bytes,expire_ms=excluded.expire_ms,
                         status=excluded.status,remote_id=excluded.remote_id,snap_ts=excluded.snap_ts""",
                      (email, pid, used_i, total_i, int(num(u.get("expire_ms"), 0)),
                       str(u.get("status") or ""), "", now))
            last = c.execute("""SELECT ts,used_bytes FROM client_usage_history
                                WHERE email=? AND panel_id=? AND aggregate=0 ORDER BY ts DESC LIMIT 1""",
                             (email, pid)).fetchone()
            changed = last is None or int(last["used_bytes"]) != used_i
            stale = last is None or now - int(last["ts"]) >= 300
            if changed or stale:                      # sample on change + 5-min heartbeat per panel
                c.execute("""INSERT INTO client_usage_history(ts,email,panel_id,used_bytes,total_bytes,aggregate)
                             VALUES(?,?,?,?,?,0)""", (now, email, pid, used_i, total_i))
        last_agg = c.execute("""SELECT ts,used_bytes FROM client_usage_history
                                WHERE email=? AND aggregate=1 ORDER BY ts DESC LIMIT 1""", (email,)).fetchone()
        if last_agg is None or int(last_agg["used_bytes"]) != used_sum or now - int(last_agg["ts"]) >= 300:
            c.execute("""INSERT INTO client_usage_history(ts,email,panel_id,used_bytes,total_bytes,aggregate)
                         VALUES(?,?,0,?,?,1)""", (now, email, used_sum, real_total))


def _mp_quota_enforce(email, mode):
    """One enforcement cycle for one multi-panel user. Returns actions taken."""
    with db() as c:
        r = c.execute("SELECT volume,coef FROM clients WHERE email=?", (email,)).fetchone()
    if not r:
        return []
    vol, coef = float(r["volume"] or 0), _coef_or_1(r["coef"])
    real_total = _effective_quota_bytes(vol, coef)
    if vol <= 0 or real_total <= 0:
        return []                       # unlimited: nothing to enforce
    usage = _mp_usage_from_snapshots(email)
    used_sum = sum(u.get("used") or 0 for u in usage.values())
    try:
        _mp_usage_store(email, usage, int(used_sum), int(real_total))
    except Exception:
        log.exception("usage snapshot store failed for %s", email)
    remaining = real_total - used_sum
    acts = []
    for pid, u in usage.items():
        if not u.get("reachable"):
            continue
        used_i = int(u.get("used") or 0)
        panel_total = int(u.get("total") or 0)
        if mode == "strict":
            want = used_i + max(0, remaining)
        else:
            want = real_total
        if remaining <= 0:
            want = used_i               # exhausted: freeze this panel at its usage
        if panel_total and abs(panel_total - want) <= 1024 * 512:
            if str(_mp_binding_error(email, pid) or "").startswith("quota: "):
                _mp_binding_status(email, pid, "synced", "")
            continue                    # already in sync (0.5 MB tolerance) — no write
        try:
            dp = _decrypted_panel(pid)
            prov = _providers.get_provider(dp)
            prov.update_user(email, next((b["remote_id"] for b in _mp_bound_panels(email)
                                          if b["panel_id"] == pid), ""),
                             quota_bytes=want)
            _mp_binding_status(email, pid, "synced", "")
            acts.append(dict(panel_id=pid, quota_bytes=want))
        except Exception as e:
            prev = _mp_binding_error(email, pid)
            if prev is None or prev.startswith("quota: "):     # never hide an older non-quota failure
                _mp_binding_status(email, pid, "error", "quota: " + str(e)[:200])
    return acts


def _mp_quota_loop():
    interval = max(30, int(num(os.getenv("AMPANEL_MP_SYNC_SECONDS", "60"), 60, 30, 3600)))
    while True:
        time.sleep(interval)
        try:
            mode = _mp_shared_mode()
            if mode == "off":
                continue
            for email in _mp_multi_clients():
                try:
                    _mp_quota_enforce(email, mode)
                except Exception:
                    log.exception("shared-quota enforcement failed for %s", email)
        except Exception:
            log.exception("multi-panel quota loop iteration failed")


def _start_mp_quota_loop():
    if not any(t.name == "ampanel-mp-quota" and t.is_alive() for t in threading.enumerate()):
        threading.Thread(target=_mp_quota_loop, name="ampanel-mp-quota", daemon=True).start()


@app.get("/api/inbounds")
@auth()
def inbounds_list():
    u = session["u"]
    pid = int(num(request.args.get("panel")))
    p = panel_row(pid)
    if not p:
        return jsonify([])
    if u["role"] == "owner" and request.args.get("all") == "1":
        # Admin-inbound picker must never expose inbounds disabled in the main panel.
        # Pull fresh panel state so disabled entries are excluded immediately.
        return jsonify([dict(id=i["id"], remark=i.get("remark", ""), protocol=i.get("protocol", ""), port=i.get("port"),
                             enable=True) for i in inbounds(p, fresh=True) if not ib_disabled(i)])
    return jsonify([dict(id=i["id"], remark=i.get("remark", ""), protocol=i.get("protocol", ""), port=i.get("port"))
                    for i in inbounds(p) if not ib_disabled(i) and (u["role"] == "owner" or admin_allows(u["id"], pid, i["id"]))])



@app.get("/panel/api/inbounds/list")
@auth()
def xui_compat_inbounds_list():
    """سازگاری با رباتی که AMPanel را مثل 3x-ui تست می‌کند (GET /panel/api/inbounds/list با Bearer).
    فقط فیلدهای غیرحساس برمی‌گردد (بدون تنظیمات/UUID/رمز کلاینت‌ها). ?panel=<id> اختیاری است."""
    u = session["u"]
    pid = int(num(request.args.get("panel")))
    p = panel_row(pid) if pid else first_panel()
    if not p:
        return jsonify(success=True, msg="", obj=[])
    obj = [dict(id=i["id"], remark=i.get("remark", ""), protocol=i.get("protocol", ""), port=i.get("port"),
                enable=not ib_disabled(i))
           for i in inbounds(p)
           if u["role"] == "owner" or admin_allows(u["id"], p["id"], i["id"])]
    return jsonify(success=True, msg="", obj=obj)


def remote_clients(p, fresh=True):
    out = {}

    def ent(em, ib):
        return out.setdefault(em, dict(email=em, total=0, expiryTime=0, enable=True, up=0, down=0,
                                       inbound=ib, uid="", subId="", ibs=[], tgId=""))

    # Legacy 3x-ui exposes clientStats per inbound. A client assigned to several
    # inbounds has one counter pair per inbound; overwriting here silently billed
    # only whichever inbound happened to be processed last.
    for i in inbounds(p, fresh=fresh):
        for c in _settings_clients(i):
            if c.get("email"):
                o = ent(c["email"], i["id"])
                if i["id"] not in o["ibs"]:
                    o["ibs"].append(i["id"])
                o.update(total=c.get("totalGB") or o["total"],
                         expiryTime=c.get("expiryTime") or o["expiryTime"],
                         enable=c.get("enable", True),
                         uid=o["uid"] or c.get("id") or c.get("password") or c["email"],
                         subId=c.get("subId") or o["subId"],
                         tgId=c.get("tgId") or o["tgId"])
        for stat in (i.get("clientStats") or []):
            email = str(stat.get("email") or "").strip()
            if not email:
                continue
            o = ent(email, i["id"])
            if i["id"] not in o["ibs"]:
                o["ibs"].append(i["id"])
            o["up"] += max(0, int(num(stat.get("up"), 0)))
            o["down"] += max(0, int(num(stat.get("down"), 0)))
            o.update(enable=stat.get("enable", o["enable"]),
                     expiryTime=(stat.get("expiryTime") if stat.get("expiryTime") not in (None, 0, "0", "") else o["expiryTime"]))
            o["total"] = o["total"] or stat.get("total") or 0

    try:
        # The modern clients/list endpoint reports one panel-wide counter per
        # client. When available it is authoritative (including a genuine zero);
        # otherwise retain the sum collected from the individual inbounds.
        for stat in (clist(p) if modern(p) else []):
            if stat.get("email"):
                ib = (stat.get("inbounds") or [0])[0]
                o = ent(stat["email"], ib)
                for x in stat.get("inbounds") or []:
                    if x not in o["ibs"]:
                        o["ibs"].append(x)
                if stat.get("up") is not None:
                    o["up"] = max(0, int(num(stat.get("up"), 0)))
                if stat.get("down") is not None:
                    o["down"] = max(0, int(num(stat.get("down"), 0)))
                o.update(total=stat.get("total") or o["total"],
                         expiryTime=stat.get("expiryTime") or o["expiryTime"],
                         enable=stat.get("enable", o["enable"]),
                         subId=stat.get("subId") or o["subId"])
    except XErr as e:
        log.warning("panel %s clients/list unavailable (inbound data still used): %s", p.get("id"), str(e)[:160])
    # 3x-ui normally returns milliseconds; normalize second-based fork responses so
    # AMPanel compares the same absolute timestamp as the Sanaei panel. Negative
    # expiry values are relative-after-first-use durations and must remain untouched.
    for client in out.values():
        exp = num(client.get("expiryTime"), 0)
        if exp > 0 and exp < 100_000_000_000:
            client["expiryTime"] = int(exp * 1000)
    return out


PG_ONLINE_WINDOW = 120  # seconds since online_at during which a PasarGuard user counts as online


def _pg_is_recent(value, now):
    """True when a PasarGuard ``online_at`` timestamp (ISO; naive means UTC) is recent."""
    try:
        at = datetime.fromisoformat(str(value or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return False
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return 0 <= now - at.timestamp() <= PG_ONLINE_WINDOW


def _pg_online_names(users):
    now = time.time()
    return {str(u["username"]) for u in users
            if isinstance(u, dict) and u.get("username") and _pg_is_recent(u.get("online_at"), now)}


def online_emails(p):
    """ایمیل‌های آنلاین واقعی 3x-ui؛ پاسخ کوتاه‌مدت cache می‌شود، خطا هرگز صفر آنلاین تلقی نمی‌شود."""
    pid = p["id"]
    if str(p.get("ptype") or "xui").strip().lower() == "pasarguard":
        # PasarGuard has no "onlines" endpoint: the snapshot derives it from online_at.
        snap = SYNC.ensure(pid) or {}
        if snap.get("status") == "error":
            ONLERR[pid] = (time.time(), str(snap.get("error") or "پنل در دسترس نیست")[:240])
            return None
        if snap.get("online") is None or time.time() - (snap.get("last_sync") or 0) > PG_ONLINE_WINDOW:
            return None
        ONLERR.pop(pid, None)
        return set(snap["online"])
    cached = ONLC.get(pid)
    if cached and time.time() - cached[0] < 3:
        return cached[1]
    try:
        # 3x-ui releases differ: newer builds may expose /clients/onlines,
        # while older builds use /inbounds/onlines. Try both before reporting unknown.
        response = None
        last_error = None
        for endpoint in ("/panel/api/clients/onlines", "/panel/api/inbounds/onlines"):
            try:
                candidate = jx(xui(p, "POST", endpoint))
                if isinstance(candidate, dict) and candidate.get("success"):
                    response = candidate
                    break
                last_error = candidate.get("msg") if isinstance(candidate, dict) else "invalid response"
            except XNotFound as exc:
                last_error = str(exc)
                continue
        if response is None:
            raise XErr(str(last_error or "online endpoint unavailable"))
        payload = response.get("obj") if isinstance(response, dict) else None
        # Versions/forks of 3x-ui differ in how the onlines payload is shaped.
        # Normalize common list and wrapped-object forms, preserving original email
        # spelling for display; comparisons are case-insensitive in _is_online().
        if isinstance(payload, dict):
            for key in ("onlines", "online", "clients", "emails", "data", "list", "items"):
                if isinstance(payload.get(key), list):
                    payload = payload[key]
                    break
            else:
                # Some forks wrap the actual result one level deeper.
                nested = next((v for v in payload.values() if isinstance(v, dict) and
                               any(isinstance(v.get(k), list) for k in ("onlines", "online", "clients", "emails", "data", "list", "items"))), None)
                if nested:
                    payload = next(v for k, v in nested.items() if k in ("onlines", "online", "clients", "emails", "data", "list", "items") and isinstance(v, list))
        if isinstance(payload, list):
            result = set()
            for item in payload:
                if isinstance(item, dict):
                    item = item.get("email") or item.get("clientEmail") or item.get("name") or ""
                email = str(item).strip()
                if email and email.casefold() not in ("none", "null"):
                    result.add(email)
            ONLC[pid] = (time.time(), result)
            ONLERR.pop(pid, None)
            return result
        # Explicit empty response is different from an unexpected API response.
        if payload is None and isinstance(response, dict) and response.get("success") is True:
            ONLC[pid] = (time.time(), set())
            ONLERR.pop(pid, None)
            return set()
        api_msg = response.get("msg") if isinstance(response, dict) else None
        reason = (f"خطای API آنلاین: {str(api_msg)[:180]}" if api_msg else
                  f"پاسخ API آنلاین ساختار قابل‌شناسایی ندارد (نوع: {type(payload).__name__})")
        ONLERR[pid] = (time.time(), reason)
        log.warning("panel %s returned unexpected online payload type=%s", pid, type(payload).__name__)
        return None
    except Exception as e:
        reason = str(e)[:240] if isinstance(e, XErr) else classify(e) if isinstance(e, requests.RequestException) else type(e).__name__
        ONLERR[pid] = (time.time(), reason)
        log.warning("panel %s online API failed: %s", pid, reason)
        if cached and time.time() - cached[0] < 15:
            return cached[1]
        return None


# ---- همگام‌سازی مستقل هر پنل (snapshot پس‌زمینه) ----------------------------------------
IB_ENDPOINTS = (("GET", "/panel/api/inbounds/list"), ("POST", "/panel/inbound/list"), ("POST", "/xui/inbound/list"))
_IB_PATH, _MODERN = {}, {}          # آخرین مسیر موفق اینباند / وضعیت API جدید کلاینت‌ها برای هر پنل
MODERN_RECHECK = 600                 # پنل بدون API جدید هر ۱۰ دقیقه یک‌بار دوباره بررسی می‌شود


def _etype(msg):
    m = str(msg or "")
    low = m.lower()
    for key, name in (("timeout", "timeout"), ("dns", "dns"), ("connection refused", "refused"),
                      ("ssl", "ssl"), ("ریدایرکت", "redirect"), ("json", "invalid_json"),
                      ("api token", "auth"), ("نام کاربری", "auth"), ("دسترسی به پنل رد", "auth"),
                      ("ورود 3x-ui", "auth"), ("http ", "http"), ("پیدا نشد", "not_found"),
                      ("ناموفق", "api_failed")):
        if key in low:
            return name
    return "network" if "اتصال" in m else "unknown"


def _xj(p, method, path, eps):
    """یک درخواست 3x-ui با اعتبارسنجی کامل (HTTP، JSON، success) و ثبت دقیق در لاگ/diagnostics.
    هیچ خطایی به لیست خالی تبدیل نمی‌شود؛ یا JSON معتبر برمی‌گردد یا استثنا."""
    d = dict(endpoint=path, method=method, ok=False, http=None, ms=0, error=None, error_type=None,
             count=None, auth=None)
    t0 = time.time()
    try:
        r = xui(p, method, path)
        d["http"] = r.status_code
        if r.status_code in (404, 405):
            raise XNotFound(f"مسیر API «{path}» پیدا نشد")
        if r.status_code >= 400:
            raise XErr(f"HTTP {r.status_code} از «{path}»")
        try:
            j = r.json()
        except ValueError:
            raise XErr(f"پاسخ غیر JSON از «{path}»")
        if not isinstance(j, dict):
            raise XErr(f"ساختار JSON نامعتبر از «{path}»")
        if j.get("success") is False:
            raise XErr(f"API ناموفق «{path}»: {str(j.get('msg') or '')[:120]}")
        d.update(ok=True, auth="ok")
        return j
    except XNotFound as e:
        d.update(error=str(e)[:200], error_type="not_found")
        raise
    except Exception as e:
        msg = str(e)[:200] if isinstance(e, XErr) else f"{type(e).__name__}"
        d.update(error=msg, error_type=_etype(msg))
        d["auth"] = "failed" if d["error_type"] == "auth" else None
        raise
    finally:
        d["ms"] = int((time.time() - t0) * 1000)
        eps.append(d)
        log.info("xui panel=%s endpoint=%s method=%s ms=%s http=%s ok=%s error_type=%s auth=%s",
                 p.get("id"), path, method, d["ms"], d["http"], d["ok"], d["error_type"], d["auth"])


# ---- Multi-provider panel layer (providers/ package) ----
# The 3x-ui logic stays exactly where it is.  This section only exposes the
# provider-agnostic surface: xui callables are registered into providers.base,
# panel rows gain ptype/enabled, and the sync fetch dispatches by panel type.

import providers as _providers
from providers.pasarguard import username_error as _pg_username_error
from providers.base import (PanelProviderError, PanelAuthError as _PPAuth,
                            PanelUnreachable as _PPUnreach, PanelResourceError as _PPRes,
                            PanelNotFound as _PPNotFound)


def _decrypted_panel(pid):
    """panels row with decrypted secrets — the only shape providers may receive."""
    p = panel_row(pid)
    if not p:
        return None
    p = dict(p)
    try:
        p["pw"] = dec(p["pw"]) if p.get("pw") else ""
        p["token"] = dec(p["token"]) if p.get("token") else ""
    except XErr:
        return p                      # caller's provider will fail with a clear auth error
    return p


def _xui_prov_test(p):
    """Health probe for 3x-ui equivalent to panels_test, minus the audit/db writes."""
    t0 = time.time()
    ibs = inbounds(p, fresh=True)
    mod = modern(p)
    return dict(ok=True, latency_ms=int((time.time() - t0) * 1000),
                inbounds=len(ibs), clients=len(remote_clients(p, fresh=False)),
                mode="modern" if mod else "legacy", checked_at=int(time.time()))


def _xui_usage_map(p, fresh=False):
    """email -> normalized usage row for one 3x-ui panel (snapshot or live)."""
    out = {}
    for email, s in (remote_clients(p, fresh=fresh) or {}).items():
        exp = num(s.get("expiryTime"), 0)
        out[email] = dict(email=email, remote_id=str(s.get("uid") or email),
                          used=int(max(0, num(s.get("up"), 0) + num(s.get("down"), 0))),
                          total=int(max(0, num(s.get("total"), 0))),
                          expire_ms=int(exp), enabled=bool(s.get("enable", True)),
                          status="active" if s.get("enable", True) else "disabled",
                          sub_token=str(s.get("subId") or ""), lifetime_used=0)
    return out


def _xui_prov_get(p, username):
    s = (remote_clients(p, fresh=False) or {}).get(str(username))
    if not s:
        return None
    exp = num(s.get("expiryTime"), 0)
    return dict(remote_id=str(s.get("uid") or username), username=str(username),
                enabled=bool(s.get("enable", True)), status="active" if s.get("enable", True) else "disabled",
                used=int(max(0, num(s.get("up"), 0) + num(s.get("down"), 0))),
                total=int(max(0, num(s.get("total"), 0))), expire_ms=int(exp),
                group_ids=[int(x) for x in (s.get("ibs") or []) if str(x).isdigit()],
                sub_token=str(s.get("subId") or ""), online_at="", raw=s)


def _xui_prov_create(p, *, username, quota_bytes=0, expire_ms=0, inbound_ids=(),
                     status="active", custom_uuid="", extra=None):
    ibs = sorted({int(x) for x in inbound_ids if str(x).strip().lstrip("-").isdigit()})
    if not ibs:
        raise PanelProviderError("حداقل یک اینباند لازم است")
    ib_list = _inbounds_for_create(p, ibs)
    ibmap = {int(i["id"]): i for i in ib_list if str(i.get("id", "")).lstrip("-").isdigit()}
    bad = set(ibs) - set(ibmap)
    if bad:
        raise PanelProviderError(f"اینباند نامعتبر روی پنل: {sorted(bad)}")
    mod = modern(p)
    subid = secrets.token_hex(8)
    uid = str(custom_uuid) if custom_uuid else str(uuid.uuid4())
    ex = dict(extra or {})
    ex["enable"] = str(status) != "disabled"
    cl = _build_client_payload(uid, str(username), (int(quota_bytes) or 0) / GB,
                               int(expire_ms or 0), subid, "", ex)
    if mod:
        _add_client_modern(p, cl, ibs)
    else:
        _add_client_legacy(p, cl, ibs[0])
    # The 15s list caches predate this user; a read-back right after create must not miss it.
    IBC.pop(p["id"], None); CLC.pop(p["id"], None); _snap_dirty(p["id"])
    return dict(remote_id=str(username), username=str(username), uid=uid, sub_token=subid,
                enabled=str(status) != "disabled", total=int(quota_bytes or 0),
                expire_ms=int(expire_ms or 0), mode="modern" if mod else "legacy")


def _xui_prov_update(p, username, quota_bytes=None, expire_ms=None, enabled=None,
                     inbound_ids=None):
    """Partial client update through the existing push_client pipeline."""
    with db() as c:
        r = c.execute("SELECT * FROM clients WHERE email=?", (str(username),)).fetchone()
        resource = c.execute("SELECT rid FROM client_resource_bindings WHERE email=? AND panel_id=? AND rtype='inbound' ORDER BY rid LIMIT 1",
                             (str(username), p["id"])).fetchone()
    ib0 = None
    if r and int(r["panel_id"] or 0) == p["id"]:
        ib0 = int(r["inbound"] or 0) or None
    if ib0 is None and resource:
        ib0 = int(resource["rid"])
    if ib0 is None and inbound_ids:
        ib0 = int(inbound_ids[0])
    if ib0 is None:
        try:
            ib0 = int((((remote_clients(p, fresh=False).get(str(username)) or {}).get("ibs")) or [0])[0])
        except (IndexError, TypeError, ValueError):
            ib0 = 0
    ch = {}
    if quota_bytes is not None:
        ch["totalGB"] = int(quota_bytes)
    if expire_ms is not None:
        ch["expiryTime"] = int(expire_ms)
    if enabled is not None:
        ch["enable"] = bool(enabled)
    if not ch:
        return True
    push_client(p, str(username), ib0, **ch)
    return True


def _xui_prov_delete(p, username, remote_id=""):
    with db() as c:
        r = c.execute("SELECT inbound,uid FROM clients WHERE email=?", (str(username),)).fetchone()
    ib = int(r["inbound"]) if r and r["inbound"] else 0
    uid = (r["uid"] if r else "") or remote_id or str(username)
    _del_client_remote(p, str(username), ib, uid)
    return True


def _xui_prov_reset(p, username, remote_id=""):
    with db() as c:
        r = c.execute("SELECT inbound,panel_id FROM clients WHERE email=?", (str(username),)).fetchone()
        ids = [row["rid"] for row in c.execute(
            "SELECT rid FROM client_resource_bindings WHERE email=? AND panel_id=? AND rtype='inbound'",
            (str(username), p["id"]))]
    if r and r["panel_id"] == p["id"] and r["inbound"]:
        ids.append(r["inbound"])
    qe = quote(str(username), safe="")
    # Prefer the global client endpoint; older 3x-ui releases have inbound endpoints.
    paths = [f"/panel/api/clients/resetTraffic/{qe}", f"/panel/api/clients/resetStats/{qe}"]
    for ib in sorted(_int_ids(ids)):
        if ib > 0:
            paths.append(f"/panel/api/inbounds/{ib}/resetClientTraffic/{qe}")
    for path in paths:
        try:
            kwargs = {"json": {"id": str(username), "inbound_id": next(iter(sorted(_int_ids(ids))), 0)}} if "/resetStats/" in path else {}
            result = jx(xui(p, "POST", path, **kwargs))
            if isinstance(result, dict) and result.get("success"):
                return True
        except XErr:
            continue
    raise _providers.PanelProviderError("ریست ترافیک روی پنل 3x-ui ناموفق بود")


def _xui_prov_rename(p, username, new_username):
    """3x-ui rename through the existing push_client pipeline.

    The remote client is located by its (immutable) uuid first — that keeps a
    retried rename working even when the local row already carries the new
    name but a remote panel still has the old one — and by name otherwise.
    """
    uid = ""
    with db() as c:
        r = c.execute("SELECT inbound,uid FROM clients WHERE email=?", (str(new_username),)).fetchone()
    if r:
        uid = str(r["uid"] or "")
    remote = remote_clients(p, fresh=True)
    cur = remote.get(str(username))
    if cur is None and uid:
        for k, v in remote.items():
            if str(v.get("uid") or "") == uid:
                cur = v
                break
    if cur is None:
        raise _PPNotFound(f"کاربر «{username}» در پنل 3x-ui پیدا نشد")
    ibs = cur.get("ibs") or []
    ib = int(ibs[0]) if ibs else (int(r["inbound"]) if r and r["inbound"] else 0)
    if push_client(p, str(cur["email"]), ib, rename_to=str(new_username)) == "pending":
        return dict(pending=True)
    return None


def _xui_client_links(p, username):
    with db() as c:
        r = c.execute("SELECT * FROM clients WHERE email=?", (str(username),)).fetchone()
    if not r:
        return []
    return build_links(p, [dict(r)])


class _XuiBackend:
    fns = {
        "test_panel": _xui_prov_test,
        "list_inbounds": lambda p, fresh=False: inbounds(p, fresh=fresh),
        "inbound_disabled": ib_disabled,
        "create_client": lambda p, **kw: _xui_prov_create(p, **kw),
        "get_client": _xui_prov_get,
        "update_client": lambda p, username, quota_bytes=None, expire_ms=None, enabled=None, inbound_ids=None:
            _xui_prov_update(p, username, quota_bytes=quota_bytes, expire_ms=expire_ms,
                             enabled=enabled, inbound_ids=inbound_ids),
        "reset_traffic": _xui_prov_reset,
        "delete_client": _xui_prov_delete,
        "rename_client": _xui_prov_rename,
        "usage_map": _xui_usage_map,
        "client_links": _xui_client_links,
    }


_providers.register_backend("xui", _XuiBackend())
PM = _providers.PanelManager(_decrypted_panel)


def _pg_dashboard_total(prov, users):
    """Panel-wide traffic for the sidebar: PasarGuard's own dashboard number, else the user sum."""
    try:
        total = prov.system_traffic_total()
    except Exception:
        log.exception("pasarguard system stats failed")
        total = None
    if total is not None:
        return int(total)
    return sum(max(int(u.get("used") or 0), int(u.get("lifetime_used") or 0)) for u in users)


def _pg_panel_fetch(pid):
    """Background snapshot for PasarGuard panels — normalized like _panel_fetch,
    so the existing client table / dashboard keeps rendering from SYNC snapshots."""
    p = _decrypted_panel(pid)
    if not p:
        raise panelsync.SyncError("پنل حذف شده است", error_type="not_found")
    prov = _providers.get_provider(p)
    eps = []
    t0 = time.time()
    try:
        users = prov.list_users(limit=1000)
    except _providers.PanelProviderError as e:
        eps.append(dict(endpoint="/api/users", method="GET", ok=False, http=None,
                        ms=int((time.time() - t0) * 1000), error=str(e)[:200],
                        error_type="api_failed", count=None, auth=None))
        raise panelsync.SyncError(str(e), eps, "api_failed")
    eps.append(dict(endpoint="/api/users", method="GET", ok=True, http=200,
                    ms=int((time.time() - t0) * 1000), error=None, error_type=None,
                    count=len(users), auth="ok"))
    clients = {}
    resources = []
    try:
        resources, _saw = prov.list_resources(fresh=True)
        with db() as c:
            now = int(time.time())
            for r in resources:
                c.execute("""INSERT INTO panel_resources(panel_id,rtype,rid,name,protocol,port,enabled,updated_at)
                             VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(panel_id,rtype,rid) DO UPDATE SET
                             name=excluded.name,protocol=excluded.protocol,port=excluded.port,
                             enabled=excluded.enabled,updated_at=excluded.updated_at""",
                          (pid, r["rtype"], r["rid"], r["name"], r["protocol"], r["port"],
                           1 if r["enabled"] else 0, now))
    except _providers.PanelProviderError as e:
        log.warning("panel %s (pasarguard) group listing failed: %s", pid, str(e)[:160])
    disabled_groups = {r["rid"] for r in resources if not r["enabled"]}
    for u in users:
        em = str(u.get("username") or "")
        if not em:
            continue
        clients[em.casefold()] = dict(
            email=em, total=u.get("total") or 0, expiryTime=u.get("expire_ms") or 0,
            enable=bool(u.get("enabled")), up=0, down=int(u.get("used") or 0),
            inbound=(int(u["group_ids"][0]) if u.get("group_ids") else 0),
            uid=u.get("remote_id") or em, subId=u.get("sub_token") or "",
            ibs=[int(g) for g in (u.get("group_ids") or [])], tgId="")
    with db() as c:
        c.execute("UPDATE panels SET last_ok_at=? WHERE id=?", (int(time.time()), pid))
    return dict(status="connected", error=None, error_type=None, clients=clients,
                inbound_names={r["rid"]: r["name"] for r in resources},
                online=sorted(_pg_online_names(users), key=str.casefold),
                online_error=None, endpoints=eps, warnings=[],
                disabled_inbounds=[int(g) for g in disabled_groups if str(g).isdigit()],
                inbound_totals={}, source="pasarguard",
                # کل مصرف پنل پاسارگارد: دقیقاً همان عدد «Total Traffic» داشبورد خود پاسارگارد
                # (incoming+outgoing از /api/system). اگر پنل آن را نداد، مجموع مصرف تجمعی کاربران.
                live_total=_pg_dashboard_total(prov, users))


def _panel_fetch(pid):
    """کار شبکه‌ای واقعی یک پنل؛ فقط از ترد پس‌زمینه صدا زده می‌شود، نه از درخواست HTTP کاربر."""
    p = panel_row(pid)
    if not p:
        raise panelsync.SyncError("پنل حذف شده است", error_type="not_found")
    if str(p.get("ptype") or "xui").strip().lower() == "pasarguard":
        return _pg_panel_fetch(pid)
    _wait_writes_quiet(pid)
    eps, warnings = [], []
    raw_ib, ib_err = None, None
    order = list(IB_ENDPOINTS)
    pref = _IB_PATH.get(pid)
    if pref in order:
        order.remove(pref)
        order.insert(0, pref)
    for method, path in order:                      # فقط not-found باعث امتحان مسیر قدیمی‌تر می‌شود
        try:
            j = _xj(p, method, path, eps)
            raw_ib = panelsync.as_list(j.get("obj"))
            eps[-1]["count"] = len(raw_ib)
            _IB_PATH[pid] = (method, path)
            break
        except XNotFound:
            continue
        except XErr as e:
            ib_err = e                              # timeout/auth/... : مسیر دیگر سرعت را دو برابر نمی‌کند
            break
    else:
        ib_err = XErr("هیچ‌کدام از مسیرهای لیست اینباند در این نسخه 3x-ui پیدا نشد")

    modern_list, mo_err = [], None
    st = _MODERN.get(pid)
    if not (st and st[0] == "unsupported" and time.time() - st[1] < MODERN_RECHECK):
        try:
            j = _xj(p, "GET", "/panel/api/clients/list", eps)
            modern_list, skipped = panelsync.parse_modern_clients(j.get("obj"))
            eps[-1]["count"] = len(modern_list)
            if skipped:
                warnings.append(f"{skipped} ردیف clients/list بدون ایمیل معتبر نادیده گرفته شد")
            _MODERN[pid] = ("ok", time.time())
        except XNotFound:
            _MODERN[pid] = ("unsupported", time.time())     # نسخه قدیمی؛ خطا نیست
        except XErr as e:
            mo_err = e
    if ib_err is not None and mo_err is not None:
        raise panelsync.SyncError(str(ib_err), eps, _etype(ib_err))
    if raw_ib is None and not modern_list and ib_err is not None and _MODERN.get(pid, ("",))[0] != "ok":
        raise panelsync.SyncError(str(ib_err), eps, _etype(ib_err))

    base, info = panelsync.merge_inbound_clients(raw_ib or [])
    if info["skipped_no_email"]:
        warnings.append(f"{info['skipped_no_email']} کلاینت بدون email در اینباندها نادیده گرفته شد")
    clients = panelsync.combine(base, modern_list)
    if raw_ib is not None:
        IBC[pid] = (time.time(), raw_ib)

    online, online_err, t0 = None, None, time.time()
    try:
        s = online_emails(p)
        if s is None:
            online_err = ONLERR.get(pid, (0, "وضعیت آنلاین در دسترس نیست"))[1]
        else:
            online = sorted(s, key=str.casefold)
    except Exception as e:                           # آنلاین اختیاری است؛ لیست کاربران را خراب نمی‌کند
        online_err = str(e)[:160]
    eps.append(dict(endpoint="onlines", method="POST", ok=online_err is None, http=None,
                    ms=int((time.time() - t0) * 1000), error=online_err, error_type=None if not online_err else _etype(online_err),
                    count=None if online is None else len(online), auth=None))

    err = ib_err or mo_err
    return dict(status="connected" if err is None else "degraded", error=str(err)[:300] if err else None,
                error_type=_etype(err) if err else None, clients=clients, endpoints=eps, warnings=warnings,
                inbound_names={i["id"]: (i.get("remark") or i.get("protocol") or str(i["id"]))
                               for i in (raw_ib or []) if isinstance(i, dict) and i.get("id") is not None},
                online=online, online_error=online_err,
                disabled_inbounds=[int(i["id"]) for i in (raw_ib or []) if isinstance(i, dict) and str(i.get("id", "")).isdigit() and ib_disabled(i)],
                inbound_totals={int(i["id"]): (max(0, panelsync.to_int(i.get("up"))), max(0, panelsync.to_int(i.get("down"))))
                                for i in (raw_ib or []) if isinstance(i, dict) and i.get("id") is not None},
                source="+".join(x for x, ok in (("inbounds", raw_ib is not None), ("clients-api", _MODERN.get(pid, ("",))[0] == "ok")) if ok))


def _all_panel_ids():
    with db() as c:
        return [r["id"] for r in c.execute("SELECT id FROM panels")]


SYNC = panelsync.PanelSync(
    _panel_fetch, _all_panel_ids,
    ttl=float(os.getenv("AMPANEL_SYNC_TTL", "20")),
    idle_stop=float(os.getenv("AMPANEL_SYNC_IDLE_STOP", "0")),
    log=log, background=os.getenv("AMPANEL_SYNC_BG", "1") != "0",
    # The callback runs only after a complete, connected, non-dirty snapshot
    # has been committed, so remote deletions are reconciled automatically.
    on_update=lambda pid, snap: _reconcile_deleted_panel_clients(pid, snap))



_USAGE_POLL_INTERVAL = max(30, int(num(os.getenv("AMPANEL_USAGE_POLL_SECONDS", "60"), 60, 30, 3600)))
_usage_started = False
_usage_start_lock = threading.Lock()
_usage_account_lock = threading.RLock()


def _usage_log(level, event, **kw):
    """One structured, secret-free log line per accounting decision (key=value pairs).

    Only identifiers that are safe to show are accepted: admin id, client e-mail label,
    panel id, inbound ids, byte/GB amounts, ledger transaction id and a result/reason.
    Passwords, API tokens and client UUIDs are never passed in.
    """
    parts = " ".join(f"{k}={json.dumps(v) if isinstance(v, (str, list)) else v}" for k, v in kw.items())
    log.log(level, "usage_accounting event=%s %s", event, parts)


def _account_one_client(c, pid, email, remote, snap_ts, known_inbounds, now, assign_bill=False):
    """Bill one client inside the caller's open transaction. Returns an event dict or None.

    ``assign_bill`` is set only right after a client is assigned to an admin: traffic the
    client already consumed (no prior billing state) is then charged to that admin.
    """
    try:
        up = max(0, int(remote.get("up") or 0))
        down = max(0, int(remote.get("down") or 0))
    except (TypeError, ValueError, OverflowError):
        return dict(status="skipped", reason="invalid_counters", email=email)
    # Same names on unrelated panels are not evidence of common ownership;
    # only the primary panel and explicit bindings may charge this administrator.
    cl = c.execute("""SELECT email,admin_id,inbound,inbounds,coef FROM clients
                    WHERE lower(email)=lower(?) AND (panel_id=? OR EXISTS
                        (SELECT 1 FROM client_panel_bindings b WHERE lower(b.email)=lower(clients.email) AND b.panel_id=?))""",
                   (email,pid,pid)).fetchone()
    if not cl or not int(cl["admin_id"] or 0):
        # No admin now: advance an existing baseline so traffic used while unowned is never
        # billed to whichever admin the client is assigned to later.
        if cl is not None:
            c.execute("UPDATE admin_usage_state SET last_up=?,last_down=?,last_seen=?,snap_ts=MAX(COALESCE(snap_ts,0),?) "
                      "WHERE panel_id=? AND email=?", (up, down, now, snap_ts, pid, str(cl["email"])))
        return None                                   # not an admin-owned client: nothing to bill
    aid = int(cl["admin_id"])
    email = str(cl["email"])                          # one canonical key for state and ledger, whatever the panel's case
    prev = c.execute("SELECT last_up,last_down,snap_ts,seq FROM admin_usage_state WHERE panel_id=? AND email=?", (pid, email)).fetchone()
    # A snapshot that is not newer than the one already applied (duplicate poll, a second
    # worker holding an older cache, a retried request) must never be re-evaluated: an older
    # counter would otherwise look like a counter reset and be billed a second time.
    if prev and snap_ts and float(prev["snap_ts"] or 0) >= snap_ts:
        return dict(status="skipped", reason="snapshot_not_newer", email=email, admin_id=aid)

    res = usage_billing.resolve_billing(c, pid, remote.get("ibs"), cl["inbounds"],
                                        cl["inbound"] or remote.get("inbound"), known_inbounds)
    if not res.ok:
        # Inbound attribution is retained for audit context only; the measured delta is billed 1:1.
        if not prev:
            c.execute("INSERT INTO admin_usage_state(panel_id,email,admin_id,last_up,last_down,last_seen,seq,snap_ts) VALUES(?,?,?,?,?,?,0,?)",
                      (pid, email, aid, up, down, now, snap_ts))
        return dict(status="held", reason=res.reason, email=email, admin_id=aid, inbound_ids=res.inbound_ids)

    old_up, old_down = (int(prev["last_up"]), int(prev["last_down"])) if prev else (up, down)
    seq = int(prev["seq"] or 0) if prev else 0
    if prev:      # a counter decrease is a reset: the new value is the post-reset delta
        du = up - old_up if up >= old_up else up
        dd = down - old_down if down >= old_down else down
    elif assign_bill:   # just assigned to this admin: traffic already consumed is billed now
        du, dd = up, down
    else:         # first observation is a baseline; traffic before any admin ownership is not billed
        du = dd = 0
    delta = max(0, du) + max(0, dd)
    ev = dict(status="baseline" if not prev else "no_change", email=email, admin_id=aid, inbound_id=res.inbound_id,
              inbound_ids=res.inbound_ids, delta_bytes=0)
    new_seq = seq
    if delta > 0:
        used_gb = delta / GB
        # Existing clients remain billable even if their admin account is disabled.
        # Disabling login/management must not silently turn their traffic into
        # unfunded usage while prepaid credit is still available.
        admin = c.execute("SELECT volume,coef FROM admins WHERE id=?", (aid,)).fetchone()
        admin_coef = float(admin["coef"] if admin and admin["coef"] is not None else 1)
        if not math.isfinite(admin_coef) or admin_coef <= 0:
            admin_coef = 1.0
        # ضریبی که روی خود کاربر اعمال شده (همان که حجم واقعی 3x-ui و مصرف نمایشی او را می‌سازد)
        # مبنای کسر اعتبار است؛ اگر ثبت نشده بود ضریب ادمین. بدین‌ترتیب کسر اعتبار = مصرف نمایشی کاربر.
        try:
            client_coef = float(cl["coef"]) if cl["coef"] is not None else admin_coef
        except (TypeError, ValueError):
            client_coef = admin_coef
        if not math.isfinite(client_coef) or client_coef <= 0:
            client_coef = admin_coef
        billable_gb = used_gb * client_coef
        charged, unfunded = usage_billing.split_charge(admin["volume"] if admin else 0, billable_gb)
        new_seq = seq + 1
        # Deterministic key: the same transition of the same client can only ever be recorded once.
        event_key = f"u:{pid}:{email}:{new_seq}" if prev else f"assign:{pid}:{email}:{aid}:{int(snap_ts)}"
        cur = c.execute("INSERT OR IGNORE INTO admin_usage_ledger(event_key,ts,admin_id,email,panel_id,delta_bytes,used_gb,charged_gb,unfunded_gb,reason,inbound_id,billable_gb,inbound_ids,up_bytes,down_bytes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (event_key, now, aid, email, pid, delta, used_gb, charged, unfunded, "usage_sync",
                         res.inbound_id, billable_gb, json.dumps(res.inbound_ids), max(0, du), max(0, dd)))
        if cur.rowcount:
            if charged > 0:
                c.execute("UPDATE admins SET volume=MAX(0,COALESCE(volume,0)-?) WHERE id=?", (charged, aid))
            ev.update(status="charged", tx_id=cur.lastrowid, delta_bytes=delta, used_gb=used_gb,
                      billable_gb=billable_gb, charged_gb=charged, unfunded_gb=unfunded)
        else:
            ev.update(status="skipped", reason="duplicate_event_key", event_key=event_key, delta_bytes=delta)
    c.execute("INSERT INTO admin_usage_state(panel_id,email,admin_id,last_up,last_down,last_seen,seq,snap_ts) VALUES(?,?,?,?,?,?,?,?) "
              "ON CONFLICT(panel_id,email) DO UPDATE SET admin_id=excluded.admin_id,last_up=excluded.last_up,"
              "last_down=excluded.last_down,last_seen=excluded.last_seen,seq=excluded.seq,"
              "snap_ts=MAX(admin_usage_state.snap_ts,excluded.snap_ts)",
              (pid, email, aid, up, down, now, new_seq, snap_ts))
    return ev


def _account_panel_usage(panel_id, snapshot, assign_bill=False):
    """Bill only fresh cumulative 3x-ui counter deltas to the client's current admin.

    Usage is charged as the measured traffic delta x the client's own coefficient (falls back
    to the admin's coefficient); there is no per-inbound weighting.  The whole
    batch runs in one ``BEGIN IMMEDIATE`` transaction (serialised across threads *and*
    gunicorn workers by SQLite), each client in its own SAVEPOINT so one bad row cannot
    abort or half-apply the others.  Ledger event keys are deterministic per client sequence
    number and snapshots carry a timestamp, which together make repeated polling, retries and
    worker restarts idempotent.  Failed/stale snapshots are ignored entirely.
    """
    empty = {"processed": 0, "charged_gb": 0.0, "held": 0, "skipped": 0}
    if (not isinstance(snapshot, dict) or snapshot.get("status") != "connected" or snapshot.get("stale")
            or snapshot.get("dirty") or snapshot.get("refreshing") or snapshot.get("warnings")):
        return empty
    clients = snapshot.get("clients") or {}
    try:
        snap_ts = float(snapshot.get("last_sync") or 0)
    except (TypeError, ValueError):
        snap_ts = 0.0
    known = list((snapshot.get("inbound_names") or {}).keys())
    pid = int(panel_id)
    now = int(time.time())
    out = dict(empty)
    events = []
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            for email, remote in clients.items():
                if not isinstance(remote, dict):
                    continue
                email = str(email)
                c.execute("SAVEPOINT acct_client")
                try:
                    ev = _account_one_client(c, pid, email, remote, snap_ts, known, now, assign_bill=assign_bill)
                    c.execute("RELEASE acct_client")
                except Exception as e:
                    c.execute("ROLLBACK TO acct_client")
                    c.execute("RELEASE acct_client")
                    ev = dict(status="failed", reason=f"{type(e).__name__}", email=email)
                if ev:
                    events.append(ev)
            c.commit()
        except Exception:
            c.rollback()
            _usage_log(logging.ERROR, "batch_rolled_back", panel_id=pid, result="failure")
            raise
    # Log only after COMMIT so every line describes something that really happened.
    for ev in events:
        st = ev.get("status")
        base = dict(admin_id=ev.get("admin_id"), client=ev.get("email"), panel_id=pid,
                    inbound_id=ev.get("inbound_id"), inbound_ids=ev.get("inbound_ids"))
        if st == "charged":
            out["processed"] += 1
            out["charged_gb"] += ev["charged_gb"]
            _usage_log(logging.INFO, "charged", **base, actual_delta_bytes=ev["delta_bytes"],
                       weighted_gb=round(ev["billable_gb"], 9), deducted_gb=round(ev["charged_gb"], 9),
                       unfunded_gb=round(ev["unfunded_gb"], 9), tx_id=ev["tx_id"], result="success")
        elif st == "held":
            out["held"] += 1
            _usage_log(logging.ERROR, "held_unmappable", **base, reason=ev["reason"], result="not_billed")
        elif st == "failed":
            out["skipped"] += 1
            _usage_log(logging.ERROR, "client_failed", **base, reason=ev["reason"], result="rolled_back")
        elif st == "skipped":
            out["skipped"] += 1
            _usage_log(logging.WARNING if ev.get("reason") == "duplicate_event_key" else logging.DEBUG,
                       "skipped", **base, reason=ev.get("reason"), result="not_billed")
    out["charged_gb"] = round(out["charged_gb"], 9)
    return out


def _refund_client_usage(c, old_aid, email, note):
    """Return to an admin the credit its client consumed, once the client leaves that admin.

    Net charges (and unfunded usage) of this client on this admin are cancelled by a negative
    ledger row, so the admin's sold/consumed figures and credit balance stay correct, and the
    traffic history of the ledger is kept. Calling it again refunds nothing (net is already 0).
    Returns the GB returned to the admin's credit.
    """
    aid = int(old_aid or 0)
    if not aid:
        return 0.0
    ch, un = c.execute("SELECT COALESCE(SUM(charged_gb),0),COALESCE(SUM(unfunded_gb),0) FROM admin_usage_ledger "
                       "WHERE admin_id=? AND lower(email)=lower(?)", (aid, email)).fetchone()
    ch = round(float(ch or 0), 9)
    un = round(float(un or 0), 9)
    if ch <= 1e-9 and un <= 1e-9:
        return 0.0
    now = int(time.time())
    refund = max(ch, 0.0)
    c.execute("INSERT INTO admin_usage_ledger(event_key,ts,admin_id,email,panel_id,delta_bytes,used_gb,charged_gb,unfunded_gb,reason,inbound_id,billable_gb,inbound_ids,up_bytes,down_bytes) "
              "VALUES(?,?,?,?,0,0,0,?,?,?,0,0,'[]',0,0)",
              (f"refund:{aid}:{str(email).lower()}:{now}:{secrets.token_hex(6)}", now, aid, email, -ch, -un, "client_refund"))
    if refund > 0:
        before = float(c.execute("SELECT COALESCE(volume,0) FROM admins WHERE id=?", (aid,)).fetchone()[0] or 0)
        after = round(before + refund, 6)
        c.execute("UPDATE admins SET volume=? WHERE id=?", (after, aid))
        c.execute("INSERT INTO admin_credit_log(ts,admin_id,delta_gb,balance_before,balance_after,kind,note,by_user) VALUES(?,?,?,?,?,?,?,?)",
                  (now, aid, round(after - before, 6), before, after, "client_usage_refund", note, ""))
    return refund


def _single_client_snapshot(pid, email):
    """Fresh snapshot restricted to one client (matched case-insensitively), or None."""
    with _usage_account_lock:
        snap = SYNC.refresh_now(pid)
    if not isinstance(snap, dict) or snap.get("status") == "error" or snap.get("stale") or snap.get("refreshing"):
        return None
    clients = snap.get("clients") or {}
    key = next((k for k in clients if str(k).casefold() == str(email).casefold()), None)
    if key is None:
        return None
    return dict(snap, clients={key: clients[key]})


def _transfer_client_billing(pid, email, old_aid, new_aid, touched=None):
    """Move one client's billing from its previous admin to the new one (0 = nobody).

    The previous admin gets back everything it was charged for this client. The new admin is
    charged the client's whole measured consumption (up+down counters, each multiplied by the
    client's coefficient): the client was given to it with that usage. A zero watermark makes the
    next accounting pass charge those counters exactly once; the immediate pass below only makes
    that happen now. The caller holds _usage_account_lock and has already saved clients.admin_id.
    """
    old_aid, new_aid = int(old_aid or 0), int(new_aid or 0)
    touched = set() if touched is None else touched
    now = int(time.time())
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        pids = {int(pid)} | {int(r[0]) for r in c.execute(
            "SELECT panel_id FROM client_panel_bindings WHERE lower(email)=lower(?)", (email,))}
        if old_aid:
            _refund_client_usage(c, old_aid, email, f"انتقال کاربر {email} از ادمین {old_aid}")
            touched.add(old_aid)
        for panel_id in sorted(pids):
            row = c.execute("SELECT seq FROM admin_usage_state WHERE panel_id=? AND email=?", (panel_id, email)).fetchone()
            seq = int(row["seq"] or 0) if row else 0
            if new_aid:
                c.execute("""INSERT INTO admin_usage_state(panel_id,email,admin_id,last_up,last_down,last_seen,seq,snap_ts)
                             VALUES(?,?,?,0,0,?,?,0)
                             ON CONFLICT(panel_id,email) DO UPDATE SET admin_id=excluded.admin_id,last_up=0,last_down=0,
                             last_seen=excluded.last_seen,seq=excluded.seq,snap_ts=0""",
                          (panel_id, email, new_aid, now, seq + 1))
                touched.add(new_aid)
            else:
                c.execute("DELETE FROM admin_usage_state WHERE panel_id=? AND email=?", (panel_id, email))
    if new_aid:
        for panel_id in sorted(pids):
            sub = _single_client_snapshot(panel_id, email)
            if sub:
                _account_panel_usage(panel_id, sub)
    return touched


_PT_LAST_SNAP = {}


def _record_panel_traffic(pid, snap):
    """ثبت اختلاف شمارنده‌های سطح اینباند (کل ترافیک پنل، شامل کلاینت‌های پنل اصلی و کلاینت‌های حذف‌شده).

    شمارندهٔ اینباند در 3x-ui با حذف کلاینت کم نمی‌شود، پس مجموع آن همان عددی است که پنل اصلی نشان می‌دهد.
    اولین مشاهده فقط baseline است و ترافیک تاریخی به نمودار اضافه نمی‌شود.
    """
    if not isinstance(snap, dict) or snap.get("status") == "error" or snap.get("stale"):
        return 0
    totals = snap.get("inbound_totals") or {}
    if not totals:
        return 0
    snap_ts = float(snap.get("last_sync") or 0)
    if snap_ts and _PT_LAST_SNAP.get(pid, 0) >= snap_ts:
        return 0
    _PT_LAST_SNAP[pid] = snap_ts
    now = int(time.time())
    du_sum = dd_sum = 0
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            prev = {int(r["inbound_id"]): (int(r["last_up"]), int(r["last_down"]))
                    for r in c.execute("SELECT inbound_id,last_up,last_down FROM panel_traffic_state WHERE panel_id=?", (pid,))}
            first_run = not prev
            for iid, (up, down) in totals.items():
                iid = int(iid)
                if iid in prev:
                    ou, od = prev[iid]
                    du = up - ou if up >= ou else up        # کاهش شمارنده = ریست؛ مقدار جدید همان مصرف بعد از ریست است
                    dd = down - od if down >= od else down
                else:
                    du = dd = 0                              # اینباند جدید/اولین مشاهده: baseline
                du_sum += max(0, du)
                dd_sum += max(0, dd)
                c.execute("INSERT INTO panel_traffic_state(panel_id,inbound_id,last_up,last_down) VALUES(?,?,?,?) "
                          "ON CONFLICT(panel_id,inbound_id) DO UPDATE SET last_up=excluded.last_up,last_down=excluded.last_down",
                          (pid, iid, up, down))
            if du_sum or dd_sum:
                c.execute("INSERT INTO panel_traffic_ledger(ts,panel_id,up_bytes,down_bytes) VALUES(?,?,?,?)", (now, pid, du_sum, dd_sum))
            if first_run:
                c.execute("INSERT OR IGNORE INTO app_settings(key,value) VALUES('panel_traffic_since',?)", (str(now),))
            c.commit()
        except Exception:
            c.rollback()
            raise
    return du_sum + dd_sum


def _usage_poll_loop():
    while True:
        try:
            for pid in _all_panel_ids():
                with _usage_account_lock:
                    snap = SYNC.refresh_now(pid)
                    if snap and snap.get("status") != "error" and not snap.get("stale") and not snap.get("refreshing"):
                        try:
                            _record_panel_traffic(pid, snap)
                        except Exception:
                            log.exception("panel traffic ledger failed panel=%s", pid)
                        result = _account_panel_usage(pid, snap)
                        if result["processed"]:
                            log.info("usage billing panel=%s transactions=%s charged_gb=%.6f", pid, result["processed"], result["charged_gb"])
            with db() as c:
                admin_ids = [int(r[0]) for r in c.execute("SELECT id FROM admins")]
            for aid in admin_ids:
                _reconcile_admin_credit_clients(aid)
        except Exception:
            log.exception("usage billing poll failed")
        time.sleep(_USAGE_POLL_INTERVAL)


def _start_usage_poller():
    global _usage_started
    with _usage_start_lock:
        if _usage_started:
            return
        _usage_started = True
    threading.Thread(target=_usage_poll_loop, name="ampanel-usage-billing", daemon=True).start()


@app.get("/api/admin-usage")
@auth()
def admin_usage_summary():
    u = session["u"]
    aid = int(u["id"]) if u["role"] == "admin" else int(num(request.args.get("admin_id"), 0, 0, 2_000_000_000))
    if u["role"] == "owner" and not aid:
        return jsonify(error="admin_id الزامی است"), 400
    with db() as c:
        admin = c.execute("SELECT id,username,volume FROM admins WHERE id=?", (aid,)).fetchone()
        rows = c.execute("SELECT * FROM admin_usage_ledger WHERE admin_id=? ORDER BY ts DESC LIMIT 200", (aid,)).fetchall()
        total = c.execute("SELECT COALESCE(SUM(used_gb),0) used,COALESCE(SUM(billable_gb),0) billable,COALESCE(SUM(charged_gb),0) charged,COALESCE(SUM(unfunded_gb),0) unfunded FROM admin_usage_ledger WHERE admin_id=?", (aid,)).fetchone()
    if not admin:
        return jsonify(error="ادمین پیدا نشد"), 404
    return jsonify(admin=dict(admin), totals=dict(total), transactions=[dict(r) for r in rows])

def _iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else None


def _panel_local_total(pid, live=None):
    """کل ترافیک مصرفی این پنل (AMPanel) — شمارندهٔ مستقل و فقط‌افزایشی.

    عدد از شمارندهٔ زندهٔ 3x-ui خوانده نمی‌شود؛ فقط یک‌بار (لحظهٔ اولین محاسبه) به‌عنوان نقطهٔ شروع
    (base) ذخیره می‌شود و بعد از آن فقط اختلاف‌های ثبت‌شده در panel_traffic_ledger به آن اضافه می‌شود.
    پس حذف یا ریست یک اینباند در پنل اصلی هرگز از این عدد کم نمی‌کند.
    """
    pid = int(pid)
    with db() as c:
        led = int(c.execute("SELECT COALESCE(SUM(up_bytes+down_bytes),0) FROM panel_traffic_ledger WHERE panel_id=?", (pid,)).fetchone()[0] or 0)
        row = c.execute("SELECT base_bytes FROM panel_traffic_base WHERE panel_id=?", (pid,)).fetchone()
        if row is None:
            if live is None:
                return None
            base = max(0, int(live) - led)         # در لحظهٔ شروع، عدد با پنل اصلی برابر است؛ از آن به بعد مستقل
            c.execute("INSERT OR IGNORE INTO panel_traffic_base(panel_id,base_bytes,created_at) VALUES(?,?,?)", (pid, base, int(time.time())))
            row = c.execute("SELECT base_bytes FROM panel_traffic_base WHERE panel_id=?", (pid,)).fetchone()
        return int(row[0] or 0) + led


def _panel_state(pid, name, snap, owner):
    """وضعیت قابل‌نمایش یک پنل (بدون اطلاعات حساس)."""
    if not snap or snap["status"] == "pending":
        st, data = "pending", "pending"
    else:
        st = snap["status"]
        data = "stale" if (st == "error" and snap["stale"]) else ("error" if st == "error" else "live")
    d = dict(panel_id=pid, id=pid, name=name, status=st, data_state=data, refreshing=bool(snap and snap["refreshing"]),
             stale=bool(snap and snap["stale"]), response_time=snap["response_ms"] if snap else None,
             clients_count=len(snap["clients"]) if snap else None,
             last_sync=_iso(snap["last_sync"]) if snap else None,
             age_seconds=int(time.time() - snap["last_sync"]) if snap and snap["last_sync"] else None,
             error_type=snap["error_type"] if snap else None,
             error=(snap["error"] if snap else None) if owner else None)
    if owner and snap:
        tot = snap.get("inbound_totals") or {}
        live = sum(int(a) + int(b) for a, b in tot.values()) if tot else None
        if live is None and snap.get("live_total") is not None:          # پاسارگارد: شمارندهٔ اینباند ندارد
            d["live_traffic_bytes"] = int(snap["live_total"])
            d["traffic_bytes"] = None
        else:
            d["live_traffic_bytes"] = live                               # فقط اطلاعاتی: شمارندهٔ فعلی پنل اصلی
            d["traffic_bytes"] = _panel_local_total(pid, live)           # مصرف مستقل این پنل؛ با حذف اینباند کم نمی‌شود
        d["client_traffic_bytes"] = sum(int(x.get("up") or 0) + int(x.get("down") or 0) for x in (snap.get("clients") or {}).values())
    return d


# ---------- Subscription settings (domain / port / URI path / title / announce) ----------
SUB_DEFAULT_PATH = "/s/"
_SUB_PATH_RE = re.compile(r"/(?:[A-Za-z0-9._~-]+/)*")
_SUB_RESERVED = ("/api/", "/raw/", "/static/")
_SUB_HOST_RE = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
_SUB_TOKEN_RE = re.compile(r"\{\{\s*([A-Z_]+)\s*\}\}")


def _sub_cfg():
    """Effective subscription settings (stored in app_settings; empty values mean 'use the default')."""
    try:
        port = int(_setting_get("sub_port", "0") or 0)
    except (TypeError, ValueError):
        port = 0
    path = _setting_get("sub_path", "") or SUB_DEFAULT_PATH
    if not _SUB_PATH_RE.fullmatch(path) or len(path) < 3:
        path = SUB_DEFAULT_PATH
    scheme = _setting_get("sub_scheme", "https")
    scheme = scheme if scheme in ("http", "https") else "https"
    port = port if 0 < port < 65536 else 0
    domain = _setting_get("sub_domain", "")
    # The domain is only used for links after the panel verified it (SSL + real request reaching AMPanel).
    active = bool(domain) and _setting_get("sub_ssl_status") == "ok" and \
        _setting_get("sub_applied") == _sub_sig(domain, scheme, port, path)
    return dict(domain=domain, scheme=scheme, port=port, path=path, active=active,
                title=_setting_get("sub_title", ""), announce=_setting_get("sub_announce", ""))


def _sub_sig(domain, scheme, port, path):
    return f"{scheme}|{domain}|{int(port or 0)}|{path}"


_SUB_OPT_DEFAULTS = dict(
    encode=True, remark_model=subformat.DEFAULT_REMARK_MODEL, remark_template="", show_identity=False,
    dummy_node=False, month_end=False, expired_template=subformat.DEFAULT_EXPIRED_TEMPLATE,
    depleted_template=subformat.DEFAULT_DEPLETED_TEMPLATE, update_interval=subformat.DEFAULT_UPDATE_INTERVAL,
    rate_limit=False, rate_per_min=subformat.DEFAULT_RATE_PER_MIN, external_ua="",
    trusted_proxies="", timezone="",
    brand="", support_url="", telegram_url="", footer="", show_qr=True, palette="default")


def _sub_opts():
    """Subscription output options (stored in app_settings; missing / invalid values fall back to the defaults)."""
    def flag(key, default):
        v = _setting_get(key, "")
        return default if v == "" else v == "1"

    def integer(key, default, lo, hi):
        try:
            return min(hi, max(lo, int(float(_setting_get(key, "") or default))))
        except (TypeError, ValueError):
            return default
    model = _setting_get("sub_remark_model", "") or subformat.DEFAULT_REMARK_MODEL
    return dict(
        encode=flag("sub_encode", True),
        remark_model=model if subformat.valid_remark_model(model) else subformat.DEFAULT_REMARK_MODEL,
        remark_template=_setting_get("sub_remark_template", "").strip(),
        show_identity=flag("sub_show_identity", False),
        dummy_node=flag("sub_dummy_node", False),
        month_end=flag("sub_month_end", False),
        expired_template=_setting_get("sub_expired_template", "").strip() or subformat.DEFAULT_EXPIRED_TEMPLATE,
        depleted_template=_setting_get("sub_depleted_template", "").strip() or subformat.DEFAULT_DEPLETED_TEMPLATE,
        update_interval=integer("sub_update_interval", subformat.DEFAULT_UPDATE_INTERVAL, 1, 720),
        rate_limit=flag("sub_rate_limit", False),
        rate_per_min=integer("sub_rate_per_min", subformat.DEFAULT_RATE_PER_MIN, 1, 100000),
        external_ua=_setting_get("sub_external_ua", "").strip(),
        trusted_proxies=_setting_get("sub_trusted_proxies", ""),
        timezone=_setting_get("panel_timezone", "").strip(),
        **subbranding.stored(_setting_get))


def _sub_env_branding():
    """Env fallbacks (SUB_BRAND / SUB_SUPPORT_URL / SUB_TELEGRAM_URL) used when the setting is empty."""
    return dict(brand=SUB_BRAND, support=SUB_SUPPORT, telegram=SUB_TELEGRAM)


def _panel_tz(opts=None):
    return subformat.get_tz(opts["timezone"] if opts else _setting_get("panel_timezone", ""))


_SUB_LIMITER = subformat.RateLimiter()


def _client_ip(opts=None):
    """Address a request is counted by (forwarding headers are trusted only from trusted proxies)."""
    opts = opts or _sub_opts()
    orig = request.environ.get("werkzeug.proxy_fix.orig") or {}
    peer = orig.get("REMOTE_ADDR") or request.environ.get("REMOTE_ADDR") or request.remote_addr or ""
    nets, _ = subformat.parse_cidrs(opts["trusted_proxies"])
    return subformat.client_ip(peer, request.headers.get("X-Forwarded-For", ""),
                               request.headers.get("X-Real-IP", ""), nets)


def _sub_rate_limited():
    """A 429 response when the caller exceeded the subscription rate limit, else None."""
    opts = _sub_opts()
    if not opts["rate_limit"]:
        return None
    ok, retry = _SUB_LIMITER.hit(_client_ip(opts), opts["rate_per_min"])
    if ok:
        return None
    r = Response("Too Many Requests", status=429, mimetype="text/plain")
    r.headers["Retry-After"] = str(retry)
    r.headers["Cache-Control"] = "no-store"
    return r


def sub_base():
    """Scheme + host[:port] used for subscription links. Falls back to public_base() when no domain is set."""
    try:
        cfg = _sub_cfg()
    except Exception:
        return public_base()
    if cfg["domain"] and cfg["active"]:
        scheme, host = cfg["scheme"], cfg["domain"]
        if ":" in host and not host.startswith("["):      # bare IPv6
            host = f"[{host}]"
        default = 443 if scheme == "https" else 80
        return f"{scheme}://{host}" + (f":{cfg['port']}" if cfg["port"] and cfg["port"] != default else "")
    return public_base()


def sub_prefix():
    """Base URL + URI path, e.g. https://sub.example.com:2096/sub/"""
    return sub_base() + _sub_cfg()["path"]


def sub_link(token):
    return sub_prefix() + str(token)


def _sub_tokens(text, email="", uid="", sub_id="", tg=""):
    """Replace {{EMAIL}}, {{ID}}, {{SHORT_ID}}, {{SUB_ID}}, {{TELEGRAM_ID}}; unknown tokens are left untouched."""
    if not text:
        return ""
    uid = str(uid or "")
    tg = str(tg or "")
    vals = {"EMAIL": str(email or ""), "ID": uid, "SHORT_ID": uid.replace("-", "")[:8],
            "SUB_ID": str(sub_id or ""), "TELEGRAM_ID": "" if tg == "0" else tg}
    return _SUB_TOKEN_RE.sub(lambda m: vals.get(m.group(1), m.group(0)), text)


def _sub_path_conflict(path):
    """True if a configured path would shadow an existing application route."""
    if path.startswith(_SUB_RESERVED):
        return True
    try:
        rule, _ = app.url_map.bind("localhost").match(path + "token", return_rule=True)
        return rule.endpoint != "sub_page"
    except HTTPException as e:
        return e.code == 405      # route exists for another method → conflict; 404 → free
    except Exception:
        return False


_sub_job_lock = threading.Lock()
_sub_sync_lock = threading.Lock()
_SUB_JOB_TIMEOUT = 420


def _jload(key, default):
    try:
        return json.loads(_setting_get(key, "") or "")
    except (ValueError, TypeError):
        return default


def _sub_ssl_state():
    st = _setting_get("sub_ssl_status", "none") or "none"
    if st == "running" and int(time.time()) - int(num(_setting_get("sub_ssl_started"), 0)) > _SUB_JOB_TIMEOUT:
        st = "rejected"
        _setting_set({"sub_ssl_status": st, "sub_ssl_error": "زمان بررسی تمام شد؛ دوباره تلاش کنید"})
    return dict(status=st, error=_setting_get("sub_ssl_error", ""), steps=_jload("sub_ssl_steps", []),
                checked_at=int(num(_setting_get("sub_ssl_checked"), 0)), expiry=int(num(_setting_get("sub_ssl_expiry"), 0)))


def _panel_notification_defaults():
    try:
        saved = json.loads(_setting_get("panel_notifications", "{}") or "{}")
    except (TypeError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    return {"expiration_days": max(0, min(365, int(num(saved.get("expiration_days"), 2)))),
            "traffic_gb": max(0, min(100000, int(num(saved.get("traffic_gb"), 2)))),
            # PasarGuard measures the usage alert in percent of the quota, not GB; -1 = leave it untouched
            "pg_usage_percent": max(-1, min(100, int(num(saved.get("pg_usage_percent"), -1))))}


def _push_pg_notification_settings(p, expiration_days, usage_percent):
    """PasarGuard counterpart of _push_panel_notification_settings (see provider.push_expiry_notification)."""
    name = p.get("name") or str(p.get("id"))
    try:
        got = _providers.get_provider(_decrypted_panel(p["id"])).push_expiry_notification(
            days_left=int(expiration_days), usage_percent=(None if usage_percent < 0 else int(usage_percent)))
    except _providers.base.PanelProviderError as exc:
        if exc.__class__.__name__ == "PanelForbidden":
            return {"panel": name, "ok": False, "skipped": True, "ptype": "pasarguard",
                    "error": "این ادمین پاسارگارد اجازهٔ تغییر تنظیمات پنل را ندارد (فقط ادمین sudo/کامل). "
                             "هشدارهای داخل AMPanel برای کاربران این پنل کار می‌کند؛ برای پیام‌های خود پاسارگارد، "
                             "مقدار را مستقیم در تنظیمات همان پنل بگذارید یا پنل را با ادمین کامل وصل کنید."}
        raise
    return {"panel": name, "ok": True, "ptype": "pasarguard", "days_left": got["days_left"],
            "usage_percent": got["usage_percent"]}


def _push_panel_notification_settings(p, expiration_days, traffic_gb):
    """Update Sanaei 3x-ui notification thresholds without replacing unrelated settings."""
    last = None
    for base in ("/panel/setting", "/panel/api/setting"):
        try:
            response = jx(xui(p, "POST", base + "/all"))
            break
        except XNotFound as exc:
            last = exc
    else:
        raise XErr("API تنظیمات پنل پیدا نشد: " + str(last or "not found"))
    obj = response.get("obj") if isinstance(response, dict) else None
    if not isinstance(obj, dict):
        raise XErr("تنظیمات پنل اصلی ساختار معتبری ندارد")
    # Current Sanaei releases use expireDiff; older releases expose expireTimeDiff.
    expiry_key = "expireDiff" if "expireDiff" in obj else "expireTimeDiff"
    obj[expiry_key] = int(expiration_days)
    obj["trafficDiff"] = int(traffic_gb)
    updated = jx(xui(p, "POST", base + "/update", json=obj))
    if not isinstance(updated, dict) or updated.get("success") is False:
        raise XErr("پنل اصلی تنظیمات نوتیفیکیشن را نپذیرفت: " + str((updated or {}).get("msg", ""))[:150])
    return {"panel": p.get("name") or str(p.get("id")), "ok": True, "expiry_key": expiry_key}


@app.get("/api/panel-notifications")
@auth(owner=True)
def panel_notifications_get():
    cfg = _panel_notification_defaults()
    with db() as c:
        panels = [dict(id=r["id"], name=r["name"]) for r in c.execute("SELECT id,name FROM panels ORDER BY id")]
    return jsonify(**cfg, panels=panels)


@app.post("/api/panel-notifications")
@auth(owner=True)
def panel_notifications_save():
    d = request.get_json(silent=True) or {}
    try:
        expiration_days = int(d.get("expiration_days", 2))
        traffic_gb = int(d.get("traffic_gb", 2))
        raw_pct = d.get("pg_usage_percent", _panel_notification_defaults()["pg_usage_percent"])
        pg_usage_percent = -1 if raw_pct in (None, "") else int(raw_pct)
    except (TypeError, ValueError):
        return jsonify(error="مقادیر آستانه باید عدد صحیح باشند"), 400
    if not 0 <= expiration_days <= 365 or not 0 <= traffic_gb <= 100000 or not -1 <= pg_usage_percent <= 100:
        return jsonify(error="مقادیر خارج از محدوده مجاز هستند"), 400
    _setting_set({"panel_notifications": json.dumps({"expiration_days": expiration_days, "traffic_gb": traffic_gb,
                                                     "pg_usage_percent": pg_usage_percent})})
    with db() as c:
        panels = [r["id"] for r in c.execute("SELECT id FROM panels ORDER BY id")]
    results = []
    for pid in panels:
        panel = panel_row(pid)
        if not panel:
            continue
        try:
            if str(panel.get("ptype") or "xui").strip().lower() == "pasarguard":
                results.append(_push_pg_notification_settings(panel, expiration_days, pg_usage_percent))
            else:
                results.append(_push_panel_notification_settings(panel, expiration_days, traffic_gb))
        except Exception as exc:
            log.warning("panel notification settings push failed panel=%s error=%s", pid, str(exc)[:180])
            results.append({"panel": panel.get("name") or str(pid), "ok": False, "error": str(exc)[:220]})
    ok = sum(1 for r in results if r.get("ok"))
    skipped = sum(1 for r in results if r.get("skipped"))
    audit("panel_notifications_saved", f"days={expiration_days}; gb={traffic_gb}; pg_pct={pg_usage_percent}; synced={ok}/{len(results)}")
    return jsonify(ok=True, expiration_days=expiration_days, traffic_gb=traffic_gb, pg_usage_percent=pg_usage_percent,
                   synced=ok, skipped=skipped, total=len(results), results=results)


def _sub_settings_state():
    cfg = _sub_cfg()
    sync = _jload("sub_sync", {})
    if sync.get("status") == "running" and int(time.time()) - int(sync.get("ts") or 0) > 300:
        sync = dict(sync, status="done")
    opts = _sub_opts()
    return dict(domain=cfg["domain"], scheme=cfg["scheme"], port=cfg["port"] or "", path=cfg["path"],
                title=cfg["title"], announce=cfg["announce"], active=cfg["active"],
                example=sub_link("SUB_ID"),
                requested=subdomain.public_url(cfg["domain"], cfg["scheme"], cfg["port"], cfg["path"]) + "SUB_ID" if cfg["domain"] else "",
                ssl=_sub_ssl_state(), sync=sync, default_path=SUB_DEFAULT_PATH,
                **opts, preview=_sub_preview(opts), defaults=dict(_SUB_OPT_DEFAULTS, external_ua=subformat.DEFAULT_EXTERNAL_UA),
                tz_effective=str(_panel_tz(opts)), tokens=sorted(subformat.ALL_TOKENS),
                env_defaults=_sub_env_branding())


def _sub_preview(o):
    """What the configured remark templates produce for a sample subscriber (same code path as real links)."""
    o = dict(_SUB_OPT_DEFAULTS, **{k: v for k, v in (o or {}).items() if k in _SUB_OPT_DEFAULTS})
    tz = _panel_tz(o)
    now = time.time()
    live = subformat.build_values(inbound="Germany", email="john", sub_id="abc123", total_gb=50, used_gb=8.4,
                                  expiry=now + 11.5 * 86400, tz=tz, now=now)
    ended = subformat.build_values(email="john", sub_id="abc123", total_gb=50, used_gb=8.4,
                                   expiry=int(datetime(2026, 9, 1, tzinfo=tz).timestamp()), tz=tz, now=now)
    full = subformat.build_values(email="john", total_gb=50, used_gb=50, expiry=0, tz=tz, now=now)
    ended.update(TRAFFIC_USED=live["TRAFFIC_USED"], TRAFFIC_TOTAL=live["TRAFFIC_TOTAL"])
    full.update(TRAFFIC_USED=live["TRAFFIC_USED"], TRAFFIC_TOTAL=live["TRAFFIC_TOTAL"])
    tpl = o["remark_template"]
    ident = o["show_identity"]
    return dict(
        model=subformat.build_remark(o["remark_model"], "Germany", "john"),
        remark=subformat.render(tpl, live, subformat.pick_drop(first=True, dummy=o["dummy_node"], show_identity=ident)) if tpl else "",
        remark_other=subformat.render(tpl, live, subformat.pick_drop(first=False, dummy=o["dummy_node"], show_identity=ident)) if tpl else "",
        dummy=subformat.render(tpl or subformat.DEFAULT_INFO_TEMPLATE, dict(live, INBOUND="")),
        expired=subformat.render(o["expired_template"], ended),
        depleted=subformat.render(o["depleted_template"], dict(full, EXPIRE_DATE=live["EXPIRE_DATE"])),
    )


def _sub_parse_options(d):
    """Validate the output options of a settings payload. Keys missing from the payload are left untouched.
    Returns (values_to_store, error_message)."""
    out = {}

    def flag(key, store):
        if key in d:
            out[store] = "1" if d.get(key) in (True, 1, "1", "true", "on") else "0"

    def text(key, store, limit):
        if key in d:
            out[store] = str(d.get(key) or "").strip()[:limit]
        return out.get(store)
    flag("encode", "sub_encode")
    flag("show_identity", "sub_show_identity")
    flag("dummy_node", "sub_dummy_node")
    flag("month_end", "sub_month_end")
    flag("rate_limit", "sub_rate_limit")
    if "remark_model" in d:
        model = str(d.get("remark_model") or "")
        if model.strip() == "":
            model = subformat.DEFAULT_REMARK_MODEL
        if not subformat.valid_remark_model(model):
            return None, "مدل ریمارک باید یک جداکننده (- _ @ : . |) و بعد حداکثر سه حرف غیرتکراری از i (اینباند)، e (ایمیل)، o (سایر) باشد؛ مثل -ieo"
        out["sub_remark_model"] = model
    text("remark_template", "sub_remark_template", 300)
    text("expired_template", "sub_expired_template", 300)
    text("depleted_template", "sub_depleted_template", 300)
    for key, store, lo, hi, default, label in (("update_interval", "sub_update_interval", 1, 720, subformat.DEFAULT_UPDATE_INTERVAL, "فاصله به‌روزرسانی (ساعت)"),
                                               ("rate_per_min", "sub_rate_per_min", 1, 100000, subformat.DEFAULT_RATE_PER_MIN, "تعداد درخواست در دقیقه")):
        if key in d:
            raw = str(d.get(key) if d.get(key) is not None else "").strip()
            if raw == "":
                out[store] = str(default)
                continue
            if not raw.isdigit() or not (lo <= int(raw) <= hi):
                return None, f"{label} باید عددی بین {lo} تا {hi} باشد"
            out[store] = str(int(raw))
    if "external_ua" in d:
        ua = str(d.get("external_ua") or "").strip()
        if len(ua) > 200 or any(not (32 <= ord(ch) < 127) for ch in ua):
            return None, "User-Agent باید فقط شامل حروف ASCII قابل چاپ و حداکثر ۲۰۰ کاراکتر باشد"
        out["sub_external_ua"] = ua
    if "trusted_proxies" in d:
        nets, bad = subformat.parse_cidrs(d.get("trusted_proxies"))
        if bad:
            return None, "CIDR نامعتبر: " + ", ".join(bad[:5])
        if len(nets) > 64:
            return None, "حداکثر ۶۴ مقدار برای پراکسی مورد اعتماد مجاز است"
        out["sub_trusted_proxies"] = "\n".join(str(n) for n in nets)
    if "timezone" in d:
        tzn = str(d.get("timezone") or "").strip()
        if tzn and not subformat.valid_tz(tzn):
            return None, "منطقه زمانی نامعتبر است؛ مانند Asia/Tehran یا UTC"
        out["panel_timezone"] = tzn
    brand_vals, err = subbranding.parse(d)
    if err:
        return None, err
    out.update(brand_vals)
    return out, None


def _start_sub_job():
    """Provision + verify the configured subscription domain in the background. False if one is already running."""
    if not _sub_job_lock.acquire(blocking=False):
        return False
    cfg = _sub_cfg()
    if not cfg["domain"]:
        _sub_job_lock.release()
        return False
    _setting_set({"sub_ssl_status": "running", "sub_ssl_error": "", "sub_ssl_steps": "[]",
                  "sub_ssl_started": int(time.time())})

    def work():
        try:
            try:
                res = subdomain.provision(cfg["domain"], cfg["scheme"], cfg["port"],
                                          ["/raw/", "/s/", cfg["path"]] if cfg["path"] != "/s/" else ["/raw/", "/s/"],
                                          upstream=f"127.0.0.1:{int(num(os.getenv('PORT'), 8080))}",
                                          email=os.getenv("LE_EMAIL", "").strip())
            except Exception as e:                         # never leave the status stuck on "running"
                log.exception("subscription domain provisioning crashed")
                res = dict(ok=False, error=f"خطای داخلی: {type(e).__name__}", steps=[], expiry=0)
            vals = {"sub_ssl_status": "ok" if res["ok"] else "rejected", "sub_ssl_error": res.get("error", ""),
                    "sub_ssl_steps": json.dumps(res.get("steps", []), ensure_ascii=False),
                    "sub_ssl_checked": int(time.time()), "sub_ssl_expiry": int(res.get("expiry") or 0),
                    "sub_applied": _sub_sig(cfg["domain"], cfg["scheme"], cfg["port"], cfg["path"]) if res["ok"] else ""}
            _setting_set(vals)
        finally:
            _sub_job_lock.release()

    threading.Thread(target=work, name="ampanel-sub-domain", daemon=True).start()
    return True


def _push_sub_text_one(p, title, announce):
    """Write Subscription Title / Announce into one Sanaei 3x-ui panel (its own subscription service shows them)."""
    last = None
    for base in ("/panel/setting", "/panel/api/setting"):
        try:
            j = jx(xui(p, "POST", base + "/all"))
            break
        except XNotFound as e:
            last = e
    else:
        raise XErr("API تنظیمات 3x-ui پیدا نشد (با API Token ممکن نیست؛ برای این کار ورود با نام‌کاربری/رمز لازم است)")
    obj = j.get("obj") if isinstance(j, dict) else None
    if not isinstance(j, dict) or not j.get("success") or not isinstance(obj, dict):
        raise XErr("تنظیمات 3x-ui خوانده نشد: " + str((j or {}).get("msg", ""))[:120])
    changed, missing = [], []
    for key, val in (("subTitle", title), ("subAnnounce", announce)):
        if not val:
            continue
        if key not in obj:
            missing.append(key)
        elif obj[key] != val:
            obj[key] = val
            changed.append(key)
    if missing and not changed:
        raise XErr("این نسخه 3x-ui از Subscription Title/Announce پشتیبانی نمی‌کند؛ 3x-ui را به‌روز کنید")
    if not changed:
        return "از قبل یکسان بود"
    r = jx(xui(p, "POST", base + "/update", json=obj))
    if not r.get("success"):
        raise XErr("3x-ui تنظیمات را نپذیرفت: " + str(r.get("msg", ""))[:150])
    return "ثبت شد: " + ", ".join(changed) + (" (" + ", ".join(missing) + " پشتیبانی نمی‌شود)" if missing else "")


def _start_sub_sync():
    """Push Title/Announce to every connected 3x-ui panel in the background."""
    if not _sub_sync_lock.acquire(blocking=False):
        return False
    cfg = _sub_cfg()
    _setting_set({"sub_sync": json.dumps(dict(status="running", ts=int(time.time()), results=[]))})

    def work():
        results = []
        try:
            with db() as c:
                ids = [r["id"] for r in c.execute("SELECT id FROM panels ORDER BY id")]
            for pid in ids:
                p = panel_row(pid)
                if not p:
                    continue
                try:
                    results.append(dict(panel=p["name"], ok=True, msg=_push_sub_text_one(p, cfg["title"], cfg["announce"])))
                except XErr as e:
                    results.append(dict(panel=p["name"], ok=False, msg=str(e)[:250]))
                except Exception as e:
                    log.exception("push subscription text failed")
                    results.append(dict(panel=p["name"], ok=False, msg=f"خطای داخلی: {type(e).__name__}"))
        finally:
            _setting_set({"sub_sync": json.dumps(dict(status="done", ts=int(time.time()), results=results), ensure_ascii=False)})
            _sub_sync_lock.release()

    threading.Thread(target=work, name="ampanel-sub-sync", daemon=True).start()
    return True


@app.get("/api/sub-settings")
@auth(owner=True)
def sub_settings_get():
    return jsonify(_sub_settings_state())


@app.post("/api/sub-settings/preview")
@auth(owner=True)
def sub_settings_preview():
    """Live preview of the remark templates for what is typed in the form (nothing is saved)."""
    d = request.get_json(silent=True) or {}
    vals, err = _sub_parse_options(d)
    if err:
        return jsonify(error=err), 400
    keymap = {"sub_encode": "encode", "sub_remark_model": "remark_model", "sub_remark_template": "remark_template",
              "sub_show_identity": "show_identity", "sub_dummy_node": "dummy_node", "sub_expired_template": "expired_template",
              "sub_depleted_template": "depleted_template", "panel_timezone": "timezone"}
    o = dict(_sub_opts())
    for k, v in vals.items():
        if k in keymap:
            o[keymap[k]] = (v == "1") if keymap[k] in ("encode", "show_identity", "dummy_node") else v
    return jsonify(ok=True, preview=_sub_preview(o))


@app.post("/api/sub-settings/verify")
@auth(owner=True)
def sub_settings_verify():
    if not _sub_cfg()["domain"]:
        return jsonify(error="ابتدا دامنه سابسکریپشن را ذخیره کنید"), 400
    if not _start_sub_job():
        return jsonify(error="بررسی قبلی هنوز در حال اجراست"), 409
    audit("sub_domain_verify", _sub_cfg()["domain"])
    return jsonify(ok=True, settings=_sub_settings_state())


@app.post("/api/sub-settings/sync")
@auth(owner=True)
def sub_settings_sync():
    cfg = _sub_cfg()
    if not (cfg["title"] or cfg["announce"]):
        return jsonify(error="Title یا Announce را وارد و ذخیره کنید"), 400
    if not _start_sub_sync():
        return jsonify(error="همگام‌سازی قبلی هنوز در حال اجراست"), 409
    audit("sub_text_sync", "all panels")
    return jsonify(ok=True, settings=_sub_settings_state())


@app.post("/api/sub-settings")
@auth(owner=True)
def sub_settings_save():
    d = request.get_json(silent=True) or {}
    scheme = str(d.get("scheme") or "https").strip().lower()
    domain = str(d.get("domain") or "").strip().lower()
    if domain.startswith("https://"):
        domain, scheme = domain[8:], "https"
    elif domain.startswith("http://"):
        domain, scheme = domain[7:], "http"
    domain = domain.split("/")[0].rstrip(".")
    port_raw = str(d.get("port") or "").strip()
    if ":" in domain and not domain.startswith("["):       # host:port typed into the domain field
        host, _, p_in = domain.rpartition(":")
        if p_in.isdigit() and host:
            domain = host
            port_raw = port_raw or p_in
    if scheme not in ("http", "https"):
        return jsonify(error="پروتکل باید http یا https باشد"), 400
    if domain:
        try:
            ipaddress.ip_address(domain.strip("[]"))
            domain = domain.strip("[]")
        except ValueError:
            if not _SUB_HOST_RE.fullmatch(domain):
                return jsonify(error="دامنه معتبر وارد کنید؛ مانند sub.example.com"), 400
    port = 0
    if port_raw:
        if not port_raw.isdigit() or not (1 <= int(port_raw) <= 65535):
            return jsonify(error="پورت باید عددی بین ۱ تا ۶۵۵۳۵ باشد"), 400
        port = int(port_raw)
    if port and not domain:                                   # a port needs a host: default to the panel's own domain
        base = public_base()
        host = urlparse(base).hostname or ""
        if not host or _is_local_base(base):
            return jsonify(error="برای استفاده از پورت، دامنه سابسکریپشن را هم وارد کنید"), 400
        domain = host
    path = str(d.get("path") or "").strip() or SUB_DEFAULT_PATH
    if not path.startswith("/"):
        path = "/" + path
    if not path.endswith("/"):
        path += "/"
    if len(path) < 3 or len(path) > 100 or not _SUB_PATH_RE.fullmatch(path) or "/./" in path or "/../" in path:
        return jsonify(error="مسیر باید با / شروع و با / تمام شود و فقط حروف انگلیسی، عدد و - _ . داشته باشد؛ مانند /sub/"), 400
    if path != SUB_DEFAULT_PATH and _sub_path_conflict(path):
        return jsonify(error="این مسیر با بخش‌های داخلی پنل تداخل دارد؛ مسیر دیگری انتخاب کنید"), 400
    title = str(d.get("title") or "").strip()[:200]
    announce = str(d.get("announce") or "").strip()[:2000]
    extra, err = _sub_parse_options(d)
    if err:
        return jsonify(error=err), 400
    if domain and _sub_ssl_state()["status"] == "running":
        return jsonify(error="بررسی SSL دامنه هنوز در حال اجراست؛ چند لحظه صبر کنید"), 409
    _setting_set({"sub_domain": domain, "sub_scheme": scheme, "sub_port": port or "", "sub_path": path,
                  "sub_title": title, "sub_announce": announce, **extra})
    if domain:
        if _setting_get("sub_applied") != _sub_sig(domain, scheme, port, path) or _setting_get("sub_ssl_status") != "ok":
            _start_sub_job()
    else:
        _setting_set({"sub_ssl_status": "none", "sub_ssl_error": "", "sub_ssl_steps": "[]", "sub_applied": ""})
    if title or announce:
        _start_sub_sync()
    audit("sub_settings", f"{scheme}://{domain or '-'}:{port or '-'}{path}" + (" options=" + ",".join(sorted(extra)) if extra else ""))
    return jsonify(ok=True, settings=_sub_settings_state())


@app.before_request
def _custom_sub_path():
    """Serve subscriptions under the configured URI path as well (the legacy /s/ path always keeps working)."""
    if request.method not in ("GET", "HEAD"):
        return None
    path = request.path
    if path.startswith(("/api/", "/s/", "/sub/", "/raw/")) or path == "/":
        return None
    try:
        cfg_path = _sub_cfg()["path"]
    except Exception:
        return None
    if cfg_path != SUB_DEFAULT_PATH and path.startswith(cfg_path):
        token = path[len(cfg_path):]
        if token and "/" not in token:
            return sub_page(token)
    return None



def public_base():
    # A verified active default domain overrides PUBLIC_URL for newly rendered subscription URLs.
    # Existing URLs on old hosts continue to work only if their DNS/reverse-proxy remains configured.
    try:
        with db() as c:
            row = c.execute("SELECT domain FROM domains WHERE is_default=1 AND active=1 AND ssl_ok=1 ORDER BY id DESC LIMIT 1").fetchone()
        if row and row["domain"]:
            return "https://" + row["domain"]
    except Exception:
        pass  # Startup / migration fallback to the configured public URL.
    if PUBLIC_URL:
        return PUBLIC_URL
    try:
        fwd = request.headers.get("X-Forwarded-Host") or request.headers.get("X-Forwarded-Server")
        if fwd:
            proto = request.headers.get("X-Forwarded-Proto", request.scheme)
            host = fwd.split(",")[0].strip()
            return f"{proto}://{host}".rstrip("/")
        return request.host_url.rstrip("/")
    except RuntimeError:
        # Background threads (Telegram scheduler, workers) run without a
        # request context; fall back to the local listener instead of crashing.
        return f"http://127.0.0.1:{os.getenv('PORT', '8080')}"


def _is_local_base(base):
    try:
        h = urlparse(base).hostname or ""
    except Exception:
        return True
    return h in ("127.0.0.1", "localhost", "::1", "0.0.0.0")


def _is_online(onl, pid, email):
    s = onl.get(pid)
    if s is None:
        return None
    target = str(email or "").strip().casefold()
    return any(str(value).strip().casefold() == target for value in s)


def _online_hits(onl, pids, email, pnames):
    """پنل‌هایی که این کاربر همین الان روی آن‌ها آنلاین است ([{id, name}])."""
    hits = []
    for pid in sorted(x for x in pids if x is not None):
        if _is_online(onl, pid, email) is True:
            hits.append(dict(id=pid, name=pnames.get(pid, str(pid))))
    return hits


def _ib_names(rem, pid, ids):
    m = rem.get(pid) or {}
    return [m.get(i, m.get(str(i), str(i))) for i in ids if i]


def _reconcile_deleted_panel_clients(pid, snap):
    """Reconcile one confirmed live panel against local registrations/bindings.

    A missing user removes only this panel's binding. If it was the primary
    panel but the same AMPanel user is still bound elsewhere, move the local
    primary pointer instead of deleting the subscription record. Never prune
    from stale/degraded/dirty snapshots.
    """
    if not snap or snap.get("status") != "connected" or snap.get("stale") or snap.get("dirty"):
        return 0
    if not snap.get("last_sync") or not isinstance(snap.get("clients"), dict) or snap.get("warnings"):
        return 0
    if any(not isinstance(client, dict) for client in snap["clients"].values()):
        return 0
    present = {str(v.get("email") or k).strip().casefold()
               for k, v in (snap.get("clients") or {}).items()
               if str(v.get("email") or k).strip()}
    now = int(time.time())
    removed = []
    with db() as c:
        # Include both legacy primary rows and modern multi-panel bindings.
        # A snapshot predating a write or an unresolved binding cannot prove deletion.
        local_rows = c.execute("""SELECT email FROM clients WHERE panel_id=? AND COALESCE(created_at,0)<?
            AND NOT EXISTS (SELECT 1 FROM client_panel_bindings b WHERE b.panel_id=? AND lower(b.email)=lower(clients.email)
                AND (b.status!='synced' OR COALESCE(b.created_at,0)>=? OR COALESCE(b.synced_at,0)>=?))""",
                               (pid, snap["last_sync"], pid, snap["last_sync"], snap["last_sync"])).fetchall()
        bound_rows = c.execute("""SELECT email FROM client_panel_bindings WHERE panel_id=? AND status='synced'
                                  AND COALESCE(created_at,0)<? AND COALESCE(synced_at,0)<?""",
                               (pid, snap["last_sync"], snap["last_sync"])).fetchall()
        candidates = {str(r["email"] or "").strip() for r in [*local_rows, *bound_rows]
                      if str(r["email"] or "").strip()}
        missing = [email for email in candidates if email.casefold() not in present]
        for email in missing:
            c.execute("DELETE FROM client_panel_bindings WHERE panel_id=? AND lower(email)=lower(?)", (pid, email))
            c.execute("DELETE FROM client_resource_bindings WHERE panel_id=? AND lower(email)=lower(?)", (pid, email))
            c.execute("DELETE FROM client_usage_snapshots WHERE panel_id=? AND lower(email)=lower(?)", (pid, email))
            c.execute("DELETE FROM admin_usage_state WHERE panel_id=? AND lower(email)=lower(?)", (pid, email))
            c.execute("DELETE FROM client_ended_state WHERE panel_id=? AND lower(email)=lower(?)", (pid, email))
            c.execute("DELETE FROM external_client_coefficients WHERE panel_id=? AND lower(email)=lower(?)", (pid, email))
            owner_row = c.execute("SELECT panel_id FROM clients WHERE lower(email)=lower(?)", (email,)).fetchone()
            if owner_row and int(owner_row["panel_id"] or 0) == int(pid):
                replacement = c.execute("""SELECT b.panel_id,b.remote_id,r.rtype,r.rid
                    FROM client_panel_bindings b
                    LEFT JOIN client_resource_bindings r ON r.email=b.email AND r.panel_id=b.panel_id
                    WHERE lower(b.email)=lower(?) AND b.status IN ('synced','pending','error')
                    ORDER BY CASE b.status WHEN 'synced' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END,b.panel_id LIMIT 1""", (email,)).fetchone()
                if replacement:
                    rid = str(replacement["rid"] or "")
                    rtype = str(replacement["rtype"] or "inbound")
                    ids = []
                    if rid:
                        ids = [str(x[0]) for x in c.execute(
                            "SELECT rid FROM client_resource_bindings WHERE lower(email)=lower(?) AND panel_id=? ORDER BY rid",
                            (email, replacement["panel_id"]))]
                    int_ids = [int(x) for x in ids if str(x).isdigit()] if rtype == "inbound" else []
                    c.execute("UPDATE clients SET panel_id=?,inbound=?,inbounds=? WHERE lower(email)=lower(?)",
                              (int(replacement["panel_id"]), int_ids[0] if int_ids else 0,
                               json.dumps(int_ids), email))
                else:
                    c.execute("DELETE FROM clients WHERE lower(email)=lower(?)", (email,))
            removed.append(email)
    for email in removed:
        _audit_system("client_removed_from_panel", f"{email} @ panel {pid}")
    if removed:
        log.info("panel reconciliation removed %s missing client binding(s) from panel=%s", len(removed), pid)
    return len(removed)


def _link_state(snap, users, email_key, binding):
    """How one user is really linked to one panel.

    ok = present on the panel, pending = still being created, error = last push
    failed, missing = registered here but absent on the panel,
    unreachable = the panel cannot be checked right now.
    """
    if binding == "error":
        return "error"
    if snap and (snap.get("status") == "error" or snap.get("stale")):
        return "unreachable"
    if users and email_key in users:
        return "ok"
    checked = snap and snap.get("status") == "connected" and snap.get("last_sync") and not snap.get("dirty")
    if binding == "pending":
        return "pending"
    return "missing" if checked else "ok"


def _merge_links(rows):
    """Union of the panel links of same-name rows; a confirmed "ok" wins."""
    merged = {}
    for r in rows:
        for p in r.get("panels") or []:
            if p["id"] not in merged or p.get("state") == "ok":
                merged[p["id"]] = p
    return [merged[i] for i in sorted(merged)]


def _split_res(ptype, ids):
    count = len(ids)
    is_pg = str(ptype or "").lower() == "pasarguard"
    return {"group_count": count if is_pg else 0, "xui_inbound_count": 0 if is_pg else count}


def _fold_same_name(rows):
    """One row per user name: the same user on several panels is listed once, usage summed."""
    groups = {}
    for r in rows:
        groups.setdefault(str(r["email"]).strip().casefold(), []).append(r)
    out = []
    for g in groups.values():
        main = dict(next((r for r in g if not r["external"]), g[0]))
        if len(g) > 1:
            main["panel"] = " + ".join(dict.fromkeys(str(r["panel"]) for r in g))
            for k in ("used", "real", "inbound_count", "group_count", "xui_inbound_count"):
                main[k] = sum(r.get(k) or 0 for r in g)
            main["inbound_names"] = list(dict.fromkeys(name for r in g for name in (r.get("inbound_names") or [])))
            main["panels"] = _merge_links(g)
            main["online"] = True if any(r.get("online") for r in g) else main.get("online")
            main["online_panels"] = list({p["id"]: p for r in g for p in r.get("online_panels") or []}.values())
        out.append(main)
    return out


@app.get("/api/clients")
@auth()
def clients_list():
    """لیست کلاینت‌ها. هرگز منتظر پنل‌های خارجی نمی‌ماند: داده‌ی محلی SQLite + آخرین snapshot هر پنل.
    بدون پارامتر آرایه برمی‌گرداند (سازگار با ربات/API)؛ با ?meta=1 وضعیت هر پنل هم همراه است."""
    u = session["u"]
    is_owner = u["role"] == "owner"
    q = """SELECT c.*, c.rowid seq, a.username admin, p.name panel, p.sub_url sub_url FROM clients c
           LEFT JOIN admins a ON a.id=c.admin_id LEFT JOIN panels p ON p.id=c.panel_id"""
    with db() as c:
        rows = (c.execute(q) if is_owner else c.execute(q + " WHERE c.admin_id=?", (u["id"],))).fetchall()
        pids = {r["panel_id"] for r in rows}
        pnames = {}
        if is_owner:
            for r in c.execute("SELECT id, name FROM panels"):
                pids.add(r["id"])
        pg_ids = set()
        for r in c.execute("SELECT id, name, ptype FROM panels"):
            pnames[r["id"]] = r["name"]
            if str(r["ptype"] or "").strip().lower() == "pasarguard":
                pg_ids.add(r["id"])
        bound = {}  # email -> {panel id: binding status}
        for r in c.execute("SELECT email, panel_id, status FROM client_panel_bindings WHERE status IN ('synced','pending','error')"):
            bound.setdefault(str(r["email"]).casefold(), {})[r["panel_id"]] = r["status"]
        # An admin's secondary panels are relevant even when no primary client is registered there.
        for row in rows:
            pids.update(bound.get(str(row["email"]).strip().casefold(), {}))
    snaps, states, names = {}, {}, {}
    for pid in sorted(x for x in pids if x in pnames):
        names[pid] = pnames[pid]
        snaps[pid] = SYNC.ensure(pid)              # فقط snapshot را می‌خواند و در صورت کهنگی رفرش پس‌زمینه می‌زند
        # Only a confirmed, successful live snapshot can remove stale local registrations.
        if is_owner:
            _reconcile_deleted_panel_clients(pid, snaps[pid])
        states[pid] = _panel_state(pid, pnames[pid], snaps[pid], is_owner)
    # Reload registrations after reconciliation so deleted rows disappear in this same response.
    if is_owner:
        with db() as c:
            rows = c.execute(q).fetchall()
            bound = {}
            for b in c.execute("SELECT email,panel_id,status FROM client_panel_bindings WHERE status IN ('synced','pending','error')"):
                bound.setdefault(str(b["email"]).casefold(), {})[b["panel_id"]] = b["status"]
    remote, rem, onl, off_ibs = {}, {}, {}, {}
    for pid, sn in snaps.items():
        # Index by case-folded email: 3x-ui forks sometimes change email casing
        # between inbound settings, clients/list, and the locally registered row.
        remote[pid] = {}
        for raw_key, value in (sn["clients"].items() if sn else []):
            client = dict(value)
            email = str(client.get("email") or raw_key).strip()
            key = email.casefold()
            if key:
                client["email"] = email
                remote[pid].setdefault(key, client)
        rem[pid] = dict(sn["inbound_names"]) if sn else {}
        off_ibs[pid] = _int_ids(sn.get("disabled_inbounds")) if sn else set()
        onl[pid] = set(str(x).strip().casefold() for x in sn["online"]) if sn and sn["online"] is not None else None
    if is_owner:
        # آنلاین‌هایی که در لیست کلاینت‌ها نیستند هم برای مالک دیده شوند
        for pid, emails in onl.items():
            for em in sorted(emails or ()):
                em = str(em).strip()
                if em and em.casefold() not in remote[pid]:
                    remote[pid][em.casefold()] = dict(email=em, total=0, expiryTime=0, enable=True, up=0, down=0,
                                                       inbound=0, uid="", subId="", ibs=[], online_only=True)

    base = sub_base()
    sub_pfx = sub_prefix()
    base_is_local = _is_local_base(base)
    out = []
    admin_can_view_client_coef = True
    if not is_owner:
        with db() as c:
            admin_policy = c.execute(
                "SELECT can_set_client_coef FROM admins WHERE id=? AND active=1",
                (u["id"],)
            ).fetchone()
        admin_can_view_client_coef = bool(admin_policy and admin_policy["can_set_client_coef"])
    for r in rows:
        pst = states.get(r["panel_id"])
        data = pst["data_state"] if pst else "error"
        s = remote.get(r["panel_id"], {}).get(str(r["email"] or "").strip().casefold(), {})
        real = (s.get("up") or 0) + (s.get("down") or 0)
        try:
            stored_ibs = _int_ids(json.loads(r["inbounds"] or "[]"))
        except (ValueError, TypeError):
            stored_ibs = []
        client_ibs = [x for x in (s.get("ibs") or stored_ibs or [r["inbound"]]) if x and x not in off_ibs.get(r["panel_id"], ())]
        # Do not expose the owner's inherited admin multiplier to an admin
        # who is not allowed to manage per-client coefficients. Keep the real
        # coefficient in storage for billing; only mask the API representation.
        visible_coef = float(r["coef"] if r["coef"] is not None else 1)
        if not is_owner and not admin_can_view_client_coef:
            visible_coef = 1.0
        ekey = str(r["email"] or "").strip().casefold()
        links = bound.get(ekey, {})
        user_pids = {r["panel_id"]} | set(links)
        all_inbound_names = _ib_names(rem, r["panel_id"], client_ibs)
        resource_count = len(client_ibs)
        group_count = resource_count if r["panel_id"] in pg_ids else 0
        seen_remote = [s] if s and not s.get("online_only") else []
        for secondary in sorted(user_pids - {r["panel_id"]}):
            secondary_row = remote.get(secondary, {}).get(ekey)
            if not secondary_row or secondary_row.get("online_only"):
                continue
            seen_remote.append(secondary_row)
            real += (secondary_row.get("up") or 0) + (secondary_row.get("down") or 0)
            ids = [i for i in (secondary_row.get("ibs") or [secondary_row.get("inbound")])
                   if i and i not in off_ibs.get(secondary, ())]
            all_inbound_names.extend(_ib_names(rem, secondary, ids))
            resource_count += len(ids)
            if secondary in pg_ids:
                group_count += len(ids)
        disp_quota, disp_used = _display_quota_used(r["volume"], r["coef"], real, s.get("total") or 0)
        # آنلاین بودن روی همهٔ پنل‌های متصلِ کاربر بررسی می‌شود، نه فقط پنل اصلی.
        onl_hits = _online_hits(onl, user_pids, r["email"], pnames)
        out.append(dict(panels=[dict(id=i, name=pnames[i], pg=i in pg_ids,
                                     state=_link_state(snaps.get(i), remote.get(i), ekey, links.get(i)))
                                for i in sorted(x for x in user_pids if x in pnames)],
                        email=r["email"], admin=r["admin"] or "مالک", panel=" + ".join(pnames[pid] for pid in sorted(user_pids) if pid in pnames) or r["panel"] or "-",
                        inbound=r["inbound"], volume=r["volume"], coef=visible_coef,
                        admin_id=r["admin_id"], panel_id=r["panel_id"],
                        created=r["created_at"] or 0, seq=r["seq"],
                        sub=f"{sub_pfx}{_sub_path_id(dict(r))}" if _sub_path_id(dict(r)) and has_perm("view_sub_links") else "",
                        sub_local_warning=base_is_local,
                        used=disp_used, real=real / GB,
                        # حجم نمایشی = همان حجم فروخته‌شده (بدون اعمال ضریب)؛ سهمیهٔ واقعی 3x-ui جدا برگردانده می‌شود.
                        panel_volume=round(disp_quota, 2),
                        real_panel_volume=(round(s.get("total", 0) / GB, 2) if s.get("total") else
                                           round(_effective_quota_gb(r["volume"] or 0, r["coef"] if r["coef"] is not None else 1), 2)),
                        expiry=s.get("expiryTime", r["expiry"]), enable=all(x.get("enable", True) for x in seen_remote),
                        offline=data in ("error", "stale"), data_state=data, external=False,
                        online=True if onl_hits else _is_online(onl, r["panel_id"], r["email"]),
                        online_panels=onl_hits,
                        inbound_names=list(dict.fromkeys(all_inbound_names)),
                        inbound_count=resource_count, group_count=group_count, xui_inbound_count=resource_count-group_count))
    if is_owner:
        local = {(pid, key) for r in rows for key in [str(r["email"] or "").strip().casefold()]
                 for pid in ({r["panel_id"]} | set(bound.get(key, {})))}
        with db() as c:
            external_coefs = {(int(x["panel_id"]), x["email"]): float(x["coef"] or 1)
                              for x in c.execute("SELECT panel_id,email,coef FROM external_client_coefficients")}
            external_bases = {(int(x["panel_id"]), x["email"]): float(x["base_volume"] or 0)
                              for x in c.execute("SELECT panel_id,email,base_volume FROM external_client_coefficients")}
        for pid, m in remote.items():
            data = states[pid]["data_state"]
            for email_key, s in m.items():
                em = str(s.get("email") or email_key).strip()
                if (pid, email_key) not in local:
                    real = s["up"] + s["down"]
                    # External clients use the panel-reported quota and measured traffic.
                    vol = round(s["total"] / GB, 2)
                    ext_coef = external_coefs.get((int(pid), em), 1.0)
                    disp_quota, disp_used = _display_quota_used(external_bases.get((int(pid), em), 0), ext_coef, real, s["total"])
                    out.append(dict(panels=[dict(id=pid, name=names[pid], pg=pid in pg_ids,
                                                 state="ok" if data not in ("error", "stale") else "unreachable")],
                                    email=em, admin="پنل اصلی", panel=names[pid], panel_id=pid, sub="",
                                    sub_local_warning=base_is_local,
                                    inbound=s["inbound"],
                                    volume=round(disp_quota, 2), coef=ext_coef,
                                    panel_volume=round(disp_quota, 2), real_panel_volume=vol,
                                    used=disp_used, real=real / GB,
                                    expiry=s["expiryTime"], enable=s["enable"], offline=data in ("error", "stale"),
                                    data_state=data, external=True,
                                    online=_is_online(onl, pid, em),
                                    online_panels=_online_hits(onl, [pid], em, names),
                                    inbound_names=_ib_names(rem, pid, [x for x in (s.get("ibs") or [s["inbound"]]) if x not in off_ibs.get(pid, ())]),
                                    inbound_count=len([x for x in (s.get("ibs") or [s["inbound"]]) if x and x not in off_ibs.get(pid, ())]),
                                    **_split_res("pasarguard" if pid in pg_ids else "xui", [x for x in (s.get("ibs") or [s["inbound"]]) if x and x not in off_ibs.get(pid, ())])))
    if is_owner:
        out = _fold_same_name(out)
    if request.args.get("meta"):
        return jsonify(clients=out, panels=list(states.values()),
                       notification_settings=_panel_notification_defaults(), generated_at=int(time.time()))
    return jsonify(out)


@app.post("/api/clients/refresh")
@auth()
def clients_refresh():
    """همگام‌سازی اجباری و زنده از پنل(ها)؛ پاسخ فقط بعد از پایان دریافت واقعی برمی‌گردد."""
    u = session["u"]
    body = request.get_json(silent=True) or {}
    with db() as c:
        if u["role"] == "owner":
            allowed = {r["id"] for r in c.execute("SELECT id FROM panels")}
        else:
            allowed = {r["panel_id"] for r in c.execute(
                """SELECT DISTINCT panel_id FROM clients WHERE admin_id=?
                   UNION SELECT b.panel_id FROM client_panel_bindings b
                   JOIN clients cl ON cl.email=b.email WHERE cl.admin_id=?""", (u["id"], u["id"]))}
    want = body.get("panel")
    targets = sorted(allowed) if want in (None, "", 0) else [int(num(want))] if int(num(want)) in allowed else []
    if not targets:
        return jsonify(ok=False, error="هیچ پنل مجازی برای همگام‌سازی انتخاب نشده است", panels=[]), 400

    def sync_one(pid):
        try:
            snap = SYNC.refresh_force(pid, timeout=90)
            return dict(panel_id=pid, status=snap.get("status"), clients_count=len(snap.get("clients") or {}),
                        last_sync=_iso(snap.get("last_sync")), error=snap.get("error"),
                        error_type=snap.get("error_type"), source=snap.get("source"))
        except Exception as e:
            return dict(panel_id=pid, status="error", clients_count=0, error=str(e)[:240], error_type="sync_failed")

    with ThreadPoolExecutor(max_workers=min(8, max(1, len(targets)))) as pool:
        results = list(pool.map(sync_one, targets))
    ok = all(x["status"] == "connected" for x in results)
    # 202: the manual refresh kicks a forced sync; the payload carries the
    # per-panel results for clients that wait on them.
    return jsonify(ok=ok, scheduled=targets, panels=results, generated_at=int(time.time())), 202


@app.get("/api/panels/reconcile-preview")
@auth(owner=True)
def panels_reconcile_preview():
    """Read-only per-panel user reconciliation. Never creates, deletes or moves users."""
    with db() as c:
        panel_rows = [dict(r) for r in c.execute("SELECT id,name,ptype,enabled FROM panels ORDER BY id").fetchall()]
        client_rows = [dict(r) for r in c.execute("SELECT email,panel_id FROM clients ORDER BY email").fetchall()]
        binding_rows = [dict(r) for r in c.execute(
            "SELECT email,panel_id,status,error FROM client_panel_bindings ORDER BY panel_id,email").fetchall()]
    all_local = {str(r.get("email") or "").strip().casefold() for r in client_rows if str(r.get("email") or "").strip()}
    out, remote_seen = [], {}
    for pr in panel_rows:
        pid = int(pr["id"])
        primary = {str(r["email"]).strip().casefold() for r in client_rows
                   if int(r.get("panel_id") or 0) == pid and str(r.get("email") or "").strip()}
        panel_bindings = [r for r in binding_rows if int(r.get("panel_id") or 0) == pid]
        bound = {str(r["email"]).strip().casefold() for r in panel_bindings if str(r.get("email") or "").strip()}
        expected = primary | bound
        try:
            dp = _decrypted_panel(pid)
            if not dp:
                raise XErr("پنل حذف یا غیرفعال شده است")
            provider = _providers.get_provider(dp)
            if str(pr.get("ptype") or "xui").lower() == "pasarguard":
                remote_map = provider.panel_usage_summary()
            else:
                remote_map = provider.panel_usage_summary(fresh=True)
            remote_names = {str(v.get("username") or v.get("email") or k).strip().casefold()
                            for k, v in (remote_map or {}).items()
                            if str(v.get("username") or v.get("email") or k).strip()}
            for name in remote_names:
                remote_seen.setdefault(name, []).append(pid)
            missing_remote = sorted(expected - remote_names)
            untracked_remote = sorted(remote_names - all_local)
            orphan_bindings = sorted(bound - all_local)
            errors = [{"email": str(r["email"]), "status": str(r.get("status") or ""),
                       "error": str(r.get("error") or "")[:240]}
                      for r in panel_bindings if str(r.get("status") or "").lower() not in ("synced", "pending")]
            out.append({"panel_id": pid, "panel_name": pr.get("name"), "panel_type": pr.get("ptype") or "xui",
                        "local_primary_count": len(primary), "local_binding_count": len(bound),
                        "local_expected_count": len(expected), "remote_count": len(remote_names),
                        "missing_remote": missing_remote[:200], "untracked_remote": untracked_remote[:200],
                        "orphan_bindings": orphan_bindings[:200], "binding_errors": errors[:200],
                        "ok": not (missing_remote or untracked_remote or orphan_bindings or errors)})
        except Exception as exc:
            out.append({"panel_id": pid, "panel_name": pr.get("name"), "panel_type": pr.get("ptype") or "xui",
                        "local_primary_count": len(primary), "local_binding_count": len(bound),
                        "local_expected_count": len(expected), "remote_count": None,
                        "missing_remote": [], "untracked_remote": [], "orphan_bindings": [], "binding_errors": [],
                        "ok": False, "error": str(exc)[:300]})
    duplicates = [{"email": email, "panel_ids": ids} for email, ids in sorted(remote_seen.items()) if len(ids) > 1]
    return jsonify(ok=True, local_unique_count=len(all_local), panels=out,
                   remote_duplicate_emails=duplicates[:300], generated_at=int(time.time()), read_only=True)


@app.get("/api/panels/sync-status")
@auth(owner=True)
def panels_sync_status():
    """وضعیت واقعی همگام‌سازی هر پنل (فقط مالک): زمان پاسخ، تعداد کاربر، آخرین sync، خطا و endpointها."""
    with db() as c:
        prs = c.execute("SELECT id, name, url FROM panels ORDER BY id").fetchall()
    out = []
    for r in prs:
        sn = SYNC.ensure(r["id"])
        d = _panel_state(r["id"], r["name"], sn, True)
        d.update(source=sn["source"] if sn else None, warnings=sn["warnings"] if sn else [],
                 online_error=sn["online_error"] if sn else None, endpoints=sn["endpoints"] if sn else [],
                 ttl_seconds=SYNC.ttl)
        out.append(d)
    return jsonify(panels=out, generated_at=int(time.time()))


@app.get("/api/reports")
@auth()
def reports_data():
    """Traffic analytics from measured counter deltas persisted in admin_usage_ledger."""
    u = session["u"]
    now = int(time.time())
    today_start = int(datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    month_start = int(datetime.fromtimestamp(now).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp())
    # Optional inclusive date range, interpreted in server local time.
    def parse_date(value, fallback):
        if not value:
            return fallback
        try:
            return int(datetime.strptime(value, "%Y-%m-%d").timestamp())
        except (TypeError, ValueError):
            raise ValueError("بازه تاریخ نامعتبر است؛ قالب YYYY-MM-DD")
    hours_mode = request.args.get("hours") == "24"
    try:
        if hours_mode:
            start_ts, end_ts = now - 86400, now
        else:
            start_ts = parse_date(request.args.get("from"), now - 29 * 86400)
            end_date = request.args.get("to")
            end_ts = parse_date(end_date, now) + (86399 if end_date else 0)
        if start_ts > end_ts or end_ts - start_ts > 366 * 86400:
            return jsonify(error="بازه گزارش نامعتبر است (حداکثر ۳۶۶ روز)"), 400
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    # Traffic history is owned by the administrator account, not selected by server panel.
    # Non-owner administrators are always hard-scoped to their own ledger rows.
    if u["role"] == "owner":
        try:
            admin_id = int(request.args.get("admin_id", "0") or 0)
        except (TypeError, ValueError):
            return jsonify(error="شناسه ادمین نامعتبر است"), 400
        admin_sql = " AND l.admin_id=?" if admin_id > 0 else ""
        admin_args = (admin_id,) if admin_id > 0 else ()
    else:
        admin_sql = " AND l.admin_id=?"
        admin_args = (int(u["id"]),)
    where_sql = admin_sql
    where_args = admin_args
    # مالک بدون فیلتر ادمین: کل ترافیک پنل (شمارندهٔ اینباند) از لحظهٔ شروع ثبت، قبل از آن دفتر مصرف ادمین‌ها.
    merged = u["role"] == "owner" and not admin_args
    with db() as c:
        since = 0
        if merged:
            try:
                sr = c.execute("SELECT value FROM app_settings WHERE key='panel_traffic_since'").fetchone()
                since = int(sr[0]) if sr else 0
            except (TypeError, ValueError):
                since = 0

        def total_between(a, b):
            if merged and since:
                t = dict(bytes=0, up=0, down=0, events=0)
                if b >= since:
                    pr = c.execute("SELECT COALESCE(SUM(up_bytes),0) u,COALESCE(SUM(down_bytes),0) d,COUNT(*) n FROM panel_traffic_ledger WHERE ts>=? AND ts<=?",
                                   (max(a, since), b)).fetchone()
                    t["up"] += int(pr["u"]); t["down"] += int(pr["d"]); t["events"] += int(pr["n"])
                if a < since:
                    lr = c.execute("SELECT COALESCE(SUM(up_bytes),0) u,COALESCE(SUM(down_bytes),0) d,COUNT(*) n FROM admin_usage_ledger WHERE ts>=? AND ts<?",
                                   (a, min(b + 1, since))).fetchone()
                    t["up"] += int(lr["u"]); t["down"] += int(lr["d"]); t["events"] += int(lr["n"])
                t["bytes"] = t["up"] + t["down"]
                return {"bytes": t["bytes"], "gb": round(t["bytes"] / GB, 6), "upload_bytes": t["up"],
                        "download_bytes": t["down"], "events": t["events"]}
            row = c.execute("SELECT COALESCE(SUM(l.delta_bytes),0) AS bytes, COALESCE(SUM(l.up_bytes),0) AS upload_bytes, COALESCE(SUM(l.down_bytes),0) AS download_bytes, COUNT(*) AS events "
                            "FROM admin_usage_ledger l WHERE l.ts>=? AND l.ts<=?" + where_sql,
                            (a, b) + where_args).fetchone()
            return {"bytes": int(row["bytes"] or 0), "gb": round(int(row["bytes"] or 0) / GB, 6),
                    "upload_bytes": int(row["upload_bytes"] or 0), "download_bytes": int(row["download_bytes"] or 0),
                    "events": int(row["events"] or 0)}
        bucket_expr = "strftime('%Y-%m-%d %H:00',l.ts,'unixepoch','localtime')" if hours_mode else "date(l.ts,'unixepoch','localtime')"
        if merged and since:
            dm = {}
            if end_ts >= since:
                for r in c.execute("SELECT " + bucket_expr + " AS day, SUM(l.up_bytes+l.down_bytes) AS bytes, COUNT(*) AS events "
                                   "FROM panel_traffic_ledger l WHERE l.ts>=? AND l.ts<=? GROUP BY day", (max(start_ts, since), end_ts)):
                    dm[r["day"]] = [int(r["bytes"] or 0), int(r["events"] or 0)]
            if start_ts < since:
                for r in c.execute("SELECT " + bucket_expr + " AS day, SUM(l.delta_bytes) AS bytes, COUNT(*) AS events "
                                   "FROM admin_usage_ledger l WHERE l.ts>=? AND l.ts<? GROUP BY day", (start_ts, min(end_ts + 1, since))):
                    cur_ = dm.setdefault(r["day"], [0, 0])
                    cur_[0] += int(r["bytes"] or 0); cur_[1] += int(r["events"] or 0)
            daily_rows = [{"day": k, "bytes": v[0], "events": v[1]} for k, v in sorted(dm.items())]
        else:
            daily_rows = c.execute(
                "SELECT " + bucket_expr + " AS day, SUM(l.delta_bytes) AS bytes, COUNT(*) AS events "
                "FROM admin_usage_ledger l WHERE l.ts>=? AND l.ts<=?" + where_sql +
                " GROUP BY day ORDER BY day",
                (start_ts, end_ts) + where_args).fetchall()
        # The admin ledger gives client/admin attribution. Once panel-level polling
        # starts, the owner-wide total switches to real 3x-ui inbound counters; those
        # counters cannot safely be attributed to individual clients or admins.
        breakdown_end_sql = " AND l.ts<?" if merged and since else ""
        breakdown_args = (min(end_ts + 1, since),) if breakdown_end_sql else ()
        admin_rows = c.execute(
            "SELECT l.admin_id, COALESCE(a.username,'حذف‌شده/نامشخص') AS username, "
            "SUM(l.delta_bytes) AS bytes, SUM(COALESCE(l.up_bytes,0)) AS up_bytes, "
            "SUM(COALESCE(l.down_bytes,0)) AS down_bytes, COUNT(*) AS events, COUNT(DISTINCT l.email) AS clients "
            "FROM admin_usage_ledger l LEFT JOIN admins a ON a.id=l.admin_id "
            "WHERE l.ts>=? AND l.ts<=?" + where_sql + breakdown_end_sql +
            " GROUP BY l.admin_id, a.username ORDER BY bytes DESC",
            (start_ts, end_ts) + where_args + breakdown_args).fetchall()
        daily = [{"date": r["day"], "bytes": int(r["bytes"] or 0),
                  "gb": round(int(r["bytes"] or 0) / GB, 6), "events": int(r["events"] or 0)}
                 for r in daily_rows]
        by_admin = [{"admin_id": int(r["admin_id"]), "admin": r["username"],
                     "bytes": int(r["bytes"] or 0), "gb": round(int(r["bytes"] or 0) / GB, 6),
                     "upload_bytes": int(r["up_bytes"] or 0), "download_bytes": int(r["down_bytes"] or 0),
                     "events": int(r["events"] or 0), "clients": int(r["clients"] or 0)}
                    for r in admin_rows]
        client_rows = c.execute(
            "SELECT l.email,l.admin_id,COALESCE(a.username,'حذف‌شده/نامشخص') AS admin,"
            "l.panel_id,SUM(l.delta_bytes) AS bytes,SUM(COALESCE(l.up_bytes,0)) AS up_bytes,"
            "SUM(COALESCE(l.down_bytes,0)) AS down_bytes,COUNT(*) AS events "
            "FROM admin_usage_ledger l LEFT JOIN admins a ON a.id=l.admin_id "
            "WHERE l.ts>=? AND l.ts<=?" + where_sql + breakdown_end_sql +
            " GROUP BY l.email,l.admin_id,l.panel_id ORDER BY bytes DESC LIMIT 500",
            (start_ts, end_ts) + where_args + breakdown_args).fetchall()
        by_client = [{"email": r["email"], "admin_id": int(r["admin_id"]), "admin": r["admin"],
                      "panel_id": int(r["panel_id"]), "bytes": int(r["bytes"] or 0),
                      "gb": round(int(r["bytes"] or 0) / GB, 6),
                      "upload_bytes": int(r["up_bytes"] or 0), "download_bytes": int(r["down_bytes"] or 0),
                      "events": int(r["events"] or 0)} for r in client_rows]
        range_total = total_between(start_ts, end_ts)
        today = total_between(today_start, now)
        month = total_between(month_start, now)
        if merged and since:
            # Before panel-level tracking began, retain the per-client usage events.
            legacy_details = c.execute(
                "SELECT l.ts,l.admin_id,COALESCE(a.username,'حذف‌شده/نامشخص') AS admin,l.email,l.panel_id,"
                "l.delta_bytes,COALESCE(l.up_bytes,0) AS up_bytes,COALESCE(l.down_bytes,0) AS down_bytes,"
                "l.used_gb,l.charged_gb,l.unfunded_gb,l.inbound_id,l.reason,'admin_ledger' AS source "
                "FROM admin_usage_ledger l LEFT JOIN admins a ON a.id=l.admin_id "
                "WHERE l.ts>=? AND l.ts<=? AND l.ts<? ORDER BY l.ts DESC LIMIT 500",
                (start_ts, end_ts, since)).fetchall() if start_ts < since else []
            panel_details = c.execute(
                "SELECT l.ts,NULL AS admin_id,'ترافیک کل پنل' AS admin,'' AS email,l.panel_id,"
                "(l.up_bytes+l.down_bytes) AS delta_bytes,l.up_bytes,l.down_bytes,"
                "0 AS used_gb,0 AS charged_gb,0 AS unfunded_gb,0 AS inbound_id,"
                "'شمارنده واقعی اینباندهای 3x-ui' AS reason,'panel_ledger' AS source,"
                "COALESCE(p.name,'پنل #' || l.panel_id) AS panel_name "
                "FROM panel_traffic_ledger l LEFT JOIN panels p ON p.id=l.panel_id "
                "WHERE l.ts>=? AND l.ts<=? ORDER BY l.ts DESC LIMIT 500",
                (max(start_ts, since), end_ts)).fetchall() if end_ts >= since else []
            details = sorted([dict(r) for r in legacy_details] + [dict(r) for r in panel_details],
                             key=lambda r: int(r.get('ts') or 0), reverse=True)[:500]
        else:
            details = [dict(r) for r in c.execute(
                "SELECT l.ts,l.admin_id,COALESCE(a.username,'حذف‌شده/نامشخص') AS admin,l.email,l.panel_id,"
                "l.delta_bytes,COALESCE(l.up_bytes,0) AS up_bytes,COALESCE(l.down_bytes,0) AS down_bytes,"
                "l.used_gb,l.charged_gb,l.unfunded_gb,l.inbound_id,l.reason,'admin_ledger' AS source "
                "FROM admin_usage_ledger l LEFT JOIN admins a ON a.id=l.admin_id "
                "WHERE l.ts>=? AND l.ts<=?" + where_sql + " ORDER BY l.ts DESC LIMIT 500",
                (start_ts, end_ts) + where_args).fetchall()]
    coverage_note = ("از زمان شروع ثبت سطح پنل، مجموع مصرف از شمارنده واقعی اینباندهای 3x-ui خوانده می‌شود؛ تفکیک ادمین/کلاینت فقط برای بخش قدیمی دفتر مصرف معتبر است. قبل از شروع ثبت پنل، تاریخچه‌ای از شمارنده کل پنل در دسترس نیست."
                     if merged and since and end_ts >= since else
                     "مقادیر از اختلاف شمارنده‌های واقعی ثبت‌شده به دست آمده‌اند؛ قبل از اولین نمونه‌برداری، تاریخچه واقعی وجود ندارد.")
    return jsonify(ok=True, range={"from": datetime.fromtimestamp(start_ts).strftime("%Y-%m-%d %H:%M" if hours_mode else "%Y-%m-%d"),
                                   "to": datetime.fromtimestamp(end_ts).strftime("%Y-%m-%d %H:%M" if hours_mode else "%Y-%m-%d")},
                   today=today, month=month, total=range_total, daily=daily, by_admin=by_admin, by_client=by_client,
                   details=details,
                   source="panel_traffic_ledger+admin_usage_ledger" if (merged and since) else "admin_usage_ledger",
                   breakdown_complete=not (merged and since and end_ts >= since),
                   tracking_since=(since or None), note=coverage_note)


# ---------- Profit & cost dashboard / admin volume forecast / data health ----------
def _days_arg(default=30, lo=1, hi=366):
    return int(num(request.args.get("days"), default, lo, hi))


# ---------- Operating expenses and monthly financial report ----------
def _expense_date(value, field="تاریخ"):
    raw = str(value or "").strip()
    try:
        datetime.strptime(raw, "%Y-%m-%d")
        return raw, None
    except (TypeError, ValueError):
        return None, f"{field} باید به شکل YYYY-MM-DD باشد"


def _expense_payload(data):
    d = data if isinstance(data, dict) else {}
    title = str(d.get("title") or "").strip()[:120]
    category = str(d.get("category") or "other").strip()[:40] or "other"
    note = str(d.get("note") or "").strip()[:500]
    recurrence = str(d.get("recurrence") or "once").strip().lower()
    try:
        amount = int(str(d.get("amount_toman") or "0").replace(",", "").replace("٬", "").strip())
    except (TypeError, ValueError):
        return None, "مبلغ هزینه باید عدد صحیح باشد"
    expense_date, err = _expense_date(d.get("expense_date"), "تاریخ شروع")
    if err:
        return None, err
    end_date = None
    if d.get("end_date"):
        end_date, err = _expense_date(d.get("end_date"), "تاریخ پایان")
        if err:
            return None, err
        if end_date < expense_date:
            return None, "تاریخ پایان نمی‌تواند قبل از تاریخ شروع باشد"
    if not title:
        return None, "عنوان هزینه الزامی است"
    if amount <= 0 or amount > 10_000_000_000_000:
        return None, "مبلغ هزینه باید بیشتر از صفر و در محدوده مجاز باشد"
    if recurrence not in ("once", "monthly"):
        return None, "نوع تکرار نامعتبر است"
    if recurrence == "once":
        end_date = None
    return dict(title=title, category=category, amount_toman=amount, expense_date=expense_date,
                recurrence=recurrence, end_date=end_date, note=note), None


@app.route("/api/expenses", methods=["GET", "POST"])
@auth(owner=True)
def operating_expenses():
    if request.method == "POST":
        values, err = _expense_payload(request.get_json(silent=True) or {})
        if err:
            return jsonify(error=err), 400
        now = int(time.time())
        actor = str(session.get("u", {}).get("name") or "owner")
        with db() as c:
            cur = c.execute("INSERT INTO operating_expenses(title,category,amount_toman,expense_date,recurrence,end_date,note,active,created_by,created_at,updated_at) "
                            "VALUES(?,?,?,?,?,?,?,1,?,?,?)",
                            (values["title"], values["category"], values["amount_toman"], values["expense_date"],
                             values["recurrence"], values["end_date"], values["note"], actor, now, now))
            expense_id = cur.lastrowid
        audit("operating_expense_created", str(expense_id), True, f"amount={values['amount_toman']}; recurrence={values['recurrence']}")
        return jsonify(ok=True, id=expense_id)
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM operating_expenses WHERE active=1 ORDER BY expense_date DESC,id DESC LIMIT 300")]
    return jsonify(ok=True, rows=rows)


@app.route("/api/expenses/<int:expense_id>", methods=["PUT", "DELETE"])
@auth(owner=True)
def operating_expense_item(expense_id):
    with db() as c:
        old = c.execute("SELECT * FROM operating_expenses WHERE id=? AND active=1", (expense_id,)).fetchone()
        if not old:
            return jsonify(error="هزینه پیدا نشد"), 404
        if request.method == "DELETE":
            c.execute("UPDATE operating_expenses SET active=0,archived_at=?,updated_at=? WHERE id=?", (int(time.time()), int(time.time()), expense_id))
            archived = True
        else:
            archived = False
            values, err = _expense_payload(request.get_json(silent=True) or {})
            if err:
                return jsonify(error=err), 400
            c.execute("UPDATE operating_expenses SET title=?,category=?,amount_toman=?,expense_date=?,recurrence=?,end_date=?,note=?,updated_at=? WHERE id=?",
                      (values["title"], values["category"], values["amount_toman"], values["expense_date"],
                       values["recurrence"], values["end_date"], values["note"], int(time.time()), expense_id))
    if archived:
        audit("operating_expense_archived", str(expense_id))
        return jsonify(ok=True)
    audit("operating_expense_updated", str(expense_id), True, f"amount={values['amount_toman']}; recurrence={values['recurrence']}")
    return jsonify(ok=True)


def _month_bounds(month):
    try:
        first = datetime.strptime(month, "%Y-%m").date().replace(day=1)
    except (TypeError, ValueError):
        return None, None, None
    next_month = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    last = next_month - timedelta(days=1)
    start_ts = int(time.mktime(datetime.combine(first, datetime.min.time()).timetuple()))
    end_ts = int(time.mktime(datetime.combine(next_month, datetime.min.time()).timetuple())) - 1
    return first, last, (start_ts, end_ts)


def _monthly_financial_totals(month):
    """Accrual-style monthly report based on recorded sales orders, not the legacy payment ledger."""
    first, last, bounds = _month_bounds(month)
    if not bounds:
        return None
    start_ts, end_ts = bounds
    with db() as c:
        sales = c.execute(
            "SELECT COUNT(*) n, COALESCE(SUM(price_toman),0) revenue, "
            "COALESCE(SUM(cost_toman),0) sales_cost, COALESCE(SUM(profit_toman),0) sales_profit, "
            "COALESCE(SUM(volume_gb),0) volume_gb "
            "FROM sales_orders WHERE voided=0 AND admin_id=0 AND ts>=? AND ts<=?", (start_ts, end_ts)
        ).fetchone()
        collected = c.execute(
            "SELECT COALESCE(SUM(p.amount_toman),0) amount FROM sales_order_payments p "
            "JOIN sales_orders o ON o.id=p.order_id "
            "WHERE o.voided=0 AND o.admin_id=0 AND p.voided=0 AND p.ts>=? AND p.ts<=?", (start_ts, end_ts)
        ).fetchone()
        expenses = [dict(r) for r in c.execute(
            "SELECT id,title,category,amount_toman,expense_date,recurrence,end_date,note FROM operating_expenses "
            "WHERE expense_date<=? AND (end_date IS NULL OR end_date>=?) AND (active=1 OR archived_at>=?) ORDER BY category,title",
            (last.isoformat(), first.isoformat(), start_ts))]

    revenue = int(sales["revenue"] or 0)
    sales_cost = int(sales["sales_cost"] or 0)
    sales_profit = int(sales["sales_profit"] or 0)
    expense_rows = []
    operating_cost = 0
    for e in expenses:
        if e["recurrence"] == "once":
            if first.isoformat() <= e["expense_date"] <= last.isoformat():
                occurrences = 1
            else:
                continue
        else:
            occurrences = 1
        amount = int(e["amount_toman"]) * occurrences
        operating_cost += amount
        expense_rows.append({**e, "month_amount": amount, "occurrences": occurrences})

    total_cost = sales_cost + operating_cost
    return dict(month=month, sales=revenue, net_revenue=revenue, collected=int(collected["amount"] or 0),
                order_count=int(sales["n"] or 0),
                volume_gb=round(float(sales["volume_gb"] or 0), 3), sales_cost=sales_cost,
                traffic_cost=sales_cost, operating_cost=operating_cost, expenses=expense_rows,
                sales_profit=sales_profit, total_cost=total_cost, profit=sales_profit - operating_cost)


@app.get("/api/financial-report")
@auth(owner=True)
def monthly_financial_report():
    month = str(request.args.get("month") or time.strftime("%Y-%m")).strip()
    current = _monthly_financial_totals(month)
    if current is None:
        return jsonify(error="ماه باید به شکل YYYY-MM باشد"), 400
    first, _, _ = _month_bounds(month)
    previous_date = first.replace(day=1) - timedelta(days=1)
    previous = _monthly_financial_totals(previous_date.strftime("%Y-%m"))
    current["previous"] = previous
    current["profit_change"] = current["profit"] - previous["profit"]
    current["revenue_change"] = current["net_revenue"] - previous["net_revenue"]
    current["note"] = "گزارش بر اساس سفارش‌های ثبت‌شده در بخش ثبت فروش محاسبه می‌شود: مبلغ فروش منهای هزینه ثبت‌شده همان سفارش و هزینه‌های جانبی. دریافتی نقدی جداگانه نمایش داده می‌شود."
    return jsonify(ok=True, report=current)


@app.get("/api/forecast")
@auth()
def volume_forecast():
    """پیش‌بینی اتمام حجم ادمین‌ها بر اساس میانگین مصرف روزانه (حجم ضریب‌خورده که از اعتبار کم می‌شود)."""
    u = session["u"]
    now = int(time.time())
    window = _days_arg(7, 1, 60)
    target = int(num(request.args.get("target_days"), 30, 7, 180))
    price = _bulk_price()
    with db() as c:
        if u["role"] == "owner":
            admins = c.execute("SELECT id,username,volume,active FROM admins WHERE active=1 ORDER BY username").fetchall()
        else:
            admins = c.execute("SELECT id,username,volume,active FROM admins WHERE id=?", (u["id"],)).fetchall()
        out = []
        for a in admins:
            aid = int(a["id"])
            first = c.execute("SELECT MIN(ts) FROM admin_usage_ledger WHERE admin_id=?", (aid,)).fetchone()[0]
            span = max(1.0, min(window * 86400, (now - int(first)) if first else 0) / 86400.0) if first else 0.0
            bill = float(c.execute("SELECT COALESCE(SUM(COALESCE(NULLIF(billable_gb,0),used_gb)),0) FROM admin_usage_ledger WHERE admin_id=? AND ts>=?",
                                   (aid, now - window * 86400)).fetchone()[0] or 0)
            avg = bill / span if span else 0.0
            vol = max(0.0, float(a["volume"] or 0))
            days_left = (vol / avg) if avg > 0.0005 else None
            if days_left is None:
                status = "empty" if vol <= 0 else "idle"
            elif days_left <= 3:
                status = "critical"
            elif days_left <= 7:
                status = "warning"
            else:
                status = "ok"
            need = max(0.0, avg * target - vol)
            suggest = int(math.ceil(need / 10.0) * 10) if need > 0 else 0         # گرد به بالا به مضرب ۱۰ گیگ
            out.append(dict(admin_id=aid, admin=a["username"], remaining_gb=round(vol, 2), avg_daily_gb=round(avg, 3),
                            days_left=round(days_left, 1) if days_left is not None else None,
                            depletion_date=time.strftime("%Y-%m-%d", time.localtime(now + days_left * 86400)) if days_left is not None and days_left < 3650 else None,
                            status=status, suggested_gb=suggest, suggested_cost=suggest * price if price else None,
                            observed_days=round(span, 1)))
    order = {"empty": 0, "critical": 1, "warning": 2, "ok": 3, "idle": 4}
    out.sort(key=lambda r: (order.get(r["status"], 9), r["days_left"] if r["days_left"] is not None else 1e9))
    return jsonify(ok=True, window_days=window, target_days=target, price_per_gb=price, rows=out)


@app.get("/api/data-health")
@auth(owner=True)
def data_health():
    """مقایسهٔ عدد پنل اصلی با AMPanel و یافتن داده‌های بی‌صاحب/ناسازگار."""
    now = int(time.time())
    issues, panels_out = [], []
    with db() as c:
        prs = c.execute("SELECT id,name FROM panels ORDER BY id").fetchall()
        local = {}
        for r in c.execute("SELECT email,admin_id,panel_id FROM clients"):
            local.setdefault(int(r["panel_id"] or 0), {})[str(r["email"] or "").strip().casefold()] = int(r["admin_id"] or 0)
        since_row = c.execute("SELECT value FROM app_settings WHERE key='panel_traffic_since'").fetchone()
        ledger = c.execute("SELECT COUNT(*),MAX(ts) FROM admin_usage_ledger").fetchone()
        ptl = c.execute("SELECT COUNT(*),MAX(ts) FROM panel_traffic_ledger").fetchone()
        neg_admins = [r["username"] for r in c.execute("SELECT username FROM admins WHERE active=1 AND COALESCE(volume,0)<=0")]
    for pr in prs:
        pid = int(pr["id"])
        sn = SYNC.get(pid)
        d = dict(panel_id=pid, name=pr["name"], status=(sn or {}).get("status", "pending"), age_seconds=None,
                 panel_total_bytes=None, client_bytes=None, gap_bytes=None, panel_clients=None, registered_clients=len(local.get(pid, {})),
                 external_clients=None, missing_clients=None, top_external=[], error=(sn or {}).get("error"))
        if sn and sn.get("last_sync"):
            d["age_seconds"] = int(now - sn["last_sync"])
        if sn and sn.get("clients") is not None and sn.get("status") != "pending":
            rem = {str(v.get("email") or k).strip().casefold(): v for k, v in sn["clients"].items()}
            mine = local.get(pid, {})
            ext = [(k, v) for k, v in rem.items() if k not in mine]
            tot = sn.get("inbound_totals") or {}
            d["panel_total_bytes"] = _panel_local_total(pid, sum(int(a) + int(b) for a, b in tot.values()) if tot else None)
            d["client_bytes"] = sum(int(v.get("up") or 0) + int(v.get("down") or 0) for v in rem.values())
            if d["panel_total_bytes"] is not None:
                d["gap_bytes"] = max(0, d["panel_total_bytes"] - d["client_bytes"])
            d["panel_clients"] = len(rem)
            d["external_clients"] = len(ext)
            d["missing_clients"] = len([k for k in mine if k not in rem]) if sn.get("status") != "error" and not sn.get("stale") else None
            d["top_external"] = [dict(email=v.get("email") or k, bytes=int(v.get("up") or 0) + int(v.get("down") or 0), enable=bool(v.get("enable", True)))
                                 for k, v in sorted(ext, key=lambda kv: -(int(kv[1].get("up") or 0) + int(kv[1].get("down") or 0)))[:8]]
            if sn.get("status") == "error":
                issues.append(dict(level="crit", text=f"پنل «{pr['name']}» در دسترس نیست؛ داده‌ها کهنه‌اند."))
            if d["gap_bytes"] and d["panel_total_bytes"] and d["gap_bytes"] / d["panel_total_bytes"] > 0.05:
                issues.append(dict(level="warn", text=f"پنل «{pr['name']}»: {d['gap_bytes'] / GB:.2f} گیگ اختلاف بین ترافیک کل پنل و مجموع مصرف کلاینت‌های فعلی وجود دارد؛ ممکن است مربوط به کلاینت حذف‌شده، اختلاف/ریست شمارنده یا همگام‌سازی ناقص باشد."))
            if d["external_clients"]:
                issues.append(dict(level="info", text=f"پنل «{pr['name']}»: {d['external_clients']} کلاینت در 3x-ui هست که در AMPanel به ادمینی ثبت نشده (فقط ترافیکشان دیده می‌شود، اعتبار ادمین‌ها کم نمی‌شود)."))
            if d["missing_clients"]:
                issues.append(dict(level="warn", text=f"پنل «{pr['name']}»: {d['missing_clients']} کلاینت در دیتابیس AMPanel هست ولی در 3x-ui وجود ندارد."))
        else:
            issues.append(dict(level="info", text=f"پنل «{pr['name']}» هنوز همگام نشده است."))
        panels_out.append(d)
    since = int(since_row[0]) if since_row and str(since_row[0]).isdigit() else 0
    if not since:
        issues.append(dict(level="warn", text="ثبت ترافیک سطح پنل هنوز شروع نشده؛ نمودار فقط از دفتر مصرف ادمین‌ها می‌آید."))
    elif ptl[1] and now - int(ptl[1]) > 6 * 3600:
        issues.append(dict(level="info", text="بیش از ۶ ساعت است ترافیک جدیدی در دفتر پنل ثبت نشده (یا مصرفی نبوده یا پولینگ متوقف است)."))
    if neg_admins:
        issues.append(dict(level="info", text="ادمین‌های فعال با اعتبار صفر (اگر عمدی نیست بررسی کنید): " + "، ".join(neg_admins[:8])))
    level_rank = {"crit": 0, "warn": 1, "info": 2}
    issues.sort(key=lambda i: level_rank.get(i["level"], 3))
    score = max(0, 100 - 30 * sum(1 for i in issues if i["level"] == "crit") - 10 * sum(1 for i in issues if i["level"] == "warn"))
    return jsonify(ok=True, score=score, issues=issues, panels=panels_out, tracking_since=since or None,
                   admin_ledger=dict(events=int(ledger[0] or 0), last_ts=int(ledger[1] or 0) or None),
                   panel_ledger=dict(events=int(ptl[0] or 0), last_ts=int(ptl[1] or 0) or None), generated_at=now)


@app.route("/api/sales/payments", methods=["GET", "POST"])
@auth()
def sales_payments():
    """A transparent manual sales ledger. Amounts are recorded explicitly; no revenue is inferred from client creation."""
    u = session["u"]
    if request.method == "POST":
        if u["role"] != "owner":
            return jsonify(error="ثبت پرداخت فقط برای مالک مجاز است"), 403
        d = request.get_json(silent=True) or {}
        amount = d.get("amount_toman")
        try:
            amount = int(str(amount).replace(",", "").strip())
        except (TypeError, ValueError):
            return jsonify(error="مبلغ باید عدد صحیح و به تومان باشد"), 400
        if amount <= 0 or amount > 10_000_000_000:
            return jsonify(error="مبلغ باید بین ۱ تا ۱۰ میلیارد تومان باشد"), 400
        kind = str(d.get("kind") or "sale").strip().lower()
        if kind not in ("sale", "refund"):
            return jsonify(error="نوع تراکنش نامعتبر است"), 400
        email = str(d.get("client_email") or "").strip()[:160]
        method = str(d.get("method") or "manual").strip()[:30]
        note = str(d.get("note") or "").strip()[:300]
        try:
            ts = int(d.get("ts") or time.time())
            if ts > 10_000_000_000: ts //= 1000
            if ts < 946684800 or ts > int(time.time()) + 86400:
                raise ValueError()
        except (TypeError, ValueError):
            return jsonify(error="تاریخ تراکنش معتبر نیست"), 400
        admin_id = int(num(d.get("admin_id"), 0, 0, 2_000_000_000))
        panel_id = int(num(d.get("panel_id"), 0, 0, 2_000_000_000))
        with db() as c:
            if email and not c.execute("SELECT 1 FROM clients WHERE email=?", (email,)).fetchone():
                return jsonify(error="کاربری با این شناسه در دیتابیس پنل پیدا نشد"), 400
            if admin_id and not c.execute("SELECT 1 FROM admins WHERE id=?", (admin_id,)).fetchone():
                return jsonify(error="ادمین انتخاب‌شده پیدا نشد"), 400
            if panel_id and not c.execute("SELECT 1 FROM panels WHERE id=?", (panel_id,)).fetchone():
                return jsonify(error="پنل انتخاب‌شده پیدا نشد"), 400
            cur = c.execute("INSERT INTO sales_payments(ts,amount_toman,kind,client_email,admin_id,panel_id,method,note,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (ts, amount, kind, email, admin_id, panel_id, method, note, u.get("name", "owner"), int(time.time())))
            pid = cur.lastrowid
        audit("sales_payment_recorded", str(pid), True, f"kind={kind}; amount_toman={amount}; method={method}")
        return jsonify(ok=True, id=pid)
    from_ts = request.args.get("from", "").strip()
    to_ts = request.args.get("to", "").strip()
    admin_filter = request.args.get("admin_id", "").strip()
    panel_filter = request.args.get("panel_id", "").strip()
    where, args = ["voided=0"], []
    def date_epoch(value, end=False):
        if not value: return None
        try:
            dt = datetime.strptime(value, "%Y-%m-%d")
            if end: dt = dt.replace(hour=23, minute=59, second=59)
            return int(dt.timestamp())
        except ValueError: return None
    st, en = date_epoch(from_ts), date_epoch(to_ts, True)
    if st is not None: where.append("ts>=?"); args.append(st)
    if en is not None: where.append("ts<=?"); args.append(en)
    if admin_filter.isdigit() and int(admin_filter): where.append("admin_id=?"); args.append(int(admin_filter))
    if panel_filter.isdigit() and int(panel_filter): where.append("panel_id=?"); args.append(int(panel_filter))
    if u["role"] != "owner":
        where.append("admin_id=?"); args.append(u["id"])
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM sales_payments WHERE " + " AND ".join(where) + " ORDER BY ts DESC,id DESC LIMIT 2000", args).fetchall()]
        admins = {r["id"]:r["username"] for r in c.execute("SELECT id,username FROM admins")}
        panels = {r["id"]:r["name"] for r in c.execute("SELECT id,name FROM panels")}
    gross = sum(int(r["amount_toman"]) for r in rows if r["kind"] == "sale")
    refunds = sum(int(r["amount_toman"]) for r in rows if r["kind"] == "refund")
    for r in rows:
        r["admin_name"] = admins.get(r.get("admin_id"), "")
        r["panel_name"] = panels.get(r.get("panel_id"), "")
    return jsonify(rows=rows, summary={"count":len(rows),"sales_toman":gross,"refunds_toman":refunds,"net_toman":gross-refunds}, limit=2000)


@app.post("/api/sales/payments/<int:payment_id>/void")
@auth(owner=True)
def void_sales_payment(payment_id):
    with db() as c:
        row = c.execute("SELECT id,voided FROM sales_payments WHERE id=?", (payment_id,)).fetchone()
        if not row: return jsonify(error="تراکنش پیدا نشد"), 404
        if row["voided"]: return jsonify(error="این تراکنش قبلاً ابطال شده است"), 409
        c.execute("UPDATE sales_payments SET voided=1 WHERE id=?", (payment_id,))
    audit("sales_payment_voided", str(payment_id), True, "manual ledger entry voided")
    return jsonify(ok=True)


# ---------- Sales ledger (owner): GB × months × coefficient, with real profit ----------
# Every sale stores a SNAPSHOT of the cost per GB at the time it was recorded, so later
# changes of the cost setting never rewrite old profits. A cost of 0 is valid: profit = price.
SALES_COST_BASES = ("real", "sold")


def _sales_scope():
    """Whose sales ledger this request works on: 0 = owner, otherwise the signed-in admin's id.
    Always derived from the session, never from the request body."""
    if not has_request_context():
        return 0
    u = session.get("u") or {}
    return 0 if u.get("role") == "owner" else int(u.get("id") or -1)


def _sales_key(scope, name):
    return name if not scope else f"sales:{int(scope)}:{name}"


def _sales_cfg(scope=None):
    scope = _sales_scope() if scope is None else scope
    if not scope:
        cost = int(num(_setting_get("cost_per_gb_toman", "0"), 0, 0, 10_000_000_000))
        basis = _setting_get("sales_cost_basis", "real")
    else:
        # An admin's default cost is what they pay the owner per GB (wholesale price) until they set their own.
        raw = _setting_get(_sales_key(scope, "cost_per_gb"), "")
        cost = int(num(raw, 0, 0, 10_000_000_000)) if raw != "" else _bulk_price()
        basis = _setting_get(_sales_key(scope, "cost_basis"), "sold")
    return cost, (basis if basis in SALES_COST_BASES else "real")


def _sales_calc(volume_gb, coef, price, cost_per_gb, basis):
    """real: the panel quota is volume/coef, so that is the traffic you really pay for.
    sold: cost is charged on the sold volume as is."""
    billable = (volume_gb / coef) if basis == "real" else volume_gb
    cost = int(round(billable * cost_per_gb))
    return round(billable, 3), cost, int(price) - cost


SALES_PAY_METHODS = ("card", "cash", "crypto", "other")
SALES_PAY_STATES = ("paid", "unpaid", "partial")
_MONEY_MAX = 10_000_000_000


def _money(v, label="مبلغ"):
    """Whole Toman from user input -> (int, error)."""
    try:
        x = int(float(str(v).replace(",", "").replace("٬", "").strip()))
    except (TypeError, ValueError):
        return None, label + " باید عدد باشد"
    if x < 0 or x > _MONEY_MAX:
        return None, label + " نامعتبر است"
    return x, None


def _day_ts(raw):
    """'YYYY-MM-DD' -> epoch (now when it is today, noon otherwise). Empty -> now."""
    raw = str(raw or "").strip()
    now = int(time.time())
    if not raw:
        return now, None
    try:
        day = datetime.strptime(raw[:10], "%Y-%m-%d")
    except ValueError:
        return None, "تاریخ معتبر نیست"
    ts = now if day.date() == datetime.now().date() else int(day.replace(hour=12).timestamp())
    if ts > now + 86400 or ts < 946684800:
        return None, "تاریخ معتبر نیست"
    return ts, None


def _due_ts(raw):
    """Due date 'YYYY-MM-DD' -> end of that day (epoch). Empty -> 0 (no due date)."""
    raw = str(raw or "").strip()
    if not raw:
        return 0, None
    try:
        ts = int(datetime.strptime(raw[:10], "%Y-%m-%d").replace(hour=23, minute=59, second=59).timestamp())
    except ValueError:
        return None, "سررسید معتبر نیست"
    if ts < 946684800 or ts > int(time.time()) + 10 * 365 * 86400:
        return None, "سررسید معتبر نیست"
    return ts, None


def _pay_state(price, paid):
    if price <= 0 or paid >= price:
        return "paid"
    return "unpaid" if paid <= 0 else "partial"


def _sales_decorate(r, now):
    r["remaining"] = max(0, int(r["price_toman"]) - int(r["paid_toman"]))
    r["pay_status"] = _pay_state(int(r["price_toman"]), int(r["paid_toman"]))
    r["overdue"] = bool(r["remaining"] > 0 and r["due_date"] and r["due_date"] < now and not r["voided"])
    r["price_per_gb"] = round(r["price_toman"] / r["volume_gb"]) if r["volume_gb"] else None
    r["margin"] = round(r["profit_toman"] / r["price_toman"] * 100, 1) if r["price_toman"] > 0 else None
    return r


def _sales_due_days(scope=None):
    scope = _sales_scope() if scope is None else scope
    return int(num(_setting_get(_sales_key(scope, "sales_default_due_days") if not scope else _sales_key(scope, "default_due_days"), "0"), 0, 0, 365))


def _sales_sync_paid(c, oid, now=None):
    """paid_toman is a cache of the non-voided payment rows; payments are the source of truth."""
    c.execute("UPDATE sales_orders SET paid_toman=COALESCE((SELECT SUM(amount_toman) FROM sales_order_payments "
              "WHERE order_id=? AND voided=0),0),updated_at=? WHERE id=?", (oid, now or int(time.time()), oid))
    return int(c.execute("SELECT paid_toman FROM sales_orders WHERE id=?", (oid,)).fetchone()[0])


def _sales_add_payment(c, oid, amount, ts, method, note, by):
    cur = c.execute("INSERT INTO sales_order_payments(order_id,ts,amount_toman,method,note,created_by,created_at) VALUES(?,?,?,?,?,?,?)",
                    (oid, ts, amount, method, note, by, int(time.time())))
    return cur.lastrowid, _sales_sync_paid(c, oid)


def _sales_initial_paid(d, price):
    """How much of a NEW sale is already paid: pay_status paid (default) / unpaid (credit) / partial + paid_toman."""
    st = str(d.get("pay_status") or "").strip().lower()
    if st and st not in SALES_PAY_STATES:
        return None, "وضعیت پرداخت نامعتبر است"
    raw = d.get("paid_toman")
    has_raw = raw is not None and str(raw).strip() != ""
    if st == "paid" or (not st and not has_raw):
        return price, None
    if st == "unpaid":
        return 0, None
    if not has_raw:
        return None, "مبلغ پرداخت‌شده را وارد کنید"
    paid, err = _money(raw, "مبلغ پرداخت‌شده")
    if err:
        return None, err
    if paid > price:
        return None, "مبلغ پرداخت‌شده نمی‌تواند بیشتر از مبلغ فروش باشد"
    if st == "partial" and not 0 < paid < price:
        return None, "برای وضعیت «بخشی» مبلغ پرداخت‌شده باید بین صفر و مبلغ فروش باشد"
    return paid, None


def _sales_receivables(c, now, limit=None, scope=0):
    """Money customers still owe, grouped by customer (all time, active sales only)."""
    rows = c.execute("SELECT id,ts,customer,price_toman,paid_toman,due_date FROM sales_orders "
                     "WHERE voided=0 AND paid_toman<price_toman AND admin_id=? ORDER BY ts,id", (int(scope),)).fetchall()
    agg, total, over_total, over_count = {}, 0, 0, 0
    for r in rows:
        rem = int(r["price_toman"]) - int(r["paid_toman"])
        name = (r["customer"] or "").strip()
        b = agg.setdefault(name.lower(), dict(customer=name, orders=0, remaining=0, oldest_ts=int(r["ts"]),
                                              overdue_amount=0, overdue_orders=0, next_due=0))
        b["orders"] += 1; b["remaining"] += rem; total += rem
        b["oldest_ts"] = min(b["oldest_ts"], int(r["ts"]))
        due = int(r["due_date"] or 0)
        if due:
            b["next_due"] = due if not b["next_due"] else min(b["next_due"], due)
            if due < now:
                b["overdue_amount"] += rem; b["overdue_orders"] += 1; over_total += rem; over_count += 1
    custs = sorted(agg.values(), key=lambda x: -x["remaining"])
    for b in custs:
        b["oldest_days"] = max(0, (now - b["oldest_ts"]) // 86400)
    return dict(total=total, count=len(rows), customers_count=len(custs), overdue_total=over_total,
                overdue_count=over_count, customers=custs[:limit] if limit else custs)


def _sales_cfg_payload():
    cost, basis = _sales_cfg()
    return dict(cost_per_gb=cost, cost_basis=basis, default_due_days=_sales_due_days(), scope="owner" if not _sales_scope() else "admin")


def _sales_parse(d, existing=None):
    """Validate a sale payload. Returns (values, error)."""
    def pick(key, default=None):
        v = d.get(key)
        if v is None or v == "":
            return existing[key] if existing is not None and key in existing.keys() else default
        return v
    try:
        volume = float(str(pick("volume_gb", "")).replace(",", "").strip())
        months = float(str(pick("months", 1)).replace(",", "").strip())
        coef = float(str(pick("coef", 1)).replace(",", "").strip())
        price = int(float(str(pick("price_toman", "")).replace(",", "").strip()))
    except (TypeError, ValueError):
        return None, "حجم، مدت، ضریب و مبلغ باید عدد باشند"
    if not (math.isfinite(volume) and 0 < volume <= 1_000_000):
        return None, "حجم باید بیشتر از صفر باشد"
    if not (math.isfinite(months) and 0 < months <= 120):
        return None, "مدت باید بین ۰ تا ۱۲۰ ماه باشد"
    if not (math.isfinite(coef) and 0 < coef <= 1000):
        return None, "ضریب باید بیشتر از صفر باشد"
    if price < 0 or price > _MONEY_MAX:
        return None, "مبلغ فروش نامعتبر است"
    cfg_cost, cfg_basis = _sales_cfg()
    basis = existing["cost_basis"] if existing is not None else cfg_basis
    raw_cost = d.get("cost_per_gb")
    if raw_cost is None or raw_cost == "":
        cost_gb = int(existing["cost_per_gb"]) if existing is not None else cfg_cost
    else:
        try:
            cost_gb = int(float(str(raw_cost).replace(",", "").strip()))
        except (TypeError, ValueError):
            return None, "هزینهٔ هر گیگ باید عدد باشد"
    if cost_gb < 0 or cost_gb > _MONEY_MAX:
        return None, "هزینهٔ هر گیگ نامعتبر است"
    now = int(time.time())
    ts = int(existing["ts"]) if existing is not None else now
    raw_date = str(d.get("date") or "").strip()
    if raw_date:
        try:
            day = datetime.strptime(raw_date[:10], "%Y-%m-%d")
        except ValueError:
            return None, "تاریخ معتبر نیست"
        if day.date() == datetime.now().date():
            ts = now if existing is None else ts if datetime.fromtimestamp(ts).date() == day.date() else now
        else:
            ts = int(day.replace(hour=12).timestamp())
        if ts > now + 86400 or ts < 946684800:
            return None, "تاریخ معتبر نیست"
    due = int(existing["due_date"]) if existing is not None else 0
    if "due_date" in d:
        due, err = _due_ts(d.get("due_date"))
        if err:
            return None, err
    billable, cost, profit = _sales_calc(volume, coef, price, cost_gb, basis)
    return dict(ts=ts, customer=str(pick("customer", "")).strip()[:160], volume_gb=volume, months=months, coef=coef,
                price_toman=price, cost_per_gb=cost_gb, cost_basis=basis, billable_gb=billable, cost_toman=cost,
                profit_toman=profit, method=str(pick("method", "manual")).strip()[:30] or "manual",
                note=str(pick("note", "")).strip()[:300], due_date=due), None


@app.route("/api/sales/config", methods=["GET", "POST"])
@auth()
def sales_config():
    scope = _sales_scope()
    if request.method == "POST":
        d = request.get_json(silent=True) or {}
        upd = {}
        if "cost_per_gb" in d:
            cost, err = _money(d.get("cost_per_gb") if d.get("cost_per_gb") not in (None, "") else 0, "هزینهٔ هر گیگ")
            if err: return jsonify(error=err), 400
            upd["cost_per_gb_toman" if not scope else _sales_key(scope, "cost_per_gb")] = str(cost)
        if "cost_basis" in d:
            basis = str(d.get("cost_basis") or "real")
            if basis not in SALES_COST_BASES:
                return jsonify(error="مبنای محاسبهٔ هزینه نامعتبر است"), 400
            upd["sales_cost_basis" if not scope else _sales_key(scope, "cost_basis")] = basis
        if "default_due_days" in d:
            days = num(d.get("default_due_days") if d.get("default_due_days") not in (None, "") else 0, -1)
            if not 0 <= days <= 365:
                return jsonify(error="مهلت پیش‌فرض پرداخت باید بین ۰ تا ۳۶۵ روز باشد"), 400
            upd["sales_default_due_days" if not scope else _sales_key(scope, "default_due_days")] = str(int(days))
        if upd:
            _setting_set(upd)
            audit("sales_config_saved", "; ".join(f"{k}={v}" for k, v in upd.items()))
    return jsonify(ok=True, **_sales_cfg_payload())


def _sales_filters():
    where, args = ["admin_id=?"], [_sales_scope()]
    def edge(v, end=False):
        try:
            dt = datetime.strptime(v, "%Y-%m-%d")
            return int((dt.replace(hour=23, minute=59, second=59) if end else dt).timestamp())
        except (TypeError, ValueError):
            return None
    st, en = edge(request.args.get("from", "").strip()), edge(request.args.get("to", "").strip(), True)
    if st is not None: where.append("ts>=?"); args.append(st)
    if en is not None: where.append("ts<=?"); args.append(en)
    q = request.args.get("q", "").strip()[:80]
    if q:
        where.append("(customer LIKE ? OR note LIKE ?)"); args += [f"%{q}%", f"%{q}%"]
    state = request.args.get("state", "active")
    if state == "active": where.append("voided=0")
    elif state == "voided": where.append("voided=1")
    pay = request.args.get("pay", "all")
    if pay == "open": where.append("paid_toman<price_toman")
    elif pay == "paid": where.append("paid_toman>=price_toman")
    elif pay == "unpaid": where.append("paid_toman<=0 AND price_toman>0")
    elif pay == "partial": where.append("paid_toman>0 AND paid_toman<price_toman")
    elif pay == "overdue": where.append("paid_toman<price_toman AND due_date>0 AND due_date<?"); args.append(int(time.time()))
    return " AND ".join(where), args


@app.route("/api/sales/orders", methods=["GET", "POST"])
@auth()
def sales_orders():
    u = session["u"]
    scope = _sales_scope()
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        v, err = _sales_parse(body)
        if err: return jsonify(error=err), 400
        paid, err = _sales_initial_paid(body, v["price_toman"])
        if err: return jsonify(error=err), 400
        method = str(body.get("pay_method") or "other").strip().lower()
        if method not in SALES_PAY_METHODS: method = "other"
        now = int(time.time())
        if paid < v["price_toman"] and "due_date" not in body and _sales_due_days():
            v["due_date"] = v["ts"] + _sales_due_days() * 86400
        who = u.get("name", "owner")
        with db() as c:
            cur = c.execute("INSERT INTO sales_orders(ts,customer,volume_gb,months,coef,price_toman,cost_per_gb,cost_basis,billable_gb,"
                            "cost_toman,profit_toman,method,note,created_by,created_at,updated_at,paid_toman,due_date,admin_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?)",
                            (v["ts"], v["customer"], v["volume_gb"], v["months"], v["coef"], v["price_toman"], v["cost_per_gb"], v["cost_basis"],
                             v["billable_gb"], v["cost_toman"], v["profit_toman"], v["method"], v["note"], who, now, now, v["due_date"], scope))
            oid = cur.lastrowid
            if paid > 0:
                _sales_add_payment(c, oid, paid, v["ts"], method, "", who)
        audit("sales_order_recorded", str(oid), True, f"gb={v['volume_gb']}; months={v['months']}; coef={v['coef']}; price={v['price_toman']}; profit={v['profit_toman']}; paid={paid}")
        if not scope: _sales_notify_sale(oid)   # Telegram sales messages belong to the owner's ledger only
        return jsonify(ok=True, id=oid, paid_toman=paid, remaining=v["price_toman"] - paid, pay_status=_pay_state(v["price_toman"], paid),
                       **{k: v[k] for k in ("cost_toman", "profit_toman", "billable_gb")})
    where, args = _sales_filters()
    now = int(time.time())
    with db() as c:
        rows = [dict(r) for r in c.execute(f"SELECT * FROM sales_orders WHERE {where} ORDER BY ts DESC,id DESC LIMIT 5000", args).fetchall()]
        recv = _sales_receivables(c, now, limit=10, scope=scope)
    live = [r for r in rows if not r["voided"]]
    for r in rows:
        _sales_decorate(r, now)
    rev = sum(r["price_toman"] for r in live); cost = sum(r["cost_toman"] for r in live); n = len(live)
    vol = sum(r["volume_gb"] for r in live)
    collected = sum(min(r["paid_toman"], r["price_toman"]) for r in live)
    summary = dict(count=n, voided=len(rows) - n, revenue=rev, cost=cost, profit=rev - cost,
                   margin=round((rev - cost) / rev * 100, 1) if rev > 0 else None,
                   volume_gb=round(vol, 2), billable_gb=round(sum(r["billable_gb"] for r in live), 2),
                   avg_price=round(rev / n) if n else None, avg_profit=round((rev - cost) / n) if n else None,
                   price_per_gb=round(rev / vol) if vol > 0 else None,
                   best=max(live, key=lambda r: r["profit_toman"])["profit_toman"] if live else None,
                   collected=collected, outstanding=rev - collected,
                   open_count=sum(1 for r in live if r["remaining"] > 0), overdue_count=sum(1 for r in live if r["overdue"]))
    span_days = ((max(r["ts"] for r in live) - min(r["ts"] for r in live)) // 86400 + 1) if live else 0
    fmt = "%Y-%m" if span_days > 62 else "%Y-%m-%d"
    series = {}
    for r in live:
        k = time.strftime(fmt, time.localtime(r["ts"]))
        b = series.setdefault(k, dict(key=k, revenue=0, cost=0, profit=0, count=0))
        b["revenue"] += r["price_toman"]; b["cost"] += r["cost_toman"]; b["profit"] += r["profit_toman"]; b["count"] += 1
    def group(keyf):
        out = {}
        for r in live:
            k = keyf(r); b = out.setdefault(k, dict(key=k, count=0, revenue=0, profit=0, volume_gb=0.0))
            b["count"] += 1; b["revenue"] += r["price_toman"]; b["profit"] += r["profit_toman"]; b["volume_gb"] = round(b["volume_gb"] + r["volume_gb"], 2)
        return sorted(out.values(), key=lambda x: -x["profit"])
    cust = [x for x in group(lambda r: r["customer"] or "") if x["key"]][:8]
    return jsonify(ok=True, rows=rows, summary=summary, series=sorted(series.values(), key=lambda x: x["key"]), granularity="month" if fmt == "%Y-%m" else "day",
                   by_months=group(lambda r: round(r["months"], 2))[:8], by_coef=group(lambda r: round(r["coef"], 3))[:8], top_customers=cust,
                   receivables=recv, config=_sales_cfg_payload(), limit=5000)


@app.route("/api/sales/orders/<int:oid>", methods=["PUT"])
@auth()
def sales_order_edit(oid):
    with db() as c:
        row = c.execute("SELECT * FROM sales_orders WHERE id=? AND admin_id=?", (oid, _sales_scope())).fetchone()
        if not row: return jsonify(error="فروش پیدا نشد"), 404
        v, err = _sales_parse(request.get_json(silent=True) or {}, existing=row)
        if err: return jsonify(error=err), 400
        if v["price_toman"] < int(row["paid_toman"]):
            return jsonify(error="مبلغ فروش از مجموع پرداخت‌های ثبت‌شده کمتر است؛ ابتدا پرداخت اضافه را ابطال کنید"), 400
        c.execute("UPDATE sales_orders SET ts=?,customer=?,volume_gb=?,months=?,coef=?,price_toman=?,cost_per_gb=?,billable_gb=?,cost_toman=?,"
                  "profit_toman=?,method=?,note=?,due_date=?,updated_at=? WHERE id=? AND admin_id=?",
                  (v["ts"], v["customer"], v["volume_gb"], v["months"], v["coef"], v["price_toman"], v["cost_per_gb"], v["billable_gb"],
                   v["cost_toman"], v["profit_toman"], v["method"], v["note"], v["due_date"], int(time.time()), oid, _sales_scope()))
        paid = int(row["paid_toman"])
    audit("sales_order_edited", str(oid), True, f"price={v['price_toman']}; profit={v['profit_toman']}")
    return jsonify(ok=True, cost_toman=v["cost_toman"], profit_toman=v["profit_toman"], remaining=v["price_toman"] - paid,
                   pay_status=_pay_state(v["price_toman"], paid))


@app.post("/api/sales/orders/<int:oid>/void")
@auth()
def sales_order_void(oid):
    flag = 0 if (request.get_json(silent=True) or {}).get("voided") is False else 1
    scope = _sales_scope()
    with db() as c:
        if not c.execute("SELECT 1 FROM sales_orders WHERE id=? AND admin_id=?", (oid, scope)).fetchone():
            return jsonify(error="فروش پیدا نشد"), 404
        c.execute("UPDATE sales_orders SET voided=?,updated_at=? WHERE id=? AND admin_id=?", (flag, int(time.time()), oid, scope))
    audit("sales_order_voided" if flag else "sales_order_restored", str(oid))
    return jsonify(ok=True, voided=bool(flag))


# ---- payments of a sale (credit / partial settlement) ----
def _payment_args(d):
    amount, err = _money(d.get("amount_toman"), "مبلغ پرداخت")
    if err: return None, err
    if amount <= 0: return None, "مبلغ پرداخت باید بیشتر از صفر باشد"
    ts, err = _day_ts(d.get("date"))
    if err: return None, err
    method = str(d.get("method") or "other").strip().lower()
    if method not in SALES_PAY_METHODS: method = "other"
    return dict(amount=amount, ts=ts, method=method, note=str(d.get("note") or "").strip()[:300]), None


@app.route("/api/sales/orders/<int:oid>/payments", methods=["GET", "POST"])
@auth()
def sales_order_payments(oid):
    scope = _sales_scope()
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        o = c.execute("SELECT * FROM sales_orders WHERE id=? AND admin_id=?", (oid, scope)).fetchone()
        if not o: return jsonify(error="فروش پیدا نشد"), 404
        if request.method == "GET":
            rows = [dict(r) for r in c.execute("SELECT * FROM sales_order_payments WHERE order_id=? ORDER BY ts DESC,id DESC", (oid,)).fetchall()]
            return jsonify(ok=True, rows=rows, remaining=max(0, o["price_toman"] - o["paid_toman"]), price_toman=o["price_toman"], paid_toman=o["paid_toman"])
        if o["voided"]: return jsonify(error="این فروش ابطال شده است"), 400
        p, err = _payment_args(request.get_json(silent=True) or {})
        if err: return jsonify(error=err), 400
        remaining = int(o["price_toman"]) - int(o["paid_toman"])
        if remaining <= 0: return jsonify(error="این فروش کامل پرداخت شده است"), 400
        if p["amount"] > remaining:
            return jsonify(error=f"مبلغ بیشتر از باقی‌ماندهٔ بدهی است (باقی‌مانده: {remaining:,} تومان)"), 400
        pid, paid = _sales_add_payment(c, oid, p["amount"], p["ts"], p["method"], p["note"], session["u"].get("name", "owner"))
    audit("sales_order_payment", str(oid), True, f"amount={p['amount']}; method={p['method']}; remaining={int(o['price_toman']) - paid}")
    if not scope: _sales_notify_payment(oid, p["amount"], p["method"])
    return jsonify(ok=True, id=pid, paid_toman=paid, remaining=int(o["price_toman"]) - paid, pay_status=_pay_state(int(o["price_toman"]), paid))


@app.post("/api/sales/orders/<int:oid>/payments/<int:pid>/void")
@auth()
def sales_order_payment_void(oid, pid):
    flag = 0 if (request.get_json(silent=True) or {}).get("voided") is False else 1
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        o = c.execute("SELECT * FROM sales_orders WHERE id=? AND admin_id=?", (oid, _sales_scope())).fetchone()
        p = c.execute("SELECT * FROM sales_order_payments WHERE id=? AND order_id=?", (pid, oid)).fetchone()
        if not o or not p: return jsonify(error="پرداخت پیدا نشد"), 404
        if flag == 0 and p["voided"] and int(o["paid_toman"]) + int(p["amount_toman"]) > int(o["price_toman"]):
            return jsonify(error="بازگرداندن این پرداخت از مبلغ فروش بیشتر می‌شود"), 400
        c.execute("UPDATE sales_order_payments SET voided=? WHERE id=?", (flag, pid))
        paid = _sales_sync_paid(c, oid)
    audit("sales_order_payment_voided" if flag else "sales_order_payment_restored", f"{oid}/{pid}")
    return jsonify(ok=True, paid_toman=paid, remaining=max(0, int(o["price_toman"]) - paid), pay_status=_pay_state(int(o["price_toman"]), paid))


@app.get("/api/sales/receivables")
@auth()
def sales_receivables():
    now = int(time.time())
    with db() as c:
        data = _sales_receivables(c, now, scope=_sales_scope())
    return jsonify(ok=True, **data)


@app.post("/api/sales/receivables/settle")
@auth()
def sales_receivables_settle():
    """A credit customer pays a lump sum: it is applied to their open sales, oldest first."""
    d = request.get_json(silent=True) or {}
    customer = str(d.get("customer") or "").strip()
    if not customer: return jsonify(error="نام مشتری الزامی است"), 400
    p, err = _payment_args(d)
    if err: return jsonify(error=err), 400
    left, applied = p["amount"], []
    scope = _sales_scope()
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        rows = c.execute("SELECT id,price_toman,paid_toman FROM sales_orders WHERE voided=0 AND paid_toman<price_toman "
                         "AND admin_id=? AND lower(trim(customer))=lower(?) ORDER BY ts,id", (scope, customer)).fetchall()
        owed = sum(int(r["price_toman"]) - int(r["paid_toman"]) for r in rows)
        if not rows: return jsonify(error="این مشتری بدهی بازی ندارد"), 404
        if p["amount"] > owed:
            return jsonify(error=f"مبلغ بیشتر از کل بدهی مشتری است (بدهی: {owed:,} تومان)"), 400
        for r in rows:
            if left <= 0: break
            part = min(left, int(r["price_toman"]) - int(r["paid_toman"]))
            _sales_add_payment(c, r["id"], part, p["ts"], p["method"], p["note"], session["u"].get("name", "owner"))
            applied.append(dict(order_id=r["id"], amount=part)); left -= part
    audit("sales_receivable_settled", customer[:60], True, f"amount={p['amount']}; orders={len(applied)}")
    if not scope: _sales_notify_settle(customer, p["amount"], len(applied), p["method"], owed - p["amount"])
    return jsonify(ok=True, applied=applied, remaining=owed - p["amount"])


@app.get("/api/sales/orders.csv")
@auth()
def sales_orders_csv():
    where, args = _sales_filters()
    now = int(time.time())
    with db() as c:
        rows = c.execute(f"SELECT * FROM sales_orders WHERE {where} ORDER BY ts DESC,id DESC LIMIT 20000", args).fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "date", "customer", "volume_gb", "months", "coef", "billable_gb", "price_toman", "cost_per_gb", "cost_toman", "profit_toman", "voided", "note",
                "paid_toman", "remaining_toman", "pay_status", "due_date"])
    for r in rows:
        rem = max(0, int(r["price_toman"]) - int(r["paid_toman"]))
        cells = [r["id"], time.strftime("%Y-%m-%d %H:%M", time.localtime(r["ts"])), r["customer"], r["volume_gb"], r["months"], r["coef"],
                 r["billable_gb"], r["price_toman"], r["cost_per_gb"], r["cost_toman"], r["profit_toman"], r["voided"], r["note"],
                 r["paid_toman"], rem, _pay_state(int(r["price_toman"]), int(r["paid_toman"])),
                 time.strftime("%Y-%m-%d", time.localtime(r["due_date"])) if r["due_date"] else ""]
        # Neutralise spreadsheet formula injection in free-text cells.
        w.writerow([("'" + x) if isinstance(x, str) and x[:1] in "=+-@\t\r" else x for x in cells])
    resp = Response("\ufeff" + buf.getvalue(), mimetype="text/csv; charset=utf-8")
    resp.headers["Content-Disposition"] = "attachment; filename=sales-" + time.strftime("%Y%m%d") + ".csv"
    return resp


# ---- Telegram: per-sale / per-payment messages, daily-weekly report, overdue reminder ----
def _claim_setting(key, value):
    """Atomically move a setting to `value`; False when it already holds it (another worker won)."""
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
        if r and r["value"] == value:
            return False
        c.execute("INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
    return True


def _sales_tg_send(build):
    """Run build() -> text in a background thread and deliver it; never raises into the request."""
    if not (_setting_get("telegram_token") and _setting_get("telegram_chat_id")):
        return
    def run():
        try:
            text = build()
            if text: _telegram_send_text(text)
        except Exception:
            log.exception("Sales Telegram message failed")
    threading.Thread(target=run, daemon=True, name="sales-telegram").start()


def _sales_day_totals(c, start, end):
    r = c.execute("SELECT COUNT(*) n, COALESCE(SUM(price_toman),0) rev, COALESCE(SUM(cost_toman),0) cost, COALESCE(SUM(volume_gb),0) vol "
                  "FROM sales_orders WHERE voided=0 AND admin_id=0 AND ts>=? AND ts<=?", (start, end)).fetchone()
    return dict(count=int(r["n"]), revenue=int(r["rev"]), cost=int(r["cost"]), profit=int(r["rev"]) - int(r["cost"]), volume_gb=float(r["vol"]))


def _fmt_day(ts):
    return time.strftime("%Y-%m-%d", time.localtime(ts)) if ts else ""


def _sales_notify_sale(oid):
    if _setting_get("sales_tg_events", "0") != "1": return
    def build():
        now = int(time.time()); mid = int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        with db() as c:
            o = c.execute("SELECT * FROM sales_orders WHERE id=?", (oid,)).fetchone()
            if not o: return None
            day = _sales_day_totals(c, mid, now)
        rem = max(0, int(o["price_toman"]) - int(o["paid_toman"]))
        return tgfmt.sale_text(order_id=oid, customer=o["customer"], volume_gb=o["volume_gb"], months=o["months"], coef=o["coef"],
                               price=o["price_toman"], profit=o["profit_toman"], pay_state=_pay_state(int(o["price_toman"]), int(o["paid_toman"])),
                               remaining=rem, due=_fmt_day(o["due_date"]), today_count=day["count"], today_revenue=day["revenue"])
    _sales_tg_send(build)


def _sales_notify_payment(oid, amount, method):
    if _setting_get("sales_tg_pay_events", "0") != "1": return
    def build():
        with db() as c:
            o = c.execute("SELECT * FROM sales_orders WHERE id=?", (oid,)).fetchone()
            if not o: return None
            recv = _sales_receivables(c, int(time.time()))
        return tgfmt.payment_text(order_id=oid, customer=o["customer"], amount=amount, method=method,
                                  remaining=max(0, int(o["price_toman"]) - int(o["paid_toman"])), total_owed=recv["total"])
    _sales_tg_send(build)


def _sales_notify_settle(customer, amount, orders, method, remaining):
    if _setting_get("sales_tg_pay_events", "0") != "1": return
    _sales_tg_send(lambda: tgfmt.payment_text(order_id=None, customer=customer, amount=amount, method=method, remaining=remaining,
                                              orders=orders))


def _sales_report_message(kind):
    now_dt = datetime.now()
    now = int(now_dt.timestamp())
    start_dt = now_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    if kind == "weekly":
        start_dt -= timedelta(days=6)
    start = int(start_dt.timestamp())
    with db() as c:
        t = _sales_day_totals(c, start, now)
        collected = int(c.execute("SELECT COALESCE(SUM(p.amount_toman),0) FROM sales_order_payments p JOIN sales_orders o ON o.id=p.order_id "
                                  "WHERE p.voided=0 AND o.voided=0 AND o.admin_id=0 AND p.ts>=? AND p.ts<=?", (start, now)).fetchone()[0])
        top = c.execute("SELECT customer, SUM(price_toman) rev FROM sales_orders WHERE voided=0 AND admin_id=0 AND ts>=? AND ts<=? AND trim(customer)<>'' "
                        "GROUP BY lower(trim(customer)) ORDER BY rev DESC LIMIT 1", (start, now)).fetchone()
        recv = _sales_receivables(c, now, limit=3)
    return tgfmt.sales_report_text(weekly=(kind == "weekly"), start=_fmt_day(start), end=_fmt_day(now), count=t["count"], revenue=t["revenue"],
                                   cost=t["cost"], profit=t["profit"], volume_gb=t["volume_gb"], collected=collected,
                                   top_customer=(top["customer"], int(top["rev"])) if top else None,
                                   receivable_total=recv["total"], receivable_customers=recv["customers_count"],
                                   overdue_total=recv["overdue_total"], overdue_count=recv["overdue_count"],
                                   debtors=[(x["customer"], x["remaining"], x["overdue_amount"] > 0) for x in recv["customers"]], when=_tg_now())


def _sales_overdue_message():
    now = int(time.time())
    with db() as c:
        rows = c.execute("SELECT customer,price_toman,paid_toman,due_date FROM sales_orders WHERE voided=0 AND paid_toman<price_toman "
                         "AND admin_id=0 AND due_date>0 AND due_date<? ORDER BY due_date", (now,)).fetchall()
    if not rows: return None
    items = [(r["customer"], int(r["price_toman"]) - int(r["paid_toman"]), max(1, (now - int(r["due_date"])) // 86400)) for r in rows]
    return tgfmt.overdue_text(count=len(items), total=sum(i[1] for i in items), items=items[:8], when=_tg_now())


def _sales_tg_tick():
    mode = _setting_get("sales_tg_report", "off")
    overdue = _setting_get("sales_tg_overdue", "0") == "1"
    if mode not in ("daily", "weekly") and not overdue:
        return
    now = datetime.now()
    status = None
    if mode in ("daily", "weekly") and now.hour >= int(num(_setting_get("sales_tg_hour", "22"), 22, 0, 23)):
        if mode == "weekly":
            iso = now.isocalendar()
            due = now.weekday() == int(num(_setting_get("sales_tg_weekday", "4"), 4, 0, 6))
            key = f"{iso[0]}-W{iso[1]:02d}"
        else:
            due, key = True, now.strftime("%Y%m%d")
        if due and _claim_setting("sales_tg_report_last", key):
            status = "ok" if _telegram_send_text(_sales_report_message(mode)) else "failed"
    if overdue and now.hour >= int(num(_setting_get("sales_tg_overdue_hour", "10"), 10, 0, 23)):
        if _claim_setting("sales_tg_overdue_last", now.strftime("%Y%m%d")):
            msg = _sales_overdue_message()
            if msg:
                status = "ok" if _telegram_send_text(msg) else "failed"
    if status:
        _setting_set({"sales_tg_last_status": f"{status}|{int(time.time())}"})


def _sales_tg_state():
    last = _setting_get("sales_tg_last_status", "")
    st, _, ts = last.partition("|")
    return dict(events=_setting_get("sales_tg_events", "0") == "1", pay_events=_setting_get("sales_tg_pay_events", "0") == "1",
                report=_setting_get("sales_tg_report", "off") if _setting_get("sales_tg_report", "off") in ("off", "daily", "weekly") else "off",
                hour=int(num(_setting_get("sales_tg_hour", "22"), 22, 0, 23)), weekday=int(num(_setting_get("sales_tg_weekday", "4"), 4, 0, 6)),
                overdue=_setting_get("sales_tg_overdue", "0") == "1", overdue_hour=int(num(_setting_get("sales_tg_overdue_hour", "10"), 10, 0, 23)),
                configured=bool(_setting_get("telegram_token") and _setting_get("telegram_chat_id")),
                last_status=st or None, last_ts=int(num(ts, 0)) or None)


@app.route("/api/sales/telegram", methods=["GET", "POST"])
@auth(owner=True)
def sales_telegram_cfg():
    if request.method == "POST":
        d = request.get_json(silent=True) or {}
        upd = {}
        for key, name in (("events", "sales_tg_events"), ("pay_events", "sales_tg_pay_events"), ("overdue", "sales_tg_overdue")):
            if key in d: upd[name] = "1" if d.get(key) else "0"
        if "report" in d:
            if d["report"] not in ("off", "daily", "weekly"):
                return jsonify(error="نوع گزارش نامعتبر است"), 400
            upd["sales_tg_report"] = d["report"]
        for key, name, hi in (("hour", "sales_tg_hour", 23), ("overdue_hour", "sales_tg_overdue_hour", 23), ("weekday", "sales_tg_weekday", 6)):
            if key in d:
                v = num(d.get(key), -1)
                if not 0 <= v <= hi or v != int(v):
                    return jsonify(error="ساعت یا روز هفته نامعتبر است"), 400
                upd[name] = str(int(v))
        if upd:
            _setting_set(upd)
            audit("sales_telegram_saved", ", ".join(sorted(upd)))
    return jsonify(ok=True, **_sales_tg_state())


@app.post("/api/sales/telegram/test")
@auth(owner=True)
def sales_telegram_test():
    kind = str((request.get_json(silent=True) or {}).get("kind") or "daily")
    if kind not in ("daily", "weekly", "overdue"):
        return jsonify(error="نوع پیام نامعتبر است"), 400
    try:
        token, chat = _tg_creds()
        if not token or not chat:
            return jsonify(error="ربات تلگرام تنظیم نشده؛ در «بکاپ تلگرام» توکن و Chat ID را ذخیره کنید"), 400
        text = _sales_overdue_message() if kind == "overdue" else _sales_report_message(kind)
        if not text:
            return jsonify(error="فعلاً هیچ فروش سررسیدگذشته‌ای وجود ندارد"), 400
        ok = _telegram_send_text(text)
    except XErr as e:
        return jsonify(error=str(e)), 502
    if not ok:
        return jsonify(error="ارسال به تلگرام ناموفق بود؛ توکن و Chat ID را بررسی کنید"), 502
    return jsonify(ok=True)


# ---------------------------------------------------------------------------
# Telegram helpers (shared by bulk-traffic receipts, review notifications and backups)
# TELEGRAM_API_BASE : optional reverse-proxy / relay base (default https://api.telegram.org)
# TELEGRAM_PROXY    : optional http(s)/socks5 proxy URL used only for Telegram requests
# ---------------------------------------------------------------------------
_TG_API_BASE = (os.getenv("TELEGRAM_API_BASE", "").strip().rstrip("/")) or "https://api.telegram.org"
_TG_PROXY = os.getenv("TELEGRAM_PROXY", "").strip()


def _tg_url(token, method):
    return f"{_TG_API_BASE}/bot{token}/{method}"


def _tg_proxies():
    return {"http": _TG_PROXY, "https": _TG_PROXY} if _TG_PROXY else None


def _tg_classify(e):
    """Human-readable Telegram network error. Never includes the exception text (it embeds the bot token in the URL)."""
    t = str(e).lower()
    hint = " اگر سرور در ایران است یا تلگرام فیلتر است، TELEGRAM_PROXY یا TELEGRAM_API_BASE را در .env تنظیم کنید."
    if isinstance(e, requests.exceptions.SSLError):
        return "خطای TLS/SSL در اتصال به Telegram." + hint
    if isinstance(e, (requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout)):
        return "Timeout: پاسخی از Telegram دریافت نشد." + hint
    if isinstance(e, requests.exceptions.ProxyError):
        return "اتصال به پروکسی Telegram ناموفق بود؛ مقدار TELEGRAM_PROXY را بررسی کنید."
    if any(k in t for k in ("name or service", "getaddrinfo", "nodename", "failed to resolve", "name resolution")):
        return "خطای DNS: آدرس Telegram پیدا نشد." + hint
    if "refused" in t:
        return "اتصال به Telegram رد شد (Connection refused)." + hint
    return "اتصال به Telegram برقرار نشد." + hint


def _tg_call(token, method, timeout=(10, 30), **kw):
    """POST to the Telegram Bot API. Returns (http_status, json_dict); raises XErr only on network failure."""
    try:
        res = requests.post(_tg_url(token, method), timeout=timeout, proxies=_tg_proxies(), **kw)
    except requests.RequestException as e:
        raise XErr("ارتباط با Telegram ناموفق بود: " + _tg_classify(e))
    try:
        j = res.json()
    except ValueError:
        j = {}
    return res.status_code, (j if isinstance(j, dict) else {})


def _tg_creds():
    try:
        raw = _setting_get("telegram_token")
        token = dec(raw) if raw else ""
    except XErr:
        raise XErr("توکن ذخیره‌شده با SECRET_KEY فعلی باز نمی‌شود؛ توکن ربات را در «بکاپ تلگرام» دوباره ذخیره کنید")
    return token, _setting_get("telegram_chat_id", "").strip()



def _tg_host():
    try:
        return urlparse(PUBLIC_URL or "").netloc or ""
    except Exception:
        return ""


def _tg_now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _telegram_send_text(text, html=True):
    """ارسال پیام؛ پیش‌فرض HTML. اگر تلگرام قالب را نپذیرد، یک بار با متن ساده دوباره تلاش می‌شود."""
    token, chat = _tg_creds()
    if not token or not chat:
        return False
    data = {"chat_id": chat, "text": str(text)[:3900], "disable_web_page_preview": "true"}
    if html:
        data["parse_mode"] = "HTML"
    status, payload = _tg_call(token, "sendMessage", timeout=(8, 20), data=data)
    if html and status == 400 and "parse" in str(payload.get("description") or "").lower():
        data.pop("parse_mode", None)
        data["text"] = tgfmt.strip_html(text)[:3900]
        status, payload = _tg_call(token, "sendMessage", timeout=(8, 20), data=data)
    return status == 200 and bool(payload.get("ok"))


def _tg_report_message():
    """گزارش دوره‌ای: منابع سرور + وضعیت پنل‌ها + ترافیک."""
    cpu = mem = disk = uptime = None
    load = ""
    if psutil:
        try: cpu = psutil.cpu_percent(interval=None)
        except Exception: pass
        try: mem = psutil.virtual_memory().percent
        except Exception: pass
        try: disk = psutil.disk_usage("/").percent
        except Exception: pass
        try: uptime = time.time() - psutil.boot_time()
        except Exception: pass
    try:
        load = " / ".join(f"{x:.2f}" for x in os.getloadavg())
    except (AttributeError, OSError):
        pass
    ok = total = clients = online = traffic_total = None
    try:
        ids = _all_panel_ids()
        total, ok, clients, online, traffic_total = len(ids), 0, 0, 0, 0
        for pid in ids:
            sn = SYNC.get(pid)
            if sn and sn.get("status") != "error":
                ok += 1
                clients += len(sn.get("clients") or {})
                online += len(sn.get("online") or [])
                _live = sum(int(a) + int(b) for a, b in (sn.get("inbound_totals") or {}).values())
                traffic_total += _panel_local_total(pid, _live or None) or 0
    except Exception:
        log.exception("telegram report: panel stats failed")
    today = None
    try:
        start = int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        with db() as c:
            r = c.execute("SELECT COALESCE(SUM(up_bytes+down_bytes),0) FROM panel_traffic_ledger WHERE ts>=?", (start,)).fetchone()
            today = int(r[0] or 0)
    except Exception:
        pass
    return tgfmt.report_text(when=_tg_now(), host=_tg_host(), cpu=cpu, mem=mem, disk=disk, uptime=uptime, load=load,
                             panels_ok=ok, panels_total=total, clients=clients, online=online,
                             traffic_today=today, traffic_total=traffic_total or None)


def _cron_field_match(field, value, minimum, maximum):
    if field == "*": return True
    for part in field.split(","):
        if "/" in part:
            base, step = part.split("/", 1)
            if not step.isdigit() or int(step) < 1: return False
            step = int(step)
        else:
            base, step = part, 1
        if base == "*": lo, hi = minimum, maximum
        elif "-" in base:
            a, b = base.split("-", 1)
            if not a.isdigit() or not b.isdigit(): return False
            lo, hi = int(a), int(b)
        elif base.isdigit(): lo = hi = int(base)
        else: return False
        if lo < minimum or hi > maximum or lo > hi: return False
        if lo <= value <= hi and (value - lo) % step == 0: return True
    return False


def _valid_telegram_schedule(schedule):
    raw=(schedule or "").strip()
    if re.fullmatch(r"@every\s+\d+\s*[smhd]",raw,re.I):
        return True
    fields=raw.split()
    if len(fields)!=5: return False
    bounds=[(0,59),(0,23),(1,31),(1,12),(0,7)]
    for field,(minimum,maximum) in zip(fields,bounds):
        for part in field.split(","):
            if not part: return False
            base,step=(part.split("/",1)+[None])[:2] if "/" in part else (part,None)
            if step is not None and (not step.isdigit() or int(step)<1): return False
            if base=="*": continue
            if "-" in base:
                vals=base.split("-",1)
                if len(vals)!=2 or not all(x.isdigit() for x in vals): return False
                lo,hi=map(int,vals)
            elif base.isdigit(): lo=hi=int(base)
            else: return False
            if lo<minimum or hi>maximum or lo>hi: return False
    return True


def _telegram_schedule_due(schedule, now=None):
    now = now or datetime.now()
    raw = (schedule or "@every 1h").strip()
    m = re.fullmatch(r"@every\s+(\d+)\s*([smhd])", raw, re.I)
    if m:
        n = int(m.group(1)); unit = m.group(2).lower()
        seconds = n * {"s":1,"m":60,"h":3600,"d":86400}[unit]
        return max(60, seconds)
    fields = raw.split()
    if len(fields) != 5: return None
    minute, hour, day, month, weekday = fields
    # Cron weekday: 0 or 7 is Sunday; Python Monday is 0.
    cron_wday = (now.weekday() + 1) % 7
    return ( _cron_field_match(minute, now.minute, 0, 59)
        and _cron_field_match(hour, now.hour, 0, 23)
        and _cron_field_match(day, now.day, 1, 31)
        and _cron_field_match(month, now.month, 1, 12)
        and (_cron_field_match(weekday, cron_wday, 0, 7)
             or (cron_wday == 0 and _cron_field_match(weekday, 7, 0, 7))) )


def _telegram_notify_event(event, message):
    try:
        events = json.loads(_setting_get("telegram_events", "{}") or "{}")
        if not events.get(event) or not _setting_get("telegram_token") or not _setting_get("telegram_chat_id"):
            return
        def send():
            try: _telegram_send_text(tgfmt.event_text(event, str(message)[:1500], _tg_now()))
            except Exception: log.exception("Telegram event notification failed")
        threading.Thread(target=send, daemon=True, name="telegram-event").start()
    except Exception:
        log.exception("Telegram event dispatch failed")


def _tg_describe(status, j):
    desc = str(j.get("description") or "")
    low = desc.lower()
    if status == 401 or "unauthorized" in low:
        return "توکن ربات نامعتبر است"
    if "chat not found" in low:
        return "چت پیدا نشد: Chat ID را بررسی کنید و ربات را در تلگرام Start کنید (یا در گروه/کانال اضافه و ادمین کنید)"
    if "bot was blocked" in low or "forbidden" in low:
        return "ربات اجازه ارسال به این چت را ندارد: " + desc[:120]
    if status == 429:
        return "محدودیت نرخ Telegram؛ کمی بعد دوباره تلاش کنید"
    return (desc or f"HTTP {status}")[:220]


BULK_RECEIPTS_DIR = os.path.join(HERE, "private_receipts")
# StableVPN receipts live beside the configured SQLite database, matching stablevpn.py.
STABLEVPN_RECEIPTS_DIR = os.path.join(os.path.dirname(os.path.abspath(DB)), "svpn_receipts")
os.makedirs(BULK_RECEIPTS_DIR, mode=0o700, exist_ok=True)
os.makedirs(STABLEVPN_RECEIPTS_DIR, mode=0o700, exist_ok=True)
_BULK_MAX_RECEIPT = 8 * 1024 * 1024
_BULK_ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
_BULK_MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".pdf": "application/pdf"}
_BULK_RESEND_TS = {}


def _bulk_price():
    return int(num(_setting_get("bulk_traffic_price_gb", "0"), 0, 0, 10_000_000_000))


def _bulk_approver_ids():
    # Fail closed: Telegram approval is disabled until at least one numeric user ID is configured.
    values = {x.strip() for x in os.getenv("BULK_TRAFFIC_APPROVER_IDS", "").split(",") if x.strip()}
    return {x for x in values if x.isdigit()}


def _bulk_webhook_enabled():
    # The backup/approval bot is separate from the sales bot. Its webhook is enabled
    # automatically when a public HTTPS URL and an explicit approver allowlist exist.
    # Set BULK_TRAFFIC_WEBHOOK=0 to disable; set it to 1 to opt in explicitly.
    return (os.getenv("BULK_TRAFFIC_WEBHOOK", "1") != "0"
            and urlparse(PUBLIC_URL).scheme == "https" and bool(urlparse(PUBLIC_URL).hostname)
            and bool(_bulk_approver_ids()))


def _bulk_ensure_webhook(token):
    """Register the callback webhook once per (token, url, secret). True when Telegram will deliver button presses."""
    try:
        secret = _setting_get("bulk_traffic_webhook_secret")
        if not secret:
            secret = secrets.token_urlsafe(32)
            _setting_set({"bulk_traffic_webhook_secret": secret})
        url = PUBLIC_URL + "/api/telegram/bulk-traffic/webhook"
        sig = hashlib.sha256(f"{token}|{url}|{secret}".encode()).hexdigest()
        if _setting_get("bulk_traffic_webhook_sig") == sig:
            return True
        st, j = _tg_call(token, "setWebhook", timeout=(10, 15),
                         json={"url": url, "secret_token": secret, "allowed_updates": ["callback_query"]})
        if st == 200 and j.get("ok"):
            _setting_set({"bulk_traffic_webhook_sig": sig})
            return True
        log.warning("Bulk traffic setWebhook rejected: %s", str(j.get("description") or st)[:160])
    except XErr as e:
        log.warning("Bulk traffic setWebhook failed: %s", str(e)[:160])
    return False


def _bulk_mark_tg(order_id, message_id, error):
    with db() as c:
        c.execute("UPDATE bulk_traffic_orders SET telegram_message_id=?, telegram_error=? WHERE id=?",
                  (int(message_id or 0), str(error or "")[:300], order_id))


def _bulk_telegram_send(order_id):
    """Send the receipt + order summary to the owner chat. Returns Telegram message_id; raises XErr on failure."""
    token, chat = _tg_creds()
    if not token or not chat:
        raise XErr("برای ارسال گزارش خرید عمده، توکن ربات و Chat ID را در بخش «بکاپ تلگرام» تنظیم کنید")
    with db() as c:
        row = c.execute("SELECT o.*,a.username FROM bulk_traffic_orders o JOIN admins a ON a.id=o.admin_id WHERE o.id=?", (order_id,)).fetchone()
    if not row:
        raise XErr("درخواست خرید پیدا نشد")
    path = row["receipt_path"]
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        raise XErr("فایل رسید روی سرور پیدا نشد")
    use_buttons = _bulk_webhook_enabled() and _bulk_ensure_webhook(token)
    caption = tgfmt.bulk_caption(order_id=row["id"], admin=row["username"], admin_id=row["admin_id"],
                                 volume_gb=float(row["volume_gb"]), unit_price=int(row["unit_price_toman"]),
                                 total=int(row["total_toman"]), note=row["note"] or "",
                                 panel_url="" if use_buttons else (PUBLIC_URL or ""))
    data = {"chat_id": chat, "caption": caption[:1000], "parse_mode": "HTML"}
    if use_buttons:
        data["reply_markup"] = json.dumps({"inline_keyboard": [[
            {"text": "✅ تأیید خرید", "callback_data": f"bulk:approve:{row['id']}:{row['callback_token']}"},
            {"text": "❌ رد خرید", "callback_data": f"bulk:reject:{row['id']}:{row['callback_token']}"}]]}, ensure_ascii=False)
    ext = os.path.splitext(path)[1].lower()
    mime = _BULK_MIME.get(ext, "application/octet-stream")
    fname = f"receipt-{row['id']}{ext}"
    # Photos are compressed by Telegram and rejected for extreme aspect ratios; PDF/WEBP must be documents.
    attempts = [("sendDocument", "document")] if ext in (".pdf", ".webp") else [("sendPhoto", "photo"), ("sendDocument", "document")]
    last = ""
    for method, field in attempts:
        st, j = _tg_call(token, method, timeout=(10, 60), data=data, files={field: (fname, raw, mime)})
        if st == 200 and j.get("ok"):
            return int((j.get("result") or {}).get("message_id") or 0)
        last = _tg_describe(st, j)
        raw_desc = str(j.get("description") or "").upper()
        if not (st == 400 and any(k in raw_desc for k in ("PHOTO", "IMAGE", "DIMENSION", "FILE"))):
            break
    raise XErr("Telegram API: " + last)


def _bulk_notify_review(row, status, reason="", by=""):
    """Best effort: remove the inline buttons and post the outcome under the original message."""
    try:
        token, chat = _tg_creds()
        if not token or not chat:
            return
        mid = int(row.get("telegram_message_id") or 0)
        if mid:
            try:
                _tg_call(token, "editMessageReplyMarkup", timeout=(8, 12),
                         json={"chat_id": chat, "message_id": mid, "reply_markup": {"inline_keyboard": []}})
            except XErr:
                pass
        text = tgfmt.review_text(order_id=row["id"], approved=(status == "approved"), reason=reason, by=by)
        data = {"chat_id": chat, "text": text, "parse_mode": "HTML"}
        if mid:
            data["reply_to_message_id"] = mid
            data["allow_sending_without_reply"] = "true"
        _tg_call(token, "sendMessage", timeout=(8, 12), data=data)
    except Exception:
        log.warning("Bulk traffic review notification failed", exc_info=False)


def _bulk_apply_review(order_id, action, reviewer, reason=""):
    """Atomic approve/reject shared by the panel UI and the Telegram callback. Returns (http_status, status_or_message, row_dict)."""
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM bulk_traffic_orders WHERE id=?", (order_id,)).fetchone()
        if not row:
            c.rollback()
            return 404, "درخواست پیدا نشد", None
        if row["status"] != "pending":
            c.rollback()
            return 409, "این درخواست قبلاً بررسی شده", dict(row)
        if action == "approve":
            a = c.execute("SELECT volume FROM admins WHERE id=?", (row["admin_id"],)).fetchone()
            if not a:
                c.rollback()
                return 409, "ادمین دیگر وجود ندارد", dict(row)
            current = float(a["volume"] or 0)
            # Purchased traffic is added to the remaining prepaid credit balance.
            new_quota = max(0.0, current) + float(row["volume_gb"])
            c.execute("UPDATE admins SET volume=? WHERE id=?", (new_quota, row["admin_id"]))
            now = int(time.time())
            c.execute("INSERT INTO sales_payments(ts,amount_toman,kind,client_email,admin_id,panel_id,method,note,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (now, int(row["total_toman"]), "sale", "", int(row["admin_id"]), 0, "bulk_traffic",
                       f"Bulk traffic purchase #{order_id}: {row['volume_gb']:g} GB", reviewer, now))
            status = "approved"
        else:
            status = "rejected"
        c.execute("UPDATE bulk_traffic_orders SET status=?,reviewed_at=?,reviewed_by=?,reject_reason=? WHERE id=?",
                  (status, int(time.time()), reviewer, reason if status == "rejected" else "", order_id))
    if status == "approved":
        _reconcile_admin_credit_clients(int(row["admin_id"]))
    return 200, status, dict(row)


@app.get("/api/bulk-traffic")
@auth()
def bulk_traffic_list():
    u=session["u"]
    with db() as c:
        price=_bulk_price()
        if u["role"]=="owner":
            rows=c.execute("SELECT o.*,a.username AS admin_name FROM bulk_traffic_orders o JOIN admins a ON a.id=o.admin_id ORDER BY o.created_at DESC LIMIT 300").fetchall()
            pending=c.execute("SELECT COUNT(*) FROM bulk_traffic_orders WHERE status='pending'").fetchone()[0]
        else:
            rows=c.execute("SELECT o.*,a.username AS admin_name FROM bulk_traffic_orders o JOIN admins a ON a.id=o.admin_id WHERE o.admin_id=? ORDER BY o.created_at DESC LIMIT 100",(u["id"],)).fetchall()
            pending=0
    out=[]
    for r in rows:
        x=dict(r); x.pop("callback_token",None); x.pop("receipt_path",None); out.append(x)
    return jsonify(price_per_gb=price,rows=out,pending=pending)

@app.post("/api/bulk-traffic/price")
@auth(owner=True)
def bulk_traffic_price_save():
    d=request.get_json(silent=True) or {}
    try: price=int(str(d.get("price_per_gb", "")).replace(",", "").strip())
    except (ValueError,TypeError): return jsonify(error="قیمت هر گیگ باید عدد صحیح باشد"),400
    if price<1 or price>10_000_000_000: return jsonify(error="قیمت باید بین ۱ تا ۱۰ میلیارد تومان باشد"),400
    _setting_set({"bulk_traffic_price_gb":price})
    audit("bulk_traffic_price",str(price),True,"Toman per GB")
    return jsonify(ok=True,price_per_gb=price)

@app.post("/api/bulk-traffic")
@auth()
def bulk_traffic_create():
    u=session["u"]
    if u["role"]!="admin": return jsonify(error="این درخواست فقط از حساب ادمین فروش ثبت می‌شود"),403
    price=_bulk_price()
    if price<=0: return jsonify(error="قیمت عمده هر گیگ هنوز توسط مالک تنظیم نشده است"),400
    try: volume=float(request.form.get("volume_gb", ""))
    except (TypeError,ValueError): return jsonify(error="حجم باید عددی باشد"),400
    if not math.isfinite(volume) or volume<1 or volume>100000 or round(volume,3)!=volume:
        return jsonify(error="حجم باید بین ۱ تا ۱۰۰٬۰۰۰ گیگ و حداکثر با دقت ۰٫۰۰۱ باشد"),400
    receipt=request.files.get("receipt")
    if not receipt or not receipt.filename: return jsonify(error="تصویر یا PDF رسید پرداخت الزامی است"),400
    original=re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(str(receipt.filename or "receipt")))[:180] or "receipt"
    ext=os.path.splitext(original)[1].lower()
    if ext not in _BULK_ALLOWED_EXT: return jsonify(error="فرمت رسید باید JPG، PNG، WEBP یا PDF باشد"),400
    raw=receipt.read(_BULK_MAX_RECEIPT+1)
    if not raw or len(raw)>_BULK_MAX_RECEIPT: return jsonify(error="حجم فایل رسید باید کمتر از ۸ مگابایت باشد"),400
    # Validate file signature rather than trusting the extension alone.
    valid=(ext==".pdf" and raw.startswith(b"%PDF-")) or (ext in (".jpg",".jpeg") and raw.startswith(b"\xff\xd8\xff")) or (ext==".png" and raw.startswith(b"\x89PNG\r\n\x1a\n")) or (ext==".webp" and raw[:4]==b"RIFF" and raw[8:12]==b"WEBP")
    if not valid: return jsonify(error="محتوای فایل با پسوند آن مطابقت ندارد"),400
    note=str(request.form.get("note") or "").strip()[:300]
    total=int(round(volume*price))
    name=f"bulk-{int(u['id'])}-{secrets.token_hex(12)}{ext}"
    path=os.path.join(BULK_RECEIPTS_DIR,name)
    try:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"wb") as f: f.write(raw)
        with db() as c:
            cur=c.execute("INSERT INTO bulk_traffic_orders(admin_id,volume_gb,unit_price_toman,total_toman,receipt_name,receipt_path,note,status,created_at,callback_token) VALUES(?,?,?,?,?,?,?,'pending',?,?)",
                (u['id'],volume,price,total,original,path,note,int(time.time()),secrets.token_urlsafe(12)))
            oid=cur.lastrowid
    except Exception:
        try: os.unlink(path)
        except OSError: pass
        raise
    # The order is now durable. A Telegram failure must not lose it or invite a duplicate submission:
    # report it as a warning and let the admin/owner retry via /resend.
    sent, err, msg = False, "", 0
    try:
        msg=_bulk_telegram_send(oid); sent=True
    except XErr as e:
        err=str(e)[:300]
    except Exception:
        log.exception("Bulk traffic Telegram send crashed (order %s)", oid)
        err="خطای غیرمنتظره در ارسال به تلگرام"
    _bulk_mark_tg(oid,msg,err)
    audit("bulk_traffic_requested",str(oid),sent,f"admin_id={u['id']}; gb={volume:g}; total={total}"+("" if sent else "; telegram_failed"))
    return jsonify(ok=True,id=oid,status="pending",total_toman=total,telegram_sent=sent,telegram_error=err,telegram_message_id=msg)

@app.post("/api/bulk-traffic/<int:order_id>/resend")
@auth()
def bulk_traffic_resend(order_id):
    u=session["u"]
    with db() as c: r=c.execute("SELECT admin_id,status FROM bulk_traffic_orders WHERE id=?",(order_id,)).fetchone()
    if not r: return jsonify(error="درخواست پیدا نشد"),404
    if u["role"]!="owner" and u.get("id")!=r["admin_id"]: return jsonify(error="دسترسی ندارید"),403
    if r["status"]!="pending": return jsonify(error="فقط درخواست‌های در انتظار قابل ارسال مجدد هستند"),409
    now=time.time()
    if now-_BULK_RESEND_TS.get(order_id,0)<15: return jsonify(error="چند ثانیه صبر کنید و دوباره تلاش کنید"),429
    _BULK_RESEND_TS[order_id]=now
    try:
        msg=_bulk_telegram_send(order_id)
    except XErr as e:
        _bulk_mark_tg(order_id,0,str(e)); audit("bulk_traffic_resend",str(order_id),False,"telegram_failed")
        return jsonify(error=str(e),id=order_id),502
    _bulk_mark_tg(order_id,msg,"")
    audit("bulk_traffic_resend",str(order_id),True)
    return jsonify(ok=True,id=order_id,telegram_sent=True,telegram_message_id=msg)

@app.get("/api/bulk-traffic/<int:order_id>/receipt")
@auth()
def bulk_traffic_receipt(order_id):
    u=session["u"]
    with db() as c: r=c.execute("SELECT admin_id,receipt_path,receipt_name FROM bulk_traffic_orders WHERE id=?",(order_id,)).fetchone()
    if not r: return jsonify(error="درخواست پیدا نشد"),404
    if u["role"]!="owner" and u["id"]!=r["admin_id"]: return jsonify(error="دسترسی ندارید"),403
    if not os.path.isfile(r["receipt_path"]): return jsonify(error="فایل رسید در سرور پیدا نشد"),404
    return send_file(r["receipt_path"],as_attachment=False,download_name=r["receipt_name"])

@app.post("/api/bulk-traffic/<int:order_id>/review")
@auth(owner=True)
def bulk_traffic_review(order_id):
    d=request.get_json(silent=True) or {}; action=str(d.get("action") or "").lower()
    if action not in ("approve","reject"): return jsonify(error="عملیات نامعتبر است"),400
    reason=str(d.get("reason") or "").strip()[:300]
    reviewer=session["u"].get("name","owner")
    code,res,row=_bulk_apply_review(order_id,action,reviewer,reason)
    if code!=200: return jsonify(error=res),code
    audit("bulk_traffic_"+res,str(order_id),True,reason or f"{row['volume_gb']:g} GB")
    _bulk_notify_review(row,res,reason,reviewer)
    return jsonify(ok=True,status=res)

@app.post("/api/telegram/bulk-traffic/webhook")
def bulk_traffic_telegram_webhook():
    secret=_setting_get("bulk_traffic_webhook_secret")
    got=request.headers.get("X-Telegram-Bot-Api-Secret-Token","")
    if not secret or not secrets.compare_digest(got.encode(),secret.encode()):
        return jsonify(ok=False),403
    update=request.get_json(silent=True) or {}; cb=update.get("callback_query") or {}
    data=str(cb.get("data") or "")
    match=re.fullmatch(r"bulk:(approve|reject):(\d+):([A-Za-z0-9_-]+)",data)
    if not match: return jsonify(ok=True)
    action,oid,nonce=match.group(1),int(match.group(2)),match.group(3)
    with db() as c: row=c.execute("SELECT callback_token,status FROM bulk_traffic_orders WHERE id=?",(oid,)).fetchone()
    result="درخواست پیدا نشد"; done=None
    if row and secrets.compare_digest(str(row["callback_token"]),nonce):
        expected=_setting_get("telegram_chat_id","").strip()
        chat_id=str((cb.get("message") or {}).get("chat",{}).get("id",""))
        approvers=_bulk_approver_ids()
        actor_id=str((cb.get("from") or {}).get("id",""))
        if not expected or chat_id!=expected:
            result="این دکمه فقط در گفت‌وگوی تنظیم‌شده پنل قابل استفاده است"
        elif not approvers:
            result="شناسه ادمین‌های مجاز در تنظیمات سرور ثبت نشده است"
        elif actor_id not in approvers:
            result="شما مجاز به تأیید یا رد این درخواست نیستید"
        else:
            code,res,rrow=_bulk_apply_review(oid,action,"telegram-owner","")
            if code==200:
                done=(rrow,res)
                result="درخواست با موفقیت تأیید شد" if res=="approved" else "درخواست با موفقیت رد شد"
            else: result=res
    if done:
        audit("bulk_traffic_"+done[1],str(oid),True,"via telegram")
        _bulk_notify_review(done[0],done[1],"","telegram-owner")
    try:
        token,_=_tg_creds()
        if token and cb.get("id"):
            _tg_call(token,"answerCallbackQuery",timeout=(8,10),json={"callback_query_id":cb["id"],"text":result,"show_alert":True})
    except XErr as e:
        log.warning("Telegram callback acknowledgement failed: %s", str(e)[:160])
    return jsonify(ok=True)

@app.post("/api/telegram/test-message")
@auth(owner=True)
def telegram_test_message():
    """Quick diagnostic for receipts: validates the bot token (getMe) and the chat id (sendMessage)."""
    token,chat=_tg_creds()
    if not token or not chat: return jsonify(error="ابتدا توکن ربات و Chat ID را در همین صفحه ذخیره کنید"),400
    try:
        st,j=_tg_call(token,"getMe",timeout=(8,15),data={})
        if st!=200 or not j.get("ok"): return jsonify(error=_tg_describe(st,j)),400
        bot=str((j.get("result") or {}).get("username",""))
        st,j=_tg_call(token,"sendMessage",timeout=(8,15),data={"chat_id":chat,"text":tgfmt.test_text(_tg_now()),"parse_mode":"HTML"})
        if st!=200 or not j.get("ok"): return jsonify(error=_tg_describe(st,j),bot=bot),400
    except XErr as e:
        return jsonify(error=str(e)),502
    audit("telegram_test_message","ok")
    return jsonify(ok=True,bot=bot)

def _check_domain(domain):
    result={"domain":domain,"checked_at":int(time.time()),"dns_ok":False,"dns_addresses":[],"ssl_ok":False,
            "ssl_expiry":0,"ssl_days_left":None,"ssl_address":"","error":""}
    try:
        infos=socket.getaddrinfo(domain,443,type=socket.SOCK_STREAM)
        # Keep the address family/sockaddr tuples so IPv4 and IPv6 can be tested independently.
        unique=[]; seen=set()
        for family, socktype, proto, _, sockaddr in infos:
            key=(family,sockaddr)
            if key not in seen:
                seen.add(key); unique.append((family,socktype,proto,sockaddr))
        result["dns_addresses"]=sorted({x[3][0] for x in unique}); result["dns_ok"]=bool(unique)
    except Exception as e:
        result["error"]="DNS: "+str(e)[:180]
        unique=[]
    if result["dns_ok"]:
        ctx=ssl.create_default_context()
        ssl_errors=[]
        for family,socktype,proto,sockaddr in unique:
            raw=None
            try:
                raw=socket.socket(family,socktype,proto); raw.settimeout(4); raw.connect(sockaddr)
                with ctx.wrap_socket(raw,server_hostname=domain) as ss:
                    cert=ss.getpeercert()
                raw=None
                exp=datetime.strptime(cert["notAfter"],"%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
                result["ssl_expiry"]=int(exp.timestamp())
                result["ssl_days_left"]=int((exp.timestamp()-time.time())//86400)
                result["ssl_ok"]=result["ssl_days_left"]>=0
                result["ssl_address"]=sockaddr[0]
                break
            except ssl.SSLCertVerificationError as e:
                msg=str(e)
                if "hostname mismatch" in msg.lower() or "not valid for" in msg.lower():
                    msg=f"Hostname mismatch: گواهی SSL برای دامنه {domain} معتبر نیست. {msg}"
                ssl_errors.append(msg[:220])
            except Exception as e:
                ssl_errors.append(str(e)[:180])
            finally:
                if raw is not None:
                    try: raw.close()
                    except OSError: pass
        if not result["ssl_ok"]:
            result["error"]=(result["error"]+" | " if result["error"] else "")+"SSL: "+(" ; ".join(ssl_errors[:3]) or "گواهی معتبر پیدا نشد")
    return result


@app.get("/api/domains")
@auth(owner=True)
def domains_list():
    with db() as c:
        rows=[dict(r) for r in c.execute("SELECT * FROM domains ORDER BY is_default DESC,id DESC").fetchall()]
    return jsonify(rows)


@app.post("/api/domains")
@auth(owner=True)
def domains_add():
    d=request.get_json(silent=True) or {}
    domain=str(d.get("domain") or "").strip().lower().rstrip(".")
    if domain.startswith("https://"): domain=domain[8:]
    if domain.startswith("http://"): domain=domain[7:]
    domain=domain.split("/")[0].split(":")[0]
    if len(domain)>253 or not re.fullmatch(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",domain):
        return jsonify(error="دامنه معتبر وارد کنید؛ مانند sub.example.com"),400
    pid=int(num(d.get("panel_id"),0,0,1e9)); is_default=bool(d.get("is_default"))
    if pid:
        with db() as c:
            if not c.execute("SELECT 1 FROM panels WHERE id=?",(pid,)).fetchone(): return jsonify(error="پنل انتخاب‌شده وجود ندارد"),400
    try:
        with db() as c:
            if is_default: c.execute("UPDATE domains SET is_default=0")
            cur=c.execute("INSERT INTO domains(domain,panel_id,is_default,active,created_at) VALUES(?,?,?,?,?)",(domain,pid,int(is_default),1,int(time.time())))
            did=cur.lastrowid
    except sqlite3.IntegrityError:
        return jsonify(error="این دامنه قبلاً ثبت شده است"),409
    result=_check_domain(domain)
    with db() as c:
        c.execute("UPDATE domains SET last_check=?,dns_ok=?,ssl_ok=?,ssl_expiry=?,check_error=? WHERE id=?",(result["checked_at"],int(result["dns_ok"]),int(result["ssl_ok"]),result["ssl_expiry"],result["error"],did))
    audit("domain_add",domain,ok=result["dns_ok"],detail="DNS/SSL check performed")
    return jsonify(ok=True,id=did,check=result),201


@app.post("/api/domains/<int:did>/check")
@auth(owner=True)
def domains_check(did):
    with db() as c: row=c.execute("SELECT domain FROM domains WHERE id=?",(did,)).fetchone()
    if not row: return jsonify(error="دامنه پیدا نشد"),404
    result=_check_domain(row["domain"])
    with db() as c: c.execute("UPDATE domains SET last_check=?,dns_ok=?,ssl_ok=?,ssl_expiry=?,check_error=? WHERE id=?",(result["checked_at"],int(result["dns_ok"]),int(result["ssl_ok"]),result["ssl_expiry"],result["error"],did))
    audit("domain_check",row["domain"],ok=result["dns_ok"] and result["ssl_ok"],detail=result["error"] or "DNS/SSL check complete")
    return jsonify(ok=True,check=result)


@app.put("/api/domains/<int:did>")
@auth(owner=True)
def domains_update(did):
    d=request.get_json(silent=True) or {}
    with db() as c:
        row=c.execute("SELECT id FROM domains WHERE id=?",(did,)).fetchone()
        if not row: return jsonify(error="دامنه پیدا نشد"),404
        if "is_default" in d and d["is_default"]: c.execute("UPDATE domains SET is_default=0")
        if "panel_id" in d:
            pid=int(num(d.get("panel_id"),0,0,1e9))
            if pid and not c.execute("SELECT 1 FROM panels WHERE id=?",(pid,)).fetchone(): return jsonify(error="پنل پیدا نشد"),400
            c.execute("UPDATE domains SET panel_id=? WHERE id=?",(pid,did))
        if "is_default" in d: c.execute("UPDATE domains SET is_default=? WHERE id=?",(int(bool(d["is_default"])),did))
        if "active" in d: c.execute("UPDATE domains SET active=? WHERE id=?",(int(bool(d["active"])),did))
    audit("domain_update",str(did))
    return jsonify(ok=True)


@app.delete("/api/domains/<int:did>")
@auth(owner=True)
def domains_delete(did):
    with db() as c:
        row=c.execute("SELECT domain FROM domains WHERE id=?",(did,)).fetchone()
        if not row: return jsonify(error="دامنه پیدا نشد"),404
        c.execute("DELETE FROM domains WHERE id=?",(did,))
    audit("domain_delete",row["domain"])
    return jsonify(ok=True)


@app.get("/api/health-diagnostics")
@auth()
def health_diagnostics():
    u=session["u"]
    with db() as c:
        pids=[r["id"] for r in c.execute("SELECT id FROM panels ORDER BY id").fetchall()]
        if u["role"]!="owner":
            r=c.execute("SELECT allowed FROM admins WHERE id=?",(u["id"],)).fetchone(); allowed=json.loads(r["allowed"] or "[]") if r and r["allowed"] else None
            if allowed is not None: pids=[pid for pid in pids if any(int(x.split(":")[0])==pid for x in allowed)]
    results=[]
    for pid in pids:
        p=panel_row(pid)
        if not p: continue
        item={"panel_id":pid,"panel":p["name"],"api_ok":False,"server_ok":False,"issues":[]}
        try:
            metrics,errs=_remote_metrics(p)
            if metrics:
                item["api_ok"]=True; item["server_ok"]=bool(metrics.get("server_available",True)); item["cpu_percent"]=metrics.get("cpu_percent"); item["ram_percent"]=metrics.get("ram_percent")
                if item["cpu_percent"] is not None and item["cpu_percent"]>=90: item["issues"].append("CPU usage is at least 90%; inspect xray workers, traffic spikes, and other processes.")
                if item["ram_percent"] is not None and item["ram_percent"]>=90: item["issues"].append("RAM usage is at least 90%; inspect process memory, logs, and system pressure before restarting services.")
                if not item["server_ok"]: item["issues"].append("3x-ui reports the server unavailable.")
                xray_state=str(metrics.get("xray_state") or "").lower()
                if xray_state and xray_state not in ("running", "active", "started", "1", "true"):
                    item["issues"].append("Xray may not be running (reported state: %s); inspect service logs before restarting." % xray_state)
            else:
                item["issues"].append("3x-ui API/metrics did not respond; verify DNS, firewall, panel URL, credentials, and service status.")
                item["errors"]=[str(x)[:200] for x in (errs or [])]
        except Exception as e: item["issues"].append("Diagnostic failed: "+str(e)[:180])
        results.append(item)
    return jsonify(ok=True,checked_at=int(time.time()),panels=results)


@app.get("/api/online-clients")
@auth()
def online_clients_list():
    """Live online emails with per-panel diagnostics; API failures are not zero."""
    u = session["u"]
    with db() as c:
        if u["role"] == "owner":
            prs = c.execute("SELECT id, name FROM panels").fetchall()
            allowed = None
        else:
            rows = c.execute("""SELECT panel_id, email FROM clients WHERE admin_id=?
                UNION SELECT b.panel_id, c.email FROM client_panel_bindings b
                JOIN clients c ON lower(c.email)=lower(b.email) WHERE c.admin_id=?""", (u["id"], u["id"])).fetchall()
            mine = {r["panel_id"] for r in rows}
            prs = [r for r in c.execute("SELECT id, name FROM panels").fetchall() if r["id"] in mine]
            allowed = {(r["panel_id"], str(r["email"]).strip().casefold()) for r in rows}
    panels = {int(r["id"]): panel_row(int(r["id"])) for r in prs}
    panels = {pid: p for pid, p in panels.items() if p}
    names = {int(r["id"]): r["name"] for r in prs}
    result, errors, panel_status, seen = [], [], [], set()
    def fetch(pid):
        try:
            return pid, online_emails(panels[pid]), None
        except Exception as e:
            return pid, None, str(e)[:240]
    if panels:
        with ThreadPoolExecutor(max_workers=min(8, len(panels))) as ex:
            fetched = list(ex.map(fetch, list(panels)))
        for pid, emails, err in fetched:
            if emails is None and not err and str(panels[pid].get("ptype") or "").strip().lower() == "pasarguard" \
                    and (SYNC.get(pid) or {}).get("status") != "error":
                continue  # first snapshot not ready yet
            if err or emails is None:
                detail = ONLERR.get(pid, (0, err or "پاسخ آنلاین در دسترس نیست"))[1]
                errors.append({"id": pid, "panel": names.get(pid, str(pid)), "error": detail})
                panel_status.append({"id": pid, "panel": names.get(pid, str(pid)), "ok": False, "error": detail})
                continue
            diag = ONLERR.get(pid)
            if diag and time.time() - diag[0] < 15:
                detail = diag[1]
                errors.append({"id": pid, "panel": names.get(pid, str(pid)), "error": detail, "stale": True})
                panel_status.append({"id": pid, "panel": names.get(pid, str(pid)), "ok": False,
                                     "stale": True, "online": len(emails), "error": detail})
            else:
                panel_status.append({"id": pid, "panel": names.get(pid, str(pid)), "ok": True, "online": len(emails)})
            for email in sorted({str(x).strip() for x in emails if str(x).strip()}, key=str.casefold):
                key = email.casefold()
                if allowed is not None and (pid, key) not in allowed:
                    continue
                dedupe_key = (pid, key)
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)
                result.append({"email": email, "panel": names.get(pid, str(pid)), "panel_id": pid})
    result.sort(key=lambda x: (x["panel"].casefold(), x["email"].casefold()))
    return jsonify({"clients": result, "panels_checked": len(panels), "errors": errors,
                    "panels": panel_status, "checked_at": int(time.time())})


def _wants_vision(ib):
    """VLESS روی TCP با TLS/Reality → مثل 3x-ui باید flow=xtls-rprx-vision داشته باشد."""
    if str(ib.get("protocol") or "").lower() != "vless":
        return False
    st = _j(ib.get("streamSettings"))
    return (st.get("network") or "tcp") == "tcp" and (st.get("security") or "none") in ("tls", "reality")


def _effective_quota_bytes(base_volume_gb, coefficient):
    """Return the real panel quota: original volume divided by coefficient.

    Zero volume keeps 3x-ui's unlimited-quota convention.
    """
    base = float(base_volume_gb or 0)
    # `coefficient or 1` silently turned a 0 into 1; 0/nan/inf must be rejected.
    coef = 1.0 if coefficient is None else float(coefficient)
    if not math.isfinite(base) or base < 0 or not math.isfinite(coef) or coef <= 0:
        raise ValueError("invalid volume or coefficient")
    return int((base / coef) * GB) if base > 0 else 0


def _coef_or_1(coefficient):
    try:
        v = 1.0 if coefficient is None else float(coefficient)
    except (TypeError, ValueError):
        return 1.0
    return v if (math.isfinite(v) and v > 0) else 1.0


def _display_quota_used(base_volume_gb, coefficient, real_bytes, live_total_bytes=0):
    """آنچه به کاربر/ادمین نشان داده می‌شود: همان حجمی که فروخته شده (مثلاً 10GB) و مصرف هم‌مقیاس با آن.

    سهمیهٔ واقعی در 3x-ui برابر حجم÷ضریب است (مثلاً 6.67GB)، اما ضریب یک تنظیم داخلی/مالی است و
    نباید حجم نمایشی را تغییر دهد. برای اینکه نوار مصرف و لحظهٔ اتمام حجم با هم بخواند، مصرف واقعی
    در همان ضریب ضرب می‌شود (6.67GB مصرف واقعی = 10GB از 10GB).
    Returns (quota_gb, used_gb).
    """
    coef = _coef_or_1(coefficient)
    try:
        base = float(base_volume_gb or 0)
    except (TypeError, ValueError):
        base = 0.0
    if not math.isfinite(base) or base < 0:
        base = 0.0
    if base <= 0 and live_total_bytes and live_total_bytes > 0:
        base = float(live_total_bytes) / GB * coef      # کلاینت بدون حجم ثبت‌شده: از سهمیهٔ زندهٔ پنل برگردان
    return base, max(0.0, float(real_bytes or 0)) / GB * coef


def _effective_quota_gb(base_volume_gb, coefficient):
    """Display helper with a safe legacy-data fallback."""
    try:
        return _effective_quota_bytes(base_volume_gb, coefficient) / GB
    except (TypeError, ValueError, OverflowError):
        return max(0.0, float(base_volume_gb or 0))


def _build_client_payload(cid, nm, vol_gb, exp, subid, flow="", extra=None):
    cl = {"id": cid, "email": nm, "limitIp": 0,
            "totalGB": int(vol_gb * GB), "expiryTime": int(exp),
            "enable": True, "tgId": 0, "subId": subid,
            "flow": flow, "comment": "", "reset": 0,
            "password": secrets.token_urlsafe(10)}
    cl.update(extra or {})
    return cl


def _inbounds_for_create(p, ibs):
    """Only the inbounds the new client uses (one small GET each) instead of the whole panel's inbound
    list with every client inside it. Anything unexpected falls back to the full list."""
    t, d = IBC.get(p["id"], (0, None))
    if d is not None and time.time() - t < 60:
        return d
    out = []
    for b in ibs:
        try:
            r = xui(p, "GET", f"/panel/api/inbounds/get/{int(b)}", _read_timeout=20)
            j = r.json() if r.status_code < 400 else None
        except Exception:
            return inbounds(p)
        o = j.get("obj") if isinstance(j, dict) and j.get("success") else None
        if not isinstance(o, dict) or str(o.get("id", "")).lstrip("-") == "":
            return inbounds(p)
        out.append(o)
    return out


def _created_client_state(p, nm, ib, mod):
    """(found, total_bytes) of a client with ONE small request; (None, None) when the panel cannot say."""
    try:
        if mod:
            c = _modern_get_client(p, nm, strict=True, timeout=12)
            return (True, int(c.get("totalGB") or 0)) if c else (False, None)
        f = _find_client_in_inbound(p, ib, nm)
        return (True, int(f[1].get("totalGB") or 0)) if f else (None, None)
    except XErr:
        return None, None


def _add_client_modern(p, cl, bl):
    r = xui(p, "POST", "/panel/api/clients/add", json={"inboundIds": bl, "client": cl})
    j = jx(r)
    if not j.get("success"):
        msg = j.get("msg") or f"HTTP {r.status_code}: {r.text[:300]}"
        log.error("3x-ui addClient: %s | %s", msg, json.dumps({"inboundIds": bl, "client": cl})[:500])
        raise XErr(f"3x-ui: {msg}")
    return j


def _add_client_legacy(p, cl, ib):
    r = xui(p, "POST", "/panel/api/inbounds/addClient",
            data={"id": ib, "settings": json.dumps({"clients": [cl]})})
    j = jx(r)
    if not j.get("success"):
        msg = j.get("msg") or f"HTTP {r.status_code}: {r.text[:300]}"
        log.error("3x-ui addClient (legacy): %s", msg)
        raise XErr(f"3x-ui (legacy): {msg}")
    return j


# ---- ساخت کاربر چندپنلی (assignments) -------------------------------------
# هر ورودی: {panel_id, rtype: 'inbound'|'group', ids: [...]}
# منابع هر پنل مستقل اعتبارسنجی می‌شود؛ ساخت روی همه پنل‌ها all-or-nothing است
# (شکست یک پنل = rollback کامل + گزارش دقیق هر پنل).

def _admin_allowed_raw(admin_id):
    with db() as c:
        r = c.execute("SELECT allowed FROM admins WHERE id=? AND active=1", (int(admin_id),)).fetchone()
    if not r:
        return set()
    value = _decoded_allowed(r["allowed"])
    return None if value is None else set(value)


def _panel_resources_once(pid):
    """Resources of one panel, fetched once per HTTP request (a bulk edit checks many clients)."""
    cache = g.setdefault("_mp_res_cache", {})
    if pid not in cache:
        cache[pid] = _providers.get_provider(_decrypted_panel(pid)).list_resources(fresh=True)[0]
    return cache[pid]


def _assignment_panel_errors(assigns, u):
    """Validate every assignment: panel exists+enabled, resources exist and are
    selectable (not disabled remotely), admin scoping. Returns (error, http_status)."""
    seen_panels = {}
    for a in assigns:
        pid, rtype, ids = a["panel_id"], a["rtype"], a["ids"]
        if pid in seen_panels:
            if seen_panels[pid] != rtype:
                return f"پنل {pid} هم برای Inbound و هم برای Group انتخاب شده است؛ هر پنل فقط یک نوع منبع دارد", 400
        seen_panels[pid] = rtype
        p = panel_row(pid)
        if not p:
            return f"پنل {pid} پیدا نشد", 400
        if not int(p.get("enabled", 1)):
            return f"پنل «{p['name']}» غیرفعال است و قابل انتخاب نیست", 400
        ptype = str(p.get("ptype") or "xui").strip().lower()
        if rtype == "group" and ptype != "pasarguard":
            return f"پنل «{p['name']}» از نوع PasarGuard نیست؛ Group فقط برای پاسارگارد معتبر است", 400
        if rtype == "inbound" and ptype != "xui":
            return f"پنل «{p['name']}» از نوع 3x-ui نیست؛ Inbound فقط برای 3x-ui معتبر است", 400
        if u["role"] == "admin":
            allowed = _admin_allowed_raw(u["id"])
            if allowed is not None and any(f"{pid}:{'g' if rtype == 'group' else ''}{x}" not in allowed for x in ids):
                return f"به منابع پنل «{p['name']}» دسترسی ندارید", 403
        try:
            resources = _panel_resources_once(pid)
        except _providers.PanelProviderError as e:
            return f"پنل «{p['name']}»: اتصال برقرار نشد: {e}", 502
        valid = {r["rid"] for r in resources if r["enabled"]}
        seen_on_panel = {r["rid"]: r for r in resources}
        bad = []
        for x in ids:
            if x in valid:
                continue
            # say WHY: missing from what the panel returned, or returned but switched off
            bad.append(f"{x} ({'در فهرست پنل نیست' if x not in seen_on_panel else 'خاموش در پنل'})")
        if bad:
            return (f"پنل «{p['name']}»: منابع نامعتبر: {'، '.join(bad[:8])}. "
                    f"این پنل {len(resources)} منبع برگرداند."), 400
    return "", 200


def _is_pg(pid):
    return str((panel_row(pid) or {}).get("ptype") or "xui").strip().lower() == "pasarguard"


def _pg_name_error(name, pids=None):
    """Error text when `name` cannot exist on a PasarGuard panel, else "".

    PasarGuard only accepts 3-128 characters from [A-Za-z0-9-_@.] without two special characters in a row,
    while AMPanel/3x-ui accept almost anything. With `pids` the check applies only if one of them is PasarGuard."""
    if pids is not None and not any(_is_pg(i) for i in pids):
        return ""
    return _pg_username_error(name)


def _name_taken(names, pids):
    """(error, status) when a name is already used on any panel, else None.

    Panels in ``pids`` are asked live; the others are looked up in their last good snapshot,
    because the same name there would be shown and deleted as the same user. An unanswered
    PasarGuard check blocks the action (its create would silently take over the existing user).
    3x-ui rejects duplicate names itself, so there the snapshot is enough when it is slow.
    """
    with db() as c:
        others = {r["id"]: r["name"] for r in c.execute("SELECT id,name FROM panels") if r["id"] not in pids}
    for name in names:
        for pid in pids:
            p = panel_row(pid)
            try:
                if _is_pg(pid):
                    found = _providers.get_provider(_decrypted_panel(pid)).get_user(name)
                elif modern(p):
                    found = _modern_get_client(p, name, strict=True, timeout=12)
                else:
                    found = any(x.casefold() == name.casefold() for x in remote_clients(p, fresh=False))
            except (XErr, _providers.PanelProviderError) as e:
                if _is_pg(pid):
                    return f"بررسی نام روی پنل «{p['name']}» انجام نشد: {e}", 502
                clients = (SYNC.get(pid) or {}).get("clients") or {}
                found = any(str(x).casefold() == name.casefold() for x in clients)
            if found:
                return f"کاربری با نام «{name}» در پنل «{p['name']}» وجود دارد", 409
        for pid, panel_name in others.items():
            sn = SYNC.get(pid) or {}              # read only: no network while creating
            if sn.get("dirty") or sn.get("stale"):
                continue
            if any(str(x).casefold() == name.casefold() for x in (sn.get("clients") or {})):
                return f"کاربری با نام «{name}» در پنل «{panel_name}» وجود دارد", 409
    return None


def _clients_add_multi(d, u, name, vol, coef, days):
    """Create one AMPanel user on several panels at once (shared quota/expiry).

    Local row + per-panel bindings are written first; the remote users are then
    created through each provider. Any panel failure rolls the whole creation
    back (remote users deleted, local row removed) and reports per-panel detail.
    """
    assigns = []
    for a in d["assignments"]:
        if not isinstance(a, dict):
            continue
        pid = int(num(a.get("panel_id") or a.get("panel"), 0, 0, 1e9))
        rtype = str(a.get("rtype") or "").strip().lower() or "inbound"
        ids = sorted({str(x).strip() for x in (a.get("ids") if isinstance(a.get("ids"), list) else []) if str(x).strip()})
        if pid and rtype in ("inbound", "group") and ids:
            assigns.append(dict(panel_id=pid, rtype=rtype, ids=ids))
    if not name or len(name) > 64:
        return jsonify(error="نام کاربر نامعتبر است"), 400
    if not assigns:
        return jsonify(error="برای هر پنل حداقل یک Inbound یا Group انتخاب کنید"), 400
    merged, seen = [], set()
    for a in assigns:
        k = (a["panel_id"], a["rtype"])
        if k in seen:
            prev = next(x for x in merged if (x["panel_id"], x["rtype"]) == k)
            prev["ids"] += [x for x in a["ids"] if x not in prev["ids"]]
            continue
        seen.add(k)
        merged.append(a)
    assigns = merged
    err, code = _assignment_panel_errors(assigns, u)
    if err:
        return jsonify(error=err), code

    subid, subtok = secrets.token_hex(8), secrets.token_urlsafe(16)
    exp = int((time.time() + days * 86400) * 1000) if days else 0
    if days and d.get("start_after_first_use"):
        exp = -int(days * 86400 * 1000)          # 3x-ui semantics; pg maps to on_hold
    extra = _extras_from(d)
    if u["role"] != "owner" and not has_perm("edit_advanced"):
        for k in _ADVANCED_FIELDS:
            extra.pop(k, None)
    custom_uuid = str(d.get("uuid") or "").strip()
    if custom_uuid:
        try:
            custom_uuid = str(uuid.UUID(custom_uuid))
        except ValueError:
            return jsonify(error="UUID نامعتبر است"), 400
    custom_sub = str(d.get("sub_id") or "").strip()
    if custom_sub:
        if not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", custom_sub):
            return jsonify(error="Sub ID نامعتبر است (فقط حروف انگلیسی/عدد، حداقل ۴ کاراکتر)"), 400
        subid = custom_sub
    admin_group = ""
    aid = 0
    if u["role"] == "admin":
        aid = int(u["id"])
        with db() as c:
            ar = c.execute("SELECT username FROM admins WHERE id=? AND active=1", (aid,)).fetchone()
        if not ar:
            return jsonify(error="حساب ادمین فعال نیست"), 403
        admin_group = str(ar["username"])
    if d.get("enable") in (False, 0):
        extra["enable"] = False

    with db() as c:
        if c.execute("SELECT 1 FROM clients WHERE lower(email)=lower(?)", (name,)).fetchone():
            return jsonify(error=f"کاربری با نام «{name}» وجود دارد"), 400
    bad_name = _pg_name_error(name, [a["panel_id"] for a in assigns])
    if bad_name:
        return jsonify(error=bad_name), 400
    taken = _name_taken([name], [a["panel_id"] for a in assigns])
    if taken:
        return jsonify(error=taken[0]), taken[1]

    primary = assigns[0]
    ptype_of = {}
    for a in assigns:
        ptype_of[a["panel_id"]] = str((panel_row(a["panel_id"]) or {}).get("ptype") or "xui").strip().lower()
    primary_is_xui = ptype_of[primary["panel_id"]] == "xui" and primary["rtype"] == "inbound"
    uid = custom_uuid if (custom_uuid and len(assigns) == 1 and primary_is_xui) else str(uuid.uuid4())
    qbytes = _effective_quota_bytes(vol, coef)
    enable = not (d.get("enable") in (False, 0))
    xui_ib_first, xui_ib_json = 0, "[]"
    if primary_is_xui:
        xui_ib_first = int(primary["ids"][0])
        xui_ib_json = json.dumps([int(x) for x in primary["ids"]])

    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM clients WHERE lower(email)=lower(?)", (name,)).fetchone():
            return jsonify(error=f"کاربری با نام «{name}» وجود دارد"), 400
        if c.execute("SELECT 1 FROM clients WHERE sub_id=? OR sub_token=?", (subid, subid)).fetchone():
            return jsonify(error="شناسه اشتراک تکراری است"), 409
        if u["role"] == "admin":
            a = c.execute("""SELECT max_clients,volume,allowed,
                (SELECT COUNT(*) FROM clients WHERE admin_id=a.id) n
                FROM admins a WHERE id=? AND active=1""", (aid,)).fetchone()
            if not a:
                return jsonify(error="حساب ادمین فعال نیست"), 403
            allowed = _decoded_allowed(a["allowed"])
            if allowed is not None and any(
                    f"{entry['panel_id']}:{'g' if entry['rtype']=='group' else ''}{rid}" not in allowed
                    for entry in assigns for rid in entry["ids"]):
                return jsonify(error="دسترسی ادمین به منابع پنل تغییر کرده است"), 403
            if float(a["volume"] or 0) <= 1e-9 and enable:
                return jsonify(error="اعتبار ادمین صفر است"), 403
            if a["max_clients"] and a["n"] + 1 > a["max_clients"]:
                return jsonify(error="به سقف تعداد کاربر رسیده‌اید"), 400
        c.execute("INSERT INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id,inbounds,sub_id,sub_token,created_at,group_name) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (name, aid, xui_ib_first, uid, vol, coef, exp, primary["panel_id"], xui_ib_json, subid, subtok, int(time.time() * 1000), admin_group))
        now = int(time.time())
        for a in assigns:
            remote = ""          # filled after successful remote creation
            c.execute("""INSERT INTO client_panel_bindings(email,panel_id,remote_id,status,synced_at,created_at)
                         VALUES(?,?,?,?,?,?) ON CONFLICT(email,panel_id) DO UPDATE SET
                         status='pending', error='', synced_at=excluded.synced_at""",
                      (name, a["panel_id"], remote, "pending", now, now))
            for rid in a["ids"]:
                c.execute("INSERT OR IGNORE INTO client_resource_bindings(email,panel_id,rtype,rid) VALUES(?,?,?,?)",
                          (name, a["panel_id"], a["rtype"], rid))
        if u["role"] == "admin":
            for a in assigns:
                ensure_admin_group_mapping(c, aid, a["panel_id"], admin_group)

    def _rollback_local():
        with db() as c:
            c.execute("DELETE FROM clients WHERE email=?", (name,))
            for t in ("client_panel_bindings", "client_resource_bindings", "client_usage_snapshots"):
                c.execute(f"DELETE FROM {t} WHERE email=?", (name,))

    results = []
    created = []

    def _create_remote():
        for a in assigns:
            pid = a["panel_id"]
            dp = _decrypted_panel(pid)
            prov = _providers.get_provider(dp)
            gids = [int(x) for x in a["ids"]] if a["rtype"] == "inbound" else [int(x) for x in a["ids"]]
            kw = dict(username=name, quota_bytes=qbytes, expire_ms=exp,
                      group_ids=gids, status="active" if enable else "disabled",
                      note=extra.get("comment") or "")
            if ptype_of[pid] == "xui":
                kw["custom_uuid"] = uid
                if extra.get("limit_ip"):
                    kw["extra"] = {"limit_ip": extra.get("limit_ip")}
            res = prov.create_user(**kw)
            created.append(dict(pid=pid, prov=prov, res=res, rtype=a["rtype"]))

    fut = _WRPOOL.submit(_create_remote)
    pending = False
    try:
        fut.result(timeout=max(_write_budget(), 30 * len(assigns)))
    except _cf.TimeoutError:
        pending = True
        fut.add_done_callback(lambda f: (_multi_add_finish(name, assigns, f, results_pending=True)))
    except Exception as e:
        # one panel failed: roll back every remote user we already created + the local row
        for cr in created:
            try:
                cr["prov"].delete_user(name, cr["res"].get("remote_id") or "")
            except Exception:
                log.warning("multi-add rollback failed on panel %s for %s", cr["pid"], name)
        _rollback_local()
        failed = [a["panel_id"] for a in assigns]        # best-effort: report the failing panel(s)
        detail = str(e)
        if isinstance(e, _providers.PanelProviderError):
            detail = str(e)
        audit("client_add_multi", name, ok=False, detail=detail[:200])
        return jsonify(error=f"ساخت کاربر در یکی از پنل‌ها ناموفق بود و عملیات برگردانده شد: {detail}",
                       panels=results, failed=failed), 502

    if not pending:
        with db() as c:
            now = int(time.time())
            for cr in created:
                c.execute("""UPDATE client_panel_bindings SET remote_id=?,remote_sub_token=?,status='synced',
                             error='', synced_at=? WHERE email=? AND panel_id=?""",
                          (str(cr["res"].get("remote_id") or name), str(cr["res"].get("sub_token") or ""),
                           now, name, cr["pid"]))
                if u["role"] == "admin":
                    c.execute("UPDATE panel_admin_groups SET sync_status='synced',updated_at=? WHERE admin_id=? AND panel_id=?",
                              (now, aid, cr["pid"]))
        for a in assigns:
            results.append(dict(panel_id=a["panel_id"], ptype=ptype_of[a["panel_id"]],
                                rtype=a["rtype"], ok=True, count=len(a["ids"])))
        for a in assigns:
            try:
                _snap_dirty(a["panel_id"])
            except Exception:
                pass
        audit("client_add_multi", f"{name} ×{len(assigns)} panels")
        res = dict(ok=1, created=[name], email=name, panel_id=primary["panel_id"], multi=True,
                   panels=results, sub_token=subtok, link=sub_link(subid))
        return jsonify(res)

    audit("client_add_multi", f"{name} ×{len(assigns)} panels (pending)")
    return jsonify(dict(ok=1, created=[name], email=name, panel_id=primary["panel_id"], multi=True,
                        sub_token=subtok, link=sub_link(subid), pending=True))


def _multi_add_finish(name, assigns, fut, results_pending=False):
    """Background completion of a timed-out multi-panel creation."""
    exc = fut.exception()
    if exc is not None:
        log.error("background multi-add of %s failed and was rolled back: %s", name, exc)
        return
    with db() as c:
        now = int(time.time())
        c.execute("""UPDATE client_panel_bindings SET status='synced', error='', synced_at=? WHERE email=?""",
                  (now, name))


def _mp_bound_panels(email, exclude_pid=None):
    """Panels this user is attached to, from client_panel_bindings."""
    with db() as c:
        rows = c.execute("SELECT panel_id,remote_id,remote_sub_token,status FROM client_panel_bindings WHERE email=?",
                         (email,)).fetchall()
    out = []
    for r in rows:
        if exclude_pid is not None and int(r["panel_id"]) == int(exclude_pid):
            continue
        out.append(dict(panel_id=int(r["panel_id"]), remote_id=str(r["remote_id"] or ""),
                        remote_sub_token=str(r["remote_sub_token"] or ""), status=r["status"]))
    return out


def _mp_binding_status(email, pid, status, error=""):
    with db() as c:
        c.execute("UPDATE client_panel_bindings SET status=?,error=?,synced_at=? WHERE email=? AND panel_id=?",
                  (status, str(error or "")[:300], int(time.time()), email, int(pid)))


def _mp_binding_error(email, pid):
    """The stored error text if this binding is marked failed, else None."""
    with db() as c:
        r = c.execute("SELECT status,error FROM client_panel_bindings WHERE email=? AND panel_id=?",
                      (email, int(pid))).fetchone()
    return str(r["error"] or "") if r and r["status"] == "error" else None


def _mp_heal_binding(email, pid, want, remote_id, prov_for):
    """Clear a stale "last sync failed" once the panel really shows the wanted inbounds/groups."""
    if _mp_binding_error(email, pid) is None:
        return
    try:
        if want["rtype"] == "group":
            ok = prov_for(pid).get_user(email, remote_id) is not None
        else:
            rem = remote_clients(panel_row(pid), fresh=True).get(email)
            ok = bool(rem) and {int(x) for x in want["ids"]} == {
                int(x) for x in (rem.get("ibs") or [rem.get("inbound")]) if str(x).isdigit()}
        if ok:
            _mp_binding_status(email, pid, "synced", "")
    except Exception:
        log.warning("could not re-verify panel=%s for %s", pid, email, exc_info=True)


def _mp_fanout(email, exclude_pid=None, *, quota_bytes=None, expire_ms=None, enabled=None,
               group_ids=None, delete=False, reset_traffic=False, rename_to=None):
    out = {}
    for b in _mp_bound_panels(email, exclude_pid=exclude_pid):
        pid = b["panel_id"]
        try:
            dp = _decrypted_panel(pid)
            if not dp:
                raise _providers.PanelProviderError("پنل حذف شده است")
            prov = _providers.get_provider(dp)
            if delete:
                prov.delete_user(email, b["remote_id"])
            elif reset_traffic:
                if not prov.reset_user_traffic(email, b["remote_id"]):
                    raise _providers.PanelProviderError("ریست ترافیک روی پنل ناموفق بود")
                _reset_usage_baseline(email, pid)
            elif rename_to:
                res = prov.rename_user(email, b["remote_id"], new_username=rename_to)
                if isinstance(res, dict):        # مهاجرت create+delete (پاسارگارد) → هویت ریموت عوض می‌شود
                    with db() as c:
                        c.execute("""UPDATE client_panel_bindings SET remote_id=?,remote_sub_token=?
                                     WHERE email=? AND panel_id=?""",
                                  (str(res.get("remote_id") or rename_to), str(res.get("sub_token") or ""),
                                   email, pid))
            elif enabled is None and quota_bytes is None and expire_ms is None and group_ids is None:
                raise _providers.PanelProviderError("no operation")
            else:
                prov.update_user(email, b["remote_id"], quota_bytes=quota_bytes,
                                 expire_ms=expire_ms, status=("active" if enabled else "disabled") if enabled is not None else None,
                                 group_ids=group_ids)
            _mp_binding_status(email, pid, "synced", "")
            out[pid] = dict(ok=True)
        except _providers.PanelProviderError as e:
            _mp_binding_status(email, pid, "error", str(e))
            out[pid] = dict(ok=False, error=str(e))
        except Exception as e:
            _mp_binding_status(email, pid, "error", f"{type(e).__name__}: {str(e)[:200]}")
            out[pid] = dict(ok=False, error=f"{type(e).__name__}: {str(e)[:160]}")
    return out


def _reconcile_admin_credit_clients(admin_id):
    """Disable an admin's remote clients at zero prepaid credit and restore only
    clients that this mechanism itself disabled after credit is replenished.

    Each remote panel is tracked independently, so a temporary panel outage is
    retried on the next usage-poller cycle without changing unrelated clients.
    """
    aid = int(admin_id or 0)
    if not aid:
        return {"disabled": 0, "enabled": 0, "failed": 0}
    with db() as c:
        ar = c.execute("SELECT COALESCE(volume,0) volume FROM admins WHERE id=?", (aid,)).fetchone()
        if not ar:
            return {"disabled": 0, "enabled": 0, "failed": 0}
        has_credit = float(ar["volume"] or 0) > 1e-9
        # Tracking rows follow the client's CURRENT owner. A row left under a previous admin
        # (client transferred) or for a deleted client must not keep controlling the remote
        # state: otherwise the old admin's top-up re-enables a client that another zero-credit
        # admin now owns, and the new owner disables it again on the next poll (flapping).
        stale = [dict(r) for r in c.execute(
            "SELECT t.email,t.panel_id,t.remote_id,t.disabled_at FROM admin_credit_disabled_clients t "
            "WHERE t.admin_id=? AND NOT EXISTS (SELECT 1 FROM clients cl "
            "WHERE lower(cl.email)=lower(t.email) AND cl.admin_id=t.admin_id)", (aid,))]
        for row in stale:
            c.execute("DELETE FROM admin_credit_disabled_clients WHERE admin_id=? AND email=? AND panel_id=?",
                      (aid, row["email"], row["panel_id"]))
            owner = c.execute("SELECT admin_id FROM clients WHERE lower(email)=lower(?) AND COALESCE(admin_id,0)>0 LIMIT 1",
                              (row["email"],)).fetchone()
            if owner:   # hand the row to the current owner so that owner's credit controls it
                c.execute("INSERT OR REPLACE INTO admin_credit_disabled_clients(admin_id,email,panel_id,remote_id,disabled_at) VALUES(?,?,?,?,?)",
                          (int(owner["admin_id"]), row["email"], row["panel_id"], row["remote_id"], row["disabled_at"]))
        if has_credit:
            targets = [dict(r) for r in c.execute(
                "SELECT email,panel_id,remote_id FROM admin_credit_disabled_clients WHERE admin_id=?", (aid,))]
        else:
            clients = [dict(r) for r in c.execute(
                "SELECT email,panel_id,uid FROM clients WHERE admin_id=?", (aid,))]
            targets = []
            for cl in clients:
                bindings = [dict(r) for r in c.execute(
                    "SELECT panel_id,remote_id FROM client_panel_bindings WHERE email=?", (cl["email"],))]
                if cl.get("panel_id") and not any(int(b["panel_id"]) == int(cl["panel_id"]) for b in bindings):
                    bindings.append(dict(panel_id=int(cl["panel_id"]), remote_id=str(cl.get("uid") or "")))
                for b in bindings:
                    panel_id = int(b["panel_id"])
                    targets.append(dict(email=cl["email"], panel_id=panel_id,
                                        remote_id=str(b.get("remote_id") or cl.get("uid") or "")))
    result = {"disabled": 0, "enabled": 0, "failed": 0}
    for target in targets:
        email, pid = str(target["email"]), int(target["panel_id"])
        try:
            prov = PM.provider(pid)
            remote_id = str(target.get("remote_id") or "")
            if not has_credit:
                remote_user = prov.get_user(email, remote_id)
                if remote_user is None:
                    raise _providers.PanelNotFound(f"کاربر «{email}» روی پنل {pid} پیدا نشد")
                remote_status = str(remote_user.get("status") or "active").lower()
                remote_enabled = bool(remote_user.get("enabled", remote_status not in ("disabled", "disable", "inactive")))
                if not remote_enabled or remote_status in ("disabled", "disable", "inactive"):
                    # Do not claim ownership of a client that was already disabled manually.
                    continue
            if has_credit and not _panel_is_on(pid):
                continue                  # پنل خاموش است؛ با روشن شدن پنل کاربر فعال می‌شود
            if prov.set_enabled(email, remote_id, enabled=has_credit) is False:
                raise _providers.PanelProviderError("تغییر وضعیت کاربر تأیید نشد")
            with db() as c:
                if has_credit:
                    c.execute("DELETE FROM admin_credit_disabled_clients WHERE admin_id=? AND email=? AND panel_id=?",
                              (aid, email, pid))
                else:
                    c.execute("INSERT OR REPLACE INTO admin_credit_disabled_clients(admin_id,email,panel_id,remote_id,disabled_at) VALUES(?,?,?,?,?)",
                              (aid, email, pid, remote_id, int(time.time())))
            result["enabled" if has_credit else "disabled"] += 1
        except Exception as e:
            result["failed"] += 1
            log.warning("admin credit client state sync failed admin=%s email=%s panel=%s enabled=%s error=%s",
                        aid, email, pid, has_credit, str(e)[:180])
    return result


@app.post("/api/clients")
@auth()
def clients_add():
    d, u = g.get("body_override") or request.get_json(silent=True) or {}, session["u"]
    name = str(d.get("name") or "").strip()
    vol = num(d.get("volume"), 0, 0, 1e7)
    coef_raw = d.get("coef", 1)
    try:
        coef = float(coef_raw)
    except (TypeError, ValueError):
        return jsonify(error="ضریب نامعتبر است"), 400
    if not math.isfinite(coef) or coef <= 0 or coef > 1000:
        return jsonify(error="ضریب باید بیشتر از صفر و حداکثر ۱۰۰۰ باشد"), 400
    # Admin client quotas inherit the admin's coefficient by default. A per-client
    # override is accepted only when the owner explicitly enabled that capability.
    if u["role"] == "admin":
        with db() as c:
            ar = c.execute("SELECT coef,can_set_client_coef,volume FROM admins WHERE id=? AND active=1", (u["id"],)).fetchone()
        if not ar:
            return jsonify(error="حساب ادمین فعال نیست"), 403
        if not bool(ar["can_set_client_coef"]):
            coef = float(ar["coef"] or 1)
    days = int(num(d.get("days"), 0, 0, 36500))
    if u["role"] != "owner":
        err = _quota_policy_error(vol, days)
        if err:
            return deny(err[1], err[0])
        cap = limit_of("max_create_per_day")
        if cap and _created_last_24h(u.get("name", "-")) >= cap:
            return deny("max_create_per_day", f"سقف ساخت کاربر در ۲۴ ساعت ({cap}) پر شده است")
    if u["role"] != "owner" and (d.get("uuid") or d.get("sub_id")) and not has_perm("custom_identifiers"):
        return deny("custom_identifiers", "تعیین UUID/Sub ID دلخواه برای حساب شما مجاز نیست")
    if u["role"] == "admin" and float(ar["volume"] or 0) <= 1e-9 and d.get("enable") not in (False, 0):
        return jsonify(error="اعتبار ادمین صفر است؛ ابتدا حساب را شارژ کنید یا کاربر غیرفعال بسازید"), 403
    # Multi-panel creation: "assignments" carries one entry per panel with its
    # own resource selection (inbound ids for 3x-ui, group ids for PasarGuard).
    if isinstance(d.get("assignments"), list) and d.get("assignments"):
        return _clients_add_multi(d, u, name, vol, coef, days)
    raw = d.get("inbounds") if isinstance(d.get("inbounds"), list) else [d.get("inbound")]
    ibs = sorted({int(num(x)) for x in raw if int(num(x))})
    if not name or len(name) > 64 or not ibs:
        return jsonify(error="نام و حداقل یک اینباند را کامل وارد کنید"), 400
    p = resolve_panel(d.get("panel"))
    if not p:
        return jsonify(error="پنل را انتخاب کنید"), 400
    if not int(p.get("enabled", 1)):
        return jsonify(error="پنل غیرفعال است"), 400
    if u["role"] == "admin" and any(not admin_allows(u["id"], p["id"], ib) for ib in ibs):
        return jsonify(error="به منابع این پنل دسترسی ندارید"), 403
    try:
        ib_list = _inbounds_for_create(p, ibs)
    except XErr as e:
        return jsonify(error=f"خطا در دریافت اینباندها: {e}"), 502
    valid_ids = set()
    for i in ib_list:
        try:
            valid_ids.add(int(i.get("id")))
        except (TypeError, ValueError):
            pass
    ibmap = {int(i["id"]): i for i in ib_list if str(i.get("id", "")).lstrip("-").isdigit()}
    bad = set(ibs) - valid_ids
    if bad:
        return jsonify(error=f"اینباند نامعتبر: {sorted(bad)} (موجود: {sorted(valid_ids)})"), 400
    mod = modern(p)
    subid, subtok = secrets.token_hex(8), secrets.token_urlsafe(16)
    exp = int((time.time() + days * 86400) * 1000) if days else 0
    if days and d.get("start_after_first_use"):
        exp = -int(days * 86400 * 1000)  # 3x-ui: negative expiry = countdown starts at first use
    extra = _extras_from(d)
    if u["role"] != "owner" and not has_perm("edit_advanced"):
        for k in _ADVANCED_FIELDS:
            extra.pop(k, None)
    admin_group = ""
    if u["role"] == "admin":
        with db() as c:
            ar = c.execute("SELECT username FROM admins WHERE id=? AND active=1", (u["id"],)).fetchone()
        if not ar:
            return jsonify(error="حساب ادمین فعال نیست"), 403
        admin_group = str(ar["username"])
        extra["group"] = admin_group  # derive from authenticated identity; ignore client-supplied group
    if d.get("enable") in (False, 0):
        extra["enable"] = False
    custom_uuid = str(d.get("uuid") or "").strip()
    if custom_uuid:
        try:
            custom_uuid = str(uuid.UUID(custom_uuid))
        except ValueError:
            return jsonify(error="UUID نامعتبر است"), 400
    custom_sub = str(d.get("sub_id") or "").strip()
    if custom_sub:
        if not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", custom_sub):
            return jsonify(error="Sub ID نامعتبر است (فقط حروف انگلیسی/عدد، حداقل ۴ کاراکتر)"), 400
        subid = custom_sub
    if mod:
        row_list = [(name, ibs)]
    else:
        row_list = [(name if k == 0 else f"{name}_{b}", [b]) for k, b in enumerate(ibs)]
    row_list = [(nm, bl, custom_uuid if (custom_uuid and len(row_list) == 1) else str(uuid.uuid4())) for nm, bl in row_list]
    with db() as c:
        for nm, _, _ in row_list:
            if c.execute("SELECT 1 FROM clients WHERE lower(email)=lower(?)", (nm,)).fetchone():
                return jsonify(error=f"کاربری با نام «{nm}» وجود دارد"), 400
    taken = _name_taken([nm for nm, _, _ in row_list], [p["id"]])
    if taken:
        return jsonify(error=taken[0]), taken[1]
    aid = 0
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM clients WHERE sub_id=? OR sub_token=?", (subid, subid)).fetchone():
            return jsonify(error="شناسه اشتراک تکراری است"), 409
        if u["role"] == "admin":
            aid = int(u["id"])
        for nm, _, _ in row_list:
            if c.execute("SELECT 1 FROM clients WHERE lower(email)=lower(?)", (nm,)).fetchone():
                return jsonify(error=f"کاربری با نام «{nm}» وجود دارد"), 400
        if u["role"] == "admin":
            aid = u["id"]
            a = c.execute("""SELECT max_clients,volume,allowed,
                (SELECT COUNT(*) FROM clients WHERE admin_id=a.id) n
                FROM admins a WHERE id=? AND active=1""", (aid,)).fetchone()
            if not a:
                return jsonify(error="حساب ادمین فعال نیست"), 403
            allowed = _decoded_allowed(a["allowed"])
            for b in ibs:
                if allowed is not None and f"{p['id']}:{b}" not in allowed:
                    return jsonify(error=f"به اینباند {b} دسترسی ندارید"), 403
            if float(a["volume"] or 0) <= 1e-9 and d.get("enable") not in (False, 0):
                return jsonify(error="اعتبار ادمین صفر است"), 403
            if a["max_clients"] and a["n"] + len(row_list) > a["max_clients"]:
                return jsonify(error="به سقف تعداد کاربر رسیده‌اید"), 400
            ensure_admin_group_mapping(c, aid, p["id"], admin_group)
            # Client volume is a service cap, not prepaid admin credit. Actual traffic
            # is charged asynchronously from 3x-ui counters by the usage ledger.
        try:
            for nm, bl, cid in row_list:
                c.execute("INSERT INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id,inbounds,sub_id,sub_token,created_at,group_name) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (nm, aid, bl[0], cid, vol, coef, exp, p["id"], json.dumps(bl), subid, subtok, int(time.time() * 1000), admin_group))
        except sqlite3.IntegrityError:
            c.rollback()
            return jsonify(error="کاربری با این نام وجود دارد"), 400
    def _create_remote():
        done = []
        try:
            for nm, bl, cid in row_list:
                flow = "xtls-rprx-vision" if bl and all(_wants_vision(ibmap[b]) for b in bl if b in ibmap) and all(b in ibmap for b in bl) else ""
                # Keep `vol` as the original/base quota in AMPanel, but apply the
                # coefficient to the actual quota sent to 3x-ui at creation time.
                # This keeps bulk-created clients consistent with the single-client
                # edit and bulk-coefficient endpoints (effective = base / coef).
                target_bytes = _effective_quota_bytes(vol, coef)
                cl = _build_client_payload(cid, nm, target_bytes / GB, exp, subid, flow, extra)
                try:
                    if mod:
                        _add_client_modern(p, cl, bl)
                    else:
                        _add_client_legacy(p, cl, bl[0])
                except XErr as e:
                    if "Timeout" not in str(e):
                        raise
                    # 3x-ui دیر جواب داد؛ شاید ساخته شده باشد. با یک درخواست کوچک می‌پرسیم و بی‌جهت پاک/رد نمی‌کنیم.
                    found, _tot = _created_client_state(p, nm, bl[0], mod)
                    if not found:
                        done.append((nm, bl[0], cid))      # may exist anyway: let the rollback try to remove it
                        raise
                    log.warning("3x-ui slow on add of %s; client exists, continuing", nm)
                done.append((nm, bl[0], cid))

            # Verify the quota with one small request per client (the old code wiped the session and
            # downloaded the WHOLE panel here; on a big/slow panel that timed out and the new users
            # were then deleted again). Only a confirmed mismatch rolls back; "cannot tell" does not.
            IBC.pop(p["id"], None); CLC.pop(p["id"], None); _snap_dirty(p["id"])
            expected_bytes = _effective_quota_bytes(vol, coef)
            for nm, b, _ in done:
                found, actual_bytes = _created_client_state(p, nm, b, mod)
                if found and actual_bytes != expected_bytes:
                    raise XErr(
                        f"ضریب کاربر {nm} در پنل تأیید نشد؛ "
                        f"حجم مورد انتظار {expected_bytes / GB:.4f}GB، حجم ثبت‌شده {actual_bytes / GB:.4f}GB"
                    )
                if not found:
                    log.warning("could not re-read new client %s right after creation; keeping it", nm)
        except Exception:
            for nm, b, cid in done:
                try:
                    _del_client_remote(p, nm, b, cid)
                except XErr:
                    pass
            with db() as c:
                c.executemany("DELETE FROM clients WHERE email=?", [(nm,) for nm, _, _ in row_list])
            raise

    fut = _WRPOOL.submit(_create_remote)
    pending = False
    try:
        fut.result(timeout=_write_budget())
    except _cf.TimeoutError:
        # 3x-ui is slow: the click is answered now, the panel finishes (and verifies / rolls back) in the background
        pending = True
        fut.add_done_callback(lambda f: (IBC.pop(p["id"], None), CLC.pop(p["id"], None), _snap_dirty(p["id"]),
                                         f.exception() and log.error("background create of %s failed and was rolled back: %s", name, f.exception())))
    if aid > 0 and admin_group:
        with db() as c:
            c.execute("""UPDATE panel_admin_groups SET sync_status='synced',updated_at=?
                         WHERE admin_id=? AND panel_id=?""", (int(time.time()), aid, p["id"]))
    IBC.pop(p["id"], None); CLC.pop(p["id"], None); _snap_dirty(p["id"])
    audit("client_add", f"{name} ×{len(row_list)}")
    res = dict(ok=1, created=[nm for nm, _, _ in row_list], email=name,
               panel_id=p["id"], sub_token=subtok, link=sub_link(subid))
    if pending:
        res["pending"] = True
    return jsonify(res)


DROP = {"traffic", "up", "down", "inboundIds", "createdAt", "updatedAt", "lastOnline", "total", "allTime"}


def _del_client_remote(p, email, ib, uid):
    if modern(p):
        try:
            r = xui(p, "POST", "/panel/api/clients/del/" + quote(email, safe=""))
            j = jx(r)
            if j.get("success"):
                return
            log.error("3x-ui delClient: %s", j.get("msg"))
        except XNotFound:
            MODE[p["id"]] = False
    # Legacy 3x-ui stores the same email in one or more inbound records. Remove
    # every matching record rather than silently leaving duplicates behind.
    target_ibs = _email_inbounds(p, email) or [ib]
    errors = []
    for target_ib in sorted(set(int(v) for v in target_ibs)):
        target_uid = uid
        for inbound_obj in inbounds(p, fresh=True):
            if int(inbound_obj.get("id", -1)) == target_ib:
                match = next((z for z in (inbound_obj.get("clientStats") or []) if z.get("email", "").casefold() == email.casefold()), None)
                if match: target_uid = match.get("id") or target_uid
        try:
            response = jx(xui(p, "POST", f"/panel/api/inbounds/{target_ib}/delClient/{target_uid}"))
            if not response.get("success"): errors.append(response.get("msg") or "حذف ناموفق")
        except XErr as exc: errors.append(str(exc))
    IBC.pop(p["id"], None); CLC.pop(p["id"], None); _snap_dirty(p["id"])
    still = any(s.get("email", "").casefold() == email.casefold() for i in inbounds(p, fresh=True) for s in (i.get("clientStats") or []))
    if still:
        raise XErr("کلاینت پس از درخواست حذف هنوز در پنل وجود دارد" + (": " + "; ".join(errors) if errors else ""))


_UPD_KEYS = ("email", "subId", "password", "auth", "flow", "security", "totalGB", "expiryTime", "limitIp",
             "limitHwid", "tgId", "reset", "resetDay", "resetWeekday", "resetMax", "trafficReset",
             "trafficResetDay", "group", "comment", "enable")
_UPD_INTS = ("totalGB", "expiryTime", "limitIp", "limitHwid", "tgId", "reset", "resetDay", "resetWeekday",
             "resetMax", "trafficResetDay")


def _build_update_payload(raw_client, changes):
    """3x-ui v3 returns a client *record* whose `id` is the numeric DB row and whose UUID lives in
    `uuid`; the update endpoint binds `id` as a STRING (the UUID). Echoing the record back caused
    `json: cannot unmarshal number into Go struct field .id of type string`. For records we send the
    same whitelisted shape the official 3x-ui UI sends (id = uuid)."""
    if "uuid" in raw_client or isinstance(raw_client.get("id"), (int, float)):
        cl = {k: raw_client[k] for k in _UPD_KEYS if raw_client.get(k) is not None}
        if raw_client.get("uuid"):
            cl["id"] = str(raw_client["uuid"])
        for k in _UPD_INTS:
            if k in cl:
                try:
                    cl[k] = int(cl[k] or 0)
                except (TypeError, ValueError):
                    cl[k] = 0
        cl["security"] = cl.get("security") or "auto"
        cl["flow"] = cl.get("flow") or ""
        cl["trafficReset"] = cl.get("trafficReset") or "never"
        if cl.get("trafficResetDay", 1) < 1:
            cl["trafficResetDay"] = 1
        rv = raw_client.get("reverse")
        if isinstance(rv, dict) and rv.get("tag"):
            cl["reverse"] = {"tag": rv["tag"]}
        cl.update(changes)
        return cl
    cl = {k: v for k, v in raw_client.items() if k not in DROP}
    tg = cl.get("tgId", 0)
    try:
        cl["tgId"] = int(tg) if tg not in ("", None) else 0
    except (TypeError, ValueError):
        cl["tgId"] = 0
    try:
        cl["limitIp"] = int(cl.get("limitIp") or 0)
    except (TypeError, ValueError):
        cl["limitIp"] = 0
    cl.update(changes)
    return cl


_ADVANCED_FIELDS = ("limitIp", "limitHwid", "tgId", "reset", "comment", "trafficReset")


def _quota_policy_error(vol, days, *, vol_changed=True, days_changed=True):
    """Role limits for volume/duration. Returns (message, permission) or None. Owner is exempt."""
    if g.get("perms") is None:
        return None
    if vol_changed:
        if vol <= 0 and not has_perm("allow_unlimited_volume"):
            return "ساخت/تنظیم کاربر با حجم نامحدود برای حساب شما مجاز نیست", "allow_unlimited_volume"
        cap = limit_of("max_client_volume_gb")
        if cap and vol > cap + 1e-9:
            return f"حداکثر حجم مجاز برای هر کاربر {cap} گیگ است", "max_client_volume_gb"
    if days_changed:
        if days <= 0 and not has_perm("allow_unlimited_days"):
            return "ساخت/تنظیم کاربر بدون تاریخ انقضا برای حساب شما مجاز نیست", "allow_unlimited_days"
        cap = limit_of("max_client_days")
        if cap and days > cap:
            return f"حداکثر مدت مجاز برای هر کاربر {cap} روز است", "max_client_days"
    return None


def _created_last_24h(actor_name):
    with db() as c:
        r = c.execute("SELECT COUNT(*) n FROM audit WHERE action IN ('client_add','client_add_multi') AND COALESCE(outcome,1)=1 AND actor=? AND ts>?",
                      (actor_name, int(time.time()) - 86400)).fetchone()
    return int(r["n"] or 0)


def _extras_from(d):
    """Optional 3x-ui client fields from the Add/Edit form (only keys that were sent)."""
    ex = {}

    def to_int(key, field, lo=0, hi=10 ** 12):
        if d.get(key) not in (None, ""):
            ex[field] = int(num(d[key], 0, lo, hi))

    to_int("limit_ip", "limitIp", 0, 100000)
    to_int("hwid_limit", "limitHwid", 0, 100000)
    to_int("tg_id", "tgId")
    to_int("auto_renew_days", "reset", 0, 3650)
    if "comment" in d:
        ex["comment"] = str(d.get("comment") or "")[:200]
    if "group" in d:
        ex["group"] = str(d.get("group") or "")[:64]
    if d.get("traffic_reset") in ("never", "hourly", "daily", "weekly", "monthly"):
        ex["trafficReset"] = d["traffic_reset"]
    return ex


def _modern_get_client(p, email, strict=False, timeout=None):
    """کلاینت کامل (با id/uuid/flow/password/...) از 3x-ui جدید. آپدیت 3x-ui «جایگزینی کامل»
    است؛ اگر فقط چند فیلد بفرستیم بقیه صفر می‌شوند (حجم=نامحدود، enable=false، UUID جدید).
    strict=True: Timeout بالا می‌آید (به‌جای None) تا فراخواننده به دانلود کامل لیست پنل نیفتد."""
    kw = {"_read_timeout": timeout} if timeout else {}
    try:
        j = jx(xui(p, "GET", "/panel/api/clients/get/" + quote(email, safe=""), **kw))
        o = j.get("obj") if j.get("success") else None
        if isinstance(o, dict):
            c = o.get("client") if isinstance(o.get("client"), dict) else o
            if c.get("email"):
                return c
    except XErr as e:
        if strict and "Timeout" in str(e):
            raise
    return None


_VERIFY_KEYS = ("totalGB", "expiryTime", "enable")
_RECON = {}          # (panel_id, email) -> token of the newest background reconcile job


def _env_f(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)


def _verifiable(ch):
    return any(k in ch for k in _VERIFY_KEYS)


def _wait_applied(p, email, ch, seconds, renamed=False):
    """بعد از Timeout نوشتن: با GET های کوچک و کوتاه می‌پرسیم آیا پنل تغییر را اعمال کرده است."""
    if not renamed and not _verifiable(ch):
        return False                      # چیزی برای مقایسه نیست؛ تأییدِ دروغ نمی‌دهیم
    end = time.monotonic() + max(0.0, seconds)
    while True:
        try:
            chk = _modern_get_client(p, email, timeout=8)
        except XErr:
            chk = None
        if chk is not None and _same_state(chk, ch):
            return True
        if time.monotonic() + 1.5 >= end:
            return False
        time.sleep(1.5)


import concurrent.futures as _cf
_WRPOOL = _cf.ThreadPoolExecutor(max_workers=16, thread_name_prefix="xp-write")


def _write_budget():
    """How long a user's click may wait for 3x-ui before we answer "sent, being applied" (seconds)."""
    return _env_f("XUI_WRITE_WAIT", "4")


def _reconcile_later(p, email, new_email, path, body, ch, fut=None):
    """پنل برای نوشتن دیر جواب داد: تحویل «در حال اعمال» به کاربر و پیگیری در پس‌زمینه.
    مقدارها مطلق‌اند، پس ارسال دوباره امن است؛ اگر ویرایش تازه‌تری برای همین کاربر آمد، این کار لغو می‌شود."""
    key, token, p = (p["id"], new_email), object(), dict(p)
    with _LOCK:
        _RECON[key] = token

    def alive():
        return _RECON.get(key) is token

    def run():
        t0, resent = time.monotonic(), False
        try:
            limit = _env_f("XUI_WRITE_BG_SECONDS", "300")
            while alive() and time.monotonic() - t0 < limit:
                time.sleep(5)
                if not alive():
                    return
                try:
                    chk = _modern_get_client(p, new_email, timeout=10)
                except Exception:
                    chk = None
                if chk is not None and _verifiable(ch) and _same_state(chk, ch):
                    log.info("edit of %s confirmed by panel after %.0fs", new_email, time.monotonic() - t0)
                    return
                if not resent and time.monotonic() - t0 > 45 and alive() and (fut is None or fut.done()):
                    resent = True
                    try:
                        xui(p, "POST", path, json=body, _read_timeout=20)
                    except Exception as e:
                        log.warning("background resend for %s failed: %s", new_email, e)
                    if not _verifiable(ch):
                        return
            if alive():
                log.error("edit of %s was never confirmed by panel %s", new_email, p.get("name"))
        finally:
            with _LOCK:
                if _RECON.get(key) is token:
                    _RECON.pop(key, None)
            IBC.pop(p["id"], None); CLC.pop(p["id"], None); _snap_dirty(p["id"])

    threading.Thread(target=run, name="edit-reconcile", daemon=True).start()


def _same_state(cl, ch):
    for k, v in ch.items():
        if k in ("totalGB", "expiryTime"):
            if int(cl.get(k) or 0) != int(v or 0):
                return False
        elif k == "enable":
            if bool(cl.get(k, True)) != bool(v):
                return False
    return True


def _find_client_in_inbound(p, ib, email):
    """(inbound_id, client_dict) از GET /inbounds/get/<id> (یک اینباند، نه کل پنل) یا None."""
    try:
        ib = int(ib)
    except (TypeError, ValueError):
        return None
    try:
        r = xui(p, "GET", f"/panel/api/inbounds/get/{ib}")
        j = r.json() if r.status_code < 400 else None
    except Exception:           # بهینه‌سازی اختیاری: هر مشکلی یعنی برگرد به روش کامل
        return None
    o = j.get("obj") if isinstance(j, dict) and j.get("success") else None
    if not isinstance(o, dict):
        return None
    c = next((c for c in _settings_clients(o) if c.get("email") == email), None)
    return (o.get("id", ib), c) if c is not None else None


def _live_client_total(p, email, ib):
    """totalGB واقعی یک کاربر روی پنل با یک درخواست کوچک؛ None اگر پیدا نشد."""
    if modern(p):
        c = _modern_get_client(p, email)
        return None if c is None else int(c.get("totalGB") or 0)
    f = _find_client_in_inbound(p, ib, email)
    if f is None:
        v = remote_clients(p, fresh=True).get(email)
        return None if not v else int(v.get("total") or 0)
    return int(f[1].get("totalGB") or 0)


def _push_client_once(p, email, ib, **ch):
    """Returns None when the panel confirmed the edit, or "pending" when the panel was slow to answer
    but the request was delivered (it is being confirmed in the background)."""
    IBC.pop(p["id"], None); CLC.pop(p["id"], None); _snap_dirty(p["id"])
    with _LOCK:
        _RECON.pop((p["id"], email), None)      # یک ویرایش تازه، پیگیری ویرایش قبلیِ همین کاربر را لغو می‌کند
    new_email = str(ch.pop("rename_to", "") or email)   # تغییر نام: آدرس URL نام قدیمی، بدنه نام جدید
    if new_email != email:
        ch["email"] = new_email
    if modern(p):
        try:
            base = _modern_get_client(p, email, strict=True)
        except XErr:
            base = _modern_get_client(p, email, strict=True, timeout=15)     # یک تلاش سریع دیگر؛ هنوز کند بود → خطای Timeout
        if base is None:
            base = next((x["raw"] for x in clist(p) if x["email"] == email), None)
        if base is not None:
            cl = _build_update_payload(base, ch)
            cl["email"] = new_email
            path = "/panel/api/clients/update/" + quote(email, safe="")
            fast = _env_f("XUI_WRITE_FAST_TIMEOUT", "15")
            confirm = _env_f("XUI_WRITE_CONFIRM_SECONDS", "10")
            # شکل اصلی: بدنه‌ی تخت (همان چیزی که 3x-ui می‌خواند). اگر خواندن مجدد نشان داد
            # تغییر اعمال نشده، شکل لفاف‌دار قدیمی را امتحان می‌کنیم.
            last_err = None
            for shape in ("flat", "wrapped"):
                body = cl if shape == "flat" else {"email": new_email, "client": cl, **cl}
                try:
                    fut = _WRPOOL.submit(xui, p, "POST", path, json=body, _read_timeout=max(fast, 60.0))
                    try:
                        resp = fut.result(timeout=_write_budget())
                    except _cf.TimeoutError:
                        if new_email != email:               # rename: wait for the real answer, never "pending"
                            resp = fut.result()
                        else:
                            log.warning("3x-ui slow on update of %s; delivered as pending", email)
                            _reconcile_later(p, email, new_email, path, body, ch, fut)
                            IBC.pop(p["id"], None); CLC.pop(p["id"], None)
                            return "pending"
                    j = jx(resp)
                except XNotFound:
                    MODE[p["id"]] = False
                    break
                except XErr as e:
                    if "Timeout" not in str(e):
                        raise
                    # درخواست رفته ولی 3x-ui دیر جواب می‌دهد (معمولاً هنگام ری‌استارت xray). منتظر ۶۰ ثانیه نمی‌مانیم:
                    # چند ثانیه می‌پرسیم اعمال شده یا نه؛ اگر نه، «در حال اعمال» تحویل می‌دهیم و پس‌زمینه پیگیری می‌کند.
                    renamed = new_email != email
                    if _wait_applied(p, new_email, ch, confirm, renamed=renamed):
                        IBC.pop(p["id"], None); CLC.pop(p["id"], None); _snap_dirty(p["id"])
                        return None
                    if renamed:
                        raise                      # تغییر نام را «در انتظار» تحویل نمی‌دهیم
                    log.warning("3x-ui slow on update of %s (%s); delivered as pending", email, e)
                    _reconcile_later(p, email, new_email, path, body, ch)
                    IBC.pop(p["id"], None); CLC.pop(p["id"], None); _snap_dirty(p["id"])
                    return "pending"
                if not j.get("success"):
                    last_err = j.get("msg") or "ویرایش ناموفق"
                    log.error("3x-ui updateClient(%s): %s", shape, last_err)
                    continue
                IBC.pop(p["id"], None); CLC.pop(p["id"], None); _snap_dirty(p["id"])
                chk = _modern_get_client(p, new_email, timeout=8)
                if chk is None and new_email != email:
                    last_err = "3x-ui نام جدید را اعمال نکرد"
                    log.error("3x-ui updateClient(%s) rename not applied for %s", shape, email)
                    continue
                if chk is None or _same_state(chk, ch):
                    return None
                last_err = "3x-ui تغییرات را اعمال نکرد"
                log.error("3x-ui updateClient(%s) not applied for %s", shape, email)
            else:
                raise XErr(f"3x-ui: {last_err}")
            if MODE.get(p["id"]) is not False:
                raise XErr(f"3x-ui: {last_err}")
    # مسیر قدیمی: کاربر را در همه‌ی اینباندها پیدا می‌کنیم (نه فقط اینباندی که در دیتابیس ثبت شده)
    found = _find_client_in_inbound(p, ib, email)       # سریع: فقط همان یک اینباند
    if found is None:                                    # پشتیبان: کاربر در اینباند دیگری است
        for i in inbounds(p, fresh=True):
            c = next((c for c in _settings_clients(i) if c.get("email") == email), None)
            if c is not None and (found is None or i.get("id") == ib):
                found = (i["id"], c)
    if found is None:
        raise XErr(f"کاربر «{email}» در 3x-ui پیدا نشد (شاید از خود پنل اصلی حذف شده)")
    ib, cl = found[0], dict(found[1])
    try:
        cl["tgId"] = int(cl.get("tgId") or 0)
    except (TypeError, ValueError):
        cl["tgId"] = 0
    cid = quote(str(cl.get("id") or cl.get("password") or email), safe="")   # شناسه قبل از تغییر نام
    cl.update(ch)
    try:
        r = xui(p, "POST", f"/panel/api/inbounds/updateClient/{cid}",
                data={"id": ib, "settings": json.dumps({"clients": [cl]})})
    except XErr as e:
        if "Timeout" in str(e):                       # شاید اعمال شده؛ بررسی کن
            f2 = _find_client_in_inbound(p, ib, new_email)
            if f2 is not None and any(k in ch for k in ("totalGB", "expiryTime", "enable")) and _same_state(f2[1], ch):
                IBC.pop(p["id"], None); CLC.pop(p["id"], None); _snap_dirty(p["id"])
                return
        raise
    j = jx(r)
    if not j.get("success"):
        raise XErr(j.get("msg") or "ویرایش ناموفق")
    IBC.pop(p["id"], None); CLC.pop(p["id"], None); _snap_dirty(p["id"])


def push_client(p, email, ib, **ch):
    """ویرایش کاربر روی 3x-ui. ویرایش «مقدار مطلق» می‌گذارد، پس تکرارش امن است:
    اگر بار اول به‌خاطر کش/نشست/حالت قدیمی خطا داد، یک‌بار از صفر (نشست و کش پاک) تکرار می‌شود."""
    try:
        return _push_client_once(p, email, ib, **dict(ch))
    except XErr as e:
        if "Timeout" in str(e):          # the panel is slow, not a stale socket: retrying only doubles the wait
            raise
        log.warning("push_client(%s) failed, retrying from clean state: %s", email, e)
        _clear(p)
        return _push_client_once(p, email, ib, **dict(ch))


_NAME_BAD = re.compile(r"[\x00-\x1f\x7f/\\?#%]")


def _valid_client_name(name):
    if not name:
        return "نام جدید را وارد کنید"
    if len(name) > 64:
        return "نام نباید بیشتر از ۶۴ نویسه باشد"
    if _NAME_BAD.search(name):
        return "نام نباید شامل / ? # % یا نویسه‌های کنترلی باشد"
    return None


_RENAME_TABLES = (  # (table, email column, scoped by panel_id?)
    ("external_client_coefficients", "email", True),
    ("admin_usage_state", "email", True),
    ("client_ended_state", "email", True),
)
_RENAME_HISTORY = (("admin_usage_ledger", "email", True), ("client_admin_history", "email", False),
                   ("sales_payments", "client_email", False))


@app.post("/api/clients/<email>/rename")
@auth()
def client_rename(email):
    """تغییر نام (email) کاربر؛ همان نام روی 3x-ui (پنل اصلی) هم عوض می‌شود."""
    d = request.get_json(silent=True) or {}
    actor = session["u"]
    new = str(d.get("name") if d.get("name") is not None else d.get("new_email") or "").strip()
    err = _valid_client_name(new)
    if err:
        return jsonify(error=err), 400
    with db() as c:
        r = c.execute("SELECT * FROM clients WHERE email=?", (email,)).fetchone()
    if actor["role"] != "owner" and (not r or r["admin_id"] != actor["id"]):
        return jsonify(error="پیدا نشد"), 404
    p = panel_row(r["panel_id"]) if r else resolve_panel(d.get("panel"))
    if not p:
        return jsonify(error="پنلِ این کاربر پیدا نشد"), 404
    if new == email:
        return jsonify(ok=1, email=email, unchanged=True)
    pids = {int(p["id"])} | {b["panel_id"] for b in _mp_bound_panels(email)}
    if actor["role"] == "owner":
        pids |= set(_panels_listing(email))      # same name = same user in the owner's list
    pg_names = [panel_row(i)["name"] for i in sorted(pids) if panel_row(i) and _is_pg(i)]
    if pg_names:
        return jsonify(error="تغییر نام ممکن نیست: این کاربر روی پاسارگارد («" + "»، «".join(pg_names) +
                             "») است و پاسارگارد اجازهٔ تغییر نام کاربری را نمی‌دهد"), 409
    if new.casefold() != email.casefold():
        taken = _name_taken([new], sorted(i for i in pids if panel_row(i)))
        if taken:
            return jsonify(error=taken[0]), taken[1]
    unbound = pids - {int(p["id"])} - {b["panel_id"] for b in _mp_bound_panels(email)}
    with _usage_account_lock:
        try:
            remote = remote_clients(p, fresh=True)
        except XErr as e:
            return jsonify(error=f"خطا: {e}"), 502
        cur = remote.get(email)
        if not cur:
            return jsonify(error="کاربر در 3x-ui پیدا نشد"), 404
        low = new.casefold()
        if any(k != email and str(k).casefold() == low for k in remote):
            return jsonify(error="این نام در پنل اصلی (3x-ui) قبلاً وجود دارد"), 409
        with db() as c:
            clash = c.execute("SELECT 1 FROM clients WHERE lower(email)=lower(?) AND email<>?", (new, email)).fetchone()
        if clash:
            return jsonify(error="این نام برای کاربر دیگری ثبت شده است"), 409
        try:
            push_client(p, email, (r["inbound"] if r else None) or cur.get("inbound"), rename_to=new)
            after = remote_clients(p, fresh=True)
        except XErr as e:
            return jsonify(error=f"خطا: {e}"), 502
        if new not in after or email in after:
            return jsonify(error="پنل اصلی تغییر نام را تأیید نکرد؛ دوباره تلاش کنید"), 502
        pid = int(p["id"])
        with db() as c:
            c.execute("UPDATE clients SET email=? WHERE email=?", (new, email))
            for table, col, scoped in _RENAME_TABLES:           # ردیف‌های قدیمیِ هم‌نام حذف می‌شوند تا کلید تکراری نشود
                c.execute(f"DELETE FROM {table} WHERE panel_id=? AND {col}=?", (pid, new))
            for table, col, scoped in _RENAME_TABLES + _RENAME_HISTORY:
                if scoped:
                    c.execute(f"UPDATE {table} SET {col}=? WHERE panel_id=? AND {col}=?", (new, pid, email))
                else:
                    c.execute(f"UPDATE {table} SET {col}=? WHERE {col}=?", (new, email))
    # فن‌اوت تغییر نام به بقیه پنل‌های متصل — قبل از تغییر نام اتصال‌ها، تا کاربر
    # ریموت با همان نام قدیمی پیدا شود (پاسارگارد با create+delete مهاجرت می‌کند)
    mp = _mp_fanout(email, exclude_pid=int(p["id"]), rename_to=new)
    mp_results = [dict(panel_id=k, ok=v["ok"], error=v.get("error", "")) for k, v in mp.items()]
    for pid2 in sorted(unbound):        # same-named copies that have no binding are renamed too
        try:
            _providers.get_provider(_decrypted_panel(pid2)).rename_user(email, "", new_username=new)
            _snap_dirty(pid2)
            mp_results.append(dict(panel_id=pid2, ok=True, error=""))
        except Exception as e:
            mp_results.append(dict(panel_id=pid2, ok=False, error=str(e)[:200]))
    with db() as c:
        # کاربر چندپنلی: اتصال‌های همه پنل‌ها هم باید نام جدید بگیرند
        for t in ("client_panel_bindings", "client_resource_bindings", "client_usage_snapshots"):
            c.execute(f"UPDATE {t} SET email=? WHERE email=?", (new, email))
    _clear(p)
    audit("client_rename", f"{email} -> {new}" + (" (multi-panel)" if mp_results else ""))
    result = dict(ok=1, email=new, old_email=email, panels=mp_results)
    failed_panels = [x for x in mp_results if not x["ok"]]
    if failed_panels:
        result["sync_errors"] = len(failed_panels)
    return jsonify(result)


def _disabled_inbound_ids(ibl):
    """IDs of inbounds that are switched off in the main panel (hidden from the owner's picker)."""
    out = set()
    for i in ibl or []:
        if isinstance(i, dict) and str(i.get("id", "")).isdigit() and ib_disabled(i):
            out.add(int(i["id"]))
    return out


def _apply_client_inbounds(p, pid, email, desired, _ibl, current, remote, local):
    """Make `email` belong to exactly `desired` inbounds on panel `p`, verify it on the panel and
    mirror the result into the local clients row. Raises XErr on failure.

    Inbounds that are switched OFF in 3x-ui are invisible in the admin-inbound picker, so the owner can
    never select them. A client that is still attached to such an inbound is therefore NOT a sync
    mismatch: we try to detach it (best effort) but never fail because of it."""
    want = sorted(set(int(x) for x in desired))
    want_set = set(want)
    ignorable = _disabled_inbound_ids(_ibl) - want_set       # disabled + not selected -> never counts as mismatch
    operation_report = {"email": email, "panel_id": pid, "desired": want,
                        "before": sorted(set(int(x) for x in current)), "attach": [], "detach": []}

    def _call(path_base, verb, ibid):
        entry = {"inbound_id": int(ibid), "success": False}
        operation_report[verb].append(entry)
        try:
            http_resp = xui(p, "POST", path_base + "/" + verb, json={"inboundIds": [int(ibid)]})
            http_status = getattr(http_resp, "status_code", None)
            resp = jx(http_resp)
            ok = isinstance(resp, dict) and resp.get("success") is True
            message = str(resp.get("msg") or "")[:240] if isinstance(resp, dict) else str(resp)[:240]
            entry.update(success=bool(ok), http_status=http_status, response=message)
            diagnostic = {"panel_id": pid, "panel_name": p.get("name", ""), "client": email,
                          "operation": verb, "inbound_id": int(ibid), "http_status": http_status,
                          "api_success": bool(ok), "api_message": message}
            # Some 3x-ui v3 forks expose an inbound through the legacy list/settings
            # API but the modern attach endpoint cannot resolve its DB row and replies
            # HTTP 200 + success=false + "inbound N: record not found".  In that
            # narrowly-scoped case, use the legacy addClient endpoint with the exact
            # existing client payload, then rely on the mandatory live read-back below.
            if (not ok and verb == "attach" and "record not found" in message.casefold()
                    and re.search(r"inbound\s+\d+", message, re.I)):
                raw_client = None
                for source_ib in (_ibl or []):
                    raw_client = next((dict(cl) for cl in _settings_clients(source_ib)
                                       if str(cl.get("email", "")).casefold() == str(email).casefold()), None)
                    if raw_client:
                        break
                if raw_client:
                    try:
                        try:
                            legacy_result = _add_client_legacy(p, raw_client, int(ibid))
                        except XErr as legacy_exc:
                            # 3x-ui v3 builds without /inbounds/addClient: re-send the same client
                            # (same e-mail and subId) through the modern add route.
                            try:
                                legacy_result = _add_client_modern(p, raw_client, [int(ibid)])
                            except XErr as add_exc:
                                raise XErr(f"{add_exc} | {legacy_exc}")
                        entry.update(success=True, fallback="legacy_addClient", fallback_response=str(legacy_result.get("msg") or "success")[:180])
                        diagnostic.update(api_success=False, fallback="legacy_addClient", fallback_success=True)
                        _sync_diagnostic("inbound_attach_legacy_fallback", email, diagnostic, ok=True)
                        log.warning("admin inbound attach used legacy fallback email=%s panel=%s inbound=%s modern=%s",
                                    email, pid, ibid, message[:180])
                        return None
                    except Exception as fallback_exc:
                        entry.update(fallback="legacy_addClient", fallback_error=str(fallback_exc)[:240])
                        diagnostic.update(fallback="legacy_addClient", fallback_success=False,
                                          fallback_error=str(fallback_exc)[:300])
                        _sync_diagnostic("inbound_attach_legacy_fallback_failed", email, diagnostic, ok=False)
                        return f"{verb} {ibid} (HTTP {http_status}; legacy fallback failed): {str(fallback_exc)[:180]}"
                diagnostic["fallback"] = "unavailable_no_legacy_client_payload"
                _sync_diagnostic("inbound_attach_legacy_fallback_unavailable", email, diagnostic, ok=False)
                return f"{verb} {ibid} (HTTP {http_status}): {message}; legacy fallback unavailable (client payload not found)"
            _sync_diagnostic("inbound_" + verb, email, diagnostic, ok=bool(ok))
            log.info("admin inbound %s email=%s panel=%s inbound=%s http=%s success=%s response=%s",
                     verb, email, pid, ibid, http_status, bool(ok), message)
            if not ok:
                return f"{verb} {ibid} (HTTP {http_status}): {message or 'API success=false'}"
        except Exception as exc:
            entry.update(success=False, error=str(exc)[:240])
            _sync_diagnostic("inbound_" + verb, email, {"panel_id": pid, "panel_name": p.get("name", ""),
                "client": email, "operation": verb, "inbound_id": int(ibid), "exception": str(exc)[:500]}, ok=False)
            return f"{verb} {ibid}: {str(exc)[:180]}"
        return None

    def _modern_round(cur):
        errs = []
        cur_set = set(int(x) for x in cur)
        path_base = "/panel/api/clients/" + quote(email, safe="")
        # One ID per request: every result is attributable and retryable.
        for ibid in sorted(want_set - cur_set):
            e = _call(path_base, "attach", ibid)
            if e:
                errs.append(e)
        for ibid in sorted(cur_set - want_set):
            e = _call(path_base, "detach", ibid)
            if e and int(ibid) not in ignorable:          # a disabled inbound that refuses detach is harmless
                errs.append(e)
        return errs

    def _read_actual():
        IBC.pop(pid, None); CLC.pop(pid, None); _snap_dirty(pid)
        chk = remote_clients(p, fresh=True).get(email)
        return chk, sorted({int(x) for x in (chk or {}).get("ibs", []) if str(x).isdigit()})

    operation_errors = []
    if modern(p):
        operation_errors = _modern_round(current)
        check, actual = _read_actual()
        # Bulk edits can involve many inbound IDs. Some 3x-ui forks acknowledge
        # an attach/detach before the updated association is visible. Re-read
        # the panel and converge on the *actual* state, retrying only the IDs
        # still different. Stop when no progress is made; never report success
        # until the live panel confirms the complete requested set.
        for attempt in range(1, 4):
            mismatch = (set(actual) ^ want_set) - ignorable
            if check is None or not mismatch:
                break
            operation_report["retry"] = attempt
            before = set(actual)
            retry_errors = _modern_round(actual)
            operation_errors.extend(retry_errors)
            time.sleep(0.25 * attempt)
            check, actual = _read_actual()
            if check is not None and set(actual) == before:
                break
    else:
        # Legacy 3x-ui stores each association as a client record inside an inbound.
        raw_client = None
        for ib in _ibl:
            match = next((x for x in _settings_clients(ib) if str(x.get("email", "")).casefold() == email.casefold()), None)
            if match:
                raw_client = dict(match); break
        if raw_client is None:
            raise XErr("اطلاعات کلاینت در پنل پیدا نشد")
        for ibid in sorted(want_set - set(current)):
            _add_client_legacy(p, dict(raw_client), ibid)
        uid = str(raw_client.get("id") or raw_client.get("password") or remote.get("uid") or "")
        for ibid in sorted(set(current) - want_set):
            if not uid:
                if int(ibid) in ignorable:
                    continue
                raise XErr("شناسه کلاینت برای حذف از اینباند پیدا نشد")
            j = jx(xui(p, "POST", f"/panel/api/inbounds/{ibid}/delClient/{quote(uid, safe='')}"))
            if not j.get("success") and int(ibid) not in ignorable:
                raise XErr(j.get("msg") or f"حذف از inbound {ibid} ناموفق بود")
        check, actual = _read_actual()

    leftover_disabled = sorted(set(actual) & ignorable)
    effective = sorted(set(actual) - ignorable)
    operation_report["after"] = effective
    if leftover_disabled:
        operation_report["ignored_disabled_inbounds"] = leftover_disabled
    operation_report["verified"] = bool(check and effective == want)
    if operation_report["verified"]:
        operation_errors = []     # everything the panel reports matches the selection: stale per-call errors are noise
    if not operation_report["verified"]:
        if operation_errors:
            operation_report["operation_errors"] = operation_errors
        failure_detail = {"panel_id": pid, "panel_name": p.get("name", ""), "client": email,
                          "desired_inbounds": want, "before_inbounds": operation_report["before"],
                          "actual_inbounds": effective, "verified": False,
                          "retry_rounds": operation_report.get("retry", 0),
                          "operation_errors": operation_errors,
                          "readback_available": bool(check)}
        _sync_diagnostic("inbound_verification_failed", email, failure_detail, ok=False)
        raise XErr(
            f"همگام‌سازی ناقص؛ انتظار {want}، دریافت {effective}؛ "
            f"خطاها: {'; '.join(operation_errors)[:500]}"
        )
    _sync_diagnostic("inbound_verification_success", email, {"panel_id": pid, "panel_name": p.get("name", ""),
        "client": email, "desired_inbounds": want, "actual_inbounds": effective, "verified": True,
        "retry_rounds": operation_report.get("retry", 0)}, ok=True)
    if local:
        with db() as c:
            c.execute("UPDATE clients SET inbound=?,inbounds=? WHERE email=? AND panel_id=?",
                      (want[0], json.dumps(want), email, pid))
    return operation_report


# ---- ویرایش منابع چندپنلی یک کاربر (افزودن/حذف پنل، تغییر اینباند/گروه) ----------
# وضعیت کامل: [{panel_id, rtype, ids}] ؛ پنلی که ids خالی دارد یعنی «روی این پنل نیست».
# PUT  /api/clients/<email>/assignments         → همان وضعیت کامل را اعمال می‌کند
# POST /api/clients/bulk-assignments            → add / remove / replace روی پنل‌های انتخابی
_MP_RTYPES = ("inbound", "group")


def _mp_norm_assigns(raw):
    """Normalized assignments; raises ValueError when one panel mixes inbound and group."""
    by = {}
    for a in (raw if isinstance(raw, list) else []):
        if not isinstance(a, dict):
            continue
        pid = int(num(a.get("panel_id") or a.get("panel"), 0, 0, 1e9))
        rtype = str(a.get("rtype") or "").strip().lower() or "inbound"
        if not pid or rtype not in _MP_RTYPES:
            continue
        ids = [str(x).strip() for x in (a.get("ids") if isinstance(a.get("ids"), list) else []) if str(x).strip()]
        cur = by.setdefault(pid, dict(panel_id=pid, rtype=rtype, ids=[]))
        if cur["rtype"] != rtype:
            raise ValueError("mixed rtype")
        for x in ids:
            if x not in cur["ids"]:
                cur["ids"].append(x)
    return [v for v in by.values() if v["ids"]]


def _mp_current(email, local):
    """panel_id -> {rtype, ids, remote_id, remote_sub_token} from the binding tables."""
    with db() as c:
        bind = {int(r["panel_id"]): dict(r) for r in c.execute(
            "SELECT panel_id,remote_id,remote_sub_token,status FROM client_panel_bindings WHERE email=?", (email,)).fetchall()}
        res = c.execute("SELECT panel_id,rtype,rid FROM client_resource_bindings WHERE email=?", (email,)).fetchall()
    out = {}
    for pid, b in bind.items():
        out[pid] = dict(panel_id=pid, rtype="inbound", ids=[], remote_id=str(b.get("remote_id") or ""),
                        remote_sub_token=str(b.get("remote_sub_token") or ""))
    for r in res:
        pid = int(r["panel_id"])
        e = out.setdefault(pid, dict(panel_id=pid, rtype=r["rtype"], ids=[], remote_id="", remote_sub_token=""))
        e["rtype"] = r["rtype"]
        if str(r["rid"]) not in e["ids"]:
            e["ids"].append(str(r["rid"]))
    primary = int(local.get("panel_id") or 0)
    if primary and primary not in out:            # legacy single-panel client: no binding rows yet
        try:
            ibs = json.loads(local.get("inbounds") or "[]")
        except (TypeError, ValueError):
            ibs = []
        if not ibs and local.get("inbound"):
            ibs = [local["inbound"]]
        out[primary] = dict(panel_id=primary, rtype="inbound", ids=[str(int(x)) for x in ibs],
                            remote_id="", remote_sub_token="")
    return out


def _mp_bulk_desired(cur, given, action):
    """Full desired state after a bulk add/remove/replace on the panels named in `given`."""
    out = {pid: dict(panel_id=pid, rtype=v["rtype"], ids=list(v["ids"])) for pid, v in cur.items() if v["ids"]}
    for g in given:
        pid = g["panel_id"]
        have = list(out.get(pid, {}).get("ids", []))
        if action == "add":
            ids = have + [x for x in g["ids"] if x not in have]
        elif action == "remove":
            ids = [x for x in have if x not in g["ids"]]
        else:                                        # replace: exactly these on the named panels
            ids = list(g["ids"])
        if ids:
            out[pid] = dict(panel_id=pid, rtype=g["rtype"], ids=ids)
        else:
            out.pop(pid, None)
    return list(out.values())


def _mp_set_resources(email, pid, rtype, ids):
    with db() as c:
        c.execute("DELETE FROM client_resource_bindings WHERE email=? AND panel_id=?", (email, pid))
        for rid in ids:
            c.execute("INSERT OR IGNORE INTO client_resource_bindings(email,panel_id,rtype,rid) VALUES(?,?,?,?)",
                      (email, pid, rtype, str(rid)))


def _mp_forget(email, pid):
    with db() as c:
        for t in ("client_panel_bindings", "client_resource_bindings", "client_usage_snapshots"):
            c.execute(f"DELETE FROM {t} WHERE email=? AND panel_id=?", (email, pid))


def _mp_enabled_state(email, cur, prov_for):
    """Enabled flag the client has on its existing panels (new panels inherit it)."""
    for pid, e in cur.items():
        p = panel_row(pid)
        if not p:
            continue
        try:
            if str(p.get("ptype") or "xui").lower() == "pasarguard":
                nu = prov_for(pid).get_user(email, e.get("remote_id") or "")
                if nu is not None:
                    return bool(nu.get("enabled", True))
            else:
                s = (remote_clients(p, fresh=False) or {}).get(email)
                if s:
                    return bool(s.get("enable", True))
        except Exception:
            continue
    return True


_NO_CLIENT_PROTOCOLS = {"http", "mixed", "socks", "dokodemo-door", "tunnel", "tun"}


def _mp_drop_clientless(desired):
    """Remove 3x-ui inbounds that cannot hold clients at all ("select all" picks them too)."""
    out = []
    for a in desired:
        p = panel_row(a["panel_id"])
        if a["rtype"] == "inbound" and p and str(p.get("ptype") or "xui").lower() == "xui":
            try:
                skip = {str(i.get("id")) for i in inbounds(p)
                        if str(i.get("protocol") or "").lower() in _NO_CLIENT_PROTOCOLS}
            except XErr:
                skip = set()              # panel unreachable: the apply step reports it
            a = dict(a, ids=[x for x in a["ids"] if x not in skip])
        if a["ids"]:
            out.append(a)
    return out


def _mp_adopt_existing(email, p, prov, a):
    """The user already exists on a panel AMPanel has no binding for: link it and ADD the selected
    inbounds/groups. Its quota, expiry and usage there are left untouched.
    Returns (remote_id, sub_token, ids) or None when the user is not on that panel."""
    pid = int(p["id"])
    if str(p.get("ptype") or "xui").lower() == "pasarguard":
        cur = prov.get_user(email)
        if cur is None:
            return None
        ids = sorted(set(cur.get("group_ids") or []) | {int(x) for x in a["ids"]})
        prov.update_user(email, cur.get("remote_id") or "", group_ids=ids)
        return str(cur.get("remote_id") or email), str(cur.get("sub_token") or ""), [str(x) for x in ids]
    remote = remote_clients(p, fresh=True)
    key = next((k for k in remote if str(k).casefold() == email.casefold()), None)
    if key is None:
        return None
    rem = remote[key]
    current = sorted({int(x) for x in (rem.get("ibs") or [rem.get("inbound")]) if str(x).isdigit()})
    ids = sorted(set(current) | {int(x) for x in a["ids"]})
    _apply_client_inbounds(p, pid, key, ids, inbounds(p, fresh=True), current, rem, None)
    return str(rem.get("uid") or key), str(rem.get("subId") or ""), [str(x) for x in ids]


def _mp_register_external(email):
    """Owner bulk edit of a user that exists only on a panel: create its local row first
    (owner's user, same quota/expiry). Returns False when no panel has it."""
    with db() as c:
        panels = [r["id"] for r in c.execute("SELECT id FROM panels ORDER BY id").fetchall()]
    for pid in panels:
        p = panel_row(pid)
        if not p or not int(p.get("enabled", 1)):
            continue
        is_pg = str(p.get("ptype") or "xui").lower() == "pasarguard"
        try:
            if is_pg:
                s = _providers.get_provider(_decrypted_panel(pid)).get_user(email)
            else:
                s = (remote_clients(p, fresh=False) or {}).get(email)
        except (XErr, _providers.PanelProviderError):
            continue
        if not s:
            continue
        if is_pg:
            total, expiry = s.get("total") or 0, s.get("expire_ms") or 0
            ids, rtype = [int(x) for x in s.get("group_ids") or []], "group"
            uid, subid, rid = str(uuid.uuid4()), secrets.token_hex(8), str(s.get("remote_id") or email)
            tok = str(s.get("sub_token") or "")
        else:
            total, expiry = s.get("total") or 0, s.get("expiryTime") or 0
            ids = sorted({int(x) for x in s.get("ibs") or [] if str(x).isdigit()})
            rtype, rid, tok = "inbound", str(s.get("uid") or email), str(s.get("subId") or "")
            uid, subid = str(s.get("uid") or uuid.uuid4()), tok or secrets.token_hex(8)
        volume, coef = total / GB, 1.0
        with db() as c:
            ext = c.execute("SELECT base_volume,coef FROM external_client_coefficients WHERE panel_id=? AND email=?",
                            (pid, email)).fetchone()
            if ext:
                volume, coef = float(ext["base_volume"] or 0), float(ext["coef"] or 1)
            ib_ids = [] if is_pg else ids
            c.execute("""INSERT OR IGNORE INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id,inbounds,sub_id,sub_token,created_at)
                         VALUES(?,0,?,?,?,?,?,?,?,?,?,?)""",
                      (email, ib_ids[0] if ib_ids else 0, uid, volume, coef, int(expiry), pid, json.dumps(ib_ids),
                       subid, secrets.token_urlsafe(16), int(time.time() * 1000)))
            now = int(time.time())
            c.execute("""INSERT OR IGNORE INTO client_panel_bindings(email,panel_id,remote_id,remote_sub_token,status,synced_at,created_at)
                         VALUES(?,?,?,?,'synced',?,?)""", (email, pid, rid, tok, now, now))
        _mp_set_resources(email, pid, rtype, ids)
        return True
    return False


def _mp_apply(email, desired, u):
    """Make the panels of one AMPanel user equal `desired`. Returns (report, error, status).

    Order: removals, additions, then resource changes on panels that stay.  Each panel is
    reported separately; a failed panel does not roll back the others (the binding of that
    panel is marked as error so the next sync/retry can fix it)."""
    with db() as c:
        row = c.execute("SELECT * FROM clients WHERE email=?", (email,)).fetchone()
    if not row:
        return None, "کاربر پیدا نشد", 404
    local = dict(row)
    want = {a["panel_id"]: a for a in _mp_drop_clientless(desired)}
    if not want:
        return None, "حداقل یک پنل با یک Inbound یا Group لازم است", 400
    cur = _mp_current(email, local)
    primary = int(local.get("panel_id") or 0)

    def _same(pid):
        c0, a = cur.get(pid), want[pid]
        return bool(c0) and c0["rtype"] == a["rtype"] and sorted(c0["ids"]) == sorted(a["ids"])

    # Only resources that are NEWLY attached must be selectable (enabled on the panel). Resources the
    # client already has stay as they are, even when the panel has since switched them off; otherwise
    # a bulk edit fails on inbounds that were never touched.
    touched = []
    for pid in want:
        if _same(pid):
            continue
        have = set(cur[pid]["ids"]) if pid in cur and cur[pid]["rtype"] == want[pid]["rtype"] else set()
        new_ids = [x for x in want[pid]["ids"] if x not in have]
        if new_ids:
            touched.append(dict(want[pid], ids=new_ids))
    if touched:
        err, code = _assignment_panel_errors(touched, u)
        if err:
            return None, err, code

    def _prov(pid):
        dp = _decrypted_panel(pid)
        if not dp:
            raise _providers.PanelProviderError("پنل حذف شده است")
        return _providers.get_provider(dp)

    if (u or {}).get("role") != "owner":
        for pid in want:
            if pid not in cur:
                try:
                    if _prov(pid).get_user(email):
                        return None, "کاربر همنام در پنل مقصد وجود دارد؛ فقط مالک می‌تواند آن را به حساب متصل کند", 409
                except _providers.PanelProviderError as exc:
                    return None, f"بررسی کاربر در پنل مقصد ناموفق بود: {exc}", 502

    results = []
    # 1) removals
    for pid in [x for x in cur if x not in want]:
        try:
            if panel_row(pid):
                _prov(pid).delete_user(email, cur[pid].get("remote_id") or "")
            _mp_forget(email, pid)
            _snap_dirty(pid)
            results.append(dict(panel_id=pid, action="removed", ok=True))
            _sync_diagnostic("client_panel_remove", email, {"panel_id": pid, "client": email, "action": "removed", "verified": True}, ok=True, actor=(u or {}).get("name", "system"))
        except Exception as e:
            results.append(dict(panel_id=pid, action="remove", ok=False, error=str(e)[:240]))
            _sync_diagnostic("client_panel_remove_failed", email, {"panel_id": pid, "client": email, "action": "remove", "error": str(e)[:500]}, ok=False, actor=(u or {}).get("name", "system"))
    # 2) additions (new panels get the client's quota/expiry/enable state)
    enable = None
    for pid, a in want.items():
        if pid in cur:
            continue
        try:
            bad_name = _pg_name_error(email, [pid])
            if bad_name:
                raise _providers.PanelResourceError(bad_name)
            if enable is None:
                enable = _mp_enabled_state(email, cur, _prov)
                if (u or {}).get("role") == "admin":
                    with db() as c:
                        ar = c.execute("SELECT volume FROM admins WHERE id=? AND active=1", (u["id"],)).fetchone()
                    if not ar or float(ar["volume"] or 0) <= 1e-9:
                        enable = False
            p = panel_row(pid)
            kw = dict(username=email, quota_bytes=_effective_quota_bytes(local.get("volume") or 0, local.get("coef") or 1),
                      expire_ms=int(local.get("expiry") or 0), group_ids=[int(x) for x in a["ids"]],
                      status="active" if enable else "disabled", note="")
            if str(p.get("ptype") or "xui").lower() == "xui":
                kw["custom_uuid"] = local.get("uid") or ""
            prov = _prov(pid)
            # owner only: an admin must never take over a same-named account that is not theirs
            adopted = _mp_adopt_existing(email, p, prov, a) if (u or {}).get("role") == "owner" else None
            if adopted:
                res = dict(remote_id=adopted[0], sub_token=adopted[1])
                a = want[pid] = dict(a, ids=adopted[2])
            else:
                res = prov.create_user(**kw)
            with db() as c:
                c.execute("""INSERT INTO client_panel_bindings(email,panel_id,remote_id,remote_sub_token,status,error,synced_at,created_at)
                             VALUES(?,?,?,?, 'synced', '', ?, ?)
                             ON CONFLICT(email,panel_id) DO UPDATE SET remote_id=excluded.remote_id,
                             remote_sub_token=excluded.remote_sub_token, status='synced', error='', synced_at=excluded.synced_at""",
                          (email, pid, str(res.get("remote_id") or email), str(res.get("sub_token") or ""),
                           int(time.time()), int(time.time())))
            _mp_set_resources(email, pid, a["rtype"], a["ids"])
            _snap_dirty(pid)
            results.append(dict(panel_id=pid, action="added", ok=True))
            _sync_diagnostic("client_panel_add", email, {"panel_id": pid, "panel_type": (p or {}).get("ptype", "xui"),
                "client": email, "resource_type": a["rtype"], "resource_ids": a["ids"], "action": "added"}, ok=True, actor=(u or {}).get("name", "system"))
        except Exception as e:
            results.append(dict(panel_id=pid, action="add", ok=False, error=str(e)[:240]))
            _sync_diagnostic("client_panel_add_failed", email, {"panel_id": pid, "client": email,
                "resource_type": a.get("rtype"), "resource_ids": a.get("ids"), "action": "add", "error": str(e)[:500]}, ok=False, actor=(u or {}).get("name", "system"))
    # 3) resource changes on panels that stay
    for pid, a in want.items():
        if pid not in cur:
            continue
        if _same(pid):
            _mp_heal_binding(email, pid, a, cur[pid].get("remote_id") or "", _prov)
            results.append(dict(panel_id=pid, action="unchanged", ok=True))
            continue
        try:
            if a["rtype"] == "group":
                _prov(pid).update_user(email, cur[pid].get("remote_id") or "", group_ids=[int(x) for x in a["ids"]])
            else:
                p = panel_row(pid)
                ibl = inbounds(p, fresh=True)
                rem = remote_clients(p, fresh=False).get(email)
                if not rem:
                    raise XErr("کاربر در پنل واقعی پیدا نشد")
                current = sorted({int(x) for x in (rem.get("ibs") or [rem.get("inbound")]) if str(x).isdigit()})
                _apply_client_inbounds(p, pid, email, sorted(int(x) for x in a["ids"]), ibl, current, rem,
                                       local if pid == primary else None)
            _mp_set_resources(email, pid, a["rtype"], a["ids"])
            with db() as c:
                c.execute("""INSERT INTO client_panel_bindings(email,panel_id,remote_id,status,error,synced_at,created_at)
                             VALUES(?,?,'','synced','',?,?) ON CONFLICT(email,panel_id) DO UPDATE SET
                             status='synced', error='', synced_at=excluded.synced_at""",
                          (email, pid, int(time.time()), int(time.time())))
            _snap_dirty(pid)
            results.append(dict(panel_id=pid, action="updated", ok=True))
            _sync_diagnostic("client_resource_update", email, {"panel_id": pid, "client": email,
                "resource_type": a["rtype"], "resource_ids": a["ids"], "action": "updated", "verified": True},
                ok=True, actor=(u or {}).get("name", "system"))
        except Exception as e:
            with db() as c:
                c.execute("UPDATE client_panel_bindings SET status='error', error=?, synced_at=? WHERE email=? AND panel_id=?",
                          (str(e)[:300], int(time.time()), email, pid))
            results.append(dict(panel_id=pid, action="update", ok=False, error=str(e)[:700]))
            _sync_diagnostic("client_resource_update_failed", email, {"panel_id": pid, "client": email,
                "resource_type": a.get("rtype"), "resource_ids": a.get("ids"), "action": "update", "error": str(e)[:500]},
                ok=False, actor=(u or {}).get("name", "system"))
    # 4) primary panel (owns the subscription row) must stay on a panel the client still uses
    removed_primary = any(r["panel_id"] == primary and r["ok"] and r["action"] == "removed" for r in results)
    if primary and primary not in want and (removed_primary or primary not in cur):
        first = next(iter(want.values()))
        ids = [int(x) for x in first["ids"]] if first["rtype"] == "inbound" else []
        with db() as c:
            c.execute("UPDATE clients SET panel_id=?, inbound=?, inbounds=? WHERE email=?",
                      (first["panel_id"], ids[0] if ids else 0, json.dumps(ids), email))
    failed = [r for r in results if not r["ok"]]
    audit("client_assignments", email, not failed, f"{len(results)} changes; failed={len(failed)}")
    report = dict(ok=not failed, results=results,
                  panels=[dict(panel_id=pid, rtype=a["rtype"], ids=a["ids"]) for pid, a in want.items()])
    return report, None, 200


@app.get("/api/clients/<email>/assignments")
@auth()
def client_assignments_get(email):
    u = session["u"]
    with db() as c:
        row = c.execute("SELECT * FROM clients WHERE email=?", (email,)).fetchone()
    if not row or (u["role"] != "owner" and int(row["admin_id"] or 0) != int(u["id"])):
        return jsonify(error="پیدا نشد"), 404
    cur = _mp_current(email, dict(row))
    out = []
    for pid, v in sorted(cur.items()):
        p = panel_row(pid)
        if not p or not v["ids"]:
            continue
        out.append(dict(panel_id=pid, ptype=str(p.get("ptype") or "xui"), rtype=v["rtype"], ids=v["ids"]))
    return jsonify(panels=out)


@app.put("/api/clients/<email>/assignments")
@auth()
def client_assignments_put(email):
    u = session["u"]
    if u["role"] != "owner" and not has_perm("edit_clients"):
        return deny("edit_clients")
    with db() as c:
        row = c.execute("SELECT admin_id FROM clients WHERE email=?", (email,)).fetchone()
    if not row or (u["role"] != "owner" and int(row["admin_id"] or 0) != int(u["id"])):
        return jsonify(error="پیدا نشد"), 404
    d = request.get_json(silent=True) or {}
    try:
        desired = _mp_norm_assigns(d.get("assignments"))
    except ValueError:
        return jsonify(error="هر پنل فقط یک نوع منبع (Inbound یا Group) می‌تواند داشته باشد"), 400
    report, err, code = _mp_apply(email, desired, u)
    if err:
        return jsonify(error=err), code
    return jsonify(report)


_MERGE = dict(running=False, again=False, done=0, total=0, ok=0, errors=[], skipped=[])
_merge_lock = threading.Lock()


def _mp_merge_all():
    """Give every user of every panel every enabled inbound/group on every panel (add only)."""
    boss = dict(role="owner", name="merge", id=0)
    with db() as c:
        pids = [r["id"] for r in c.execute("SELECT id FROM panels ORDER BY id").fetchall()]
        names = {r["email"].casefold(): r["email"] for r in c.execute("SELECT email FROM clients").fetchall()}
    panels, bad = [], {}
    for pid in pids:
        p = panel_row(pid)
        if not p or not int(p.get("enabled", 1)):
            continue
        pg = str(p.get("ptype") or "xui").lower() == "pasarguard"
        try:
            prov = _providers.get_provider(_decrypted_panel(pid))
            ids = [r["rid"] for r in prov.list_resources(fresh=True)[0] if r["enabled"]]
            users = [u["username"] for u in prov.list_users()] if pg else list(remote_clients(p, fresh=True))
        except Exception as e:
            _MERGE["errors"].append(f"پنل «{p['name']}»: {str(e)[:300]}")
            continue
        panels.append((p, "group" if pg else "inbound", ids))
        for n in users:
            names.setdefault(n.casefold(), n)
    _MERGE["total"] = len(names)
    for name in names.values():
        try:
            with db() as c:
                row = c.execute("SELECT * FROM clients WHERE email=?", (name,)).fetchone()
            if not row and _mp_register_external(name):
                with db() as c:
                    row = c.execute("SELECT * FROM clients WHERE email=?", (name,)).fetchone()
            if not row:
                raise XErr("ثبت کاربر ممکن نشد")
            aid = int(row["admin_id"] or 0)
            allowed = _admin_allowed_raw(aid) if aid else None
            for attempt in (1, 2):
                given, live = [], {}
                for p, rtype, ids in panels:
                    pid = p["id"]
                    if rtype == "group" and _pg_name_error(name):
                        note = f"«{name}» روی «{p['name']}» ساخته نشد: {_pg_name_error(name)}"
                        if attempt == 1 and note not in _MERGE["skipped"]:
                            _MERGE["skipped"].append(note)
                        continue
                    use = [x for x in ids if x not in bad.get(pid, ())
                           and (allowed is None or f"{pid}:{'g' if rtype == 'group' else ''}{x}" in allowed)]
                    if rtype == "inbound":      # never detach what the user already has
                        rem = remote_clients(p, fresh=False).get(name) or {}
                        live[pid] = [str(x) for x in rem.get("ibs") or []]
                        if use or live[pid]:
                            use = use + [x for x in live[pid] if x not in use]
                    if use:
                        given.append(dict(panel_id=pid, rtype=rtype, ids=use))
                report, err, _ = _mp_apply(name, _mp_bulk_desired(_mp_current(name, dict(row)), given, "add"), boss)
                if err:
                    raise XErr(err)
                failed = [r for r in report["results"] if not r["ok"]]
                retry = False
                for r in failed:
                    p = panel_row(r["panel_id"])
                    if attempt == 1 and "attach" in r.get("error", "") and p:
                        got = {str(x) for x in (remote_clients(p, fresh=True).get(name) or {}).get("ibs") or []}
                        want = next((g["ids"] for g in given if g["panel_id"] == p["id"]), [])
                        broken = set(want) - got
                        if got and broken:
                            bad.setdefault(p["id"], set()).update(broken)
                            _MERGE["skipped"].append(f"پنل «{p['name']}» اینباند {', '.join(sorted(broken, key=int))}: {r['error']}")
                            retry = True
                if not retry:
                    break
            if failed:
                raise XErr("; ".join(f"پنل {r['panel_id']}: {r.get('error', '')}" for r in failed))
            _MERGE["ok"] += 1
        except Exception as e:
            _MERGE["errors"].append(f"{name}: {str(e)[:300]}")
        _MERGE["done"] += 1


def _mp_merge_worker():
    while True:
        _MERGE.update(done=0, total=0, ok=0, errors=[], skipped=[])
        try:
            with app.test_request_context():
                _mp_merge_all()
        except Exception as e:
            log.exception("merge-all failed")
            _MERGE["errors"].append(str(e)[:300])
        with _merge_lock:
            if not _MERGE["again"]:
                _MERGE["running"] = False
                return
            _MERGE["again"] = False


def _mp_merge_start():
    """Start one merge job; never queue an accidental second full merge."""
    with _merge_lock:
        if _MERGE["running"]:
            return False
        _MERGE.update(running=True, again=False, done=0, total=0, ok=0,
                      errors=[], skipped=[])
    try:
        threading.Thread(target=_mp_merge_worker, name="ampanel-merge", daemon=True).start()
    except Exception:
        with _merge_lock:
            _MERGE["running"] = False
        raise
    return True


@app.route("/api/clients/merge-all", methods=["GET", "POST"])
@auth()
def clients_merge_all():
    if session["u"]["role"] != "owner":
        return jsonify(error="فقط مالک"), 403
    if request.method == "POST":
        if not _mp_merge_start():
            return jsonify(error="عملیات یکی‌سازی در حال اجرا است", **_MERGE), 409
        return jsonify(_MERGE), 202
    with _merge_lock:
        return jsonify(dict(_MERGE))


@app.post("/api/clients/bulk-assignments")
@auth()
def clients_bulk_assignments():
    u = session["u"]
    if u["role"] != "owner" and not has_perm("edit_clients"):
        return deny("edit_clients")
    d = request.get_json(silent=True) or {}
    action = str(d.get("action") or "").lower()
    if action not in ("add", "remove", "replace"):
        return jsonify(error="عملیات نامعتبر است (add / remove / replace)"), 400
    try:
        given = _mp_norm_assigns(d.get("assignments"))
    except ValueError:
        return jsonify(error="هر پنل فقط یک نوع منبع می‌تواند داشته باشد"), 400
    if not given:
        return jsonify(error="حداقل یک پنل با Inbound یا Group انتخاب کنید"), 400
    items = d.get("clients") if isinstance(d.get("clients"), list) else []
    if not items or len(items) > 5000:
        return jsonify(error="لیست کاربران نامعتبر است"), 400
    if limit_of("max_bulk_size") and len(items) > limit_of("max_bulk_size"):
        return deny("max_bulk_size", f"در هر عملیات گروهی حداکثر {limit_of('max_bulk_size')} کاربر مجاز است")
    updated, rejected, seen = 0, [], set()
    for it in items:
        email = str((it or {}).get("email") or "").strip() if isinstance(it, dict) else ""
        if not email or email in seen:
            continue
        seen.add(email)
        try:
            with db() as c:
                row = c.execute("SELECT * FROM clients WHERE email=?", (email,)).fetchone()
            if not row and u["role"] == "owner" and action != "remove" and _mp_register_external(email):
                with db() as c:
                    row = c.execute("SELECT * FROM clients WHERE email=?", (email,)).fetchone()
            if not row:
                raise XErr("کاربر پیدا نشد")
            if u["role"] != "owner" and int(row["admin_id"] or 0) != int(u["id"]):
                raise XErr("دسترسی به این کاربر ندارید")
            desired = _mp_bulk_desired(_mp_current(email, dict(row)), given, action)
            report, err, _code = _mp_apply(email, desired, u)
            if err:
                raise XErr(err)
            if not report["ok"]:
                raise XErr("; ".join(f"پنل {r['panel_id']}: {r.get('error', '')}" for r in report["results"] if not r["ok"]))
            updated += 1
        except Exception as e:
            rejected.append(dict(email=email, error=str(e)[:300]))
    audit("clients_bulk_assignments", str(updated), not rejected, f"action={action}; rejected={len(rejected)}")
    return jsonify(ok=1 if not rejected else 0, updated=updated, rejected=rejected)


@app.post("/api/clients/bulk-inbounds")
@auth()
def clients_bulk_inbounds():
    """Add/remove/replace inbound associations for selected clients on their owning panels."""
    d = request.get_json(silent=True) or {}
    action = str(d.get("action") or "").lower()
    raw_ids = d.get("inbounds") if isinstance(d.get("inbounds"), list) else []
    try:
        wanted = sorted({int(x) for x in raw_ids if int(x) > 0})
    except (TypeError, ValueError):
        return jsonify(error="شناسه اینباند نامعتبر است"), 400
    if action not in ("add", "remove", "replace") or not wanted:
        return jsonify(error="عملیات و حداقل یک اینباند را انتخاب کنید"), 400
    items = d.get("clients") if isinstance(d.get("clients"), list) else []
    if not items or len(items) > 5000:
        return jsonify(error="لیست کاربران نامعتبر است"), 400
    if limit_of("max_bulk_size") and len(items) > limit_of("max_bulk_size"):
        return deny("max_bulk_size", f"در هر عملیات گروهی حداکثر {limit_of('max_bulk_size')} کاربر مجاز است")
    actor = session["u"]
    results, rejected = [], []
    seen = set()
    _bc = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        email = str(item.get("email") or "").strip()
        pid = int(num(item.get("panel_id"), 0, 0, 10**9))
        if not email or not pid or (email, pid) in seen:
            continue
        seen.add((email, pid))
        try:
            p = panel_row(pid)
            if not p:
                raise XErr("پنل کاربر پیدا نشد")
            with db() as c:
                local = c.execute("SELECT * FROM clients WHERE email=? AND panel_id=?", (email, pid)).fetchone()
            if local and actor["role"] == "admin" and int(local["admin_id"] or 0) != int(actor["id"]):
                raise XErr("دسترسی به این کاربر ندارید")
            if not local and actor["role"] != "owner":
                raise XErr("ویرایش اینباند کاربران خارجی فقط برای مالک مجاز است")
            if pid not in _bc:       # یک دریافت کامل برای هر پنل، نه به‌ازای هر کاربر
                _bc[pid] = (inbounds(p, fresh=True), remote_clients(p, fresh=False))
            _ibl, _rem = _bc[pid]
            available = {int(i["id"]): i for i in _ibl if str(i.get("id", "")).isdigit()}
            invalid = sorted(set(wanted) - set(available))
            if invalid:
                raise XErr("اینباند نامعتبر برای این پنل: " + ",".join(map(str, invalid)))
            if actor["role"] != "owner" and action in ("add", "replace"):
                denied = [b for b in wanted if not admin_allows(actor["id"], pid, b)]
                if denied:
                    raise XErr("به اینباند " + ",".join(map(str, denied)) + " دسترسی ندارید")
            remote = _rem.get(email)
            if not remote:
                raise XErr("کاربر در پنل واقعی پیدا نشد")
            current = sorted({int(x) for x in (remote.get("ibs") or [remote.get("inbound")]) if str(x).isdigit()})
            if action == "add":
                desired = sorted(set(current) | set(wanted))
            elif action == "remove":
                desired = sorted(set(current) - set(wanted))
            else:
                desired = wanted[:]
            if not desired:
                raise XErr("هر کاربر باید حداقل به یک اینباند متصل باشد")
            _apply_client_inbounds(p, pid, email, desired, _ibl, current, remote, local)
            results.append({"email": email, "panel_id": pid, "inbounds": desired})
        except Exception as e:
            log.exception("bulk inbound update failed for %s on panel %s", email, pid)
            rejected.append({"email": email, "panel_id": pid, "error": str(e)[:300]})
    audit("clients_bulk_inbounds", str(len(results)), len(results) == len(items),
          f"action={action}; rejected={len(rejected)}")
    return jsonify(ok=1 if not rejected else 0, updated=len(results), rejected=rejected, results=results)


@app.post("/api/clients/bulk-coef")
@auth()
def clients_bulk_coef():
    d = request.get_json(silent=True) or {}
    try:
        coef = float(d.get("coef"))
    except (TypeError, ValueError):
        return jsonify(error="ضریب نامعتبر است"), 400
    if not math.isfinite(coef) or coef <= 0 or coef > 1000:
        return jsonify(error="ضریب باید بیشتر از صفر و حداکثر ۱۰۰۰ باشد"), 400
    items = d.get("clients") if isinstance(d.get("clients"), list) else []
    if not items or len(items) > 5000:
        return jsonify(error="لیست کاربران خالی است یا از سقف ۵۰۰۰ کاربر بیشتر است"), 400
    if limit_of("max_bulk_size") and len(items) > limit_of("max_bulk_size"):
        return deny("max_bulk_size", f"در هر عملیات گروهی حداکثر {limit_of('max_bulk_size')} کاربر مجاز است")
    actor = session["u"]
    targets, seen = [], set()
    for item in items:
        if not isinstance(item, dict):
            continue
        email = str(item.get("email") or "").strip()
        pid = int(num(item.get("panel_id"), 0, 0, 10**9))
        if email and pid and (email, pid) not in seen:
            seen.add((email, pid))
            targets.append((email, pid))
    if not targets:
        return jsonify(error="کاربر معتبر پیدا نشد"), 400

    updated, rejected = [], []
    _rc = {}            # یک دریافت کامل برای هر پنل (قبلاً به‌ازای هر کاربر کل پنل دوباره دانلود می‌شد)
    for email, pid in targets:
        try:
            p = panel_row(pid)
            if not p:
                raise XErr("پنل کاربر پیدا نشد")
            with db() as c:
                local = c.execute("SELECT * FROM clients WHERE email=? AND panel_id=?", (email, pid)).fetchone()
                ext = c.execute("SELECT base_volume FROM external_client_coefficients WHERE panel_id=? AND email=?",
                                (pid, email)).fetchone()
            if pid not in _rc:
                _rc[pid] = remote_clients(p, fresh=True)
            remote_client = _rc[pid].get(email)
            if not remote_client:
                raise XErr("کاربر در پنل واقعی پیدا نشد")

            if local:
                if actor["role"] == "admin" and int(local["admin_id"] or 0) != int(actor["id"]):
                    raise XErr("دسترسی به این کاربر ندارید")
                base_gb = float(local["volume"] or 0)
                inbound_id = int(local["inbound"] or remote_client["inbound"])
            else:
                if actor["role"] != "owner":
                    raise XErr("تغییر ضریب کاربران خارجی فقط برای مالک مجاز است")
                base_gb = float(ext["base_volume"]) if ext else float(remote_client["total"] or 0) / GB
                inbound_id = int(remote_client["inbound"])

            # Keep coefficient math identical to single-client edits and creation:
            # always derive the effective quota from the preserved base volume.
            target_bytes = _effective_quota_bytes(base_gb, coef)
            target_gb = target_bytes / GB if target_bytes else 0
            push_client(p, email, inbound_id, totalGB=target_bytes)
            _live = _live_client_total(p, email, inbound_id)
            actual_bytes = int(_live or 0)
            if _live is None or actual_bytes != target_bytes:
                raise XErr(f"پنل حجم جدید را تأیید نکرد؛ درخواستی {target_gb:.4f}GB، ثبت‌شده {actual_bytes / GB:.4f}GB")

            with db() as c:
                if local:
                    c.execute("UPDATE clients SET coef=? WHERE email=? AND panel_id=?", (coef, email, pid))
                else:
                    c.execute("""INSERT INTO external_client_coefficients(panel_id,email,base_volume,coef,updated_at)
                                 VALUES(?,?,?,?,?) ON CONFLICT(panel_id,email) DO UPDATE SET
                                 base_volume=excluded.base_volume,coef=excluded.coef,updated_at=excluded.updated_at""",
                              (pid, email, base_gb, coef, int(time.time())))
            updated.append({"email": email, "panel_id": pid, "base_volume": base_gb,
                            "volume": target_gb, "coef": coef, "external": not bool(local)})
            _snap_dirty(pid)
        except Exception as e:
            log.exception("bulk coefficient failed for %s on panel %s", email, pid)
            rejected.append({"email": email, "panel_id": pid, "error": str(e)[:300]})
    audit("clients_bulk_coef", str(len(updated)), len(updated) == len(targets),
          f"coef={coef}; rejected={len(rejected)}")
    return jsonify(ok=1 if len(updated) == len(targets) else 0, updated=len(updated),
                   rejected=rejected, results=updated, coef=coef, requested=len(targets))


@app.put("/api/clients/<email>")
@auth()
def clients_edit(email):
    d = g.get("body_override") or request.get_json(silent=True) or {}
    actor = session["u"]
    with db() as c:
        r = c.execute("SELECT * FROM clients WHERE email=?", (email,)).fetchone()
    if actor["role"] != "owner" and (not r or r["admin_id"] != actor["id"]):
        return jsonify(error="پیدا نشد"), 404
    if r:
        p, rows = panel_row(r["panel_id"]), [dict(x) for x in _group(r)]
        if not p:
            return jsonify(error="پنلِ این کاربر دیگر وجود ندارد"), 404
    else:
        p = resolve_panel(d.get("panel"))
        if not p:
            return jsonify(error="پنل را انتخاب کنید"), 400
        try:
            remote = remote_clients(p)
        except XErr as e:
            return jsonify(error=f"خطا: {e}"), 502
        s = remote.get(email)
        if not s:
            return jsonify(error="کاربر در 3x-ui پیدا نشد"), 404
        vol0 = num(d.get("volume"), s["total"] / GB, 0, 1e7)
        rows = [dict(email=email, admin_id=0, inbound=s["inbound"], uid=s["uid"], volume=vol0,
                     expiry=int(s["expiryTime"] or 0), panel_id=p["id"], inbounds=json.dumps(_email_inbounds(p, email) or [s["inbound"]]),
                     sub_id=s["subId"], sub_token=secrets.token_urlsafe(16))]
    vol = num(d.get("volume"), rows[0]["volume"], 0, 1e7)
    try:
        coef = float(d.get("coef", rows[0].get("coef", 1)))
    except (TypeError, ValueError):
        return jsonify(error="ضریب نامعتبر است"), 400
    if not math.isfinite(coef) or coef <= 0 or coef > 1000:
        return jsonify(error="ضریب باید بیشتر از صفر و حداکثر ۱۰۰۰ باشد"), 400
    if actor["role"] == "admin" and r:
        with db() as c:
            ar = c.execute("SELECT coef,can_set_client_coef,volume FROM admins WHERE id=? AND active=1", (actor["id"],)).fetchone()
        if not ar:
            return jsonify(error="حساب ادمین فعال نیست"), 403
        if not bool(ar["can_set_client_coef"]):
            coef = float(ar["coef"] or 1)
        if d.get("enable") in (True, 1) and float(ar["volume"] or 0) <= 1e-9:
            return jsonify(error="اعتبار ادمین صفر است؛ فعال‌سازی کاربر مجاز نیست"), 403
    # An admin without a per-client coefficient gives its own coefficient to every client it receives.
    if actor["role"] == "owner" and r and "admin_id" in d:
        _tgt = int(num(d.get("admin_id"), 0, 0, 2_000_000_000))
        if _tgt and _tgt != int(r["admin_id"] or 0):
            with db() as c:
                _ta = c.execute("SELECT coef,can_set_client_coef FROM admins WHERE id=?", (_tgt,)).fetchone()
            if _ta and not bool(_ta["can_set_client_coef"]):
                coef = float(_ta["coef"] or 1)
    # Do not send quota fields for status-only edits. In particular, a toggle
    # request contains only {enable: ...}; recalculating totalGB from stale/local
    # metadata can silently reset an existing 3x-ui quota to unlimited (0).
    if actor["role"] != "owner":
        old_vol = float(rows[0].get("volume") or 0)
        vol_changed = "volume" in d and abs(vol - old_vol) > 1e-9
        if vol_changed and not has_perm("edit_volume"):
            return deny("edit_volume", "تغییر حجم برای حساب شما مجاز نیست")
        days_changed, new_days = False, 0
        if d.get("days") not in (None, ""):
            new_days = int(num(d["days"], 0, 0, 36500))
            old_exp = int(rows[0].get("expiry") or 0)
            old_days = (max(0, -(-(old_exp - int(time.time() * 1000)) // 86400000)) if old_exp > 0
                        else (abs(old_exp) // 86400000 if old_exp < 0 else 0))
            days_changed = new_days != old_days or bool(d.get("start_after_first_use")) != (old_exp < 0)
        if days_changed and not has_perm("edit_expiry"):
            return deny("edit_expiry", "تغییر یا تمدید انقضا برای حساب شما مجاز نیست")
        err = _quota_policy_error(vol, new_days, vol_changed=vol_changed, days_changed=days_changed)
        if err:
            return deny(err[1], err[0])
        if d.get("enable") in (True, False, 0, 1) and not has_perm("toggle_clients"):
            try:
                cur_enable = (remote_clients(p, fresh=False).get(email) or {}).get("enable", None)
            except XErr:
                cur_enable = None
            if cur_enable is None or bool(d["enable"]) != bool(cur_enable):
                return deny("toggle_clients", "فعال/غیرفعال کردن کاربر برای حساب شما مجاز نیست")
    ch = {}
    if "volume" in d or "coef" in d or (actor["role"] == "owner" and "admin_id" in d):
        # The DB volume is the original/base quota. Apply the coefficient to
        # the real 3x-ui quota, not merely to AMPanel metadata.
        target_gb = (vol / coef) if vol > 0 else 0
        target_bytes = _effective_quota_bytes(vol, coef)
        ch["totalGB"] = target_bytes
    exp = None
    if d.get("days") not in (None, ""):
        days = int(num(d["days"], 0, 0, 36500))
        exp = int((time.time() + days * 86400) * 1000) if days else 0
        if exp and d.get("start_after_first_use"):
            exp = -int(days * 86400 * 1000)
        ch["expiryTime"] = exp
    _ex = _extras_from(d)
    if actor["role"] != "owner" and not has_perm("edit_advanced"):
        for _k in _ADVANCED_FIELDS:
            _ex.pop(_k, None)
    ch.update(_ex)
    transfer_requested = actor["role"] == "owner" and "admin_id" in d
    old_admin_id = int(r["admin_id"] or 0) if r else 0
    new_admin_id = old_admin_id
    new_admin_name = ""
    if transfer_requested:
        new_admin_id = int(num(d.get("admin_id"), -1, -1, 2_000_000_000))
        if new_admin_id < 0:
            return jsonify(error="ادمین انتخاب‌شده نامعتبر است"), 400
        if new_admin_id:
            with db() as c:
                target_admin = c.execute("""SELECT username,active,max_clients,
                    (SELECT COUNT(*) FROM clients WHERE admin_id=a.id) n FROM admins a WHERE id=?""", (new_admin_id,)).fetchone()
            if not target_admin or not target_admin["active"]:
                return jsonify(error="ادمین انتخاب‌شده وجود ندارد یا غیرفعال است"), 400
            moved_count = sum(1 for x in rows if int(x["admin_id"] or 0) != new_admin_id)
            if target_admin["max_clients"] and target_admin["n"] + moved_count > target_admin["max_clients"]:
                return jsonify(error="سقف تعداد کاربران ادمین مقصد پر شده است"), 400
            new_admin_name = str(target_admin["username"])
        ch["group"] = new_admin_name
    elif r and old_admin_id > 0:
        with db() as c:
            owner_admin = c.execute("SELECT username FROM admins WHERE id=?", (old_admin_id,)).fetchone()
        if owner_admin:
            ch["group"] = str(owner_admin["username"])
    if d.get("enable") in (True, False, 0, 1):
        ch["enable"] = bool(d["enable"])
    admin_changed = transfer_requested and new_admin_id != old_admin_id
    pending = False
    for x in rows:
        if str(p.get("ptype") or "xui").lower() == "pasarguard":
            try:
                binding = next((b for b in _mp_bound_panels(x["email"]) if b["panel_id"] == p["id"]), {})
                prov = PM.provider(p["id"])
                status = ("active" if ch["enable"] else "disabled") if "enable" in ch else None
                if any(k in ch for k in ("totalGB","expiryTime","comment","enable")):
                    if prov.update_user(x["email"], binding.get("remote_id",""), quota_bytes=ch.get("totalGB"),
                                        expire_ms=ch.get("expiryTime"), status=status, note=ch.get("comment")) is False:
                        raise _providers.PanelProviderError("ویرایش کاربر تأیید نشد")
                _mp_binding_status(x["email"], p["id"], "synced", "")
            except _providers.PanelProviderError as exc:
                return jsonify(error=str(exc)), 502
            continue
        if push_client(p, x["email"], x["inbound"], **ch) == "pending":
            pending = True          # پنل دیر جواب داد؛ درخواست رسیده و در پس‌زمینه پیگیری می‌شود
            continue
        if "totalGB" in ch:
            found, actual = _created_client_state(p, x["email"], x["inbound"], modern(p))   # one small read, never a full download
            if found and int(actual) != int(ch["totalGB"]):
                requested_gb = ch["totalGB"] / GB
                raise XErr(f"پنل حجم جدید را تأیید نکرد؛ درخواستی {requested_gb:.4f}GB، ثبت‌شده {int(actual) / GB:.4f}GB")
        if ch:
            _mp_binding_status(x["email"], p["id"], "synced", "")     # clears an older "last sync failed"
    with _usage_account_lock:
        with db() as c:
            for x in rows:
                target_aid = new_admin_id if transfer_requested else int(x["admin_id"] or 0)
                target_group = new_admin_name if transfer_requested else (str(x.get("group_name") or "") if isinstance(x, dict) else "")
                c.execute("""INSERT INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id,inbounds,sub_id,sub_token,group_name)
                             VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(email) DO UPDATE SET
                             admin_id=excluded.admin_id,group_name=excluded.group_name,volume=excluded.volume,coef=excluded.coef,expiry=excluded.expiry""",
                          (x["email"], target_aid, x["inbound"], x["uid"], vol, coef,
                           exp if exp is not None else x["expiry"], x["panel_id"], x["inbounds"], x["sub_id"], x["sub_token"], target_group))
                if transfer_requested:
                    c.execute("INSERT INTO client_admin_history(email,old_admin_id,new_admin_id,changed_at,changed_by) VALUES(?,?,?,?,?)",
                              (x["email"], old_admin_id, new_admin_id, int(time.time()), str(actor.get("name") or "owner")))
            if transfer_requested and new_admin_id:
                ensure_admin_group_mapping(c, new_admin_id, p["id"], new_admin_name)
                c.execute("UPDATE panel_admin_groups SET sync_status='synced',updated_at=? WHERE admin_id=? AND panel_id=?",
                          (int(time.time()), new_admin_id, p["id"]))
        if admin_changed:
            touched = set()
            for x in rows:
                try:
                    _transfer_client_billing(int(x["panel_id"] or 0), x["email"], int(x["admin_id"] or 0), new_admin_id, touched)
                except Exception:
                    log.exception("transfer billing failed email=%s", x["email"])
    if admin_changed:
        for aid_ in sorted(touched):
            try:
                _reconcile_admin_credit_clients(aid_)
            except Exception:
                log.exception("credit reconcile after transfer failed admin=%s", aid_)
    audit("client_admin_transfer" if transfer_requested else "client_edit",
          f"{email}: admin {old_admin_id} -> {new_admin_id}" if transfer_requested else f"{email}: quota updated" + (" (pending on panel)" if pending else ""))
    mp_results = []
    if r is not None:
        mp = _mp_fanout(email, exclude_pid=int(r["panel_id"] or 0),
                        quota_bytes=ch.get("totalGB"), expire_ms=ch.get("expiryTime"),
                        enabled=ch.get("enable") if "enable" in ch else None)
        mp_results = [dict(panel_id=k, ok=v["ok"], error=v.get("error", "")) for k, v in mp.items()]
    result = dict(ok=1, volume=vol, effective_volume=(vol / coef if vol > 0 else 0), coef=coef,
                  admin_id=(new_admin_id if transfer_requested else old_admin_id),
                  enable=(bool(d["enable"]) if d.get("enable") in (True, False, 0, 1) else None),
                  panels=mp_results)
    failed_panels = [x for x in mp_results if not x["ok"]]
    if ch.get("enable") is False and not pending:
        with db() as c:
            for x in rows:
                confirmed = {p["id"]} | {r["panel_id"] for r in mp_results if r["ok"]}
                for pid in confirmed:
                    c.execute("DELETE FROM admin_credit_disabled_clients WHERE email=? AND panel_id=?", (x["email"], pid))
    if failed_panels:
        result["sync_errors"] = len(failed_panels)
    if pending:
        result["pending"] = True
    return jsonify(result)


def _group(r):
    # A custom upstream subId is caller-chosen and is not proof of ownership.
    # Only the shared random token groups legacy rows from the same creation.
    key = r["sub_token"]
    if not key:
        return [r]
    with db() as c:
        return c.execute("SELECT * FROM clients WHERE sub_token=? AND panel_id=? AND COALESCE(admin_id,0)=?",
                         (key, r["panel_id"], int(r["admin_id"] or 0))).fetchall()


def _delete_on_panel(pid, email, ib=0, uid="", remote_id=""):
    """Delete one user from one panel (3x-ui or PasarGuard). False = it was not there."""
    p = panel_row(pid)
    if not p:
        return False
    if str(p.get("ptype") or "xui").strip().lower() == "pasarguard":
        prov = _providers.get_provider(_decrypted_panel(pid))
        found = prov.get_user(email, remote_id)
        if not found:
            return False
        prov.delete_user(found.get("username") or email, found.get("remote_id") or "")
    else:
        remote = remote_clients(p)
        name = email if email in remote else next((x for x in remote if x.casefold() == email.casefold()), None)
        if name is None:
            return False
        s = remote[name]
        _del_client_remote(p, name, ib or s["inbound"], uid or s["uid"])
    IBC.pop(pid, None); CLC.pop(pid, None); _snap_dirty(pid)
    return True


def _panels_listing(email):
    """Panel ids whose last snapshot contains this user name."""
    with db() as c:
        pids = [r["id"] for r in c.execute("SELECT id FROM panels ORDER BY id")]
    key = email.casefold()
    return [pid for pid in pids
            if any(str(x).casefold() == key for x in ((SYNC.ensure(pid) or {}).get("clients") or {}))]


@app.delete("/api/clients/<email>")
@auth()
def clients_del(email):
    u = session["u"]
    with db() as c:
        r = c.execute("SELECT * FROM clients WHERE email=?", (email,)).fetchone()
    owner = u["role"] == "owner"
    if r and u["role"] == "admin" and r["admin_id"] != u["id"]:
        return jsonify(error="پیدا نشد"), 404
    if not r and not owner:
        return jsonify(error="پیدا نشد"), 404

    bound = {b["panel_id"]: b["remote_id"] for b in _mp_bound_panels(email)}
    primary = int(r["panel_id"] or 0) if r else 0
    targets = set(bound)
    # A user name is one identity across panels: remove it from every panel that still lists it,
    # not only from the panels registered in client_panel_bindings (admins included).
    speculative = set()
    if owner:
        try:
            targets.update(_panels_listing(email))
        except Exception as e:
            log.warning("panel listing for delete of %s failed: %s", email, str(e)[:200])
        # Panels whose snapshot has never completed cannot tell us whether the user is there: look live.
        with db() as c:
            all_pids = [x["id"] for x in c.execute("SELECT id FROM panels")]
        for _pid in all_pids:
            if _pid in targets:
                continue
            _snap = SYNC.get(_pid)
            if not _snap or not _snap.get("last_sync"):
                speculative.add(_pid)
        targets.update(speculative)
        if owner:                      # the owner's list shows one row per name across all panels
            hint = int(num(request.args.get("panel")))
            if hint:
                targets.add(hint)
            if not r and not targets - {hint}:
                with db() as c:        # snapshots may be cold: look on every panel
                    targets.update(x["id"] for x in c.execute("SELECT id FROM panels"))
    targets.discard(primary)

    # The primary panel goes first: if it fails, nothing is removed and the record stays.
    deleted = 0
    if primary:
        try:
            deleted += _delete_on_panel(primary, email, r["inbound"], r["uid"], bound.get(primary, ""))
        except _providers.PanelProviderError as e:
            return jsonify(error=str(e)), 502
        except XErr as e:
            return jsonify(error=str(e)), 502

    results = []
    for pid in sorted(targets):
        name = (panel_row(pid) or {}).get("name", str(pid))
        try:
            found = _delete_on_panel(pid, email, remote_id=bound.get(pid, ""))
            deleted += found
            if found or pid in bound:
                results.append(dict(panel_id=pid, name=name, ok=True, error=""))
        except Exception as e:
            log.warning("delete %s on panel %s failed: %s", email, pid, str(e)[:200])
            if pid in speculative and pid not in bound:
                continue          # only a guess that the user is there; an unreachable panel is not an error
            results.append(dict(panel_id=pid, name=name, ok=False, error=str(e)[:200]))
    failed = [x for x in results if not x["ok"]]

    if r and failed:
        # Keep the registration and failed bindings so a retry can finish cleanly.
        # Never settle/refund traffic for a subscription still present on a panel.
        for item in failed:
            _mp_binding_status(email, item["panel_id"], "error", item.get("error",""))
        audit("client_delete_partial", email, ok=False)
        return jsonify(error="حذف بعضی پنل‌ها ناموفق بود؛ ثبت کاربر برای تلاش مجدد حفظ شد",
                       partial=True, panels=results, sync_errors=len(failed)), 502

    if r:
        refunded_aid = int(r["admin_id"] or 0)
        with db() as c:
            if refunded_aid:
                _refund_client_usage(c, refunded_aid, email, f"حذف کاربر {email}")
            c.execute("DELETE FROM clients WHERE email=?", (email,))
            for t in ("client_panel_bindings", "client_resource_bindings", "client_usage_snapshots"):
                try:
                    c.execute(f"DELETE FROM {t} WHERE email=?", (email,))
                except sqlite3.OperationalError:
                    pass
        audit("client_delete", email)
    else:
        if not deleted:
            if failed:
                return jsonify(error=f"{failed[0]['name']}: {failed[0]['error']}"), 502
            return jsonify(error="کاربر در هیچ پنلی پیدا نشد"), 404
        audit("client_delete_external", email)
    out = dict(ok=1, panels=results)
    if failed:
        out["sync_errors"] = len(failed)
    return jsonify(out)


# ---------- سازگاری 3x-ui: رباتی که AMPanel را «مثل 3x-ui» صدا می‌زند ----------
# مسیرها/قالب پاسخ مثل 3x-ui است ({success,msg,obj}) ولی همه‌چیز از همان منطق AMPanel می‌گذرد
# (ضریب، سهمیهٔ ادمین، مجوزها، ثبت در دیتابیس و لینک ساب خود پنل).
def _xr(ok, msg="", obj=None):
    return jsonify(success=bool(ok), msg=msg or "", obj=obj)


def _xbody():
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        d = request.form.to_dict() if request.form else {}
    return d


def _xclient_from_settings(d):
    st = d.get("settings")
    if isinstance(st, str):
        try:
            st = json.loads(st or "{}")
        except ValueError:
            st = {}
    cl = (st or {}).get("clients") if isinstance(st, dict) else None
    return cl[0] if isinstance(cl, list) and cl and isinstance(cl[0], dict) else {}


def _xexp_to_days(exp):
    """expiryTime 3x-ui (ms؛ منفی = شمارش از اولین استفاده) → (days, start_after_first_use)."""
    try:
        exp = int(float(exp or 0))
    except (TypeError, ValueError):
        return 0, False
    if exp > 0:
        return max(1, -(-(exp - int(time.time() * 1000)) // 86400000)), False
    if exp < 0:
        return max(1, -(-(-exp) // 86400000)), True
    return 0, False


def _xpanel():
    arg = request.args.get("panel") or request.headers.get("X-Panel")
    return resolve_panel(arg) if arg else first_panel()


def _xcall(view, body, *args):
    """اجرای handler اصلی AMPanel با بدنهٔ ترجمه‌شده؛ خروجی (ok, data, status)."""
    g.body_override = body
    try:
        resp = app.make_response(view(*args))
    except XErr as e:
        return False, {"error": str(e)}, 502
    finally:
        g.body_override = None
    data = resp.get_json(silent=True) or {}
    return resp.status_code < 400 and not data.get("error"), data, resp.status_code


def _xcreate(client, inbound_ids):
    email = str(client.get("email") or "").strip()
    if not email:
        return _xr(False, "email الزامی است")
    p = _xpanel()
    if not p:
        return _xr(False, "پنل پیدا نشد"), 404
    d = {"name": email, "panel": p["id"], "inbounds": list(inbound_ids),
         "volume": float(client.get("totalGB") or 0) / GB}
    days, first_use = _xexp_to_days(client.get("expiryTime"))
    d["days"] = days
    if first_use:
        d["start_after_first_use"] = True
    if client.get("enable") in (False, 0, "false", "False"):
        d["enable"] = False
    try:
        d["uuid"] = str(uuid.UUID(str(client.get("id") or "")))
    except ValueError:
        pass
    if re.fullmatch(r"[A-Za-z0-9_-]{4,64}", str(client.get("subId") or "")):
        d["sub_id"] = str(client["subId"])
    for src, dst in (("limitIp", "limit_ip"), ("tgId", "tg_id"), ("reset", "auto_renew_days"), ("comment", "comment")):
        if client.get(src) not in (None, ""):
            d[dst] = client[src]
    ok, data, _ = _xcall(clients_add, d)
    if not ok:
        return _xr(False, data.get("error") or "ساخت کاربر ناموفق بود")
    return _xr(True, "Client added", {"email": data.get("email"), "link": data.get("link"),
                                      "subId": client.get("subId") or "", "created": data.get("created")})


@app.post("/panel/api/clients/add")
@auth()
def xui_compat_clients_add():
    d = _xbody()
    cl = d.get("client") if isinstance(d.get("client"), dict) else d
    ids = d.get("inboundIds")
    if ids is None:
        ids = cl.get("inboundIds", d.get("inboundId"))
    ids = ids if isinstance(ids, list) else [ids]
    ids = [int(num(x)) for x in ids if int(num(x))]
    if not ids:
        return _xr(False, "inboundIds الزامی است")
    return _xcreate(cl, ids)


@app.post("/panel/api/inbounds/addClient")
@auth()
def xui_compat_inbound_add_client():
    d = _xbody()
    ib = int(num(d.get("id")))
    cl = _xclient_from_settings(d)
    if not ib or not cl:
        return _xr(False, "id و settings.clients الزامی است")
    return _xcreate(cl, [ib])


def _xupdate(email, cl):
    """3x-ui «جایگزینی کامل» است؛ فقط فیلدهایی که واقعاً تغییر کرده‌اند به منطق AMPanel می‌رسند
    (تا ضریب/انقضا با ارسال دوبارهٔ مقدار فعلی عوض نشود)."""
    p = _xpanel()
    with db() as c:
        row = c.execute("SELECT panel_id FROM clients WHERE email=?", (email,)).fetchone()
    p = panel_row(row["panel_id"]) if row else p
    if not p:
        return _xr(False, "پنل پیدا نشد")
    cur = {}
    try:
        cur = remote_clients(p).get(email) or {}
    except XErr:
        pass
    d = {"panel": p["id"]}
    if "totalGB" in cl and int(float(cl.get("totalGB") or 0)) != int(cur.get("total") or 0):
        d["volume"] = float(cl.get("totalGB") or 0) / GB
    if "expiryTime" in cl and int(float(cl.get("expiryTime") or 0)) != int(cur.get("expiryTime") or 0):
        d["days"], first_use = _xexp_to_days(cl.get("expiryTime"))
        if first_use:
            d["start_after_first_use"] = True
    if "enable" in cl:
        d["enable"] = cl.get("enable") not in (False, 0, "false", "False")
    for src, dst in (("limitIp", "limit_ip"), ("tgId", "tg_id"), ("comment", "comment")):
        if cl.get(src) not in (None, ""):
            d[dst] = cl[src]
    ok, data, _ = _xcall(clients_edit, d, email)
    return _xr(ok, "" if ok else (data.get("error") or "ویرایش ناموفق بود"), None)


@app.post("/panel/api/clients/update/<email>")
@auth()
def xui_compat_clients_update(email):
    d = _xbody()
    cl = d.get("client") if isinstance(d.get("client"), dict) else d
    return _xupdate(email, cl)


def _xemail_for_uuid(uid):
    with db() as c:
        r = c.execute("SELECT email FROM clients WHERE uid=?", (str(uid),)).fetchone()
    if r:
        return r["email"]
    p = _xpanel()
    if p and session["u"]["role"] == "owner":
        for em, s in remote_clients(p).items():
            if str(s.get("uid")) == str(uid):
                return em
    return None


@app.post("/panel/api/inbounds/updateClient/<uid>")
@auth()
def xui_compat_inbound_update_client(uid):
    cl = _xclient_from_settings(_xbody())
    email = str(cl.get("email") or "").strip() or _xemail_for_uuid(uid)
    if not email:
        return _xr(False, "کاربر پیدا نشد")
    return _xupdate(email, cl)


def _xdelete(email):
    if not email:
        return _xr(False, "کاربر پیدا نشد")
    ok, data, _ = _xcall(clients_del, None, email)
    return _xr(ok, "Client deleted" if ok else (data.get("error") or "حذف ناموفق بود"))


@app.post("/panel/api/clients/del/<email>")
@auth()
def xui_compat_clients_del(email):
    return _xdelete(email)


@app.post("/panel/api/inbounds/<int:ib>/delClientByEmail/<email>")
@auth()
def xui_compat_del_by_email(ib, email):
    return _xdelete(email)


@app.post("/panel/api/inbounds/<int:ib>/delClient/<uid>")
@auth()
def xui_compat_del_by_uuid(ib, uid):
    return _xdelete(_xemail_for_uuid(uid))


def _xvisible(p):
    """کلاینت‌های قابل‌دیدن برای هویت فعلی: مالک همه، ادمین فقط کاربران خودش."""
    allc = remote_clients(p)
    u = session["u"]
    if u["role"] == "owner":
        return allc
    with db() as c:
        mine = {r["email"] for r in c.execute("SELECT email FROM clients WHERE admin_id=?", (u["id"],)).fetchall()}
    return {k: v for k, v in allc.items() if k in mine}


def _xclient_obj(s):
    return {"id": s.get("uid", "") if has_perm("view_configs") else "", "email": s["email"],
            "subId": s.get("subId", "") if has_perm("view_sub_links") else "", "enable": bool(s.get("enable", True)),
            "totalGB": int(s.get("total") or 0), "expiryTime": int(s.get("expiryTime") or 0), "limitIp": 0,
            "tgId": s.get("tgId") or 0, "reset": 0, "up": int(s.get("up") or 0), "down": int(s.get("down") or 0),
            "inboundIds": s.get("ibs") or [], "comment": ""}


@app.get("/panel/api/clients/list")
@auth()
def xui_compat_clients_list():
    p = _xpanel()
    if not p:
        return _xr(True, "", [])
    return _xr(True, "", [_xclient_obj(s) for s in _xvisible(p).values()])


@app.get("/panel/api/clients/get/<email>")
@auth()
def xui_compat_clients_get(email):
    p = _xpanel()
    s = _xvisible(p).get(email) if p else None
    return _xr(True, "", _xclient_obj(s)) if s else _xr(False, "Client not found")


@app.get("/panel/api/inbounds/getClientTraffics/<email>")
@auth()
def xui_compat_client_traffics(email):
    p = _xpanel()
    s = _xvisible(p).get(email) if p else None
    if not s:
        return _xr(False, "Client not found")
    return _xr(True, "", {"id": s.get("inbound", 0), "inboundId": s.get("inbound", 0), "enable": bool(s.get("enable", True)),
                          "email": email, "up": int(s.get("up") or 0), "down": int(s.get("down") or 0),
                          "expiryTime": int(s.get("expiryTime") or 0), "total": int(s.get("total") or 0), "reset": 0})


# ---------- لینک کانفیگ و ساب: توسط خود AMPanel ساخته می‌شود (بدون نیاز به ساب 3x-ui) ----------
LINK_RE = re.compile(r"^(vless|vmess|trojan|ss|hysteria2?|hy2|tuic)://", re.I)
APP_UA = re.compile(r"v2ray|hiddify|streisand|shadowrocket|clash|mihomo|sing-?box|nekobox|nekoray|happ|v2box|"
                    r"foxray|karing|stash|surge|loon|quantumult|okhttp|dart|curl|wget|python|go-http", re.I)


def _j(v):
    if isinstance(v, str):
        try:
            v = json.loads(v or "{}")
        except ValueError:
            return {}
    return v if isinstance(v, dict) else {}


def _first(x):
    if isinstance(x, list):
        return x[0] if x else ""
    return x or ""


def _hdr_host(headers):
    if isinstance(headers, dict):
        for k, v in headers.items():
            if str(k).lower() == "host":
                return str(_first(v))
    return ""


def _q(params):
    return "&".join(f"{k}={quote(str(v), safe='')}" for k, v in params.items() if v not in (None, ""))


def _is_local_host(h):
    h = (h or "").lower().strip("[] ")
    return h in ("", "localhost", "0.0.0.0", "::", "::0", "::1") or h.startswith("127.")


def norm_host(v):
    v = str(v or "").strip()
    if not v:
        return ""
    return urlparse(v if "://" in v else "//" + v).hostname or ""


def _fmt_host(h):
    return f"[{h}]" if ":" in h and not h.startswith("[") else h


def _addr(p, ib):
    """آدرس سروری که داخل کانفیگ می‌نشیند."""
    ls = str(ib.get("listen") or "").strip()
    if ls and not _is_local_host(ls) and ls[0] not in "@/":
        return ls
    for cand in (p.get("host"), urlparse(p.get("sub_url") or "").hostname, urlparse(p.get("url") or "").hostname):
        if cand and not _is_local_host(cand):
            return cand
    return urlparse(public_base()).hostname or ""


def _stream(ib):
    """پارامترهای انتقال/امنیت اینباند → (prm برای vless/trojan/ss, ex برای vmess, streamSettings)."""
    st = _j(ib.get("streamSettings"))
    net = st.get("network") or "tcp"
    sec = st.get("security") or "none"
    prm = {"type": net}
    ex = {"type": "none", "host": "", "path": "", "authority": ""}
    if net == "tcp":
        h = _j(_j(st.get("tcpSettings")).get("header"))
        t = h.get("type") or "none"
        ex["type"] = t
        if t == "http":
            rq = _j(h.get("request"))
            path, host = _first(rq.get("path")) or "/", _hdr_host(rq.get("headers"))
            prm.update(headerType="http", path=path, host=host)
            ex.update(path=path, host=host)
    elif net == "kcp":
        k = _j(st.get("kcpSettings"))
        t = _j(k.get("header")).get("type") or "none"
        prm.update(headerType=t, seed=k.get("seed"))
        ex.update(type=t, path=k.get("seed") or "")
    elif net in ("ws", "httpupgrade", "xhttp", "splithttp"):
        s = _j(st.get(net + "Settings"))
        host = s.get("host") or _hdr_host(s.get("headers"))
        path = s.get("path") or "/"
        prm.update(path=path, host=host)
        if net in ("xhttp", "splithttp"):
            if s.get("mode"):
                prm["mode"] = s["mode"]
            if isinstance(s.get("extra"), dict) and s["extra"]:
                prm["extra"] = json.dumps(s["extra"], separators=(",", ":"), ensure_ascii=False)
        ex.update(path=path, host=host)
    elif net == "grpc":
        g = _j(st.get("grpcSettings"))
        prm.update(serviceName=g.get("serviceName"), authority=g.get("authority"))
        if g.get("multiMode"):
            prm["mode"] = "multi"
        ex.update(path=g.get("serviceName") or "", authority=g.get("authority") or "",
                  type="multi" if g.get("multiMode") else "gun")
    if sec == "tls":
        t = _j(st.get("tlsSettings"))
        ts = _j(t.get("settings"))
        al = t.get("alpn")
        prm.update(security="tls", sni=t.get("serverName"), alpn=",".join(al) if isinstance(al, list) else (al or ""),
                   fp=ts.get("fingerprint"))
        if ts.get("allowInsecure"):
            prm["allowInsecure"] = 1
    elif sec == "reality":
        r = _j(st.get("realitySettings"))
        rs = _j(r.get("settings"))

        def _lst(v):
            if isinstance(v, str):
                v = [x.strip() for x in v.split(",") if x.strip()]
            return v if isinstance(v, list) else []
        names = [x for x in _lst(r.get("serverNames")) if x]
        sids = [x for x in _lst(r.get("shortIds")) if x] or _lst(r.get("shortIds"))
        tgt = str(r.get("target") or r.get("dest") or "")
        sni = (names[0] if names else "") or (rs.get("serverName") or "") or tgt.rsplit(":", 1)[0]
        prm.update(security="reality", pbk=rs.get("publicKey") or r.get("publicKey"),
                   fp=rs.get("fingerprint") or "chrome", sni=sni, sid=_first(sids),
                   spx=rs.get("spiderX"), pqv=rs.get("mldsa65Verify"))
    else:
        prm["security"] = "none"
    return prm, ex, st


def _remark(ib, email, extra=""):
    return subformat.build_remark(_setting_get("sub_remark_model", ""), ib.get("remark"), email, extra)


def _one_link(ib, cl, host, port, prm, ex, remark):
    proto = str(ib.get("protocol") or "").lower()
    hp = f"{_fmt_host(str(host))}:{port}"
    tag = quote(remark, safe="")
    sec = prm.get("security")
    if proto == "vless":
        uid = cl.get("id")
        if not uid:
            return None
        q = dict(prm)
        q["encryption"] = _j(ib.get("settings")).get("encryption") or "none"
        if cl.get("flow") and q.get("type") == "tcp" and sec in ("tls", "reality"):
            q["flow"] = cl["flow"]
        return f"vless://{uid}@{hp}?{_q(q)}#{tag}"
    if proto == "vmess":
        uid = cl.get("id")
        if not uid:
            return None
        o = {"v": "2", "ps": remark, "add": str(host), "port": int(port), "id": uid, "aid": 0,
             "scy": cl.get("security") or "auto", "net": prm.get("type", "tcp"), "type": ex["type"],
             "host": ex["host"], "path": ex["path"], "tls": "tls" if sec == "tls" else "none"}
        if ex.get("authority"):
            o["authority"] = ex["authority"]
        if sec == "tls":
            o.update(sni=prm.get("sni") or "", alpn=prm.get("alpn") or "", fp=prm.get("fp") or "")
        return "vmess://" + base64.b64encode(json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode()).decode()
    if proto == "trojan":
        pw = cl.get("password")
        if not pw:
            return None
        return f"trojan://{quote(str(pw), safe='')}@{hp}?{_q(prm)}#{tag}"
    if proto == "shadowsocks":
        s = _j(ib.get("settings"))
        method, pw = cl.get("method") or s.get("method") or "", cl.get("password")
        if not method or not pw:
            return None
        encp = f"{method}:{s.get('password')}:{pw}" if method.startswith("2") else f"{method}:{pw}"
        return f"ss://{base64.b64encode(encp.encode()).decode()}@{hp}?{_q(prm)}#{tag}"
    return None


def _inbound_links(p, ib, cl, email):
    prm, ex, st = _stream(ib)
    port, host = ib.get("port"), _addr(p, ib)
    eps = [e for e in (st.get("externalProxy") or []) if isinstance(e, dict)] if isinstance(st.get("externalProxy"), list) else []
    if not eps:
        l = _one_link(ib, cl, host, port, prm, ex, _remark(ib, email))
        return [l] if l else []
    out = []
    for ep in eps:
        q = dict(prm)
        ft = ep.get("forceTls") or "same"
        if ft == "none":
            for k in ("sni", "alpn", "fp", "allowInsecure", "pbk", "sid", "spx"):
                q.pop(k, None)
            q["security"] = "none"
        elif ft == "tls" and q.get("security") != "tls":
            q["security"] = "tls"
        l = _one_link(ib, cl, ep.get("dest") or host, ep.get("port") or port, q, ex, _remark(ib, email, ep.get("remark")))
        if l:
            out.append(l)
    return out


def _email_inbounds(p, email):
    """همه‌ی اینباندهایی که این کاربر در آن‌ها عضو است."""
    ids = []
    for i in inbounds(p, fresh=True):
        if any(c.get("email") == email for c in _settings_clients(i)):
            try:
                ids.append(int(i["id"]))
            except (TypeError, ValueError, KeyError):
                pass
    if not ids:
        try:
            for s in (clist(p) if modern(p) else []):
                if s.get("email") == email:
                    ids = [int(x) for x in (s.get("inbounds") or []) if str(x).isdigit()]
        except XErr:
            pass
    return sorted(set(ids))


UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def _int_ids(v):
    out = set()
    for b in (v or []):
        try:
            out.add(int(b))
        except (TypeError, ValueError):
            pass
    return out


def build_links(p, rows, ibs=None, report=None):
    """از روی تنظیمات «زنده‌ی» اینباندهای 3x-ui لینک کانفیگ هر کاربر را می‌سازد.
    لیست اینباندها فقط از دیتابیس نمی‌آید (آن یک عکسِ لحظه‌ی ساخت است)؛ هر اینباندی که کاربر
    الان در 3x-ui عضوش است هم اضافه می‌شود، مثل ساب خود پنل اصلی."""
    ibs = ibs if ibs is not None else inbounds(p)
    by_id, member = {}, {}
    for i in ibs:
        try:
            iid = int(i.get("id"))
        except (TypeError, ValueError):
            continue
        by_id[iid] = i
        for c in _settings_clients(i):
            if c.get("email"):
                member.setdefault(c["email"], set()).add(iid)
    cache = {}

    def panel_rec(email):
        if "m" not in cache:
            cache["m"] = {}
            try:
                if modern(p):
                    cache["m"] = {s["email"]: s for s in clist(p) if s.get("email")}
            except XErr:
                pass
        return cache["m"].get(email)

    def note(x, b, ib, status):
        if report is not None:
            report.append(dict(email=x["email"], inbound=b, remark=(ib or {}).get("remark", ""),
                               protocol=(ib or {}).get("protocol", ""), port=(ib or {}).get("port"),
                               status=status))

    links = []
    for x in rows:
        try:
            ids = _int_ids(json.loads(x.get("inbounds") or "[]"))
        except (ValueError, TypeError):
            ids = set()
        if not ids and x.get("inbound"):
            ids = _int_ids([x["inbound"]])
        db_ids = set(ids)
        ids |= member.get(x["email"], set())
        rec = panel_rec(x["email"])
        if rec:
            ids |= _int_ids(rec.get("inbounds"))
        for b in sorted(ids):
            ib = by_id.get(b)
            src = "" if b in db_ids else " (از وضعیت زنده‌ی 3x-ui)"
            if not ib:
                note(x, b, None, "این اینباند دیگر در 3x-ui وجود ندارد")
                continue
            if ib.get("enable", True) is False:
                note(x, b, ib, "اینباند در 3x-ui غیرفعال است")
                continue
            cl = next((c for c in _settings_clients(ib) if c.get("email") == x["email"]), None)
            how = "کاربر در تنظیمات اینباند"
            if cl is None:
                cl = dict((rec or {}).get("raw") or {})
                cid = cl.get("id")
                if not (isinstance(cid, str) and UUID_RE.match(cid)):
                    cl["id"] = cl.get("uuid") or x.get("uid")
                how = "کاربر فقط در لیست کلاینت‌های 3x-ui"
            got = _inbound_links(p, ib, cl, x["email"])
            for l in got:
                if l not in links:
                    links.append(l)
            note(x, b, ib, (f"✓ {len(got)} لینک — {how}{src}" if got else
                            "لینک ساخته نشد: پروتکل پشتیبانی‌نشده یا UUID/رمز کاربر پیدا نشد"))
    return links


def _sub_path_id(row):
    """Prefer the upstream Sanaei/3x-ui subId for public subscription URLs."""
    return str(row.get("sub_id") or row.get("sub_token") or "").strip()


def _sub_ctx(token):
    token = (token or "")[:64]
    if not token:
        return None
    with db() as c:
        # Prefer upstream Sanaei/3x-ui subId; retain legacy-token fallback.
        matches = c.execute("SELECT * FROM clients WHERE sub_id=?", (token,)).fetchall()
        if matches:
            panel_ids = {int(x["panel_id"] or 0) for x in matches}
            owner_ids = {int(x["admin_id"] or 0) for x in matches}
            if len(panel_ids) != 1 or len(owner_ids) != 1:
                return None
            r = matches[0]
            rows = [dict(x) for x in matches]
        else:
            r = c.execute("SELECT * FROM clients WHERE sub_token=?", (token,)).fetchone()
            if not r:
                return None
            rows = [dict(x) for x in c.execute("SELECT * FROM clients WHERE sub_token=? AND panel_id=? AND COALESCE(admin_id,0)=?",
                                               (token, r["panel_id"], int(r["admin_id"] or 0)))]
    p = panel_row(r["panel_id"])
    return (p, rows) if p else None


def _mp_client_panels(email, primary_pid=None):
    """Decrypted panel dicts for every bound panel of a client (primary first)."""
    pids = []
    for b in _mp_bound_panels(email):
        pids.append(b["panel_id"])
    if primary_pid is not None and primary_pid not in pids:
        pids.insert(0, int(primary_pid))
    out = []
    for pid in pids:
        p = panel_row(pid)
        if p:
            out.append(p)
    return out


def _mp_usage_from_snapshots(email):
    """panel_id -> usage info from the background snapshots (no network on read).

    Works uniformly for 3x-ui and PasarGuard panels because both feed the same
    PanelSync pipeline (``_panel_fetch`` / ``_pg_panel_fetch``).  Panels without
    a snapshot (never synced / removed) are reported as unreachable.
    """
    out = {}
    for p in _mp_client_panels(email):
        pid = p["id"]
        snap = SYNC.get(pid)
        if not snap:
            continue                      # no snapshot yet: the caller falls back to a live read
        cl = (snap.get("clients") or {}).get(str(email).casefold()) or {}
        used = int(max(0, num(cl.get("up"), 0) + num(cl.get("down"), 0)))
        out[pid] = dict(name=p["name"], ptype=str(p.get("ptype") or "xui"),
                        reachable=snap.get("status") in ("connected", "degraded"),
                        status=snap.get("status"), used=used,
                        total=int(max(0, num(cl.get("total"), 0))),
                        enabled=bool(cl.get("enable", True)),
                        expire_ms=int(num(cl.get("expiryTime"), 0)),
                        synced_at=int(snap.get("last_sync") or 0),
                        error=str(snap.get("error") or "")[:200])
    return out


def _sub_info(p, rows):
    """Aggregated subscription info across EVERY panel the client is attached to.

    Usage is summed per panel (each panel reports its own counters); the customer
    sees one shared volume/expiry from AMPanel.  A disconnected panel degrades
    the response (panel_ok stays true while at least one panel answers) and the
    error is recorded per panel — configs from the healthy panels still serve.
    """
    email = rows[0]["email"]
    panels = {p["id"]: p}
    for bp in _mp_client_panels(email, primary_pid=p["id"]):
        panels[bp["id"]] = bp
    usage = _mp_usage_from_snapshots(email)
    up = down = bought = 0.0
    exps, enabled, sid, uid, tg = [], True, "", "", ""
    panel_errors = []
    any_reachable = False
    for pid, bp in panels.items():
        x = rows[0]
        u = usage.get(pid) or {}
        s_tg = ""
        s_used = u.get("used")
        if s_used is None:
            # no background snapshot yet: fall back to one small panel read before
            # declaring the panel unreachable (fresh panels legitimately have no snapshot)
            try:
                if str(bp.get("ptype") or "xui").strip().lower() == "pasarguard":
                    dp = _decrypted_panel(bp["id"])
                    prov = _providers.get_provider(dp)
                    bnd = next((x for x in _mp_bound_panels(email) if x["panel_id"] == bp["id"]), {})
                    nu = prov.get_user(email, bnd.get("remote_id") or "") or {}
                    s_used = int(max(0, num(nu.get("used"), 0)))
                    s_total = int(max(0, num(nu.get("total"), 0)))
                    s_enabled = bool(nu.get("enabled", True))
                    s_exp = int(num(nu.get("expire_ms"), 0))
                    reachable = True
                else:
                    s = (remote_clients(bp, fresh=False) or {}).get(email) or {}
                    s_used = int(max(0, num(s.get("up"), 0) + num(s.get("down"), 0)))
                    s_total = int(max(0, num(s.get("total"), 0)))
                    s_enabled = bool(s.get("enable", True))
                    s_exp = int(num(s.get("expiryTime"), 0))
                    s_tg = s.get("tgId")                                    # {{TELEGRAM_ID}} برای هدر announce
                    reachable = True
            except (XErr, _providers.PanelProviderError):
                s_used, s_total, s_enabled, s_exp, reachable = 0, 0, True, 0, False
        else:
            s_total = u.get("total") or 0
            s_enabled = u.get("enabled", True)
            s_exp = u.get("expire_ms") or 0
            reachable = bool(u.get("reachable"))
        if reachable:
            any_reachable = True
        else:
            panel_errors.append(dict(panel_id=pid, name=bp["name"], error=u.get("error") or "پنل در دسترس نیست"))
        coef_x = _coef_or_1(x.get("coef"))
        quota_x, _ = _display_quota_used(x.get("volume") or 0, coef_x, 0, s_total)
        up += s_used * coef_x
        exps.append(max(int(s_exp or x["expiry"] or 0), 0))
        bought = max(bought, max(0.0, quota_x))
        p_off = not int(bp.get("enabled", 1) if bp.get("enabled") is not None else 1)
        enabled = enabled and (s_enabled if (reachable and not p_off) else True)
        sid = sid or x.get("sub_id") or ""
        uid = uid or x.get("uid") or ""
        _ = down, tg
    tg = str(s_tg or "")                                  # رگرسیون: tgId برای {{TELEGRAM_ID}} برگشت (رفتار v14)
    down = 0.0
    exp = 0 if (not exps or 0 in exps) else max(exps) // 1000
    used = up / GB
    expired = exp > 0 and exp < time.time()
    exhausted = bought > 0 and used >= bought
    cfg = _sub_cfg()
    title = _sub_tokens(cfg["title"], email, uid, sid, tg).strip()
    announce = _sub_tokens(cfg["announce"] or SUB_ANNOUNCE, email, uid, sid, tg).strip()
    names = [bp["name"] for bp in panels.values()]
    return dict(email=email, sub_id=sid, panel=" + ".join(names[:3]) + ("…" if len(names) > 3 else ""),
                panels=[dict(panel_id=pid, name=bp["name"], ptype=str(bp.get("ptype") or "xui"))
                        for pid, bp in panels.items()],
                panel_errors=panel_errors, volume=bought, up=up, down=down, used=used,
                expiry=exp, enable=enabled, expired=expired, exhausted=exhausted,
                panel_ok=any_reachable, title=title, announce=announce)


def _parse_upstream(content):
    t = content.decode(errors="ignore").strip()
    if t and "://" not in t.splitlines()[0]:
        try:
            t = base64.b64decode(t + "=" * (-len(t) % 4)).decode(errors="ignore")
        except Exception:
            pass
    return [l.strip() for l in t.splitlines() if LINK_RE.match(l.strip())]


def _fetch_sub_content(p, sid):
    """پشتیبان: اگر ساب 3x-ui تنظیم شده باشد و لینک‌سازی داخلی چیزی نداد."""
    if not p or not p.get("sub_url") or not sid:
        return None, 404, "ساب 3x-ui تنظیم نیست"
    bad = netguard.check_url(p["sub_url"])
    if bad:
        return None, 502, "آدرس ساب مجاز نیست: " + bad
    try:
        up = requests.get(p["sub_url"] + quote(sid, safe=""), timeout=(5, 15), verify=bool(p.get("verify")),
                          allow_redirects=False,
                          headers={"User-Agent": _sub_opts()["external_ua"] or subformat.DEFAULT_EXTERNAL_UA})
    except requests.RequestException as e:
        return None, 502, f"خطای شبکه: {type(e).__name__}"
    if up.status_code != 200:
        return None, 502, f"3x-ui پاسخ {up.status_code} داد"
    return up.content, 200, None


UPC = {}

# Last known-good generated links for each 3x-ui client.  Unlike the short
# upstream-subscription cache above, this also covers panels whose configs are
# generated locally from inbound settings.  It is consulted ONLY after a live
# panel read fails; a successful live read (including an empty result) always
# wins so deleted/disabled configs are not kept serving.
_SUB_LINK_CACHE = {}
_SUB_LINK_CACHE_TTL = 300


def _sub_link_cache_key(panel, email):
    return (int(panel["id"]), str(email or "").casefold())


def _sub_link_cache_get(panel, email):
    key = _sub_link_cache_key(panel, email)
    item = _SUB_LINK_CACHE.get(key)
    if not item:
        return []
    saved_at, links = item
    if time.time() - saved_at > _SUB_LINK_CACHE_TTL:
        _SUB_LINK_CACHE.pop(key, None)
        return []
    return list(links)


def _sub_link_cache_put(panel, email, links):
    key = _sub_link_cache_key(panel, email)
    if links:
        _SUB_LINK_CACHE[key] = (time.time(), list(links))
    else:
        _SUB_LINK_CACHE.pop(key, None)


def _upstream_links(p, sid):
    """لینک‌های خود ساب 3x-ui (۲۰ ثانیه کش) — دقیقاً همان چیزی که پنل اصلی می‌دهد."""
    k = (p["id"], sid)
    t, d = UPC.get(k, (0, None))
    if d is not None and time.time() - t < 20:
        return d
    content, _, err = _fetch_sub_content(p, sid)
    if err:
        log.warning("upstream sub failed for %s: %s", sid, err)
        return d or []          # آخرین نسخه‌ی خوب، حتی اگر کهنه باشد
    d = _parse_upstream(content)
    if d:
        UPC[k] = (time.time(), d)
    return d


def _sub_links(p, rows, info):
    """Aggregated config links from EVERY panel the client is attached to.

    3x-ui panels: upstream subscription content first, then internal link
    building.  PasarGuard panels: the user's own subscription body fetched via
    the provider (the PasarGuard URL itself is NEVER exposed to the user).
    Exact duplicates and same-identity configs (scheme+host+port+secret) are
    merged; a failing panel is skipped and noted in info["panel_errors"].
    """
    email = rows[0]["email"]
    panels = []
    for bp in _mp_client_panels(email, primary_pid=p["id"]):
        panels.append(bp)
    errors = list(info.get("panel_errors") or [])
    links = []
    seen_exact = set()
    seen_identity = set()

    def add(lst):
        for l in lst or []:
            l = str(l or "").strip()
            if not l or l in seen_exact:
                continue
            seen_exact.add(l)
            try:
                pl = _parse_link(l)
                ident = (pl["scheme"], pl["host"], pl["port"], pl["user"]) if pl else None
            except Exception:
                ident = None
            if ident and ident in seen_identity:
                continue
            if ident:
                seen_identity.add(ident)
            links.append(l)

    for bp in panels:
        if not int(bp.get("enabled", 1) if bp.get("enabled") is not None else 1):
            continue                      # پنل توسط مالک خاموش شده: کانفیگ‌هایش در ساب نیست
        ptype = str(bp.get("ptype") or "xui").strip().lower()
        try:
            if ptype == "pasarguard":
                dp = _decrypted_panel(bp["id"])
                prov = _providers.get_provider(dp)
                b = next((x for x in _mp_bound_panels(email) if x["panel_id"] == bp["id"]), {})
                got = prov.config_links(email, b.get("remote_id") or "",
                                        sub_token=b.get("remote_sub_token") or "")
                if not got:
                    log.warning("pasarguard panel %s returned no configs for %s (binding status=%s)",
                                bp["id"], email, b.get("status"))
                add(got)
                continue
            if bp.get("sub_url") and info.get("sub_id"):
                up = _upstream_links(bp, info["sub_id"])
                if up:
                    add(up)
                    continue
            got = []
            live_failed = False
            for attempt in (0, 1):
                try:
                    got = build_links(bp, rows)
                    live_failed = False
                    break
                except XErr as e:
                    live_failed = True
                    log.warning("build_links failed panel=%s (attempt %s): %s", bp["id"], attempt + 1, e)
                    if attempt == 0:
                        _clear(bp)
                except Exception:
                    live_failed = True
                    log.exception("build_links crashed panel=%s", bp["id"])
                    break
            if not live_failed:
                # A successful live response is authoritative, even when it
                # contains no configs; never resurrect a removed remote client.
                _sub_link_cache_put(bp, email, got)
            elif not got:
                # Preserve the last working 3x-ui config during a temporary
                # outage so another healthy provider can still serve the user.
                got = _sub_link_cache_get(bp, email)
                if got:
                    log.warning("serving cached subscription links for unavailable panel=%s email=%s",
                                bp["id"], email)
            if not got and not live_failed and bp.get("sub_url") and info.get("sub_id"):
                content, _, err = _fetch_sub_content(bp, info["sub_id"])
                if not err:
                    got = _parse_upstream(content)
                    _sub_link_cache_put(bp, email, got)
            add(got)
        except Exception as e:
            log.warning("panel %s links unavailable: %s", bp["id"], str(e)[:160])
            if not any(x.get("panel_id") == bp["id"] for x in errors):
                errors.append(dict(panel_id=bp["id"], name=bp["name"], error=str(e)[:200]))
    info["panel_errors"] = errors
    return links


def _no_links(info):
    # اگر خودِ پنل در دسترس نبود 503 می‌دهیم تا برنامه‌ی VPN کانفیگ‌های قبلی را نگه دارد (خطای «بدون کانفیگ» نشود)
    if not info.get("panel_ok"):
        return Response("panel unreachable", status=503, mimetype="text/plain", headers={"Retry-After": "30"})
    return Response("no configs", status=404, mimetype="text/plain")


def _qr_data(link):
    try:
        import qrcode
        buf = io.BytesIO()
        qrcode.make(link).save(buf, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    except ImportError:
        return "https://api.qrserver.com/v1/create-qr-code/?size=300x300&data=" + quote(link, safe="")


def _wants_html():
    a = request.args
    if a.get("raw") or a.get("plain") or a.get("b64"):
        return False
    if a.get("html"):
        return True
    ua, acc = request.headers.get("User-Agent", ""), request.headers.get("Accept", "")
    return ua.startswith("Mozilla") and "text/html" in acc and not APP_UA.search(ua)


def _sub_values(info, opts, tz, inbound=""):
    return subformat.build_values(inbound=inbound, email=info["email"], sub_id=info.get("sub_id"),
                                  total_gb=info["volume"], used_gb=info["used"], expiry=info["expiry"], tz=tz)


def _sub_deliver(links, info, opts=None):
    """Final list of links for the subscription body.

    * remark template: applied to every link (usage tokens only on the first link, identity tokens per setting)
    * dummy node: usage/remark info goes on a separate SOCKS entry at the top; an expired / depleted
      subscription then returns ONLY that status entry
    Returns [] when there is nothing to serve.
    """
    opts = opts or _sub_opts()
    tz = _panel_tz(opts)
    dummy = opts["dummy_node"]
    if dummy and (info["expired"] or info["exhausted"]):
        text = opts["expired_template"] if info["expired"] else opts["depleted_template"]
        return [subformat.dummy_link(subformat.render(text, _sub_values(info, opts, tz)))]
    if not links:
        return []
    tpl = opts["remark_template"]
    out = []
    for i, link in enumerate(links):
        if tpl:
            vals = _sub_values(info, opts, tz, inbound=subformat.inbound_part(subformat.get_remark(link), info["email"]))
            drop = subformat.pick_drop(first=(i == 0), dummy=dummy, show_identity=opts["show_identity"])
            rem = subformat.render(tpl, vals, drop)
            if rem:
                link = subformat.set_remark(link, rem)
        out.append(link)
    if dummy:
        text = subformat.render(tpl or subformat.DEFAULT_INFO_TEMPLATE, _sub_values(info, opts, tz))
        out.insert(0, subformat.dummy_link(text))
    return out


def _sub_response(links, info, token, opts=None):
    opts = opts or _sub_opts()
    body = "\n".join(links)
    a = request.args
    encode = False if a.get("plain") else (True if a.get("b64") else opts["encode"])   # ?plain / ?b64 override
    if encode:
        body = base64.b64encode(body.encode()).decode()
    r = Response(body, mimetype="text/plain")
    expire = subformat.display_expiry(info["expiry"], _panel_tz(opts), opts["month_end"])
    r.headers["Subscription-Userinfo"] = (f"upload={int(info['up'])}; download={int(info['down'])}; "
                                          f"total={int(info['volume'] * GB)}; expire={expire}")
    r.headers["Profile-Update-Interval"] = str(opts["update_interval"])
    r.headers["Profile-Title"] = "base64:" + base64.b64encode((info.get("title") or info["email"]).encode()).decode()
    if info.get("announce"):
        r.headers["Announce"] = "base64:" + base64.b64encode(info["announce"].encode()).decode()
    r.headers["Profile-Web-Page-Url"] = f"{sub_link(token)}?html=1"
    r.headers["Cache-Control"] = "no-store"
    return r


SUB_HTML = """<!doctype html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>اطلاعات سرویس</title>
<style>
:root{--bg:#eef3f9;--cd:#fff;--bd:#dde6f1;--tx:#0e1a2b;--mu:#64748b;--a:#2f6bff;--b:#12b5a6;--in:#f4f7fb;--ok:#16a34a;--wa:#d97706;--er:#e11d48}
@media(prefers-color-scheme:dark){:root{--bg:#070d19;--cd:#0f1a2d;--bd:#1c2b45;--tx:#e8eef9;--mu:#8696b0;--in:#0a1424}}
*{box-sizing:border-box;margin:0;font-family:Vazirmatn,"Segoe UI",Tahoma,sans-serif}
body{background:var(--bg);min-height:100vh;color:var(--tx);padding:20px}
.wrap{max-width:480px;margin:auto}
h1{font-size:20px;font-weight:800;display:flex;align-items:center;gap:10px;margin-bottom:14px}
h1 i{width:34px;height:34px;border-radius:10px;background:linear-gradient(135deg,var(--a),var(--b));display:grid;place-items:center;color:#fff;font-style:normal}
.card{background:var(--cd);border:1px solid var(--bd);border-radius:16px;padding:18px;margin-bottom:12px}
.email{font-family:monospace;font-size:14px;color:var(--mu);direction:ltr;text-align:left;word-break:break-all;margin-bottom:10px}
.stats{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:8px 0 14px}
.stat{background:var(--in);border-radius:12px;padding:10px}
.stat small{font-size:11px;color:var(--mu);display:block;margin-bottom:4px}
.stat b{font-size:16px}
.bar{height:8px;border-radius:9px;background:var(--bd);overflow:hidden;margin:6px 0}
.bar b{display:block;height:100%;border-radius:9px;background:linear-gradient(90deg,var(--a),var(--b))}
.bar b.wa{background:var(--wa)}.bar b.er{background:var(--er)}
.badge{display:inline-flex;gap:6px;align-items:center;padding:3px 10px;border-radius:99px;font-size:12.5px;font-weight:700}
.badge.ok{background:rgba(22,163,74,.13);color:var(--ok)}.badge.er{background:rgba(225,29,72,.12);color:var(--er)}.badge.off{background:rgba(100,116,139,.17);color:var(--mu)}
.linkbox{display:flex;gap:6px;margin-top:8px}
.linkbox input{flex:1;padding:10px;border:1px solid var(--bd);border-radius:10px;background:var(--in);color:var(--tx);font-family:monospace;font-size:12px;min-width:0;direction:ltr}
button{cursor:pointer;border:0;border-radius:10px;padding:10px 16px;font:inherit;font-weight:700;background:linear-gradient(135deg,var(--a),var(--b));color:#fff;white-space:nowrap}
button.c{background:var(--in);color:var(--tx);border:1px solid var(--bd)}
.qr{display:flex;flex-direction:column;align-items:center;gap:8px;margin:14px 0 4px}
.qr img{width:240px;height:240px;border-radius:12px;background:#fff;padding:8px;border:1px solid var(--bd)}
.mu{color:var(--mu);font-size:12px}
.err{background:rgba(225,29,72,.09);border:1px solid rgba(225,29,72,.3);color:var(--er);padding:14px;border-radius:12px;margin-bottom:12px;text-align:center}
.install{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:10px}
.install a{display:block;text-align:center;background:var(--in);border:1px solid var(--bd);padding:10px;border-radius:10px;color:var(--tx);text-decoration:none;font-size:13px;font-weight:700}
</style></head><body><div class="wrap">
<h1><i>⚡</i>اطلاعات سرویس شما</h1>
{{BODY}}
<div class="card">
  <p class="mu" style="margin-bottom:8px">برنامه‌های پیشنهادی:</p>
  <div class="install">
    <a href="https://v2rayng.com" target="_blank" rel="noopener">v2rayNG (اندروید)</a>
    <a href="https://streisand.app" target="_blank" rel="noopener">Streisand (iOS)</a>
    <a href="https://hiddify.com" target="_blank" rel="noopener">Hiddify (همه)</a>
    <a href="https://github.com/2dust/v2rayN" target="_blank" rel="noopener">v2rayN (ویندوز)</a>
  </div>
</div>
</div>
<script>
function cp(b){const i=b.previousElementSibling;i.select();const t=b.textContent;
 (navigator.clipboard?navigator.clipboard.writeText(i.value):Promise.reject()).catch(()=>document.execCommand('copy')).finally(()=>{b.textContent='کپی شد';setTimeout(()=>b.textContent=t,1500)})}
</script></body></html>"""


def _sub_template():
    """قالب سه‌بعدی صفحه‌ی ساب (کنار app.py). اگر نبود، صفحه‌ی ساده‌ی قبلی استفاده می‌شود."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sub_template.html"), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def _sub_error_page(msg, code):
    return SUB_HTML.replace("{{BODY}}", f'<div class="err">{_html.escape(msg)}</div>'), code


@app.get("/sub/<token>")
@app.get("/s/<token>")
def sub_page(token):
    """یک لینک برای همه: برنامه‌ی VPN محتوای ساب می‌گیرد، مرورگر صفحه‌ی زیبا."""
    if token == subdomain.PROBE_TOKEN:       # used by the subscription-domain verifier
        return Response(subdomain.PROBE_ANSWER, mimetype="text/plain", headers={"Cache-Control": "no-store"})
    limited = _sub_rate_limited()
    if limited is not None:
        return limited
    ctx = _sub_ctx(token)
    if not ctx:
        if _wants_html():
            return _sub_error_page("سرویس پیدا نشد یا حذف شده است.", 404)
        return Response("not found", status=404, mimetype="text/plain")
    p, rows = ctx
    info = _sub_info(p, rows)
    links = _sub_links(p, rows, info)
    if not _wants_html():
        opts = _sub_opts()
        final = _sub_deliver(links, info, opts)
        if not final:
            return _no_links(info)
        return _sub_response(final, info, token, opts)

    esc = _html.escape
    raw_url = sub_link(token)
    tpl = _sub_template()
    if tpl:
        onl = online_emails(p)
        total_bytes = max(0, int(info["volume"] * GB))
        used_bytes = max(0, int(info["used"] * GB))
        upload_bytes = max(0, int(info["up"]))
        download_bytes = max(0, int(info["down"]))
        onl = online_emails(p)
        online_state = None if onl is None else any(str(x["email"]).casefold() in {str(v).casefold() for v in onl} for x in rows)
        _bd = subbranding_admin.resolve(_setting_get, _sub_env_branding(), rows)
        title = str(rows[0].get("email") or _bd["brand"])
        data = dict(enabled=bool(info["enable"] and not info["expired"] and not info["exhausted"]),
                    isOnline=online_state, sId=info.get("sub_id") or "",
                    download=download_bytes, upload=upload_bytes, total=total_bytes, used=used_bytes,
                    remained=max(0, total_bytes-used_bytes) if total_bytes else 0,
                    downloadByte=download_bytes, uploadByte=upload_bytes, totalByte=total_bytes,
                    expire=int(info["expiry"]), lastOnline=None, email=info["email"], subUrl=raw_url,
                    subJsonUrl="", subClashUrl="", subTitle=info.get("title") or _bd["brand"], links=links,
                    emails=[str(x.get("email") or "") for x in rows], brand=_bd["brand"],
                    support=_bd["support"], telegram=_bd["telegram"], announce=info.get("announce") or "",
                    footer=_bd["footer"], showQr=_bd["show_qr"], palette=_bd["palette"])
        blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
        resp = Response(tpl.replace("/*__DATA__*/{}", blob, 1), mimetype="text/html")
        resp.headers["Cache-Control"] = "no-store"
        return resp
    pct = 0 if info["volume"] <= 0 else min(100, info["used"] / info["volume"] * 100)
    bar_cls = "er" if pct >= 90 else ("wa" if pct >= 70 else "")
    exp_disp = "نامحدود" if info["expiry"] == 0 else time.strftime("%Y/%m/%d", time.gmtime(info["expiry"]))
    if not info["enable"]:
        badge, status = "off", "غیرفعال"
    elif info["expired"]:
        badge, status = "er", "منقضی"
    elif info["exhausted"]:
        badge, status = "er", "اتمام حجم"
    else:
        badge, status = "ok", "فعال"
    vol_disp = "نامحدود" if info["volume"] <= 0 else f"{info['volume']:.2f} GB"
    left_disp = "نامحدود" if info["volume"] <= 0 else f"{max(info['volume'] - info['used'], 0):.2f} GB"
    body = f"""
<div class="card">
  <div class="email">{esc(info['email'])}</div>
  <span class="badge {badge}">{status}</span>
  <div class="stats">
    <div class="stat"><small>حجم خریداری‌شده</small><b>{vol_disp}</b></div>
    <div class="stat"><small>مصرف‌شده</small><b>{info['used']:.2f} GB</b></div>
    <div class="stat"><small>باقی‌مانده</small><b>{left_disp}</b></div>
    <div class="stat"><small>تاریخ انقضا</small><b>{exp_disp}</b></div>
  </div>
  <div class="bar"><b class="{bar_cls}" style="width:{pct:.0f}%"></b></div>
  <p class="mu" style="text-align:center">{pct:.0f}% مصرف شده</p>
</div>
<div class="card">
  <p style="font-weight:700;margin-bottom:6px">لینک ساب اختصاصی</p>
  <p class="mu">این لینک را در برنامه VPN وارد کنید (یا QR را اسکن کنید) تا سرویس اضافه و به‌روز شود.</p>
  <div class="linkbox"><input readonly value="{esc(raw_url)}" onclick="this.select()"><button onclick="cp(this)">کپی</button></div>
  <div class="qr"><img src="{esc(_qr_data(raw_url))}" alt="QR"></div>
</div>"""
    if links:
        items = "".join(f'<div class="linkbox" style="margin-bottom:6px"><input readonly value="{esc(l)}" '
                        f'onclick="this.select()"><button class="c" onclick="cp(this)">کپی</button></div>' for l in links[:20])
        body += f'<div class="card"><p style="font-weight:700;margin-bottom:8px">کانفیگ‌های مستقیم ({len(links)})</p>{items}</div>'
    else:
        body += '<div class="err">هنوز کانفیگی برای این سرویس ساخته نشد. با پشتیبانی تماس بگیرید.</div>'
    return SUB_HTML.replace("{{BODY}}", body)


@app.get("/raw/<token>")
def sub_raw(token):
    """همیشه محتوای خام (سازگاری با لینک‌های قبلی)."""
    limited = _sub_rate_limited()
    if limited is not None:
        return limited
    ctx = _sub_ctx(token)
    if not ctx:
        return Response("not found", status=404, mimetype="text/plain")
    p, rows = ctx
    info = _sub_info(p, rows)
    links = _sub_links(p, rows, info)
    opts = _sub_opts()
    final = _sub_deliver(links, info, opts)
    if not final:
        return _no_links(info)
    return _sub_response(final, info, token, opts)


def _adopt(email, panel_arg):
    """Import an existing 3x-ui client into AMPanel management without traffic weighting."""
    pid = int(num(panel_arg))
    p = panel_row(pid) if pid else first_panel()
    if not p:
        abort(404, "پنل پیدا نشد")
    s = remote_clients(p).get(email)
    if not s:
        abort(404, "کاربر در 3x-ui پیدا نشد")
    ibs = _email_inbounds(p, email) or [s["inbound"]]
    row = dict(email=email, admin_id=0, inbound=ibs[0], uid=s["uid"], volume=round((s["total"] or 0) / GB, 2),
               coef=1.0, expiry=int(s["expiryTime"] or 0), panel_id=p["id"], inbounds=json.dumps(ibs),
               sub_id=s["subId"], sub_token=secrets.token_urlsafe(16))
    try:
        with db() as c:
            c.execute("""INSERT INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id,inbounds,sub_id,sub_token)
                         VALUES(:email,:admin_id,:inbound,:uid,:volume,:coef,:expiry,:panel_id,:inbounds,:sub_id,:sub_token)""", row)
    except sqlite3.IntegrityError:
        with db() as c:
            return dict(c.execute("SELECT * FROM clients WHERE email=?", (email,)).fetchone())
    audit("client_adopt", f"{email} @ {p['name']}")
    return row


def _client_row_for(u, email, panel_arg):
    with db() as c:
        r = c.execute("SELECT * FROM clients WHERE email=?", (email,)).fetchone()
    if r:
        if u["role"] == "admin" and r["admin_id"] != u["id"]:
            return None
        return dict(r)
    if u["role"] != "owner":
        return None
    return _adopt(email, panel_arg)


def _wg_qr_svg(text):
    """QR of a WireGuard config as an inline SVG.

    Local only: the config contains a private key, so this never falls back to an
    external QR web service the way _qr_data() does for public subscription links.
    Returns None when the qrcode package is not installed.
    """
    try:
        import qrcode
        import qrcode.image.svg
    except ImportError:
        return None
    buf = io.BytesIO()
    qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, border=2).save(buf)
    return "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()


def _wg_configs_for(row, email):
    """WireGuard configs of one client on every 3x-ui WireGuard inbound it belongs to."""
    p = panel_row(row.get("panel_id")) if row.get("panel_id") else None
    if not p or str(p.get("ptype") or "xui").strip().lower() != "xui":
        return []
    try:
        ibs = inbounds(p)
    except Exception as e:
        log.warning("wireguard configs for %s: inbound list failed: %s", email, str(e)[:160])
        return []
    out = []
    for ib in ibs or []:
        if not wgconf.is_wireguard(ib):
            continue
        cl = next((c for c in wgconf.clients_of(ib) if c.get("email") == email), None)
        if cl is None:
            continue
        item = {"inbound_id": ib.get("id"), "remark": str(ib.get("remark") or ""),
                "port": ib.get("port"), "enabled": wgconf.client_enabled(ib, cl), "conf": None, "qr": None}
        if item["enabled"]:
            conf = wgconf.build_conf(ib, cl, _fmt_host(_addr(p, ib)), ib.get("port"))
            if conf:
                item["conf"] = conf
                item["qr"] = _wg_qr_svg(conf)
        out.append(item)
    return out


@app.get("/api/clients/<email>/sub")
@app.get("/api/clients/<email>/qr")
@auth()
def client_sub(email):
    r = _client_row_for(session["u"], email, request.args.get("panel"))
    if r is None:
        return jsonify(error="پیدا نشد"), 404
    base = sub_base()
    link = sub_link(_sub_path_id(r))
    return jsonify(ok=1, link=link, qr=_qr_data(link), email=email, local_warning=_is_local_base(base),
                   wireguard=_wg_configs_for(r, email))


@app.get("/api/clients/<email>/configs")
@auth()
def client_configs(email):
    r = _client_row_for(session["u"], email, request.args.get("panel"))
    if r is None:
        return jsonify(error="پیدا نشد"), 404
    ctx = _sub_ctx(_sub_path_id(r))
    if not ctx:
        return jsonify(email=email, configs=[], error="اطلاعات اشتراک پیدا نشد"), 404
    p, rows = ctx
    info = _sub_info(p, rows)
    links = _sub_links(p, rows, info)
    # Return real generated configuration links, never fabricated placeholders.
    return jsonify(email=email, configs=[{"name": f"Configuration {i+1}", "link": link} for i, link in enumerate(links)])


@app.get("/api/clients/<email>/usage")
@auth()
def client_usage_breakdown(email):
    """مصرف تفکیک‌شده + تجمیعی کاربر (داشبورد).

    مصرف هر پنل مستقل از اسنپ‌شات پس‌زمینه همان پنل می‌آید (۳x-ui و پاسارگارد
    هر دو به همان خط لوله می‌ریزند)؛ جمع مصرف با سهمیهٔ واقعی (پس از ضریب)
    مقایسه و حجم باقی‌ماندهٔ مشترک محاسبه می‌شود. تاریخچهٔ تجمیعی و هر پنل هم
    از client_usage_history برمی‌گردد.
    """
    r = _client_row_for(session["u"], email, None)
    if r is None:
        return jsonify(error="پیدا نشد"), 404
    panels = _mp_client_panels(email, primary_pid=int(r["panel_id"] or 0))
    usage = _mp_usage_from_snapshots(email)
    with db() as c:
        stored = {int(x["panel_id"]): dict(x) for x in c.execute(
            "SELECT * FROM client_usage_snapshots WHERE email=?", (email,)).fetchall()}
    coef = _coef_or_1(r["coef"])
    quota_bytes = _effective_quota_bytes(float(r["volume"] or 0), coef)
    used_sum = sum(int(u.get("used") or 0) for u in usage.values())
    reachable = any(u.get("reachable") for u in usage.values())
    errors = [dict(panel_id=pid, name=u.get("name"), error=u.get("error"))
              for pid, u in usage.items() if not u.get("reachable")]
    per_panel = []
    for p in panels:
        pid = int(p["id"])
        u = usage.get(pid) or {}
        s = stored.get(pid) or {}
        per_panel.append(dict(
            panel_id=pid, name=p["name"], ptype=str(p.get("ptype") or "xui"),
            used_bytes=int(u.get("used") or 0),
            total_bytes=int(u.get("total") or 0),
            enabled=bool(u.get("enabled", True)),
            expire_ms=int(u.get("expire_ms") or 0),
            reachable=bool(u.get("reachable")),
            status=str(u.get("status") or ""),
            error=str(u.get("error") or "")[:200],
            synced_at=int(u.get("synced_at") or 0),
            stored_used_bytes=int(s.get("used_bytes") or 0),
            stored_ts=int(s.get("snap_ts") or 0)))
    since = int(time.time()) - 86400                  # ۲۴ ساعت اخیر، شامل ردیف تجمیعی
    with db() as c:
        hist = [dict(ts=int(x["ts"]), panel_id=int(x["panel_id"]), used_bytes=int(x["used_bytes"]),
                     aggregate=bool(x["aggregate"]))
                for x in c.execute("""SELECT ts,panel_id,used_bytes,aggregate FROM client_usage_history
                                      WHERE email=? AND ts>=? ORDER BY ts LIMIT 500""", (email, since)).fetchall()]
    return jsonify(
        email=email,
        quota_bytes=int(quota_bytes),
        used_bytes=int(used_sum),
        remaining_bytes=max(0, int(quota_bytes) - int(used_sum)),
        exhausted=bool(quota_bytes > 0 and used_sum >= quota_bytes),
        reachable=reachable,
        panel_errors=errors,
        shared_mode=_mp_shared_mode(),
        panels=per_panel,
        history=hist)


@app.post("/api/clients/<email>/sub/reset")
@auth()
def client_sub_reset(email):
    d = request.get_json(silent=True) or {}
    r = _client_row_for(session["u"], email, d.get("panel"))
    if r is None:
        return jsonify(error="پیدا نشد"), 404
    if r.get("sub_id"):
        # Upstream Sanaei subId is stable; rotating it locally would break identity.
        tok = str(r["sub_id"])
    else:
        tok = secrets.token_urlsafe(16)
        with db() as c:
            if r["sub_token"]:
                c.execute("UPDATE clients SET sub_token=? WHERE sub_token=? AND panel_id=?", (tok, r["sub_token"], r["panel_id"]))
            else:
                c.execute("UPDATE clients SET sub_token=? WHERE email=?", (tok, email))
    audit("sub_reset", email)
    base = sub_base()
    link = sub_link(tok)
    return jsonify(ok=1, link=link, qr=_qr_data(link), email=email, local_warning=_is_local_base(base))


def _reset_usage_baseline(email, pid):
    # حسابداری: شمارندهٔ مبنا صفر می‌شود و snap_ts جلو می‌رود تا هیچ اسنپ‌شاتِ
    # قدیمیِ قبل از ریست (با عدد بزرگ) دوباره به ادمین کسر نشود. ledger دست‌نخورده می‌ماند.
    now = int(time.time())
    with db() as c:
        c.execute("UPDATE admin_usage_state SET last_up=0,last_down=0,last_seen=?,snap_ts=MAX(COALESCE(snap_ts,0),?) "
                  "WHERE panel_id=? AND lower(email)=lower(?)", (now, float(now) + 1.0, pid, email))
    IBC.pop(pid, None); CLC.pop(pid, None); _snap_dirty(pid)


@app.post("/api/clients/<email>/traffic/reset")
@auth()
def client_traffic_reset(email):
    """ریست ترافیک مصرفی کاربر (صفر شدن up/down روی 3x-ui).

    این عملیات هیچ مبلغ/حجمی از اعتبار ادمین کم نمی‌کند و هیچ ردیفی در دفتر مصرف
    (admin_usage_ledger) نمی‌سازد؛ فقط شمارندهٔ مبنای حسابداری صفر می‌شود تا
    مصرف *بعد از ریست* دوباره به‌صورت عادی محاسبه شود.
    """
    d = request.get_json(silent=True) or {}
    r = _client_row_for(session["u"], email, d.get("panel"))
    if r is None:
        return jsonify(error="پیدا نشد"), 404
    pid = int(r["panel_id"])
    p = panel_row(pid)
    if not p:
        return jsonify(error="پنل متصل پیدا نشد"), 404
    if str(p.get("ptype") or "xui").lower() == "pasarguard":
        try:
            with db() as c:
                binding = c.execute("SELECT remote_id FROM client_panel_bindings WHERE email=? AND panel_id=?",
                                    (email, pid)).fetchone()
            if not PM.provider(pid).reset_user_traffic(email, binding["remote_id"] if binding else ""):
                raise _providers.PanelProviderError("ریست ترافیک روی پنل ناموفق بود")
        except _providers.PanelProviderError as exc:
            return jsonify(error=str(exc)), 502
    else:
        ids = []
        try:
            stored = json.loads(r.get("inbounds") or "[]")
        except (ValueError, TypeError):
            stored = []
        for v in list(stored if isinstance(stored, list) else [stored]) + [r.get("inbound")]:
            try:
                i = int(v)
            except (TypeError, ValueError):
                continue
            if i > 0 and i not in ids:
                ids.append(i)
        qe = quote(email, safe="")
        paths = [f"/panel/api/inbounds/{i}/resetClientTraffic/{qe}" for i in ids]
        paths.append(f"/panel/api/clients/resetTraffic/{qe}")      # 3x-ui با API جدید کلاینت‌ها
        done, last_err = False, ""
        for path in paths:
            try:
                j = jx(xui(p, "POST", path))
            except XNotFound:
                continue
            except XErr as e:
                last_err = str(e)
                continue
            if isinstance(j, dict) and j.get("success"):
                done = True
                break
            last_err = str((j or {}).get("msg") or "") if isinstance(j, dict) else ""
        if not done:
            return jsonify(error=("ریست ترافیک روی پنل ناموفق بود" + (f": {last_err[:160]}" if last_err else ""))), 502
    _reset_usage_baseline(email, pid)
    mp = _mp_fanout(email, exclude_pid=int(pid), reset_traffic=True)
    mp_results = [dict(panel_id=k, ok=v["ok"], error=v.get("error", "")) for k, v in mp.items()]
    audit("client_traffic_reset", email)
    if any(not v["ok"] for v in mp_results):
        return jsonify(error="ترافیک پنل اصلی ریست شد اما ریست بعضی پنل‌های دیگر ناموفق بود",
                       partial=True, email=email, panels=mp_results), 502
    return jsonify(ok=1, email=email, panels=mp_results)


# ---------- مقایسه‌ی لینک ساخته‌شده با ساب 3x-ui (عیب‌یابی) ----------
def _parse_link(l):
    sch = l.split("://", 1)[0].lower()
    if sch == "vmess":
        try:
            b = l[8:]
            o = json.loads(base64.b64decode(b + "=" * (-len(b) % 4)).decode())
        except Exception:
            return None
        return dict(scheme=sch, host=str(o.get("add", "")), port=str(o.get("port", "")), user=str(o.get("id", "")),
                    name=str(o.get("ps", "")),
                    params={k: str(v) for k, v in o.items() if k not in ("ps", "add", "port", "id") and v not in ("", None)})
    pr = urlparse(l)
    return dict(scheme=sch, host=pr.hostname or "", port=str(pr.port or ""), user=unquote(pr.username or ""),
                name=unquote(pr.fragment), params={k: v[0] for k, v in parse_qs(pr.query).items()})


def _diff_links(ours, theirs):
    po, pt = [x for x in map(_parse_link, ours) if x], [x for x in map(_parse_link, theirs) if x]
    out = []
    for a in po:
        i = next((k for k, b in enumerate(pt) if b["scheme"] == a["scheme"] and b["port"] == a["port"]), None)
        if i is None:
            out.append(dict(title=f"{a['scheme']}:{a['port']} — {a['name']}", status="only_ours", diffs=[]))
            continue
        b = pt.pop(i)
        d = []
        for f, lab in (("host", "آدرس سرور"), ("user", "شناسه/رمز کاربر")):
            if a[f] != b[f]:
                d.append(f"{lab}: پنل ما={a[f] or '—'} | 3x-ui={b[f] or '—'}")
        for k in sorted(set(a["params"]) | set(b["params"])):
            if a["params"].get(k) != b["params"].get(k):
                d.append(f"{k}: پنل ما={a['params'].get(k) or '—'} | 3x-ui={b['params'].get(k) or '—'}")
        out.append(dict(title=f"{a['scheme']}:{a['port']} — {a['name']}", status="diff" if d else "same", diffs=d))
    for b in pt:
        out.append(dict(title=f"{b['scheme']}:{b['port']} — {b['name']}", status="only_3xui", diffs=[]))
    return out


@app.get("/api/clients/<email>/sub/compare")
@auth(owner=True)
def client_sub_compare(email):
    r = _client_row_for(session["u"], email, request.args.get("panel"))
    if r is None:
        return jsonify(error="پیدا نشد"), 404
    ctx = _sub_ctx(_sub_path_id(r))
    if not ctx:
        return jsonify(error="پیدا نشد"), 404
    p, rows = ctx
    info = _sub_info(p, rows)
    if not p.get("sub_url"):
        return jsonify(error="برای مقایسه، «آدرس ساب 3x-ui» را در تنظیمات اتصال پنل وارد کنید (فقط برای مقایسه)"), 400
    if not info.get("sub_id"):
        return jsonify(error="شناسه‌ی ساب (subId) این کاربر در 3x-ui پیدا نشد"), 400
    content, _, err = _fetch_sub_content(p, info["sub_id"])
    if err:
        return jsonify(error=f"دریافت ساب 3x-ui ناموفق: {err}"), 502
    ours = build_links(p, rows)
    theirs = _parse_upstream(content)
    return jsonify(ok=1, results=_diff_links(ours, theirs), ours=len(ours), theirs=len(theirs))


@app.get("/api/clients/<email>/sub/debug")
@auth(owner=True)
def client_sub_debug(email):
    """نشان می‌دهد برای هر اینباند چرا لینک ساخته شد یا نشد."""
    r = _client_row_for(session["u"], email, request.args.get("panel"))
    if r is None:
        return jsonify(error="پیدا نشد"), 404
    ctx = _sub_ctx(_sub_path_id(r))
    if not ctx:
        return jsonify(error="پیدا نشد"), 404
    p, rows = ctx
    _clear(p)   # عیب‌یابی همیشه با داده‌ی تازه
    report = []
    links = build_links(p, rows, report=report)
    return jsonify(ok=1, links=len(links), mode="API جدید کلاینت‌ها" if modern(p) else "قدیمی (per-inbound)",
                   db_inbounds=[x.get("inbounds") or x.get("inbound") for x in rows], report=report)


# ---------- بکاپ و بازیابی ----------
BK_TABLES = ("admins", "panels", "clients", "coef_log", "sales_payments")
BK_MAX = 50 * 1024 * 1024


def _backup_table_names(c):
    # Include every application table, including settings, audit trail, API tokens,
    # bulk orders, domains, and future migrated tables. SQLite internals are excluded.
    return [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


BK_KDF_ITER = 600_000          # OWASP 2023 minimum for PBKDF2-HMAC-SHA256
BK_KDF_ITER_LEGACY = 200_000   # backups made before the iteration count was stored in the file
BK_MIN_PASSWORD = 8


def _bk_key(password, salt, iterations=BK_KDF_ITER):
    return base64.urlsafe_b64encode(hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(iterations)))


def _table_cols(c, t):
    return [r[1] for r in c.execute(f"PRAGMA table_info({t})")]


def _build_backup(password=""):
    data = {"app": "ampanel", "version": 4, "created_at": int(time.time()), "tables": {}}
    with db() as c:
        # Host monitoring samples are disposable telemetry and dominate backup size.
        # Restore only replaces tables listed in the file, so local history is kept.
        c.execute("BEGIN")  # every table must come from the same SQLite snapshot
        names = [t for t in _backup_table_names(c) if t != "server_metrics_history"]
        data["table_names"] = names
        for table in names:
            data["tables"][table] = [dict(r) for r in c.execute(f' SELECT * FROM "{table}"')]
    # Include uploaded purchase receipts so an off-host restore retains order evidence.
    data["files"] = {}
    receipts_dir = os.path.realpath(BULK_RECEIPTS_DIR)
    for row in data["tables"].get("bulk_traffic_orders", []):
        path = os.path.realpath(str(row.get("receipt_path") or ""))
        if not path or not path.startswith(receipts_dir + os.sep) or not os.path.isfile(path):
            raise XErr("بکاپ کامل نیست: فایل رسید یکی از سفارش‌ها پیدا نشد")
        base = os.path.basename(path)
        with open(path, "rb") as fh:
            data["files"][base] = base64.b64encode(fh.read()).decode("ascii")
    # StableVPN stores only the generated basename in svpn_orders.receipt.
    # Prefix attachment names in the archive to avoid collisions with bulk receipts.
    stable_root = os.path.realpath(STABLEVPN_RECEIPTS_DIR)
    for row in data["tables"].get("svpn_orders", []):
        base = os.path.basename(str(row.get("receipt") or ""))
        path = os.path.realpath(os.path.join(STABLEVPN_RECEIPTS_DIR, base)) if base else ""
        if not base or base != row.get("receipt") or not path.startswith(stable_root + os.sep) or not os.path.isfile(path):
            raise XErr("بکاپ کامل نیست: فایل رسید StableVPN یکی از سفارش‌ها پیدا نشد")
        with open(path, "rb") as fh:
            data["files"]["svpn__" + base] = base64.b64encode(fh.read()).decode("ascii")
    # Panel credentials are stored encrypted at rest. Keep them encrypted in the
    # archive too; restore on a replacement host requires the same SECRET_KEY.
    name = "ampanel-backup-" + time.strftime("%Y%m%d-%H%M%S")
    if password:
        salt = os.urandom(16)
        token = Fernet(_bk_key(password, salt, BK_KDF_ITER)).encrypt(gzip.compress(json.dumps(data, ensure_ascii=False).encode(), 9)).decode()
        return name + ".enc.json", {"app": "ampanel", "encrypted": 1, "compression": "gzip", "kdf": "pbkdf2-sha256", "iter": BK_KDF_ITER,
                                    "salt": base64.b64encode(salt).decode(), "data": token}
    return name + ".json", data


SQLITE_MAGIC = b"SQLite format 3\x00"


def _build_db_backup():
    """Consistent SQLite snapshot of the panel as a single .db file → (name, bytes). Not encrypted."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="ampanel-dbbk-") as tmp:
        path = os.path.join(tmp, "backup.db")
        src = db()
        dst = sqlite3.connect(path)
        try:
            src.backup(dst)
            # Monitoring samples are disposable and dominate the size (table is kept, rows are not).
            dst.execute("DELETE FROM server_metrics_history")
            dst.execute("CREATE TABLE _backup_files(name TEXT PRIMARY KEY, data BLOB NOT NULL)")
            receipts_dir = os.path.realpath(BULK_RECEIPTS_DIR)
            for (receipt,) in dst.execute("SELECT receipt_path FROM bulk_traffic_orders").fetchall():
                real = os.path.realpath(str(receipt or ""))
                if not receipt or not real.startswith(receipts_dir + os.sep) or not os.path.isfile(real):
                    raise XErr("بکاپ کامل نیست: فایل رسید یکی از سفارش‌ها پیدا نشد")
                with open(real, "rb") as fh:
                    dst.execute("INSERT OR REPLACE INTO _backup_files VALUES(?,?)", (os.path.basename(real), fh.read()))
            if dst.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='svpn_orders'").fetchone():
                stable_root = os.path.realpath(STABLEVPN_RECEIPTS_DIR)
                for (receipt,) in dst.execute("SELECT receipt FROM svpn_orders").fetchall():
                    base = os.path.basename(str(receipt or ""))
                    real = os.path.realpath(os.path.join(STABLEVPN_RECEIPTS_DIR, base)) if base else ""
                    if not base or base != receipt or not real.startswith(stable_root + os.sep) or not os.path.isfile(real):
                        raise XErr("بکاپ کامل نیست: فایل رسید StableVPN یکی از سفارش‌ها پیدا نشد")
                    with open(real, "rb") as fh:
                        dst.execute("INSERT OR REPLACE INTO _backup_files VALUES(?,?)", ("svpn__" + base, fh.read()))
            dst.commit()
            dst.execute("PRAGMA journal_mode=DELETE")
            dst.execute("VACUUM")
        finally:
            dst.close(); src.close()
        with open(path, "rb") as fh:
            raw = fh.read()
    return "ampanel-backup-" + time.strftime("%Y%m%d-%H%M%S") + ".db", raw


def _read_db_backup(raw):
    """.db backup bytes → the same object shape _xp_unwrap accepts."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="ampanel-dbrs-") as tmp:
        path = os.path.join(tmp, "restore.db")
        with open(path, "wb") as fh:
            fh.write(raw)
        c = None
        try:
            c = sqlite3.connect(path)
            c.row_factory = sqlite3.Row
            if c.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("فایل دیتابیس خراب است")
            names = [n for n in _backup_table_names(c) if n not in ("server_metrics_history", "_backup_files")]
            if any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", n) for n in names):
                raise ValueError("فهرست جدول‌های بکاپ نامعتبر است")
            tables = {n: [dict(r) for r in c.execute(f'SELECT * FROM "{n}"')] for n in names}
            files = {}
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='_backup_files'").fetchone():
                files = {r["name"]: base64.b64encode(r["data"]).decode("ascii") for r in c.execute("SELECT name,data FROM _backup_files")}
        except sqlite3.Error:
            raise ValueError("فایل دیتابیس خراب است یا فرمت آن پشتیبانی نمی‌شود")
        finally:
            if c is not None:
                c.close()
    return {"app": "ampanel", "version": 4, "table_names": names, "tables": tables, "files": files}


@app.post("/api/backup")
@auth(owner=True)
def backup_make():
    try:
        name, raw = _build_db_backup()
    except XErr as e:
        return jsonify(error=str(e)), 400
    audit("backup_create", "db")
    return send_file(io.BytesIO(raw), mimetype="application/vnd.sqlite3", as_attachment=True, download_name=name)


def _safety_copy():
    safe = f"{DB}.before-restore-{int(time.time())}"
    src = db()
    dst = sqlite3.connect(safe)
    try:
        src.backup(dst)
    finally:
        dst.close(); src.close()
    # Keep a matching safety copy of receipt evidence before a restore replaces it.
    if os.path.isdir(BULK_RECEIPTS_DIR):
        shutil.copytree(BULK_RECEIPTS_DIR, safe + ".receipts", dirs_exist_ok=True)
    return safe


def _reset_caches():
    for dct in (SESS, IBC, MODE, CLC):
        dct.clear()
    if SYNC is not None:
        SYNC.clear()


def _xp_unwrap(f, pw):
    """Validate / decrypt an AMPanel backup object → dict of tables. Raises ValueError(msg)."""
    if not isinstance(f, dict) or f.get("app") != "ampanel":
        raise ValueError("فایل بکاپ AMPanel معتبر نیست")
    if int(f.get("version") or 3) not in (3, 4):
        raise ValueError("نسخه بکاپ با این نسخه برنامه سازگار نیست")
    if f.get("encrypted"):
        if not pw:
            raise ValueError("این بکاپ رمزدار است؛ رمز را وارد کنید")
        try:
            salt = base64.b64decode(f["salt"])
            iters = int(f.get("iter") or BK_KDF_ITER_LEGACY)
            if not BK_KDF_ITER_LEGACY <= iters <= 5_000_000:
                raise ValueError("پارامتر رمزنگاری بکاپ نامعتبر است")
            plain = Fernet(_bk_key(pw, salt, iters)).decrypt(str(f["data"]).encode())
            if plain[:2] == b"\x1f\x8b":          # compressed backup; older files are plain JSON
                plain = _gunzip_limited(plain)
            f = json.loads(plain.decode())
        except (InvalidToken, ValueError, KeyError, TypeError):
            raise ValueError("رمز بکاپ اشتباه است یا فایل خراب است")
    tabs = f.get("tables")
    if not isinstance(tabs, dict):
        raise ValueError("ساختار بکاپ نامعتبر است")
    names = f.get("table_names") or list(tabs.keys())  # v3 compatibility
    if not isinstance(names, list) or not names or any(not isinstance(t, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", t) for t in names):
        raise ValueError("فهرست جدول‌های بکاپ نامعتبر است")
    if len(set(names)) != len(names) or any(t not in tabs or not isinstance(tabs[t], list) for t in names):
        raise ValueError("داده یکی از جدول‌های بکاپ ناقص است")
    for required in ("admins", "panels", "clients"):
        if required not in names:
            raise ValueError("بکاپ ناقص است؛ جدول ضروری " + required + " وجود ندارد")
    result = {t: tabs.get(t, []) for t in names}
    files = f.get("files") or {}
    if not isinstance(files, dict) or any(not isinstance(k, str) or os.path.basename(k) != k or not isinstance(v, str) for k, v in files.items()):
        raise ValueError("فایل‌های ضمیمه بکاپ نامعتبر هستند")
    result["__files__"] = files
    return result


def _xp_apply(tabs, skip_unknown=False, report=None):
    # Validate all attachments BEFORE replacing any database rows.
    files = tabs.pop("__files__", {}) if isinstance(tabs, dict) else {}
    decoded_files = {}
    receipt_root = os.path.realpath(BULK_RECEIPTS_DIR)
    for filename, encoded in files.items():
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError) as exc:
            raise ValueError("فایل رسید در بکاپ نامعتبر است") from exc
        if len(raw) > 20 * 1024 * 1024 or os.path.basename(filename) != filename:
            raise ValueError("فایل رسید در بکاپ نامعتبر است")
        if filename.startswith("svpn__"):
            stable_name = filename[len("svpn__"):]
            stable_root = os.path.realpath(STABLEVPN_RECEIPTS_DIR)
            target = os.path.realpath(os.path.join(STABLEVPN_RECEIPTS_DIR, stable_name))
            if not stable_name or os.path.basename(stable_name) != stable_name or not target.startswith(stable_root + os.sep):
                raise ValueError("مسیر فایل رسید StableVPN نامعتبر است")
        else:
            target = os.path.realpath(os.path.join(receipt_root, filename))
            if not target.startswith(receipt_root + os.sep):
                raise ValueError("مسیر فایل رسید نامعتبر است")
        decoded_files[filename] = raw
    safe = _safety_copy()
    c = db()
    try:
        c.execute("BEGIN IMMEDIATE")
        c.execute("PRAGMA defer_foreign_keys=ON")
        subbranding_admin._table(c)  # this build's own table; it was only created lazily, so it looked unknown
        existing = set(_backup_table_names(c))
        incoming = set(tabs)
        unknown = incoming - existing
        if unknown and not skip_unknown:
            raise ValueError("نسخه برنامه با بکاپ سازگار نیست؛ جدول‌های ناشناخته: " + ", ".join(sorted(unknown)[:8]))
        incoming &= existing  # skip_unknown: unknown tables stay untouched; the caller keeps the full file
        # Delete in reverse order and insert in dependency-friendly order. Current
        # AMPanel tables intentionally avoid FK constraints, but deferred FK checks
        # keep this safe if a future migration adds them.
        for t in reversed([x for x in _backup_table_names(c) if x in incoming]):
            c.execute(f'DELETE FROM "{t}"')
        for t in [x for x in _backup_table_names(c) if x in incoming]:
            cols = set(_table_cols(c, t))
            dropped = set()
            for source_row in tabs.get(t, []):
                if not isinstance(source_row, dict):
                    raise ValueError(f"ردیف نامعتبر در {t}")
                dropped.update(k for k in source_row if k not in cols)
                row = {k: v for k, v in source_row.items() if k in cols}
                if t == "bulk_traffic_orders" and row.get("receipt_path"):
                    base = os.path.basename(str(row["receipt_path"]))
                    if base in files:
                        row["receipt_path"] = os.path.join(BULK_RECEIPTS_DIR, base)
                if not row:
                    continue
                if t == "sales_orders" and "paid_toman" not in source_row:
                    row["paid_toman"] = row.get("price_toman", 0)   # pre-receivables backup: every sale was fully paid
                ks = list(row)
                c.execute(f'INSERT INTO "{t}"({",".join(chr(34)+k+chr(34) for k in ks)}) VALUES({",".join("?" * len(ks))})', [row[k] for k in ks])
            if dropped:
                log.warning("restore: %s has backup columns this build does not define; kept out of the table: %s",
                            t, ", ".join(sorted(dropped)))
                if report is not None:
                    report.setdefault("dropped_columns", {})[t] = sorted(dropped)
        if "admins" in incoming:
            c.execute("UPDATE admins SET session_epoch=abs(random()%2147483647)+1")
        if "sales_orders" in incoming and "sales_order_payments" not in incoming:
            c.execute("DELETE FROM sales_order_payments")
            migrations.backfill_legacy_order_payments(c)
        c.commit()
    except Exception as e:
        c.rollback()
        log.exception("restore failed")
        raise ValueError(f"بازیابی ناموفق بود و چیزی تغییر نکرد: {str(e)[:120]}")
    finally:
        c.close()
    # Restore receipt files only after the database transaction commits. File names are
    # basenames validated by _xp_unwrap; a failed write is surfaced, never called success.
    try:
        os.makedirs(BULK_RECEIPTS_DIR, mode=0o700, exist_ok=True)
        for filename, raw in decoded_files.items():
            if filename.startswith("svpn__"):
                stable_name = filename[len("svpn__"):]
                os.makedirs(STABLEVPN_RECEIPTS_DIR, mode=0o700, exist_ok=True)
                target = os.path.realpath(os.path.join(STABLEVPN_RECEIPTS_DIR, stable_name))
                root = os.path.realpath(STABLEVPN_RECEIPTS_DIR)
            else:
                target = os.path.realpath(os.path.join(BULK_RECEIPTS_DIR, filename))
                root = os.path.realpath(BULK_RECEIPTS_DIR)
            if not target.startswith(root + os.sep):
                raise ValueError("مسیر فایل رسید نامعتبر است")
            with open(target, "wb") as fh:
                fh.write(raw)
            try: os.chmod(target, 0o600)
            except OSError: pass
    except Exception as e:
        log.exception("receipt restore failed")
        raise ValueError("دیتابیس بازیابی شد اما بازیابی فایل رسید ناموفق بود؛ نسخه ایمنی دیتابیس: " + os.path.basename(safe))
    _reset_caches()
    audit("backup_restore", f"safety copy: {os.path.basename(safe)}")
    return safe


@app.post("/api/restore")
@auth(owner=True)
def backup_restore():
    d = request.get_json(silent=True) or {}
    try:
        tabs = _xp_unwrap(d.get("file"), str(d.get("password") or ""))
        safe = _xp_apply(tabs)
    except ValueError as e:
        return jsonify(error=str(e)), 400
    return jsonify(ok=1, safety=os.path.basename(safe), counts={t: len(v) for t, v in tabs.items() if not t.startswith("__")})


# ---------- ورود بکاپ HMPanel (pg_dump داخل tar.gz) ----------
HM_TABLES = ("Panel", "Admin", "Client", "ClientInbound", "AdminInbound", "Inbound")
HM_SQL_MAX = 400 * 1024 * 1024
_PG_ESC = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "\\": "\\"}
_PG_COPY = re.compile(r'^COPY public\."?([A-Za-z0-9_]+)"? \((.*)\) FROM stdin;$')


def _pg_unescape(v):
    if v == "\\N":
        return None
    if "\\" not in v:
        return v
    return re.sub(r"\\(.)", lambda m: _PG_ESC.get(m.group(1), m.group(1)), v)


def _pg_copy_tables(text, want=HM_TABLES):
    """Parse `COPY public."T" (cols) FROM stdin;` blocks of a plain-format pg_dump."""
    out, lines, i = {}, text.split("\n"), 0
    n = len(lines)
    while i < n:
        m = _PG_COPY.match(lines[i])
        i += 1
        if not m:
            continue
        rows = []
        while i < n and lines[i] != "\\.":
            rows.append(lines[i])
            i += 1
        i += 1
        if m.group(1) in want and m.group(1) not in out:
            cols = [x.strip().strip('"') for x in m.group(2).split(",")]
            out[m.group(1)] = [dict(zip(cols, (_pg_unescape(v) for v in r.split("\t")))) for r in rows if r != ""]
    return out


def _gunzip_limited(raw, limit=HM_SQL_MAX):
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = d.decompress(raw, limit + 1)
    if len(out) > limit:
        raise ValueError("فایل بکاپ پس از باز شدن بیش‌ازحد بزرگ است")
    return out


def _read_backup_blob(raw):
    """→ ("ampanel", obj) | ("hm", tables, manifest). Raises ValueError with a user-facing message."""
    head = raw[:2]
    if raw.startswith(SQLITE_MAGIC):
        return "ampanel", _read_db_backup(raw)
    try:
        if head == b"\x1f\x8b":
            try:
                tf = tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz")
            except tarfile.TarError:
                tf = None
            if tf is not None:
                with tf:
                    mem = {os.path.basename(m.name): m for m in tf.getmembers() if m.isfile()}
                    m = mem.get("database.sql.gz") or mem.get("database.sql")
                    if not m:
                        raise ValueError("داخل آرشیو فایل database.sql.gz پیدا نشد؛ این بکاپ HMPanel نیست")
                    if m.size > HM_SQL_MAX:
                        raise ValueError("فایل دیتابیس داخل آرشیو بیش‌ازحد بزرگ است")
                    data = tf.extractfile(m).read()
                    if m.name.endswith(".gz"):
                        data = _gunzip_limited(data)
                    manifest = {}
                    if "manifest.json" in mem:
                        try:
                            manifest = json.loads(tf.extractfile(mem["manifest.json"]).read().decode())
                        except ValueError:
                            manifest = {}
            else:
                data, manifest = _gunzip_limited(raw), {}
            return "hm", _pg_copy_tables(data.decode("utf-8", "replace")), manifest
        if raw.lstrip()[:1] == b"{":
            return "ampanel", json.loads(raw.decode("utf-8"))
        if b"COPY public." in raw[:5_000_000] or raw.startswith(b"--"):
            return "hm", _pg_copy_tables(raw.decode("utf-8", "replace")), {}
    except (tarfile.TarError, zlib.error, EOFError, OSError, UnicodeDecodeError) as e:
        raise ValueError("فایل خراب است یا فرمت آن پشتیبانی نمی‌شود")
    except json.JSONDecodeError:
        raise ValueError("فایل JSON نامعتبر است")
    raise ValueError("فرمت فایل شناخته نشد (بکاپ AMPanel ‎.json یا بکاپ HMPanel ‎.tar.gz)")


def _hm_int(v, d=0):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return d


def _hm_ms(v):
    try:
        dt = datetime.strptime(str(v)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except (TypeError, ValueError):
        return int(time.time() * 1000)


def _hm_plan(t):
    panels, admins, clients = t.get("Panel") or [], t.get("Admin") or [], t.get("Client") or []
    if not (panels or admins or clients):
        raise ValueError("در این بکاپ پنل، ادمین یا کاربری پیدا نشد")
    warns = []
    inb = {}   # hm inbound id -> (hm panel id, 3x-ui inbound id)
    for r in t.get("Inbound") or []:
        if r.get("panelInboundId") not in (None, ""):
            inb[r["id"]] = (r["panelId"], _hm_int(r["panelInboundId"]))
    cl_ib, ad_ib = {}, {}
    for r in t.get("ClientInbound") or []:
        if r["inboundId"] in inb:
            cl_ib.setdefault(r["clientId"], set()).add(inb[r["inboundId"]][1])
    for r in t.get("AdminInbound") or []:
        if r["inboundId"] in inb:
            ad_ib.setdefault(r["adminId"], set()).add(inb[r["inboundId"]])
    pl = []
    for p in panels:
        url = norm_url(p.get("apiBaseUrl") or p.get("url"))
        if not url:
            warns.append(f"پنل «{p.get('name')}» آدرس معتبر نداشت و وارد نشد")
            continue
        tok = (p.get("apiToken") or "").strip()
        if not tok:
            warns.append(f"پنل «{p.get('name')}» API Token نداشت؛ بعد از ورود، اتصال را ویرایش و توکن را وارد کنید")
        pl.append(dict(hm=p["id"], name=(p.get("name") or urlparse(url).hostname)[:60], url=url, token=tok,
                       sub_url=norm_sub(p.get("subUrl")), verify=0))
    al = []
    for a in admins:
        if a.get("isOwner") == "t" or a.get("role") == "SUPER_ADMIN":
            warns.append(f"«{a.get('username')}» سوپرادمین/مالک است و به‌عنوان ادمین وارد نشد؛ ورود مالک با OWNER_USER و OWNER_PASS همین پنل است")
            continue
        if not a.get("username") or a["username"].casefold() == OWNER_USER.casefold():
            continue
        al.append(dict(hm=a["id"], username=a["username"], pw=a.get("passwordHash") or "", active=int(a.get("status") == "active"),
                       max_clients=_hm_int(a.get("maxClients")), volume=0.0, created_at=_hm_ms(a.get("createdAt")) // 1000,
                       allow=sorted(ad_ib.get(a["id"], set())),
                       _bal=_hm_int(a.get("balance")) / GB, _unl=a.get("unlimitedTraffic") == "t"))
    cl = []
    for c in clients:
        if not c.get("email"):
            continue
        ibs = sorted(cl_ib.get(c["id"], set()))
        total = _hm_int(c.get("total"))
        cl.append(dict(hm=c["id"], hm_panel=c["panelId"], hm_admin=c.get("adminId"), email=c["email"], uid=c.get("uuid") or str(uuid.uuid4()),
                       sub_id=c.get("subId") or secrets.token_hex(8), ibs=ibs,
                       volume=round(total / GB, 2) if total > 0 else 0, expiry=_hm_int(c.get("expiryTime")),
                       created_at=_hm_ms(c.get("createdAt"))))
        if not ibs:
            warns.append(f"کاربر «{c['email']}» اینباند مشخصی نداشت؛ با اولین استفاده از 3x-ui تکمیل می‌شود")
    # سهمیه‌ی ادمین در AMPanel = «حجم باقی‌مانده در HMPanel» + «مجموع حجم کاربران فعلی‌اش»، تا باقی‌مانده دقیقاً حفظ شود
    for a in al:
        sold = sum(x["volume"] for x in cl if x["hm_admin"] == a["hm"])
        a["volume"] = 0.0 if a["_unl"] else round(a["_bal"] + sold, 2)
    return dict(panels=pl, admins=al, clients=cl, warnings=warns)


def _hm_summary(plan):
    return dict(panels=len(plan["panels"]), admins=len(plan["admins"]), clients=len(plan["clients"]),
                warnings=plan["warnings"][:30])


def _hm_apply(plan):
    safe = _safety_copy()
    rep = dict(panels=0, admins=0, clients=0, skipped_panels=0, skipped_admins=0, skipped_clients=0)
    c = db()
    try:
        c.execute("BEGIN")
        pmap, amap = {}, {}
        for p in plan["panels"]:
            ex = c.execute("SELECT id FROM panels WHERE url=?", (p["url"],)).fetchone()
            if ex:
                pmap[p["hm"]] = ex["id"]
                rep["skipped_panels"] += 1
                continue
            name, k = p["name"], 2
            while c.execute("SELECT 1 FROM panels WHERE name=? COLLATE NOCASE", (name,)).fetchone():
                name = f"{p['name']}-{k}"; k += 1
            cur = c.execute("INSERT INTO panels(name,url,username,pw,verify,token,sub_url,host) VALUES(?,?,?,?,?,?,?,?)",
                            (name, p["url"], "", enc(""), 0, enc(p["token"]) if p["token"] else "", p["sub_url"], ""))
            pmap[p["hm"]] = cur.lastrowid
            rep["panels"] += 1
        for a in plan["admins"]:
            ex = c.execute("SELECT id FROM admins WHERE username=?", (a["username"],)).fetchone()
            if ex:
                amap[a["hm"]] = ex["id"]
                rep["skipped_admins"] += 1
                continue
            allowed = json.dumps(sorted({f"{pmap[hp]}:{ib}" for hp, ib in a["allow"] if hp in pmap}))
            cur = c.execute("""INSERT INTO admins(username,pw,coef,active,max_clients,volume,created_at,allowed)
                               VALUES(?,?,?,?,?,?,?,?)""",
                            (a["username"], a["pw"], 1, a["active"], a["max_clients"], a["volume"], a["created_at"], allowed))
            amap[a["hm"]] = cur.lastrowid
            rep["admins"] += 1
        only = len(pmap) == 1
        for x in plan["clients"]:
            if c.execute("SELECT 1 FROM clients WHERE email=?", (x["email"],)).fetchone():
                rep["skipped_clients"] += 1
                continue
            pid = pmap.get(x["hm_panel"]) or (next(iter(pmap.values())) if only else 0)
            ibs = x["ibs"]
            c.execute("""INSERT INTO clients(email,admin_id,inbound,uid,volume,coef,expiry,panel_id,inbounds,sub_id,sub_token,created_at)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (x["email"], amap.get(x["hm_admin"], 0), ibs[0] if ibs else 0, x["uid"], x["volume"], 1.0, x["expiry"], pid,
                       json.dumps(ibs), x["sub_id"], secrets.token_urlsafe(16), x["created_at"]))
            rep["clients"] += 1
        c.commit()
    except Exception as e:
        c.rollback()
        log.exception("hm import failed")
        raise ValueError(f"وارد کردن ناموفق بود و چیزی تغییر نکرد: {str(e)[:120]}")
    finally:
        c.close()
    _reset_caches()
    audit("backup_import_hmpanel", f"safety copy: {os.path.basename(safe)}")
    return safe, rep


def _unknown_backup_tables(tabs):
    """Names of backup tables this build does not have (names only; no contents or counts)."""
    c = db()
    try:
        known = set(_backup_table_names(c)) | {"admin_branding"}  # created on demand by subbranding_admin
    finally:
        c.close()
    return sorted(t for t in tabs if t != "__files__" and t not in known)


def _archive_full_backup(raw, filename):
    """Keep the uploaded backup exactly as it was (encryption included) for a later restore."""
    d = os.path.join(os.path.dirname(os.path.abspath(DB)), "restore-archive")
    os.makedirs(d, mode=0o700, exist_ok=True)
    base = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(filename or "backup"))[:60] or "backup"
    name = "full-backup-" + time.strftime("%Y%m%d-%H%M%S") + "-" + base
    path = os.path.join(d, name)
    with open(path, "wb") as fh:
        fh.write(raw)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return name


@app.post("/api/restore/upload")
@auth(owner=True)
def restore_upload():
    f = request.files.get("file")
    if not f:
        return jsonify(error="فایل بکاپ انتخاب نشده است"), 400
    raw = f.read(BK_MAX + 1)
    if len(raw) > BK_MAX:
        return jsonify(error="حجم فایل بیش از ۵۰ مگابایت است"), 413
    pw, dry = request.form.get("password", ""), request.form.get("dry") == "1"
    partial = request.form.get("allow_partial") == "1"
    try:
        got = _read_backup_blob(raw)
        if got[0] == "ampanel":
            tabs = _xp_unwrap(got[1], pw)
            unknown = _unknown_backup_tables(tabs)
            if dry:
                return jsonify(ok=1, dry=1, kind="ampanel", mode="replace", unknown=unknown)
            report = {}
            safe = _xp_apply(tabs, skip_unknown=partial and bool(unknown), report=report)
            archive = _archive_full_backup(raw, f.filename) if unknown else None
            return jsonify(ok=1, kind="ampanel", mode="replace", safety=os.path.basename(safe),
                           unknown=unknown, archive=archive, dropped_columns=report.get("dropped_columns", {}))
        plan = _hm_plan(got[1])
        info = {k: got[2].get(k) for k in ("version", "domain", "timestamp")} if len(got) > 2 else {}
        if dry:
            return jsonify(ok=1, dry=1, kind="hmpanel", mode="merge", source=info)
        safe, rep = _hm_apply(plan)
        return jsonify(ok=1, kind="hmpanel", mode="merge", source=info, safety=os.path.basename(safe), report=rep,
                       warnings=plan["warnings"][:30])
    except ValueError as e:
        return jsonify(error=str(e)), 400


# ---------- توکن‌های API ربات (از داخل پنل ساخته می‌شوند) ----------
@app.get("/api/tokens")
@auth(owner=True)
def tokens_list():
    with db() as c:
        rows = c.execute("SELECT id,name,prefix,created_at,last_used,enabled FROM api_tokens ORDER BY id DESC").fetchall()
    return jsonify([dict(r, enabled=bool(r["enabled"])) for r in rows])


@app.post("/api/tokens")
@auth(owner=True)
def tokens_add():
    d = request.get_json(silent=True) or {}
    name = str(d.get("name") or "").strip()[:40]
    if not name:
        return jsonify(error="یک نام برای توکن وارد کنید"), 400
    with db() as c:
        if c.execute("SELECT COUNT(*) FROM api_tokens").fetchone()[0] >= 20:
            return jsonify(error="حداکثر ۲۰ توکن؛ توکن‌های بلااستفاده را حذف کنید"), 400
        tok = "xpt_" + secrets.token_urlsafe(32)
        c.execute("INSERT INTO api_tokens(name,prefix,hash,created_at) VALUES(?,?,?,?)",
                  (name, tok[:10], hashlib.sha256(tok.encode()).hexdigest(), int(time.time())))
    audit("token_create", name)
    return jsonify(ok=1, token=tok, name=name)   # فقط همین یک بار نمایش داده می‌شود


@app.put("/api/tokens/<int:i>")
@auth(owner=True)
def tokens_toggle(i):
    d = request.get_json(silent=True) or {}
    with db() as c:
        cur = c.execute("UPDATE api_tokens SET enabled=? WHERE id=?", (int(bool(d.get("enabled"))), i))
    if not cur.rowcount:
        return jsonify(error="توکن پیدا نشد"), 404
    audit("token_toggle", f"{i}: {bool(d.get('enabled'))}")
    return jsonify(ok=1)


@app.delete("/api/tokens/<int:i>")
@auth(owner=True)
def tokens_del(i):
    with db() as c:
        c.execute("DELETE FROM api_tokens WHERE id=?", (i,))
    audit("token_delete", i)
    return jsonify(ok=1)



# ---------- Scoped API keys (v1) ----------
_API_KEY_PERMISSIONS = {
    "system_read", "clients_read", "client_management", "traffic_management",
    "inbound_read", "admin_read", "statistics", "logs_read", "transactions_read",
    "sales_read", "sales_write", "full_access",
}
# What an admin may put on a key of their own: no full_access, no system/admin/log visibility.
_ADMIN_KEY_PERMISSIONS = {
    "clients_read", "client_management", "traffic_management", "inbound_read",
    "statistics", "transactions_read", "sales_read", "sales_write",
}

def _api_key_permissions(value):
    if not isinstance(value, list):
        raise ValueError("permissions must be an array")
    clean = sorted(set(str(x) for x in value))
    if any(x not in _API_KEY_PERMISSIONS for x in clean):
        raise ValueError("مجوز نامعتبر است")
    if "full_access" in clean:
        return ["full_access"]
    return clean


@app.get("/api/api-keys")
@auth(owner=True)
def api_keys_list():
    with db() as c:
        rows = c.execute("""SELECT k.id,k.name,k.key_prefix,k.owner_admin_id,k.permissions,k.created_at,
            k.expires_at,k.last_used_at,k.last_used_ip,k.is_active,k.rate_limit,k.created_by,
            COALESCE(a.username,'مالک') AS owner_name,
            (SELECT COUNT(*) FROM api_request_logs l WHERE l.api_key_id=k.id) AS request_count
            FROM api_keys k LEFT JOIN admins a ON a.id=k.owner_admin_id ORDER BY k.id DESC""").fetchall()
    out=[]
    for row in rows:
        item=dict(row)
        try: item["permissions"]=json.loads(item["permissions"] or "[]")
        except Exception: item["permissions"]=[]
        item["is_active"]=bool(item["is_active"])
        item["status"]="expired" if item["expires_at"] and int(item["expires_at"])<=int(time.time()) else ("active" if item["is_active"] else "disabled")
        out.append(item)
    return jsonify(out)


@app.post("/api/api-keys")
@auth(owner=True)
def api_keys_create():
    d=request.get_json(silent=True) or {}
    name=str(d.get("name") or "").strip()
    if not name or len(name)>60:
        return jsonify(error="نام API باید بین ۱ تا ۶۰ نویسه باشد"),400
    try:
        permissions=_api_key_permissions(d.get("permissions") or [])
    except ValueError as exc:
        return jsonify(error=str(exc)),400
    try:
        admin_id=int(d.get("owner_admin_id") or 0)
        expires_at=int(d.get("expires_at") or 0)
        rate_limit=int(d.get("rate_limit") or 120)
    except (TypeError,ValueError):
        return jsonify(error="مقادیر عددی نامعتبر هستند"),400
    if admin_id<0 or expires_at<0 or not 1<=rate_limit<=10000:
        return jsonify(error="محدوده مقادیر نامعتبر است"),400
    if expires_at and expires_at<=int(time.time()):
        return jsonify(error="تاریخ انقضا باید در آینده باشد"),400
    with db() as c:
        if admin_id and not c.execute("SELECT 1 FROM admins WHERE id=? AND active=1",(admin_id,)).fetchone():
            return jsonify(error="ادمین انتخاب‌شده وجود ندارد یا غیرفعال است"),400
        token="amp_"+secrets.token_urlsafe(36)
        cur=c.execute("""INSERT INTO api_keys(name,key_hash,key_prefix,owner_admin_id,permissions,created_at,
            expires_at,is_active,rate_limit,created_by) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (name,hashlib.sha256(token.encode()).hexdigest(),token[:12],admin_id,
             json.dumps(permissions),int(time.time()),expires_at,1,rate_limit,session["u"]["name"]))
        key_id=cur.lastrowid
    audit("api_key_create",f"{key_id}:{name}")
    return jsonify(ok=True,id=key_id,name=name,api_key=token,message="این کلید فقط همین یک‌بار نمایش داده می‌شود"),201


@app.put("/api/api-keys/<int:key_id>")
@auth(owner=True)
def api_keys_update(key_id):
    d=request.get_json(silent=True) or {}
    fields=[]
    values=[]
    if "name" in d:
        name=str(d.get("name") or "").strip()
        if not name or len(name)>60: return jsonify(error="نام نامعتبر است"),400
        fields.append("name=?"); values.append(name)
    if "permissions" in d:
        try: perms=_api_key_permissions(d["permissions"])
        except ValueError as exc: return jsonify(error=str(exc)),400
        fields.append("permissions=?"); values.append(json.dumps(perms))
    if "owner_admin_id" in d:
        try: admin_id=int(d["owner_admin_id"] or 0)
        except (TypeError,ValueError): return jsonify(error="ادمین نامعتبر است"),400
        if admin_id<0: return jsonify(error="ادمین نامعتبر است"),400
        with db() as c:
            if admin_id and not c.execute("SELECT 1 FROM admins WHERE id=? AND active=1",(admin_id,)).fetchone():
                return jsonify(error="ادمین وجود ندارد یا غیرفعال است"),400
        fields.append("owner_admin_id=?"); values.append(admin_id)
    if "expires_at" in d:
        try: expiry=int(d.get("expires_at") or 0)
        except (TypeError,ValueError): return jsonify(error="تاریخ انقضا نامعتبر است"),400
        if expiry and expiry<=int(time.time()): return jsonify(error="تاریخ انقضا باید در آینده باشد"),400
        fields.append("expires_at=?"); values.append(expiry)
    if "rate_limit" in d:
        try: limit=int(d["rate_limit"])
        except (TypeError,ValueError): return jsonify(error="Rate Limit نامعتبر است"),400
        if not 1<=limit<=10000: return jsonify(error="Rate Limit باید بین ۱ تا ۱۰۰۰۰ باشد"),400
        fields.append("rate_limit=?"); values.append(limit)
    if "is_active" in d:
        active_value=d["is_active"]
        if active_value not in (True,False,0,1):
            return jsonify(error="وضعیت فعال‌بودن نامعتبر است"),400
        fields.append("is_active=?"); values.append(int(bool(active_value)))
    if not fields: return jsonify(error="تغییری ارسال نشده است"),400
    values.append(key_id)
    with db() as c:
        cur=c.execute("UPDATE api_keys SET "+",".join(fields)+" WHERE id=?",values)
    if not cur.rowcount: return jsonify(error="API Key پیدا نشد"),404
    audit("api_key_update",key_id)
    return jsonify(ok=True)


@app.delete("/api/api-keys/<int:key_id>")
@auth(owner=True)
def api_keys_delete(key_id):
    with db() as c:
        cur=c.execute("UPDATE api_keys SET is_active=0 WHERE id=?",(key_id,))
    if not cur.rowcount: return jsonify(error="API Key پیدا نشد"),404
    audit("api_key_revoke",key_id)
    return jsonify(ok=True)


@app.delete("/api/api-keys/<int:key_id>/permanent")
@auth(owner=True)
def api_keys_delete_permanently(key_id):
    """Permanently remove an API key and its request/rate-limit history."""
    with db() as c:
        row = c.execute("SELECT id,name FROM api_keys WHERE id=?", (key_id,)).fetchone()
        if not row:
            return jsonify(error="API Key پیدا نشد"), 404
        c.execute("DELETE FROM api_request_logs WHERE api_key_id=?", (key_id,))
        c.execute("DELETE FROM api_rate_windows WHERE key_id=?", (key_id,))
        c.execute("DELETE FROM api_keys WHERE id=?", (key_id,))
    audit("api_key_delete", f"{key_id}:{row['name']}")
    return jsonify(ok=True, deleted=True)


@app.get("/api/api-keys/<int:key_id>/logs")
@auth(owner=True)
def api_keys_logs(key_id):
    with db() as c:
        exists=c.execute("SELECT 1 FROM api_keys WHERE id=?",(key_id,)).fetchone()
        if not exists: return jsonify(error="API Key پیدا نشد"),404
        rows=c.execute("""SELECT created_at,method,path,status_code,ip,request_id,duration_ms
                          FROM api_request_logs WHERE api_key_id=? ORDER BY id DESC LIMIT 200""",(key_id,)).fetchall()
    return jsonify([dict(r) for r in rows])


# ---------- Admin self-service API keys ----------
# Each admin manages ONLY keys bound to their own account (owner_admin_id is forced from the session).
def _my_admin_id():
    u = session.get("u") or {}
    return int(u["id"]) if u.get("role") == "admin" and u.get("id") else None


def _my_key_perms(value):
    perms = _api_key_permissions(value)
    if "full_access" in perms or any(x not in _ADMIN_KEY_PERMISSIONS for x in perms):
        raise ValueError("این مجوز برای کلید ادمین مجاز نیست")
    if any(x.startswith("sales_") for x in perms) and not (g.perms or {}).get("manage_own_sales"):
        raise ValueError("دسترسی «ثبت فروش شخصی» برای حساب شما فعال نیست")
    return perms


def _my_active_keys(c, admin_id, exclude=0):
    return c.execute("SELECT COUNT(*) FROM api_keys WHERE owner_admin_id=? AND is_active=1 AND id<>? "
                     "AND (expires_at=0 OR expires_at>?)", (admin_id, exclude, int(time.time()))).fetchone()[0]


def _my_key_limit_error(c, admin_id, exclude=0):
    cap = int((g.limits or {}).get("max_api_keys") or 0)
    if cap and _my_active_keys(c, admin_id, exclude) >= cap:
        return f"سقف تعداد کلید فعال ({cap}) پر شده است؛ یکی را غیرفعال کنید"
    return None


def _my_rate_cap():
    return int((g.limits or {}).get("api_rate_limit_cap") or 0) or 10000


@app.get("/api/my-api-keys")
@auth()
def my_api_keys_list():
    aid = _my_admin_id()
    if not aid: return jsonify(error="این بخش مخصوص حساب ادمین است"), 403
    with db() as c:
        rows = c.execute("""SELECT k.id,k.name,k.key_prefix,k.permissions,k.created_at,k.expires_at,k.last_used_at,
            k.last_used_ip,k.is_active,k.rate_limit,
            CASE WHEN k.created_by LIKE 'self:%' THEN 0 ELSE 1 END AS owner_managed,
            (SELECT COUNT(*) FROM api_request_logs l WHERE l.api_key_id=k.id) AS request_count
            FROM api_keys k WHERE k.owner_admin_id=? ORDER BY k.id DESC""", (aid,)).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        try: item["permissions"] = json.loads(item["permissions"] or "[]")
        except Exception: item["permissions"] = []
        item["is_active"] = bool(item["is_active"])
        item["owner_managed"] = bool(item["owner_managed"])
        item["status"] = "expired" if item["expires_at"] and int(item["expires_at"]) <= int(time.time()) else ("active" if item["is_active"] else "disabled")
        out.append(item)
    return jsonify(ok=True, keys=out, limits=dict(max_api_keys=int((g.limits or {}).get("max_api_keys") or 0), rate_limit_cap=_my_rate_cap()),
                   allowed_permissions=sorted(_ADMIN_KEY_PERMISSIONS - ({"sales_read", "sales_write"} if not (g.perms or {}).get("manage_own_sales") else set())))


@app.post("/api/my-api-keys")
@auth()
def my_api_keys_create():
    aid = _my_admin_id()
    if not aid: return jsonify(error="این بخش مخصوص حساب ادمین است"), 403
    d = request.get_json(silent=True) or {}
    name = str(d.get("name") or "").strip()
    if not name or len(name) > 60:
        return jsonify(error="نام API باید بین ۱ تا ۶۰ نویسه باشد"), 400
    try: perms = _my_key_perms(d.get("permissions") or [])
    except ValueError as exc: return jsonify(error=str(exc)), 400
    if not perms: return jsonify(error="حداقل یک مجوز انتخاب کنید"), 400
    try:
        expires_at = int(d.get("expires_at") or 0)
        rate = int(d.get("rate_limit") or min(120, _my_rate_cap()))
    except (TypeError, ValueError):
        return jsonify(error="مقادیر عددی نامعتبر هستند"), 400
    if expires_at < 0 or (expires_at and expires_at <= int(time.time())):
        return jsonify(error="تاریخ انقضا باید در آینده باشد"), 400
    if not 1 <= rate <= _my_rate_cap():
        return jsonify(error=f"سقف درخواست در دقیقه باید بین ۱ تا {_my_rate_cap()} باشد"), 400
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        err = _my_key_limit_error(c, aid)
        if err: return jsonify(error=err), 400
        token = "amp_" + secrets.token_urlsafe(36)
        cur = c.execute("""INSERT INTO api_keys(name,key_hash,key_prefix,owner_admin_id,permissions,created_at,
            expires_at,is_active,rate_limit,created_by) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (name, hashlib.sha256(token.encode()).hexdigest(), token[:12], aid, json.dumps(perms),
             int(time.time()), expires_at, 1, rate, "self:" + session["u"]["name"]))
        key_id = cur.lastrowid
    audit("my_api_key_create", f"{key_id}:{name}")
    return jsonify(ok=True, id=key_id, name=name, api_key=token, permissions=perms,
                   message="این کلید فقط همین یک‌بار نمایش داده می‌شود"), 201


@app.put("/api/my-api-keys/<int:key_id>")
@auth()
def my_api_keys_update(key_id):
    aid = _my_admin_id()
    if not aid: return jsonify(error="این بخش مخصوص حساب ادمین است"), 403
    d = request.get_json(silent=True) or {}
    fields, values = [], []
    if "name" in d:
        name = str(d.get("name") or "").strip()
        if not name or len(name) > 60: return jsonify(error="نام نامعتبر است"), 400
        fields.append("name=?"); values.append(name)
    if "permissions" in d:
        try: perms = _my_key_perms(d["permissions"])
        except ValueError as exc: return jsonify(error=str(exc)), 400
        if not perms: return jsonify(error="حداقل یک مجوز انتخاب کنید"), 400
        fields.append("permissions=?"); values.append(json.dumps(perms))
    if "expires_at" in d:
        try: expiry = int(d.get("expires_at") or 0)
        except (TypeError, ValueError): return jsonify(error="تاریخ انقضا نامعتبر است"), 400
        if expiry < 0 or (expiry and expiry <= int(time.time())): return jsonify(error="تاریخ انقضا باید در آینده باشد"), 400
        fields.append("expires_at=?"); values.append(expiry)
    if "rate_limit" in d:
        try: limit = int(d["rate_limit"])
        except (TypeError, ValueError): return jsonify(error="Rate Limit نامعتبر است"), 400
        if not 1 <= limit <= _my_rate_cap(): return jsonify(error=f"Rate Limit باید بین ۱ تا {_my_rate_cap()} باشد"), 400
        fields.append("rate_limit=?"); values.append(limit)
    activate = False
    if "is_active" in d:
        if d["is_active"] not in (True, False, 0, 1): return jsonify(error="وضعیت فعال‌بودن نامعتبر است"), 400
        activate = bool(d["is_active"])
        fields.append("is_active=?"); values.append(int(activate))
    if not fields: return jsonify(error="تغییری ارسال نشده است"), 400
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT is_active,expires_at FROM api_keys WHERE id=? AND owner_admin_id=? AND created_by LIKE 'self:%'", (key_id, aid)).fetchone()
        if not row:
            return jsonify(error="API Key پیدا نشد"), 404
        future_active = bool(d.get("is_active", row["is_active"]))
        future_expiry = int(d.get("expires_at", row["expires_at"]) or 0)
        if future_active and (not future_expiry or future_expiry > int(time.time())):
            err = _my_key_limit_error(c, aid, exclude=key_id)
            if err: return jsonify(error=err), 400
        c.execute("UPDATE api_keys SET " + ",".join(fields) + " WHERE id=? AND owner_admin_id=? AND created_by LIKE 'self:%'", values + [key_id, aid])
    audit("my_api_key_update", key_id)
    return jsonify(ok=True)


@app.delete("/api/my-api-keys/<int:key_id>")
@auth()
def my_api_keys_delete(key_id):
    aid = _my_admin_id()
    if not aid: return jsonify(error="این بخش مخصوص حساب ادمین است"), 403
    with db() as c:
        cur = c.execute("UPDATE api_keys SET is_active=0 WHERE id=? AND owner_admin_id=? AND created_by LIKE 'self:%'", (key_id, aid))
    if not cur.rowcount: return jsonify(error="API Key پیدا نشد"), 404
    audit("my_api_key_revoke", key_id)
    return jsonify(ok=True)


@app.delete("/api/my-api-keys/<int:key_id>/permanent")
@auth()
def my_api_keys_delete_permanently(key_id):
    """Permanently remove only the signed-in admin's own API key and its history."""
    aid = _my_admin_id()
    if not aid:
        return jsonify(error="این بخش مخصوص حساب ادمین است"), 403
    with db() as c:
        row = c.execute(
            "SELECT id,name FROM api_keys WHERE id=? AND owner_admin_id=? AND created_by LIKE 'self:%'",
            (key_id, aid)
        ).fetchone()
        if not row:
            return jsonify(error="API Key پیدا نشد"), 404
        c.execute("DELETE FROM api_request_logs WHERE api_key_id=?", (key_id,))
        c.execute("DELETE FROM api_rate_windows WHERE key_id=?", (key_id,))
        c.execute("DELETE FROM api_keys WHERE id=? AND owner_admin_id=? AND created_by LIKE 'self:%'", (key_id, aid))
    audit("my_api_key_delete", f"{key_id}:{row['name']}")
    return jsonify(ok=True, deleted=True)


@app.get("/api/my-api-keys/<int:key_id>/logs")
@auth()
def my_api_keys_logs(key_id):
    aid = _my_admin_id()
    if not aid: return jsonify(error="این بخش مخصوص حساب ادمین است"), 403
    with db() as c:
        if not c.execute("SELECT 1 FROM api_keys WHERE id=? AND owner_admin_id=?", (key_id, aid)).fetchone():
            return jsonify(error="API Key پیدا نشد"), 404
        rows = c.execute("""SELECT created_at,method,path,status_code,ip,request_id,duration_ms
                            FROM api_request_logs WHERE api_key_id=? ORDER BY id DESC LIMIT 200""", (key_id,)).fetchall()
    return jsonify([dict(r) for r in rows])


@app.get("/api/bot/ping")
@auth()
def bot_ping():
    """تست اتصال ربات: توکن درست باشد، پنل‌ها و آدرس لینک اشتراک را برمی‌گرداند."""
    with db() as c:
        ps = [dict(r) for r in c.execute("SELECT id,name FROM panels ORDER BY id")]
    out = dict(ok=1, who=session["u"]["name"], panels=ps, sub_base=sub_prefix(), api_version=1,
               auth="api_key" if g.get("legacy_key_id") else ("bot_key" if g.get("is_bot") else "session"))
    if g.get("legacy_key_id"):
        out.update(key_name=g.get("legacy_key_name"), permissions=g.get("legacy_key_perms") or [])
    return jsonify(out)


# Telegram backup configuration is persisted in SQLite; token and archive password are encrypted.
_BACKUP_INTERVALS = {1, 3, 6, 12, 24}
_backup_lock = threading.Lock()

def _setting_get(key, default=""):
    with db() as c:
        r = c.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default

def _setting_set(values):
    with db() as c:
        c.executemany("INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      [(k, str(v)) for k,v in values.items()])

def _backup_state():
    iv = int(num(_setting_get("telegram_interval", "6"), 6))
    return {"configured": bool(_setting_get("telegram_token") and _setting_get("telegram_chat_id")),
            "token_set": bool(_setting_get("telegram_token")), "chat_id": _setting_get("telegram_chat_id"),
            "interval": iv if iv in _BACKUP_INTERVALS else 6, "enabled": _setting_get("telegram_enabled") == "1",
            "last_success": int(num(_setting_get("telegram_last_success"), 0)),
            "last_attempt": int(num(_setting_get("telegram_last_attempt"), 0)),
            "next_run": int(num(_setting_get("telegram_next_run"), 0)),
            "status": _setting_get("telegram_status", "not_configured"),
            "last_error": _setting_get("telegram_last_error"),
            "report_enabled": _setting_get("telegram_report_enabled") == "1",
            "report_schedule": _setting_get("telegram_report_schedule", "@every 1h"),
            "events": json.loads(_setting_get("telegram_events", "{}") or "{}"),
            "cpu_threshold": int(num(_setting_get("telegram_cpu_threshold", "80"), 80, 1, 100)),
            "memory_threshold": int(num(_setting_get("telegram_memory_threshold", "80"), 80, 1, 100)),
            "failed_checks": int(num(_setting_get("telegram_failed_checks", "1"), 1, 1, 20))}

def _claim_backup_lease():
    now = int(time.time())
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT value FROM app_settings WHERE key='telegram_lock_until'").fetchone()
        until = int(num(row["value"] if row else "0", 0))
        if until > now:
            c.rollback()
            return False
        c.execute("INSERT INTO app_settings(key,value) VALUES('telegram_lock_until',?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(now + 180),))
        c.commit()
        return True


def _send_telegram_backup(manual=False):
    if not _backup_lock.acquire(False):
        raise XErr("یک عملیات بکاپ دیگر در حال اجراست")
    lease = False
    try:
        lease = _claim_backup_lease()
        if not lease:
            raise XErr("یک عملیات بکاپ دیگر در حال اجراست؛ کمی بعد تلاش کنید")
        token = dec(_setting_get("telegram_token"))
        chat = _setting_get("telegram_chat_id").strip()
        if not token or not chat: raise XErr("توکن ربات و Chat ID مقصد را تنظیم کنید")
        _setting_set({"telegram_status":"running", "telegram_last_attempt":int(time.time()), "telegram_last_error":""})
        name, raw = _build_db_backup()
        if len(raw) > 49*1024*1024: raise XErr("فایل بکاپ از محدودیت امن ۴۹ مگابایت بیشتر است")
        try:
            counts = {}
            try:
                with db() as _c:
                    counts = {k: _c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for k, t in (("admins", "admins"), ("clients", "clients"), ("panels", "panels"))}
            except Exception:
                counts = {}
            _nxt = ""
            if _setting_get("telegram_enabled") == "1":
                _nxt = time.strftime("%Y-%m-%d %H:%M", time.localtime(int(time.time()) + int(num(_setting_get("telegram_interval", "6"), 6)) * 3600))
            caption = tgfmt.backup_caption(when=_tg_now(), name=name, size_bytes=len(raw), encrypted=False,
                                           manual=manual, host=_tg_host(), counts=counts, next_run=_nxt)
            r = requests.post(_tg_url(token,"sendDocument"),proxies=_tg_proxies(),
                data={"chat_id":chat,"caption":caption,"parse_mode":"HTML"},
                files={"document":(name,io.BytesIO(raw),"application/vnd.sqlite3")},timeout=(10,90))
            try:
                j = r.json()
            except ValueError:
                j = {}
        except requests.RequestException as e:
            raise XErr("ارتباط با Telegram ناموفق بود: "+_tg_classify(e))
        except Exception as e:
            log.exception("Unexpected Telegram request error")
            raise XErr("ارسال فایل به Telegram ناموفق بود")
        if r.status_code != 200 or not isinstance(j,dict) or not j.get("ok"):
            desc = j.get("description") if isinstance(j,dict) else None
            raise XErr("Telegram API ("+str(r.status_code)+"): "+str(desc or "پاسخ نامعتبر از تلگرام")[:250])
        doc = (j.get("result") or {}).get("document") or {}
        if not doc.get("file_id"): raise XErr("تحویل فایل توسط Telegram تأیید نشد")
        now=int(time.time()); interval=int(num(_setting_get("telegram_interval","6"),6))
        _setting_set({"telegram_status":"success","telegram_last_success":now,"telegram_last_error":"",
                      "telegram_next_run":now+interval*3600 if _setting_get("telegram_enabled")=="1" else 0})
        log.info("Telegram backup delivered: file_id=%s bytes=%s",str(doc["file_id"])[:24],len(raw))
        try: audit("telegram_backup","manual_success" if manual else "scheduled_success")
        except Exception: pass
        return {"ok":True,"name":name,"size":len(raw)}
    except Exception as e:
        msg=str(e)[:400]; _setting_set({"telegram_status":"failed","telegram_last_error":msg})
        log.warning("Telegram backup failed: %s",msg)
        try: audit("telegram_backup_failed",msg[:160])
        except Exception: pass
        raise
    finally:
        if lease:
            try: _setting_set({"telegram_lock_until": 0})
            except Exception: log.exception("Could not release Telegram backup lease")
        _backup_lock.release()

@app.get("/api/telegram-backup")
@auth(owner=True)
def telegram_backup_get():
    return jsonify(_backup_state())

@app.post("/api/telegram-backup")
@auth(owner=True)
def telegram_backup_save():
    d=request.get_json(silent=True) or {}
    token=str(d.get("token") or "").strip()
    chat=str(d.get("chat_id") or "").strip()
    pw=str(d.get("backup_password") or "")
    interval=int(num(d.get("interval"),0)); enabled=bool(d.get("enabled"))
    if interval not in _BACKUP_INTERVALS: return jsonify(error="فاصله باید ۱، ۳، ۶، ۱۲ یا ۲۴ ساعت باشد"),400
    if not token: token=dec(_setting_get("telegram_token")) if _setting_get("telegram_token") else ""
    if not pw: pw=dec(_setting_get("telegram_password")) if _setting_get("telegram_password") else ""
    if enabled and (not token or not chat): return jsonify(error="توکن ربات و Chat ID لازم است"),400
    schedule=str(d.get("report_schedule") or _setting_get("telegram_report_schedule","@every 1h")).strip()
    if not _valid_telegram_schedule(schedule):
        return jsonify(error="زمان‌بندی گزارش باید @every 1h یا عبارت معتبر پنج‌فیلدی cron باشد"),400
    events=d.get("events") if isinstance(d.get("events"),dict) else {}
    allowed_events={"outbound_down","outbound_up","xray_crash","nodes_down","nodes_up","cpu_high","memory_high"}
    event_values={k:("1" if bool(events.get(k)) else "0") for k in allowed_events}
    cpu_threshold=int(num(d.get("cpu_threshold"),80,1,100))
    memory_threshold=int(num(d.get("memory_threshold"),80,1,100))
    failed_checks=int(num(d.get("failed_checks"),1,1,20))
    now=int(time.time())
    _setting_set({"telegram_token":enc(token) if token else "", "telegram_chat_id":chat,
        "telegram_password":enc(pw) if pw else "", "telegram_interval":interval,
        "telegram_enabled":"1" if enabled else "0",
        "telegram_next_run":now+interval*3600 if enabled else 0,
        "telegram_report_enabled":"1" if bool(d.get("report_enabled")) else "0",
        "telegram_report_schedule":schedule,
        "telegram_events":json.dumps({k:bool(v=="1") for k,v in event_values.items()}),
        "telegram_cpu_threshold":cpu_threshold,"telegram_memory_threshold":memory_threshold,
        "telegram_failed_checks":failed_checks,"telegram_report_last":_setting_get("telegram_report_last","0")})
    audit("telegram_backup_settings","enabled" if enabled else "disabled")
    return jsonify(ok=True,settings=_backup_state())

@app.post("/api/telegram-backup/test")
@auth(owner=True)
def telegram_backup_test():
    try: return jsonify(result=_send_telegram_backup(True), settings=_backup_state())
    except XErr as e: return jsonify(error=str(e),settings=_backup_state()),502
    except Exception:
        log.exception("Unexpected Telegram backup error")
        return jsonify(error="خطای داخلی هنگام ساخت یا ارسال بکاپ",settings=_backup_state()),500

def _telegram_scheduler():
    while True:
        try:
            if _setting_get("telegram_enabled")=="1":
                now=int(time.time()); due=int(num(_setting_get("telegram_next_run"),0))
                if due and due<=now:
                    interval=int(num(_setting_get("telegram_interval","6"),6))
                    with db() as c:
                        c.execute("BEGIN IMMEDIATE")
                        row=c.execute("SELECT value FROM app_settings WHERE key='telegram_next_run'").fetchone()
                        actual=int(num(row["value"] if row else "0",0))
                        claimed=bool(actual and actual<=int(time.time()))
                        if claimed: c.execute("UPDATE app_settings SET value=? WHERE key='telegram_next_run'",(str(int(time.time())+interval*3600),))
                        c.commit()
                    if claimed:
                        try: _send_telegram_backup(False)
                        except Exception: _setting_set({"telegram_next_run":int(time.time())+interval*3600})
            if _setting_get("telegram_report_enabled") == "1":
                schedule = _setting_get("telegram_report_schedule", "@every 1h")
                due_rule = _telegram_schedule_due(schedule)
                now = int(time.time())
                last = _setting_get("telegram_report_last", "0")
                if isinstance(due_rule, bool):
                    minute_key = time.strftime("%Y%m%d%H%M", time.localtime(now))
                    should_send = due_rule and last != minute_key
                    next_mark = minute_key
                elif isinstance(due_rule, int):
                    should_send = now - int(num(last, 0)) >= due_rule
                    next_mark = str(now)
                else:
                    should_send = False; next_mark = last
                if should_send:
                    _setting_set({"telegram_report_last": next_mark})
                    try:
                        msg = _tg_report_message()
                        _telegram_send_text(msg)
                    except Exception: log.exception("Telegram periodic report failed")
            try: _sales_tg_tick()
            except Exception: log.exception("Sales Telegram tick failed")
            time.sleep(10)
        except Exception:
            log.exception("Telegram scheduler iteration failed"); time.sleep(15)

def _start_telegram_scheduler():
    if not any(t.name=="ampanel-telegram-scheduler" and t.is_alive() for t in threading.enumerate()):
        threading.Thread(target=_telegram_scheduler,name="ampanel-telegram-scheduler",daemon=True).start()

# ---------- Automatic cleanup of ended clients ----------
# Owner-configurable: ended clients (expired date and/or traffic exhausted) are deleted from
# 3x-ui (+ AMPanel) once they have been ended for N days.  Safety rules:
#   * only panels whose latest sync is fully healthy are evaluated (never delete on stale/partial data);
#   * the countdown of clients that were already ended when the feature is enabled starts at activation;
#   * a renewed / topped-up client leaves the "ended" state and its countdown is dropped;
#   * a registered user on several panels is one user: it is deleted only when it is ended on every
#     panel that still lists it and all of its bound panels could be checked;
#   * the live panel is authoritative: expiry/quota 0 there means unlimited;
#   * at most `max_per_run` deletions per run; a DB lease keeps multiple workers from racing.
_CLEANUP_KEY = "auto_cleanup"
_CLEANUP_INTERVAL = 900          # seconds between scheduler checks
_CLEANUP_DEFAULTS = {"enabled": False, "days": 7, "expired": True, "exhausted": True,
                     "include_external": False, "max_per_run": 50, "enabled_at": 0}
_cleanup_run_lock = threading.Lock()


def _cleanup_cfg():
    try:
        saved = json.loads(_setting_get(_CLEANUP_KEY, "") or "{}")
    except (TypeError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    cfg = dict(_CLEANUP_DEFAULTS)
    cfg.update({k: saved[k] for k in _CLEANUP_DEFAULTS if k in saved})
    cfg["enabled"] = bool(cfg["enabled"])
    cfg["expired"] = bool(cfg["expired"])
    cfg["exhausted"] = bool(cfg["exhausted"])
    cfg["include_external"] = bool(cfg["include_external"])
    cfg["days"] = int(num(cfg["days"], 7, 1, 365))
    cfg["max_per_run"] = int(num(cfg["max_per_run"], 50, 1, 500))
    cfg["enabled_at"] = int(num(cfg["enabled_at"], 0))
    return cfg


def _audit_system(action, target="", ok=True, detail=""):
    """Audit row for background jobs (no request/session context)."""
    with db() as c:
        c.execute("INSERT INTO audit(ts,actor,action,target,ip,outcome,request_id,detail) VALUES(?,?,?,?,?,?,?,?)",
                  (int(time.time()), "auto-cleanup", action, str(target)[:200], "-", 1 if ok else 0, "", str(detail)[:500]))


def _cleanup_evaluate(cfg, now=None, live=False, record=False):
    """Find ended clients and when each is due. Returns (rows, skipped_panels).

    live=True forces a fresh panel fetch (scheduler); otherwise cached snapshots are used (preview).
    record=True persists first-seen timestamps / drops countdowns of clients that are no longer ended."""
    now = int(now or time.time())
    with db() as c:
        panels = [dict(r) for r in c.execute("SELECT id,name FROM panels ORDER BY id")]
        local, bound = {}, {}     # e-mail -> AMPanel record / panel ids it is registered on
        for r in c.execute("SELECT * FROM clients"):
            ck = str(r["email"] or "").strip().casefold()
            local[ck] = dict(r)
            if r["panel_id"]:
                bound.setdefault(ck, set()).add(int(r["panel_id"]))
        for r in c.execute("SELECT email,panel_id FROM client_panel_bindings"):
            bound.setdefault(str(r["email"] or "").strip().casefold(), set()).add(int(r["panel_id"]))
        state = {(r["panel_id"], r["email"]): dict(r) for r in c.execute("SELECT * FROM client_ended_state")}
    rows, skipped, seen_ended, healthy = [], [], set(), set()
    floor = cfg["enabled_at"] or now
    alive = set()     # registered users that still have service (or cannot be checked) somewhere
    for p in panels:
        pid = p["id"]
        # A cleanup run must not inspect an old snapshot just because another
        # background refresh is already in flight. refresh_now() returns immediately
        # in that case; refresh_force() waits and obtains a fresh snapshot.
        if live:
            try:
                try:
                    snap = SYNC.refresh_force(pid, timeout=90.0)
                except AttributeError:
                    snap = SYNC.refresh_now(pid)  # compatibility with older adapters
            except TimeoutError:
                snap = None           # one busy panel must not abort the run for all the others
        else:
            snap = SYNC.ensure(pid)
        if (not snap or snap.get("status") != "connected" or snap.get("stale")
                or snap.get("dirty") or not snap.get("last_sync")):
            skipped.append(dict(panel_id=pid, name=p["name"]))
            alive.update(ck for ck, ids in bound.items() if pid in ids)
            alive.update(str(e).casefold() for e in ((snap or {}).get("clients") or {}))
            continue
        healthy.add(pid)
        for key, s in (snap.get("clients") or {}).items():
            email = str(s.get("email") or key).strip()
            if not email:
                continue
            ck = email.casefold()
            row = local.get(ck)
            if row is None and not cfg["include_external"]:
                continue
            # No fallback to the local record: after a renewal made on the panel itself the old
            # local values would delete a user who is now unlimited.
            exp_ms = int(num(s.get("expiryTime"), 0))
            quota = num(s.get("total"), 0)
            used = num(s.get("up"), 0) + num(s.get("down"), 0)
            reasons = []
            if cfg["expired"] and exp_ms > 0 and exp_ms / 1000 < now:
                reasons.append("expired")
            if cfg["exhausted"] and quota > 0 and used >= quota:
                reasons.append("exhausted")
            if not reasons:
                if row is not None:
                    alive.add(ck)
                continue
            seen_ended.add((pid, ck))
            st = state.get((pid, ck))
            first_seen = st["first_seen"] if st else now
            starts = []
            if "expired" in reasons:
                starts.append(exp_ms // 1000)
            if "exhausted" in reasons:
                starts.append(first_seen)
            ended_at = min(starts)
            due = max(ended_at, floor) + cfg["days"] * 86400
            rows.append(dict(email=email, panel_id=pid, panel=p["name"], external=row is None,
                             reason="+".join(reasons), ended_at=ended_at, delete_at=due, due=due <= now,
                             inbound=s.get("inbound"), uid=s.get("uid") or "",
                             admin_id=row["admin_id"] if row else 0))
    if record:
        with db() as c:
            for r in rows:
                c.execute("INSERT INTO client_ended_state(panel_id,email,reason,first_seen) VALUES(?,?,?,?) "
                          "ON CONFLICT(panel_id,email) DO UPDATE SET reason=excluded.reason",
                          (r["panel_id"], r["email"].casefold(), r["reason"], now))
            for (pid, ck) in state:
                if pid in healthy and (pid, ck) not in seen_ended:
                    c.execute("DELETE FROM client_ended_state WHERE panel_id=? AND email=?", (pid, ck))
    rows = [r for r in rows if r["external"] or r["email"].casefold() not in alive]
    latest = {}       # one user on several panels becomes due when the last panel is due
    for r in rows:
        if not r["external"]:
            ck = r["email"].casefold()
            latest[ck] = max(latest.get(ck, 0), r["delete_at"])
    for r in rows:
        if not r["external"]:
            r["delete_at"] = latest[r["email"].casefold()]
            r["due"] = r["delete_at"] <= now
    rows.sort(key=lambda r: (r["delete_at"], r["email"].casefold()))
    return rows, skipped


def _cleanup_delete(r):
    """Delete one client from one panel (3x-ui or PasarGuard). Raises on failure.

    Only that panel's local data is removed; the user record is handled by _cleanup_delete_user."""
    p = panel_row(r["panel_id"])
    if not p:
        raise XErr("پنل پیدا نشد")
    pid, email = p["id"], r["email"]
    with db() as c:
        row = c.execute("SELECT inbound,uid FROM clients WHERE panel_id=? AND lower(email)=lower(?)",
                        (pid, email)).fetchone()
        binding = c.execute("SELECT remote_id FROM client_panel_bindings WHERE panel_id=? AND lower(email)=lower(?)",
                            (pid, email)).fetchone()
    if str(p.get("ptype") or "xui").strip().lower() == "pasarguard":
        _delete_on_panel(pid, email, remote_id=(binding["remote_id"] if binding else "") or "")
    else:
        ib = row["inbound"] if row and row["inbound"] else r.get("inbound")
        uid = row["uid"] if row and row["uid"] else r.get("uid")
        _del_client_remote(p, email, ib, uid)
    IBC.pop(pid, None); CLC.pop(pid, None); _snap_dirty(pid)
    with db() as c:
        for t in ("client_panel_bindings", "client_resource_bindings", "client_usage_snapshots",
                  "admin_usage_state", "external_client_coefficients", "client_ended_state"):
            c.execute(f"DELETE FROM {t} WHERE panel_id=? AND lower(email)=lower(?)", (pid, email))


def _cleanup_delete_user(group):
    """Delete one user from every panel in ``group``. Raises if any panel failed.

    The AMPanel record is removed only when all panels succeeded; otherwise it stays (pointing at
    a panel that still has the user) so the next run retries."""
    email, errors, failed = group[0]["email"], [], []
    for r in group:
        try:
            _cleanup_delete(r)
        except Exception as exc:
            errors.append(f"{r['panel']}: {str(exc)[:120]}")
            failed.append(r)
    if not group[0]["external"]:
        with db() as c:
            if not failed:
                c.execute("DELETE FROM clients WHERE lower(email)=lower(?)", (email,))
                for t in ("client_panel_bindings", "client_resource_bindings", "client_usage_snapshots"):
                    c.execute(f"DELETE FROM {t} WHERE lower(email)=lower(?)", (email,))
            else:
                row = c.execute("SELECT panel_id FROM clients WHERE lower(email)=lower(?)", (email,)).fetchone()
                if row and row["panel_id"] not in {r["panel_id"] for r in failed}:
                    c.execute("UPDATE clients SET panel_id=?,inbound=?,inbounds=NULL WHERE lower(email)=lower(?)",
                              (failed[0]["panel_id"], int(num(failed[0].get("inbound"), 0)), email))
    if errors:
        raise XErr("; ".join(errors))


def _cleanup_claim_lease(seconds=600):
    now = int(time.time())
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT value FROM app_settings WHERE key='auto_cleanup_lock_until'").fetchone()
        if int(num(row["value"] if row else "0", 0)) > now:
            c.rollback()
            return False
        c.execute("INSERT INTO app_settings(key,value) VALUES('auto_cleanup_lock_until',?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(now + seconds),))
        c.commit()
        return True


def _cleanup_run(manual=False):
    """One cleanup pass. Returns the summary dict that is also stored as 'last run'."""
    if not _cleanup_run_lock.acquire(False):
        raise XErr("پاک‌سازی در حال اجراست")
    leased = False
    try:
        leased = _cleanup_claim_lease()
        if not leased:
            raise XErr("پاک‌سازی روی یک worker دیگر در حال اجراست")
        cfg = _cleanup_cfg()
        now = int(time.time())
        summary = dict(at=now, manual=bool(manual), deleted=0, failed=0, pending=0, skipped_panels=0,
                       errors=[], emails=[])
        rows, skipped = _cleanup_evaluate(cfg, now, live=True, record=True)
        summary["skipped_panels"] = len(skipped)
        users = {}
        for r in rows:
            key = (r["panel_id"] if r["external"] else 0, r["email"].casefold())
            users.setdefault(key, []).append(r)
        due = [g for g in users.values() if g[0]["due"]]
        summary["pending"] = len(users) - len(due)
        # max_per_run limits successful deletions: users that keep failing must not occupy the
        # head of the queue forever. The deadline keeps a pass inside the 600s lease.
        deadline, tried = time.monotonic() + 300, 0
        for group in due:
            if summary["deleted"] >= cfg["max_per_run"] or time.monotonic() > deadline:
                break
            tried += 1
            r = group[0]
            panels = ",".join(x["panel"] for x in group)
            try:
                _cleanup_delete_user(group)
                summary["deleted"] += 1
                if len(summary["emails"]) < 20:
                    summary["emails"].append(r["email"])
                _audit_system("client_auto_delete", f"{r['email']} @ {panels}",
                              detail=f"reason={r['reason']} days={cfg['days']}")
            except Exception as exc:
                summary["failed"] += 1
                if len(summary["errors"]) < 5:
                    summary["errors"].append(f"{r['email']}: {str(exc)[:120]}")
                log.warning("auto-cleanup delete failed email=%s: %s", r["email"], str(exc)[:160])
                try:
                    _audit_system("client_auto_delete", r["email"], ok=False, detail=str(exc)[:200])
                except Exception:
                    pass
        summary["pending"] += len(due) - tried
        _setting_set({"auto_cleanup_last": json.dumps(summary, ensure_ascii=False)})
        if summary["deleted"] or summary["failed"]:
            log.info("auto-cleanup deleted=%s failed=%s pending=%s", summary["deleted"], summary["failed"], summary["pending"])
        return summary
    finally:
        if leased:
            try:
                _setting_set({"auto_cleanup_lock_until": 0})
            except Exception:
                log.exception("Could not release auto-cleanup lease")
        _cleanup_run_lock.release()


def _cleanup_state_payload(preview_limit=200):
    cfg = _cleanup_cfg()
    rows, skipped = _cleanup_evaluate(cfg)
    try:
        last = json.loads(_setting_get("auto_cleanup_last", "") or "null")
    except (TypeError, ValueError):
        last = None
    now = int(time.time())
    return dict(settings=cfg, last_run=last, interval_minutes=_CLEANUP_INTERVAL // 60, now=now,
                preview=[{k: r[k] for k in ("email", "panel", "panel_id", "external", "reason", "ended_at", "delete_at", "due")}
                         for r in rows[:preview_limit]],
                preview_total=len(rows), due_total=sum(1 for r in rows if r["due"]),
                skipped_panels=[s["name"] for s in skipped])


@app.get("/api/auto-cleanup")
@auth(owner=True)
def auto_cleanup_get():
    return jsonify(_cleanup_state_payload())


@app.post("/api/auto-cleanup")
@auth(owner=True)
def auto_cleanup_save():
    d = request.get_json(silent=True) or {}
    try:
        days = int(d.get("days"))
        max_per_run = int(d.get("max_per_run", 50))
    except (TypeError, ValueError):
        return jsonify(error="تعداد روز و سقف حذف باید عدد صحیح باشند"), 400
    if not 1 <= days <= 365:
        return jsonify(error="تعداد روز باید بین ۱ تا ۳۶۵ باشد"), 400
    if not 1 <= max_per_run <= 500:
        return jsonify(error="سقف حذف در هر اجرا باید بین ۱ تا ۵۰۰ باشد"), 400
    enabled = bool(d.get("enabled"))
    expired, exhausted = bool(d.get("expired", True)), bool(d.get("exhausted", True))
    if enabled and not (expired or exhausted):
        return jsonify(error="حداقل یکی از شرط‌های «پایان تاریخ» یا «اتمام حجم» را فعال کنید"), 400
    old = _cleanup_cfg()
    enabled_at = old["enabled_at"] if (old["enabled"] and enabled) else (int(time.time()) if enabled else 0)
    cfg = dict(enabled=enabled, days=days, expired=expired, exhausted=exhausted,
               include_external=bool(d.get("include_external")), max_per_run=max_per_run, enabled_at=enabled_at)
    # Enabling cleanup should wake the scheduler promptly instead of waiting
    # for a stale next-run timestamp left by a previous enable/disable cycle.
    _setting_set({_CLEANUP_KEY: json.dumps(cfg),
                  "auto_cleanup_next_run": 0 if enabled else _setting_get("auto_cleanup_next_run", 0)})
    audit("auto_cleanup_settings", "enabled" if enabled else "disabled",
          detail=f"days={days} expired={expired} exhausted={exhausted} external={cfg['include_external']} max={max_per_run}")
    return jsonify(ok=True, **_cleanup_state_payload())


@app.post("/api/auto-cleanup/run")
@auth(owner=True)
def auto_cleanup_run():
    d = request.get_json(silent=True) or {}
    if d.get("confirm") is not True:
        return jsonify(error="تأیید اجرا لازم است"), 400
    if not _cleanup_cfg()["enabled"]:
        return jsonify(error="پاک‌سازی خودکار غیرفعال است"), 400
    try:
        result = _cleanup_run(manual=True)
    except XErr as exc:
        return jsonify(error=str(exc)), 409
    audit("auto_cleanup_run", "manual", detail=f"deleted={result['deleted']} failed={result['failed']}")
    return jsonify(ok=True, result=result, **_cleanup_state_payload())


def _cleanup_scheduler():
    time.sleep(30)               # let the first panel syncs settle after start-up
    while True:
        try:
            if _cleanup_cfg()["enabled"]:
                due = int(num(_setting_get("auto_cleanup_next_run"), 0))
                if due <= time.time():
                    _setting_set({"auto_cleanup_next_run": int(time.time()) + _CLEANUP_INTERVAL})
                    try:
                        _cleanup_run(manual=False)
                    except XErr:
                        pass      # another worker holds the lease
        except Exception:
            log.exception("auto-cleanup iteration failed")
        time.sleep(60)


def _start_cleanup_scheduler():
    if not any(t.name == "ampanel-auto-cleanup" and t.is_alive() for t in threading.enumerate()):
        threading.Thread(target=_cleanup_scheduler, name="ampanel-auto-cleanup", daemon=True).start()


_start_telegram_scheduler()
_start_cleanup_scheduler()
_start_monitor()
_start_usage_poller()
_start_mp_quota_loop()

# ---- Blueprint registration (gradual decomposition; see docs/REFACTORING.md) ----
# Each factory receives its collaborators (auth, helpers, log) instead of
# importing app.py, keeping the extraction free of circular imports.
from blueprints.system import create_system_bp
app.register_blueprint(create_system_bp(auth=auth, local_metrics=_local_metrics, log=log))
def _session_password_ok(user, password):
    if user["role"] == "owner":
        return secrets.compare_digest(password.encode(), OWNER_PASS.encode())
    with db() as c:
        r = c.execute("SELECT pw FROM admins WHERE id=?", (user["id"],)).fetchone()
    return bool(r) and _pw_ok(r["pw"], password)


app.register_blueprint(subbranding_admin.create_blueprint(auth, _setting_get, _sub_env_branding, audit))
app.register_blueprint(totp2fa.create_blueprint(auth, _session_password_ok, blocked, fail, audit))

from api_v1 import create_api_v1_bp
app.register_blueprint(create_api_v1_bp(
    db=db, pwv=pwv, clients_list=clients_list, clients_add=clients_add,
    clients_edit=clients_edit, clients_del=clients_del, panel_row=panel_row,
    inbounds=inbounds, admin_allows=admin_allows, xui=xui, audit=audit, has_perm=has_perm, effective_policy_for=effective_policy_for, GB=GB,
    sales=dict(orders=sales_orders, edit=sales_order_edit, void=sales_order_void, payments=sales_order_payments,
               receivables=sales_receivables)
), url_prefix="/api/v1")

import stablevpn
app.register_blueprint(stablevpn.create_blueprint(sys.modules[__name__]))

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", 8080)))
