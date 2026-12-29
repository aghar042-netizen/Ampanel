"""TLS helpers shared by the 3x-ui and PasarGuard HTTP clients."""
import requests

# handshake / connection dropped half-way: a network problem, not a certificate problem
_CUT = ("unexpected_eof", "eof occurred", "connection reset", "connection aborted", "broken pipe")


class PanelSession(requests.Session):
    """``requests`` lets REQUESTS_CA_BUNDLE / CURL_CA_BUNDLE override ``session.verify = False``,
    so "Verify SSL certificate: off" was silently ignored on servers that define them."""

    def merge_environment_settings(self, url, proxies, stream, verify, cert):
        if verify is None and self.verify is False:
            verify = False
        return super().merge_environment_settings(url, proxies, stream, verify, cert)


def is_tls_cut(e):
    t = str(e).lower()
    return isinstance(e, requests.exceptions.SSLError) and "certificate" not in t and any(k in t for k in _CUT)


def is_transient(e):
    """A network error that a fresh connection usually fixes."""
    if not isinstance(e, requests.exceptions.ConnectionError):
        return False
    return not isinstance(e, requests.exceptions.SSLError) or is_tls_cut(e)


def tls_message(e):
    t = str(e).lower()
    if "certificate has expired" in t:
        return "خطای TLS/SSL: گواهی پنل منقضی شده است؛ آن را تمدید کنید"
    if "self-signed" in t or "self signed" in t:
        return "خطای TLS/SSL: گواهی پنل self-signed است؛ «بررسی SSL» را برای این پنل خاموش کنید"
    if "hostname mismatch" in t or "doesn't match" in t or "ip address mismatch" in t:
        return "خطای TLS/SSL: گواهی برای این دامنه/IP صادر نشده است؛ آدرس پنل را با دامنه‌ی گواهی وارد کنید"
    if "certificate" in t:
        return "خطای TLS/SSL: گواهی پنل معتبر نیست (زنجیره‌ی گواهی/fullchain را بررسی کنید)"
    if "wrong_version_number" in t or "wrong version number" in t or "record layer failure" in t:
        return "خطای TLS/SSL: پروتکل اشتباه است؛ آدرس پنل را بررسی کنید (http به‌جای https یا پورت اشتباه)"
    if is_tls_cut(e):
        return "خطای TLS/SSL: اتصال امن وسط کار قطع شد (فیلترینگ/فایروال/فشار روی پنل)؛ مشکل از گواهی نیست"
    reason = str(e).rsplit("SSLError(", 1)[-1].strip(" ()'\"")[:120]
    return f"خطای TLS/SSL: {reason}"
