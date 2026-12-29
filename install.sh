#!/usr/bin/env bash
# AMPanel Premium / Sanaei Edition - interactive installer and manager
set -Eeuo pipefail

APP_NAME="AMPanel Premium"
SERVICE="ampanel"
INSTALL_DIR="/opt/ampanel"
SERVICE_FILE="/etc/systemd/system/ampanel.service"
NGINX_FILE="/etc/nginx/sites-available/ampanel"
LOG_FILE="/var/log/ampanel-install.log"
BACKUP_DIR="/var/backups/ampanel"

# Adopt the existing production layout when this package is run on the user's
# current XPanel installation. Do not create a parallel /opt/ampanel service.
LEGACY_XPANEL=0
if [[ -d /opt/xpanel && -f /opt/xpanel/.env && -f /etc/systemd/system/xpanel.service ]]; then
  SERVICE="xpanel"
  INSTALL_DIR="/opt/xpanel"
  SERVICE_FILE="/etc/systemd/system/xpanel.service"
  # Preserve the existing Nginx vhost and its TLS configuration on updates.
  NGINX_FILE=""
  BACKUP_DIR="/var/backups/xpanel"
  LEGACY_XPANEL=1
fi
SELF="$(readlink -f -- "${BASH_SOURCE[0]}")"
LOCAL_SRC_DIR="$(dirname -- "$SELF")"
SRC_DIR=""            # set by prepare_source (latest commit downloaded from GitHub)
WORK_DIR=""           # temporary extraction directory (removed automatically)
MANAGER_DIR="/usr/local/lib/ampanel"
MANAGER_FILE="$MANAGER_DIR/manager.sh"
CMD_FILE="/usr/local/bin/ampanel"
# Public GitHub source. Install and update ALWAYS download the latest commit from here;
# no ZIP archive and no old files on the server are used.
AMPANEL_GITHUB_REPO="${AMPANEL_GITHUB_REPO:-aghar042-netizen/Ampanel}"
AMPANEL_GITHUB_BRANCH="${AMPANEL_GITHUB_BRANCH:-main}"
# Installed commit SHA, written inside the install directory after each successful install/update.
VERSION_FILE_NAME=".ampanel-version"
SOURCE_SHA=""

# ---------- terminal UI ----------
C_RESET='\033[0m'; C_BLUE='\033[1;34m'; C_CYAN='\033[1;36m'; C_GREEN='\033[1;32m'; C_YELLOW='\033[1;33m'; C_RED='\033[1;31m'; C_WHITE='\033[1;37m'; C_DIM='\033[2m'
C_A1='\033[1;38;5;51m'; C_A2='\033[1;38;5;45m'; C_A3='\033[1;38;5;39m'; C_A4='\033[1;38;5;63m'; C_A5='\033[1;38;5;135m'; C_A6='\033[1;38;5;171m'; C_ORG='\033[1;38;5;214m'
if [[ ! -t 1 ]]; then C_A1=''; C_A2=''; C_A3=''; C_A4=''; C_A5=''; C_A6=''; C_ORG='';  C_RESET=''; C_BLUE=''; C_CYAN=''; C_GREEN=''; C_YELLOW=''; C_RED=''; C_WHITE=''; C_DIM=''; fi

line(){ printf '%b\n' "${C_BLUE}════════════════════════════════════════════════════════════${C_RESET}"; }
ok(){ printf '%b\n' "${C_GREEN}✔${C_RESET} $*"; }
warn(){ printf '%b\n' "${C_YELLOW}⚠${C_RESET} $*"; }
err(){ printf '%b\n' "${C_RED}✖${C_RESET} $*" >&2; }
info(){ printf '%b\n' "${C_CYAN}➜${C_RESET} $*"; }
pause(){ echo; read -r -p "Press Enter to return to the menu... " _ || true; }
# Typing `ampanel` at ANY installer/manager prompt aborts the current menu action
# and returns to the top-level manager. Actions run in subshells, so exit 99 is local.
read(){
  builtin read "$@"; local rc=$? target_name="${!#}" target_value="";
  [[ -n "$target_name" ]] && target_value="${!target_name}" || true
  if [[ "${target_value,,}" == "ampanel" ]]; then
    printf "\nReturning to the AMPanel main menu...\n" >&2
    exit 99
  fi
  return "$rc"
}
run_menu_action(){
  local rc=0
  ( "$@" ) || rc=$?
  if (( rc == 99 )); then return 0; fi
  pause
}
need_root(){ if [[ $EUID -ne 0 ]]; then err "This operation requires root privileges. Run the installer with sudo."; return 1; fi; }
confirm(){ local answer; read -r -p "$1 [y/N]: " answer || true; [[ "${answer,,}" == "y" || "${answer,,}" == "yes" ]]; }
step_header(){ echo; printf '%b\n' "  ${C_A3}◆${C_RESET} ${C_WHITE}$*${C_RESET}"; printf '%b\n' "  ${C_DIM}────────────────────────────────────────────────${C_RESET}"; }
kv(){ printf '  %b%-15s%b %b\n' "$C_DIM" "$1" "$C_RESET" "$2"; }

