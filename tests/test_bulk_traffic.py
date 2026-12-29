import os, sys, io, json, sqlite3, subprocess, tempfile, unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("OWNER_USER", "owner")
os.environ.setdefault("OWNER_PASS", "test-owner-password-123")
os.environ.setdefault("SECRET_KEY", "k" * 48)
os.environ.setdefault("DB_PATH", os.path.join(_TMP.name, "panel.db"))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import requests  # noqa: E402
import app as xp  # noqa: E402

# Never write test receipts into the real private_receipts/ directory.
xp.BULK_RECEIPTS_DIR = os.path.join(_TMP.name, "receipts")
os.makedirs(xp.BULK_RECEIPTS_DIR, mode=0o700, exist_ok=True)

OWNER = {"username": os.environ["OWNER_USER"], "password": os.environ["OWNER_PASS"]}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 200
PDF = b"%PDF-1.4\n" + b"0" * 200
BOT_TOKEN = "123456:SECRET-BOT-TOKEN"
CHAT = "-1001234567890"


def jpost(c, url, body=None, **kw):
    return c.post(url, data=json.dumps(body or {}), content_type="application/json", **kw)


def login(c, creds):
    r = jpost(c, "/api/login", creds)
    assert r.status_code == 200, r.get_json()
    return c


class FakeTelegram:
    """Records every Telegram call made through requests.post and answers like the real Bot API."""
    def __init__(self):
        self.calls, self.fail_photo, self.error, self.desc, self.msg_id = [], False, None, None, 500

    def __call__(self, url, **kw):
        method = url.rsplit("/", 1)[-1]
        self.calls.append((method, url, kw))
        if self.error:
            raise self.error
        resp = mock.Mock(status_code=200)
        if self.desc:
            resp.status_code = 400
            resp.json.return_value = {"ok": False, "description": self.desc}
        elif method == "sendPhoto" and self.fail_photo:
            resp.status_code = 400
            resp.json.return_value = {"ok": False, "description": "Bad Request: PHOTO_INVALID_DIMENSIONS"}
        elif method == "getMe":
            resp.json.return_value = {"ok": True, "result": {"username": "my_test_bot"}}
        else:
            self.msg_id += 1
            resp.json.return_value = {"ok": True, "result": {"message_id": self.msg_id}}
        return resp

    def methods(self):
        return [m for m, _, _ in self.calls]


_SHARED = {}


def _shared():
    """Create the owner / two resellers / price / Telegram settings once for the whole module."""
    if not _SHARED:
        owner = login(xp.app.test_client(), OWNER)
        for n in ("bulk_a", "bulk_b"):
            r = jpost(owner, "/api/admins", {"username": n, "password": ("BA" if n == "bulk_a" else "BB") + "bulk-pass-123!", "volume": 100})
            assert r.status_code == 200, r.get_json()
        assert jpost(owner, "/api/bulk-traffic/price", {"price_per_gb": 25000}).status_code == 200
        r = jpost(owner, "/api/telegram-backup", {"token": BOT_TOKEN, "chat_id": CHAT, "interval": 6, "enabled": False})
        assert r.status_code == 200, r.get_json()
        _SHARED.update(owner=owner,
                       a=login(xp.app.test_client(), {"username": "bulk_a", "password": "BAbulk-pass-123!"}),
                       b=login(xp.app.test_client(), {"username": "bulk_b", "password": "BBbulk-pass-123!"}))
    return _SHARED


class BulkBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sh = _shared(); cls.owner, cls.a, cls.b = sh["owner"], sh["a"], sh["b"]

    def setUp(self):
        xp.FAILS.clear(); xp._BULK_RESEND_TS.clear()
        self.tg = FakeTelegram()
        p = mock.patch.object(xp.requests, "post", side_effect=self.tg); p.start(); self.addCleanup(p.stop)

    def submit(self, client=None, data=PNG, name="r.png", vol="10", headers=None, note="ref-1"):
        h = {"Origin": "http://localhost"} if headers is None else headers
        return (client or self.a).post("/api/bulk-traffic", data={"volume_gb": vol, "note": note, "receipt": (io.BytesIO(data), name)},
                                       content_type="multipart/form-data", headers=h)

    def quota(self, name):
        with xp.db() as c:
            return c.execute("SELECT volume FROM admins WHERE username=?", (name,)).fetchone()[0]


