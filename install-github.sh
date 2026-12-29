#!/usr/bin/env bash
# AMPanel one-line installer from the public GitHub repository.
#
#   curl -fsSL https://raw.githubusercontent.com/aghar042-netizen/Ampanel/main/install-github.sh | sudo bash
#
# It downloads the latest commit of the branch into a temporary folder and then starts the
# interactive install.sh from that download. Nothing is taken from ZIP files on the server.
set -Eeuo pipefail

REPO="${AMPANEL_GITHUB_REPO:-aghar042-netizen/Ampanel}"
BRANCH="${AMPANEL_GITHUB_BRANCH:-main}"

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
info() { printf '==> %s\n' "$*"; }

[[ "$REPO" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || fail "Invalid repository name: $REPO"
[[ "$BRANCH" =~ ^[A-Za-z0-9._/-]+$ && "$BRANCH" != -* && "$BRANCH" != *..* ]] || fail "Invalid branch name: $BRANCH"

if [[ "$EUID" -ne 0 ]]; then
  # Re-run as root. When this script is piped (curl | bash), $0 is not a file, so ask for sudo explicitly.
  [[ -f "$0" ]] || fail "Run it as: curl -fsSL <URL> | sudo bash"
  command -v sudo >/dev/null 2>&1 || fail "Run as root or install sudo, then run this script again."
  exec sudo -E bash "$0" "$@"
fi

export DEBIAN_FRONTEND=noninteractive
if ! command -v git >/dev/null 2>&1; then
  command -v apt-get >/dev/null 2>&1 || fail "Git is missing and this installer supports Ubuntu/Debian (apt) only."
  info "Installing git..."
  apt-get update
  apt-get install -y --no-install-recommends git ca-certificates
fi

TMP_DIR="$(mktemp -d /tmp/ampanel-github-install.XXXXXX)"
cleanup() { rm -rf -- "$TMP_DIR"; }
trap cleanup EXIT INT TERM
SOURCE_DIR="$TMP_DIR/source"

info "Downloading the latest version from GitHub: $REPO ($BRANCH)..."
git clone --depth 1 --single-branch --branch "$BRANCH" "https://github.com/$REPO.git" "$SOURCE_DIR" \
  || fail "Downloading from GitHub failed. Check internet access to github.com."

for required in app.py requirements.txt install.sh index.html providers/__init__.py blueprints/__init__.py static/js/panel-app.js static/css/panel.css; do
  [[ -f "$SOURCE_DIR/$required" ]] || fail "The GitHub repository is incomplete (missing $required). Nothing was changed."
done

# The installer is interactive. Read answers from the terminal, not from the curl pipe.
INPUT=/dev/stdin
if [[ -r /dev/tty ]]; then INPUT=/dev/tty; fi

info "Starting the AMPanel installer..."
AMPANEL_SOURCE_DIR="$SOURCE_DIR" AMPANEL_GITHUB_REPO="$REPO" AMPANEL_GITHUB_BRANCH="$BRANCH" \
  bash "$SOURCE_DIR/install.sh" --install < "$INPUT"
