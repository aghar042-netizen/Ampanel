# Role & Permission Management

This release adds additive SQLite migration 8 and backend-enforced role permissions.

- `owner` remains the root identity from `OWNER_USER` / `OWNER_PASS`; it is not stored as a normal reseller account.
- `manager` and `admin` are account roles in `admins.role`.
- `role_permissions` stores independently editable role templates.
- `admins.permissions` stores an optional per-account override. `INHERIT` follows the role template and takes effect immediately; `NULL` is reserved for legacy accounts.
- The permission catalogue is generated from registered `/api/` routes and distinguishes read/create/edit/delete operations. New routes automatically appear in the catalogue.
- Backend middleware checks permissions on API requests. Existing owner-only endpoints also consult the same permission checker, except account/role administration endpoints which are always owner-only.
- Role and permission changes are owner-only. A manager/admin cannot grant themselves permissions or modify accounts/role templates.

## Upgrade notes

The app startup migration creates a pre-migration SQLite backup before applying migration 8. Existing accounts retain legacy behaviour until a role template is saved or an explicit per-account override is set. New accounts inherit their selected role template; until permissions are granted, they receive no API permissions.

## Nginx Host header

For HTTPS on a non-standard port, the reverse proxy must preserve the incoming Host including port:

```nginx
proxy_set_header Host $http_host;
```

The installer already writes this directive. For an existing installation, run `./fix-nginx-host.sh` as root. It creates a timestamped backup, tests the Nginx configuration, reloads only on success, and restores the backup on failure.
