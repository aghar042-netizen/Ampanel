"""Subscription output helpers (pure logic, no Flask / DB access so it is easy to test).

* remark templates   -> ``render`` / ``get_remark`` / ``set_remark``
* dummy status node  -> ``dummy_link``
* month-end expiry   -> ``display_expiry``
* client IP + limit  -> ``parse_cidrs`` / ``client_ip`` / ``RateLimiter``
"""
import base64
import binascii
import ipaddress
import json
import math
import re
import threading
import time
from collections import deque
from datetime import datetime, timezone, tzinfo
from urllib.parse import quote, unquote

try:                                    # tzdata may be missing on very small images
    from zoneinfo import ZoneInfo
except ImportError:                     # pragma: no cover
    ZoneInfo = None

TOKEN_RE = re.compile(r"\{\{\s*([A-Z_]+)\s*\}\}")

IDENTITY_TOKENS = frozenset({"EMAIL", "USERNAME"})
USAGE_TOKENS = frozenset({"TRAFFIC_LEFT", "TRAFFIC_USED", "TRAFFIC_TOTAL", "DAYS_LEFT", "EXPIRE_DATE"})
ALL_TOKENS = IDENTITY_TOKENS | USAGE_TOKENS | {"INBOUND", "SUB_ID"}

DEFAULT_EXPIRED_TEMPLATE = "⛔ {{EMAIL}} | Expired: {{EXPIRE_DATE}}"
DEFAULT_DEPLETED_TEMPLATE = "🚫 {{EMAIL}} | Traffic Depleted | {{TRAFFIC_USED}}/{{TRAFFIC_TOTAL}}"
DEFAULT_INFO_TEMPLATE = "{{EMAIL}}|📊{{TRAFFIC_LEFT}}|⏳{{DAYS_LEFT}}D"
DEFAULT_REMARK_MODEL = "-ieo"
DEFAULT_EXTERNAL_UA = "v2rayNG/1.8.5"
DEFAULT_UPDATE_INTERVAL = 12
DEFAULT_RATE_PER_MIN = 60

_REMARK_MODEL_RE = re.compile(r"[-_@:.| ][ieo]{1,3}")
_TIDY_EDGE = " \t-_:·•,"
_DUP_SEP = re.compile(r"([-_:·•])(?:\s*\1)+")


# --------------------------------------------------------------------------- remark model
def valid_remark_model(model):
    """3x-ui style model: one separator character followed by the order of i(nbound) e(mail) o(ther)."""
    model = str(model or "")
    return bool(_REMARK_MODEL_RE.fullmatch(model)) and len(set(model[1:])) == len(model) - 1


def build_remark(model, inbound="", email="", other=""):
    model = model if valid_remark_model(model) else DEFAULT_REMARK_MODEL
    parts = {"i": str(inbound or "").strip(), "e": str(email or ""), "o": str(other or "")}
    return model[0].join(parts[ch] for ch in model[1:] if parts[ch])


# --------------------------------------------------------------------------- number formatting
def fmt_gb(gb, unlimited="∞"):
    """41.6 -> '41.60GB'. ``None`` means unlimited."""
    if gb is None:
        return unlimited
    return f"{max(float(gb), 0.0):.2f}GB"


def days_left(expiry, now=None):
    """Whole days left (rounded up). ``None`` when the subscription never expires."""
    if not expiry or expiry <= 0:
        return None
    now = time.time() if now is None else now
    return max(0, math.ceil((expiry - now) / 86400))


def get_tz(name=""):
    """Panel timezone; falls back to the server's local zone for an empty or unknown name."""
    name = str(name or "").strip()
    if name and ZoneInfo is not None:
        try:
            return ZoneInfo(name)
        except Exception:
            pass
    return datetime.now().astimezone().tzinfo or timezone.utc


def valid_tz(name):
    if ZoneInfo is None:
        return False
    try:
        ZoneInfo(str(name))
        return True
    except Exception:
        return False


