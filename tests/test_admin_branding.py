import json, os, sys, tempfile, unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import subbranding_admin as sba  # noqa: E402

PASSWORD = "Admin-Password-123!"
OWNER_VALUES = dict(sub_brand="Owner VPN", sub_support_url="https://t.me/owner_help", sub_telegram_url="https://t.me/owner_ch")


def post(c, url, body=None):
    return c.post(url, data=json.dumps(body or {}), content_type="application/json")


class Base(unittest.TestCase):
    def setUp(self):
        xp.FAILS.clear()
        xp._SUB_LIMITER.reset()
        xp._setting_set(OWNER_VALUES)
        self.ids = {}
        with xp.db() as c:
            sba._table(c)
            c.execute("DELETE FROM admin_branding")
            c.execute("DELETE FROM admins")
            for name in ("alice", "bob"):
                self.ids[name] = c.execute("INSERT INTO admins(username,pw,active) VALUES(?,?,1)",
                                           (name, xp.generate_password_hash(PASSWORD))).lastrowid

    def as_admin(self, name):
        c = xp.app.test_client()
        self.assertEqual(post(c, "/api/login", dict(username=name, password=PASSWORD)).status_code, 200)
        return c

    def page(self, admin_id):
        """Branding that the rendered HTML subscription page receives for a client of `admin_id`."""
        row = dict(email="john", admin_id=admin_id)
        info = dict(email="john", sub_id="abc", volume=0.0, up=0, down=0, used=0.0, expiry=0, enable=True,
                    expired=False, exhausted=False, panel_ok=True, title="", announce="")
        with mock.patch.object(xp, "_sub_ctx", return_value=({"id": 1, "name": "P"}, [row])), \
                mock.patch.object(xp, "_sub_info", return_value=info), \
                mock.patch.object(xp, "_sub_links", return_value=[]), \
                mock.patch.object(xp, "online_emails", return_value=None), \
                mock.patch.object(xp, "_sub_template", return_value="/*__DATA__*/{}"):
            r = xp.app.test_client().get("/s/abc", headers={"Accept": "text/html", "User-Agent": "Mozilla/5.0"})
        self.assertEqual(r.status_code, 200)
        d = json.loads(r.get_data(as_text=True).replace("<\\/", "</"))
        return d["brand"], d["support"], d["telegram"]


OWNER_PAGE = ("Owner VPN", "https://t.me/owner_help", "https://t.me/owner_ch")


class SubPage(Base):
    def test_owner_values_without_override(self):
        self.assertEqual(self.page(0), OWNER_PAGE)
        self.assertEqual(self.page(self.ids["alice"]), OWNER_PAGE)

    def test_each_field_overrides_on_its_own_and_only_for_that_admin(self):
        c = self.as_admin("alice")
        self.assertEqual(post(c, "/api/my-branding", dict(brand="Alice Net", telegram_url="t.me/alice")).status_code, 200)
        self.assertEqual(self.page(self.ids["alice"]), ("Alice Net", "https://t.me/owner_help", "https://t.me/alice"))
        self.assertEqual(self.page(self.ids["bob"]), OWNER_PAGE)
        self.assertEqual(self.page(0), OWNER_PAGE)

    def test_clearing_and_inactive_admin_fall_back_to_owner(self):
        c = self.as_admin("alice")
        post(c, "/api/my-branding", dict(brand="Alice Net"))
        with xp.db() as con:
            con.execute("UPDATE admins SET active=0 WHERE id=?", (self.ids["alice"],))
        self.assertEqual(self.page(self.ids["alice"]), OWNER_PAGE)
        with xp.db() as con:
            con.execute("UPDATE admins SET active=1 WHERE id=?", (self.ids["alice"],))
        post(c, "/api/my-branding", dict(brand=""))
        self.assertEqual(self.page(self.ids["alice"]), OWNER_PAGE)

    def test_link_shared_by_two_admins_uses_owner(self):
        sba.save(self.ids["alice"], dict(brand="Alice Net"))
        rows = [dict(admin_id=self.ids["alice"]), dict(admin_id=self.ids["bob"])]
        self.assertEqual(sba.resolve(xp._setting_get, {}, rows)["brand"], "Owner VPN")


class Access(Base):
    def test_admin_edits_only_their_own_even_if_an_id_is_sent(self):
        c = self.as_admin("alice")
        post(c, "/api/my-branding", dict(brand="Alice Net", admin_id=self.ids["bob"], id=self.ids["bob"]))
        self.assertEqual(sba.stored(self.ids["bob"])["brand"], "")
        self.assertEqual(self.as_admin("bob").get("/api/my-branding").get_json()["values"]["brand"], "")

    def test_admin_cannot_change_owner_settings(self):
        c = self.as_admin("alice")
        self.assertEqual(post(c, "/api/sub-settings", dict(brand="x")).status_code, 403)
        self.assertEqual(xp._setting_get("sub_brand", ""), "Owner VPN")

    def test_owner_and_anonymous_are_rejected(self):
        c = xp.app.test_client()
        self.assertEqual(c.get("/api/my-branding").status_code, 401)
        post(c, "/api/login", dict(username="owner", password="test-owner-password-123"))
        self.assertEqual(c.get("/api/my-branding").status_code, 403)

    def test_bad_url_is_rejected_and_nothing_saved(self):
        c = self.as_admin("alice")
        r = post(c, "/api/my-branding", dict(brand="Alice Net", support_url="javascript:alert(1)"))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(sba.stored(self.ids["alice"]), dict(brand="", support_url="", telegram_url=""))
