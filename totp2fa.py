"""Optional TOTP (RFC 6238) two-factor login for the owner and admins.

The secret is encrypted with the panel's Fernet key (core.enc), recovery codes are stored only as
hashes and work once. Server-side escape hatch:  python3 totp2fa.py disable <username>

Only stdlib is imported at module level so the command above runs without the virtualenv.
"""
import base64
import hashlib
import hmac
import io
import json
import os
import secrets
import sqlite3
import struct
import sys
import time
from urllib.parse import quote

STEP = 30
RECOVERY_COUNT = 10


def _db():
    from core import db
    return db()


def _table(c):
    c.execute("""CREATE TABLE IF NOT EXISTS totp(subject TEXT PRIMARY KEY, username TEXT NOT NULL,
                 secret TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0, recovery TEXT NOT NULL DEFAULT '[]',
                 last_step INTEGER NOT NULL DEFAULT 0)""")


def _row(subject):
    with _db() as c:
        _table(c)
        return c.execute("SELECT * FROM totp WHERE subject=?", (subject,)).fetchone()


def code_at(secret, step):
    key = base64.b32decode(secret)
    h = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    o = h[-1] & 15
    return "%06d" % ((struct.unpack(">I", h[o:o + 4])[0] & 0x7fffffff) % 1000000)


def _normalize(code):
    return str(code or "").strip().lower().replace(" ", "").replace("-", "")


def _hash(code):
    return hashlib.sha256(code.encode()).hexdigest()


def _use_totp(row, code):
    """Accept the current code (±1 step for clock drift), each step only once."""
    from core import dec
    try:
        secret = dec(row["secret"])
    except Exception:  # SECRET_KEY changed: fail closed
        return False
    if not secret:
        return False
    now = int(time.time()) // STEP
    for step in (now - 1, now, now + 1):
        if step > row["last_step"] and hmac.compare_digest(code_at(secret, step).encode(), code.encode()):
            with _db() as c:
                return c.execute("UPDATE totp SET last_step=? WHERE subject=? AND last_step<?",
                                 (step, row["subject"], step)).rowcount == 1
    return False


def verify(row, code):
    code = _normalize(code)
    if len(code) == 6 and code.isdigit():
        return _use_totp(row, code)
    left = json.loads(row["recovery"])
    h = _hash(code)
    if h not in left:
        return False
    left.remove(h)
    with _db() as c:  # compare-and-swap so one code cannot be spent twice in parallel
        return c.execute("UPDATE totp SET recovery=? WHERE subject=? AND recovery=?",
                         (json.dumps(left), row["subject"], row["recovery"])).rowcount == 1


def check_login(subject, code):
    """None = pass, otherwise "totp_required" or "totp_invalid". Call only after the password was accepted."""
    row = _row(subject)
    if not row or not row["enabled"]:
        return None
    if not _normalize(code):
        return "totp_required"
    return None if verify(row, code) else "totp_invalid"