def fmt_date(ts, tz):
    return datetime.fromtimestamp(int(ts), tz).strftime("%Y-%m-%d") if ts and ts > 0 else "∞"


def build_values(*, inbound="", email="", sub_id="", total_gb=0.0, used_gb=0.0, expiry=0, tz=timezone.utc, now=None):
    """Token -> text map for one subscriber."""
    left = None if not total_gb or total_gb <= 0 else max(total_gb - used_gb, 0.0)
    dl = days_left(expiry, now)
    local = str(email or "").split("@", 1)[0]
    return {
        "INBOUND": str(inbound or ""), "EMAIL": str(email or ""), "USERNAME": local, "SUB_ID": str(sub_id or ""),
        "TRAFFIC_LEFT": fmt_gb(left), "TRAFFIC_USED": fmt_gb(used_gb),
        "TRAFFIC_TOTAL": fmt_gb(total_gb if total_gb and total_gb > 0 else None),
        "DAYS_LEFT": "∞" if dl is None else str(dl), "EXPIRE_DATE": fmt_date(expiry, tz),
    }


# --------------------------------------------------------------------------- template rendering
def render(template, values, drop=frozenset()):
    """Fill ``{{TOKEN}}`` placeholders.

    ``drop`` lists tokens that must come out empty. The template is cut into ``|`` segments; a segment whose
    tokens all came out empty (e.g. ``📊{{TRAFFIC_LEFT}}`` on a link that must not show usage) disappears
    together with its separator, and dangling ``-``/``:`` characters around removed tokens are tidied.
    Unknown tokens are left untouched.
    """
    out = []
    for seg in str(template or "").split("|"):
        known = [m for m in TOKEN_RE.findall(seg) if m in values]
        empty = [False]

        def sub(m, empty=empty):
            name = m.group(1)
            if name not in values:
                return m.group(0)
            val = "" if name in drop else str(values[name])
            if not val.strip():
                empty[0] = True
            return val

        text = TOKEN_RE.sub(sub, seg)
        if known and not any(t not in drop and str(values.get(t, "")).strip() for t in known):
            continue                                # nothing meaningful left in this segment
        if empty[0]:                                # a token vanished: tidy what it left behind
            lead = text[:len(text) - len(text.lstrip())]
            trail = text[len(text.rstrip()):]
            core = _DUP_SEP.sub(r"\1", text.strip()).strip(_TIDY_EDGE)
            text = (lead + core + trail) if core else ""
        if text.strip():
            out.append(text)
    return "|".join(out).strip()


def pick_drop(*, first, dummy, show_identity):
    """Tokens to blank for one real link of the subscription body."""
    drop = set()
    if dummy or not first:
        drop |= USAGE_TOKENS                       # usage lives on the dummy node, or on the first link only
    if not show_identity and (dummy or not first):
        drop |= IDENTITY_TOKENS
    return frozenset(drop)


# --------------------------------------------------------------------------- link remark read / write
def _b64d(s):
    s = s.strip()
    return base64.b64decode(s + "=" * (-len(s) % 4), altchars=b"-_" if ("-" in s or "_" in s) else None)


def get_remark(link):
    if link[:8].lower() == "vmess://":
        try:
            return str(json.loads(_b64d(link[8:]).decode("utf-8", "ignore")).get("ps") or "")
        except (ValueError, binascii.Error):
            return ""
    return unquote(link.partition("#")[2])


def set_remark(link, remark):
    if link[:8].lower() == "vmess://":
        try:
            obj = json.loads(_b64d(link[8:]).decode("utf-8", "ignore"))
            obj["ps"] = remark
            raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
            return "vmess://" + base64.b64encode(raw).decode()
        except (ValueError, binascii.Error):
            return link
    return link.split("#", 1)[0] + "#" + quote(remark, safe="")


def inbound_part(remark, email):
    """Best effort 'inbound' label out of a link remark such as ``Germany-john`` (works for upstream links too)."""
    rem = str(remark or "")
    if email:
        rem = rem.replace(email, "")
    return rem.strip(" -_@:.|")


