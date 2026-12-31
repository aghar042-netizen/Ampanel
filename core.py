"""Shared infrastructure extracted from app.py — phase 1 of the gradual
blueprint decomposition (see docs/REFACTORING.md).

This module must stay import-safe without Flask: background workers, the
migration runner, and the extracted blueprints all depend on it. It owns:

* the SQLite connection factory (WAL + busy_timeout + close-on-exit),
* panel-credential encryption (Fernet keyed from SECRET_KEY),
* the shared error types and logger,
* the endpoint-name -> permission map checked by the auth decorator.

app.py re-exports every name from here, so existing code and tests keep
working unchanged (`from core import db, enc, dec, XErr, ...`).
"""
import base64
import hashlib
import logging
import os
import sqlite3

from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger("ampanel")

# Captured once at import, exactly like app.DB, so later environment changes
# cannot redirect database access mid-process.
_DB_PATH = os.path.abspath(os.path.expanduser(os.getenv("DB_PATH", "panel.db")))


class XErr(RuntimeError):
    pass


class XNotFound(XErr):
    """مسیر API روی این نسخه از 3x-ui وجود ندارد (با «نشست منقضی» فرق دارد)."""


class _ClosingConn(sqlite3.Connection):
    """``with db() as c`` keeps the plain-sqlite3 commit/rollback semantics and
    additionally closes the connection when the block exits, so long-running
    processes (schedulers, sync workers) cannot leak file descriptors."""

    def __enter__(self):
        super().__enter__()
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            super().__exit__(exc_type, exc, tb)  # commit on success / rollback on error
        finally:
            self.close()


_WAL_SET = set()


def db(path=None):
    c = sqlite3.connect(path or _DB_PATH, timeout=10, factory=_ClosingConn)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA busy_timeout=10000")
    key = path or _DB_PATH
    if key not in _WAL_SET:
        try:
            # WAL lets the background samplers read while a request writes, and
            # writer contention is absorbed by busy_timeout. Migrations and the
            # portable backup use the sqlite backup API, which stays consistent
            # under WAL (a plain file copy would not; keep using src.backup(dst)).
            # journal_mode=WAL is persistent in the file, so it is issued once per
            # process instead of on every one of the hundreds of connections.
            c.execute("PRAGMA journal_mode=WAL")
            _WAL_SET.add(key)
        except sqlite3.Error:
            pass  # e.g. read-only media or an exotic filesystem: stay on the current mode
    try:
        c.execute("PRAGMA synchronous=NORMAL")   # safe with WAL; far fewer fsyncs per write
        c.execute("PRAGMA temp_store=MEMORY")
        c.execute("PRAGMA cache_size=-16000")    # ~16 MB page cache per connection
    except sqlite3.Error:
        pass
    return c


_F = None


def init_crypto(secret_key):
    """Derive the Fernet key used to encrypt stored panel credentials."""
    global _F
    _F = Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"xp-enc" + secret_key.encode()).digest()))


def enc(s):
    return "enc:" + _F.encrypt((s or "").encode()).decode()


def dec(s):
    if not s:
        return ""
    if not s.startswith("enc:"):
        return s
    try:
        return _F.decrypt(s[4:].encode()).decode()
    except InvalidToken:
        raise XErr("رمز ذخیره‌شده‌ی پنل با SECRET_KEY فعلی باز نمی‌شود؛ اتصال را دوباره ثبت کنید")


# ---------------------------------------------------------------------------
# Permission catalog
# ---------------------------------------------------------------------------
# Single source of truth for every capability that can be granted to an
# "admin" or a "manager" account. The frontend renders its settings screens
# from /api/permission-catalog, so adding an entry here (plus an enforcement
# point in app.py) is all that is needed to expose a new switch.
#
# Each entry: key, group, fa, en, fa/en hint, default for admin, default for manager.
PERMISSION_GROUPS = [
    ("clients", "کاربران", "Clients"),
    ("clientops", "عملیات کاربران", "Client operations"),
    ("links", "لینک‌ها و کانفیگ", "Links & configs"),
    ("finance", "گزارش و مالی", "Reports & finance"),
    ("monitor", "مانیتورینگ و سیستم", "Monitoring & system"),
    ("account", "حساب کاربری", "Own account"),
]