def _qr(uri):
    """Local QR only: the secret must never be sent to an online QR service."""
    try:
        import qrcode
        buf = io.BytesIO()
        qrcode.make(uri).save(buf, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    except ImportError:
        return ""


def create_blueprint(auth, check_password, blocked, fail, audit):
    from flask import Blueprint, g, jsonify, request, session
    bp = Blueprint("totp", __name__)

    def subject():
        u = session["u"]
        return "owner" if u["role"] == "owner" else "admin:%s" % u["id"]

    def guard(need_password):
        """Shared checks for the changing endpoints. Errors are not 401, which would log the UI out."""
        if g.get("is_bot"):
            return jsonify(error="با کلید API مجاز نیست"), 403
        keys = (f"ip:{request.remote_addr}", f"u:{session['u']['name'].lower()}")
        if blocked(*keys):
            return jsonify(error="تلاش ناموفق زیاد؛ ۵ دقیقه بعد امتحان کنید"), 429
        g.totp_keys = keys
        if need_password and not check_password(session["u"], str((request.get_json(silent=True) or {}).get("password", ""))):
            fail(*keys)
            return jsonify(error="رمز عبور اشتباه است"), 400

    def bad_code():
        fail(*g.totp_keys)
        return jsonify(error="کد اشتباه است"), 400

    def body_code():
        return str((request.get_json(silent=True) or {}).get("code", ""))

    @bp.get("/api/2fa")
    @auth()
    def totp_status():
        row = _row(subject())
        on = bool(row and row["enabled"])
        return jsonify(enabled=on, recovery_left=len(json.loads(row["recovery"])) if on else 0)

    @bp.post("/api/2fa/setup")
    @auth()
    def totp_setup():
        err = guard(True)
        if err:
            return err
        row = _row(subject())
        if row and row["enabled"]:
            return jsonify(error="ورود دومرحله‌ای از قبل فعال است"), 409
        from core import enc
        name = session["u"]["name"]
        secret = base64.b32encode(secrets.token_bytes(20)).decode()
        with _db() as c:
            c.execute("INSERT OR REPLACE INTO totp(subject,username,secret) VALUES(?,?,?)",
                      (subject(), name, enc(secret)))
        uri = "otpauth://totp/AMPanel:%s?secret=%s&issuer=AMPanel" % (quote(name, safe=""), secret)
        return jsonify(secret=secret, uri=uri, qr=_qr(uri))

    @bp.post("/api/2fa/enable")
    @auth()
    def totp_enable():
        err = guard(False)
        if err:
            return err
        row = _row(subject())
        if not row or row["enabled"]:
            return jsonify(error="ابتدا راه‌اندازی را شروع کنید"), 409
        code = _normalize(body_code())
        if not (len(code) == 6 and code.isdigit() and _use_totp(row, code)):
            return bad_code()
        codes = [secrets.token_hex(5) for _ in range(RECOVERY_COUNT)]
        with _db() as c:
            c.execute("UPDATE totp SET enabled=1, recovery=? WHERE subject=?",
                      (json.dumps([_hash(x) for x in codes]), row["subject"]))
        audit("totp_enable")
        return jsonify(recovery_codes=[x[:5] + "-" + x[5:] for x in codes])

    @bp.post("/api/2fa/disable")
    @auth()
    def totp_disable():
        err = guard(True)
        if err:
            return err
        row = _row(subject())
        if row and row["enabled"] and not verify(row, body_code()):
            return bad_code()
        with _db() as c:
            c.execute("DELETE FROM totp WHERE subject=?", (subject(),))
        audit("totp_disable")
        return jsonify(ok=1)

    return bp


def _db_path():
    path = os.getenv("DB_PATH", "")
    here = os.path.dirname(os.path.abspath(__file__))
    env = os.path.join(here, ".env")
    if not path and os.path.exists(env):
        with open(env, encoding="utf-8") as f:
            for line in f:
                if line.strip().startswith("DB_PATH="):
                    path = line.split("=", 1)[1].strip().strip("\"'")
    return os.path.expanduser(path) if path else os.path.join(here, "panel.db")


def main(argv):
    if len(argv) != 2 or argv[0] != "disable":
        print("usage: python3 totp2fa.py disable <username>")
        return 2
    path, name = _db_path(), argv[1].strip().lower()
    if not os.path.isfile(path):
        print("database not found: " + path)
        return 1
    c = sqlite3.connect(path, timeout=15)
    try:
        with c:
            _table(c)
            n = c.execute("""DELETE FROM totp WHERE lower(username)=? OR subject IN
                             (SELECT 'admin:'||id FROM admins WHERE lower(username)=?)""", (name, name)).rowcount
    finally:
        c.close()
    print("2FA disabled for " + argv[1] if n else "no 2FA found for " + argv[1])
    return 0 if n else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
