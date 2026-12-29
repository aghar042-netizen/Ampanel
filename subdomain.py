"""
Subscription domain provisioning for AMPanel.

When the owner enters a subscription domain/port/path in Settings → Subscription, the panel must really
serve its own subscription page there.  This module:

  1. checks DNS,
  2. writes an nginx virtual host (only the subscription paths are proxied to AMPanel),
  3. obtains a Let's Encrypt certificate with certbot (HTTPS only),
  4. reloads nginx, opens the port in ufw (best effort),
  5. VERIFIES the result with a real HTTPS request to the public address — the domain is only accepted
     (and used for links) when that request returns the AMPanel probe answer over a valid certificate.

All external effects go through `_run` / `requests`, so tests can replace them.
"""
import os
import re
import shutil
import socket
import ssl
import subprocess
import time
from datetime import datetime, timezone
from ipaddress import ip_address

import requests

NGINX_CONF_DIR = os.getenv("SUB_NGINX_CONF_DIR", "/etc/nginx/conf.d")
ACME_ROOT = os.getenv("SUB_ACME_ROOT", "/var/www/ampanel-acme")
LE_LIVE = os.getenv("SUB_LE_LIVE", "/etc/letsencrypt/live")
LE_OPTIONS = "/etc/letsencrypt/options-ssl-nginx.conf"
CONF_PREFIX = "ampanel-sub-"
PROBE_TOKEN = "__ampanel_probe__"
PROBE_ANSWER = "ampanel-ok"
RESERVED_PORTS = {22, 25, 53, 3306, 5432, 6379}
HOST_RE = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def is_ip(host):
    try:
        ip_address(str(host).strip("[]"))
        return True
    except ValueError:
        return False


def _run(cmd, timeout=60):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()
    except FileNotFoundError:
        return 127, f"{cmd[0]}: command not found"
    except subprocess.TimeoutExpired:
        return 124, f"{cmd[0]}: timed out after {timeout}s"
    except Exception as e:                       # pragma: no cover - defensive
        return 1, f"{cmd[0]}: {e}"


def have(cmd):
    return shutil.which(cmd) is not None


def conf_path(domain, port):
    return os.path.join(NGINX_CONF_DIR, f"{CONF_PREFIX}{domain}-{port}.conf")


# ------------------------------------------------------------------ nginx config rendering
_PROXY = """    location ^~ {path} {{
        proxy_pass http://{upstream};
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 60s;
    }}
"""


def _locations(paths, upstream):
    seen, out = set(), []
    for p in paths:
        if p not in seen:
            seen.add(p)
            out.append(_PROXY.format(path=p, upstream=upstream))
    out.append("    location / { return 404; }\n")      # the panel itself is NOT exposed on the subscription host
    return "".join(out)


def render_acme_block(domain, port):
    suffix = "" if port == 443 else f":{port}"
    return f"""server {{
    listen 80;
    listen [::]:80;
    server_name {domain};
    location ^~ /.well-known/acme-challenge/ {{ root {ACME_ROOT}; default_type text/plain; }}
    location / {{ return 301 https://$host{suffix}$request_uri; }}
}}
"""


def render_ssl_block(domain, port, paths, upstream):
    d = os.path.join(LE_LIVE, domain)
    tls = (f"    include {LE_OPTIONS};\n" if os.path.exists(LE_OPTIONS)
           else "    ssl_protocols TLSv1.2 TLSv1.3;\n")
    return f"""server {{
    listen {port} ssl;
    listen [::]:{port} ssl;
    server_name {domain};
    ssl_certificate {d}/fullchain.pem;
    ssl_certificate_key {d}/privkey.pem;
{tls}    client_max_body_size 1m;
{_locations(paths, upstream)}}}
"""


def render_plain_block(domain, port, paths, upstream):
    return f"""server {{
    listen {port};
    listen [::]:{port};
    server_name {domain};
{_locations(paths, upstream)}}}
"""


