#!/usr/bin/env bash
# Safely add AMPanel subscription aliases to one explicitly selected Nginx vhost.
# Usage: sudo bash fix_subscription_nginx.sh /path/to/vhost.conf sub.azhdarshop.ir 2097 127.0.0.1:8080
set -Eeuo pipefail

CONF="${1:-}"
DOMAIN="${2:-}"
PORT="${3:-}"
UPSTREAM="${4:-127.0.0.1:8080}"

[[ $EUID -eq 0 ]] || { echo "Run as root." >&2; exit 1; }
[[ -n "$CONF" && -f "$CONF" && ! -L "$CONF" ]] || { echo "Pass an existing regular vhost file (not a symlink)." >&2; exit 2; }
[[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ ]] || { echo "Invalid domain." >&2; exit 2; }
[[ "$PORT" =~ ^[0-9]{1,5}$ ]] && (( PORT >= 1 && PORT <= 65535 )) || { echo "Invalid port." >&2; exit 2; }
[[ "$UPSTREAM" =~ ^[A-Za-z0-9.-]+:[0-9]{1,5}$ ]] || { echo "Invalid upstream; expected host:port." >&2; exit 2; }

BACKUP="${CONF}.before-ampanel-sub-routing.$(date +%Y%m%d%H%M%S)"
cp -a -- "$CONF" "$BACKUP"
export CONF DOMAIN PORT UPSTREAM

if ! python3 - <<'PY'
import os, re, sys
path, domain, port, upstream = (os.environ[k] for k in ("CONF", "DOMAIN", "PORT", "UPSTREAM"))
text = open(path, encoding="utf-8").read()

def blocks(src):
    # Find server blocks and balance braces while respecting comments and quotes.
    for m in re.finditer(r'\bserver\s*\{', src):
        start = m.start()
        i, depth, quote, comment = m.end(), 1, None, False
        while i < len(src) and depth:
            c = src[i]
            if comment:
                if c == '\n': comment = False
            elif quote:
                if c == '\\': i += 1
                elif c == quote: quote = None
            elif c == '#': comment = True
            elif c in ('"', "'"): quote = c
            elif c == '{': depth += 1
            elif c == '}': depth -= 1
            i += 1
        if depth == 0:
            yield start, i, src[start:i]

matches = []
for start, end, block in blocks(text):
    names = re.search(r'(?m)^\s*server_name\s+([^;]+);', block)
    listens = re.findall(r'(?m)^\s*listen\s+([^;]+);', block)
    name_match = names and domain in names.group(1).split()
    port_match = any(re.search(r'(?<!\d)' + re.escape(port) + r'(?!\d)', x) for x in listens)
    if name_match and port_match:
        matches.append((start, end, block))

if len(matches) != 1:
    print(f"Expected exactly one server block for {domain}:{port}; found {len(matches)}. No changes made.", file=sys.stderr)
    sys.exit(3)

start, end, block = matches[0]
for prefix in ("/s/", "/sub/"):
    found = re.search(r'(?m)^\s*location\s+(?:\^~\s+)?' + re.escape(prefix) + r'\s*\{(.*?)^\s*\}', block, re.S)
    if found:
        body = found.group(1)
        if not re.search(r'\bproxy_pass\s+http://' + re.escape(upstream) + r'\s*;', body):
            print(f"Existing {prefix} location does not proxy to {upstream}; refusing to overwrite it.", file=sys.stderr)
            sys.exit(4)

missing = []
for prefix in ("/s/", "/sub/"):
    if not re.search(r'(?m)^\s*location\s+(?:\^~\s+)?' + re.escape(prefix) + r'\s*\{', block):
        missing.append(prefix)

if not missing:
    print("Both /s/ and /sub/ locations already exist and target the specified AMPanel upstream.")
    sys.exit(0)

snippets = []
for prefix in missing:
    snippets.append(
        f"    location ^~ {prefix} {{\n"
        f"        proxy_pass http://{upstream};\n"
        f"        proxy_http_version 1.1;\n"
        f"        proxy_set_header Host $host;\n"
        f"        proxy_set_header X-Real-IP $remote_addr;\n"
        f"        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
        f"        proxy_set_header X-Forwarded-Proto $scheme;\n"
        f"        proxy_read_timeout 60s;\n"
        f"    }}\n"
    )
new_block = block[:-1] + "\n" + "".join(snippets) + "}"
open(path, "w", encoding="utf-8").write(text[:start] + new_block + text[end:])
print("Added " + ", ".join(missing) + " to the selected AMPanel vhost.")
PY
then
  cp -a -- "$BACKUP" "$CONF"
  echo "Patch refused; original configuration restored." >&2
  exit 1
fi

if ! nginx -t; then
  cp -a -- "$BACKUP" "$CONF"
  nginx -t || true
  echo "nginx -t failed; original configuration restored. Backup: $BACKUP" >&2
  exit 1
fi

if ! systemctl reload nginx; then
  cp -a -- "$BACKUP" "$CONF"
  nginx -t && systemctl reload nginx || true
  echo "Nginx reload failed; original configuration restored. Backup: $BACKUP" >&2
  exit 1
fi

echo "Applied successfully. Backup: $BACKUP"
