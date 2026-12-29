# Clients UI/UX patch report — 2026-11-25

## Changes applied
- Removed the panel connection/status strip from the Clients page only; retained the existing client-load error/retry notice and all panel status data elsewhere.
- Moved the Clients `More` / `Add Bulk` menu into the Clients title row so it stays adjacent to the heading on desktop and mobile.
- Made the filter control compact and added the requested sort choices (oldest/newest, recently updated/online, email A→Z/Z→A, most traffic, highest remaining) while retaining existing client filters.
- Added selected-row visual treatment and responsive client-card layout overrides, retaining the existing table data/actions.
- Made the filtered Select All checkbox visible in the mobile card layout and retained its indeterminate behavior and filtered-list scope.
- Moved the language toggle from Sidebar Bottom into the global Header; retained its existing language state and RTL/LTR behavior.
- Kept the existing Pin toggle behavior and persisted sidebar collapsed/pinned preference; normalized its button semantics and SVG hit behavior.
- No Backend/API/database code was changed in this UI-focused patch.

## Checks
- `node --check` on the inline application JavaScript: PASS.
- Python `compileall` for app.py and supporting Python modules: PASS.
- Full pytest suite: BLOCKED at collection because Flask is not installed in this execution environment (`ModuleNotFoundError: flask`).
- Browser visual testing at mobile/desktop breakpoints: NOT RUN (no browser runtime available).
- Live API/database/Pin persistence integration: NOT RUN.

## Notes
Sort modes use available client fields (`created`, `updated`/`updated_at`/`modified`, `last_online`/`online_at`/`last_seen`, `used`, `volume`). If a backend does not provide a timestamp field, the comparator treats it as zero; no fake values are introduced.
