# Admin, coefficient and UI patch notes

## Admin password safety
- Editing an administrator never changes the password unless a non-empty new password is explicitly submitted.
- The edit form clears the password field every time it opens and uses `autocomplete=new-password` to avoid browser credential autofill.
- The API trims and validates an explicitly submitted password before hashing it; an omitted or blank password leaves the stored hash untouched.

## Administrator coefficient policy
- Owner can enable or disable `can_set_client_coef` when creating or editing an administrator.
- When disabled, an administrator's client creation/edit requests are forced to use that administrator's coefficient.
- When enabled, the administrator may set a per-client coefficient.
- The quota sent to 3x-ui is `requested_volume_gb / coefficient`; AMPanel retains the requested/base volume and the applied coefficient for accounting.
- Example: 10 GB / coefficient 2 = 5 GB sent to 3x-ui.

## UI
- Traffic history has clearer KPI cards, responsive filters, sticky table headers and CSV export of the currently filtered ledger rows.
- Top-up/deduction filters were removed because the current ledger only stores measured-usage events; the UI no longer advertises unsupported event types.
- Administrator and panel screens have refined cards, table spacing, hover states and mobile behavior.
- Settings flyout remains hover/focus accessible with animation. Separate Domain and SSL tabs are removed; subscription SSL setup/status remains available and backend installation/SSL routines are unchanged.

## Validation notes
- Python syntax compilation and JavaScript syntax parsing were run after the patch.
- The repository's standalone migration, netguard, usage-billing-policy and ZIP-updater tests are run separately.
- Full Flask/API integration tests require the project's Flask dependencies and a configured 3x-ui instance; they are not claimed as passed in this environment.