_P = [
    # key, group, fa, en, hint_fa, hint_en, admin, manager
    ("view_clients", "clients", "مشاهده کاربران", "View clients",
     "دیدن فهرست کاربران خودش", "See the list of own clients", True, True),
    ("create_clients", "clients", "ساخت کاربر", "Create clients",
     "ساخت کاربر جدید", "Create new clients", True, True),
    ("edit_clients", "clients", "ویرایش کاربران", "Edit clients",
     "دسترسی کلی به ویرایش؛ بدون آن هیچ‌کدام از گزینه‌های ویرایش کار نمی‌کند",
     "Master switch for editing; without it no edit option works", True, True),
    ("delete_clients", "clients", "حذف کاربران", "Delete clients",
     "حذف دائمی کاربر از پنل", "Permanently delete clients", True, False),
    ("edit_volume", "clientops", "تغییر حجم", "Change volume",
     "افزایش/کاهش حجم کاربر موجود", "Raise or lower an existing client's quota", True, True),
    ("edit_expiry", "clientops", "تغییر/تمدید انقضا", "Change / renew expiry",
     "تغییر تعداد روز یا تمدید کاربر", "Change days or renew a client", True, True),
    ("toggle_clients", "clientops", "فعال/غیرفعال کردن", "Enable / disable",
     "روشن و خاموش کردن کاربر", "Turn a client on or off", True, True),
    ("edit_advanced", "clientops", "تنظیمات پیشرفته کاربر", "Advanced client fields",
     "محدودیت IP، HWID، تلگرام‌آیدی، یادداشت، ریست ترافیک و تمدید خودکار",
     "IP limit, HWID, Telegram ID, comment, traffic reset, auto-renew", True, True),
    ("custom_identifiers", "clientops", "UUID و Sub ID دلخواه", "Custom UUID / Sub ID",
     "هنگام ساخت، شناسه دلخواه تعیین کند", "Set custom identifiers on creation", True, False),
    ("allow_unlimited_volume", "clientops", "حجم نامحدود", "Unlimited volume",
     "اجازه ساخت/تنظیم کاربر با حجم نامحدود", "May create or set clients with unlimited quota", True, True),
    ("allow_unlimited_days", "clientops", "زمان نامحدود", "Unlimited duration",
     "اجازه ساخت/تنظیم کاربر بدون تاریخ انقضا", "May create or set clients without expiry", True, True),
    ("bulk_change_inbounds", "clientops", "تغییر گروهی اینباند", "Bulk inbound change",
     "افزودن/حذف اینباند برای چند کاربر همزمان", "Add/remove inbounds for many clients at once", True, True),
    ("bulk_change_coef", "clientops", "تغییر گروهی ضریب", "Bulk coefficient change",
     "تغییر ضریب چند کاربر همزمان", "Change coefficient for many clients at once", True, False),
    ("refresh_clients", "clientops", "همگام‌سازی دستی", "Manual sync",
     "بروزرسانی زنده‌ی کاربران از پنل‌ها", "Force a live refresh from panels", True, True),
    ("view_online_clients", "clientops", "کاربران آنلاین", "Online clients",
     "دیدن کاربران آنلاین", "See who is online", True, True),
    ("view_sub_links", "links", "لینک اشتراک و QR", "Subscription link & QR",
     "دیدن/کپی لینک ساب و QR", "View/copy the subscription link and QR", True, True),
    ("view_configs", "links", "کانفیگ‌ها", "Raw configs",
     "دیدن لینک کانفیگ‌های هر کاربر", "View each client's raw config links", True, True),
    ("reset_sub_link", "links", "ریست ترافیک کاربر", "Reset client traffic",
     "صفر کردن ترافیک مصرفی کاربر (بدون کسر از اعتبار ادمین)", "Zero a client's used traffic (no deduction from admin credit)", True, False),
    ("view_reports", "finance", "گزارش‌ها و تاریخچه ترافیک", "Reports & traffic history",
     "نمودار و گزارش مصرف", "Usage charts and reports", True, True),
    ("view_usage_ledger", "finance", "دفتر مصرف و اعتبار", "Usage ledger",
     "ریز مصرف و کسر حجم حساب خودش", "Own usage and quota ledger", True, True),
    ("view_payments", "finance", "مشاهده پرداخت‌ها", "View payments",
     "دیدن پرداخت‌های ثبت‌شده‌ی خودش", "See own recorded payments", True, True),
    ("view_traffic_orders", "finance", "سفارش‌های خرید ترافیک", "Traffic orders",
     "دیدن سفارش‌ها و رسیدها", "See traffic orders and receipts", True, True),
    ("buy_bulk_traffic", "finance", "خرید ترافیک", "Buy traffic",
     "ثبت سفارش و ارسال مجدد رسید", "Place orders and resend receipts", True, False),
    ("manage_own_sales", "finance", "ثبت فروش شخصی", "Own sales ledger",
     "دفتر فروش جداگانه‌ی خودش؛ هیچ‌کدام از فروش‌ها در پنل مالک دیده نمی‌شود",
     "A separate sales ledger of its own; nothing shows up in the owner's ledger", True, False),
    ("manage_own_api_keys", "account", "API شخصی", "Own API keys",
     "ساخت کلید API فقط برای داده‌های خودش (اتصال به ربات)",
     "Create API keys scoped to its own data (bot integration)", True, False),
    ("view_monitoring", "monitor", "مانیتورینگ", "Monitoring",
     "صفحه‌ی مانیتورینگ و منابع سرور", "Monitoring page and host metrics", True, True),
    ("view_server_overview", "monitor", "نمای کلی سرور", "Server overview",
     "وضعیت و تاریخچه‌ی سرورها", "Server status and history", True, True),
    ("view_health", "monitor", "عیب‌یابی سلامت", "Health diagnostics",
     "نتیجه‌ی بررسی سلامت سیستم", "System health check results", True, True),
    ("manage_panels", "monitor", "مدیریت پنل‌ها", "Manage panels",
     "تست اتصال، ping و بروزرسانی منابع پنل‌ها (افزودن/حذف پنل فقط مالک)",
     "Test, ping and refresh panel resources (add/remove stays owner-only)", False, False),
    ("view_audit_own", "monitor", "گزارش فعالیت خودش", "Own activity log",
     "فقط عملیات انجام‌شده توسط همین حساب", "Only actions performed by this account", False, True),
    ("change_own_password", "account", "تغییر رمز خودش", "Change own password",
     "اجازه‌ی تغییر رمز از داخل پنل", "May change own password in the panel", True, True),
]

