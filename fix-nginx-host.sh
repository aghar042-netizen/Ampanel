#!/usr/bin/env bash
set -Eeuo pipefail
CONF="${NGINX_XPANEL_CONF:-/etc/nginx/sites-available/xpanel}"
if [[ "${EUID}" -ne 0 ]]; then echo "Run as root: sudo $0" >&2; exit 1; fi
if [[ ! -f "$CONF" ]]; then echo "Nginx config not found: $CONF" >&2; exit 1; fi
BACKUP="${CONF}.backup-$(date +%Y%m%d-%H%M%S)"
cp -a "$CONF" "$BACKUP"
python3 - "$CONF" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text()
old='proxy_set_header Host $host;'
new='proxy_set_header Host $http_host;'
count=s.count(old)
if count == 0:
    if new in s:
        print('Already configured: Host $http_host')
        raise SystemExit(0)
    raise SystemExit('Expected Host $host directive not found; no changes made')
if count != 1:
    raise SystemExit(f'Expected exactly one Host $host directive; found {count}; no changes made')
p.write_text(s.replace(old,new))
print('Updated Host header.')
PY
if nginx -t && systemctl reload nginx; then
  echo "Nginx reloaded. Backup: $BACKUP"
else
  cp -a "$BACKUP" "$CONF"
  nginx -t
  systemctl reload nginx || true
  echo "Nginx validation/reload failed; restored $BACKUP" >&2
  exit 1
fi