class ReceiptDelivery(BulkBase):
    def test_browser_style_multipart_upload_reaches_telegram(self):
        r = self.submit(); j = r.get_json()
        self.assertEqual(r.status_code, 200, j)
        self.assertTrue(j["telegram_sent"]); self.assertEqual(j["telegram_error"], "")
        self.assertEqual(self.tg.methods(), ["sendPhoto"])
        _, url, kw = self.tg.calls[0]
        self.assertIn(f"/bot{BOT_TOKEN}/sendPhoto", url)
        self.assertEqual(kw["data"]["chat_id"], CHAT)
        self.assertIn(f"#{j['id']}", kw["data"]["caption"]); self.assertIn("250,000", kw["data"]["caption"])
        self.assertEqual(kw["files"]["photo"][2], "image/png")
        with xp.db() as c:
            row = c.execute("SELECT status,telegram_message_id,telegram_error FROM bulk_traffic_orders WHERE id=?", (j["id"],)).fetchone()
        self.assertEqual((row[0], row[2]), ("pending", "")); self.assertGreater(row[1], 0)

    def test_pdf_is_sent_as_document(self):
        r = self.submit(data=PDF, name="r.pdf")
        self.assertEqual(r.status_code, 200); self.assertEqual(self.tg.methods(), ["sendDocument"])
        self.assertEqual(self.tg.calls[0][2]["files"]["document"][2], "application/pdf")

    def test_webp_goes_straight_to_document(self):
        r = self.submit(data=b"RIFF\x00\x00\x00\x00WEBP" + b"0" * 50, name="r.webp")
        self.assertEqual(r.status_code, 200); self.assertEqual(self.tg.methods(), ["sendDocument"])

    def test_photo_rejected_by_telegram_falls_back_to_document(self):
        self.tg.fail_photo = True
        j = self.submit().get_json()
        self.assertTrue(j["telegram_sent"], j); self.assertEqual(self.tg.methods(), ["sendPhoto", "sendDocument"])

    def test_buttons_only_when_webhook_mode_is_active(self):
        j = self.submit().get_json(); self.assertTrue(j["telegram_sent"])
        self.assertNotIn("reply_markup", self.tg.calls[0][2]["data"])
        self.tg.calls.clear()
        with mock.patch.dict(os.environ, {"BULK_TRAFFIC_WEBHOOK": "1", "BULK_TRAFFIC_APPROVER_IDS": "42"}), mock.patch.object(xp, "PUBLIC_URL", "https://panel.example.com"):
            j = self.submit().get_json()
        self.assertTrue(j["telegram_sent"], j)
        self.assertEqual(self.tg.methods(), ["setWebhook", "sendPhoto"])
        kb = json.loads(self.tg.calls[1][2]["data"]["reply_markup"])["inline_keyboard"][0]
        self.assertTrue(kb[0]["callback_data"].startswith("bulk:approve:")); self.assertLessEqual(len(kb[0]["callback_data"].encode()), 64)
        # webhook is registered once, not on every order
        self.tg.calls.clear()
        with mock.patch.dict(os.environ, {"BULK_TRAFFIC_WEBHOOK": "1", "BULK_TRAFFIC_APPROVER_IDS": "42"}), mock.patch.object(xp, "PUBLIC_URL", "https://panel.example.com"):
            self.submit()
        self.assertEqual(self.tg.methods(), ["sendPhoto"])

    def test_network_failure_keeps_order_and_never_leaks_token(self):
        self.tg.error = requests.exceptions.ConnectTimeout("HTTPSConnectionPool api.telegram.org/bot%s" % BOT_TOKEN)
        r = self.submit(); j = r.get_json()
        self.assertEqual(r.status_code, 200)  # order saved -> no duplicate resubmission
        self.assertFalse(j["telegram_sent"]); self.assertIn("Telegram", j["telegram_error"]); self.assertNotIn("SECRET-BOT-TOKEN", json.dumps(j))
        rows = self.a.get("/api/bulk-traffic").get_json()["rows"]
        mine = [x for x in rows if x["id"] == j["id"]][0]
        self.assertEqual(mine["status"], "pending"); self.assertTrue(mine["telegram_error"])
        self.assertNotIn("SECRET-BOT-TOKEN", json.dumps(rows))
        # telegram recovers -> resend
        self.tg.error = None
        r = jpost(self.a, f"/api/bulk-traffic/{j['id']}/resend"); self.assertEqual(r.status_code, 200, r.get_json())
        mine = [x for x in self.a.get("/api/bulk-traffic").get_json()["rows"] if x["id"] == j["id"]][0]
        self.assertEqual(mine["telegram_error"], ""); self.assertGreater(mine["telegram_message_id"], 0)

    def test_chat_not_found_gives_actionable_message(self):
        self.tg.desc = "Bad Request: chat not found"
        j = self.submit().get_json()
        self.assertFalse(j["telegram_sent"]); self.assertIn("Chat ID", j["telegram_error"])

    def test_telegram_not_configured_is_reported_not_crashed(self):
        saved = xp._setting_get("telegram_chat_id")
        xp._setting_set({"telegram_chat_id": ""})
        try:
            j = self.submit().get_json()
        finally:
            xp._setting_set({"telegram_chat_id": saved})
        self.assertFalse(j["telegram_sent"]); self.assertIn("Chat ID", j["telegram_error"]); self.assertEqual(self.tg.calls, [])

    def test_resend_permissions_and_state(self):
        oid = self.submit().get_json()["id"]
        self.assertEqual(jpost(self.b, f"/api/bulk-traffic/{oid}/resend").status_code, 403)
        self.assertEqual(jpost(self.a, "/api/bulk-traffic/99999/resend").status_code, 404)
        self.assertEqual(jpost(self.owner, f"/api/bulk-traffic/{oid}/resend").status_code, 200)
        self.assertEqual(jpost(self.owner, f"/api/bulk-traffic/{oid}/resend").status_code, 429)  # cooldown
        xp._BULK_RESEND_TS.clear()
        self.assertEqual(jpost(self.owner, f"/api/bulk-traffic/{oid}/review", {"action": "reject"}).status_code, 200)
        xp._BULK_RESEND_TS.clear()
        self.assertEqual(jpost(self.owner, f"/api/bulk-traffic/{oid}/resend").status_code, 409)


