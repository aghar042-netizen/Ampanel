#!/usr/bin/env python3
"""Safely change AMPanel's public HTTPS Nginx port and secret URI prefix.
Runs as a detached systemd job so the panel process can be restarted independently.
"""
import json, os, re, sqlite3, subprocess, sys, time, shutil, ssl
from urllib.request import Request, urlopen


def sh(cmd, timeout=60):
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           stdin=subprocess.DEVNULL, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace").strip()
    except Exception as e:
        return 1, str(e)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, content):
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def nginx_files():
    seen, files = set(), []
    for folder in ("/etc/nginx/sites-enabled", "/etc/nginx/conf.d"):
        if not os.path.isdir(folder):
            continue
        for name in os.listdir(folder):
            candidate = os.path.join(folder, name)
            try:
                real = os.path.realpath(candidate)
                if real not in seen and os.path.isfile(real):
                    seen.add(real)
                    files.append(real)
            except OSError:
                pass
    return files


def server_blocks(text):
    lines = text.splitlines(True)
    blocks, depth, start = [], 0, None
    for i, line in enumerate(lines):
        clean = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '""', line.split("#", 1)[0])
        if depth == 0 and re.match(r"^\s*server\s*\{", clean):
            start = i
        depth += clean.count("{") - clean.count("}")
        if start is not None and depth == 0:
            blocks.append((start, i, lines[start:i+1]))
            start = None
    return lines, blocks


def update_nginx_port(old_port, new_port, hostname, saved):
    """Move every matching SSL listen socket off old_port and onto new_port.

    Handles bare, IPv4, wildcard and IPv6 listen forms. In particular, 443 is
    not retained as a fallback: changing away from 443 must release it too.
    """
    changed = 0
    matched = 0
    old_token = re.compile(
        r"(?m)^(\s*listen\s+)"
        r"((?:\[[^\]]+\]|[0-9A-Za-z.*_-]+):)?"
        + re.escape(str(old_port))
        + r"(?=\s|;)([^;]*;)",
        re.I,
    )
    new_token = re.compile(
        r"(?m)^\s*listen\s+(?:(?:\[[^\]]+\]|[0-9A-Za-z.*_-]+):)?"
        + re.escape(str(new_port)) + r"(?=\s|;)", re.I
    )
    for path in nginx_files():
        try:
            original = read(path)
        except (OSError, UnicodeError):
            continue
        lines, blocks = server_blocks(original)
        touched = False
        for a, b, block_lines in blocks:
            block = "".join(block_lines)
            sm = re.search(r"(?m)^\s*server_name\s+([^;]+);", block)
            if (not sm or hostname not in sm.group(1).split()
                    or not re.search(r"(?m)^\s*ssl_certificate\s+", block)):
                continue
            matched += 1
            if old_port != new_port:
                block_new, count = old_token.subn(
                    lambda m: m.group(1) + (m.group(2) or "") + str(new_port) + m.group(3),
                    block,
                )
                if count == 0 and not new_token.search(block):
                    # No old listener matched (e.g. a nonstandard Nginx syntax).
                    # Add the requested listener without duplicating an existing one.
                    pad_match = re.search(r"(?m)^(\s*)server_name\s+", block)
                    pad = pad_match.group(1) if pad_match else "    "
                    block_new = re.sub(
                        r"(?m)^(\s*server_name\s+[^;]+;)",
                        lambda m: m.group(1) + f"\n{pad}listen {new_port} ssl;\n{pad}listen [::]:{new_port} ssl;",
                        block, count=1,
                    )
                if block_new != block:
                    lines[a:b+1] = block_new.splitlines(True)
                    touched = True
                    break
        if touched:
            if path not in saved:
                saved[path] = original
            write(path, "".join(lines))
            changed += 1
    if matched == 0:
        raise RuntimeError("SSL server block for the panel domain was not found in active Nginx configuration")
    return changed if changed else matched


