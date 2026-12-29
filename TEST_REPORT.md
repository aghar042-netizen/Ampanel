# Maintenance validation report — AMPanel upgrade

## Current change set
- Removed the Reports navigation/page and retained `GET /api/reports` only because the Dashboard traffic chart still consumes measured usage-ledger data.
- Removed inbound multiplier UI, API routes, and weighted usage calculations. New client quotas and measured usage use a fixed 1:1 rate. Migration 6 drops `inbound_multipliers` after the migration runner's automatic pre-migration backup; historical usage-ledger fields are not recalculated. Legacy `coef` columns are retained dormant for compatibility.
- Reorganized the sidebar into Dashboard, Management, Sales, Tools, and Settings; moved Domain/SSL, Backup, Bots/API, and Logs into internal Settings tabs. License is shown as unavailable because this source has no license-validation provider.
- Added owner-only `GET /api/server-overview` for real host OS, CPU, RAM, swap, mounted filesystems, network counters, uptime, and process metadata. Process arguments and environment variables are not exposed.
- Standardized first-party branding to AMPanel.

## Verification for this change set
- `python -m py_compile app.py migrations.py netguard.py panelsync.py usage_billing.py` — passed.
- Inline frontend JavaScript `node --check` — passed.
- `bash -n install.sh` — passed.
- Targeted tests `tests.test_migrations`, `tests.test_usage_billing_policy`, and `tests.test_netguard` — 16 passed.
- Full suite attempted: 4 Flask-dependent test modules could not import because Flask is not installed in this execution environment; the remaining 16 tests passed. No package installation/network access was available.
- No live Flask server, browser session, production database, or 3x-ui panel was available, so endpoint integration, migration on a real production DB, responsive rendering, and panel operations remain unverified.

## Known limitations
- Server Overview is live polling, not persisted historical metrics; alert thresholds/history, service health, temperature, API latency/error rate, and scheduled monitoring retention are not implemented.
- SSL/domain tab performs existing DNS/certificate checks; it does not issue or renew certificates.
- License tab accurately reports that no license provider exists.
- The two design-reference screenshots were not included in the uploaded archive, so exact pixel matching could not be validated.

---

# Maintenance validation report

## Changes validated in this build
- Python syntax compilation: `app.py`, `migrations.py`, and `panelsync.py` passed.
- Frontend JSX parse/transpile validation: passed (TypeScript JSX parser used as a syntax validator).
- Targeted independent tests: `tests.test_migrations` and `tests.test_netguard` — 13 tests passed.
- Full Flask/API test suite: **not executed in this environment** because Flask and the project's Python dependencies are not installed and package installation was unavailable (network/DNS disabled). Run `pip install -r requirements.txt` and `python -m unittest discover -s tests` on the deployment/test host.
- Real 3x-ui integration: not executed; no live panel credentials or target server were supplied.
- Database migration: no new schema migration was necessary; the reports feature reads the already-existing `admin_usage_ledger` table. Existing user, service, and sales records are not dropped or reset.
- Backup/restore: source inspection confirms `shutil` is imported at module scope. An end-to-end restore against a copy of the production database remains a deployment-side verification item.

## Reporting semantics
Daily/monthly and selected-range traffic totals are sums of `delta_bytes` recorded by the usage sampler in `admin_usage_ledger`. The initial observation is a baseline, so the system intentionally does not fabricate traffic history from before sampling began. Per-administrator totals are grouped by the `admin_id` stored with each ledger event. Details are limited to the latest 500 events in the selected date range.

# v16 test report (client list + loading)

Environment: Python 3.12, Flask 3.1, Chromium (Playwright), esbuild. **No real 3x-ui panel was available**: all panel behaviour below was tested against a fake 3x-ui that speaks real HTTP (form login + cookie, 404 for unauthenticated API calls, JSON envelopes). The real response shapes of *your* 3x-ui version could not be inspected here - see "Not verified".

## Automated: `python -m unittest discover -s tests` -> 83 tests, OK (52 existing + 31 new in `tests/test_panel_sync.py`)
| # | Scenario | Result |
|---|---|---|
| 1 | Owner, no panel | empty list, empty panel list - pass |
| 2 | Owner, one panel | users, usage (up+down), expiry, enable, quota and online flag match the source exactly - pass |
| 3 | Several panels | all users from all panels - pass |
| 4/5 | Main panel down | panel flagged `error`+`stale`, old users kept and flagged, other panel `connected` - pass |
| 6 | Secondary panel down | same - pass |
| 7 | Slow panel (1.5 s per call) | HTTP response < 0.5 s, fast panel visible first, slow one arrives later - pass |
| 7b | Timeout | classified `timeout`, error text visible (timeout *simulated* by raising the same error `xui()` raises) - pass |
| 8 | Invalid JSON / HTTP 500 / `success:false` | status `error`, correct `error_type`, never an empty "success" - pass |
| 9 | Old 3x-ui API (`POST /panel/inbound/list`) | works; working path remembered, no repeated 404 probes - pass |
| 10 | New API (`/panel/api/clients/list`, 3 payload shapes, users only in the new API) | pass |
| 11 | 3000 users | sync < 5 s, list response < 1.5 s - pass |
| 12 | 30 quick page refreshes | 0 extra calls to the panel, 1 login - pass; 10 concurrent triggers -> exactly 1 refresh |
| 13 | Panel-side session expiry | silent re-login, `connected` - pass; AMPanel session expiry / deactivated admin -> 401 (never an empty list) - pass |
| 14 | Same user in 2 inbounds | one row, both inbounds, usage not doubled - pass |
| - | Endpoint failure | clients/list HTTP 500 -> `degraded`, inbound users still shown - pass |
| - | Write during fetch | snapshot stays `dirty` - pass |
| - | Security | sync-status owner only (admin 403), admin never sees external users, logs contain no password/cookie - pass |
| - | Bot compatibility | `GET /api/clients` without `meta` is still an array - pass |

