# AMPanel patch QA report (2026-11-25)

## Applied
- Bulk Add inbound selector changed to a multi-select checklist with Select All / Clear All and visibly selected items.
- Bulk creation sends all selected inbound IDs in the `inbounds` array for every client request; coefficient is applied after creation and coefficient failures are shown per client.
- Bulk coefficient validation now rejects zero, negative, non-finite, and >1000 values. Backend deduplicates target client/panel pairs and keeps existing owner/admin permission checks.
- Clients select-all is scoped to the currently filtered list; it preserves selections outside the active filter when selecting/deselecting the filtered list and exposes indeterminate state.
- Selection state is pruned when clients disappear from loaded data. Individual checkbox toggles deduplicate selected IDs.
- Bulk coefficient action asks for a coefficient and confirmation showing selected-client count, reports updated/rejected count, then refreshes.
- More menu closes on outside pointer and Escape; mobile menu entry retains touch-friendly height.
- Login page has a final theme override for a transparent liquid-glass panel in dark/light themes.
- Pin icon path replaced with push-pin-like glyph path.
- Responsive overrides added for bulk inbound checklist, modal, More menu, login card and bulk action toolbar.

## Checks run
- `python3 -m py_compile app.py`: PASS.
- `node --check` on extracted inline script: PASS.
- ZIP listing/integrity check: PASS (after archive creation).

## Not run / limitations
- Pytest suite cannot collect because Flask is not installed in this execution environment (`ModuleNotFoundError: flask`).
- Browser/device layout tests could not be run: Playwright package exists, but Chromium is not installed. Thus widths 320–430px and desktop widths remain unverified in a real browser.
- Live 3x-ui API/DB integration and client creation were not run. Multi-inbound modern/legacy behavior remains dependent on the existing backend mode logic.
