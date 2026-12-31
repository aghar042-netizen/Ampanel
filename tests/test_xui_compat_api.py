"""ربات با مسیرهای 3x-ui (/panel/api/clients/add …) به AMPanel وصل می‌شود؛ نباید 403 scope بگیرد."""
import os, sys, tempfile, unittest, json, time
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402

GB = xp.GB


def post(c, url, body=None, **kw):
    return c.post(url, data=json.dumps(body or {}), content_type="application/json", **kw)


class XuiCompat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owner = xp.app.test_client()
        with cls.owner.session_transaction() as session:
            session["u"] = {"role": "owner", "id": 1, "name": "owner"}
        with xp.db() as c:
            c.execute("INSERT INTO panels(name,url,username,pw,token,verify) VALUES('main','http://127.0.0.1:1','u',?,?,0)",
                      (xp.enc("x"), ""))
        r = post(cls.owner, "/api/api-keys", dict(name="bot", permissions=["full_access"]))
        cls.key = r.get_json()["api_key"]
        cls.h = {"Authorization": "Bearer " + cls.key}

    def setUp(self):
        self.added = []
        remote = {}

        def add(p, cl, bl):
            self.added.append((cl, bl))
            remote[cl["email"]] = dict(email=cl["email"], total=cl["totalGB"], expiryTime=cl["expiryTime"], enable=True,
                                       up=0, down=0, inbound=bl[0], uid=cl["id"], subId=cl["subId"], ibs=bl, tgId="")
        self.remote = remote
        self.patches = [
            mock.patch.object(xp, "inbounds", lambda p, fresh=False: [dict(id=1, protocol="vless", streamSettings="{}")]),
            mock.patch.object(xp, "modern", lambda p: True),
            mock.patch.object(xp, "_add_client_modern", add),
            mock.patch.object(xp, "remote_clients", lambda p, fresh=True: dict(remote)),
            mock.patch.object(xp, "_clear", lambda p: None),
            mock.patch.object(xp, "_del_client_remote", lambda p, e, ib, uid: remote.pop(e, None)),
        ]
        for m in self.patches:
            m.start()

    def tearDown(self):
        for m in self.patches:
            m.stop()

    def test_clients_add_is_not_scope_blocked_and_creates(self):
        exp = int((time.time() + 30 * 86400) * 1000)
        r = post(xp.app.test_client(), "/panel/api/clients/add",
                 {"inboundIds": [1], "client": {"email": "bot-u1", "totalGB": 10 * GB, "expiryTime": exp,
                                                "enable": True, "subId": "abcd1234efgh"}}, headers=self.h)
        j = r.get_json()
        self.assertEqual(r.status_code, 200, j)
        self.assertTrue(j["success"], j)
        self.assertEqual(self.added[0][0]["totalGB"], 10 * GB)
        self.assertEqual(self.added[0][1], [1])
        self.assertTrue(j["obj"]["link"])

    def test_legacy_add_client_form(self):
        r = xp.app.test_client().post("/panel/api/inbounds/addClient", headers=self.h, data={
            "id": "1", "settings": json.dumps({"clients": [{"email": "bot-u2", "totalGB": 5 * GB, "expiryTime": 0}]})})
        self.assertTrue(r.get_json()["success"], r.get_json())

    def test_get_list_and_delete(self):
        post(xp.app.test_client(), "/panel/api/clients/add", {"inboundIds": [1], "client": {"email": "bot-u3", "totalGB": GB}}, headers=self.h)
        c = xp.app.test_client()
        self.assertTrue(c.get("/panel/api/clients/get/bot-u3", headers=self.h).get_json()["success"])
        self.assertIn("bot-u3", [x["email"] for x in c.get("/panel/api/clients/list", headers=self.h).get_json()["obj"]])
        self.assertTrue(post(c, "/panel/api/clients/del/bot-u3", headers=self.h).get_json()["success"])

    def test_read_only_key_cannot_add(self):
        r = post(self.owner, "/api/api-keys", dict(name="ro", permissions=["clients_read"]))
        ro = {"Authorization": "Bearer " + r.get_json()["api_key"]}
        r = post(xp.app.test_client(), "/panel/api/clients/add", {"inboundIds": [1], "client": {"email": "x"}}, headers=ro)
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()
