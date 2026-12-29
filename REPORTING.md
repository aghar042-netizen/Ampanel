# Dashboard traffic data

The Reports page has been removed. The dashboard traffic chart continues to use `GET /api/reports`, which reads measured counter deltas from `admin_usage_ledger`; it does not generate synthetic or backfilled history. The first observation for a client is a baseline and is not retroactively billed or reported.

The endpoint accepts optional `from` and `to` query parameters in `YYYY-MM-DD` format, uses server-local dates, and rejects invalid or reversed ranges and ranges longer than 366 days. Without a range it returns the last 30 days. The response includes `today`, `month`, selected-range `total`, `daily`, `by_admin`, and up to 500 latest `details`.

Inbound multiplier settings and calculations are retired. New usage is recorded at 1:1.