class RequestValidation(BulkBase):
    def test_csrf_guard_for_multipart(self):
        self.assertEqual(self.submit(headers={"Origin": "https://evil.example"}).status_code, 403)
        self.assertEqual(self.submit(headers={}).status_code, 403)  # no origin/referer/fetch-metadata
        self.assertEqual(self.submit(headers={"Referer": "http://localhost/panel"}).status_code, 200)
        self.assertEqual(self.submit(headers={"Sec-Fetch-Site": "same-origin"}).status_code, 200)
        # other endpoints still refuse non-JSON bodies
        r = self.owner.post("/api/panels", data="url=x", content_type="application/x-www-form-urlencoded")
        self.assertEqual(r.status_code, 400)
        r = self.owner.post("/api/bulk-traffic/price", data={"price_per_gb": "1"}, content_type="multipart/form-data", headers={"Origin": "http://localhost"})
        self.assertEqual(r.status_code, 400)

    def test_validation_errors(self):
        self.assertEqual(self.submit(data=b"not an image", name="r.png").status_code, 400)
        self.assertEqual(self.submit(data=PNG, name="r.exe").status_code, 400)
        self.assertEqual(self.submit(vol="0").status_code, 400)
        self.assertEqual(self.submit(vol="abc").status_code, 400)
        self.assertEqual(self.submit(data=PNG + b"0" * (8 * 1024 * 1024)).status_code, 400)
        self.assertEqual(self.tg.calls, [])

    def test_owner_cannot_submit_and_admins_see_only_their_orders(self):
        self.assertEqual(self.submit(client=self.owner).status_code, 403)
        oid = self.submit(client=self.a).get_json()["id"]
        self.assertNotIn(oid, [x["id"] for x in self.b.get("/api/bulk-traffic").get_json()["rows"]])
        self.assertEqual(self.b.get(f"/api/bulk-traffic/{oid}/receipt").status_code, 403)
        self.assertEqual(self.a.get(f"/api/bulk-traffic/{oid}/receipt").status_code, 200)
        self.assertEqual(jpost(self.b, f"/api/bulk-traffic/{oid}/review", {"action": "approve"}).status_code, 403)
        self.assertNotIn("receipt_path", self.owner.get("/api/bulk-traffic").get_json()["rows"][0])