## Browser (Chromium, real compiled `index.html` against the live Flask app + 3 fake panels: fast, 2.5 s slow, dead)
- Dashboard shell visible after 0.2-0.4 s (before: waited for every call).
- Fast panel users visible ~1.4 s after opening Clients while the slow panel showed "syncing"; slow panel users appeared by polling, no page reload.
- Dead panel: "Down" chip, real error ("Connection refused"), Retry button; table still shows the other panels' users.
- Sidebar bottom (traffic, language, theme, logout) visible at 900 px height and reachable by scrolling at 768/650 px; collapsed layout checked.
- Console: only expected errors (CDN fonts unreachable offline, 401 before login, 502 from the fake panel that has no server-status endpoint).

## Not verified (honest limits)
- **Your real panels.** If users are still missing after this update, open `GET /api/panels/sync-status` (owner) or the status strip above the client table: it shows which endpoint answered, HTTP status, duration and error type for every panel. Send me that JSON (it contains no secrets) or a sample of the raw `/panel/api/inbounds/list` and `/panel/api/clients/list` responses and I can match the parser to your exact version.
- 3x-ui versions other than the shapes emulated above; HTTPS panels with bad certificates; Reality/other protocols (only the list endpoints are involved).
- Several gunicorn workers (each worker keeps its own snapshots; deployment uses `-w 1 --threads 8`).
- Mobile layouts and browsers other than Chromium.

# Test report — v3 fixes

## Executed (automated, against a mock 3x-ui that mimics real behaviour)
The mock emulates the 3x-ui v3 client API: flat body binding, full-replacement update, missing fields → zero values, UUID regeneration when `id` is empty, and a `list` endpoint that omits `id`/`flow`. A legacy (`/panel/api/inbounds/*` only) mode is also tested.

- Old code (v2 zip): edit/toggle → quota 0 (unlimited), enable=false, expiry 0, UUID changed — **bug reproduced (12 failures)**.
- New code, modern mode: **all checks pass** — volume/coef edits reach 3x-ui as `volume/coef` bytes, toggle off/on keeps quota & expiry, UUID unchanged, volume 0 = explicit unlimited, days sets expiry, panel list matches.
- New code, legacy mode: **all checks pass** (same checks).
- Monitoring: `?panel=<id>` returns the 3x-ui server's real CPU/RAM/disk/uptime; local mode returns smoothed psutil values.
- Browser test (Chromium, local React bundle): login-page language/theme buttons visible and working, top-bar language button with icon, large sidebar toggle, monitoring source selector, editing a client from the UI changes the remote client, enable switch off/on works.
- `python -m py_compile app.py`, JSX transpile + `node --check`: pass.

## Not verified
- A real 3x-ui instance (only the mock above). Test on a staging panel/one test client first.
- Telegram delivery, mobile layouts, other browsers.

