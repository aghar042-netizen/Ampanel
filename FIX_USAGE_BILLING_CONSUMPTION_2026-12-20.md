# Usage-based admin credit billing fix — 2026-12-20

## Intended behavior

Creating a client with a 10 GB quota does not immediately deduct 10 GB from the admin's prepaid credit. Credit is deducted only as the client's measured traffic increases in fresh 3x-ui snapshots.

Examples:
- 5 GB measured traffic at coefficient 1.0 deducts 5 GB.
- 2 GB measured traffic at coefficient 1.5 deducts 3 GB.

The existing ledger remains the source of truth. Deterministic per-client sequence keys and SQLite `BEGIN IMMEDIATE` transaction handling are retained to prevent duplicate deductions.

## Change

Existing clients belonging to an admin are now still billed against that admin's available credit when the admin account is disabled. Disabling an admin account must not silently bypass usage billing for already-created clients. The billing lookup therefore no longer filters the admin row by `active=1`.

## Regression coverage added

- 5 GB consumed from a 10 GB client quota deducts 5 GB from admin credit.
- Client coefficient is applied to measured traffic (2 GB × 1.5 = 3 GB billed).
- Existing clients still deduct credit when their admin account is disabled.

## Validation

Python syntax compilation passed for `app.py` and `tests/test_usage_accounting.py`.
The full pytest suite was not run in this build environment because Flask is not installed here. Run the tests in the server's project virtual environment before deployment.