# ------------------------------------------------------------------ nginx introspection
def _server_blocks(text):
    text = re.sub(r"(?m)#.*$", "", text or "")
    blocks = []
    for m in re.finditer(r"\bserver\s*\{", text):
        depth, j = 1, m.end()
        while j < len(text) and depth:
            depth += (text[j] == "{") - (text[j] == "}")
            j += 1
        blocks.append(text[m.end():j - 1])
    return blocks


def has_vhost(dump, domain, port):
    """True if an nginx server block for `domain` already listens on `port`."""
    for b in _server_blocks(dump):
        names = [n for m in re.findall(r"server_name\s+([^;]+);", b) for n in m.split()]
        if domain not in names:
            continue
        for lst in re.findall(r"\blisten\s+([^;]+);", b):
            m = re.search(r"(\d+)\s*$", lst.split()[0])
            if m and int(m.group(1)) == int(port):
                return True
    return False


def nginx_listens(dump, port):
    for b in _server_blocks(dump):
        for lst in re.findall(r"\blisten\s+([^;]+);", b):
            m = re.search(r"(\d+)\s*$", lst.split()[0])
            if m and int(m.group(1)) == int(port):
                return True
    return False


def port_is_free(port):
    for fam, addr in ((socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::")):
        s = socket.socket(fam, socket.SOCK_STREAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
            s.bind((addr, int(port)))
        except OSError as e:
            if fam == socket.AF_INET6 and e.errno in (97, 99, 10049):   # IPv6 unavailable
                continue
            return False
        finally:
            s.close()
    return True


def port_owner(port):
    """Name of the process listening on `port` (via ss), or '' if unknown/nobody."""
    rc, out = _run(["ss", "-H", "-ltnp"], 10)
    if rc != 0:
        return ""
    for ln in out.splitlines():
        parts = ln.split()
        if len(parts) < 4:
            continue
        m = re.search(r":(\d+)$", parts[3])
        if m and int(m.group(1)) == int(port):
            pm = re.search(r'users:\(\("([^"]+)"', ln)
            return pm.group(1) if pm else "?"
    return ""


def _cert_days_left(domain):
    f = os.path.join(LE_LIVE, domain, "fullchain.pem")
    if not os.path.exists(f):
        return None
    rc, out = _run(["openssl", "x509", "-enddate", "-noout", "-in", f], 10)
    m = re.search(r"notAfter=(.+)", out or "")
    if rc != 0 or not m:
        return None
    try:
        exp = datetime.strptime(m.group(1).strip(), "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
        return int((exp.timestamp() - time.time()) // 86400)
    except ValueError:
        return None


def cert_expiry(domain, port):
    """Expiry (unix ts) of the certificate actually served on domain:port; 0 if it can't be read."""
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((domain, int(port)), timeout=5) as sock:
            with ctx.wrap_socket(sock, server_hostname=domain) as ss:
                cert = ss.getpeercert()
        return int(datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc).timestamp())
    except Exception:
        return 0


# ------------------------------------------------------------------ verification
def public_url(domain, scheme, port, path):
    default = 443 if scheme == "https" else 80
    host = f"[{domain}]" if ":" in domain else domain
    return f"{scheme}://{host}" + (f":{port}" if port and port != default else "") + path


def probe(domain, scheme, port, path, timeout=8):
    """Real request to the public address. Returns (ok, message). Certificate is fully verified."""
    url = public_url(domain, scheme, port, path) + PROBE_TOKEN
    try:
        r = requests.get(url, timeout=timeout, allow_redirects=False, headers={"User-Agent": "ampanel-probe"})
    except requests.exceptions.SSLError as e:
        return False, "گواهی SSL معتبر نیست (مرورگر «ناامن» نشان می‌دهد): " + str(e)[:200]
    except requests.exceptions.ConnectTimeout:
        return False, f"اتصال به {domain}:{port or 443} تایم‌اوت شد؛ فایروال/پورت یا DNS را بررسی کنید"
    except requests.exceptions.ConnectionError as e:
        return False, f"اتصال به {domain}:{port or 443} برقرار نشد: " + str(e)[:160]
    except requests.RequestException as e:
        return False, "خطای شبکه: " + str(e)[:160]
    if r.status_code == 200 and r.text.strip() == PROBE_ANSWER:
        return True, f"{url} → پنل پاسخ داد"
    body = (r.text or "").strip().replace("\\n", " ")[:160]
    detail = f"؛ پاسخ سرور: {body!r}" if body else ""
    return False, (f"{url} پاسخ مورد انتظار AMPanel ({PROBE_ANSWER!r}) را نداد "
                   f"(HTTP {r.status_code}){detail}. مسیر باید در Nginx به upstream خود AMPanel "
                   "با حفظ URI و Host پروکسی شود؛ آن را به سرویس اشتراک 3x-ui نفرستید")


# ------------------------------------------------------------------ provisioning
def _reload_nginx():
    rc, out = _run(["nginx", "-t"], 30)
    if rc != 0:
        return False, "nginx -t: " + out[-400:]
    rc, out = _run(["systemctl", "reload", "nginx"], 30)
    if rc != 0:
        rc, out = _run(["nginx", "-s", "reload"], 30)
    return (rc == 0), (out[-300:] if rc else "")


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def provision(domain, scheme, port, paths, upstream="127.0.0.1:8080", email=""):
    """Returns dict(ok, error, steps, expiry). Never raises."""
    steps = []

    def step(name, ok, msg=""):
        steps.append(dict(step=name, ok=bool(ok), msg=str(msg)[:500]))
        return ok

    def fail(msg):
        return dict(ok=False, error=str(msg)[:900], steps=steps, expiry=0)

    domain = domain.strip().lower()
    port = int(port or (443 if scheme == "https" else 80))
    # Both public AMPanel subscription aliases must always reach this Flask app.
    # Keep any configured custom path as an additional alias; never route it to 3x-ui.
    paths = list(dict.fromkeys(["/raw/", "/s/", "/sub/"] + list(paths or [])))
    main_path = paths[-1]
    if not (HOST_RE.fullmatch(domain) or is_ip(domain)):
        return fail("دامنه نامعتبر است")
    if is_ip(domain) and scheme == "https":
        return fail("برای IP نمی‌توان گواهی SSL گرفت؛ دامنه واقعی وارد کنید یا HTTP انتخاب کنید")
    if port in RESERVED_PORTS:
        return fail(f"پورت {port} رزرو است؛ پورت دیگری انتخاب کنید")
    if scheme == "https" and port == 80:
        return fail("پورت ۸۰ برای HTTPS مجاز نیست (برای تایید دامنه لازم است)")
    if email and not EMAIL_RE.fullmatch(email):
        email = ""

    # 1) DNS
    try:
        addrs = sorted({x[4][0] for x in socket.getaddrinfo(domain, None, type=socket.SOCK_STREAM)})
    except OSError as e:
        step("dns", False, str(e))
        return fail(f"DNS دامنه {domain} پیدا نشد؛ رکورد A را به IP این سرور بزنید ({e})")
    step("dns", True, ", ".join(addrs))
    try:
        mine = requests.get("https://api.ipify.org", timeout=3).text.strip()
        if mine and mine not in addrs:
            step("dns-ip", True, f"هشدار: IP دامنه ({', '.join(addrs)}) با IP سرور ({mine}) فرق دارد؛ اگر پشت CDN نیستید SSL شکست می‌خورد")
    except Exception:
        pass

    have_nginx = have("nginx")
    target = conf_path(domain, port)
    backup = None
    if not have_nginx:
        step("nginx", True, "nginx روی سرور نیست؛ فرض شده reverse proxy را خودتان تنظیم کرده‌اید")
    else:
        if os.path.exists(target):
            with open(target, encoding="utf-8") as f:
                backup = f.read()
            os.remove(target)               # so our own previous file is not mistaken for a foreign vhost
            _reload_nginx()                 # release the port our previous (failed) attempt left open in nginx
        rc, dump = _run(["nginx", "-T"], 30)
        if rc != 0:
            if backup is not None:
                _write(target, backup)
            step("nginx", False, dump[-300:])
            return fail("خواندن تنظیمات nginx ممکن نشد: " + dump[-300:])

        def rollback():
            try:
                if backup is not None:
                    _write(target, backup)
                elif os.path.exists(target):
                    os.remove(target)
                _reload_nginx()
            except OSError:
                pass

        foreign = has_vhost(dump, domain, port)
        if foreign:
            step("nginx", True, f"یک server block برای {domain}:{port} از قبل وجود دارد؛ تغییری داده نشد")
        else:
            owner = ""
            if not nginx_listens(dump, port) and not port_is_free(port):
                owner = port_owner(port)
                if owner != "nginx":           # nginx itself may still hold the port from an earlier attempt: that is fine
                    if backup is not None:
                        _write(target, backup)
                        _reload_nginx()
                    who = f" ({owner})" if owner and owner != "?" else ""
                    step("port", False, f"پورت {port} در حال استفاده است{who}")
                    return fail(f"پورت {port} توسط برنامه دیگری{who} استفاده می‌شود (مثلاً ساب خود 3x-ui)؛ پورت آزاد دیگری انتخاب کنید")
            step("port", True, f"پورت {port} آزاد/در اختیار nginx است")
            if scheme == "https":
                days = _cert_days_left(domain)
                if days is None or days < 14:
                    if not have("certbot"):
                        return fail("certbot روی سرور نصب نیست؛ نصب کنید: apt install certbot")
                    use_webroot = not has_vhost(dump, domain, 80)
                    if use_webroot:
                        os.makedirs(ACME_ROOT, exist_ok=True)
                        _write(target, render_acme_block(domain, port))
                        ok, msg = _reload_nginx()
                        if not step("nginx-acme", ok, msg):
                            rollback()
                            return fail("nginx برای تایید دامنه آماده نشد: " + msg)
                    cmd = ["certbot", "certonly", "--non-interactive", "--agree-tos", "--keep-until-expiring",
                           "-d", domain, "--deploy-hook", "systemctl reload nginx"]
                    cmd += (["--webroot", "-w", ACME_ROOT] if use_webroot else ["--nginx"])
                    cmd += (["--email", email] if email else ["--register-unsafely-without-email"])
                    rc, out = _run(cmd, 240)
                    if not step("certbot", rc == 0, out[-500:]):
                        rollback()
                        return fail("دریافت SSL ناموفق بود (دامنه باید به این سرور اشاره کند و پورت ۸۰ باز باشد): " + out[-600:])
                else:
                    step("certbot", True, f"گواهی معتبر موجود است ({days} روز)")
                acme = render_acme_block(domain, port) if not has_vhost(dump, domain, 80) else ""
                _write(target, acme + render_ssl_block(domain, port, paths, upstream))
            else:
                _write(target, render_plain_block(domain, port, paths, upstream))
            ok, msg = _reload_nginx()
            if not step("nginx", ok, msg or "کانفیگ nginx اعمال شد"):
                rollback()
                return fail("اعمال تنظیمات nginx ناموفق بود: " + msg)
            # remove vhosts of previously configured subscription domains
            for fn in os.listdir(NGINX_CONF_DIR):
                if fn.startswith(CONF_PREFIX) and fn.endswith(".conf") and os.path.join(NGINX_CONF_DIR, fn) != target:
                    try:
                        os.remove(os.path.join(NGINX_CONF_DIR, fn))
                    except OSError:
                        pass
            _reload_nginx()
            if have("ufw"):
                rc, out = _run(["ufw", "status"], 10)
                if rc == 0 and "inactive" not in out.lower() and "active" in out.lower():
                    rc, out = _run(["ufw", "allow", f"{port}/tcp"], 10)
                    step("firewall", rc == 0, out[-120:] or f"ufw allow {port}/tcp")

    # verification: real request to the public address (valid certificate required)
    time.sleep(0.5)
    bad = []
    for pth in dict.fromkeys(["/s/", "/sub/", main_path]):
        ok, msg = probe(domain, scheme, port, pth)
        step("verify", ok, msg)
        if not ok:
            bad.append(msg)
    if bad:
        if have_nginx and backup is None and os.path.exists(target):
            try:
                os.remove(target)
                _reload_nginx()
            except OSError:
                pass
        return fail(bad[0])
    return dict(ok=True, error="", steps=steps, expiry=cert_expiry(domain, port) if scheme == "https" else 0)
