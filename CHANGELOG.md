## 2026-12-30 — Automatic cleanup of ended clients: fixes

- PasarGuard users are now deleted through the PasarGuard API (deletion always failed before).
- A user registered on several panels is deleted from all of them, and only when ended everywhere it is listed; if a bound panel cannot be checked, the user is kept.
- Expiry/quota `0` on the panel means unlimited; stale local values no longer cause deletion.
- Users whose deletion fails no longer use up the per-run limit and block the others.
- A panel whose sync is still running is skipped instead of aborting the whole run.

## 2026-12-14 — Users page and connected panels

- PasarGuard online status now works (from each user's `online_at`, 120 s window); PasarGuard panels are no longer reported as "online status unavailable".
- "Connected panels" shows each panel by name with its real state (online now, connected, being created, failed, missing, unreachable) and follows the 3-second live poll.
- Admins also see online state on a user's secondary panels.
- Panel filter works for users that are on more than one panel; new one-click panel strip with user and online counts.
- Users table: clearer column order and user identity column; removed the Speed column (no speed data was ever provided).

## 2026-12-12 — Automatic cleanup of old update ZIPs

- After a successful manual update, old AMPanel update ZIPs in `/root` are deleted; the newest 3 (including the installed one) are kept.
- Monitoring → update card: keep 1 / 2 / 3 / 5 / 10 files, or never delete. The last cleanup and freed space are shown there.
- Failed updates delete nothing. Uploaded but not yet installed ZIPs and ZIPs that are not AMPanel packages are not touched.

## 2026-12-12 — Settings reorganised

- Settings are grouped into five categories: Subscription, Access & security, Alerts & automation, Data & reports, Appearance. The page, the sidebar sub-menu and the command palette use one shared list (`static/js/settings-layout.js`).
- Telegram page split into bot connection, automatic backup, periodic report and alerts; labels translated to Persian.
- Theme page: language and table layout first; background, motion and card effects merged into one section.
- UI only: saved settings, API calls and permissions are unchanged.

## 2026-12-12 — Panel down / recovery alerts every 3 minutes

- Each panel is probed every 3 minutes (was 60 seconds, shared with nothing else).
- Telegram "node down" once when a panel stops answering (after `telegram_failed_checks` misses) and "node recovered" once when it answers again. No repeats while the state is unchanged.
- Last known state is stored in settings, so restarting AMPanel does not re-announce a panel that is still down.
- Alerts only: nothing is restarted automatically.
- Requires the `Nodes · Down` and `Nodes · Up` events to be enabled in Telegram settings.

## 2026-12-12 — WireGuard .conf and QR per client

- Client subscription window shows a WireGuard section for every 3x-ui WireGuard inbound the client belongs to: `.conf` download, copy and QR.
- Config is built on the server from the 3x-ui inbound (server key derived from `secretKey`), same template as the 3x-ui panel.
- Disabled inbound or client shows no config. QR is generated locally (never via an external QR service, since the config holds a private key).
- New dependency: `qrcode` (run `pip install -r requirements.txt`).
- PasarGuard WireGuard is not included yet (see report).

# Unreleased

## Sidebar total traffic for PasarGuard panels now matches PasarGuard's own dashboard
- The sidebar "Total traffic used" number for a PasarGuard panel was the sum of every user's usage, which differs from the "Total Traffic" card on PasarGuard's dashboard. It now reads the same value: `incoming_bandwidth + outgoing_bandwidth` from `GET /api/system` (new `PasarGuardProvider.system_traffic_total()`).
- If the panel does not expose `/api/system` (old build, restricted admin, bad answer) the previous per-user sum is used as a fallback, so nothing breaks.
- 3x-ui panels are unchanged. Test: `test_system_traffic_total_matches_pasarguard_dashboard`.

## Admin credit deduction now follows the client's coefficient
- Credit deducted from an admin for a client's usage = real traffic delta x the client's own coefficient (fallback: the admin's coefficient), so it always equals the usage the client sees. Previously the admin's *current* coefficient was applied to every client, which diverged whenever a client's coefficient differed from the admin's.
- Owner-side panel total traffic stays real (no coefficient). Existing ledger rows are not recalculated.

## 2026-12-11 — fix23
- PasarGuard usernames are now validated up front (3-128 chars, [A-Za-z0-9-_@.], no consecutive specials): multi-panel create, attach-to-panel and merge-all report a clear message instead of a raw 422.
- Panel notifications: PasarGuard panels get their own push (webhook days_left / usage_percent); a non-sudo admin is reported as "skipped", not failed. New optional PasarGuard usage-percent field. Thresholds apply in the UI immediately after saving.
- PasarGuard on_hold users: shown as enabled with a negative (first-use) expiry; editing a negative expiry sends status on_hold; create/migrate no longer turns on_hold/expired/limited into disabled.
- UI: collapsed sidebar icons (nav, traffic, logout, language, theme) are now one uniform 42px square on a single centred axis.
- Tests: short 2-char usernames in multi-panel tests renamed (not run).

## 2026-12-10 — Merge all panels
- Owner button on Users (and automatic after adding a panel, once used): every user gets every enabled inbound/group on every panel. Inbounds that refuse attach are skipped and reported.

## 2026-12-10 — Bulk "all panels" fixes
- Owner bulk edit links a user that already exists on a target panel (adds inbounds/groups; linking itself does not change them, but the shared-quota loop (default "strict") then sets every panel limit from the AMPanel record; expiry is unchanged) instead of failing with 409 / duplicate.
- Owner bulk edit registers panel-only users ("پنل اصلی") before applying.
- 3x-ui inbounds that cannot hold clients (http, mixed, socks, tunnel, dokodemo-door, tun) are skipped.
- 3x-ui attach: if the legacy addClient route is missing, retry through /panel/api/clients/add (not verified on a real panel).
- PasarGuard: second lookup (by-username, search) for existing users; clearer message when the admin cannot see them.

## 2026-12-10 — PasarGuard 404 diagnosis (real-panel report)

- Reported by the user on a real install: adding a PasarGuard panel failed with "path /api/groups/simple?limit=1 not found in this PasarGuard version".
- Verified against the official PasarGuard/panel source (GitHub blob pages, tags v2.1.2 / v3.0.0 / v3.2.1 / v4.0.2 / v5.6.0 / main): `/api/groups/simple` exists in EVERY tagged release, as do all user routes used by the provider. So a 404 there is not a version problem.
- Connection test is now a probe chain: `/api/admin` (username) -> `/api/groups/simple?limit=1` -> `/api/groups?limit=1`. Success requires a group route (PasarGuard-specific; `/api/admin` alone also exists on newer Marzban).
- On all-404 the provider gathers evidence (root HTML? OpenAPI route table? which auth mode) and raises a diagnostic error naming the likely cause: node port instead of panel port, web base path (with the exact suggested URL when OpenAPI reveals the prefix), a non-PasarGuard panel like Marzban, or API-key mode without a real login. Audit/UI show the full message.
- `list_resources` walks the confirmed routes, caches the working path per panel, and tolerates `{"groups": [...]}`, bare lists and `{"obj": ...}` wraps.
- Tests: new `ProviderDiagnosisTests` (no-/api-admin build, Marzban-like impostor, OpenAPI base-path prefix, API-key mode hint, bare-list response). Suite: 25/25 provider tests green.

## v8.1 — Admin inbound picker fix

- Fixed: inbounds switched off in the main panel were hidden in the admin's «اینباندهای مجاز» picker but still counted, so saved choices looked lost while the counter still showed the old number. The owner's picker now lists every inbound (disabled ones are marked), and the counter only counts inbounds that exist.
- Fixed: the background sync now attaches every inbound the owner chose to all of the admin's clients, also those switched off in the main panel.
- Stale inbound IDs (deleted from the main panel) are dropped on save.

## اینباندهای مجاز هر ادمین
- هنگام ساخت و ویرایش ادمین می‌توان «همه اینباندها» یا «فقط انتخابی» (به تفکیک پنل) را تعیین کرد.
- ادمین فقط همین اینباندها را در ساخت/ویرایش کاربر، ساخت گروهی و ویرایش گروهی اینباند می‌بیند و می‌تواند استفاده کند.
- با تغییر لیست اینباندهای ادمین، اختلاف روی کاربران فعلی همان ادمین اعمال می‌شود (اضافه‌شده‌ها به همه کاربران اضافه، حذف‌شده‌ها کم می‌شود؛ هر کاربر حداقل یک اینباند نگه می‌دارد).

## 2026-12-07 — Permanent API-key deletion
- Added a separate **Delete** action to the owner API-key manager and the admin self-service API page. Existing **Revoke** remains available for reversible deactivation.
- Permanent deletion removes the API key, its request logs, and its rate-limit windows. Owner deletion is unrestricted; admins can permanently delete only keys belonging to their own account.
- Both interfaces require an explicit destructive confirmation and record an audit event. The action cannot be undone.

# Changelog

## 2026-12-07 (3) — Clicks no longer wait for a slow 3x-ui
- Create and edit now run the 3x-ui write in a background worker. The click waits at most `XUI_WRITE_WAIT` seconds (default 4). If 3x-ui answered, nothing changes. If not, the API answers 200 with `pending: true`, the UI says "the main panel is slow, it will be applied in a few moments", and the worker finishes the write, verifies it and (for create) rolls back only on a confirmed failure. Errors that 3x-ui answers quickly (wrong inbound, duplicate email, ...) are still shown immediately.
- Edit: quota verification after saving is one small non-failing read (it no longer errors, or downloads the whole panel, when the panel is slow to answer). Renames still wait for the real answer.
- Tests: `tests/test_edit_speed.py`.

## 2026-12-07 (2) — Creating / editing clients was slow because every write re-downloaded the whole 3x-ui panel
- **Create client:** after adding, the panel wiped the 3x-ui login session and downloaded the ENTIRE panel (all inbounds + all clients) to verify the quota; when that download was slow it reported failure and then **deleted the just-created client from 3x-ui and from AMPanel**. Now: verification is ONE small request per client; only a *confirmed* quota mismatch rolls back, "could not re-read" does not. If the add call itself times out, the panel checks (small request) whether the client exists and carries on instead of failing. The inbound list used for validation is now one small `inbounds/get/<id>` per selected inbound instead of the full list.
- **API-mode cache:** the session clear no longer forgets whether 3x-ui has the new clients API, and the background sync's knowledge is reused. Before, the first edit after every create/rename did a full `clients/list` download just to find out.
- **Background load:** the dashboard sync / usage poll now wait (up to 25 s) while a create/edit write is in flight and for 2 s after it, instead of downloading the whole panel in parallel with the write.
- New `tools/diagnose_panel.py` times every 3x-ui call (login, status, full lists, one-client get, no-op update) so you can see whether 3x-ui itself is slow.
- Tests: `tests/test_edit_speed.py` (`CreateTests`, `ModeCacheTests`).

## 2026-12-07 — Client edit never ends in "Timeout: پنل پاسخ نداد" (POST /panel/api/clients/update/…)
- The error came from waiting a full **60 s** for 3x-ui to answer the `clients/update` write (3x-ui often answers late while it reloads xray), and then showing a failure even though the change had usually been delivered.
- The update write now has a **15 s** timeout (`XUI_WRITE_FAST_TIMEOUT`). On timeout the panel is asked with tiny 8 s reads whether the change was applied (`XUI_WRITE_CONFIRM_SECONDS`, default 10 s). Applied → normal success. Not applied yet → the edit is delivered as **pending**: the API answers 200 with `pending: true`, the database is saved, and a background job confirms it with the panel (re-sending the same absolute values once after 45 s, up to `XUI_WRITE_BG_SECONDS`=300 s). A newer edit of the same client cancels the older job.
- A slow single-client read before the write no longer falls back to downloading the **whole** panel list (that was another 75 s wait); it retries once quickly and then reports which call was slow.
- UI shows "Edit sent, the main panel is slow, the change will be applied in a few moments" for pending edits instead of an error.
- Renames are never reported as pending (they raise the timeout error), so a wrong name can't be shown as done.
- Tests: `tests/test_edit_speed.py` (`SlowWriteTests`).

## 2026-12-07 — Fix "main: Timeout: پنل پاسخ نداد" on client edit
- Root causes found in the 3x-ui transport: (1) a timeout on one request **closed the shared login session** used by all other threads, so one slow list download broke concurrent edits; (2) stale keep-alive sockets silently dropped by firewall/NAT/Cloudflare hung until the timeout — every request now uses a fresh connection (`Connection: close`); (3) token panels probed login by downloading the **full inbound list with a 15 s limit** — now a tiny `/server/status` probe (fallback to list with 75 s); (4) several identical full-list downloads ran in parallel against the same panel — now one at a time per panel; (5) failed syncs were retried every 20 s, keeping a struggling panel busy — now 3x slower after an error.
- Write requests get a 60 s read timeout (`XUI_WRITE_TIMEOUT`); if a write times out but was actually applied, the edit is verified and reported as success.
- Timeout errors now say which call was slow and after how many seconds.
- Tests: `tests/test_edit_speed.py`.

## 2026-12-07 — Speed: client edit no longer hangs / "main panel did not respond"
- Editing a client no longer wipes the 3x-ui login session and re-downloads the *whole* panel to verify the quota; it now verifies with one small request (single client / single inbound).
- Legacy 3x-ui: the client is read from `/inbounds/get/<id>` instead of the full inbound list (full list stays as fallback).
- Read timeout is now per endpoint: 75 s for full list endpoints (big panels were hitting the old 20 s limit and showing "panel did not respond"), 25 s for single-client calls. Tunable with `XUI_LIST_TIMEOUT` / `XUI_READ_TIMEOUT`.
- A timed-out edit is no longer retried (it only doubled the wait).
- Bulk coefficient / bulk inbound changes download each panel once instead of 2–3 times per client.
- UI: after saving, the dialog/button is released immediately and lists refresh in the background; every request has a 110 s client-side timeout so the UI can never hang forever.
- gzip for index.html (cached, ETag/304) and large JSON responses.
- SQLite: WAL pragma issued once per process, `synchronous=NORMAL`, larger page cache.
- gunicorn: `--threads 24 --timeout 120` (install.sh / docs). Existing servers: edit the systemd unit's ExecStart and `systemctl daemon-reload && systemctl restart ampanel`.
- Tests: `tests/test_edit_speed.py`.

## 2026-12-07 — Reset traffic replaces "Reset sub link" button
- The client "Reset sub link" buttons (card menu, table icon, QR dialog) now **reset the client's used traffic to 0** on 3x-ui.
- New `POST /api/clients/<email>/traffic/reset` (same `reset_sub_link` permission). Nothing is deducted from the admin credit and no ledger row is written; the accounting baseline is zeroed and stale pre-reset snapshots are ignored, so the old usage is never billed.
- `POST /api/clients/<email>/sub/reset` is untouched for existing bots/API users.
- Tests: `tests/test_client_traffic_reset.py`.

## 2026-12-07 — Mobile polish
- Client cards: full email shown on two lines, smaller enable switch and buttons.
- Dashboard: CPU/RAM/disk gauges in one row, stat cards in two columns.
- Sales / data health: two-column KPI cards, tidy toolbar, primary-coloured save/new buttons, scrollable tables.
- Monitoring header buttons no longer squeezed. Checked at 320/360px: no horizontal overflow on any page.

## 2026-12-06 — Admin section overhaul

### Removed
- «سود و هزینه» (Profit & Cost) page, its sidebar item and `/api/profit`. The sales ledger keeps its own cost settings.

### Fixed
- Admin traffic/credit was computed from the clients' current counters (which change with client deletion, resets and per-client coefficients) and added to the credit. `/api/admins` now returns ledger-based `remaining_gb`, `used_gb`, `charged_gb`, `unfunded_gb`, `raw_gb`, `total_gb`, `week_gb`, `last_usage`, so the owner sees exactly what the admin sees.
- Editing an admin no longer overwrites the live credit with the value loaded when the modal opened.

### Added
- Manual credit: `POST /api/admins/<id>/credit` (`mode` add / sub / set, `amount_gb`, `note`) with `admin_credit_log` and `GET /api/admins/<id>/credit-log`. Owner only, atomic, subtraction cannot exceed the remaining credit.
- New admins page: KPI strip, search / filter / sort, credit meter with state, add/reduce credit buttons, top clients and credit history; mobile-first layout.

### Changed
- New-client form: name, panel, volume, expiry and inbounds up front; coefficient, limits, reset, auto-renew, group, Telegram ID, UUID and Sub ID moved under «Advanced options». The empty «Links» tab was removed.

## Unreleased — Admin sales ledger + admin self-service API

### Added
- **Separate sales ledger per admin.** Admins with the new `manage_own_sales` permission (on by default for the *admin* role, off for *manager*) get the same «ثبت فروش» page with their own sales, payments, receivables, CSV and cost settings. Sales are stored with `admin_id` (migration 16; `0` = owner, so every existing sale stays the owner's) and **never appear in the owner's ledger, receivables, CSV, monthly financial report or Telegram sales reports**. The admin's default cost per GB is the owner's wholesale price (`bulk_traffic_price_gb`) until the admin sets their own. Telegram sales messages/settings stay owner-only.
- **Admin API keys.** New `manage_own_api_keys` permission (on by default for the *admin* role; the owner can switch it off per role or per admin, which also stops that admin's existing keys) and limits `max_api_keys` / `api_rate_limit_cap`. Admins manage keys from **Settings → API** in their own panel: `GET/POST /api/my-api-keys`, `PUT/DELETE /api/my-api-keys/<id>`, `GET /api/my-api-keys/<id>/logs`. `owner_admin_id` is forced from the session, `full_access`/`admin_read`/`system_read`/`logs_read` cannot be granted, and an admin can never see or change another admin's keys.
- **API v1 sales endpoints** (`sales_read` / `sales_write`): `GET/POST /api/v1/sales`, `PUT /api/v1/sales/{id}`, `POST /api/v1/sales/{id}/void`, `GET/POST /api/v1/sales/{id}/payments`, `GET /api/v1/sales/receivables`. A key bound to an admin only reaches that admin's ledger; an owner-level key reaches the owner's.
- Hardening: keys an admin makes for themselves are marked `created_by=self:<name>`; they stop working immediately when the owner turns the permission off, honour a lowered `api_rate_limit_cap` at runtime, and are revoked when the admin is deleted.
- Tests: `tests/test_admin_sales_api.py` (19 tests: ledger isolation, IDOR on edit/void/payments/settle, separate settings, permission switch, key ownership, key limits, v1 scoping, revocation).

### Changed
- `/api/sales/*` (except `/api/sales/telegram*`) are no longer owner-only: they are scoped by the signed-in account (`_sales_scope()`), and admins are checked against `manage_own_sales`.
- Migration tests updated for versions 15 and 16 (this also fixes three tests that were already stale before this change).
- Migration 16 is a no-op on databases without `sales_orders`.

## Unreleased

- **سازگاری 3x-ui برای ربات:** مسیرهای `POST /panel/api/clients/add`, `/panel/api/inbounds/addClient`, `/clients/update|del`, `/inbounds/updateClient`, `delClient`, `delClientByEmail` و `GET /clients/list|get`, `/inbounds/getClientTraffics` با قالب `{success,msg,obj}` اضافه شد. قبلاً این مسیرها با کلید API ربات 403 (`api_key_scope`) می‌گرفتند.


## 2026-12-04 — Fix bot 401 (API keys on bot endpoints) + API & bots redesign

### Fixed
- Bot connection failed with HTTP 401 ("panel authentication failed — check username/password"): API keys created in Settings → API (`amp_…`) were only accepted on `/api/v1/*`, while the sales-bot endpoints (`/api/bot/ping`, `/api/clients`, …) only knew legacy `xpt_…` tokens. `amp_…` keys now authenticate bot endpoints too, honouring permissions, expiry, revocation, owner account and per-key rate limit; usage is written to the key's request log.
- 401/403/429 API errors now return a machine-readable `code` plus a Persian `hint` (and `WWW-Authenticate`), and HTTP Basic (username/password) is rejected with an explanation instead of a bare 401.

### Changed
- Settings → "API و ربات" redesigned: summary stats, connection card with copy-ready URL/headers, permission presets (sales bot / read-only / full), one-time key reveal with "Test connection", request-log table, docs & 401 troubleshooting. Also added to the sidebar Settings sub-menu.
- `/api/bot/ping` now reports the auth type, key name and permissions.

## 2026-12-04 — Monitoring cleanup + professional panel-update card

- Monitoring page: removed the CPU cores, Memory, Storage, Services, Network interfaces and Top processes cards. Health score, KPI charts, alerts and System information remain.
- Panel update card redesigned: status chip (No package / Ready to install / Up to date / Updating), package name with size and upload age, service state, last-update result with actor, drag-and-drop ZIP upload, clearer failure/rollback message and a step counter in the progress dialog.
- `GET /api/panel-update` now also returns `size`, `mtime`, `zip_count` and `service_state` (additive; existing fields unchanged).

## 2026-12-04 — Scoped API v1

- Added additive SQLite migration 15 for scoped API keys, request audit logs, and per-minute rate windows.
- Added Bearer authentication, expiry/revocation checks, admin-scoped identities, API permissions, and per-key rate limiting under `/api/v1`.
- Added system, client, traffic, inbound, admin, log, and transaction endpoints that reuse AMPanel's existing client-management logic where applicable.
- Added Owner management under Settings → API with one-time secret display, copy, expiry, status, request counts, and request logs.
- Added Persian integration guide at `docs/API_V1_FA.md`. Existing `/api/tokens`, `BOT_API_KEY`, and legacy bot endpoints remain in place.

## 2026-12-02 — Subscription output settings (Settings → Subscription)

- **Add (Encode):** switch the subscription body between Base64 (default, unchanged) and plain text. `?plain=1` / `?b64=1` still override per request.
- **Add (Remark Model + Remark Template):** `-ieo`-style model (separator + order of *i*nbound / *e*mail / *o*ther) for links the panel builds itself, and a free-form template with `{{INBOUND}} {{EMAIL}} {{USERNAME}} {{TRAFFIC_LEFT}} {{TRAFFIC_USED}} {{TRAFFIC_TOTAL}} {{DAYS_LEFT}} {{EXPIRE_DATE}} {{SUB_ID}}` that works for **both** built links and links fetched from the 3x-ui subscription (vless/vmess/trojan/ss/…; vmess `ps` is rewritten inside its JSON). Usage tokens appear on the first link only; identity tokens (`EMAIL`, `USERNAME`) on every link when «Show identity on every link» is on. A `|` segment whose values are all empty disappears with its separator. Live preview in the UI uses the same code as real links.
- **Add (Separate Info Config / Dummy node):** usage/remark info is served as one SOCKS entry at the top; expired / depleted subscriptions return only that status entry, rendered from **Expired Template** / **Traffic Depleted Template**.
- **Add (Month-end expiry display):** optional; an expiry at 00:00:00 on day 1 (panel timezone) is reported as `expire = previous month's last second` in `Subscription-Userinfo`. The real cut-off is not changed.
- **Add (Update intervals):** `Profile-Update-Interval` is configurable (1–720 h, default 12).
- **Add (Subscription rate limit):** per-client-IP sliding window (default 60/min, off by default) on `/s/…`, `/sub/…`, custom URI path and `/raw/…` → `HTTP 429` + `Retry-After`. The client IP is taken from `X-Forwarded-For` only when the TCP peer is a trusted proxy (loopback always, plus the new **Trusted proxy CIDRs**), so a forged header cannot bypass the limit.
- **Add (External subscription User-Agent):** User-Agent used when the panel fetches the 3x-ui subscription URL (default `v2rayNG/1.8.5`, previously `ampanel`).
- **Add (General):** *Trusted proxy CIDRs* and *Panel timezone* (IANA name, default = server timezone).
- **API (owner only):** `GET/POST /api/sub-settings` gain the new fields (keys missing from a POST keep their stored value); new `POST /api/sub-settings/preview`.
- **Code:** pure logic lives in `subformat.py`. No DB migration (values are stored in `app_settings`).
- **Tests:** `tests/test_sub_output.py` (29 tests).

## 2026-11-29 — Operating expenses and monthly financial report

- **Add (operating expenses):** owner can record server, domain, panel/software, advertising and other expenses as one-time or monthly recurring. Entries can be edited or archived; monthly items may have an optional end date.
- **Add (monthly report):** page «هزینه‌ها و گزارش مالی» shows net recorded sales payments (sales minus refunds), actual traffic cost (recorded usage × configured cost per GB), operating expenses and final monthly profit, with comparison to the previous month.
- **Accounting rule:** the existing Profit & Cost page remains a traffic-cost view by admin. The new monthly report is the consolidated result after operating expenses. A zero cost per GB remains valid; no traffic cost is added when set to zero.
- **API (owner only):** `GET/POST /api/expenses`, `PUT/DELETE /api/expenses/<id>`, `GET /api/financial-report?month=YYYY-MM`.
- **DB:** migration 13 `operating_expenses` (additive). Existing sales, payment and usage history are not rewritten. Monthly recurring expenses are counted once per active calendar month; one-time expenses are counted only in their selected month.
- **Tests:** migration test for version 13 and data preservation; frontend JavaScript syntax check.

## 2026-11-29 — Sales receivables (credit / partial payments) + Telegram sales reports

- **Add (payment status per sale):** every sale is now *paid*, *credit* (نسیه) or *partial*. New sales default to fully paid, so existing workflows and API clients are unchanged. A sale can carry a due date; an optional default credit period (days) fills it in automatically.
- **Add (payment history):** receive payments against a sale (card / cash / crypto / other, date, note), void and restore them. Payments are the source of truth; `sales_orders.paid_toman` is a cache kept in sync. Overpaying is rejected, and a sale's price cannot be lowered below what was already paid.
- **Add (receivables):** «بدهکاران» card grouped by customer (open sales, oldest age, overdue). «تسویه» applies a lump sum to the customer's oldest open sales first. Filter by payment status (open / credit / partial / overdue / paid). New KPIs: *collected* and *receivables (all time)*. Profit stays accrual-based (recognised at sale time); *collected* is the cash side.
- **Add (Telegram):** per-sale message, per-payment message, nightly or weekly sales report (sales, cost, profit, GB, cash collected, open receivables with top debtors) and a daily overdue-debt reminder. Settings card on the sales page (toggles, hour, weekday, "send now" buttons, last send status). Uses the existing «بکاپ تلگرام» bot; scheduled messages are claimed atomically so several workers never send twice.
- **API (owner only):** `GET/POST /api/sales/orders/<id>/payments`, `POST /api/sales/orders/<id>/payments/<pid>/void`, `GET /api/sales/receivables`, `POST /api/sales/receivables/settle`, `GET/POST /api/sales/telegram`, `POST /api/sales/telegram/test`. `POST /api/sales/orders` accepts `pay_status` (`paid`/`unpaid`/`partial`), `paid_toman`, `pay_method`, `due_date`; `GET /api/sales/orders` accepts `pay=open|paid|unpaid|partial|overdue` and returns `receivables`; CSV gains `paid_toman, remaining_toman, pay_status, due_date`. `POST /api/sales/config` now changes only the keys it receives and also accepts `default_due_days`.
- **DB:** migration 12 `sales_receivables` (additive): table `sales_order_payments`, columns `paid_toman` and `due_date`. Existing sales are backfilled as fully paid with one `legacy` payment row. Restoring a backup made before this version keeps its sales fully paid. Next migration must be 14.
- **Note:** the pre-existing table `sales_payments` (admin payments / refunds ledger used by Profit & Cost) is unrelated and untouched.
- **Tests:** `tests/test_sales_receivables.py` (22 tests); migration/restore tests updated for v12 (suite = 217).

## 2026-11-29 — Sales Ledger (owner)

- **Add (page «ثبت فروش»):** record every sale with customer, volume (GB), duration (months), multiplier, price and date. Cost and profit are calculated automatically; a cost of 0 is valid and makes the profit equal to the price (10 GB / 1 month / ×1.5 / 60,000 T with cost 0 → profit 60,000 T).
- **Cost settings:** cost per GB (shared with the Profit & Cost page) and a basis switch: *real traffic* (volume ÷ multiplier, matches the real 3x-ui quota; default) or *sold volume*. Each sale stores a snapshot of the cost, so changing the setting never rewrites old profits; the cost can also be overridden per sale.
- **Dashboard:** revenue, cost, net profit and margin, GB sold, average price per GB and per sale, daily/monthly revenue-profit chart, breakdown by duration, by multiplier and top customers, period filters (today / 7 / 30 / this month / 90 / all / custom), search, active/voided filter.
- **Actions:** live profit preview in the form, edit, void/restore (nothing is hard-deleted), "save & new", CSV export (Excel-friendly, formula-injection safe).
- **API (owner only):** `GET/POST /api/sales/orders`, `PUT /api/sales/orders/<id>`, `POST /api/sales/orders/<id>/void`, `GET /api/sales/orders.csv`, `GET/POST /api/sales/config`.
- **DB:** migration 11 `sales_orders` (additive, idempotent). Included automatically in encrypted backups/restores. Next migration must be 12.
- **Tests:** `tests/test_sales_orders.py`; migration tests updated for v11 (suite = 195).

## 2026-11-29 — Traffic accuracy, Telegram messages, Border Radius

- **Fix (traffic total):** the dashboard "Total traffic used" summed only the *current* clients' counters, so traffic of deleted clients and of clients outside the client list was missing (62 GB vs 72 GB in 3x-ui). It now shows the panel total (sum of inbound `up+down`, exactly what 3x-ui shows); the tooltip shows the current-client sum. `/api/clients?meta=1` panels carry `traffic_bytes` and `client_traffic_bytes`.
- **Fix (traffic chart 24h/7d/30d/90d):** the chart read only `admin_usage_ledger`, which records admin-owned clients only and only since the first poll, so every range showed the same ~5 GB and 24h was often empty. New tables `panel_traffic_state` / `panel_traffic_ledger` record inbound-counter deltas every poll (all clients, deleted clients included). The owner's "all admins" view uses it from `tracking_since` onward and falls back to the old admin ledger before that. Per-admin views are unchanged. 3x-ui keeps no per-day history, so days before tracking started cannot be reconstructed.
- **Change (Telegram):** new `tgfmt.py`; backup caption, periodic report, event alerts, bulk-purchase request/review and the test message are sent as HTML cards (progress bars, icons, escaped values) with an automatic plain-text retry if Telegram rejects the markup.
- **Fix (theme Border Radius):** 236 hard-coded CSS radii (`18px`, ...) are now `calc(var(--r,10px)*k)`, so None/Small/Medium/Large/XL affects cards, modals, inputs, buttons and tables; Medium looks as before.
- **Add (Profit & Cost, owner):** `GET/POST /api/profit` and page «سود و هزینه»: per-admin net sales (sales − refunds from the payments ledger) minus real traffic × owner-set cost per GB, margin, revenue per GB, approved bulk purchases, loss/low-margin flags. Periods 7/30/90/365 days.
- **Add (Volume forecast):** `GET /api/forecast` and page «پیش‌بینی حجم»: remaining credit, average daily consumption (7-day window, coefficient-weighted), days left, depletion date, status, and a suggested purchase (rounded up to 10 GB) to cover 30 days with its cost at the bulk price. Owner sees all admins, an admin sees only themself.
- **Add (Data health, owner):** `GET /api/data-health` and page «سلامت داده»: per panel the 3x-ui total vs the AMPanel client sum, unattributed (deleted-client) traffic, clients not owned by any admin (with top consumers), clients missing on the panel, ledger tracking status, admins with zero credit, issue list and a 0-100 score.
- **Tests:** `tests/test_panel_traffic_ledger.py` (185 passed, 1 skipped); browser smoke test of the three pages: no JS errors.

## 2026-11-29 — Restore/migration fix

- **Fix:** `index.html` `load()` threw `who is not defined` right after login, so `/api/panels`, `/api/admins`, clients, audit were never requested (empty lists, "no panel configured"). Fixed; owner role now taken from the fresh `/api/me` response; panel/admin load errors are always shown.
- **Fix:** duplicate-panel check is URL-normalised (case, trailing slash), runs before network checks, and returns `existing_id` plus guidance.
- **Add:** migrations 8-10 (additive, idempotent) matching databases written by the previous line; next migration must be 11.
- **Add:** absolute `DB_PATH`, startup diagnostics, `GET /api/storage-check`, `tools/verify_restore.py`.

## 2026-11-28 — Role capabilities v2 (مدیر / ادمین)

Granular, server-enforced permission system for the *admin* and *manager* account types. Details and the full table in `docs/ROLE_PERMISSIONS_IMPLEMENTATION_FA.md`.

- **28 switches in 6 groups + 4 numeric limits** (max GB / days per client, clients per 24h, items per bulk action; 0 = unlimited), up from 5 flags.
- Single source of truth in `core.py` (`PERMISSIONS`, `LIMITS`, `effective_policy`); the settings UI is rendered from `GET /api/permission-catalog`.
- Resolution: factory default → Settings role defaults → per-account override. Accounts can **follow the role** (empty override map) or be **custom**.
- Enforcement in `@auth()` (endpoint level) plus field-level checks in client create/edit (volume, expiry, enable/disable, advanced fields, custom UUID/Sub ID, unlimited quota/duration, daily cap, bulk size).
- `GET /api/audit` is delegable (`view_audit_own`): non-owners see only their own rows, without IPs. `reset_sub_link` is delegable too (UI was owner-only before).
- `GET /api/me` returns resolved `permissions` + `limits`; the UI hides menus/buttons and skips calls the account cannot make.
- UI: grouped editor with search, quick presets, per-group all/none, copy-from-role, factory reset, unsaved-changes indicator, sticky save bar.
- Tests: `tests/test_role_policy.py` (16 new; suite = 170).

## 2026-11-28 — Backup hardening

- Manual backup download now **requires** an encryption password (min 8 chars); plain-JSON backups can no longer be created from the panel (the Telegram backup already required one).
- PBKDF2-HMAC-SHA256 iterations raised from 200,000 to 600,000; the count is stored in the backup file (`kdf`, `iter`).
- Backward compatible: older `.enc.json` files without `iter` restore with 200,000; out-of-range iteration values are rejected.
- Tests: `tests/test_backup_encryption.py`.

## 2026-11-28 — Settings → Auto cleanup (حذف خودکار کاربران پایان‌یافته)

New owner-only settings tab. Clients whose expiry date has passed and/or whose traffic is used up are deleted from 3x-ui and AMPanel automatically after N days (1–365, default 7).

- Backend (`app.py`): `GET/POST /api/auto-cleanup`, `POST /api/auto-cleanup/run` (needs `confirm:true`), background scheduler (checks every 15 min, DB lease so multiple workers never race), new table `client_ended_state`, audit rows `client_auto_delete` (actor `auto-cleanup`).
- Options: delete after N days, expired-date condition, exhausted-traffic condition, include clients created directly in 3x-ui (off by default), max deletions per run (default 50).
- Safety: only panels with a fully healthy sync (`connected`, not stale/degraded) are evaluated; clients renewed/topped-up before the deadline drop their countdown; for clients already ended when the feature is enabled the countdown starts at activation; a failed remote delete keeps the local row and is retried next run.
- UI (`index.html`): new tab with live deletion queue (who, why, when), "Run now", last-run summary, confirmation dialogs.
- Tests: `tests/test_auto_cleanup.py` (11 tests).

## 2026-11-28 — admin UI pro polish (RTL fixes, SVG icons, command palette)

Frontend-only pass on `index.html`; no backend, schema, or API changes. Details in `docs/ADMIN_PRO_UI_POLISH_REPORT_FA.md`.

### Fixed
- Admins page stat cards: physical `padding-left` fought the `inset-inline-start` icon in RTL (text overlapped the icon and `GB 0.00` clipped at the card edge). Now uses logical `padding-inline-start:48px`, vertically centered icon, tabular numerals, and no-overflow labels; grid columns widened to `minmax(175px,1fr)`.
- Traffic-history footer note: the Persian note returned by `/api/reports` was shown verbatim in the English UI. The note is now shown only in the Persian UI; English UI renders the bilingual English fallback.
- Theme table "beam": `table-wrap::before` gradient mixed purple/cyan tints into the accent (rainbow look with the orange accent). It is now a transparent→accent→transparent sweep and still honors the `fx-beam` switch.

### Changed
- Admins page: text-glyph icons (♙ ✓ Ⅱ ◎ ↗ ▤) and row-action glyphs (✎ Ⅱ ▶ ⌫) replaced with the panel's SVG `Ico` set plus `aria-label`s; new icons added to `ICON_PATHS` (`check`, `ban`, `pause`, `play`, `x`, `chevronDown`, `command`, `activity`, `gauge`, `inbox`, `shieldCheck`/`shield-check`, `cornerDownLeft`).
- Admins empty state upgraded to the rich pattern (icon bubble, title, description, "New administrator" CTA) matching the panels page.
- Toasts: icon chip, entrance animation, and a 3.8s lifetime bar; login and main app toasts unified.
- Login submit label now uses the translated "ورود امن / Secure sign in" instead of the "↗ ورود" glyph.
- New global `admin-pro-polish` CSS layer: page-enter transitions, slim themed scrollbars, `::selection`, primary-button shine/press states, `tr:focus-within` row highlight, `mini-btn` SVG centering, quick-search sidebar button, kbd chips; all gated by `prefers-reduced-motion`.

### Added
- **Command palette (Ctrl/Cmd+K)**: fuzzy-free substring search over pages, settings sub-tabs (owner), clients (first 80, jump to clients page with the query filled), admins (owner), and actions (new client/panel/admin, refresh data, switch language, toggle light/dark, sign out). Keyboard navigation (`↑/↓`, `Enter`, `Esc`), hover selection, ARIA dialog/listbox semantics, bilingual RTL/LTR layout, discoverable via the new sidebar "Quick search… Ctrl K" button. Item execution is wrapped in try/catch with toast errors.

### Verification
- `node --check` on the main `index.html` script: OK.
- Manual headless-Chromium pass against a local `python app.py`: owner login (fa/dark), admins page RTL stat cards + rich empty state, palette open/filter/Enter/Escape, palette refresh action toast, EN + light LTR admins page, login button label.

## 2026-11-28 — maintenance hardening pass (tests, WAL, local React, CI, refactor phase 1)

### Fixed
- `_effective_quota_bytes`: `float(coefficient or 1)` silently turned a coefficient of `0` into `1`; 0 / negative / NaN / inf now raise `ValueError` as the regression test (`tests/test_coefficient_math.py`) always required. All call sites already pre-validate coefficients, so no legitimate flow changes.
- `POST /api/clients/refresh` returned `200`; it is an accepted-for-processing sync kick and now returns `202` with the same payload (`scheduled` + per-panel results), matching its contract in `tests/test_panel_sync.py`.
- `public_base()` crashed with `RuntimeError: Working outside of request context` when called from background threads (Telegram scheduler, workers). It now falls back to the local listener. The sales-bot subscription test computes its expectation inside a `test_request_context`, matching the documented subId-preference (`sub_id` before legacy `sub_token`).
- CSRF non-default-port regression test now authenticates over the same absolute origin it probes — session cookies are host-scoped, which the old cross-host login silently broke.
- Panel-address frontend: after saving a same-origin path change the UI now actively polls the new private path (`waitForNewAddress`, `fetch(..., { cache: 'no-store' })`) and calls `window.location.replace(nextUrl)` only once the reloaded service answers; cross-origin (port) changes keep the timed redirect because browsers reject credentialed cross-origin probes.

### Changed — infrastructure
- **SQLite**: `db()` (now in `core.py`) enables WAL journal mode and `busy_timeout=10s` on every connection, and `with db() as c` now closes the connection on exit. Migrations/backup already use the sqlite `backup()` API, which stays consistent under WAL.
- **React runs local-first**: React 18.3.1 UMD builds are vendored into `static/vendor/` and are tried before the cdn/jsDelivr/unpkg mirrors, so a filtered or unreachable CDN no longer blanks the UI. Relative URLs keep working under a private `PANEL_URI_PATH`.
- **Gradual app.py decomposition (phase 1)**: new `core.py` (db/encryption/errors/logger/`ROLE_PERMISSIONS`) and `blueprints/system.py` (`GET /api/host-metrics` via a collaborator-injecting factory). The per-request RBAC dict in `@auth` is now the module constant `core.ROLE_PERMISSIONS`. Plan and rules for the next phases: `docs/REFACTORING.md`.
- Report/history markdown files moved into `docs/`; README links updated; `.gitignore` added (excludes `panel.db*`, `.env`, `private_receipts/`, caches).
- **CI**: `.github/workflows/ci.yml` runs py_compile + the full pytest suite on Python 3.10–3.13 for every push/PR.

### Verification
- Full suite: **138 passed, 1 skipped, 13 subtests passed** (`python -m pytest tests/ -q`) — previously 5 failed.
- `python -m py_compile` for app.py, core.py, blueprints/system.py; `node --check` for both `index.html` script blocks.

## 2026-11-26 — AMPanel subscription `/sub/` routing fix
- Added `/sub/<token>` as an alias of the existing `/s/<token>` Flask subscription handler; both paths share the same authentication, token validation, limits, and subscription response implementation.
- Exempted `/sub/` alongside `/s/` from `PANEL_URI_PATH` prefix enforcement so public subscription URLs remain routable when the panel itself uses a private URI prefix.
- Made subscription-domain Nginx provisioning always proxy `/s/` and `/sub/` (plus `/raw/` and any configured custom path) to the AMPanel upstream, preserving the original URI and Host header.
- Expanded live domain verification to probe `/s/`, `/sub/`, and the configured path. Probe failures now include the HTTP status and response body and explicitly identify the required AMPanel upstream routing.
- Added regression tests for both probe paths, shared handler routing, invalid tokens, and Nginx path generation.
- Added `fix_subscription_nginx.sh` for cautious repair of an existing explicitly selected vhost. It creates a timestamped backup, refuses ambiguous or conflicting blocks, runs `nginx -t`, and rolls back on test/reload failure.

## ZIP-based AMPanel updater and admin monitoring — 2026-11-26
- Replaced the Monitoring page's misleading bot-update action with an owner-only AMPanel ZIP updater that installs the newest `/root/ampanel*.zip`, preserves runtime configuration/data, installs dependencies, restarts the panel service, health-checks it, and restores changed application files on failure.
- Made live host monitoring and its stored history available to authenticated administrators; hid the panel-update controls from admins.
- Removed the hostname/IP-style identifier from the monitoring page title.
- Fixed inbound authorization checks used by the admin client-creation flow, including explicit legacy `NULL` (all inbounds) versus empty (no inbounds) handling.
- Exposed each administrator's saved coefficient in the admin API/UI and applied it to measured usage charges (`billable GB = measured GB × admin coefficient`).

# Changelog

## Monitoring redesign + bot updater
- Monitoring page rebuilt: health score, live/paused indicator, refresh interval, ranges (Live/1H/6H/24H/7D/30D) with hover tooltips and AVG/PEAK/MIN, CPU per-core view, memory/swap, all writable disks, systemd services (panel, nginx, x-ui, bot), connections, network interfaces, searchable top-process table, system info, automatic alerts. Fully RTL/LTR.
- **Update bot** button: git fast-forward pull → pip install → service restart → health check, automatic rollback if the service does not stay up, live log, audit entry. Configure via the page's Settings dialog or `BOT_DIR` / `BOT_SERVICE` / `BOT_UPDATE_CMD` in `.env`. Owner only; refuses to overwrite local changes.
- `/api/server-overview/history` now downsamples (≈360 points) so 7D/30D cover the whole window (previously only the oldest 20 000 samples).
- Read-only mounts (squashfs/ISO) are ignored by storage/alerts.
- New endpoints: `GET /api/bot-update[?check=1]`, `POST /api/bot-update/config`, `POST /api/bot-update/run`, `GET /api/bot-update/job`. Tests: `tests/test_bot_update.py`.

## Cleanup, subscription-port fix, flexible update ZIP name
- Fixed: Settings → Subscription rejected every port with "port is in use" after a first failed attempt, because the nginx vhost left by that attempt held the port and was mistaken for a foreign program. Provisioning now releases its own stale vhost, accepts ports held by nginx itself, names the real owner process (via `ss`) when another program holds the port, and removes a half-working vhost if the final HTTPS verification fails.
- Removed the "Bots & API" / "API" settings tabs and the Advertisement feature (tab, dashboard banner and `/api/ads` endpoints).
- Admins (non-owner) now see only the Theme section in Settings.
- Update/install ZIP may have any name that starts with `ampanel` (case-insensitive): `ampanel.zip`, `ampanel-v5.zip`, `AMPanel (1).zip` ...

## Mobile UI correction
- Restored compact single-line, horizontally scrollable rows for admins and clients on phones.
- Increased username/admin-name contrast and weight.
- Corrected mobile traffic-history KPI and filter layout.
- Centered subscription QR code and action buttons.
- Made the admin user-list action icon explicitly visible and accessible.
- Corrected collapsed sidebar behavior on mobile: pinned keeps labels open; unpinned shows icons only.

## Subscription settings

- New **Settings → Subscription** tab (owner only): subscription domain + protocol, listen port, URI path, subscription title and announce text.
- Subscription links/QR (client list, create/reset, bot API, `Profile-Web-Page-Url`) are built from these settings; legacy `/s/` links keep working.
- `Profile-Title` / `Announce` headers and the subscription page support `{{EMAIL}}`, `{{ID}}`, `{{SHORT_ID}}`, `{{SUB_ID}}`, `{{TELEGRAM_ID}}`.
- The panel now provisions the subscription domain itself: nginx vhost (only subscription paths proxied), Let's Encrypt certificate, ufw, then a real HTTPS probe; the domain is accepted/rejected in the UI and only used for links when verified.
- Title/Announce are also pushed to the connected Sanaei 3x-ui panels (`subTitle` / `subAnnounce`).
- See `SUBSCRIPTION_SETTINGS.md`.

## AMPanel update — pinned sidebar and stable package name
- Added a pin control in the sidebar brand area: pinned keeps the full menu open; unpinned shows the icon rail.
- Removed the duplicate sidebar toggle from the right side of the top bar.
- Increased client and administrator name weight/contrast for easier reading.
- Standardized update package filename to `ampanel.zip`; the updater automatically prefers `/root/ampanel.zip` when present.
- User-facing shell manager branding uses the AMPanel name while retaining legacy service/path compatibility internally.

## Mobile UI refinement
- Compact, horizontally scrollable single-line rows for admins and clients on small screens.
- Improved traffic history KPI/filter layout and table scrolling on mobile.
- Centered subscription QR code and subscription action buttons.
- Added a dedicated users icon to the admin client-list action.
- Renamed Server Monitoring to Monitoring / مانیتورینگ.

## Unified White / Black theme system

- Two curated themes only: **White** (Light mode) and **Black** (Dark mode). `System` follows the OS.
- Every surface, border, input, button, table, chart and the login page now reads from one set of CSS variables, so the whole panel changes together. Old hard-coded blue / gold / purple theme rules were removed.
- Settings -> Theme rebuilt to match the reference design: Mode, Style (Vega / Nova / Maia / Lyra), Base color (8), Theme accent (14), Border Radius (5).
- Defaults: Dark, Vega, Slate, Orange, Medium. Saved preferences are reset once to these defaults (`xp-ui-v=3`).

## Per-inbound multiplier billing fix (see MULTIPLIER_FIX.md)
- **Fixed:** a saved inbound multiplier (e.g. 100) was billed as 1x because billing required a legacy `selected` flag that defaulted to off. The stored multiplier is now always applied; the "enable multiplier" checkbox was removed. Supersedes the earlier "disabled settings bill at 1x" behaviour.
- Client -> inbound resolution now uses the live 3x-ui inbound list, then the saved multi-inbound list, then the primary inbound; unmappable or ambiguous traffic is held and logged instead of billed at 1x.
- Idempotent accounting: deterministic ledger keys, per-client sequence, snapshot timestamps (no double charge on retries, restarts, multiple workers, or out-of-order snapshots), per-client SAVEPOINTs.
- Structured `usage_accounting` log lines; `/api/admin-usage` totals now include weighted `billable`.
- Migration 5 (additive, non-destructive). New module `usage_billing.py`; 35 new regression tests.

## Retired inbound multiplier functionality
- Inbound multiplier UI, API endpoints, and weighted calculations have been removed. New usage is charged 1:1. Migration 6 removes the obsolete configuration table after the automatic pre-migration backup; historical usage ledger entries remain unchanged.
- Updated the `ampanel` terminal manager so Ctrl+C during an operation, interactive prompt, or live log view returns to the main menu instead of terminating the manager.

# Changes in this maintenance build

## Retired inbound multiplier accounting
- Inbound multiplier controls and runtime calculations have been removed. New usage deltas are billed at 1:1.
- Historical multiplier settings and ledger columns remain dormant, preserving prior accounting records without recalculation.


## AMPanel Premium maintenance update
- Removed the dedicated Client Admin Management module, its frontend screen, menu entries, and `/api/client-admins*` routes. Normal client and administrator management remain.
- Reworked `/api/reports` to read actual traffic deltas from `admin_usage_ledger`, with date-range filters, daily totals, per-administrator totals, event counts, and recent event details. No synthetic or backfilled usage is generated.
- Updated the reports UI with daily and per-admin comparison bars, date selection, measured today/month/range totals, and event details.
- Applied a black-and-gold default palette and improved light-theme foreground/background contrast for forms, tables, cards, navigation, and controls.
- Kept the existing SQLite schema and data intact; no destructive migration was required. Existing forward-only migration/backup behaviour is retained.
- Confirmed `shutil` is imported at module scope in `app.py`; the reported backup restore NameError is not present in the supplied source.
- Expanded dedicated bot-token read access to online-client and admin-usage endpoints and documented bot API examples and error responses.

# Change log — v16 (client list + dashboard loading fix)

## What was wrong (found by tracing the code, then reproduced with a real-HTTP fake 3x-ui)
1. **Errors became an empty list in four places.**
   - `index.html` loaded clients with `api('/api/clients').catch(()=>[])`, so any failure looked like "no users".
   - `inbounds()` did `jx(...).get("obj") or []`: an HTTP 5xx / `{"success":false}` answer became `[]` without any error.
   - `remote_clients()` swallowed the new-API (`/panel/api/clients/list`) failure with `except XErr: pass`.
   - `clist()` assumed exactly `obj.items[]` with a nested `traffic{}`; any other shape produced `[]` silently.
2. **`GET /api/clients` waited for every panel.** It logged in, fetched inbounds (twice), clients/list and onlines for all panels inside the request, with 8 s connect + 20 s read timeouts and up to 3 retries each. One slow/dead panel delayed the whole page; a failed panel simply vanished from the answer (only a log line).
3. **`load()` in the frontend `await Promise.all(...)`-ed eight calls** (including `/api/status`, which tries four endpoints in sequence), so the dashboard rendered only when the slowest call returned.
4. The "modern API supported?" probe result was cached forever per process; a panel upgraded later stayed on the old path until restart.

## What changed
- New `panelsync.py`: per-panel snapshot cache refreshed in the background (`AMPANEL_SYNC_TTL`, default 20 s). Requests only read snapshots and never wait for a remote panel; at most one refresh per panel runs at a time; a write invalidates the snapshot and a refresh that started before the write cannot mark it clean; a failed refresh keeps the previous data but flags it `stale` (never shown as fresh) and stores the error.
- Tolerant parsers: `/panel/api/clients/list` as list or wrapped in `items/clients/list/data/records`, flat or nested `traffic`, `inboundIds/inboundId/inbounds`; invalid `settings` JSON no longer crashes a whole panel.
- Compatibility chain for inbounds: `GET /panel/api/inbounds/list` -> `POST /panel/inbound/list` -> `POST /xui/inbound/list`. Only "not found" falls through to the next path (a timeout does not double the wait). The working path is remembered; the "no modern API" result is re-checked every 10 minutes.
- Every 3x-ui call is validated (HTTP status, JSON, `success`) and logged: panel id, endpoint, method, duration, HTTP status, ok, error type, auth state. No passwords, cookies or tokens are logged.
- A failing endpoint no longer removes users: inbound data and clients/list are merged, status becomes `degraded` with the error text.
- `GET /api/clients` still returns a plain array (bots keep working); `?meta=1` returns `{clients, panels[], generated_at}`. Each client has `data_state` (`live|stale|pending|error`).
- New: `GET /api/panels/sync-status` (owner only) with `panel_id, status, response_time, clients_count, last_sync, error, error_type, stale, endpoints[]`; `POST /api/clients/refresh` (Retry).
- Frontend: independent loaders (dashboard shows at once), no `.catch(()=>[])`, skeleton while a panel is syncing, per-panel status strip with response time / user count / last sync / error, Retry button, incremental polling without page reload, usage shows `—` (not `0 GB`) until a panel really answered, explicit empty-state when users are missing because a panel failed.
- Sidebar: compact animated logout button, total-traffic card, language and theme buttons moved from the top bar; the sidebar now scrolls instead of clipping its bottom actions on short screens.

## Not changed on purpose
`/api/status` (server CPU/RAM widget) and `/api/online-clients` still call panels synchronously, but they are separate requests now, so they cannot delay the dashboard or the client list.

# Change log — v14 (receipt delivery fix)
- **Fixed: receipts never reached Telegram.** The CSRF guard rejected the multipart upload (`400 درخواست نامعتبر`) before the handler ran. Multipart is now accepted on `POST /api/bulk-traffic` with a mandatory Origin/Referer/Fetch-Metadata same-origin check.
- Telegram failures no longer return 502 for an already-saved order (which caused duplicate submissions). The response is 200 with `telegram_sent:false` + `telegram_error`; new `POST /api/bulk-traffic/<id>/resend` and a Resend button in the UI.
- `sendPhoto` failures (tall screenshots, odd formats) fall back to `sendDocument`; PDF/WEBP always use `sendDocument`; correct MIME types.
- Inline Approve/Reject buttons are only attached when the webhook mode is really active; otherwise a panel link is included. `setWebhook` is registered once instead of on every order, and failures are logged.
- Shared atomic review logic for panel and Telegram (removed the duplicated code path and the stray `test_request_context`); buttons are removed after a decision; optional `BULK_TRAFFIC_APPROVER_IDS`; constant-time webhook secret compare.
- Network errors now say Telegram is unreachable (previously "panel connection failed") and never contain the bot token. `TELEGRAM_PROXY` / `TELEGRAM_API_BASE` supported for receipts and backups.
- New `POST /api/telegram/test-message` + UI button to validate token and chat id without needing a backup password.
- Frontend: safe handling of non-JSON/413/401 responses, file input resets after submit, 8 MB client-side check.
- Added `tests/test_bulk_traffic.py` (24 tests). Legacy v13 rows that stored Telegram errors in `reject_reason` are migrated to `telegram_error`.

# Change log — follow-up update

- User traffic quota `0` is now accepted by the create-user endpoint and is treated as unlimited in the supported 3x-ui API contract (`totalGB: 0`). Expiry remains independent.
- Editing an externally-managed client no longer rejects a zero quota; it can apply unlimited quota.
- Client list displays `Unlimited` / `نامحدود` instead of `0.00 GB` for a zero quota.
- Telegram test-backup HTTP handling uses a bounded 90-second read timeout and reports malformed/non-JSON Telegram responses as failures instead of assuming success. Existing backend lock/lease and `file_id` confirmation checks are preserved.


## UI refresh (2026-10-24)
- Set Simple (3x-ui) as the default theme and added a high-contrast Violet Neon theme.
- Removed the dashboard client-count summary and promoted live server monitoring to the dashboard.
- Simplified the top bar language/theme controls to icon buttons and removed the top refresh control.
- Improved client edit defaults, expiry handling, enabled-state persistence in the form, inbound selection, and traffic-bar colors (purple for unlimited; warning colors by quota usage).

## v3 fixes (2026-10-24)
- **Client edit/toggle bug (3x-ui v3 modern API)**: the update request used a wrapped body (`{email, client:{...}}`) but 3x-ui binds the body flat and treats it as a full replacement, so every edit/toggle reset the client to unlimited quota, disabled, no expiry and a new UUID. The update now sends the complete client (read via `/panel/api/clients/get/<email>`), a flat body, and re-reads the client to verify the change was applied (falls back to the old shape if not).
- Edit form: expiry (`days`) is only sent if you changed it; empty/invalid volume or multiplier is rejected instead of silently becoming 0/unlimited; the misleading inbound list was removed from the edit dialog.
- **Server monitoring**: background sampler with fixed 2s interval and smoothing for CPU/network (no more jumping values); new source selector — AMPanel host or any 3x-ui panel's own server (real numbers from `/panel/api/server/status`).
- Language button now has a visible globe icon + label (the old icon was missing from the icon set); language and theme buttons added to the login page; sidebar collapse button is bigger with a clear sidebar icon.

## v4 (2026-10-25)
- **Root cause of `cannot unmarshal number into Go struct field .id of type string`**: 3x-ui v3 `GET /panel/api/clients/get/<email>` returns a client *record* whose `id` is the numeric DB row (the UUID is in `uuid`), but `POST /clients/update/<email>` binds `id` as a string. The update now sends the same whitelisted payload as the official 3x-ui UI (`id = uuid`). This also fixes the enable/disable switch.
- **Delete from UI**: `api()` now always sends `Content-Type: application/json` for non-GET calls; bodyless DELETE was rejected by the CSRF guard ("درخواست نامعتبر").
- Client actions (switch, QR, info, reset, edit, delete) are one row, one size, in both themes.
- Row checkboxes + select-all, bulk Enable / Disable / Delete (per-client calls, partial failures reported).
- Monitoring shows only the connected 3x-ui panel server (AMPanel host option removed); admins can see it (restricted to panels they may use).
- Admins can toggle/edit/delete their own clients; the backend now rejects editing clients owned by others (previously unchecked).
- New "Add client" dialog (Basics / Credentials / Links): IP limit, HWID limit, expiry date, Start After First Use, Traffic Reset, Auto renewal, Comment, Group, Telegram ID, attached inbounds (select/clear all), enabled, custom UUID / Sub ID. Edit dialog gained IP/HWID limit, comment, group, Telegram ID (empty = unchanged).

## v5
- Fixed edit/delete buttons being clipped outside the table card (table now scrolls horizontally instead of clipping; actions column sized to fit).
- Phone layout: each client is a card with checkbox, details and a full-width action row (larger touch targets, no overflow); dialogs become bottom sheets with single-column forms and sticky buttons.

## v6
- Admin credit card (volume credit, allocated, remaining, multiplier, client count / limit) on the dashboard and clients page for admins.
- Admin editing a client's volume is now checked against the admin's remaining credit (create was already checked).
- "Newest first" filter for clients (new `created_at` column; older clients ordered by DB row).

## v7 (2026-10-25)
- **Restore from a file** (no more pasting JSON): Backup page now has a file picker with a dry-run preview, optional password for encrypted backups, and a result report. New endpoint `POST /api/restore/upload` (multipart, owner only; Origin check kept). `POST /api/restore` (JSON) still works.
- **HMPanel import**: accepts the full HMPanel backup (`backup_full_*.tar.gz`, PostgreSQL dump) directly. Imports 3x-ui panel connections (URL, API token, sub URL), reseller admins (bcrypt hashes kept; upgraded to the panel's own hash on first login), their allowed inbounds, remaining credit and limits, and all clients (UUID, sub ID, volume, expiry, owner admin, inbounds). It is additive: existing panels (same URL), admins (same username) and clients (same email) are skipped; a safety copy of the DB is written first. Super-admin/owner is not imported (owner login comes from `OWNER_USER`/`OWNER_PASS`).
- **Bot API tokens managed in the UI** (System → Bot API): create/disable/delete `xpt_…` tokens (stored as SHA-256 only, shown once). Tokens are limited to the bot endpoints; `GET /api/bot/ping` for connection tests; `Authorization: Bearer` supported. `BOT_API_KEY` from `.env` keeps working.
- New dependency: `bcrypt` (needed to log in with imported HMPanel admin passwords).

## v8 — Stage 1: foundation & security (2026-10-25)
**Added**
- `migrations.py`: versioned forward-only migrations (`schema_migrations` table). Runs automatically at startup, each migration in its own transaction. Before upgrading a database that already contains data, a consistent copy is written to `<DB_PATH>.premigrate-<UTC time>.bak` (mode 0600). A failed migration rolls back and stops startup.
- `netguard.py`: SSRF guard for server-side requests. Panel and subscription URLs may not use link-local/cloud-metadata addresses, credentials in the URL, or non-http(s) schemes; all resolved addresses are checked. The stored subscription URL is re-checked right before it is fetched. Private/loopback panels are still allowed (panels commonly run on the same VPS); `allow_private=False` is available for the upcoming Domains module.
- Request IDs: every response carries `X-Request-ID`; 500 responses include `request_id` (no internals); audit rows store it.
- Audit rows now record `outcome` (success/failure), `request_id` and a short secret-free `detail`. `/api/audit` returns them. Rejected panel URLs are audited as failures.
- Headers: `Permissions-Policy`, `Cross-Origin-Opener-Policy`, and HSTS when `COOKIE_SECURE=1`.
- Indexes on `audit(ts, actor, request_id)` and `clients(admin_id, panel_id, sub_id)`.
- `tests/` (28 tests, stdlib `unittest`): migrations, SSRF guard, auth/role isolation, CSRF guard, login throttling, session revocation, panel secret handling, error hiding, and a real v7→v8 startup upgrade on a database containing data.

**Changed**
- **TLS verification now defaults to ON** for newly added panels (API default and the "New connection" form). It can still be disabled explicitly for self-signed panels. **Existing panels are not changed**; review any panel with `verify=0` (panels imported from HMPanel are stored with `verify=0`).

**Not yet done (planned for later stages)**: RBAC roles beyond owner/admin, server-side session store, CSP (needs the compiled frontend; the current in-browser Babel build requires `unsafe-eval`), persistent job queue, monitoring history/incidents, domains, finance, frontend rebuild.

## Domains, reporting, diagnostics and reseller multiplier privacy (2026-10-25)
- Added owner-managed domain records with panel assignment, default-domain selection, DNS resolution checks, HTTPS certificate validity/expiry checks, and manual re-checking.
- Newly generated subscription URLs use the active default domain only after its HTTPS certificate has passed validation. Existing URLs on older domains still require the old domain's DNS and reverse-proxy to remain configured.
- Added sales-growth summaries based on persisted client creation records, allocated-traffic totals, 30-day client creation trends, and expiry counts (1/3/7 days).
- Added panel API/server diagnostics with CPU/RAM threshold warnings and Xray-state hints. Diagnostics recommend investigation; they do not restart services automatically.
- Expanded appearance preferences with accent color and compact layout controls.
- Removed reseller multiplier and inferred real quota from reseller-facing profile/client/edit responses. The multiplier remains owner-only.
- Historical daily traffic usage and revenue are explicitly not fabricated: this database has no payment ledger or periodic per-client traffic snapshots yet.

## v11 — UI polish follow-up (2026-10-25)
- Fixed the Simple (3x-ui) theme forcing the sidebar into icon-only mode; expanded and collapsed widths now follow the actual sidebar state, and the toggle remains available when expanded.
- Standardized sidebar icon sizing/alignment and added missing SVG paths for Reports and Domains & SSL, so those navigation icons no longer render blank.
- Renamed the panel navigation label to “اتصال پنل” / “Panel connection”.
- Expanded the report trend from 14 to 30 days and separated daily client creation and allocated traffic into distinct visual bars. No unrecorded revenue is fabricated.
- Added restrained hover/transition polish to cards, navigation icons, and report bars, while preserving reduced-motion accessibility rules.
- Dashboard remains focused on monitoring and quick access; detailed reporting stays in the dedicated reports page.


## v12 — Sales intelligence and visual redesign (2026-10-25)
- Reworked the reports page into a responsive analytics workspace with sales KPIs, 30-day revenue bars, client lifecycle metrics, connection diagnostics, and a transaction ledger.
- Added a manual sales/refund ledger with amount, date, client, admin, panel, payment method and note fields; filtered views and CSV export.
- Revenue calculations use explicitly recorded transactions only; refunds reduce net revenue. Existing client creation is not treated as proof of payment.
- Added owner-only transaction creation and voiding (voided rows remain in the database for auditability), input validation, audit events, and date/admin/panel filters.
- Added indexes for transaction date and client lookups; table is created automatically for existing installations.

## v13 — Bulk traffic purchasing
- Added per-GB wholesale price setting for the owner.
- Added administrator purchase requests with required image/PDF receipt, a stored price snapshot, and status history.
- Sends order details and the receipt to the configured Telegram chat with inline approve/reject actions.
- Owner approval credits the admin's volume quota and records the payment in the sales ledger; rejection keeps an audit trail.
- Added receipt access with role checks and file size/type/signature validation.
- Telegram inline callbacks are optional: set `BULK_TRAFFIC_WEBHOOK=1` and `PUBLIC_URL` only when this panel owns the bot webhook. This calls Telegram `setWebhook` and must not be enabled for a bot whose webhook belongs to another sales-bot service.


## v16.1 — per-admin Sanaei client groups
- Added migration 3: `panel_admin_groups` mapping per admin and panel, plus `clients.group_name`; existing admin-owned clients are backfilled using their current admin username.
- New admins and newly added panels receive per-panel group mappings automatically.
- Clients created by an authenticated admin are assigned the native 3x-ui/Sanaei client `group` property equal to that admin's username. The server ignores any group value supplied by the browser.
- Client edits preserve/enforce the owner admin's group. Admin username changes mark mappings pending and update local client metadata.
- Added Owner-only `GET /api/admin-groups` and `POST /api/admin-groups/sync` for status inspection and applying groups to existing admin-owned clients.
- Admin deletion is blocked while owned clients remain, preventing orphaning and accidental group loss.
- Important API limitation: this integration uses the native client `group` field already recognized by this codebase. It does not call a separate remote group CRUD endpoint; Sanaei exposes the group through clients, so the remote group becomes visible when a client is assigned that group. No separate remote group ID exists in this API path.

## 16.2 — traffic-credit accounting and portable backup

- Admin volume now represents remaining prepaid traffic credit; client creation no longer consumes the client's full configured traffic cap.
- Added periodic 3x-ui cumulative upload/download delta billing, reset-aware counters, immutable usage ledger, zero-floor credit protection, and admin usage summary API.
- Added owner-only client assignment, ownership history, and admin-filterable client listing APIs.
- Backup v4 now captures every application SQLite table and bulk-order receipt files; restore validates version/table names, makes a safety copy, and restores transactionally.
- Restore portability requires preserving the original `SECRET_KEY` so encrypted panel and Telegram credentials remain decryptable.

## v16.3 · Traffic workspace and client ownership controls
- Added owner-only responsible-administrator selection directly to the Edit Client dialog; ownership changes use the existing transfer endpoint and panel-group synchronization/history flow.
- Exposed the local `admin_id` in the client API response so edit forms and per-admin traffic reports can resolve ownership reliably.
- Reworked Reports into a traffic-focused dashboard with current cumulative usage, allocated quota, per-admin breakdown, and per-client usage details.
- Added an explicit historical-data availability notice: daily/monthly historical traffic is not fabricated because this release does not yet persist periodic usage snapshots.
- Added the Pearl light theme to the theme picker and quick theme cycle.


## Sanaei subscription ID and installer language
- Public `/s/` links prefer the upstream Sanaei/3x-ui `subId` for existing and new clients.
- Legacy random subscription tokens remain supported as a fallback when no upstream `subId` exists.
- Installer prompts and status messages are in English.


## UI refinement — Sanaei-inspired monitoring and reporting

- Redesigned the login surface with a dark navy grid, blue glow, centered card, and stronger field/button contrast.
- Reworked the Pearl theme into a readable white-and-blue palette with higher-contrast text, borders, cards, and inputs.
- Added compact server metric tiles for CPU, RAM, storage, swap (when the 3x-ui API supplies it), upload/download rates, and TCP/UDP sockets.
- Made Reports page data loading independent: a health-diagnostics or sales-ledger failure no longer prevents traffic reports from loading.
- The traffic report remains based on measured counter deltas stored in `admin_usage_ledger`; it does not fabricate historical data.


## Frontend runtime hotfix

- Precompiled the dashboard JSX; removed the in-browser Babel transformer.
- Added ordered React 18 / ReactDOM CDN fallbacks (cdnjs, jsDelivr, unpkg) with bounded timeouts.
- Replaced the indefinite initial loading state with a clear retry/error screen if all runtime mirrors fail.
- Removed the blocking dependency on Google Fonts; system font fallbacks are used.

## Sanaei-style monitoring and Pearl theme readability
- Rebuilt the server monitoring page around compact CPU/RAM/SWAP/storage cards and live SVG sparkline charts.
- Added rolling client-side samples for network throughput and TCP/UDP socket history (up to 60 samples while the monitoring page is open).
- Added uptime, server state, load average, and last-update summary row.
- Reworked the Pearl light theme into a white/blue palette and forced readable dark text on dashboard cards, metrics, navigation, and tables.
- Charts use actual values returned by `/api/monitoring`; no synthetic historical values are generated. History begins collecting after opening the monitoring page.

## 2026-11-20 — Persistent telemetry and curated themes
- Added migration 7: persistent `server_metrics_history` storage with a 90-day retention window and directional upload/download columns for new traffic ledger events.
- Host monitoring now stores real `psutil` samples every 10 seconds in SQLite and exposes an authenticated historical endpoint; the UI displays stored CPU, RAM, disk, and network trends alongside live host metrics.
- Traffic reports now include persisted upload/download byte splits for new events and grouped usage by client and administrator. Existing legacy events remain intact and their directional split is marked unavailable rather than fabricated.
- Reduced the visible theme selector to Premium White and Premium Black (purple accent), added primary-color swatches, retained compatibility with prior local theme values, and moved Clients above Admins.
- Validation: Python compile, inline JavaScript syntax check, and 16 migration/billing-policy/netguard tests passed. Flask-dependent API and live server/panel tests were not run because Flask and live panel credentials were unavailable in this build environment.


## Follow-up refinement — administrator traffic history and unified themes
- Traffic History now filters by administrator identity for owners; non-owner administrators are server-side restricted to their own usage ledger records. The history table identifies the administrator rather than presenting a panel selector.
- Restored the complete Theme personalization controls (Mode, Style, Base Color, Accent Color, Border Radius, backgrounds and effects) and retained exactly two main palette choices.
- Standardized Premium Black to charcoal/blue and Premium White to white/blue across cards, navigation, controls, ambient background, and charts. Accent choices remain optional global overrides and do not create page-specific color palettes.
- Improved Persian/English font fallbacks for consistent readability.

## 2026-11-25 UI and client operations patch
- Fixed mobile client list overflow: phone view uses stacked client cards and no horizontal scrolling; desktop table layout remains unchanged.
- Improved sidebar pin control visibility and styling across desktop/mobile.
- Added bulk coefficient action for selected local clients, with server-side validation and admin ownership checks.
- Added Bulk Add workflow for batch client creation (1–100) with quota, duration, inbound and coefficient inputs.
- Added coefficient column to the client list.

## 2026-11-26 — Panel Base Path / Port editing and post-restart navigation
- Added editable `Port` and `Base Path` fields to the existing 3x-ui panel edit dialog; values are prefilled from the saved panel URL.
- Changed URL normalization so an explicitly supplied Base Path replaces the old path (rather than appending to it), and an explicitly supplied port replaces the previous port.
- The Panels page continues to render its connection link from the refreshed saved `p.url`, so after a successful save the visible link points to the new host/port/Base Path.
- Improved Settings → Panel address → Save & restart: after the service restart, the browser polls the new private URI path and navigates to it once the app is serving HTML there. The current public origin, HTTPS scheme and external Nginx port are preserved.
- Reserved API/subscription paths cannot be selected as the private panel URI prefix.

## 2026-11-29 — Profit dashboard and data health clarity
- Treats a zero Toman/GB traffic cost as an intentional valid setting in the Profit & Cost page; the UI now explains that zero cost means profit equals net recorded sales.
- Keeps the saved zero visible instead of rendering the cost input as blank.
- Clarifies Data Health labels and explains the difference between service errors, mismatches to review, and informational notices.
- Describes unmatched panel traffic as a discrepancy that may have several causes instead of assuming deleted clients are always responsible.
- Informational Data Health notices no longer reduce the estimated score.

## 2026-11-29 — Finance migration compatibility fix
- Moved the operating-expenses schema migration to version 14. Version 13 may already be recorded by the earlier Stable Insight feature on existing installations; reusing that version could skip creation of `operating_expenses` and make the finance endpoints fail.
- Added a regression test for databases where migration 13 is already occupied by another feature.

## 2026-11-29 — Finance, sales and traffic-history UI refinement
- Added a dedicated Finance navigation icon so the Finance page no longer renders an empty icon slot.
- Restyled expense form labels, inputs, selects, focus states and expense cards to match the AMPanel theme instead of relying on browser-default controls.
- Reworked Traffic History summary cards to show measured bytes for the selected period (total, upload and download), replacing current client quota snapshots that were unrelated to the selected date range.
- Fixed owner-wide history details after panel-level polling starts: the table now includes actual 3x-ui inbound-counter deltas and panel names, while legacy client-ledger rows remain visible only before the panel-tracking cutover.
- Prevented misleading admin/client breakdowns from including post-cutover ledger entries that are not the source of the owner-wide panel total; the UI explains this attribution limit.
- Added responsive phone layouts for Volume Forecast, Profit & Cost, Sales Ledger and Finance, including stacked controls, compact KPI cards and usable horizontal scrolling for wide data tables.
- Validation: Python compilation, inline JavaScript syntax check, migration/billing tests and a SQLite traffic-ledger merge smoke test passed. Flask-dependent API tests could not run because Flask is not installed in the build environment.

## Clients table redesign
- Desktop clients table rebuilt to the 3x-ui style layout: Actions, Enabled, Online, Client (name + sub id), Group, Attached inbounds, Traffic bar, Speed, Remaining, Duration.
- Row tint for Ended (red) and Depleting (amber) clients; purple unlimited bars/pills; green/amber/gray traffic bars.
- Mobile card layout is unchanged. No backend/API changes (Speed shows live values only if the API sends `up_speed` / `down_speed` in B/s).

## In-panel dialogs
- All browser `confirm()` / `prompt()` popups replaced by the panel's own dialog (`amConfirm` / `amDialog`): client/admin/panel delete, bulk delete, bulk renew, IP limit, bulk coefficient, inbound edit, reset sub link, restore backup, API key revoke, domain delete, auto-cleanup, sales void, bulk-traffic review, role reset, panel update.
- Renew / IP limit / coefficient now use a single dialog with validated fields instead of prompt + confirm chains.
- Removed the status filter chip row (All / Online / Offline / Enabled / ...) above the clients table.


## Admin inbound propagation fix
- Modern 3x-ui clients now use the dedicated `/panel/api/clients/{email}/attach` and `/detach` endpoints to change inbound memberships.
- The previous `clients/update` call only edited the client record and could acknowledge success without changing inbound membership.
- Existing post-write verification remains in place; failed attach/detach operations are surfaced as errors.
- Added focused tests for modern attach/detach calls and API failure handling.

## V14
- رفع خطای «همگام‌سازی ناقص» به‌خاطر اینباندهای خاموش مخفی، تلاش مجدد خودکار، و اصلاح فیلتر /api/inbounds (docs/ADMIN_INBOUND_DISABLED_FIX_V14_FA.md)


### Fix 11 — PasarGuard idempotency and continuous multi-panel reconciliation
- Handle duplicate PasarGuard user creation (HTTP 400/409) by adopting and updating the existing remote user.
- Paginate PasarGuard user listings using offset/limit and total.
- Run background panel sync continuously by default after first dashboard access; configure `AMPANEL_SYNC_IDLE_STOP` to opt into idle shutdown.
- Reconcile panel deletions per binding and preserve the AMPanel user when another healthy panel binding remains.
- Retry and verify multi-inbound 3x-ui membership convergence up to three rounds.

## 2026-12-10 — Fix15: inbound attach compatibility and user distribution audit
- For modern 3x-ui attach responses that return HTTP 200 but API-level `success=false` with `inbound N: record not found`, try the legacy `inbounds/addClient` route using the existing remote client payload; success is accepted only after fresh live membership read-back verifies the requested inbound.
- The 3x-ui admin inbound synchronizer now skips PasarGuard panels because their resources are groups, handled by the separate admin-groups workflow.
- Added owner-only read-only `/api/panels/reconcile-preview` comparing AMPanel primary/binding rows against live remote users per panel, including missing remote users, untracked remote users, orphan bindings, binding errors, and cross-panel duplicate usernames. It does not mutate data.
- Added a user-distribution audit panel in the Panels page.
- ZIP updater now publishes explicit progress percentages; installation log entries animate as completed/current/failed steps, including the health-check phase.