show_header(){
  clear 2>/dev/null || true
  printf '%b\\n' "${C_A1}╔════════════════════════════════════════════════════════════╗${C_RESET}"
  printf '%b\\n' "${C_A2}║${C_RESET}          ${C_A1}✦  A M P A N E L  ✦${C_RESET}  ${C_A5}AMPanel CONTROL CENTER${C_RESET}             ${C_A2}║${C_RESET}"
  printf '%b\\n' "${C_A1}╚════════════════════════════════════════════════════════════╝${C_RESET}"
  printf '%b\n' "${C_A1}    █████╗ ███╗   ███╗${C_RESET}${C_A4}██████╗  █████╗ ███╗   ██╗███████╗██╗${C_RESET}"
  printf '%b\n' "${C_A2}   ██╔══██╗████╗ ████║${C_RESET}${C_A4}██╔══██╗██╔══██╗████╗  ██║██╔════╝██║${C_RESET}"
  printf '%b\n' "${C_A3}   ███████║██╔████╔██║${C_RESET}${C_A5}██████╔╝███████║██╔██╗ ██║█████╗  ██║${C_RESET}"
  printf '%b\n' "${C_A4}   ██╔══██║██║╚██╔╝██║${C_RESET}${C_A5}██╔═══╝ ██╔══██║██║╚██╗██║██╔══╝  ██║${C_RESET}"
  printf '%b\n' "${C_A5}   ██║  ██║██║ ╚═╝ ██║${C_RESET}${C_A6}██║     ██║  ██║██║ ╚████║███████╗███████╗${C_RESET}"
  printf '%b\n' "${C_A6}   ╚═╝  ╚═╝╚═╝     ╚═╝${C_RESET}${C_A6}╚═╝     ╚═╝  ╚═╝╚═╝  ╚═══╝╚══════╝╚══════╝${C_RESET}"
  printf '%b\n' "${C_ORG}                  ✦  PREMIUM  •  SANAEI EDITION  ✦${C_RESET}"
  line
  local state="${C_RED}● Not installed${C_RESET}"
  if systemctl is-active --quiet "$SERVICE" 2>/dev/null; then state="${C_GREEN}● Active${C_RESET}"
  elif [[ -d "$INSTALL_DIR" ]]; then state="${C_YELLOW}● Stopped${C_RESET}"; fi
  printf "  %bService:%b %b     %bPath:%b %s\n" "$C_DIM" "$C_RESET" "$state" "$C_DIM" "$C_RESET" "$INSTALL_DIR"
  local ver=""
  if [[ -f "$INSTALL_DIR/$VERSION_FILE_NAME" ]]; then ver="$(head -n 1 "$INSTALL_DIR/$VERSION_FILE_NAME" 2>/dev/null | cut -c1-7)"; fi
  printf "  %bInstalled version:%b %s\n" "$C_DIM" "$C_RESET" "${ver:-unknown}"
  if (( LEGACY_XPANEL )); then warn "Existing AMPanel installation detected: updates preserve its current Nginx configuration and public address."; fi
  line
  printf '%b\n' "  ${C_CYAN}${C_DIM}── Setup ─────────────────────────────${C_RESET}"
  printf '%b\n' "  ${C_GREEN}[1]${C_RESET}  Install AMPanel ${C_DIM}(latest version from GitHub)${C_RESET}"
  printf '%b\n' "  ${C_GREEN}[2]${C_RESET}  Update AMPanel ${C_DIM}(latest version from GitHub)${C_RESET}"
  printf '%b\n' "  ${C_GREEN}[3]${C_RESET}  Change owner username and password"
  printf '%b\n' "  ${C_RED}[4]${C_RESET}  Uninstall AMPanel completely"
  printf '%b\n' "  ${C_CYAN}${C_DIM}── Manage ────────────────────────────${C_RESET}"
  printf '%b\n' "  ${C_A3}[5]${C_RESET}  Service status and health check"
  printf '%b\n' "  ${C_A3}[6]${C_RESET}  Restart AMPanel"
  printf '%b\n' "  ${C_A3}[7]${C_RESET}  View live application logs"
  printf '%b\n' "  ${C_A3}[8]${C_RESET}  Repair / reinstall dependencies"
  printf '%b\n' "  ${C_A3}[9]${C_RESET}  Create a secure backup"
  printf '%b\n' "  ${C_A3}[10]${C_RESET} Issue / renew SSL certificate"
  printf '%b\n' "  ${C_CYAN}${C_DIM}──────────────────────────────────────${C_RESET}"
  printf '%b\n' "  ${C_YELLOW}[0]${C_RESET}  Exit"
  line
}

