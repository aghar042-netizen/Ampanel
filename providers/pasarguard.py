"""PasarGuard panel provider — real API implementation.

Endpoint names and payload shapes are taken from the official PasarGuard API
sources (PasarGuard/panel OpenAPI 5.x and the official ``pasarguard`` Python
SDK), NOT guessed:

* auth          ``POST /api/admin/token`` (form: username/password) →
                ``{"access_token": "...", "token_type": "bearer"}`` → header
                ``Authorization: Bearer <access_token>``.  An API key instead
                uses the ``X-API-Key`` header.
* current admin ``GET /api/admin``            (health probe, first try)
* groups        ``GET /api/groups/simple`` (params: ids, offset, limit,
                search, sort, all) → ``{"groups": [{"id","name"}], "total"}``
                and ``GET /api/groups`` → same items plus ``inbound_tags``,
                ``is_disabled``, ``total_users``.  Both are used as a fallback
                chain: the route table of the official PasarGuard/panel repo
                (tags v2.1.2 … v5.6.0/main, verified 2026-12-10 from
                ``app/routers/group.py``) contains ``/api/groups/simple`` in
                EVERY tagged release — so a 404 on it means the address is not
                a PasarGuard API surface at all, and the connection test
                reports that diagnosis instead of blaming the version.
* create user   ``POST /api/user`` with UserCreate:
                ``{username, expire, data_limit, data_limit_reset_strategy,
                note, on_hold_expire_duration, on_hold_timeout, group_ids,
                hwid_limit, status}``.  ``expire`` is epoch seconds (or ISO
                datetime); ``data_limit`` is bytes; ``status`` is
                ``active``/``on_hold`` on create.
* read user     ``GET /api/user/{username}`` (also ``/api/user/by-id/{id}``) →
                UserResponse: ``{id, username, status(active|disabled|limited|
                expired|on_hold), used_traffic, lifetime_used_traffic, expire,
                data_limit, group_ids, subscription_url, ...}``
* modify user   ``PUT /api/user/{username}`` (UserModify — same fields minus
                username).  Enable/disable = ``{"status": "active"|"disabled"}``.
* delete user   ``DELETE /api/user/{username}``
* subscription  ``GET /sub/{token}/raw`` (plain/base64 link list) and
                ``/sub/{token}/info`` — token comes from the user's
                ``subscription_url``.

An adapt layer tolerates version drift: by-username routes fall back to
``by-id``/``by-username`` alternates, and group listing falls back between
``/api/groups`` and ``/api/groups/simple``.
"""
import base64
import logging
import os
import re
import time

import requests

from tlsutil import PanelSession, is_transient
from urllib.parse import urlparse, urlunparse

log = logging.getLogger(__name__)

from .base import (BasePanelProvider, PanelAuthError, PanelNotFound,
                   PanelProviderError, PanelResourceError, PanelUnreachable,
                   classify_network, now_ms)

TOKEN_TTL = 15 * 60                      # JWT cache; re-login on 401 anyway
LINK_RE = re.compile(r"^[a-zA-Z0-9+]+://")
SUB_TOKEN_RE = re.compile(r"/sub/([^/?#]+)")

# Health-probe chain.  ``/api/admin`` alone is NOT sufficient proof of a
# PasarGuard panel (newer Marzban builds expose it too); the group routes are
# PasarGuard-specific (present in every tagged release v2.1.2 … main), so a
# connection is only confirmed once a group route answers 200.
PROBE_ADMIN = "/api/admin"
PROBE_GROUPS = ("/api/groups/simple?limit=1", "/api/groups?limit=1")
# Working group-list path per panel id (module cache; providers are per-request).
_GROUP_PATH = {}


# PasarGuard username rule (app/models/validators.py -> UserValidator.validate_username):
# 3-128 characters, only [A-Za-z0-9-_@.], and no two special characters in a row.
_PG_NAME_CHARS = re.compile(r"^[a-zA-Z0-9\-_@.]+$")
_PG_NAME_SPECIAL_RUN = re.compile(r"[-_@.]{2,}")


def username_error(name):
    """Persian error text when ``name`` cannot be a PasarGuard username, else ``""``."""
    n = str(name or "")
    if not 3 <= len(n) <= 128:
        return "نام کاربر برای پاسارگارد باید بین ۳ تا ۱۲۸ نویسه باشد"
    if not _PG_NAME_CHARS.match(n):
        return ("پاسارگارد فقط حروف انگلیسی، عدد و - _ @ . را در نام کاربری می‌پذیرد "
                "(فاصله، حروف فارسی و نمادهای دیگر مجاز نیست)")
    if _PG_NAME_SPECIAL_RUN.search(n):
        return "پاسارگارد اجازه نمی‌دهد دو نماد (- _ @ .) پشت‌سرهم بیایند"
    return ""


class PanelForbidden(PanelResourceError):
    """Authenticated but the admin's role lacks permission for this route
    (PasarGuard RBAC: e.g. ``groups.read_simple``) — NOT a wrong-address 404."""


_DASH_RE = re.compile(r"/(dashboard|docs|redoc|api)(/.*)?$", re.I)


