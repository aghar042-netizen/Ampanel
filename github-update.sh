#!/usr/bin/env bash
# Update an installed AMPanel from the latest commit of the public GitHub repository.
#
#   sudo bash /opt/ampanel/github-update.sh          (or /opt/xpanel/github-update.sh on legacy installs)
#
# The same update is available from the `ampanel` menu (option 2) and from the Monitoring page.
set -Eeuo pipefail

REPO="${AMPANEL_GITHUB_REPO:-aghar042-netizen/Ampanel}"
BRANCH="${AMPANEL_GITHUB_BRANCH:-main}"

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
info() { printf '==> %s\n' "$*"; }

if [[ "$EUID" -ne 0 ]]; then
  [[ -f "$0" ]] || fail "Run it as: sudo bash github-update.sh"
  exec sudo -E bash "$0" "$@"
fi
[[ "$REPO" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || fail "Invalid repository name: $REPO"
[[ "$BRANCH" =~ ^[A-Za-z0-9._/-]+$ && "$BRANCH" != -* && "$BRANCH" != *..* ]] || fail "Invalid branch name: $BRANCH"

if ! command -v git >/dev/null 2>&1; then
  command -v apt-get >/dev/null 2>&1 || fail "Git is missing. Install it and run this script again."
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y --no-install-recommends git ca-certificates
fi

TMP_DIR="$(mktemp -d /tmp/ampanel-github-update.XXXXXX)"
cleanup() { rm -rf -- "$TMP_DIR"; }
trap cleanup EXIT INT TERM

info "Downloading the latest version from GitHub: $REPO ($BRANCH)..."
git clone --depth 1 --single-branch --branch "$BRANCH" "https://github.com/$REPO.git" "$TMP_DIR/source" \
  || fail "Downloading from GitHub failed. Check internet access to github.com."
for required in app.py requirements.txt install.sh index.html providers/__init__.py blueprints/__init__.py static/js/panel-app.js static/css/panel.css; do
  [[ -f "$TMP_DIR/source/$required" ]] || fail "The GitHub repository is incomplete (missing $required). Nothing was changed."
done

INPUT=/dev/stdin
if [[ -r /dev/tty ]]; then INPUT=/dev/tty; fi

info "Updating AMPanel (database and .env are preserved)..."
AMPANEL_SOURCE_DIR="$TMP_DIR/source" AMPANEL_GITHUB_REPO="$REPO" AMPANEL_GITHUB_BRANCH="$BRANCH" \
  bash "$TMP_DIR/source/install.sh" --update < "$INPUT"
