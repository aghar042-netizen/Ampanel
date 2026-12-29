"""3x-ui provider — delegates to the existing AMPanel core functions.

The 3x-ui logic (session cache, re-login, modern/legacy client API, quota
verification, rollback) lives in ``app.py`` and is exercised by thousands of
existing deployments.  This provider does NOT reimplement any of it: ``app.py``
registers a backend object once at startup
(``providers.base.register_backend("xui", backend)``) and every call here is a
thin normalization wrapper, so behaviour stays byte-for-byte identical for
existing single-panel setups.
"""
from .base import (BasePanelProvider, PanelProviderError, PanelNotFound)


class _Backend:
    """Placeholder filled by app.py at startup. Keeps attribute errors clear."""
    def __init__(self):
        self.fns = {}


class XUIProvider(BasePanelProvider):
    ptype = "xui"

    def __init__(self, panel, backend):
        self.panel = panel
        self.backend = backend

    def _fn(self, name):
        f = self.backend.fns.get(name)
        if f is None:
            raise PanelProviderError(f"3x-ui function «{name}» is not registered")
        return f

    # ------------------------------------------------------------------ health
    def test_connection(self):
        f = self._fn("test_panel")
        return f(self.panel)

    # ------------------------------------------------------------------ resources
    def list_resources(self, fresh=False):
        """Live inbound list, normalized like PasarGuard groups (rtype='inbound')."""
        f = self._fn("list_inbounds")
        ibs = f(self.panel, fresh=fresh)
        out = []
        for i in ibs or []:
            try:
                iid = int(i.get("id"))
            except (TypeError, ValueError):
                continue
            disabled = self._fn("inbound_disabled")(i)
            out.append(dict(rid=str(iid), rtype="inbound",
                            name=str(i.get("remark") or i.get("protocol") or str(iid)),
                            protocol=str(i.get("protocol") or ""),
                            port=int(i.get("port") or 0),
                            enabled=not disabled,
                            inbound_tags=[], total_users=0))
        out.sort(key=lambda x: int(x["rid"]))
        return out, any(not o["enabled"] for o in out)

    # ------------------------------------------------------------------ users
    def create_user(self, *, username, quota_bytes=0, expire_ms=0, group_ids=(),
                    status="active", note="", custom_uuid="", hwid_limit=None):
        """``group_ids`` here carries 3x-ui **inbound ids** (strings)."""
        f = self._fn("create_client")
        return f(self.panel, username=str(username), quota_bytes=int(quota_bytes),
                 expire_ms=int(expire_ms or 0), inbound_ids=[str(g) for g in group_ids],
                 status=status, custom_uuid=custom_uuid)

    def get_user(self, username, remote_id=""):
        f = self._fn("get_client")
        return f(self.panel, str(username))

    def update_user(self, username, remote_id="", *, quota_bytes=None, expire_ms=None,
                    status=None, group_ids=None, note=None):
        f = self._fn("update_client")
        return f(self.panel, str(username),
                 quota_bytes=None if quota_bytes is None else int(quota_bytes),
                 expire_ms=None if expire_ms is None else int(expire_ms),
                 enabled=None if status is None else (str(status) == "active"),
                 inbound_ids=None if group_ids is None else [str(g) for g in group_ids])

    def set_enabled(self, username, remote_id="", *, enabled):
        return self.update_user(username, remote_id, status=("active" if enabled else "disabled"))

    def rename_user(self, username, remote_id="", *, new_username):
        f = self._fn("rename_client")
        return f(self.panel, str(username), str(new_username))

    def reset_user_traffic(self, username, remote_id=""):
        f = self._fn("reset_traffic")
        return f(self.panel, str(username))

    def delete_user(self, username, remote_id=""):
        f = self._fn("delete_client")
        return f(self.panel, str(username), remote_id or "")

    def panel_usage_summary(self, fresh=False):
        """email -> normalized usage dict for the whole panel (from the snapshot)."""
        f = self._fn("usage_map")
        return f(self.panel, fresh=fresh)

    # ------------------------------------------------------------- subscription
    def config_links(self, username, remote_id="", sub_token="", client_type="raw"):
        f = self._fn("client_links")
        return f(self.panel, str(username))
