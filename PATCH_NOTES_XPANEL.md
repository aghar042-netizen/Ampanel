# XPanel-compatible update notes

This package targets the existing deployment layout when `/opt/xpanel`, `/opt/xpanel/.env`, and `/etc/systemd/system/xpanel.service` are present. The updater uses `/opt/xpanel` and `xpanel.service`; it preserves `.env`, `panel.db*`, `uploads/`, `backups/`, and the existing Nginx vhost. It does not perform a fresh install.

Changes in this patch:
- Added owner-only Dashboard Advertisement settings: enable/disable, title, description, button text, destination URL, and image upload (PNG/JPEG/WEBP/GIF, maximum 3 MB). Settings and image data are stored in `app_settings`, so SQLite backups retain them.
- Dashboard now renders the configured advertisement instead of the disabled placeholder.
- Client edit now submits `admin_id`; the owner-only backend validates the destination admin, updates the native 3x-ui group, persists ownership for all linked client rows, and records `client_admin_history`.
- Renamed the navigation/page label to `Buy Traffic` / `خرید ترافیک`.

Validation performed in the build environment: Python byte-compilation, JavaScript syntax check, Bash syntax check, and ZIP integrity check. Full Flask API tests could not be run in this build environment because Flask is not installed here. Run the updater only after keeping the existing server backup.
