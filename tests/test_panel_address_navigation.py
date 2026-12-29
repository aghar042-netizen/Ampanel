import os
import sys
import tempfile
import unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123",
                  SECRET_KEY="k" * 48, DB_PATH=os.path.join(_TMP.name, "panel-address.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import subdomain as sd  # noqa: E402

OWNER = {"username": "owner", "password": "test-owner-password-123"}


def login(client):
    return client.post("/api/login", json=OWNER)


class PanelAddressNavigation(unittest.TestCase):
    def setUp(self):
        self.client = xp.app.test_client()
        self.assertEqual(login(self.client).status_code, 200)

    def test_new_base_path_is_used_and_old_path_is_rejected(self):
        with mock.patch.dict(os.environ, {"PANEL_URI_PATH": "/new-private-path/"}):
            self.assertEqual(self.client.get("/new-private-path/").status_code, 200)
            self.assertEqual(self.client.get("/new-private-path/clients").status_code, 200)
            self.assertEqual(self.client.get("/old-private-path/").status_code, 404)

    def test_subscription_routes_remain_available_outside_panel_prefix(self):
        with mock.patch.dict(os.environ, {"PANEL_URI_PATH": "/new-private-path/"}):
            for route in ("/s/" + sd.PROBE_TOKEN, "/sub/" + sd.PROBE_TOKEN):
                response = self.client.get(route)
                self.assertEqual(response.status_code, 200, route)
                self.assertEqual(response.get_data(as_text=True), sd.PROBE_ANSWER)


    def test_client_side_pages_are_available_on_direct_navigation(self):
        for route in ("/clients", "/monitoring", "/settings", "/sales"):
            response = self.client.get(route)
            self.assertEqual(response.status_code, 200, route)
            self.assertIn("static/css/panel.css", response.get_data(as_text=True))

    def test_deep_page_refresh_keeps_authenticated_session(self):
        response = self.client.get("/clients")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/me").status_code, 200)

    def test_frontend_has_history_navigation_and_external_assets(self):
        source = open(os.path.join(xp.HERE, "index.html"), encoding="utf-8").read()
        script = open(os.path.join(xp.HERE, "static", "js", "panel-app.js"), encoding="utf-8").read()
        self.assertIn('static/js/panel-app.js', source)
        self.assertIn('window.history.pushState', script)
        self.assertIn("window.addEventListener('popstate'", script)

    def test_reserved_paths_cannot_be_used_as_panel_base_path(self):
        for path in ("/api/", "/s/", "/sub/", "/raw/"):
            response = self.client.post("/api/panel-address", json={"listen_port": 8080, "uri_path": path})
            self.assertEqual(response.status_code, 400, path)
            self.assertIn("رزرو", response.get_json()["error"])

    def test_panel_url_base_path_and_port_are_replaced_not_appended(self):
        self.assertEqual(
            xp.norm_url("https://node.example:2053/old-prefix", "2087", "/new-prefix"),
            "https://node.example:2087/new-prefix",
        )
        self.assertEqual(
            xp.norm_url("https://node.example/old-prefix", None, "/new-prefix"),
            "https://node.example/new-prefix",
        )

    def test_frontend_waits_for_new_path_then_replaces_current_url(self):
        source = open(os.path.join(xp.HERE, "static", "js", "panel-app.js"), encoding="utf-8").read()
        self.assertIn("r.panel_url_path || panelAddrForm.uri_path", source)
        self.assertIn("waitForNewAddress", source)
        self.assertIn("window.location.replace(nextUrl)", source)
        self.assertIn("cache: 'no-store'", source)
        self.assertIn("initial.base_path = u.pathname", source)
        self.assertIn("field('base_path', t('basePath')", source)


if __name__ == "__main__":
    unittest.main()