PERMISSIONS = [dict(key=k, group=g, fa=fa, en=en, hint_fa=hf, hint_en=he,
                    admin=a, manager=m) for k, g, fa, en, hf, he, a, m in _P]
PERMISSION_KEYS = tuple(p["key"] for p in PERMISSIONS)

# Numeric limits: 0 means "no limit". key, fa, en, unit_fa, unit_en, admin, manager, max
_L = [
    ("max_client_volume_gb", "سقف حجم هر کاربر", "Max volume per client", "گیگ", "GB", 0, 0, 10 ** 7),
    ("max_client_days", "سقف مدت هر کاربر", "Max duration per client", "روز", "days", 0, 0, 36500),
    ("max_create_per_day", "سقف ساخت کاربر در ۲۴ ساعت", "Clients created per 24h", "کاربر", "clients", 0, 0, 100000),
    ("max_bulk_size", "سقف تعداد در عملیات گروهی", "Max items per bulk action", "کاربر", "clients", 0, 0, 5000),
    ("max_api_keys", "سقف تعداد کلید API فعال", "Max active API keys", "کلید", "keys", 3, 3, 100),
    ("api_rate_limit_cap", "سقف درخواست در دقیقه‌ی هر کلید", "Max requests/min per key", "درخواست", "requests", 120, 120, 10000),
]
LIMITS = [dict(key=k, fa=fa, en=en, unit_fa=uf, unit_en=ue, admin=a, manager=m, max=mx)
          for k, fa, en, uf, ue, a, m, mx in _L]
LIMIT_KEYS = tuple(l["key"] for l in LIMITS)

ACCOUNT_TYPES = ("admin", "manager")


def catalog():
    """JSON-serialisable description of every switch (used by the settings UI)."""
    return dict(groups=[dict(id=i, fa=fa, en=en) for i, fa, en in PERMISSION_GROUPS],
                permissions=PERMISSIONS, limits=LIMITS)


def default_permissions(account_type):
    t = account_type if account_type in ACCOUNT_TYPES else "admin"
    return {p["key"]: bool(p[t]) for p in PERMISSIONS}


def default_limits(account_type):
    t = account_type if account_type in ACCOUNT_TYPES else "admin"
    return {l["key"]: int(l[t]) for l in LIMITS}