def dummy_link(remark):
    """A harmless SOCKS entry that only exists to show a text (and the usage numbers) in the client's list."""
    cred = base64.urlsafe_b64encode(b"none:none").decode().rstrip("=")
    return f"socks://{cred}@127.0.0.1:1#{quote(remark or '-', safe='')}"


# --------------------------------------------------------------------------- expiry header
def display_expiry(expiry, tz, month_end):
    """Expiry (unix seconds) reported in the Subscription-Userinfo header.

    With ``month_end`` on, an expiry of exactly 00:00:00 on day 1 (panel timezone) is reported one second
    earlier, i.e. as the last second of the previous month. The real cut-off is never changed.
    """
    try:
        expiry = int(expiry or 0)
    except (TypeError, ValueError):
        return 0
    if not month_end or expiry <= 0:
        return expiry
    dt = datetime.fromtimestamp(expiry, tz)
    if dt.day == 1 and dt.hour == dt.minute == dt.second == 0:
        return expiry - 1
    return expiry


# --------------------------------------------------------------------------- client ip + rate limit
LOOPBACK_NETS = (ipaddress.ip_network("127.0.0.0/8"), ipaddress.ip_network("::1/128"))


def parse_cidrs(text):
    """Parse a comma / space / newline separated list. Returns (networks, invalid_entries)."""
    nets, bad = [], []
    for tok in re.split(r"[\s,;]+", str(text or "").strip()):
        if not tok:
            continue
        try:
            nets.append(ipaddress.ip_network(tok, strict=False))
        except ValueError:
            bad.append(tok)
    return nets, bad


def _ip(s):
    try:
        ip = ipaddress.ip_address(str(s).strip().strip("[]"))
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        return ip.ipv4_mapped
    return ip


def _in(ip, nets):
    return any(ip.version == n.version and ip in n for n in nets)


def client_ip(peer, forwarded_for="", real_ip="", trusted=()):
    """Address a request is counted by.

    Forwarding headers are believed only when the TCP peer is a trusted proxy (loopback is always trusted, the
    configured CIDRs are added to it). The
    X-Forwarded-For chain is then walked from the right, skipping further trusted proxies; the first
    untrusted address is the client. Anything else is counted by the peer itself.
    """
    nets = list(trusted) + list(LOOPBACK_NETS)
    peer_ip = _ip(peer)
    if peer_ip is None:
        return str(peer or "")
    if not _in(peer_ip, nets):
        return str(peer_ip)
    chain = [x for x in re.split(r"\s*,\s*", str(forwarded_for or "").strip()) if x]
    candidate = peer_ip
    for item in reversed(chain):
        ip = _ip(item)
        if ip is None:
            break
        candidate = ip
        if not _in(ip, nets):
            return str(ip)
    if not chain:
        ip = _ip(real_ip) if real_ip else None
        if ip is not None:
            return str(ip)
    return str(candidate)


class RateLimiter:
    """Sliding-window limiter, per key, in memory (the panel runs as one gunicorn process)."""
    MAX_KEYS = 50000

    def __init__(self):
        self._hits, self._lock, self._gc = {}, threading.Lock(), 0.0

    def hit(self, key, limit, window=60.0, now=None):
        """Register a request. Returns (allowed, retry_after_seconds)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            if now - self._gc > window or len(self._hits) > self.MAX_KEYS:
                self._gc = now
                for k in [k for k, q in self._hits.items() if not q or now - q[-1] >= window]:
                    del self._hits[k]
                if len(self._hits) > self.MAX_KEYS:
                    self._hits.clear()
            q = self._hits.setdefault(key, deque())
            while q and now - q[0] >= window:
                q.popleft()
            if len(q) >= max(1, int(limit)):
                return False, max(1, math.ceil(q[0] + window - now))
            q.append(now)
            return True, 0

    def reset(self):
        with self._lock:
            self._hits.clear()
