"""Base panel provider + provider registry (PanelManager).

Contract
--------
A provider owns ALL vendor-specific HTTP knowledge.  AMPanel's core talks to a
provider only through this interface and only with *normalized* values:

* ``quota_bytes``      — the real quota in bytes (already coefficient-adjusted
  by the caller), ``0`` = unlimited.
* ``expire_ms``        — absolute epoch **milliseconds** (AMPanel convention);
  ``0`` = no expiry; a negative value means "countdown starts at first use"
  (3x-ui semantics; PasarGuard maps it to ``on_hold_expire_duration``).
* ``resource ids``     — strings.  For 3x-ui these are inbound ids ("1", "7");
  for PasarGuard they are group ids ("3").  Keeping them as strings lets one
  table (``client_resource_bindings``) store both.

Errors are translated into the typed exceptions below so callers can classify
them without parsing vendor messages.
"""
import time


class PanelProviderError(Exception):
    """Generic provider failure (message is safe to show in the UI)."""


class PanelAuthError(PanelProviderError):
    """Credentials rejected by the panel API."""


class PanelUnreachable(PanelProviderError):
    """Network-level failure (DNS / timeout / refused / TLS)."""


class PanelResourceError(PanelProviderError):
    """Panel answered but the API call failed (bad payload, missing route…)."""


class PanelNotFound(PanelResourceError):
    """The requested user/resource does not exist on the remote panel."""


class BasePanelProvider:
    """Vendor contract.  All normalized-value conventions are documented at the
    top of this module.  Implementations raise the typed errors above; returning
    ``None`` from ``get_user`` means "user does not exist"."""
    ptype = "base"

    def __init__(self, panel):
        self.panel = panel

    # -- health ------------------------------------------------------------
    def test_connection(self):
        """Authenticated probe. Returns ``{ok, latency_ms, checked_at, ...}``."""
        raise NotImplementedError

    # -- resources ---------------------------------------------------------
    def list_resources(self, fresh=False):
        """``([resources], saw_disabled)``; each resource:
        ``{rid, rtype, name, protocol, port, enabled, ...}``."""
        raise NotImplementedError

    # -- user lifecycle ----------------------------------------------------
    def create_user(self, *, username, quota_bytes=0, expire_ms=0, group_ids=(),
                    status="active", note="", custom_uuid="", hwid_limit=None):
        raise NotImplementedError

    def get_user(self, username, remote_id=""):
        raise NotImplementedError

    def update_user(self, username, remote_id="", *, quota_bytes=None, expire_ms=None,
                    status=None, group_ids=None, note=None):
        raise NotImplementedError

    def set_enabled(self, username, remote_id="", *, enabled):
        raise NotImplementedError

    def rename_user(self, username, remote_id="", *, new_username):
        """Rename the user on the panel.  Panels whose API cannot rename in
        place (PasarGuard: "username cannot be changed") may migrate instead
        (create + delete) and return ``{remote_id, sub_token, migrated=True}``.
        Returns ``None`` when the panel renamed in place."""
        raise NotImplementedError

    def reset_user_traffic(self, username, remote_id=""):
        raise NotImplementedError

    def delete_user(self, username, remote_id=""):
        raise NotImplementedError

    def panel_usage_summary(self, fresh=False):
        """``{username: normalized-user}`` for the whole panel."""
        raise NotImplementedError

    # -- subscription ------------------------------------------------------
    def config_links(self, username, remote_id="", sub_token="", client_type="raw"):
        """Raw config links for one user; ``[]`` when none available."""
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
PROVIDER_TYPES = ("xui", "pasarguard")

_BACKENDS = {}   # ptype -> backend object with the vendor callables


def register_backend(ptype, backend):
    """app.py registers its 3x-ui callables here once at startup."""
    _BACKENDS[ptype] = backend


def _backend(ptype):
    b = _BACKENDS.get(ptype)
    if b is None:
        raise PanelProviderError(f"backend for panel type «{ptype}» is not registered")
    return b


def normalize_ptype(v, default="xui"):
    v = str(v or "").strip().lower()
    if v in PROVIDER_TYPES:
        return v
    if not v:
        return default
    raise PanelProviderError(f"نوع پنل نامعتبر است: {v} (مجاز: {', '.join(PROVIDER_TYPES)})")


def get_provider(panel):
    """Build the right provider instance for a ``panels`` DB row (dict).

    The password/token are decrypted by the caller (app.py) because only core
    owns the Fernet key.  Unknown/legacy rows default to ``xui`` so an old
    database keeps working untouched.
    """
    from .xui_provider import XUIProvider      # local import: backend arrives later
    from .pasarguard import PasarguardProvider
    ptype = normalize_ptype(panel.get("ptype"), default="xui")
    if ptype == "pasarguard":
        return PasarguardProvider(panel)
    return XUIProvider(panel, _backend("xui"))


class PanelManager:
    """Small stateless facade AMPanel core calls instead of touching providers
    directly.  Every method returns per-panel results so failures on one server
    never mask the others."""

    def __init__(self, panel_loader):
        self._load = panel_loader      # pid -> decrypted panel dict (or None)

    def provider(self, pid):
        p = self._load(pid)
        if not p:
            raise PanelNotFound(f"پنل {pid} پیدا نشد")
        return get_provider(p)

    def call(self, pid, method, *args, **kw):
        """Run one provider method and always return
        ``(panel, ok, result_or_error)`` — exceptions become ``(panel, False, str)``."""
        p = self._load(pid)
        if not p:
            return None, False, f"پنل {pid} پیدا نشد"
        try:
            return p, True, getattr(get_provider(p), method)(*args, **kw)
        except PanelProviderError as e:
            return p, False, str(e)
        except Exception as e:                     # noqa: BLE001 — per-panel isolation
            return p, False, f"{type(e).__name__}: {str(e)[:200]}"


def classify_network(e):
    """Turn a requests exception into one of ours with a bilingual-safe message."""
    import requests as _rq
    from tlsutil import tls_message
    if isinstance(e, _rq.exceptions.SSLError):
        raise PanelUnreachable("پاسارگارد — " + tls_message(e))
    if isinstance(e, (_rq.exceptions.ConnectTimeout, _rq.exceptions.ReadTimeout)):
        raise PanelUnreachable("Timeout: پنل پاسارگارد پاسخ نداد (فایروال/پورت/آدرس)")
    low = str(e).lower()
    if any(k in low for k in ("getaddrinfo", "name or service", "nodename", "failed to resolve")):
        raise PanelUnreachable("خطای DNS: نام دامنه پاسارگارد پیدا نشد")
    if "refused" in low:
        raise PanelUnreachable("اتصال رد شد (Connection refused)")
    raise PanelUnreachable("اتصال به پنل پاسارگارد برقرار نشد")


def now_ms():
    return int(time.time() * 1000)