# v4 test report
Run against a strict mock of 3x-ui v3 (string `id` binding, full-replacement update, numeric record id from `get`), written from the real 3x-ui source (`internal/web/controller/client.go`, `database/model/model.go`):
- Original v3 code: toggle/edit fail with the exact user error (reproduced).
- v4: 22/22 checks pass — add with all extras, custom UUID/SubID, toggle off/on keeps quota/expiry/UUID/extras, edit, Start-After-First-Use (negative expiry), bad UUID rejected, monitoring (panel-only, admin allowed), admin ownership (cannot edit others' clients), admin add/toggle/delete, owner delete.
- Frontend JSX compiles (esbuild).
## Not verified
- Real 3x-ui instance and real browser rendering (CDN unreachable in the build sandbox). Test with one client first.
- "Links" tab is informational only; external links per client are not implemented.

## v13 bulk traffic feature checks
- `python -m py_compile app.py`: passed.
- React/JSX source parse via TypeScript transpiler: passed with zero diagnostics.
- Bulk traffic SQLite table/index insert smoke test: passed.
- Full pytest suite could not be collected in this build environment because Flask/Werkzeug dependencies are not installed (`ModuleNotFoundError: werkzeug`). Install `requirements.txt` in the deployment virtual environment and run the full test suite before production use.
- Telegram delivery, Telegram callback webhook, live database migration on an existing production database, and live 3x-ui quota behavior have not been integration-tested here.


## v16.1 admin-group feature checks
- `py_compile app.py migrations.py panelsync.py`: PASS.
- `python -m unittest discover -s tests -p test_migrations.py -v`: 6 tests PASS, including migration 3, preservation/backfill of existing admin-owned clients, per-panel mapping creation, idempotence and backup.
- Full test discovery in this execution environment: BLOCKED for Flask-dependent suites because Flask is not installed (`ModuleNotFoundError: flask`). Existing `test_panel_sync.py`, `test_api_foundation.py`, and `test_bulk_traffic.py` therefore could not be executed here.
- Live Sanaei/3x-ui compatibility and remote group visibility were NOT verified because no real panel credentials/server were provided. The implementation uses the native client `group` field; there is no independent remote group-create call in the available code/API integration.
- Existing clients are not modified remotely at startup. Owner must call `POST /api/admin-groups/sync` once after deployment to apply the admin group value to existing admin-owned clients. Newly created clients receive the group automatically.

## v16.2 — usage credit, ownership APIs, and portable backup

- `python -m py_compile app.py tests/test_usage_accounting.py`: PASS.
- `python -m unittest discover -s tests -p test_migrations.py -v`: 6/6 PASS.
- `python -m unittest discover -s tests -p test_netguard.py -v`: 7/7 PASS.
- Added `tests/test_usage_accounting.py` for baseline/no-allocation-debit, delta billing, reset handling, stale snapshot rejection, and no-negative-credit behavior. **Not executed here** because importing the application requires Flask and the environment has no installed Flask package; package installation was unavailable due to blocked network/DNS.
- Full suite: BLOCKED at collection (`ModuleNotFoundError: flask`).
- No live 3x-ui, Telegram bot, production SQLite database, or second server was supplied. Therefore actual usage polling, Telegram order delivery, complete archive/restore across hosts, and service continuity are **NOT live-verified**.
- Ownership transfer is exposed through owner-only backend APIs and records history. There is no dedicated visual assignment screen in this build; the endpoints are documented in `DEPLOY.md`.
- Backup v4 includes all application SQLite tables and order receipts. It does not embed the host `.env`; migration requires preserving the original `SECRET_KEY` and deployment environment values securely as documented in `DEPLOY.md`.

## Inbound multiplier UI and `ampanel` navigation update
- `app.py`, `migrations.py`, and `panelsync.py`: Python bytecode compilation passed.
- `index.html`: embedded application JavaScript passed `node --check` syntax validation.
- `install.sh`: Bash syntax validation (`bash -n`) passed. The manager now isolates menu actions and handles Ctrl+C by returning to the main menu, including while viewing live logs.
- Targeted migration and network-guard tests: 13 tests passed (`python -m unittest tests.test_migrations tests.test_netguard`).
- Full Flask/API and live 3x-ui integration tests were not run in this environment because Flask and the remaining application dependencies are not installed and no live panel credentials are available.


# 2026-11-20 follow-up validation

- Added migration 7 for persistent host telemetry and upload/download byte fields in the traffic ledger.
- The host sampler persists actual `psutil` measurements every 10 seconds and prunes host history older than 90 days. `GET /api/server-overview/history` reads those persisted samples.
- New traffic usage events store measured upload and download deltas separately; grouped per-client and per-admin report data is queried from the SQLite ledger. Daily, weekly, monthly, yearly, and custom date windows are available in the UI. Old events are retained and show directional split as unavailable.
- Theme selection exposes exactly Premium White and Premium Black / Purple with primary-color dots; Clients precedes Admins.
- `python -m py_compile app.py migrations.py` passed. Inline JavaScript `node --check` passed. `python -m unittest tests.test_migrations tests.test_usage_billing_policy tests.test_netguard -q` passed (16 tests).
- Flask-dependent tests and live browser / real 3x-ui integration were not run: Flask is not installed in this execution environment and no live panel credentials were supplied.

## Follow-up refinement verification (2026-11-20)
- `python -m py_compile app.py migrations.py usage_billing.py` — passed.
- Extracted inline frontend JavaScript and `node --check` — passed.
- Targeted tests `tests.test_migrations`, `tests.test_usage_billing_policy`, `tests.test_netguard` — 16 passed.
- Static acceptance checks confirmed the former panel filter is removed from Traffic History, the owner admin filter is sent as `admin_id`, and the two theme cards plus Mode/Style/Base Color/Accent Color/Border Radius controls remain present.
- Backend `/api/reports` now applies an owner-selected `admin_id`; non-owner administrators are forcibly scoped to their own `admin_id` on the server regardless of query parameters.
- Full Flask route/client integration and browser visual testing remain unverified in this environment because Flask and a live 3x-ui installation are unavailable. No claim of live production verification is made.
