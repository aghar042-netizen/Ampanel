"""Central logical subscription model for multi-provider subscriptions.

This module contains persistence and idempotent orchestration primitives only.
Provider I/O is deliberately injected by the caller so an unavailable provider
never causes a successful panel to be reported as failed or recreated.
"""
from __future__ import annotations

import json
import time
from typing import Callable, Iterable

from core import db


class MultiSubscriptionError(ValueError):
    pass


class MultiSubscriptionService:
    def create_record(self, *, email: str, admin_id: int, quota_bytes: int,
                      expiry_at: int, token_hash: str, targets: Iterable[dict]) -> int:
        email = str(email or "").strip()
        token_hash = str(token_hash or "").strip()
        quota_bytes, expiry_at = int(quota_bytes), int(expiry_at or 0)
        if not email or len(email) > 64 or not token_hash:
            raise MultiSubscriptionError("شناسه کاربر یا توکن اشتراک نامعتبر است")
        if quota_bytes < 0 or expiry_at < 0:
            raise MultiSubscriptionError("حجم یا تاریخ انقضا نامعتبر است")
        normalized = []
        seen = set()
        for target in targets:
            panel_id = int(target.get("managed_panel_id") or 0)
            provider = str(target.get("provider_type") or "").lower()
            resources = target.get("resources")
            if panel_id <= 0 or provider not in ("xui", "pasarguard"):
                raise MultiSubscriptionError("پنل انتخاب‌شده معتبر نیست")
            if panel_id in seen:
                raise MultiSubscriptionError("یک پنل بیش از یک بار انتخاب شده است")
            seen.add(panel_id)
            if not isinstance(resources, list) or not resources:
                raise MultiSubscriptionError("برای هر پنل حداقل یک Inbound یا Group انتخاب کنید")
            expected = "inbound" if provider == "xui" else "group"
            clean = []
            for item in resources:
                if not isinstance(item, dict) or str(item.get("type") or "") != expected:
                    raise MultiSubscriptionError("نوع منبع با Provider پنل سازگار نیست")
                rid = str(item.get("id") or "").strip()
                if not rid or len(rid) > 128:
                    raise MultiSubscriptionError("شناسه منبع نامعتبر است")
                clean.append({"id": rid, "type": expected, "name": str(item.get("name") or "")[:160]})
            normalized.append((panel_id, provider, json.dumps(clean, ensure_ascii=False, separators=(",", ":"))))
        if not normalized:
            raise MultiSubscriptionError("حداقل یک پنل باید انتخاب شود")

        now = int(time.time())
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                for panel_id, provider, _ in normalized:
                    panel = conn.execute(
                        "SELECT id,provider_type,enabled,health_status FROM managed_panels WHERE id=?",
                        (panel_id,)).fetchone()
                    if not panel or panel["provider_type"] != provider:
                        raise MultiSubscriptionError("پنل انتخاب‌شده پیدا نشد یا نوع آن تغییر کرده است")
                    if not panel["enabled"] or panel["health_status"] != "healthy":
                        raise MultiSubscriptionError("فقط پنل‌های فعال و سالم قابل انتخاب هستند")
                cur = conn.execute("""INSERT INTO multi_subscriptions
                    (client_email,admin_id,quota_bytes,expiry_at,token_hash,status,created_at,updated_at)
                    VALUES(?,?,?,?,?,'provisioning',?,?)""",
                    (email, int(admin_id or 0), quota_bytes, expiry_at, token_hash, now, now))
                sub_id = int(cur.lastrowid)
                for panel_id, provider, resources_json in normalized:
                    conn.execute("""INSERT INTO multi_subscription_panels
                        (subscription_id,managed_panel_id,provider_type,resource_selection_json,status,created_at,updated_at)
                        VALUES(?,?,?,?,'pending',?,?)""",
                        (sub_id, panel_id, provider, resources_json, now, now))
                conn.commit()
                return sub_id
            except Exception:
                conn.rollback()
                raise

    def panel_attempts(self, subscription_id: int):
        with db() as conn:
            rows = conn.execute("""SELECT sp.*,mp.name AS panel_name,mp.base_url
                FROM multi_subscription_panels sp
                JOIN managed_panels mp ON mp.id=sp.managed_panel_id
                WHERE sp.subscription_id=? ORDER BY sp.id""", (int(subscription_id),)).fetchall()
        return [dict(r) for r in rows]

    def claim_panel(self, panel_link_id: int) -> bool:
        """Claim pending/failed work; active links are never recreated on retry."""
        now = int(time.time())
        with db() as conn:
            cur = conn.execute("""UPDATE multi_subscription_panels
                SET status='creating',error_code='',error_message='',updated_at=?
                WHERE id=? AND status IN ('pending','failed')""", (now, int(panel_link_id)))
            return cur.rowcount == 1

    def mark_panel_active(self, panel_link_id: int, remote_user_id: str, remote_username: str = ""):
        now = int(time.time())
        with db() as conn:
            conn.execute("""UPDATE multi_subscription_panels SET status='active',
                remote_user_id=?,remote_username=?,error_code='',error_message='',
                updated_at=? WHERE id=? AND status='creating'""",
                (str(remote_user_id or "")[:256], str(remote_username or "")[:128], now, int(panel_link_id)))
            self._refresh_status(conn, panel_link_id)

    def mark_panel_failed(self, panel_link_id: int, code: str, safe_message: str):
        now = int(time.time())
        # Caller must pass a sanitized, user-safe message, never raw upstream response bodies.
        with db() as conn:
            conn.execute("""UPDATE multi_subscription_panels SET status='failed',
                error_code=?,error_message=?,updated_at=? WHERE id=? AND status='creating'""",
                (str(code or "provider_error")[:64], str(safe_message or "عملیات پنل ناموفق بود")[:300],
                 now, int(panel_link_id)))
            self._refresh_status(conn, panel_link_id)

    @staticmethod
    def _refresh_status(conn, panel_link_id: int):
        row = conn.execute("SELECT subscription_id FROM multi_subscription_panels WHERE id=?",
                           (int(panel_link_id),)).fetchone()
        if not row:
            return
        states = [r[0] for r in conn.execute(
            "SELECT status FROM multi_subscription_panels WHERE subscription_id=?",
            (row["subscription_id"],))]
        active = sum(x == "active" for x in states)
        failed = sum(x == "failed" for x in states)
        status = "active" if active == len(states) else ("partial" if active else ("failed" if failed else "provisioning"))
        conn.execute("UPDATE multi_subscriptions SET status=?,updated_at=? WHERE id=?",
                     (status, int(time.time()), row["subscription_id"]))

    def record_usage_delta(self, panel_link_id: int, *, event_key: str,
                           upload_delta: int, download_delta: int, sampled_at: int):
        """Apply one provider traffic delta once; duplicate polling/retries are harmless."""
        event_key = str(event_key or "").strip()
        up, down = max(0, int(upload_delta)), max(0, int(download_delta))
        if not event_key or len(event_key) > 200:
            raise MultiSubscriptionError("کلید رویداد مصرف نامعتبر است")
        with db() as conn:
            cur = conn.execute("""INSERT OR IGNORE INTO multi_subscription_usage_events
                (panel_link_id,event_key,sampled_at,upload_delta_bytes,download_delta_bytes,created_at)
                VALUES(?,?,?,?,?,?)""",
                (int(panel_link_id), event_key, int(sampled_at), up, down, int(time.time())))
            if not cur.rowcount:
                return False
            conn.execute("""UPDATE multi_subscription_panels SET
                upload_bytes=upload_bytes+?,download_bytes=download_bytes+?,
                sampled_at=MAX(sampled_at,?),updated_at=? WHERE id=?""",
                (up, down, int(sampled_at), int(time.time()), int(panel_link_id)))
            row = conn.execute("""SELECT s.id,s.quota_bytes,
                COALESCE(SUM(p.upload_bytes+p.download_bytes),0) used
                FROM multi_subscriptions s JOIN multi_subscription_panels p ON p.subscription_id=s.id
                WHERE p.id=? GROUP BY s.id""", (int(panel_link_id),)).fetchone()
            if row:
                if row["quota_bytes"] > 0 and row["used"] >= row["quota_bytes"]:
                    conn.execute("UPDATE multi_subscriptions SET status='exhausted',updated_at=? WHERE id=?",
                                 (int(time.time()), row["id"]))
                else:
                    conn.execute("UPDATE multi_subscriptions SET last_usage_sync_at=?,updated_at=? WHERE id=?",
                                 (int(sampled_at), int(time.time()), row["id"]))
            return True

    def summary(self, subscription_id: int):
        with db() as conn:
            sub = conn.execute("SELECT * FROM multi_subscriptions WHERE id=?",
                               (int(subscription_id),)).fetchone()
            if not sub:
                return None
            panels = conn.execute("""SELECT id,managed_panel_id,provider_type,remote_user_id,
                remote_username,status,error_code,error_message,upload_bytes,download_bytes,sampled_at
                FROM multi_subscription_panels WHERE subscription_id=? ORDER BY id""",
                (int(subscription_id),)).fetchall()
        used = sum(int(p["upload_bytes"] or 0) + int(p["download_bytes"] or 0) for p in panels)
        quota = int(sub["quota_bytes"])
        return {
            "id": int(sub["id"]), "email": sub["client_email"], "admin_id": int(sub["admin_id"]),
            "quota_bytes": quota, "used_bytes": used,
            "remaining_bytes": max(0, quota-used) if quota else 0,
            "expiry_at": int(sub["expiry_at"]), "status": sub["status"],
            "last_usage_sync_at": int(sub["last_usage_sync_at"]),
            "panels": [dict(p) for p in panels],
        }
