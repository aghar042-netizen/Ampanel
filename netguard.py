"""
Outbound URL validation for server-side requests (SSRF guard).

Two policies:

* allow_private=True  (default) - for 3x-ui panel URLs entered by the owner. Panels often
  live on the same VPS or a private network, so loopback/RFC1918 are allowed, but link-local
  (cloud metadata, 169.254.0.0/16, fe80::/10), unspecified, multicast and reserved ranges are not.
* allow_private=False - for user-supplied URLs that should only reach the public internet
  (used by the upcoming Domains module).

Every address the hostname resolves to is checked, which also covers decimal/octal/hex IPv4
spellings and IPv4-mapped IPv6 addresses. Limitation: a hostname can resolve differently later
(DNS rebinding); callers that fetch the URL should re-check close to the request.
"""
import ipaddress
import socket
from urllib.parse import urlparse

BLOCKED_HOSTNAMES = {"metadata.google.internal", "metadata", "instance-data"}


def _ip_problem(ip, allow_private):
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_link_local:
        return "link-local/metadata address"
    if ip.is_unspecified or ip.is_multicast or ip.is_reserved:
        return "unspecified, multicast or reserved address"
    if not allow_private and (ip.is_private or ip.is_loopback):
        return "private or loopback address"
    return None


def check_url(url, allow_private=True, resolve=True, schemes=("http", "https")):
    """Return None if the URL is acceptable, otherwise a short English reason string."""
    try:
        pr = urlparse(str(url or "").strip())
        host = pr.hostname
        port = pr.port  # raises ValueError for an invalid port
    except ValueError:
        return "malformed URL"
    if pr.scheme not in schemes:
        return "unsupported URL scheme"
    if not host:
        return "missing host"
    if pr.username is not None or pr.password is not None:
        return "credentials in the URL are not allowed"
    if host.lower().rstrip(".") in BLOCKED_HOSTNAMES:
        return "blocked hostname"
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        return _ip_problem(literal, allow_private)
    if not resolve:
        return None
    try:
        infos = socket.getaddrinfo(host, port or (443 if pr.scheme == "https" else 80),
                                   type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError):
        return "hostname could not be resolved"
    for info in infos:
        addr = info[4][0].split("%")[0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            return "unparseable resolved address"
        problem = _ip_problem(ip, allow_private)
        if problem:
            return problem
    return None
