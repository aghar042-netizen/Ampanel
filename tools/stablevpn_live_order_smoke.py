#!/usr/bin/env python3
"""End-to-end StableVPN order smoke test against one real AMPanel staging panel.

Run on the AMPanel host after loading the same environment as the panel service:
  STABLEVPN_LIVE_TEST=1 STABLEVPN_TEST_PANEL_ID=12 \
  STABLEVPN_TEST_RESOURCE_ID=4 python tools/stablevpn_live_order_smoke.py

The panel's AMPanel name must contain "staging" or "test". The script registers
a temporary customer, creates a tiny plan, submits dummy JPEG receipts, approves
a new order and a renewal, checks the public subscription URL, verifies remote
quota/expiry, then deletes the temporary remote user and all test rows/files.
It never prints credentials, access tokens, or refresh tokens.
"""
import io
import json
import os
import secrets
import sys
import time
import uuid
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

API = "/api/stablevpn/v1"
ADMIN = "/api/stablevpn/admin"
GB = 1024 ** 3


def main():
    if os.environ.get("STABLEVPN_LIVE_TEST") != "1":
        raise SystemExit("Refusing to run: set STABLEVPN_LIVE_TEST=1 explicitly.")
    try:
        panel_id = int(os.environ["STABLEVPN_TEST_PANEL_ID"])
        resource_id = int(os.environ["STABLEVPN_TEST_RESOURCE_ID"])
    except (KeyError, ValueError):
        raise SystemExit("Set STABLEVPN_TEST_PANEL_ID and STABLEVPN_TEST_RESOURCE_ID to numeric staging values.")
    owner_name = os.environ.get("OWNER_USER", "").strip()
    owner_password = os.environ.get("OWNER_PASS", "")
    if not owner_name or not owner_password:
        raise SystemExit("Load the AMPanel service environment first (OWNER_USER and OWNER_PASS are required).")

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

    tag = uuid.uuid4().hex[:10]
    customer_name = "svpn-smoke-" + tag
    customer_password = secrets.token_urlsafe(18)
    plan_title = "StableVPN live smoke " + tag
    plan_id = order_id = customer_id = None
    email = ""
    created_remote = False
    report = {"panel_id": panel_id, "panel_name": panel_name, "provider": ptype,
              "resource_type": rtype, "resource_id": resource_id, "checks": []}

    owner = xp.app.test_client()
    customer = xp.app.test_client()
    login = owner.post("/api/login", json={"username": owner_name, "password": owner_password})
    if login.status_code != 200:
        raise SystemExit("Owner login failed; run this script with the AMPanel service environment.")

    try:
        saved = owner.post(ADMIN + "/plans", json={
            "title": plan_title, "description": "Temporary staging smoke test",
            "price": 1, "gb": 0.05, "days": 1, "kind": "both",
            "panel_id": panel_id, "inbound": resource_id, "active": 1, "sort": 999999
        })
        if saved.status_code != 200:
            raise RuntimeError("Could not create temporary plan: " + str(saved.get_json()))
        with xp.db() as c:
            plan_id = c.execute("SELECT id FROM svpn_plans WHERE title=?", (plan_title,)).fetchone()["id"]

        registered = customer.post(API + "/register", json={
            "username": customer_name, "password": customer_password
        })
        if registered.status_code != 201:
            raise RuntimeError("Temporary customer registration failed: " + str(registered.get_json()))
        auth = {"Authorization": "Bearer " + registered.get_json()["token"]}

        def place_order(key, suffix):
            response = customer.post(API + "/orders",
                headers={**auth, "Idempotency-Key": key},
                data={"plan_id": str(plan_id),
                      "receipt": (io.BytesIO(b"\xff\xd8\xff" + suffix.encode("ascii")), "smoke.jpg")})
            if response.status_code not in (200, 201):
                raise RuntimeError("Temporary order submission failed: " + str(response.get_json()))
            return int(response.get_json()["id"])

        order_id = place_order("live-new-" + tag, "A")
        approved = owner.post(f"{ADMIN}/orders/{order_id}/approve", json={})
        if approved.status_code != 200:
            raise RuntimeError("New-order provisioning failed: " + str(approved.get_json()))
        report["checks"].append("new_order_provisioning")

        with xp.db() as c:
            customer_id = c.execute("SELECT id FROM svpn_users WHERE username=?", (customer_name,)).fetchone()["id"]
            sub = c.execute("SELECT client FROM svpn_subscriptions WHERE uid=?", (customer_id,)).fetchone()
            email = sub["client"] if sub else ""
        if not email:
            raise RuntimeError("AMPanel did not persist the customer subscription mapping.")

        def fresh_remote():
            if ptype == "xui":
                xp.CLC.pop(panel_id, None)
            return provider.panel_usage_summary(fresh=True).get(email)

        remote = fresh_remote()
        if not remote or abs(int(remote.get("total") or 0) - int(0.05 * GB)) > 1024 ** 2:
            raise RuntimeError("Remote panel quota after new order does not match the purchased plan.")
        created_remote = True

        subscription = customer.get(API + "/me/subscription", headers=auth)
        if subscription.status_code != 200:
            raise RuntimeError("Customer subscription endpoint failed.")
        sub_data = subscription.get_json() or {}
        link = str(sub_data.get("link") or "")
        if not link or float(sub_data.get("volume") or 0) < 0.049:
            raise RuntimeError("Customer subscription link or purchased volume is missing.")
        parsed = urlparse(link)
        public_sub = customer.get(parsed.path + (("?" + parsed.query) if parsed.query else ""))
        if public_sub.status_code != 200 or not public_sub.data:
            raise RuntimeError("Public subscription URL did not return usable content.")
        report["checks"].append("subscription_link")

        first_expiry = int(sub_data.get("expiry") or 0)
        renew_id = place_order("live-renew-" + tag, "B")
        renewed = owner.post(f"{ADMIN}/orders/{renew_id}/approve", json={})
        if renewed.status_code != 200:
            raise RuntimeError("Renewal provisioning failed: " + str(renewed.get_json()))
        sub_after = customer.get(API + "/me/subscription", headers=auth).get_json() or {}
        remote_after = fresh_remote()
        if float(sub_after.get("volume") or 0) < 0.099:
            raise RuntimeError("AMPanel did not increase the local quota after renewal.")
        if not remote_after or abs(int(remote_after.get("total") or 0) - int(0.10 * GB)) > 1024 ** 2:
            raise RuntimeError("Remote quota after renewal does not match the new absolute target.")
        if int(sub_after.get("expiry") or 0) <= first_expiry:
            raise RuntimeError("AMPanel expiry did not advance after renewal.")
        if abs(int(remote_after.get("expire_ms") or 0) - int(sub_after["expiry"])) > 2000:
            raise RuntimeError("Remote panel expiry differs from AMPanel after renewal.")
        report["checks"].append("renewal_quota_and_expiry")

    finally:
        # Cleanup is deliberately remote-first. If remote deletion fails, retain
        # AMPanel's local mapping so an operator can still reconcile the client.
        if customer_id is None:
            try:
                with xp.db() as c:
                    row = c.execute("SELECT id FROM svpn_users WHERE username=?", (customer_name,)).fetchone()
                    customer_id = row["id"] if row else None
            except Exception:
                customer_id = None
        if not email and customer_id is not None:
            try:
                with xp.db() as c:
                    row = c.execute("SELECT client FROM svpn_subscriptions WHERE uid=?", (customer_id,)).fetchone()
                    if not row:
                        row = c.execute("SELECT client FROM svpn_orders WHERE uid=? AND COALESCE(client,'')<>'' ORDER BY id DESC LIMIT 1",
                                        (customer_id,)).fetchone()
                    email = row["client"] if row else ""
            except Exception:
                email = ""

        can_remove_local = not email
        if email:
            try:
                if ptype == "xui":
                    xp.CLC.pop(panel_id, None)
                remote_left = provider.panel_usage_summary(fresh=True).get(email)
                if remote_left:
                    provider.delete_user(email, str(remote_left.get("remote_id") or ""))
                if ptype == "xui":
                    xp.CLC.pop(panel_id, None)
                can_remove_local = provider.panel_usage_summary(fresh=True).get(email) is None
                if can_remove_local:
                    report["cleanup"] = "remote_user_removed"
                else:
                    report["cleanup"] = "remote_user_still_present"
            except Exception as exc:
                report["cleanup"] = "failed"
                report["cleanup_error"] = type(exc).__name__

        if can_remove_local:
            try:
                receipt_names = []
                with xp.db() as c:
                    if customer_id is not None:
                        receipt_names = [r["receipt"] for r in c.execute(
                            "SELECT receipt FROM svpn_orders WHERE uid=?", (customer_id,)).fetchall()]
                        c.execute("DELETE FROM svpn_subscriptions WHERE uid=?", (customer_id,))
                        c.execute("DELETE FROM svpn_orders WHERE uid=?", (customer_id,))
                        c.execute("DELETE FROM svpn_sessions WHERE uid=?", (customer_id,))
                        c.execute("DELETE FROM svpn_users WHERE id=?", (customer_id,))
                    if email:
                        c.execute("DELETE FROM client_resource_bindings WHERE email=? AND panel_id=?", (email, panel_id))
                        c.execute("DELETE FROM client_panel_bindings WHERE email=? AND panel_id=?", (email, panel_id))
                        c.execute("DELETE FROM clients WHERE email=? AND panel_id=?", (email, panel_id))
                    if plan_id is not None:
                        c.execute("DELETE FROM svpn_plans WHERE id=?", (plan_id,))
                receipt_dir = os.path.join(os.path.dirname(os.path.abspath(xp.DB)), "svpn_receipts")
                for name in receipt_names:
                    safe_name = os.path.basename(str(name or ""))
                    if safe_name and safe_name == name:
                        try:
                            os.remove(os.path.join(receipt_dir, safe_name))
                        except FileNotFoundError:
                            pass
                report["cleanup"] = report.get("cleanup") or "local_rows_removed"
            except Exception as exc:
                report["cleanup"] = "failed"
                report["cleanup_error"] = type(exc).__name__
        else:
            report["cleanup"] = "manual_reconciliation_required"

        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
