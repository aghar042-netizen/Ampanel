# Admin credit automatic client disable/enable

When an admin/reseller's prepaid credit reaches zero, AMPanel now attempts to disable that admin's existing clients on every panel where each client is bound. Each successful panel-level disable is recorded in `admin_credit_disabled_clients` so that a later credit top-up only re-enables clients disabled by this mechanism; clients manually disabled for another reason are not selected for automatic restoration.

Reconciliation runs after usage polling and immediately after owner credit adjustments or approved bulk-credit purchases. Failed remote panel operations are logged and retried on subsequent polling cycles. The implementation uses the provider abstraction, covering both 3x-ui and PasarGuard.

The client quota is still not reserved from admin credit at creation. Actual measured traffic is billed first; once the remaining admin credit reaches zero, the disable reconciliation runs. A positive balance after top-up triggers re-enabling of the tracked clients.

Validation: Python syntax compilation passed. The pytest suite could not be executed in this environment because Flask is not installed (`ModuleNotFoundError: flask`). Run the tests and a staging integration check in the server's virtual environment before production deployment.