def sanitize_policy(raw, partial=False):
    """Keep only known keys with clean types. `partial=True` keeps just the keys
    that were supplied (per-account overrides); otherwise missing booleans are False."""
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for k in PERMISSION_KEYS:
        if k in raw:
            v = raw[k]
            # JSON/form strings such as "false" or "0" must never grant access.
            out[k] = v is True or (type(v) in (int, float) and v == 1) or (
                isinstance(v, str) and v.strip().lower() in ("true", "1", "on", "yes"))
        elif not partial:
            out[k] = False
    lim_raw = raw.get("limits") if isinstance(raw.get("limits"), dict) else {}
    lim = {}
    for l in LIMITS:
        k = l["key"]
        if k in lim_raw:
            try:
                lim[k] = max(0, min(int(float(lim_raw[k] or 0)), l["max"]))
            except (TypeError, ValueError, OverflowError):
                lim[k] = 0
        elif not partial:
            lim[k] = 0
    if lim or not partial:
        out["limits"] = lim
    return out


def effective_policy(account_type, stored=None, role_defaults=None):
    """Resolve what an account may actually do.

    Order (later wins): catalog default for the account type -> the owner's
    role-level defaults (Settings) -> this account's own overrides. An empty
    `stored` map therefore means "inherit everything from the role"."""
    t = account_type if account_type in ACCOUNT_TYPES else "admin"
    perms, limits = default_permissions(t), default_limits(t)
    for layer in ((role_defaults or {}).get(t), stored):
        layer = sanitize_policy(layer, partial=True)
        for k in PERMISSION_KEYS:
            if k in layer:
                perms[k] = layer[k]
        limits.update(layer.get("limits") or {})
    return perms, limits


# Endpoint view-function name -> permission flag enforced by @auth().
# Field-level rules (volume/expiry/enable/advanced/limits) are enforced inside
# the handlers in app.py. Owner-only endpoints are deliberately not delegable.
ROLE_PERMISSIONS = {
    "clients_list": "view_clients", "clients_add": "create_clients",
    "xui_compat_clients_list": "view_clients", "xui_compat_clients_get": "view_clients",
    "xui_compat_client_traffics": "view_clients",
    "clients_edit": "edit_clients", "client_rename": "edit_clients", "clients_del": "delete_clients",
    "clients_bulk_inbounds": "bulk_change_inbounds", "clients_bulk_coef": "bulk_change_coef",
    "clients_refresh": "refresh_clients", "online_clients_list": "view_online_clients",
    "client_usage_breakdown": "view_clients", "client_assignments_get": "view_clients",
    "clients_bulk_assignments": "bulk_change_inbounds",
    "client_sub": "view_sub_links", "client_configs": "view_configs",
    "client_sub_reset": "reset_sub_link",
    "client_traffic_reset": "reset_sub_link",
    "reports_data": "view_reports", "admin_usage_summary": "view_usage_ledger",
    "sales_payments": "view_payments",
    "bulk_traffic_list": "view_traffic_orders", "bulk_traffic_receipt": "view_traffic_orders",
    "bulk_traffic_create": "buy_bulk_traffic", "bulk_traffic_resend": "buy_bulk_traffic",
    "sales_config": "manage_own_sales", "sales_orders": "manage_own_sales", "sales_order_edit": "manage_own_sales",
    "sales_order_void": "manage_own_sales", "sales_order_payments": "manage_own_sales",
    "sales_order_payment_void": "manage_own_sales", "sales_receivables": "manage_own_sales",
    "sales_receivables_settle": "manage_own_sales", "sales_orders_csv": "manage_own_sales",
    "my_api_keys_list": "manage_own_api_keys", "my_api_keys_create": "manage_own_api_keys",
    "my_api_keys_update": "manage_own_api_keys", "my_api_keys_delete": "manage_own_api_keys",
    "my_api_keys_logs": "manage_own_api_keys", "my_api_keys_delete_permanently": "manage_own_api_keys",
    "monitoring": "view_monitoring", "host_metrics": "view_monitoring",
    "server_overview": "view_server_overview", "server_overview_history": "view_server_overview",
    "health_diagnostics": "view_health", "audit_list": "view_audit_own",
    "panels_ping": "manage_panels", "panels_test": "manage_panels",
    "panel_resources_refresh": "manage_panels",
    "me_pw": "change_own_password",
}


def permission_for(view_name):
    return ROLE_PERMISSIONS.get(view_name)
