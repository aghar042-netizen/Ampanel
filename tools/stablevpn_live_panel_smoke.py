#!/usr/bin/env python3
"""Explicit, staging-only smoke test for one real AMPanel panel provider.

Run on the AMPanel host with its normal DB_PATH/SECRET_KEY environment:
  STABLEVPN_LIVE_TEST=1 STABLEVPN_TEST_PANEL_ID=12 \
  STABLEVPN_TEST_RESOURCE_ID=4 python tools/stablevpn_live_panel_smoke.py

The panel's AMPanel name must contain "staging" or "test". The script creates
one uniquely named temporary remote client, verifies create/update, then deletes
it in a finally block. It never prints panel credentials or tokens.
"""
import json
import os
import sys
import time
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main():
    if os.environ.get("STABLEVPN_LIVE_TEST") != "1":
        raise SystemExit("Refusing to run: set STABLEVPN_LIVE_TEST=1 explicitly.")
    try:
        panel_id = int(os.environ["STABLEVPN_TEST_PANEL_ID"])
        resource_id = int(os.environ["STABLEVPN_TEST_RESOURCE_ID"])
    except (KeyError, ValueError):
        raise SystemExit("Set STABLEVPN_TEST_PANEL_ID and STABLEVPN_TEST_RESOURCE_ID to numeric staging values.")

    import app as xp

    panel = xp.panel_row(panel_id)
    if not panel:
        raise SystemExit(f"AMPanel panel {panel_id} was not found.")
    panel_name = str(panel.get("name") or "")
    if not any(marker in panel_name.casefold() for marker in ("staging", "test")):
        raise SystemExit("Refusing to touch this panel: its AMPanel name must contain 'staging' or 'test'.")

    ptype = str(panel.get("ptype") or "xui").strip().lower()
    if ptype not in ("xui", "pasarguard"):
        raise SystemExit(f"Unsupported provider type: {ptype}")
    rtype = "group" if ptype == "pasarguard" else "inbound"
    provider = xp.PM.provider(panel_id)
    resources, _ = provider.list_resources(fresh=True)
    resource = next((r for r in resources if str(r.get("rid")) == str(resource_id)
                     and r.get("rtype") == rtype and r.get("enabled", True)), None)
    if not resource:
        raise SystemExit(f"Enabled {rtype} resource {resource_id} was not found on the selected panel.")

    username = "svpn-smoke-" + uuid.uuid4().hex[:12]
    quota_a, quota_b = 64 * 1024 ** 2, 96 * 1024 ** 2
    expiry_a = int((time.time() + 15 * 60) * 1000)
    expiry_b = int((time.time() + 25 * 60) * 1000)
    created = False
    report = {"panel_id": panel_id, "panel_name": panel_name, "provider": ptype,
              "resource_type": rtype, "resource_id": resource_id, "username": username}

    def fresh_user():
        if ptype == "xui":
            xp.CLC.pop(panel_id, None)
        users = provider.panel_usage_summary(fresh=True)
        return users.get(username)

    try:
        # Mark before the request: the remote may accept creation and the client
        # may time out before receiving the response. The unique name makes a
        # best-effort cleanup safe even in that ambiguous case.
        created = True
        created_row = provider.create_user(username=username, quota_bytes=quota_a,
                                           expire_ms=expiry_a, group_ids=[resource_id],
                                           status="active", note="Temporary StableVPN staging smoke test")
        created = True
        remote_id = str((created_row or {}).get("remote_id") or "")
        current = fresh_user()
        if not current or int(current.get("total") or 0) != quota_a:
            raise RuntimeError("Create verification failed: remote quota does not match.")
        report["create"] = "passed"

        provider.update_user(username, remote_id, quota_bytes=quota_b,
                             expire_ms=expiry_b, status="active", group_ids=[resource_id])
        updated = fresh_user()
        if not updated or int(updated.get("total") or 0) != quota_b:
            raise RuntimeError("Update verification failed: remote quota does not match.")
        if abs(int(updated.get("expire_ms") or 0) - expiry_b) > 2000:
            raise RuntimeError("Update verification failed: remote expiry does not match.")
        report["update"] = "passed"

        provider.delete_user(username, remote_id)
        deleted = fresh_user()
        if deleted is not None:
            raise RuntimeError("Delete verification failed: remote user is still present.")
        created = False
        report["delete"] = "passed"
        print(json.dumps(report, ensure_ascii=False, indent=2))
    finally:
        if created:
            try:
                leftover = fresh_user()
                if leftover is not None:
                    provider.delete_user(username, remote_id if "remote_id" in locals() else "")
                report["cleanup"] = "removed" if leftover is not None else "not_present"
            except Exception as exc:
                report["cleanup"] = "failed"
                report["cleanup_error"] = type(exc).__name__
                print(json.dumps(report, ensure_ascii=False, indent=2), file=sys.stderr)


if __name__ == "__main__":
    main()
