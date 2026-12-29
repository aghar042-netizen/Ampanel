# AMPanel multiplier and credit-billing implementation status

## Changes made

- Added additive migration 10 for administrator custom-client-multiplier permission, credit deduction mode, and a per-client multiplier-override marker. Existing migration backups and forward-only migration behavior are retained.
- Enforced the 1–100 range for administrator and client multipliers in the relevant create/edit API paths.
- Added server-side custom multiplier permission checks for administrator client creation and editing; the frontend hides the field when the permission is not granted and omits it from requests.
- Added integer-byte quota conversion using `Decimal`, and changed the client create/update payload paths to send the requested quota divided by the effective multiplier to 3x-ui while retaining the requested GB value in SQLite.
- Changed usage billing to apply one effective client multiplier rather than multiplying the client and administrator coefficients together.
- Added administrator UI controls for the custom multiplier permission and the two credit-mode values.

## Verification performed

- `python -m py_compile app.py migrations.py usage_billing.py` — passed.
- `python -m unittest tests.test_migrations tests.test_usage_billing_policy tests.test_netguard -v` — 16 tests passed.
- Extracted the JavaScript from `index.html` and ran `node --check` — passed.
- Attempted the complete existing test suite. Four test modules could not import `app.py` because Flask is not installed in the execution environment (`ModuleNotFoundError: No module named 'flask'`). One migration expectation was updated for migration 10; the focused migration suite passes after that update.

## Important outstanding work — not production-complete

The supplied specification is broader than the verified changes above. In particular:

- `credit_mode` is persisted and exposed in the administrator form, but **creation-based credit reservation/deduction, atomic overspend prevention, remote-failure refunds, edit-delta billing, and deletion refund idempotency have not been implemented**.
- Usage-based billing continues to use the existing usage ledger, but the requested full credit-mode separation and over-limit/refund policy have not been completed or regression-tested.
- Changing an administrator's default multiplier does not yet proactively recalculate and synchronize all inherited clients' remote quotas.
- The requested ten end-to-end business scenarios, authorization matrix, 3x-ui payload fixtures, and Telegram/API compatibility checks have not all been executed.
- No live 3x-ui server was available, so remote payload behavior is code-reviewed but not integration-verified.

Do not deploy this build as satisfying the complete specification until the outstanding items are implemented and tested.


## UI and server-manager polish (2026-11-24)

- Centered the subscription modal actions (Open subscription page, Copy, and Generate new link) in a responsive action group.
- Added consistent button elevation, hover/active transitions, and card/box shadows, with reduced-motion support.
- Hardened the update workflow: every update now creates a timestamped full `/opt/ampanel` backup under `/var/backups/ampanel` before changing files; the backup is retained and is not removed by the update.
- Added automatic rollback from that backup if file synchronization, dependency installation, restart, or the post-update health check fails.
- Kept the global `/usr/local/bin/ampanel` launcher and English installer prompts. The launcher runs the manager from any working directory.
- Removed a duplicate ZIP-open operation in the archive validation helper.
- `PUBLIC_URL` is configured as `https://<domain>` at install time; Nginx forwards the original host/protocol and Certbot configures HTTPS/redirects. Subscription URL generation already prefers a verified active SSL domain and otherwise falls back to `PUBLIC_URL`.

### Verification for this revision

- `bash -n install.sh`: passed.
- Python compile checks for `app.py`, `migrations.py`, `usage_billing.py`, and `panelsync.py`: passed.
- Subscription action wrapper and CSS patch markers: passed.
- Live Certbot issuance, DNS routing, update/rollback on a production server, and browser-level visual testing were not run in this environment.


## ShopVPN 3X-UI compatibility layer (2026-11-24)

- Added `/compat/<panel_id>/panel/api/...` endpoints so ShopVPN's existing `ThreeXUIProvider` can talk to AMPanel without patching ShopVPN files.
- Compatibility routes require an enabled AMPanel API token (`xpt_...`); the legacy `BOT_API_KEY` is intentionally not accepted on the compatibility prefix. Unknown compatibility paths are rejected before dispatch.
- Mapped create/delete/update/traffic/online/inbound/reset-traffic operations to AMPanel's existing panel and client logic. Subscription IDs supplied by ShopVPN are preserved so its configured subscription base URL can resolve to AMPanel's `/s/<subId>` endpoint.
- Added compatibility setup instructions to `BOT_API.md`.
- Legacy remote 3X-UI panels are limited to one selected inbound in this integration; backup/restore, rename, and credential-revocation operations are intentionally not exposed.
- Verification: Python syntax compilation passed. Full Flask request tests and live ShopVPN-to-AMPanel/3X-UI purchase-renewal tests were not run because Flask and other runtime dependencies are not installed in this execution environment and package download is unavailable. Do not treat this as live-integration verified.
