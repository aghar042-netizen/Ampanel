import os, sys, json, time, shutil, subprocess, tempfile, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
import botupdate  # noqa: E402


def post(c, url, body=None):
    return c.post(url, data=json.dumps(body or {}), content_type="application/json")


def sh(*a, cwd=None):
    subprocess.run(a, cwd=cwd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


class BotUpdate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = _TMP.name
        cls.origin, cls.work, cls.bot = (os.path.join(root, n) for n in ("origin.git", "work", "bot"))
        sh("git", "init", "-q", "--bare", "-b", "main", cls.origin)
        sh("git", "clone", "-q", cls.origin, cls.work)
        open(os.path.join(cls.work, "bot.py"), "w").write("print(1)\n")
        sh("git", "add", ".", cwd=cls.work); sh("git", "commit", "-qm", "v1", cwd=cls.work); sh("git", "push", "-q", "origin", "HEAD:main", cwd=cls.work)
        sh("git", "clone", "-q", cls.origin, cls.bot)
        cls.owner = xp.app.test_client()
        assert post(cls.owner, "/api/login", {"username": "owner", "password": "test-owner-password-123"}).status_code == 200

    def wait(self):
        for _ in range(100):
            j = self.owner.get("/api/bot-update/job").get_json()["job"]
            if j and j["state"] != "running":
                return j
            time.sleep(0.1)
        self.fail("job did not finish")

    def test_1_requires_owner(self):
        self.assertEqual(xp.app.test_client().get("/api/bot-update").status_code, 401)
        self.assertEqual(xp.app.test_client().post("/api/bot-update/run", data="{}", content_type="application/json").status_code, 401)

    def test_2_config_validation(self):
        for bad in ({"dir": "relative/path"}, {"dir": "/nonexistent-xyz"}, {"dir": xp.HERE}, {"dir": self.bot, "service": "a b; rm -rf /"},
                    {"dir": self.bot, "service": xp._panel_service_name()}):
            self.assertEqual(post(self.owner, "/api/bot-update/config", bad).status_code, 400, bad)
        r = post(self.owner, "/api/bot-update/config", {"dir": self.bot, "service": ""})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["configured"])

    def test_3_run_without_config_is_400(self):
        post(self.owner, "/api/bot-update/config", {"dir": "", "service": ""})
        self.assertEqual(post(self.owner, "/api/bot-update/run").status_code, 400)
        post(self.owner, "/api/bot-update/config", {"dir": self.bot, "service": ""})

    def test_4_check_and_update(self):
        open(os.path.join(self.work, "bot.py"), "w").write("print(2)\n")
        sh("git", "commit", "-qam", "v2 feature", cwd=self.work); sh("git", "push", "-q", "origin", "HEAD:main", cwd=self.work)
        st = self.owner.get("/api/bot-update?check=1").get_json()
        self.assertEqual(st["repo"]["behind"], 1)
        self.assertEqual(st["repo"]["incoming"][0]["subject"], "v2 feature")
        self.assertEqual(post(self.owner, "/api/bot-update/run").status_code, 200)
        j = self.wait()
        self.assertTrue(j["ok"], j["lines"])
        self.assertNotEqual(j["from_commit"], j["to_commit"])
        self.assertEqual(open(os.path.join(self.bot, "bot.py")).read(), "print(2)\n")
        st = self.owner.get("/api/bot-update").get_json()
        self.assertTrue(st["last"]["ok"])
        self.assertEqual(st["repo"]["behind"], 0)

    def test_5_dirty_tree_is_refused(self):
        open(os.path.join(self.bot, "bot.py"), "a").write("# local edit\n")
        self.assertEqual(post(self.owner, "/api/bot-update/run").status_code, 200)
        j = self.wait()
        self.assertFalse(j["ok"])
        self.assertIn("Local modifications", "\n".join(l["m"] for l in j["lines"]))
        sh("git", "checkout", "--", "bot.py", cwd=self.bot)

    def test_6_custom_command(self):
        os.environ["BOT_UPDATE_CMD"] = "echo custom-ran && exit 0"
        try:
            self.assertEqual(post(self.owner, "/api/bot-update/run").status_code, 200)
            j = self.wait()
            self.assertTrue(j["ok"])
            self.assertIn("custom-ran", "\n".join(l["m"] for l in j["lines"]))
        finally:
            os.environ.pop("BOT_UPDATE_CMD")

    def test_7_history_downsample_and_overview(self):
        r = self.owner.get("/api/server-overview/history?hours=720")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["bucket_seconds"], 7200)
        r = self.owner.get("/api/server-overview")
        j = r.get_json()
        self.assertEqual(r.status_code, 200, j)
        for k in ("services", "connections", "app", "python_version", "boot_time", "disks", "network", "processes"):
            self.assertIn(k, j)

    def test_8_helpers(self):
        self.assertEqual(botupdate.valid_service("sales-bot.service"), "sales-bot")
        self.assertIsNone(botupdate.valid_service("x;y"))
        self.assertIsNone(botupdate.valid_dir("/"))
        self.assertFalse(botupdate.service_state("definitely-not-a-unit").get("exists"))


if __name__ == "__main__":
    unittest.main()
