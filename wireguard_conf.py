"""WireGuard client configs for 3x-ui native WireGuard inbounds.

3x-ui (v3.4.2+) stores WireGuard users as ``settings.clients`` on the inbound
(``settings.peers`` is the legacy single-peer shape).  The 3x-ui panel builds the
client ``.conf`` in the browser from those fields, so AMPanel rebuilds the same
text on the server, using the same template:

    [Interface]  PrivateKey / Address (= client allowedIPs) / DNS / MTU
    [Peer]       PublicKey (server, derived from settings.secretKey)
                 PresharedKey / AllowedIPs (0.0.0.0/0, ::/0) / Endpoint / Keepalive

Nothing here talks to the network.  Private keys stay on the server and are only
returned to the panel user who is allowed to see that client's subscription.
"""
import base64
import json
import re

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

DEFAULT_DNS = "1.1.1.1, 1.0.0.1"
CLIENT_ALLOWED_IPS = "0.0.0.0/0, ::/0"
_B64_KEY_RE = re.compile(r"^[A-Za-z0-9+/]{43}=$")


def _settings(ib):
    s = ib.get("settings") if isinstance(ib, dict) else None
    if isinstance(s, str):
        try:
            s = json.loads(s or "{}")
        except ValueError:
            return {}
    return s if isinstance(s, dict) else {}


def is_wireguard(ib):
    return str((ib or {}).get("protocol") or "").strip().lower() == "wireguard"


def clients_of(ib):
    """Peers of a WireGuard inbound, same precedence as 3x-ui: clients, else legacy peers."""
    s = _settings(ib)
    for key in ("clients", "peers"):
        rows = s.get(key)
        if isinstance(rows, list) and rows:
            return [c for c in rows if isinstance(c, dict)]
    return []


def _is_key(v):
    return isinstance(v, str) and bool(_B64_KEY_RE.match(v.strip()))


def server_public_key(secret_b64):
    """X25519 public key (base64) of the inbound's server private key, or ``""``."""
    if not _is_key(secret_b64):
        return ""
    raw = base64.b64decode(secret_b64.strip())
    pub = X25519PrivateKey.from_private_bytes(raw).public_key()
    return base64.b64encode(pub.public_bytes(serialization.Encoding.Raw,
                                             serialization.PublicFormat.Raw)).decode()


def _first_address(value):
    if isinstance(value, list):
        value = next((x for x in value if isinstance(x, str) and x.strip()), "")
    return str(value or "").split(",")[0].strip()


def build_conf(ib, client, host, port=None):
    """Full WireGuard ``.conf`` text for one client, or ``None`` if it cannot be built.

    ``host`` must already be bracketed for IPv6 (see app._fmt_host).
    Returns ``None`` when the client has no private key or tunnel address, or the
    inbound has no usable server key: a broken config is worse than none.
    """
    s = _settings(ib)
    priv = str((client or {}).get("privateKey") or "").strip()
    addr = _first_address((client or {}).get("allowedIPs"))
    server_pub = server_public_key(s.get("secretKey"))
    if not (_is_key(priv) and addr and server_pub and host):
        return None
    port = port if port is not None else ib.get("port")
    try:
        port = int(port)
    except (TypeError, ValueError):
        return None
    if not 0 < port < 65536:
        return None

    lines = ["[Interface]", f"PrivateKey = {priv}", f"Address = {addr}",
             f"DNS = {str(s.get('dns') or '').strip() or DEFAULT_DNS}"]
    try:
        mtu = int(s.get("mtu") or 0)
    except (TypeError, ValueError):
        mtu = 0
    if mtu > 0:
        lines.append(f"MTU = {mtu}")
    remark = " - ".join(x for x in (str(ib.get("remark") or "").strip(),
                                    str((client or {}).get("email") or "").strip()) if x)
    if remark:
        lines += ["", f"# {remark}"]
    lines += ["", "[Peer]", f"PublicKey = {server_pub}"]
    psk = str((client or {}).get("preSharedKey") or "").strip()
    if psk:
        if not _is_key(psk):
            return None
        lines.append(f"PresharedKey = {psk}")
    lines += [f"AllowedIPs = {CLIENT_ALLOWED_IPS}", f"Endpoint = {host}:{port}"]
    try:
        keep = int(client.get("keepAlive") or 0)
    except (TypeError, ValueError):
        keep = 0
    if keep > 0:
        lines.append(f"PersistentKeepalive = {keep}")
    return "\n".join(lines) + "\n"


def client_enabled(ib, client):
    """Disabled inbound or disabled client: no config is shown (same as 3x-ui's QR window)."""
    def on(v):
        return not (v is False or (not isinstance(v, bool) and str(v).strip().lower() in ("0", "false", "off", "no")))
    return on(ib.get("enable", True)) and on((client or {}).get("enable", True))