class Review(BulkBase):
    def test_approve_adds_quota_and_ledger_once(self):
        before = self.quota("bulk_a"); oid = self.submit(vol="7").get_json()["id"]
        self.tg.calls.clear()
        r = jpost(self.owner, f"/api/bulk-traffic/{oid}/review", {"action": "approve"})
        self.assertEqual((r.status_code, r.get_json()["status"]), (200, "approved"))
        self.assertAlmostEqual(self.quota("bulk_a"), before + 7)
        self.assertEqual(jpost(self.owner, f"/api/bulk-traffic/{oid}/review", {"action": "approve"}).status_code, 409)
        self.assertAlmostEqual(self.quota("bulk_a"), before + 7)
        with xp.db() as c:
            n = c.execute("SELECT COUNT(*) FROM sales_payments WHERE note LIKE ?", (f"Bulk traffic purchase #{oid}:%",)).fetchone()[0]
        self.assertEqual(n, 1)
        self.assertIn("sendMessage", self.tg.methods())

    def test_reject_leaves_quota(self):
        before = self.quota("bulk_a"); oid = self.submit().get_json()["id"]
        r = jpost(self.owner, f"/api/bulk-traffic/{oid}/review", {"action": "reject", "reason": "no payment"})
        self.assertEqual(r.get_json()["status"], "rejected"); self.assertAlmostEqual(self.quota("bulk_a"), before)
        row = [x for x in self.a.get("/api/bulk-traffic").get_json()["rows"] if x["id"] == oid][0]
        self.assertEqual(row["reject_reason"], "no payment")


class TelegramWebhook(BulkBase):
    def setUp(self):
        super().setUp()
        self.approvers_patch = mock.patch.dict(os.environ, {"BULK_TRAFFIC_APPROVER_IDS": "42"})
        self.approvers_patch.start()
        self.addCleanup(self.approvers_patch.stop)
        xp._setting_set({"bulk_traffic_webhook_secret": "whsec"})
        with xp.db() as c:
            self.pending = None

    def order(self):
        oid = self.submit().get_json()["id"]
        with xp.db() as c:
            tok = c.execute("SELECT callback_token FROM bulk_traffic_orders WHERE id=?", (oid,)).fetchone()[0]
        self.tg.calls.clear(); return oid, tok

    def hook(self, action, oid, tok, chat=CHAT, secret="whsec", user=42):
        upd = {"callback_query": {"id": "cb1", "from": {"id": user}, "data": f"bulk:{action}:{oid}:{tok}", "message": {"chat": {"id": int(chat)}}}}
        return xp.app.test_client().post("/api/telegram/bulk-traffic/webhook", data=json.dumps(upd), content_type="application/json",
                                         headers={"X-Telegram-Bot-Api-Secret-Token": secret})

    def status(self, oid):
        with xp.db() as c:
            return c.execute("SELECT status FROM bulk_traffic_orders WHERE id=?", (oid,)).fetchone()[0]

    def test_wrong_secret_is_forbidden(self):
        oid, tok = self.order()
        self.assertEqual(self.hook("approve", oid, tok, secret="nope").status_code, 403); self.assertEqual(self.status(oid), "pending")

    def test_wrong_token_or_chat_changes_nothing(self):
        oid, tok = self.order()
        self.hook("approve", oid, "badtoken"); self.assertEqual(self.status(oid), "pending")
        self.hook("approve", oid, tok, chat="-100999"); self.assertEqual(self.status(oid), "pending")
        self.assertIn("answerCallbackQuery", self.tg.methods())

    def test_unlisted_telegram_user_cannot_review(self):
        oid, tok = self.order()
        self.hook("approve", oid, tok, user=99)
        self.assertEqual(self.status(oid), "pending")

    def test_webhook_buttons_require_explicit_approver_allowlist(self):
        with mock.patch.dict(os.environ, {"BULK_TRAFFIC_APPROVER_IDS": ""}), mock.patch.object(xp, "PUBLIC_URL", "https://panel.example.com"):
            self.assertFalse(xp._bulk_webhook_enabled())

    def test_approve_from_telegram_then_replay(self):
        before = self.quota("bulk_a"); oid, tok = self.order()
        self.assertEqual(self.hook("approve", oid, tok).status_code, 200)
        self.assertEqual(self.status(oid), "approved"); self.assertAlmostEqual(self.quota("bulk_a"), before + 10)
        self.assertEqual(self.tg.methods().count("answerCallbackQuery"), 1)
        self.assertIn("editMessageReplyMarkup", self.tg.methods())  # buttons removed
        self.hook("approve", oid, tok); self.assertAlmostEqual(self.quota("bulk_a"), before + 10)

    def test_reject_from_telegram(self):
        before = self.quota("bulk_a"); oid, tok = self.order()
        self.hook("reject", oid, tok); self.assertEqual(self.status(oid), "rejected"); self.assertAlmostEqual(self.quota("bulk_a"), before)

    def test_approver_allowlist(self):
        oid, tok = self.order()
        with mock.patch.dict(os.environ, {"BULK_TRAFFIC_APPROVER_IDS": "7, 8"}):
            self.hook("approve", oid, tok, user=42); self.assertEqual(self.status(oid), "pending")
            self.hook("approve", oid, tok, user=8); self.assertEqual(self.status(oid), "approved")