# ---------- source: latest public commit from GitHub ----------
# Nothing is read from ZIP files or from stale files on the server. AMPANEL_SOURCE_DIR is only
# used by the wrappers (install-github.sh / github-update.sh) that already downloaded the commit.
prepare_source(){
  need_root || return 1
  SRC_DIR=""; SOURCE_SHA=""
  if [[ -n "${AMPANEL_SOURCE_DIR:-}" ]]; then
    local explicit_src
    explicit_src="$(readlink -f -- "$AMPANEL_SOURCE_DIR" 2>/dev/null || true)"
    if [[ -n "$explicit_src" && -f "$explicit_src/app.py" && -f "$explicit_src/requirements.txt" ]]; then
      SRC_DIR="$explicit_src"
    else
      err "AMPANEL_SOURCE_DIR does not contain app.py and requirements.txt: ${AMPANEL_SOURCE_DIR}"; return 1
    fi
  else
    [[ "$AMPANEL_GITHUB_REPO" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || { err "Invalid GitHub repository: $AMPANEL_GITHUB_REPO"; return 1; }
    [[ "$AMPANEL_GITHUB_BRANCH" =~ ^[A-Za-z0-9._/-]+$ && "$AMPANEL_GITHUB_BRANCH" != -* && "$AMPANEL_GITHUB_BRANCH" != *..* ]] || { err "Invalid GitHub branch: $AMPANEL_GITHUB_BRANCH"; return 1; }
    if ! command -v git >/dev/null 2>&1; then
      info "Installing git..."
      export DEBIAN_FRONTEND=noninteractive
      apt-get update && apt-get install -y git ca-certificates || { err "Git could not be installed."; return 1; }
    fi
    WORK_DIR="$(mktemp -d /tmp/ampanel-src.XXXXXX)"
    trap 'rm -rf -- "$WORK_DIR"' EXIT
    info "Downloading the latest version from GitHub: ${AMPANEL_GITHUB_REPO} (${AMPANEL_GITHUB_BRANCH})..."
    if ! git clone --depth 1 --single-branch --branch "$AMPANEL_GITHUB_BRANCH" "https://github.com/${AMPANEL_GITHUB_REPO}.git" "$WORK_DIR/source"; then
      err "Downloading from GitHub failed. Check the internet access to github.com and the repository/branch name."; return 1
    fi
    local required
    # The panel imports these folders; a snapshot without them would crash after the install.
    for required in app.py requirements.txt install.sh index.html providers/__init__.py blueprints/__init__.py static/js/panel-app.js static/css/panel.css; do
      [[ -f "$WORK_DIR/source/$required" ]] || { err "The GitHub repository is incomplete (missing $required). Nothing was changed."; return 1; }
    done
    SRC_DIR="$WORK_DIR/source"
  fi
  if [[ -d "$SRC_DIR/.git" ]]; then SOURCE_SHA="$(git -C "$SRC_DIR" rev-parse HEAD 2>/dev/null || true)"; fi
  if [[ "$SOURCE_SHA" =~ ^[0-9a-f]{40}$ ]]; then ok "Source commit: ${SOURCE_SHA:0:7}"; else SOURCE_SHA=""; ok "Source verified: $SRC_DIR"; fi
}

# Records the installed commit so the panel can tell whether GitHub has a newer version.
write_installed_version(){
  [[ -n "$SOURCE_SHA" && -d "$INSTALL_DIR" ]] || return 0
  printf '%s\n' "$SOURCE_SHA" > "$INSTALL_DIR/$VERSION_FILE_NAME"
  chmod 0644 "$INSTALL_DIR/$VERSION_FILE_NAME"
}

# Installs the manager under /usr/local/lib/ampanel and the global `ampanel` command.
# The manager lives OUTSIDE /opt/ampanel, so `ampanel` keeps working after uninstall
# and can reinstall from GitHub. Replacement is atomic, so updating is safe while running.
register_manager(){
  local src="${1:-$SELF}" tmp
  [[ $EUID -eq 0 ]] || return 0
  [[ -f "$src" ]] || { warn "Manager script was not found: $src"; return 1; }
  [[ "$(readlink -f -- "$src")" != "$(readlink -f -- "$MANAGER_FILE" 2>/dev/null || true)" ]] || return 0
  install -d -m 0755 "$MANAGER_DIR"
  tmp="$(mktemp "$MANAGER_DIR/.manager.XXXXXX")"
  cat -- "$src" > "$tmp"; chmod 0755 "$tmp"; mv -f -- "$tmp" "$MANAGER_FILE"
  cat > "$CMD_FILE" <<'AMPANEL_EOF'
#!/usr/bin/env bash
if [[ "$EUID" -ne 0 ]]; then
  if command -v sudo >/dev/null 2>&1; then exec sudo /usr/local/bin/ampanel "$@"; fi
  echo "Please run this command as root: sudo ampanel" >&2
  exit 1
fi
exec /bin/bash /usr/local/lib/ampanel/manager.sh "$@"
AMPANEL_EOF
  chmod 0755 "$CMD_FILE"
  ok "The 'ampanel' command is available from any directory. Run: ampanel"
}

install_system_packages(){
  need_root || return 1
  [[ -r /etc/os-release ]] || { err "Unable to detect the operating system."; return 1; }
  . /etc/os-release
  case "${ID:-}" in ubuntu|debian) ;; *) err "Only Ubuntu and Debian are supported: ${PRETTY_NAME:-unknown}"; return 1;; esac
  command -v apt-get >/dev/null || { err "apt-get was not found."; return 1; }
  info "Installing operating system prerequisites. Please wait..."
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y git python3 python3-venv python3-pip python3-dev build-essential libffi-dev libssl-dev curl ca-certificates nginx certbot python3-certbot-nginx rsync sqlite3
  ok "System packages have been installed."
}

write_env_value(){
  # Safely update a systemd EnvironmentFile key without shell evaluation.
  local key="$1" value="$2" file="$3"
  KEY_TO_SET="$key" VALUE_TO_SET="$value" ENV_FILE_TO_SET="$file" python3 - <<'PY'
import os, pathlib, re
p=pathlib.Path(os.environ['ENV_FILE_TO_SET'])
key=os.environ['KEY_TO_SET']; value=os.environ['VALUE_TO_SET']
def quote(s):
    return '"'+s.replace('\\','\\\\').replace('"','\\"').replace('$','\\$').replace('`','\\`').replace('\n','').replace('\r','')+'"'
lines=p.read_text(encoding='utf-8').splitlines() if p.exists() else []
new=[]; found=False
for line in lines:
    if re.match(r'^\s*'+re.escape(key)+r'\s*=', line):
        if not found: new.append(f'{key}={quote(value)}'); found=True
    else: new.append(line)
if not found: new.append(f'{key}={quote(value)}')
p.write_text('\n'.join(new)+'\n', encoding='utf-8')
os.chmod(p,0o600)
PY
}

install_python_dependencies(){
  need_root || return 1
  [[ -f "$INSTALL_DIR/requirements.txt" ]] || { err "requirements.txt is missing from the installation directory."; return 1; }
  info "Creating the Python virtual environment and installing all packages from requirements.txt..."
  python3 -m venv "$INSTALL_DIR/.venv"
  "$INSTALL_DIR/.venv/bin/python" -m pip install --upgrade pip wheel setuptools
  "$INSTALL_DIR/.venv/bin/pip" install --upgrade -r "$INSTALL_DIR/requirements.txt"
  "$INSTALL_DIR/.venv/bin/python" -m pip check
  ok "Python dependencies installed and verified."
}

