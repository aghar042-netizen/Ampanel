"""Contract tests for the ShopVPN 3X-UI compatibility shim.

These tests mock the actual 3x-ui transport; they do not replace live integration tests.
"""
import os
import sys
import json
import time
import tempfile
import unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.update(
    OWNER_USER="owner",
    OWNER_PASS="compat-test-owner-password",
    SECRET_KEY="c" * 48,
    DB_PATH=os.path.join(_TMP.name, "compat.db"),
)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402


class ShopVPNCompatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.token = "xpt_shopvpn_compat_test_token_abcdefghijklmnopqrstuvwxyz"
        with xp.db() as db:
            db.execute(
                "INSERT INTO api_tokens(name,prefix,hash,created_at,enabled) VALUES(?,?,?,?,1)",
                ("shopvpn-compat-test", cls.token[:10], xp.hashlib.sha256(cls.token.encode()).hexdigest(), int(time.time())),
            )
        cls.client = xp.app.test_client()
        cls.headers = {"Authorization": "Bearer " + cls.token}

    def test_compat_routes_require_api_token(self):
        with mock.patch.object(xp, "panel_row", return_value={"id": 1}):
            response = xp.app.test_client().get("/compat/1/panel/api/inbounds/list")
        self.assertEqual(response.status_code, 401)

    def test_unknown_compat_route_is_rejected(self):
        response = self.client.get("/compat/1/panel/api/server/getDb", headers=self.headers)
        self.assertEqual(response.status_code, 404)

    def test_inbound_list_uses_selected_ampanel_panel(self):
        with mock.patch.object(xp, "panel_row", return_value={"id": 7}), \
             mock.patch.object(xp, "inbounds", return_value=[{"id": 11, "remark": "main", "protocol": "vless", "port": 443}]):
            response = self.client.get("/compat/7/panel/api/inbounds/list", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["success"])
        self.assertEqual(response.get_json()["obj"][0]["id"], 11)

    def test_create_maps_3xui_payload_to_ampanel_bot_api(self):
        now_ms = int(time.time() * 1000)
        client = {
            "email": "shop-user-100", "id": "00000000-0000-4000-8000-000000000001",
            "subId": "0123456789abcdef", "totalGB": 2 * xp.GB,
            "expiryTime": now_ms + 30 * 86400000, "enable": True, "limitIp": 2,
        }
        with mock.patch.object(xp, "panel_row", return_value={"id": 7}), \
             mock.patch.object(xp, "modern", return_value=True), \
             mock.patch.object(xp, "_compat_inner_api", return_value=(200, {"ok": 1, "email": client["email"]})) as inner:
            response = self.client.post(
                "/compat/7/panel/api/clients/add", headers=self.headers,
                data=json.dumps({"inboundIds": [11], "client": client}), content_type="application/json",
            )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertTrue(response.get_json()["success"])
        payload = inner.call_args.args[2]
        self.assertEqual(payload["name"], "shop-user-100")
        self.assertEqual(payload["panel"], 7)
        self.assertEqual(payload["inbounds"], [11])
        self.assertEqual(payload["volume"], 2)
        self.assertEqual(payload["uuid"], client["id"])
        self.assertEqual(payload["sub_id"], client["subId"])

    def test_update_maps_absolute_quota_and_expiry(self):
        now_ms = int(time.time() * 1000)
        with mock.patch.object(xp, "panel_row", return_value={"id": 7}), \
             mock.patch.object(xp, "_compat_inner_api", return_value=(200, {"ok": 1})) as inner:
            response = self.client.post(
                "/compat/7/panel/api/clients/update/shop-user-100", headers=self.headers,
                data=json.dumps({"totalGB": xp.GB * 5, "expiryTime": now_ms + 14 * 86400000, "enable": True}),
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(inner.call_args.args[0], "PUT")
        payload = inner.call_args.args[2]
        self.assertEqual(payload["panel"], 7)
        self.assertEqual(payload["volume"], 5)
        self.assertEqual(payload["expiry_at"], now_ms + 14 * 86400000)
        self.assertTrue(payload["enable"])


if __name__ == "__main__":
    unittest.main()