def _clean_base(url):
    """Dashboard URL -> API base.  PasarGuard serves its web UI under
    ``/dashboard/`` but the REST API always lives at ``/api/...`` of the SAME
    origin, so ``https://host:8000/dashboard/#/login`` must become
    ``https://host:8000``.  A reverse-proxy prefix in front of the dashboard
    (``/pg/dashboard``) is kept (``/pg``)."""
    u = str(url or "").strip()
    if u and "://" not in u:
        u = "http://" + u
    pr = urlparse(u)
    path = _DASH_RE.sub("", pr.path.rstrip("/"))
    return urlunparse((pr.scheme, pr.netloc, path.rstrip("/"), "", "", "")).rstrip("/")


def _origin(url):
    pr = urlparse(str(url or ""))
    return urlunparse((pr.scheme, pr.netloc, "", "", "", "")).rstrip("/")


def _field(row, *names, default=None):
    for n in names:
        if row.get(n) is not None:
            return row[n]
    return default


class PasarguardProvider(BasePanelProvider):
    ptype = "pasarguard"

    def __init__(self, panel):
        # ``panel`` is a decrypted copy of the panels row.  ``extra`` holds
        # provider-specific settings (JSON string or dict).
        self.panel = panel
        extra = panel.get("extra") or {}
        if isinstance(extra, str):
            try:
                import json
                extra = json.loads(extra or "{}")
            except ValueError:
                extra = {}
        self.extra = extra if isinstance(extra, dict) else {}
        self._sess = None
        self._tok = None          # (access_token, ts) or ("api-key", ts)
        # Set once PasarGuard rejects the stored API key (401/403).  From then on
        # the admin username/password (JWT) is used instead of the bad key.
        self._key_rejected = False

    # ------------------------------------------------------------------ http
    def _base(self):
        ov = getattr(self, "_base_override", None)
        if ov:
            return ov
        u = str(self.panel.get("url") or "").strip().rstrip("/")
        if not u:
            raise PanelProviderError("آدرس پنل تنظیم نشده است")
        return _clean_base(u) or u

    def _session(self):
        if self._sess is None:
            s = PanelSession()
            s.verify = bool(self.panel.get("verify"))
            s.headers["Accept"] = "application/json"
            s.headers["Connection"] = "close"
            self._sess = s
        return self._sess

    def _api_key(self):
        tok = str(self.panel.get("token") or "")
        return tok or None

    def _has_credentials(self):
        return bool(str(self.panel.get("username") or "").strip() and str(self.panel.get("pw") or ""))

    def _token(self, force=False):
        """Bearer JWT via /api/admin/token, or the stored API key (X-API-Key)."""
        key = self._api_key()
        if key and not self._key_rejected:
            return ("key", key)
        ent = self._tok
        if not force and ent and time.time() - ent[1] < TOKEN_TTL:
            return ("jwt", ent[0])
        user = str(self.panel.get("username") or "")
        pw = str(self.panel.get("pw") or "")
        if not user or not pw:
            raise PanelAuthError("نام کاربری/رمز پاسارگارد تنظیم نشده است")
        for i in range(2):
            try:
                r = self._session().post(self._base() + "/api/admin/token",
                                         data={"username": user, "password": pw},
                                         timeout=(10, 25), allow_redirects=False)
            except requests.RequestException as e:
                transient = is_transient(e)
                if transient and i == 0:
                    time.sleep(0.3)
                    self._sess = None
                    continue
                classify_network(e)
            break
        if r.status_code in (301, 302, 307, 308):
            raise PanelUnreachable("پنل ریدایرکت می‌کند؛ آدرس را با http/https درست بررسی کنید")
        if r.status_code in (401, 403, 404):
            raise PanelAuthError("ورود پاسارگارد ناموفق: نام کاربری/رمز یا مسیر API را بررسی کنید")
        try:
            j = r.json()
        except ValueError:
            raise PanelResourceError("پاسخ ورود پاسارگارد JSON نیست")
        access = _field(j, "access_token") if isinstance(j, dict) else None
        if not access and isinstance(j, dict):
            access = _field(j.get("obj") if isinstance(j.get("obj"), dict) else {}, "access_token")
        if not access:
            raise PanelAuthError(f"ورود پاسارگارد ناموفق: {str(j.get('detail') or j.get('msg') or r.status_code)[:120]}")
        self._tok = (access, time.time())
        return ("jwt", access)

    def _auth_headers(self, token_pair):
        kind, cred = token_pair
        if kind == "key":
            return {"X-API-Key": cred}
        return {"Authorization": "Bearer " + cred}

    def _call(self, method, path, *, auth=True, headers=None, ok=(200, 201), **kw):
        """Authenticated request with one re-login on 401 and one retry for
        transient connection drops (dead keep-alive sockets)."""
        tries = 2
        for i in range(tries):
            h = dict(self._auth_headers(self._token(force=(i > 0)))) if auth else {}
            h.update(headers or {})
            try:
                r = self._session().request(method, self._base() + path, timeout=(10, 60),
                                            allow_redirects=False, headers=h, **kw)
            except requests.RequestException as e:
                transient = is_transient(e)
                if transient and i < tries - 1:
                    time.sleep(0.3)
                    self._sess = None          # force a fresh socket
                    continue
                classify_network(e)
            if r.status_code in (301, 302, 307, 308):
                raise PanelUnreachable("پنل ریدایرکت می‌کند؛ مسیر API یا Web Base Path را بررسی کنید")
            if r.status_code in (401, 403) and auth and i == 0:
                self._tok = None
                if self._api_key() and not self._key_rejected and self._has_credentials():
                    # stale/wrong API key while the admin login is valid: fall back to JWT
                    self._key_rejected = True
                continue
            if r.status_code == 404:
                raise PanelNotFound(f"مسیر «{path}» در این نسخه پاسارگارد پیدا نشد")
            if auth and r.status_code == 401:
                hint = ("کلید API ذخیره‌شده معتبر نیست؛ آن را پاک کنید یا کلید درست را وارد کنید"
                        if self._key_rejected or (self._api_key() and not self._has_credentials()) else "")
                raise PanelAuthError("پاسارگارد اعتبار را قبول نکرد (401): نام کاربری/رمز یا API Key را بررسی کنید"
                                     + (f". {hint}" if hint else ""))
            if auth and r.status_code == 403:
                try:
                    d403 = str(r.json().get("detail") or "")[:160]
                except Exception:
                    d403 = ""
                raise PanelForbidden(f"دسترسی ادمین پاسارگارد برای «{path}» مجاز نیست (403)"
                                     + (f": {d403}" if d403 else ""))
            if r.status_code not in ok:
                try:
                    detail = r.json()
                    msg = str(detail.get("detail") or detail.get("msg") or detail)[:200]
                except ValueError:
                    msg = r.text[:200]
                raise PanelResourceError(f"پاسارگارد HTTP {r.status_code} از «{path}» داد: {msg}")
            return r
        raise PanelAuthError("اعتبارسنجی پاسارگارد برقرار نشد")

    @staticmethod
    def _json(r):
        try:
            return r.json()
        except ValueError:
            raise PanelResourceError("پاسخ پاسارگارد JSON نیست")

    # ------------------------------------------------------------------ health
    def _evidence_get(self, path):
        """Unauthenticated evidence request with one fresh-socket retry —
        diagnose runs right after several probe calls and may hit a dead
        keep-alive socket (same transient as _call)."""
        for i in range(2):
            try:
                return self._session().get(self._base() + path, timeout=(10, 15),
                                           allow_redirects=False,
                                           headers={"Accept": "text/html,application/json"})
            except requests.RequestException:
                if i == 0:
                    self._sess = None
                    continue
                return None
        return None

    def _diagnose(self, tried_paths, admin_ok=False):
        """All known routes answered 404 — gather evidence from the panel and
        raise a diagnostic error that names the actual likely cause (wrong
        address/node port, web base path, non-PasarGuard panel like Marzban)
        instead of claiming an unknown PasarGuard version."""
        base = self._base()
        hints = []
        kind = "key" if self._api_key() else "jwt"
        # evidence 1: what does the root of the configured address serve?
        r = self._evidence_get("/")
        if r is not None:
            ct = (r.headers.get("Content-Type") or "").lower()
            if r.status_code in (200, 301, 302) and "text/html" in ct:
                hints.append("در ریشهٔ این آدرس یک صفحه HTML (احتمالاً داشبورد) پاسخ می‌دهد")
        # evidence 2: does the panel publish its own route table (FastAPI OpenAPI)?
        for p in ("/api/openapi.json", "/openapi.json"):
            r = self._evidence_get(p)
            if r is None or r.status_code != 200:
                continue
            try:
                j = r.json()
            except ValueError:
                continue
            if not (isinstance(j, dict) and isinstance(j.get("paths"), dict)):
                continue
            paths = list(j["paths"])
            groups = [x for x in paths if "group" in x and "{" not in x and "bulk" not in x]
            if any(x.startswith("/api/") for x in paths):
                if groups:
                    hints.append("جدول مسیرهای خود پنل (OpenAPI) مسیرهای گروه را زیر «/api» اعلام می‌کند: "
                                 + "، ".join(sorted(groups)[:4]))
                else:
                    hints.append("جدول مسیرهای خود پنل (OpenAPI) زیر «/api» هست اما هیچ مسیر گروهی در آن نیست — "
                                 "این پنل پاسارگارد کامل نیست یا گروه‌ها تعریف نشده‌اند")
            elif paths:
                api_paths = [x for x in paths if "/api/" in x]
                if api_paths:
                    pref = min(x.split("/api/", 1)[0] for x in api_paths)
                else:
                    pref = os.path.commonprefix([x for x in paths if x.startswith("/")])
                pref = pref.rstrip("/") or "/"
                hints.append(f"مسیرهای API این سرویس زیر پیشوند «{pref}» هستند؛ "
                             f"آدرس پنل را در AMPanel به «{base}{pref}» تغییر دهید")
            break
        msg = (f"پاسارگارد پاسخ می‌دهد ولی همهٔ مسیرهای شناخته‌شده 404 می‌دهند ({'، '.join(tried_paths)}). ")
        if admin_ok:
            msg += ("ورود و خواندن اطلاعات ادمین موفق بود اما مسیرهای گروه وجود ندارند؛ "
                    "در پاسارگارد واقعی مسیرهای گروه از نسخه v2.1.2 به بعد همیشه موجودند "
                    "(بررسی‌شده از سورس رسمی) — این الگو با Marzban یا پنل ناهم‌نوع و یا پورت نود به‌جای پورت پنل سازگار است. ")
        elif kind == "key":
            msg += ("در حالت API Key هیچ ورود واقعی انجام نمی‌شود؛ برای تشخیص دقیق‌تر یک‌بار با نام کاربری/رمز امتحان کنید. ")
        else:
            msg += ("توکن ورود گرفته شد اما مسیرهای ادمین/گروه 404 می‌دهند؛ آدرس یا Web Base Path پنل را بررسی کنید. ")
        if hints:
            msg += "شواهد: " + "؛ ".join(hints) + ". "
        msg += "فقط آدرس و پورت پنل را بدون «/dashboard» و بدون «/api» وارد کنید (مثال: https://panel.example.com:8000)."
        return PanelUnreachable(msg)

    def _candidate_bases(self):
        """Addresses to try, best first: cleaned (dashboard/api suffix removed),
        the address exactly as typed, then the bare origin."""
        raw = str(self.panel.get("url") or "").strip().rstrip("/")
        out = []
        for c in (_clean_base(raw), raw, _origin(_clean_base(raw) or raw)):
            if c and c not in out:
                out.append(c)
        return out

    def _probe_once(self):
        """One pass on the current base.  Returns (result|None, admin_ok, who,
        forbidden, tried_404).  ``result`` is set when the panel is confirmed."""
        t0 = time.time()
        admin_ok, who, forbidden = False, "", False
        try:
            j = self._json(self._call("GET", PROBE_ADMIN, ok=(200,)))
            admin_ok = True
            if isinstance(j, dict):
                who = str(_field(j, "username", default="") or "")
        except PanelNotFound:
            pass
        except PanelForbidden:
            forbidden = True
        for path in PROBE_GROUPS:
            try:
                self._json(self._call("GET", path, ok=(200,)))
                self._remember_group_path("/api/groups/simple?limit=" if path.startswith("/api/groups/simple")
                                          else "/api/groups?limit=")
                return (dict(ok=True, latency_ms=int((time.time() - t0) * 1000), username=who,
                             checked_at=int(time.time()), base_url=self._base()), admin_ok, who, forbidden)
            except PanelNotFound:
                continue
            except PanelForbidden:
                forbidden = True
                continue
        # Logged in as a role-limited (non-sudo) admin: /api/admin answered 200 but
        # the role has no group permission.  The connection itself is valid.
        if admin_ok:
            if forbidden:
                return (dict(ok=True, latency_ms=int((time.time() - t0) * 1000), username=who,
                             checked_at=int(time.time()), base_url=self._base(),
                             groups_restricted=True), admin_ok, who, forbidden)
        return (None, admin_ok, who, forbidden)

    def test_connection(self):
        """Authenticated probe: /api/admin (who am I) then a PasarGuard group
        route.  Handles the common mistakes automatically:

        * dashboard URL (``…/dashboard/``) pasted instead of the API address,
        * non-sudo / role-limited admin (403 on groups is accepted),
        * every route 404 → diagnostic error naming the real cause.
        """
        last = None
        for base in self._candidate_bases():
            self._base_override = base
            self._sess = None
            try:
                res, admin_ok, who, forbidden = self._probe_once()
            except PanelUnreachable as e:
                if "Connection refused" in str(e):
                    pr = urlparse(base)
                    port = pr.port or (443 if pr.scheme == "https" else 80)
                    raise PanelUnreachable(
                        f"اتصال به {pr.hostname}:{port} رد شد (Connection refused): هیچ سرویسی روی این پورت از سمت سرور AMPanel "
                        "گوش نمی‌دهد. پورت را بررسی کنید (پورت داشبورد پاسارگارد، نه پورت نود/ساب)، یا اگر پنل پشت "
                        "دامنه/پروکسی روی 443 است همان آدرس را بدون پورت بزنید؛ فایروال سرور پاسارگارد هم باید اجازه بدهد.") from e
                raise
            if res:
                self.panel["url"] = base
                return res
            last = (admin_ok, forbidden)
        self._base_override = self._candidate_bases()[0]
        raise self._diagnose([PROBE_ADMIN, *PROBE_GROUPS], admin_ok=bool(last and last[0]))

    # ------------------------------------------------------------------ groups
    def _remember_group_path(self, base_path):
        if self.panel.get("id"):
            _GROUP_PATH[int(self.panel["id"])] = base_path
        self._group_path = base_path

    def _pick_group_path(self):
        """Confirmed-working group list path: last successful probe first, then
        the official routes (both verified against PasarGuard source v2.1.2+)."""
        pid = self.panel.get("id")
        if pid and int(pid) in _GROUP_PATH:
            return _GROUP_PATH[int(pid)]
        return getattr(self, "_group_path", None) or "/api/groups/simple?limit="

    def list_resources(self, fresh=False):
        """All groups as normalized resources: ``{rid, rtype:'group', name,
        enabled, protocol:'', port:0, inbound_tags}``.

        Tries the confirmed PasarGuard group routes in order (simple → full);
        tolerates ``{"groups":[...]}``, a bare list, and an ``{"obj":…}`` wrap.
        ``is_disabled`` only exists on the full variant."""
        tried, last_nf = [], None
        for base_path in (self._pick_group_path(), "/api/groups/simple?limit=", "/api/groups?limit="):
            if base_path in tried:
                continue
            tried.append(base_path)
            try:
                j = self._json(self._call("GET", base_path + "1000", ok=(200,)))
            except PanelNotFound as e:
                last_nf = e
                continue
            except PanelForbidden:
                raise PanelResourceError(
                    "این ادمین پاسارگارد اجازهٔ خواندن گروه‌ها را ندارد؛ در پاسارگارد برای نقش (Role) این ادمین "
                    "دسترسی «groups → read_simple» را فعال کنید تا گروه‌ها در AMPanel دیده شوند.")
            items = None
            if isinstance(j, dict):
                items = j.get("groups")
                if items is None and isinstance(j.get("obj"), dict):
                    items = (j.get("obj") or {}).get("groups")
            elif isinstance(j, list):
                items = j
            if not isinstance(items, list):
                raise PanelResourceError(f"پاسخ گروه‌های پاسارگارد ساختار مورد انتظار را ندارد: {str(j)[:120]}")
            self._remember_group_path(base_path)
            out = []
            for g in items:
                if not isinstance(g, dict):
                    continue
                gid = _field(g, "id", "group_id")
                if gid is None:
                    continue
                out.append(dict(rid=str(int(gid)), rtype="group",
                                name=str(_field(g, "name", default=f"Group {gid}") or f"Group {gid}"),
                                enabled=not bool(g.get("is_disabled", False)),
                                protocol="", port=0,
                                inbound_tags=list(g.get("inbound_tags") or []),
                                total_users=int(g.get("total_users") or 0)))
            out.sort(key=lambda x: int(x["rid"]))
            return out, any(isinstance(g, dict) and bool(g.get("is_disabled", False)) for g in items)
        raise PanelResourceError(
            "هیچ‌یک از مسیرهای گروه پاسارگارد جواب ندادند ("
            + "، ".join(tried) + ")؛ " + str(last_nf or "اتصال را تست کنید"))

    def resources_cache_key(self):
        return ("pasarguard", self.panel.get("id"))

    # ------------------------------------------------------------------ users
    def _expire_fields(self, expire_ms):
        """AMPanel expire_ms -> PasarGuard user fields.

        * 0               → unlimited: omit ``expire``.
        * positive        → absolute epoch **seconds**.
        * negative        → "countdown at first use" → PasarGuard on_hold:
          ``status='on_hold'`` + ``on_hold_expire_duration`` seconds.
        """
        ms = int(expire_ms or 0)
        if ms == 0:
            return dict(expire=None, on_hold_expire_duration=None, on_hold_timeout=None)
        if ms > 0:
            return dict(expire=ms // 1000, on_hold_expire_duration=None, on_hold_timeout=None)
        return dict(expire=None, on_hold_expire_duration=abs(ms) // 1000, on_hold_timeout=None)

    def create_user(self, *, username, quota_bytes=0, expire_ms=0, group_ids=(),
                    status="active", note="", custom_uuid="", hwid_limit=None):
        bad_name = username_error(username)
        if bad_name:
            raise PanelResourceError(f"«{username}»: {bad_name}")
        normalized_groups = [int(g) for g in group_ids]
        payload = {"username": str(username),
                   "data_limit": int(quota_bytes) if int(quota_bytes) > 0 else None,
                   "data_limit_reset_strategy": "no_reset",
                   "group_ids": normalized_groups,
                   "status": "on_hold" if (expire_ms or 0) < 0 else ("disabled" if status == "disabled" else "active")}
        payload.update(self._expire_fields(expire_ms))
        if note:
            payload["note"] = str(note)[:200]
        if hwid_limit:
            payload["hwid_limit"] = int(hwid_limit)
        payload = {k: v for k, v in payload.items() if v is not None}
        try:
            j = self._json(self._call("POST", "/api/user", json=payload, ok=(200, 201)))
            row = j.get("obj") if isinstance(j, dict) and isinstance(j.get("obj"), dict) else j
            if not isinstance(row, dict):
                row = {}
            return self.normalize_user(row, fallback_username=username)
        except PanelResourceError as exc:
            # Idempotent create: a previous request may have succeeded remotely
            # while AMPanel timed out before persisting its binding. PasarGuard
            # then reports USER_ALREADY_EXISTS (400/409) on retry. Adopt and
            # reconcile that exact username instead of treating it as a failure.
            msg = str(exc).casefold()
            duplicate = any(token in msg for token in (
                "http 409", "http 400", "user_already_exists", "user already exists",
                "username already exists", "already exists", "duplicate username"))
            if not duplicate:
                raise
            existing = self.get_user(str(username))
            if existing is None:
                if "already" not in msg and "409" not in msg:
                    raise
                raise PanelResourceError(
                    f"کاربر «{username}» در پاسارگارد وجود دارد ولی این ادمین/کلید API آن را نمی‌بیند "
                    "(احتمالاً مال ادمین دیگری است)؛ پنل را با ادمین اصلی (owner/sudo) وصل کنید")
            self.update_user(str(username), existing.get("remote_id") or "",
                             quota_bytes=int(quota_bytes or 0), expire_ms=int(expire_ms or 0),
                             status=("on_hold" if (expire_ms or 0) < 0 else
                                     ("disabled" if status == "disabled" else "active")),
                             group_ids=normalized_groups, note=(str(note)[:200] if note else None))
            refreshed = self.get_user(str(username), existing.get("remote_id") or "")
            return refreshed or existing

    def get_user(self, username, remote_id=""):
        """Normalized user info or None when the user does not exist."""
        uid = str(remote_id or "").strip()
        if uid.isdigit():
            try:
                j = self._json(self._call("GET", f"/api/user/by-id/{uid}", ok=(200,)))
                row = j.get("obj") if isinstance(j, dict) and isinstance(j.get("obj"), dict) else j
                return self.normalize_user(row if isinstance(row, dict) else {})
            except PanelNotFound:
                return None
        try:
            j = self._json(self._call("GET", f"/api/user/{requests.utils.quote(str(username), safe='')}", ok=(200,)))
        except PanelNotFound:
            return self._find_user(username)
        row = j.get("obj") if isinstance(j, dict) and isinstance(j.get("obj"), dict) else j
        return self.normalize_user(row if isinstance(row, dict) else {})

    def _find_user(self, username):
        """Second look for builds where ``/api/user/{username}`` misses an existing user
        (other route name, or the stored name differs only in letter case)."""
        name = requests.utils.quote(str(username), safe='')
        try:
            j = self._json(self._call("GET", f"/api/user/by-username/{name}", ok=(200,)))
            row = j.get("obj") if isinstance(j, dict) and isinstance(j.get("obj"), dict) else j
            if isinstance(row, dict) and row.get("username"):
                return self.normalize_user(row)
        except PanelResourceError:
            pass
        want = str(username).casefold()
        try:
            j = self._json(self._call("GET", f"/api/users?search={name}&limit=200", ok=(200,)))
        except PanelResourceError:
            return None
        body = j.get("obj") if isinstance(j, dict) and isinstance(j.get("obj"), dict) else j
        for row in (body.get("users") or [] if isinstance(body, dict) else []):
            if isinstance(row, dict) and str(row.get("username") or "").casefold() == want:
                return self.normalize_user(row)
        return None

    def normalize_user(self, row, fallback_username=""):
        """UserResponse (or UserCreate echo) → normalized dict."""
        raw_expire = _field(row, "expire", default=None)
        # Preserve ISO strings before trying integer conversion. A naive date is UTC.
        try:
            expire = int(raw_expire) if raw_expire is not None else 0
        except (TypeError, ValueError, OverflowError):
            try:
                from datetime import datetime, timezone
                dt = datetime.fromisoformat(str(raw_expire).replace("Z", "+00:00"))
                expire = int((dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp())
            except (TypeError, ValueError, OverflowError, OSError):
                expire = 0
        if 0 < expire < 100_000_000_000:
            expire *= 1000                      # seconds -> ms (AMPanel convention)
        sub_url = str(_field(row, "subscription_url", default="") or "")
        mtok = SUB_TOKEN_RE.search(sub_url)
        status = str(_field(row, "status", default="active") or "active")
        if status == "on_hold" and not expire:
            # "start after first use": PasarGuard keeps the duration in seconds and no absolute expiry.
            # AMPanel/3x-ui express the same thing as a NEGATIVE expiry (milliseconds).
            try:
                hold = int(_field(row, "on_hold_expire_duration", default=0) or 0)
            except (TypeError, ValueError):
                hold = 0
            expire = -hold * 1000 if hold > 0 else 0
        return dict(remote_id=str(_field(row, "id", default="") or ""),
                    username=str(_field(row, "username", default=fallback_username) or fallback_username),
                    # an on-hold user CAN connect (its timer starts at first use), so it is not "disabled"
                    enabled=status in ("active", "on_hold"),
                    status=status,
                    used=int(_field(row, "used_traffic", default=0) or 0),
                    lifetime_used=int(_field(row, "lifetime_used_traffic", default=0) or 0),
                    total=int(_field(row, "data_limit", default=0) or 0),
                    expire_ms=expire,
                    group_ids=[int(g) for g in (row.get("group_ids") or [])],
                    sub_token=(mtok.group(1) if mtok else ""),
                    subscription_url=sub_url,
                    online_at=str(_field(row, "online_at", default="") or ""),
                    raw=row)

    def update_user(self, username, remote_id="", *, quota_bytes=None, expire_ms=None,
                    status=None, group_ids=None, note=None):
        """Partial UserModify.  Fields left as None are not sent."""
        payload = {}
        if quota_bytes is not None:
            payload["data_limit"] = int(quota_bytes) if int(quota_bytes) > 0 else None
        if expire_ms is not None:
            # Editing an expiry is not a request to enable a manually/credit-disabled user.
            if status is None:
                current = self.get_user(username, remote_id)
                if current is None:
                    raise PanelNotFound(f"کاربر «{username}» پیدا نشد")
                if str(current.get("status") or "").lower() in ("disabled", "disable", "inactive"):
                    status = "disabled"
            payload.update(self._expire_fields(expire_ms))
            if (expire_ms or 0) > 0 and status in (None, "on_hold"):
                status = "active"               # absolute expiry -> no longer on_hold
            elif (expire_ms or 0) < 0 and status != "disabled":
                status = "on_hold"              # countdown at first use needs the on_hold status
        if status is not None:
            payload["status"] = "active" if status == "active" else ("on_hold" if status == "on_hold" else "disabled")
        if group_ids is not None:
            payload["group_ids"] = [int(g) for g in group_ids]
        if note is not None:
            payload["note"] = str(note)[:200]
        payload = {k: v for k, v in payload.items() if v is not None or k in ("data_limit", "expire", "group_ids")}
        path = f"/api/user/by-id/{remote_id}" if str(remote_id or "").strip().isdigit() \
            else f"/api/user/{requests.utils.quote(str(username), safe='')}"
        self._call("PUT", path, json=payload, ok=(200,))
        return True

    def set_enabled(self, username, remote_id="", *, enabled):
        """PasarGuard has a dedicated status toggle: PUT …/disabled {disabled:bool}."""
        path = f"/api/user/by-id/{remote_id}/disabled" if str(remote_id or "").strip().isdigit() \
            else f"/api/user/{requests.utils.quote(str(username), safe='')}/disabled"
        self._call("PUT", path, json={"disabled": not bool(enabled)}, ok=(200,))
        return True

    def rename_user(self, username, remote_id="", *, new_username):
        """PasarGuard's UserModify cannot change the username (documented:
        "username: Cannot be changed"), so the adapter migrates: create a user
        with the same quota/expiry/groups/note under the new name, then delete
        the old one.  Returns the new remote identity so the caller can refresh
        its binding (remote_id + sub token both change)."""
        old = self.get_user(username, remote_id)
        if old is None:
            raise PanelNotFound(f"کاربر «{username}» در پاسارگارد پیدا نشد")
        if str(old["username"]) == str(new_username):
            return dict(remote_id=str(old["remote_id"]), sub_token=str(old["sub_token"] or ""),
                        migrated=False)
        note = ""
        raw = old.get("raw") or {}
        if isinstance(raw, dict):
            note = str(raw.get("note") or "")
        created = self.create_user(username=str(new_username), quota_bytes=int(old["total"] or 0),
                                   expire_ms=int(old["expire_ms"] or 0),
                                   group_ids=[int(g) for g in (old["group_ids"] or [])],
                                   status=str(old["status"] or "active"), note=note)
        try:
            self.delete_user(str(old["username"]), str(old["remote_id"]))
        except PanelProviderError:
            # old user stays; the caller sees the error, but the new user is live —
            # re-running the rename later finds both and cleans up via delete-by-id.
            raise
        return dict(remote_id=str(created.get("remote_id") or new_username),
                    sub_token=str(created.get("sub_token") or ""), migrated=True)

    def reset_user_traffic(self, username, remote_id=""):
        path = f"/api/user/by-id/{remote_id}/reset" if str(remote_id or "").strip().isdigit() \
            else f"/api/user/{requests.utils.quote(str(username), safe='')}/reset"
        self._call("POST", path, ok=(200,))
        return True

    def delete_user(self, username, remote_id=""):
        path = f"/api/user/by-id/{remote_id}" if str(remote_id or "").strip().isdigit() \
            else f"/api/user/{requests.utils.quote(str(username), safe='')}"
        self._call("DELETE", path, ok=(200, 204))
        return True

    def list_users(self, search=None, limit=500):
        """Return the complete user set using PasarGuard offset/limit pagination.

        The API may silently cap a large requested limit. Always follow `total`
        and continue until every page is collected; a partial page must never be
        presented to AMPanel as an authoritative snapshot (or prune local users).
        """
        page_size = max(1, min(int(limit or 500), 1000))
        offset, out, seen = 0, [], set()
        while True:
            params = f"?offset={offset}&limit={page_size}"
            if search:
                params += f"&username={requests.utils.quote(str(search), safe='')}"
            j = self._json(self._call("GET", "/api/users" + params, ok=(200,)))
            body = j.get("obj") if isinstance(j, dict) and isinstance(j.get("obj"), dict) else j
            rows = next((body[k] for k in ("users", "items", "data") if isinstance(body, dict) and k in body), None)
            if not isinstance(rows, list):
                raise PanelResourceError("پاسخ لیست کاربران پاسارگارد نامعتبر است؛ همگام‌سازی متوقف شد")
            for raw in rows:
                if not isinstance(raw, dict):
                    raise PanelResourceError("ردیف نامعتبر در لیست کاربران پاسارگارد")
                user = self.normalize_user(raw)
                key = str(user.get("username") or "").casefold()
                if not key or key in seen:
                    raise PanelResourceError("نام کاربری نامعتبر یا تکراری در صفحه‌بندی پاسارگارد")
                seen.add(key)
                out.append(user)
            total = _field(body, "total", "count", default=None) if isinstance(body, dict) else None
            try:
                total = int(total) if total is not None else None
            except (TypeError, ValueError):
                total = None
            got = len(rows)
            if got == 0:
                if total is not None and offset < total:
                    raise PanelResourceError("لیست کاربران پاسارگارد ناقص است؛ داده محلی حفظ شد")
                break
            if total is not None:
                if offset + got >= total:
                    break
            elif got < page_size:
                break
            offset += got
            # Defensive ceiling against broken APIs that repeat pages or totals.
            if offset > 1_000_000:
                raise PanelResourceError("پاسارگارد صفحه‌بندی کاربران را به‌درستی برنگرداند")
        return out


    # ------------------------------------------------------------ notifications
    def push_expiry_notification(self, days_left=None, usage_percent=None):
        """Write the expiry / usage alert thresholds into PasarGuard's ``webhook`` settings.

        PasarGuard raises its "user expiring" / "usage reached" events from
        ``webhook.days_left`` (days before expiry) and ``webhook.usage_percent``
        (percent of the data limit used); both are lists.  Only those two keys
        are changed: the whole ``webhook`` section is read, patched and sent back
        (``timeout`` / ``recurrent`` are required by PasarGuard's schema) and no other
        settings section is touched.  Changing settings needs the ``settings``
        permission, so a plain (non-sudo) admin gets ``PanelForbidden`` — the caller
        reports that as "skipped", not as a failure.

        ``None`` leaves a key as it is, ``0`` / ``[]`` clears it.
        Returns ``{days_left, usage_percent}`` as stored by the panel.
        """
        j = self._json(self._call("GET", "/api/settings", ok=(200,)))
        body = j.get("obj") if isinstance(j, dict) and isinstance(j.get("obj"), dict) else j
        hook = body.get("webhook") if isinstance(body, dict) else None
        if not isinstance(hook, dict):
            raise PanelResourceError("تنظیمات webhook در پاسخ پاسارگارد نیست؛ نسخه پنل پشتیبانی نمی‌شود")
        hook = dict(hook)
        if days_left is not None:
            n = int(days_left)
            hook["days_left"] = [n] if n > 0 else []
        if usage_percent is not None:
            n = int(usage_percent)
            hook["usage_percent"] = [n] if 0 < n <= 100 else []
        if not int(hook.get("timeout") or 0) > 0:
            hook["timeout"] = 10
        if not int(hook.get("recurrent") or 0) > 0:
            hook["recurrent"] = 168
        self._call("PUT", "/api/settings", json={"webhook": hook}, ok=(200,))
        return {"days_left": hook.get("days_left", []), "usage_percent": hook.get("usage_percent", [])}

    # ------------------------------------------------------------- subscription
    def config_links(self, username, remote_id="", sub_token="", client_type="raw"):
        """Config links of one PasarGuard user (via its own subscription content).

        Never exposes the PasarGuard subscription URL to the end user — AMPanel
        merges these links into its own aggregated subscription response.

        PasarGuard gates its endpoints differently: ``/raw`` returns an EMPTY
        body when the admin disabled ``allow_browser_config`` (or HWID is
        enforced), while ``/links`` is enabled by default.  So the requested
        format is tried first and then the other standard formats; the first
        one that yields real links wins.
        """
        tok = str(sub_token or "").strip()
        if not tok:
            u = self.get_user(username, remote_id)
            tok = (u or {}).get("sub_token") or ""
        if not tok:
            return []
        order = []
        for ct in (client_type, "links", "raw", ""):
            if ct not in order:
                order.append(ct)
        for ct in order:
            path = f"/sub/{requests.utils.quote(tok, safe='')}" + (f"/{ct}" if ct else "/")
            try:
                r = self._call("GET", path, auth=False, ok=(200,),
                               headers={"User-Agent": "v2rayNG/1.8.23"})
            except (PanelNotFound, PanelResourceError) as e:
                log.info("pasarguard sub format %r unavailable for %s: %s", ct or "auto", username, str(e)[:120])
                continue
            links = self._parse_sub_body(r.text)
            if links:
                return links
        log.warning("pasarguard: no config links for %s in any subscription format", username)
        return []

    @staticmethod
    def _parse_sub_body(text):
        t = str(text or "").strip()
        if t and not LINK_RE.match(t.splitlines()[0] if t.splitlines() else ""):
            try:
                t = base64.b64decode(t + "=" * (-len(t) % 4)).decode(errors="ignore")
            except Exception:
                pass
        seen, out = set(), []
        for line in t.splitlines():
            line = line.strip()
            if line and LINK_RE.match(line) and line not in seen:
                seen.add(line)
                out.append(line)
        return out

    def system_traffic_total(self):
        """Total traffic exactly as PasarGuard's own dashboard shows it.

        The dashboard card "Total Traffic" is ``incoming_bandwidth + outgoing_bandwidth``
        from ``GET /api/system``.  Returns the byte count, or ``None`` when the panel does
        not expose it (older version, restricted admin, malformed answer) so the caller can
        fall back to the per-user sum.
        """
        try:
            j = self._json(self._call("GET", "/api/system", ok=(200,)))
        except PanelProviderError:
            return None
        body = j.get("obj") if isinstance(j, dict) and isinstance(j.get("obj"), dict) else j
        if not isinstance(body, dict):
            return None
        try:
            inc = body.get("incoming_bandwidth")
            out = body.get("outgoing_bandwidth")
            if inc is None and out is None:
                return None
            return max(0, int(inc or 0)) + max(0, int(out or 0))
        except (TypeError, ValueError):
            return None

    def user_usage_snapshot(self, username, remote_id=""):
        """One small read: used/total/expire/status for the aggregator."""
        return self.get_user(username, remote_id)

    def panel_usage_summary(self):
        """Per-user usage map for the panel fetch pipeline (email-keyed)."""
        out = {}
        for u in self.list_users(limit=1000):
            out[u["username"]] = u
        return out