panel_port(){
  local value=""
  [[ -f "$INSTALL_DIR/.env" ]] && value="$(grep -E '^PORT=' "$INSTALL_DIR/.env" | tail -1 | cut -d= -f2- | tr -d '"' || true)"
  [[ "$value" =~ ^[0-9]{4,5}$ ]] && echo "$value" || echo 8080
}
panel_uri_path(){
  local value=""
  [[ -f "$INSTALL_DIR/.env" ]] && value="$(grep -E '^PANEL_URI_PATH=' "$INSTALL_DIR/.env" | tail -1 | cut -d= -f2- | tr -d '"' || true)"
  [[ "$value" == /*/ ]] && echo "$value" || echo /
}

# Public HTTPS port is served by Nginx. Gunicorn remains bound to loopback:8080.
choose_public_port(){
  local value="2065"
  while true; do
    read -r -p "  Panel port [2065]: " value || return 1
    value="${value:-2065}"
    if [[ ! "$value" =~ ^[0-9]{4,5}$ ]] || (( value < 1024 || value > 65535 )) || (( value == 443 || value == 8080 )); then
      warn "Choose a port from 1024 to 65535; ports 443 and 8080 are reserved." >&2
      continue
    fi
    if python3 - "$value" <<'PYPORT'
import socket, sys
port=int(sys.argv[1])
s=socket.socket(socket.AF_INET, socket.SOCK_STREAM)
try:
    s.bind(("0.0.0.0", port))
except OSError:
    sys.exit(1)
finally:
    s.close()
s=socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
try:
    s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    s.bind(("::", port))
except OSError:
    sys.exit(1)
finally:
    s.close()
PYPORT
    then
      printf '%s\n' "$value"
      return 0
    fi
    warn "Port $value is already in use. Choose another port." >&2
  done
}

generate_panel_uri_path(){
  python3 -c 'import secrets; print("/" + secrets.token_urlsafe(24) + "/")'
}

configure_public_https_port(){
  local domain="$1" public_port="$2"
  [[ -n "$NGINX_FILE" && -f "$NGINX_FILE" ]] || { err "Nginx vhost file was not found; cannot configure the public HTTPS port."; return 1; }
  local backup="${NGINX_FILE}.before-public-port"
  cp -a "$NGINX_FILE" "$backup" || return 1
  if ! python3 - "$NGINX_FILE" "$domain" "$public_port" <<'PYNGINX'
import pathlib, re, sys
p=pathlib.Path(sys.argv[1]); domain=sys.argv[2]; port=sys.argv[3]
s=p.read_text(encoding="utf-8")
# Locate complete top-level server blocks, including nested location blocks.
blocks=[]; depth=0; start=None; in_quote=None
for i,line in enumerate(s.splitlines(True)):
    stripped=line.split("#",1)[0]
    if depth==0 and re.match(r"^\s*server\s*\{", stripped): start=i
    # Nginx config used here has no braces in quoted strings; count block braces.
    depth += stripped.count("{") - stripped.count("}")
    if start is not None and depth==0:
        blocks.append((start,i)); start=None
lines=s.splitlines(True)
match=None
for a,b in blocks:
    block="".join(lines[a:b+1])
    m=re.search(r"(?m)^\s*server_name\s+([^;]+);", block)
    if not m: continue
    names=m.group(1).split()
    if domain not in names: continue
    if not re.search(r"(?m)^\s*ssl_certificate\s+", block): continue
    if re.search(r"(?m)^\s*listen\s+(?:\[::\]:)?"+re.escape(port)+r"(?:\s|;)", block):
        match=(a,b,None); break
    # Insert the new listeners immediately after server_name.
    block_lines=block.splitlines(True)
    for j,ln in enumerate(block_lines):
        if re.match(r"^\s*server_name\s+", ln):
            indent=re.match(r"^(\s*)",ln).group(1)
            block_lines[j+1:j+1]=[f"{indent}listen {port} ssl;\n", f"{indent}listen [::]:{port} ssl;\n"]
            match=(a,b,block_lines)
            break
    if match: break
if not match:
    raise SystemExit("Could not find the SSL server block for the requested domain in the Nginx vhost.")
a,b,newblock=match
if newblock is not None:
    lines[a:b+1]=newblock
    p.write_text("".join(lines),encoding="utf-8")
print("Public HTTPS port configured in the domain SSL server block.")
PYNGINX
  then
    cp -a "$backup" "$NGINX_FILE"
    return 1
  fi
  if ! nginx -t || ! systemctl reload nginx; then
    warn "Nginx rejected the public port change; restoring its previous configuration."
    cp -a "$backup" "$NGINX_FILE"
    nginx -t && systemctl reload nginx || true
    return 1
  fi
  rm -f "$backup"
}

configure_service(){
  local listen_port; listen_port="$(panel_port)"
  cat > "$SERVICE_FILE" <<EOF_SERVICE
[Unit]
Description=AMPanel Premium - Sanaei Edition
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=$INSTALL_DIR
EnvironmentFile=$INSTALL_DIR/.env
ExecStart=$INSTALL_DIR/.venv/bin/gunicorn --workers 1 --threads 24 --timeout 120 --bind 127.0.0.1:$listen_port --access-logfile - --error-logfile - app:app
Restart=on-failure
RestartSec=4
UMask=0077

[Install]
WantedBy=multi-user.target
EOF_SERVICE
  systemctl daemon-reload
  systemctl enable "$SERVICE" >/dev/null
}

configure_nginx(){
  local domain="$1" listen_port; listen_port="$(panel_port)"
  cat > "$NGINX_FILE" <<EOF_NGINX
server {
    listen 80;
    listen [::]:80;
    server_name $domain;
    client_max_body_size 55m;
    location / {
        proxy_pass http://127.0.0.1:$listen_port;
        proxy_http_version 1.1;
        proxy_set_header Host \$http_host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 120s;
    }
}
EOF_NGINX
  ln -sfn "$NGINX_FILE" /etc/nginx/sites-enabled/ampanel
  # Only disable the stock default symlink, never other user virtual hosts.
  [[ ! -L /etc/nginx/sites-enabled/default ]] || rm -f /etc/nginx/sites-enabled/default
  nginx -t
  systemctl enable --now nginx
  systemctl reload nginx
}

# Access mode for a fresh install: a domain with HTTPS, or the bare server IP over HTTP.
choose_access_mode(){
  local v=""
  printf '%b\n' "  ${C_WHITE}How should people reach the panel?${C_RESET}" >&2
  echo >&2
  printf '%b\n' "    ${C_GREEN}[1]${C_RESET} ${C_WHITE}Domain with HTTPS${C_RESET}  ${C_DIM}(recommended)${C_RESET}" >&2
  printf '%b\n' "        ${C_DIM}Needs a domain whose DNS points to this server. An SSL certificate is issued automatically.${C_RESET}" >&2
  echo >&2
  printf '%b\n' "    ${C_GREEN}[2]${C_RESET} ${C_WHITE}Server IP over HTTP${C_RESET}" >&2
  printf '%b\n' "        ${C_DIM}No domain and no certificate. Panel and subscription links use the server IP (not encrypted).${C_RESET}" >&2
  echo >&2
  while true; do
    read -r -p "  Your choice [1]: " v || return 1
    case "${v:-1}" in
      1) echo domain; return 0 ;;
      2) echo ip; return 0 ;;
      *) warn "Enter 1 or 2." >&2 ;;
    esac
  done
}

detect_public_ipv4(){
  local ip=""
  ip="$(curl -4fsS --max-time 8 https://api.ipify.org 2>/dev/null || true)"
  [[ -n "$ip" ]] || ip="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
  echo "$ip"
}

read_server_ip(){
  local detected ip=""
  detected="$(detect_public_ipv4)"
  while true; do
    read -r -p "Server public IPv4 [${detected:-enter manually}]: " ip || return 1
    ip="${ip:-$detected}"
    if [[ "$ip" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] && python3 -c 'import ipaddress,sys; ipaddress.IPv4Address(sys.argv[1])' "$ip" 2>/dev/null; then
      echo "$ip"; return 0
    fi
    warn "Enter a valid IPv4 address, for example 203.0.113.10." >&2
  done
}

# Plain-HTTP Nginx listener on the chosen public port, used when no domain is configured.
configure_nginx_ip(){
  local listen_port="$1" upstream; upstream="$(panel_port)"
  cat > "$NGINX_FILE" <<EOF_NGINX_IP
server {
    listen $listen_port;
    listen [::]:$listen_port;
    server_name _;
    client_max_body_size 55m;
    location / {
        proxy_pass http://127.0.0.1:$upstream;
        proxy_http_version 1.1;
        proxy_set_header Host \$http_host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 120s;
    }
}
EOF_NGINX_IP
  ln -sfn "$NGINX_FILE" /etc/nginx/sites-enabled/ampanel
  [[ ! -L /etc/nginx/sites-enabled/default ]] || rm -f /etc/nginx/sites-enabled/default
  nginx -t
  systemctl enable --now nginx
  systemctl reload nginx
}

install_panel(){
  need_root || return 1
  if [[ -e "$INSTALL_DIR" ]]; then
    warn "$INSTALL_DIR already exists, so a fresh install was stopped to protect the existing database."
    info "Use Update or another option from the menu instead."
    return 1
  fi
  prepare_source || return 1
  install_system_packages || return 1
  local domain email username password password2 public_port panel_path ssl_ready=0 panel_url sub_url
  local access_mode ip_addr="" go

  echo; line
  printf '%b\n' "  ${C_WHITE}Fresh AMPanel installation${C_RESET}  ${C_DIM}· 4 short steps${C_RESET}"
  line

  step_header "1/4  Access"
  access_mode="$(choose_access_mode)" || return 1
  if [[ "$access_mode" == "domain" ]]; then
    read -r -p "  Domain (e.g. panel.example.com): " domain
    domain="${domain,,}"
    [[ "$domain" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$ ]] || { err "Invalid domain."; return 1; }
  else
    ip_addr="$(read_server_ip)" || return 1
    domain="$ip_addr"
  fi

  step_header "2/4  Port and SSL"
  public_port="$(choose_public_port)" || return 1
  panel_path="$(generate_panel_uri_path)"
  [[ "$panel_path" =~ ^/[A-Za-z0-9_-]+/$ ]] || { err "Could not generate a valid private panel path."; return 1; }
  email=""
  if [[ "$access_mode" == "domain" ]]; then
    read -r -p "  Email for SSL notifications: " email
    [[ "$email" =~ ^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$ ]] || { err "Invalid email address."; return 1; }
  fi

  step_header "3/4  Owner account"
  read -r -p "  Username [owner]: " username; username="${username:-owner}"
  [[ "$username" =~ ^[A-Za-z0-9_.-]{3,40}$ ]] || { err "Username must be 3 to 40 characters: English letters, numbers, dots, underscores or hyphens."; return 1; }
  while true; do
    read -r -s -p "  Password (at least 12 characters): " password; echo
    read -r -s -p "  Confirm password: " password2; echo
    [[ "$password" == "$password2" ]] || { warn "Passwords do not match. Try again."; continue; }
    [[ ${#password} -ge 12 && "$password" != *[$'\n\r\t ']* ]] || { warn "Use at least 12 characters with no spaces."; continue; }
    break
  done

  step_header "Review"
  if [[ "$access_mode" == "domain" ]]; then
    kv "Address" "https://$domain:$public_port"
    kv "SSL" "Let's Encrypt (automatic)"
  else
    kv "Address" "http://$domain:$public_port  ${C_YELLOW}(plain HTTP)${C_RESET}"
    kv "SSL" "Not used"
  fi
  kv "Owner" "$username"
  kv "Install path" "$INSTALL_DIR"
  echo
  read -r -p "  Start the installation with these settings? [Y/n]: " go || return 1
  if [[ -n "$go" && "${go,,}" != "y" && "${go,,}" != "yes" ]]; then
    warn "Installation cancelled. No AMPanel files were written."
    return 1
  fi

  step_header "4/4  Installing"
  info "Copying files and preparing the environment..."
  install -d -m 0750 "$INSTALL_DIR"
  rsync -a --exclude='.venv' --exclude='.pytest_cache' --exclude='__pycache__' --exclude='*.pyc' --exclude='panel.db*' --exclude='.env' "$SRC_DIR/" "$INSTALL_DIR/"
  chmod 0750 "$INSTALL_DIR"
  register_manager "$SRC_DIR/install.sh" || true
  write_installed_version
  info "Installing Python dependencies (this can take a minute)..."
  install_python_dependencies || return 1
  local secret; secret="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
  install -m 0600 /dev/null "$INSTALL_DIR/.env"
  write_env_value OWNER_USER "$username" "$INSTALL_DIR/.env"
  write_env_value OWNER_PASS "$password" "$INSTALL_DIR/.env"
  write_env_value SECRET_KEY "$secret" "$INSTALL_DIR/.env"
  write_env_value DB_PATH "$INSTALL_DIR/panel.db" "$INSTALL_DIR/.env"
  write_env_value PORT 8080 "$INSTALL_DIR/.env"
  write_env_value PANEL_PUBLIC_PORT "$public_port" "$INSTALL_DIR/.env"
  write_env_value PANEL_URI_PATH "$panel_path" "$INSTALL_DIR/.env"
  if [[ "$access_mode" == "domain" ]]; then
    write_env_value PUBLIC_URL "https://$domain:$public_port" "$INSTALL_DIR/.env"
  else
    write_env_value PUBLIC_URL "http://$domain:$public_port" "$INSTALL_DIR/.env"
  fi
  # Secure cookies are only sent over HTTPS; the IP-over-HTTP mode must keep them non-Secure.
  write_env_value COOKIE_SECURE "$([[ "$access_mode" == "domain" ]] && echo 1 || echo 0)" "$INSTALL_DIR/.env"
  write_env_value TRUST_PROXY 1 "$INSTALL_DIR/.env"
  write_env_value BULK_TRAFFIC_WEBHOOK 0 "$INSTALL_DIR/.env"
  write_env_value LE_EMAIL "$email" "$INSTALL_DIR/.env"
  unset password password2 secret
  info "Starting the service and web server..."
  configure_service
  if [[ "$access_mode" == "domain" ]]; then
    configure_nginx "$domain"
  else
    configure_nginx_ip "$public_port"
  fi
  systemctl restart "$SERVICE"
  if [[ "$access_mode" == "domain" ]]; then
    info "Checking DNS and requesting the SSL certificate..."
    local public_ip domain_ip
    public_ip="$(curl -4fsS --max-time 8 https://api.ipify.org 2>/dev/null || true)"
    domain_ip="$(getent ahostsv4 "$domain" | awk 'NR==1{print $1}' || true)"
    if [[ -z "$domain_ip" ]]; then
      warn "The domain does not have working DNS yet. The panel is reachable over HTTP for now. Configure DNS, then use option 10 to request SSL."
    else
      [[ -z "$public_ip" || "$domain_ip" == "$public_ip" ]] || warn "The domain IP does not match the server public IP. SSL issuance may fail."
      if certbot --nginx --non-interactive --agree-tos --redirect --email "$email" -d "$domain"; then
        systemctl enable --now certbot.timer >/dev/null 2>&1 || true
        ok "SSL certificate issued."
        if configure_public_https_port "$domain" "$public_port"; then
          ssl_ready=1
          ok "HTTPS listener enabled on port $public_port."
        else
          warn "The certificate is ready, but the extra HTTPS listener could not be enabled. Review Nginx and retry."
        fi
      else
        warn "SSL issuance failed. The panel is installed, but the HTTPS address is not ready. Fix DNS and ports 80/443, then use option 10 and add the HTTPS listener."
      fi
    fi
  else
    ssl_ready=0
    info "IP mode: no domain or SSL certificate is needed."
  fi
  systemctl restart "$SERVICE"
  sleep 2
  if systemctl is-active --quiet "$SERVICE" && curl -fsS --max-time 8 http://127.0.0.1:$(panel_port)$(panel_uri_path) >/dev/null; then
    ok "Health check passed."
  else
    err "AMPanel did not start. Recent service logs:"
    journalctl -u "$SERVICE" -n 60 --no-pager || true
    return 1
  fi

  # Subscription links use the same base address as the panel. With no domain
  # (IP mode) that is the server IP and port, so no domain appears anywhere.
  if [[ "$access_mode" == "domain" ]]; then
    panel_url="https://$domain:$public_port$panel_path"
    sub_url="https://$domain:$public_port/s/"
  else
    panel_url="http://$domain:$public_port$panel_path"
    sub_url="http://$domain:$public_port/s/"
  fi
  echo; line
  printf '%b\n' "  ${C_GREEN}✔ AMPanel is installed and running${C_RESET}"
  line; echo
  if [[ "$access_mode" == "ip" || ( "$access_mode" == "domain" && ssl_ready -eq 1 ) ]]; then
    kv "Panel" "${C_GREEN}$panel_url${C_RESET}"
  else
    kv "Panel" "$panel_url  ${C_YELLOW}(HTTPS not confirmed yet)${C_RESET}"
  fi
  kv "Subscription" "${sub_url}<user-token>"
  kv "Username" "$username"
  kv "Password" "the one you entered"
  kv "Install path" "$INSTALL_DIR"
  echo
  if [[ "$access_mode" == "ip" ]]; then
    warn "Plain HTTP: the panel and subscription links are not encrypted. Allow TCP port $public_port in your firewall."
    info "Subscription links use the server IP and port, so no domain is needed. To switch to HTTPS later, point a domain to this server and use option 10."
  elif (( ssl_ready )); then
    info "Subscription links use your panel domain over HTTPS."
  else
    warn "Do not share the panel address until the HTTPS listener is confirmed. Fix DNS and ports 80/443, then use option 10."
  fi
  info "Keep the panel address private: it contains a secret path. Allow inbound TCP port $public_port in your cloud firewall, preferably limited to your IP."
  line
}

change_credentials(){
  need_root || return 1
  [[ -f "$INSTALL_DIR/.env" ]] || { err "AMPanel installation or .env file was not found."; return 1; }
  local username password password2
  read -r -p "New username: " username
  [[ "$username" =~ ^[A-Za-z0-9_.-]{3,40}$ ]] || { err "Invalid username."; return 1; }
  while true; do
    read -r -s -p "New password (at least 12 characters): " password; echo
    read -r -s -p "Confirm new password: " password2; echo
    [[ "$password" == "$password2" ]] || { warn "Passwords do not match."; continue; }
    [[ ${#password} -ge 12 && "$password" != *[$'\n\r\t ']* ]] || { warn "Password must be at least 12 characters and contain no spaces."; continue; }
    break
  done
  write_env_value OWNER_USER "$username" "$INSTALL_DIR/.env"
  write_env_value OWNER_PASS "$password" "$INSTALL_DIR/.env"
  unset password password2
  systemctl restart "$SERVICE"
  ok "Owner credentials updated. Existing sessions may need to sign in again."
}

backup_panel(){
  need_root || return 1
  [[ -d "$INSTALL_DIR" ]] || { err "AMPanel installation was not found."; return 1; }
  install -d -m 0700 "$BACKUP_DIR"; chmod 0700 "$BACKUP_DIR"
  local stamp archive; stamp="$(date +%Y%m%d-%H%M%S)"; archive="$BACKUP_DIR/ampanel-$stamp.tar.gz"
  systemctl stop "$SERVICE" 2>/dev/null || true
  local relative_install_dir="${INSTALL_DIR#/}"
  if tar -czf "$archive" -C / "$relative_install_dir"; then
    chmod 0600 "$archive"
    systemctl start "$SERVICE" 2>/dev/null || true
  else
    rm -f "$archive"
    systemctl start "$SERVICE" 2>/dev/null || true
    err "Backup creation failed. The service has been restarted."
    return 1
  fi
  ok "Secure backup created: $archive"
  warn "This backup contains .env and the SECRET_KEY. Keep this file private and secure."
}

update_panel(){
  need_root || return 1
  [[ -d "$INSTALL_DIR" && -f "$INSTALL_DIR/.env" ]] || { err "Install AMPanel first."; return 1; }
  prepare_source || return 1
  if confirm "Create a backup of the database and configuration before updating?"; then backup_panel || return 1; fi
  systemctl stop "$SERVICE" || true
  rsync -a --exclude='.venv' --exclude='.env' --exclude='panel.db*' --exclude='uploads/' --exclude='backups/' --exclude='.pytest_cache' --exclude='__pycache__' --exclude='*.pyc' "$SRC_DIR/" "$INSTALL_DIR/"
  chmod 0750 "$INSTALL_DIR"
  register_manager "$SRC_DIR/install.sh" || true
  install_python_dependencies || { systemctl start "$SERVICE" || true; return 1; }
  systemctl restart "$SERVICE"
  sleep 2
  if systemctl is-active --quiet "$SERVICE" && curl -fsS --max-time 8 http://127.0.0.1:$(panel_port)$(panel_uri_path) >/dev/null; then write_installed_version; ok "Update completed successfully. Database and configuration were preserved."; else err "Service health check failed after the update."; journalctl -u "$SERVICE" -n 60 --no-pager || true; return 1; fi
}

repair_dependencies(){
  need_root || return 1
  [[ -d "$INSTALL_DIR" ]] || { err "AMPanel is not installed."; return 1; }
  install_system_packages || return 1
  install_python_dependencies || return 1
  if [[ -f "$SERVICE_FILE" ]]; then systemctl daemon-reload; systemctl restart "$SERVICE"; fi
  ok "Dependency repair completed."
}

show_status(){
  need_root || return 1
  echo; for unit in "$SERVICE" nginx certbot.timer; do
    if systemctl is-active --quiet "$unit" 2>/dev/null; then printf "  %-15s %bActive%b\n" "$unit" "$C_GREEN" "$C_RESET"; else printf "  %-15s %bInactive / Not installed%b\n" "$unit" "$C_YELLOW" "$C_RESET"; fi
  done
  echo; if [[ -f "$INSTALL_DIR/.env" ]]; then
    local domain user; domain="$(grep '^PUBLIC_URL=' "$INSTALL_DIR/.env" | tail -1 | cut -d= -f2- | tr -d '"' | sed 's#https\?://##;s#/$##')"; user="$(grep '^OWNER_USER=' "$INSTALL_DIR/.env" | tail -1 | cut -d= -f2- | tr -d '"')"
    echo "  Address: ${domain:-Not configured}"; echo "  Owner: ${user:-Unknown}"; echo "  Path: $INSTALL_DIR"
    if curl -fsS --max-time 5 http://127.0.0.1:$(panel_port)$(panel_uri_path) >/dev/null; then ok "Local HTTP health check passed."; else warn "The application is not responding on port 8080."; fi
  else warn "Installation configuration file not found."; fi
  echo; systemctl --no-pager --full status "$SERVICE" 2>/dev/null | sed -n '1,12p' || true
}

uninstall_panel(){
  need_root || return 1
  if (( LEGACY_XPANEL )); then
    err "Automatic uninstall is disabled for this legacy AMPanel installation to protect its Nginx vhost and data."
    return 1
  fi
  [[ -e "$INSTALL_DIR" || -e "$SERVICE_FILE" || -e "$NGINX_FILE" ]] || { warn "No active installation was found."; return 0; }
  warn "This operation will remove the AMPanel service and application files."
  if confirm "Create a full secure backup before uninstalling?"; then backup_panel || return 1; fi
  confirm "Are you sure you want to uninstall AMPanel?" || { info "Operation cancelled."; return 0; }
  local saved_domain=""
  if [[ -f "$INSTALL_DIR/.env" ]]; then saved_domain="$(grep '^PUBLIC_URL=' "$INSTALL_DIR/.env" | tail -1 | cut -d= -f2- | tr -d '"' | sed 's#https\?://##;s#/$##')"; fi
  systemctl disable --now "$SERVICE" 2>/dev/null || true
  rm -f "$SERVICE_FILE" /etc/nginx/sites-enabled/ampanel "$NGINX_FILE"
  systemctl daemon-reload
  if [[ -f /etc/nginx/nginx.conf ]]; then nginx -t && systemctl reload nginx || warn "Please check Nginx manually."; fi
  rm -rf -- "$INSTALL_DIR"
  ok "AMPanel files and service have been removed."
  if confirm "Also remove the SSL certificate for the AMPanel domain from Certbot?"; then
    if [[ -n "$saved_domain" ]]; then certbot delete --cert-name "$saved_domain" || warn "Automatic certificate deletion failed."; else info "Saved domain was not found. Existing certificates were left untouched."; fi
  fi
  warn "Nginx and Certbot for other websites were not removed. Backups remain in $BACKUP_DIR."
  info "The 'ampanel' command was kept so you can reinstall from GitHub. To remove it: rm -f $CMD_FILE; rm -rf $MANAGER_DIR"
}

view_logs(){ need_root || return 1; if command -v journalctl >/dev/null; then journalctl -u "$SERVICE" -f; else err "journalctl is not available."; fi; }


restart_service(){
  need_root || return 1
  systemctl restart "$SERVICE" || { err "Restart failed."; return 1; }
  ok "Service restarted."
}

request_ssl(){
  need_root || return 1
  [[ -f "$INSTALL_DIR/.env" ]] || { err "Install AMPanel first."; return 1; }
  local domain email
  domain="$(grep '^PUBLIC_URL=' "$INSTALL_DIR/.env" | tail -1 | cut -d= -f2- | tr -d '"' | sed 's#https\?://##;s#/$##')"
  [[ "$domain" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$ ]] || { if [[ "$domain" =~ ^[0-9.]+$ ]]; then err "This panel uses the server IP over HTTP. SSL needs a domain pointed to this server."; else err "A valid domain was not found in .env."; fi; return 1; }
  email="$(grep '^LE_EMAIL=' "$INSTALL_DIR/.env" | tail -1 | cut -d= -f2- | tr -d '"')"
  if [[ -z "$email" ]]; then read -r -p "Email address for SSL renewal notifications: " email; fi
  [[ "$email" =~ ^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$ ]] || { err "Invalid email address."; return 1; }
  install_system_packages || return 1
  certbot --nginx --non-interactive --agree-tos --redirect --email "$email" -d "$domain" || { err "SSL issuance/renewal failed. Check DNS and ports 80 and 443."; return 1; }
  write_env_value LE_EMAIL "$email" "$INSTALL_DIR/.env"
  systemctl enable --now certbot.timer >/dev/null 2>&1 || true
  systemctl reload nginx
  ok "SSL certificate for $domain was issued or renewed successfully."
}

main(){
  if [[ -t 1 ]]; then mkdir -p "$(dirname "$LOG_FILE")"; exec > >(tee -a "$LOG_FILE") 2>&1; fi
  local choice interrupted=0
  # First run from the extracted folder: make `ampanel` available immediately.
  if [[ $EUID -eq 0 && "$SELF" != "$(readlink -f -- "$MANAGER_FILE" 2>/dev/null || true)" ]]; then register_manager "$SELF" >/dev/null 2>&1 || true; fi
  # Ctrl+C in any operation (including live logs or an interactive prompt) returns
  # to this manager instead of terminating the `ampanel` command.
  trap 'interrupted=1; printf "\n\nInterrupted — returning to the AMPanel main menu...\n"' INT
  # Non-interactive hand-off from the refreshed manager: run the install directly.
  if [[ "${1:-}" == "--install" ]]; then run_menu_action install_panel; exit $?; fi
  while true; do
    if (( interrupted )); then interrupted=0; fi
    show_header
    if ! builtin read -r -p "$(printf "  ${C_ORG}➤ Your choice:${C_RESET} ")" choice; then
      if (( interrupted )); then interrupted=0; continue; else exit 0; fi
    fi
    case "${choice,,}" in
      ampanel) continue;;
      1) run_menu_action install_panel;;
      2) run_menu_action update_panel;;
      3) run_menu_action change_credentials;;
      4) run_menu_action uninstall_panel;;
      5) run_menu_action show_status;;
      6) run_menu_action restart_service;;
      7) run_menu_action view_logs;;
      8) run_menu_action repair_dependencies;;
      9) run_menu_action backup_panel;;
      10) run_menu_action request_ssl;;
      0) echo "Exit AMPanel manager."; exit 0;;
      *) warn "Invalid option."; sleep 1;;
    esac
  done
}

main "$@"
