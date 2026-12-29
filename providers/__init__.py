"""AMPanel multi-panel provider layer.

This package is the seam between AMPanel's core (users, quotas, expiry,
subscriptions) and the specific panels it manages.  Every panel vendor gets a
``BasePanelProvider`` subclass:

* ``xui_provider.XUIProvider``      — 3x-ui.  Delegates to the battle-tested
  functions that already live in ``app.py`` (registered once via
  ``providers.base.register_backend``) so existing behaviour is unchanged.
* ``pasarguard.PasarguardProvider`` — PasarGuard panel (Marzban-derived API:
  ``POST /api/admin/token``, ``GET /api/groups/simple``, ``POST /api/user`` …
  ``GET /sub/{token}/raw``).

Providers never import ``app.py`` (no circular imports); ``app.py`` injects the
3x-ui callables at startup.  Adding a future panel type = one new module that
subclasses ``BasePanelProvider`` plus one entry in ``PROVIDER_TYPES``.
"""
from .base import (BasePanelProvider, PanelProviderError, PanelAuthError,
                   PanelUnreachable, PanelResourceError, PanelNotFound,
                   get_provider, register_backend, PROVIDER_TYPES,
                   normalize_ptype, PanelManager)

__all__ = ["BasePanelProvider", "PanelProviderError", "PanelAuthError",
           "PanelUnreachable", "PanelResourceError", "PanelNotFound",
           "get_provider", "register_backend", "PROVIDER_TYPES",
           "normalize_ptype", "PanelManager"]