def set_env_value(content, key, value):
    pattern = re.compile(r"^\s*" + re.escape(key) + r"\s*=.*$", re.M)
    line = key + '="' + str(value).replace('\\', '\\\\').replace('"', '\\"') + '"'
    if pattern.search(content):
        return pattern.sub(line, content)
    return content.rstrip() + "\n" + line + "\n"


def main():
    job = json.load(open(sys.argv[1], encoding="utf-8"))
    svc, port, old_port, path = job["service"], int(job["port"]), int(job["old_port"]), job["path"]
    env_path, status, db = job["env_path"], job["status_path"], job["db_path"]
    hostname = job["hostname"] if "hostname" in job else __import__("urllib.parse", fromlist=["urlparse"]).urlparse(job["public_url"]).hostname
    new_url = job["new_url"]
    lines, saved = [], {}

    def st(state, **kw):
        tmp = status + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"state": state, "updated": int(time.time()), "lines": lines, **kw}, f, ensure_ascii=False)
        os.replace(tmp, status)

    def log(message):
        lines.append({"t": int(time.time()), "m": str(message)[:300]})
        st("running")

    def rollback():
        for path_, content in saved.items():
            try:
                write(path_, content)
            except OSError:
                pass
        sh(["nginx", "-t"], 20)
        sh(["systemctl", "daemon-reload"], 30)
        sh(["systemctl", "reload", "nginx"], 30)
        sh(["systemctl", "restart", svc + ".service"], 90)

    try:
        log(f"Changing public HTTPS port {old_port} -> {port}; URI path {path}")
        if port != old_port:
            probe = __import__("socket").socket()
            try:
                probe.bind(("0.0.0.0", port))
            except OSError:
                raise RuntimeError("The requested public port is already in use")
            finally:
                probe.close()
        env_old = read(env_path)
        saved[env_path] = env_old
        nginx_changed = update_nginx_port(old_port, port, hostname, saved)
        log(f"Updated {nginx_changed} active Nginx configuration file(s)")
        env_new = set_env_value(env_old, "PANEL_PUBLIC_PORT", port)
        env_new = set_env_value(env_new, "PUBLIC_URL", new_url)
        env_new = set_env_value(env_new, "PANEL_URI_PATH", path)
        write(env_path, env_new)
        os.chmod(env_path, 0o600)
        rc, out = sh(["nginx", "-t"], 25)
        if rc:
            raise RuntimeError("nginx -t failed: " + out[-350:])
        rc, out = sh(["systemctl", "reload", "nginx"], 35)
        if rc:
            raise RuntimeError("Nginx reload failed: " + out[-350:])
        # Restart only to load the updated PUBLIC_URL from .env; Gunicorn's
        # private bind port and systemd unit remain unchanged.
        rc, out = sh(["systemctl", "restart", svc + ".service"], 90)
        if rc:
            raise RuntimeError("AMPanel restart failed: " + out[-350:])
        log("Checking the new public HTTPS listener")
        context = ssl._create_unverified_context()
        request = Request(f"https://127.0.0.1:{port}{path}", headers={"Host": hostname, "User-Agent": "AMPanel-address-check"})
        ok = False
        for _ in range(35):
            time.sleep(1)
            try:
                with urlopen(request, timeout=4, context=context) as response:
                    ctype = response.headers.get("content-type", "")
                    ok = 200 <= response.status < 400 and "text/html" in ctype
            except Exception:
                ok = False
            if ok:
                break
        if not ok:
            raise RuntimeError("new HTTPS address did not return the AMPanel page; verify firewall and Nginx listener")
        with sqlite3.connect(db, timeout=10) as conn:
            for key, value in (("panel_listen_port", str(port)), ("panel_uri_path", path)):
                conn.execute("INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
        log("Public address change completed")
        st("ok", ok=True, finished=int(time.time()), port=port, path=path, public_url=new_url)
    except Exception as exc:
        lines.append({"t": int(time.time()), "m": "Failed; restoring previous configuration: " + str(exc)[:250]})
        rollback()
        st("failed", ok=False, finished=int(time.time()), error=str(exc)[:350])


if __name__ == "__main__":
    main()
