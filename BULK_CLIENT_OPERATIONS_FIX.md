# AMPanel – Bulk client operations

- Added a bulk inbound editor for selected clients with add, remove, and replace modes.
- Inbound changes are applied to each client's owning panel, validated against that panel's inbound list, and verified by reading the resulting associations back from 3x-ui.
- Added a bulk IP limit action. It updates the real panel's `limitIp` field for each selected client through the existing client update API.
- Kept the single-client "Start subscription after first use" option. The existing form sends `start_after_first_use`, and the backend stores a negative `expiryTime` (3x-ui first-use countdown convention).

## Validation

- `python -m py_compile app.py`: passed.
- Inline JavaScript syntax (`node --check` on extracted script): passed.
- Unit test discovery: 16 tests passed; 4 test modules could not import because Flask is not installed in this execution environment.
- No live 3x-ui panel was available, so inbound update API behavior and IP-limit changes were not verified against a production panel.
