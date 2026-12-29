AMPanel fix20 audit patch

Changes:
- Manual "Merge all panels" no longer enables mp_auto_merge. Automatic merging remains controlled by its own existing setting.
- A merge request is rejected with HTTP 409 while another merge is running; it no longer silently queues a second full merge.
- The merge endpoint returns HTTP 202 when a new job is accepted.
- Merge status reads are copied while holding the merge lock.
- If the worker thread cannot be started, the running flag is reset.

Validation performed:
- app.py Python syntax compilation passed.
- static/js/panel-app.js Node syntax check passed.
- Full pytest suite was not run: Flask and the other runtime requirements are not installed in the audit environment.
- Live 3x-ui/Pasarguard, database, concurrency and browser tests remain required.
