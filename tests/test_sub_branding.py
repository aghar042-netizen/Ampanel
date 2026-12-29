import json, os, sys, tempfile, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import subbranding  # noqa: E402
import app as xp  # noqa: E402

OWNER = {"username": "owner", "password": "test-owner-password-123"}
ENV = dict(brand="EnvBrand", support="https://env.example/s", telegram="https://t.me/env")
KEYS = ("sub_brand", "sub_support_url", "sub_telegram_url", "sub_footer", "sub_show_qr", "sub_palette")


def post(c, url, body=None):
    return c.post(url, data=json.dumps(body or {}), content_type="application/json")


class ModuleTests(unittest.TestCase):
    def test_env_fallback_and_override(self):
        r = subbranding.resolve(lambda k, d="": "", ENV)
        self.assertEqual((r["brand"], r["support"], r["telegram"], r["footer"], r["show_qr"]),
                         ("EnvBrand", "https://env.example/s", "https://t.me/env", "", True))
        st = {"sub_brand": "Mine", "sub_telegram_url": "tg://resolve?domain=x", "sub_show_qr": "0", "sub_footer": "hi"}
        r = subbranding.resolve(lambda k, d="": st.get(k, d), ENV)
        self.assertEqual((r["brand"], r["support"], r["telegram"], r["footer"], r["show_qr"]),
                         ("Mine", "https://env.example/s", "tg://resolve?domain=x", "hi", False))

    def test_validation(self):
        for bad in ("javascript:alert(1)", "ftp://x", "just text", "https://"):
            self.assertIsNotNone(subbranding.parse({"support_url": bad})[1], bad)
        self.assertIsNotNone(subbranding.parse({"brand": "x" * 81})[1])
        out, err = subbranding.parse({"telegram_url": "t.me/chan", "show_qr": False})
        self.assertIsNone(err)
        self.assertEqual(out, {"sub_telegram_url": "https://t.me/chan", "sub_show_qr": "0"})
        self.assertEqual(subbranding.parse({})[0], {})            # missing keys are untouched

    def test_palette(self):
        self.assertEqual(subbranding.parse({"palette": "Ocean"})[0], {"sub_palette": "ocean"})
        self.assertEqual(subbranding.parse({"palette": ""})[0], {"sub_palette": "default"})
        self.assertIsNotNone(subbranding.parse({"palette": "neon"})[1])
        self.assertEqual(subbranding.resolve(lambda k, d="": "bogus" if k == "sub_palette" else "", ENV)["palette"], "default")


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.c = xp.app.test_client()
        self.assertEqual(post(self.c, "/api/login", OWNER).status_code, 200)
        xp._setting_set({k: "" for k in KEYS})

    def test_save_and_read_back(self):
        r = post(self.c, "/api/sub-settings", dict(brand="My VPN", support_url="https://s.example", telegram_url="",
                                                   footer="line1\nline2", show_qr=False))
        self.assertEqual(r.status_code, 200, r.get_json())
        v = self.c.get("/api/sub-settings").get_json()
        self.assertEqual((v["brand"], v["support_url"], v["footer"], v["show_qr"]),
                         ("My VPN", "https://s.example", "line1\nline2", False))
        self.assertIn("brand", v["env_defaults"])
        self.assertTrue(v["defaults"]["show_qr"])

    def test_invalid_url_rejected_and_nothing_saved(self):
        r = post(self.c, "/api/sub-settings", dict(brand="Nope", support_url="javascript:x"))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.c.get("/api/sub-settings").get_json()["brand"], "")

    def test_partial_payload_keeps_other_values(self):
        post(self.c, "/api/sub-settings", dict(brand="Keep"))
        post(self.c, "/api/sub-settings", dict(footer="f"))
        v = self.c.get("/api/sub-settings").get_json()
        self.assertEqual((v["brand"], v["footer"]), ("Keep", "f"))


    def test_palette_save_read_and_reject(self):
        self.assertEqual(self.c.get("/api/sub-settings").get_json()["palette"], "default")
        self.assertEqual(post(self.c, "/api/sub-settings", dict(palette="sunset")).status_code, 200)
        self.assertEqual(self.c.get("/api/sub-settings").get_json()["palette"], "sunset")
        self.assertEqual(post(self.c, "/api/sub-settings", dict(palette="neon")).status_code, 400)
        self.assertEqual(self.c.get("/api/sub-settings").get_json()["palette"], "sunset")


if __name__ == "__main__":
    unittest.main()
