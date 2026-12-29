"""System/monitoring routes — phase-1 exemplar of the blueprint decomposition.

`create_system_bp` receives the auth decorator, the local-metrics helper and
the shared logger from app.py at registration time, so this module never
imports app.py and cannot create a circular import.
"""
from flask import Blueprint, jsonify


def create_system_bp(auth, local_metrics, log):
    bp = Blueprint("system", __name__)

    @bp.get("/api/host-metrics")
    @auth()
    def host_metrics():
        """Authenticated local AMPanel host telemetry; never exposes credentials or environment data."""
        try:
            return jsonify(local_metrics())
        except Exception:
            log.exception("local host metrics failed")
            return jsonify(ok=False, source="local-host", health="unavailable",
                           error="دریافت معیارهای میزبان ناموفق بود"), 503

    return bp
