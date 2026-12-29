"""Persistence and safe public representation for managed provider instances."""
import json
import time
from urllib.parse import urlsplit

from core import db, enc, dec
import netguard


class PanelManager:
    ALLOWED_TYPES = {"xui", "pasarguard"}

    @staticmethod
    def _normalize_url(value):
        raw = str(value or "").strip().rstrip("/")
        parsed = urlsplit(raw)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("آدرس پنل باید با http:// یا https:// و یک میزبان معتبر باشد")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("اطلاعات ورود، Query و Fragment نباید داخل آدرس API قرار بگیرند")
        return raw

    @staticmethod
    def public_row(row):
        return {
            "id": row["id"], "provider_type": row["provider_type"],
            "name": row["name"], "base_url": row["base_url"],
            "enabled": bool(row["enabled"]), "health_status": row["health_status"],
            "last_checked_at": row["last_checked_at"],
            "last_success_at": row["last_success_at"],
            "last_error": row["last_error"],
            "legacy_panel_id": row["legacy_panel_id"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
        }

    def list_panels(self, include_disabled=True):
        sql = "SELECT * FROM managed_panels"
        args = ()
        if not include_disabled:
            sql += " WHERE enabled=1"
        sql += " ORDER BY id"
        with db() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [self.public_row(r) for r in rows]

    def get_panel(self, panel_id):
        with db() as conn:
            row = conn.execute("SELECT * FROM managed_panels WHERE id=?", (int(panel_id),)).fetchone()
        return row

    def create_panel(self, provider_type, name, base_url, credentials, settings=None):
        kind = str(provider_type or "").strip().lower()
        if kind not in self.ALLOWED_TYPES:
            raise ValueError("نوع پنل پشتیبانی نمی‌شود")
        if kind == "xui":
            raise ValueError("ثبت 3x-ui از مسیر مدیریت پنل فعلی انجام می‌شود تا سازگاری حفظ شود")
        label = str(name or "").strip()
        if not label:
            raise ValueError("نام نمایشی پنل الزامی است")
        url = self._normalize_url(base_url)
        url_problem = netguard.check_url(url)
        if url_problem:
            raise ValueError("آدرس پنل مجاز نیست: " + url_problem)
        if not isinstance(credentials, dict) or not credentials:
            raise ValueError("اطلاعات احراز هویت الزامی است")
        now = int(time.time())
        credential_blob = enc(json.dumps(credentials, ensure_ascii=False, separators=(",", ":")))
        settings_blob = enc(json.dumps(settings or {}, ensure_ascii=False, separators=(",", ":")))
        with db() as conn:
            duplicate = conn.execute(
                "SELECT id,name FROM managed_panels WHERE provider_type=? AND lower(rtrim(base_url,'/'))=lower(?)",
                (kind, url)).fetchone()
            if duplicate:
                raise ValueError(f"این پنل قبلاً با شناسه {duplicate['id']} و نام «{duplicate['name']}» ثبت شده است")
            cur = conn.execute("""INSERT INTO managed_panels
                (provider_type,name,base_url,credentials_enc,settings_json,enabled,health_status,created_at,updated_at)
                VALUES(?,?,?,?,?,1,'not_tested',?,?)""",
                (kind, label, url, credential_blob, settings_blob, now, now))
            return int(cur.lastrowid)

    def update_panel(self, panel_id, fields):
        allowed = {"name", "base_url", "credentials", "settings", "enabled"}
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError("فیلد غیرمجاز برای ویرایش")
        row = self.get_panel(panel_id)
        if not row:
            return False
        if row["legacy_panel_id"]:
            raise ValueError("اطلاعات پنل 3x-ui باید از بخش مدیریت پنل فعلی ویرایش شود")
        values = {"name": row["name"], "base_url": row["base_url"],
                  "credentials_enc": row["credentials_enc"], "settings_json": row["settings_json"],
                  "enabled": int(row["enabled"])}
        if "name" in fields:
            name = str(fields["name"] or "").strip()
            if not name:
                raise ValueError("نام نمایشی الزامی است")
            values["name"] = name
        if "base_url" in fields:
            values["base_url"] = self._normalize_url(fields["base_url"])
            url_problem = netguard.check_url(values["base_url"])
            if url_problem:
                raise ValueError("آدرس پنل مجاز نیست: " + url_problem)
            with db() as conn:
                duplicate = conn.execute(
                    "SELECT id FROM managed_panels WHERE provider_type=? AND lower(rtrim(base_url,'/'))=lower(?) AND id<>?",
                    (row["provider_type"], values["base_url"], int(panel_id))).fetchone()
            if duplicate:
                raise ValueError(f"این آدرس قبلاً برای پنل شناسه {duplicate['id']} ثبت شده است")
        if "credentials" in fields:
            if not isinstance(fields["credentials"], dict) or not fields["credentials"]:
                raise ValueError("اطلاعات احراز هویت نامعتبر است")
            values["credentials_enc"] = enc(json.dumps(fields["credentials"], ensure_ascii=False, separators=(",", ":")))
        if "settings" in fields:
            if not isinstance(fields["settings"], dict):
                raise ValueError("تنظیمات اتصال باید یک شیء JSON باشد")
            values["settings_json"] = enc(json.dumps(fields["settings"], ensure_ascii=False, separators=(",", ":")))
        if "enabled" in fields:
            values["enabled"] = int(bool(fields["enabled"]))
        now = int(time.time())
        with db() as conn:
            conn.execute("""UPDATE managed_panels SET name=?,base_url=?,credentials_enc=?,settings_json=?,
                enabled=?,health_status=CASE WHEN ?=0 THEN 'disabled' ELSE 'not_tested' END,
                last_error='',updated_at=? WHERE id=?""",
                (values["name"], values["base_url"], values["credentials_enc"], values["settings_json"],
                 values["enabled"], values["enabled"], now, int(panel_id)))
        return True

    def delete_panel(self, panel_id):
        row = self.get_panel(panel_id)
        if not row:
            return False
        if row["legacy_panel_id"]:
            raise ValueError("حذف 3x-ui از بخش مدیریت پنل فعلی انجام می‌شود")
        with db() as conn:
            conn.execute("DELETE FROM managed_panels WHERE id=?", (int(panel_id),))
        return True

    def load_private_config(self, panel_id):
        row = self.get_panel(panel_id)
        if not row:
            raise LookupError("پنل پیدا نشد")
        raw = dec(row["credentials_enc"]) if row["credentials_enc"] else "{}"
        try:
            credentials = json.loads(raw)
            settings = json.loads(dec(row["settings_json"]) if row["settings_json"] else "{}")
        except (TypeError, ValueError) as exc:
            raise ValueError("تنظیمات ذخیره‌شده پنل معتبر نیست") from exc
        return dict(row), credentials, settings
    def record_health(self, panel_id, status, *, latency_ms=None, api_version="", error=""):
        allowed = {"healthy", "degraded", "offline", "disabled", "not_tested"}
        if status not in allowed:
            raise ValueError("وضعیت سلامت نامعتبر است")
        now = int(time.time())
        safe_error = str(error or "")[:500]
        with db() as conn:
            conn.execute("""UPDATE managed_panels SET health_status=?,last_checked_at=?,
                last_success_at=CASE WHEN ?='healthy' THEN ? ELSE last_success_at END,
                last_error=?,updated_at=? WHERE id=?""",
                (status, now, status, now, safe_error, now, int(panel_id)))
            conn.execute("""INSERT INTO panel_health_checks
                (managed_panel_id,checked_at,status,latency_ms,api_version,error)
                VALUES(?,?,?,?,?,?)""",
                (int(panel_id), now, status, latency_ms, str(api_version or "")[:40], safe_error))

    def provider_for(self, panel_id):
        from providers import registry
        row, credentials, settings = self.load_private_config(panel_id)
        if not row["enabled"]:
            raise ValueError("این پنل غیرفعال است")
        return registry.create(row["provider_type"], dict(row), credentials, settings)

