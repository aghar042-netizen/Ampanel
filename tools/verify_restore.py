#!/usr/bin/env python3
"""Read-only check of a restored AMPanel database.

Usage:  SECRET_KEY=... python3 tools/verify_restore.py /opt/ampanel/panel.db
(or put SECRET_KEY in the environment from your .env; the key is never printed)
"""
import base64, hashlib, os, sqlite3, sys

from cryptography.fernet import Fernet, InvalidToken

path = sys.argv[1] if len(sys.argv) > 1 else os.getenv("DB_PATH", "panel.db")
if not os.path.isfile(path):
    sys.exit(f"FAIL: database not found: {path}")
c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
print("integrity_check :", c.execute("PRAGMA integrity_check").fetchone()[0])
for t in ("admins", "panels", "clients", "app_settings", "admin_usage_ledger", "audit"):
    try:
        print(f"{t:18}:", c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
    except sqlite3.Error as e:
        print(f"{t:18}: ERROR {e}")
print("schema version  :", c.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0])
key = os.getenv("SECRET_KEY", "")
if not key:
    sys.exit("SECRET_KEY is not set: cannot test credential decryption")
f = Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"xp-enc" + key.encode()).digest()))
bad = 0
for pid, name, pw, tok in c.execute("SELECT id,name,pw,token FROM panels"):
    for field, v in (("pw", pw), ("token", tok)):
        if v and v.startswith("enc:"):
            try:
                f.decrypt(v[4:].encode()); print(f"panel {pid} ({name}) {field}: OK")
            except InvalidToken:
                bad += 1; print(f"panel {pid} ({name}) {field}: WRONG SECRET_KEY")
sys.exit(1 if bad else 0)