class TestMessage(BulkBase):
    def test_ok(self):
        r = jpost(self.owner, "/api/telegram/test-message"); j = r.get_json()
        self.assertEqual((r.status_code, j["ok"], j["bot"]), (200, True, "my_test_bot")); self.assertEqual(self.tg.methods(), ["getMe", "sendMessage"])

    def test_errors_are_specific_and_safe(self):
        self.tg.desc = "Unauthorized"
        j = jpost(self.owner, "/api/telegram/test-message").get_json(); self.assertIn("توکن", j["error"])
        self.tg.desc = "Bad Request: chat not found"; self.tg.calls.clear()
        # getMe also fails with the same fake; assert no token leak and message is Persian guidance
        j = jpost(self.owner, "/api/telegram/test-message").get_json(); self.assertNotIn("SECRET-BOT-TOKEN", json.dumps(j))
        self.tg.desc = None; self.tg.error = requests.exceptions.ConnectTimeout("x")
        r = jpost(self.owner, "/api/telegram/test-message"); self.assertEqual(r.status_code, 502); self.assertIn("TELEGRAM_PROXY", r.get_json()["error"])

    def test_owner_only(self):
        self.assertEqual(jpost(self.a, "/api/telegram/test-message").status_code, 403)


class ProxyAndRelay(unittest.TestCase):
    def test_relay_and_proxy_settings_are_applied(self):
        with mock.patch.object(xp, "_TG_API_BASE", "https://relay.example.com/tg"), mock.patch.object(xp, "_TG_PROXY", "socks5h://127.0.0.1:1080"), \
                mock.patch.object(xp.requests, "post") as p:
            p.return_value = mock.Mock(status_code=200, json=lambda: {"ok": True})
            xp._tg_call("T", "getMe")
        self.assertEqual(p.call_args[0][0], "https://relay.example.com/tg/botT/getMe")
        self.assertEqual(p.call_args[1]["proxies"], {"http": "socks5h://127.0.0.1:1080", "https": "socks5h://127.0.0.1:1080"})


class LegacyRowRepair(unittest.TestCase):
    def test_v13_pending_rows_with_telegram_error_are_migrated(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "panel.db")
            con = sqlite3.connect(path)
            con.executescript("""CREATE TABLE bulk_traffic_orders(id INTEGER PRIMARY KEY AUTOINCREMENT, admin_id INTEGER NOT NULL, volume_gb REAL NOT NULL,
                unit_price_toman INTEGER NOT NULL, total_toman INTEGER NOT NULL, receipt_name TEXT NOT NULL, receipt_path TEXT NOT NULL, note TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending', created_at INTEGER NOT NULL, reviewed_at INTEGER DEFAULT 0, reviewed_by TEXT DEFAULT '',
                reject_reason TEXT DEFAULT '', callback_token TEXT NOT NULL, telegram_message_id INTEGER DEFAULT 0);
                INSERT INTO bulk_traffic_orders(admin_id,volume_gb,unit_price_toman,total_toman,receipt_name,receipt_path,status,created_at,reject_reason,callback_token)
                VALUES(1,5,1000,5000,'r.png','/x','pending',1,'خطای ارسال تلگرام: boom','t');""")
            con.commit(); con.close()
            env = dict(os.environ, DB_PATH=path)
            r = subprocess.run([sys.executable, "-c", "import app"], cwd=ROOT, env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            row = sqlite3.connect(path).execute("SELECT reject_reason,telegram_error FROM bulk_traffic_orders").fetchone()
            self.assertEqual(row[0], ""); self.assertIn("boom", row[1])


if __name__ == "__main__":
    unittest.main()
