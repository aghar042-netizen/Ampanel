# Single Client Coefficient Fix

- Fixed `PUT /api/clients/<email>` so single-client edits apply the coefficient to the real 3x-ui quota.
- Formula: `effective quota = base volume / coefficient` (zero base volume remains unlimited).
- The stored `clients.volume` remains the base/original volume and `clients.coef` stores the selected coefficient.
- After pushing the quota, the API clears panel caches and re-reads the client from the owning panel. The request fails if the panel does not report the exact requested byte quota.
- The response now includes `effective_volume` for the applied quota.

Validation:
- `python -m py_compile app.py`: passed.
- Unit test discovery: 16 tests passed; 4 test modules could not import because Flask is not installed in this build environment. No live 3x-ui panel was available, so real-panel verification remains to be performed after deployment.
