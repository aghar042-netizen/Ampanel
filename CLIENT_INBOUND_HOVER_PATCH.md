# Client row, bulk inbound and theme hover patch

- Bulk inbound editor now fetches the inbound list for every panel represented by the selected clients.
- Inbounds are grouped by panel and selected independently, so IDs from one panel are never incorrectly applied to another panel.
- Add, remove and replace actions are submitted per panel through the existing verified bulk-inbound endpoint.
- Clicking a client row opens that client's edit dialog. Clicks on buttons, inputs, labels and selects are excluded so existing controls keep their behavior.
- Dashboard cards and interactive surfaces use the active `--accent` theme color for hover glow and focus effects.

Validation: JavaScript syntax check passed with `node --check`; Python syntax check passed with `py_compile`. Pytest API tests could not be collected because Flask is not installed in this environment.
