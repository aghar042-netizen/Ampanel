import base64, io, json, os, sys, tempfile, unittest

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402


def post(c, url, body=None):
    return c.post(url, data=json.dumps(body or {}), content_type="application/json")


class BackupEncryption(unittest.TestCase):
    def setUp(self):
        self.c = xp.app.test_client()
        self.assertEqual(post(self.c, "/api/login", {"username": "owner", "password": "test-owner-password-123"}).status_code, 200)

    def test_backup_is_db_and_restores(self):
        r = post(self.c, "/api/backup")
        self.assertEqual(r.status_code, 200)
        self.assertIn(".db", r.headers["Content-Disposition"])
        self.assertTrue(r.data.startswith(xp.SQLITE_MAGIC))
        kind, obj = xp._read_backup_blob(r.data)
        self.assertEqual(kind, "ampanel")
        tabs = xp._xp_unwrap(obj, "")
        self.assertIn("clients", tabs)
        self.assertNotIn("server_metrics_history", tabs)
        up = self.c.post("/api/restore/upload", data={"file": (io.BytesIO(r.data), "b.db")}, content_type="multipart/form-data")
        self.assertEqual(up.status_code, 200, up.get_json())

    def test_corrupt_db_rejected(self):
        with self.assertRaises(ValueError):
            xp._read_backup_blob(xp.SQLITE_MAGIC + b"junk" * 100)

    def test_legacy_200k_backup_still_restores(self):
        salt = os.urandom(16)
        _, inner = xp._build_backup("")          # plain, structurally valid backup
        token = Fernet(xp._bk_key("legacy-password", salt, 200_000)).encrypt(json.dumps(inner).encode()).decode()
        legacy = {"app": "ampanel", "encrypted": 1, "salt": base64.b64encode(salt).decode(), "data": token}
        self.assertTrue(xp._xp_unwrap(legacy, "legacy-password"))

    def test_absurd_iteration_count_rejected(self):
        bad = {"app": "ampanel", "encrypted": 1, "iter": 10**9, "salt": base64.b64encode(b"x" * 16).decode(), "data": "x"}
        with self.assertRaises(ValueError):
            xp._xp_unwrap(bad, "whatever-password")


if __name__ == "__main__":
    unittest.main()
