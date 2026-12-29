"""Owner-only Telegram management bot (long polling, off by default).

It never touches the database for client changes itself: every action goes through the
panel's own HTTP endpoints (``api``), so validation, multi-panel sync and audit still apply.
"""
import html
import json
import math
import secrets
import threading
import time
from urllib.parse import quote

DAY_MS = 86_400_000


def qr_card(text):
    """QR of a link, drawn on this server (the link never goes to an online QR service): a white padded panel on a navy card."""
    import io
    import qrcode
    from PIL import Image, ImageDraw
    buf = io.BytesIO()
    qrcode.make(text, box_size=10, border=2).save(buf, format="PNG")
    qr = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    pad = 56
    w, h = qr.size[0] + 2 * pad, qr.size[1] + 2 * pad
    card = Image.new("RGB", (w, h), (12, 16, 30))
    ImageDraw.Draw(card).rounded_rectangle((16, 16, w - 16, h - 16), radius=44, fill=(255, 255, 255))
    card.paste(qr, (pad, pad))
    out = io.BytesIO()
    card.save(out, format="PNG")
    return out.getvalue()


class AdminBot:
    PREFIX = "adminbot"

    def __init__(self, get, put, enc, dec, call, api, log):
        self.get, self.put, self.enc, self.dec = get, put, enc, dec
        self.call, self.api, self.log = call, api, log
        self.pending = {}          # one-time confirmations: nonce -> (user, seq, action, ts)
        self.broadcast_drafts = {} # admin chat -> draft {text, photo, button_text, button_url}

    def enabled(self):
        return self.get(self.PREFIX + "_enabled") == "1"

    def token(self):
        raw = self.get(self.PREFIX + "_token")
        return self.dec(raw) if raw else ""

    def admins(self):
        return {x for x in self.get(self.PREFIX + "_admins").replace(",", " ").split() if x.isdigit()}

    def other_prefixes(self):
        return {"adminbot", "salebot"} - {self.PREFIX}

    def state(self):
        return dict(enabled=self.enabled(), token_set=bool(self.get(self.PREFIX + "_token")),
                    admins=" ".join(sorted(self.admins())), error=self.get(self.PREFIX + "_error"))

    def save(self, d):
        token = str(d.get("token") or "").strip()
        ids = str(d.get("admins") or "").replace(",", " ").split()
        on = bool(d.get("enabled"))
        if any(not x.isdigit() for x in ids):
            return "آیدی تلگرام فقط عدد است"
        if token and (":" not in token or " " in token):
            return "توکن ربات نامعتبر است"
        if on and not (ids and (token or self.get(self.PREFIX + "_token"))):
            return "برای روشن کردن، توکن و حداقل یک آیدی عددی لازم است"
        other = self.get("telegram_token")
        if token and other and self.dec(other) == token:
            return "توکن ربات مدیریت باید با ربات بکاپ فرق داشته باشد"
        k = self.PREFIX
        for o in self.other_prefixes():
            if token and self.get(o + "_token") and self.dec(self.get(o + "_token")) == token:
                return "هر ربات باید توکن جدا داشته باشد"
        vals = {k + "_enabled": "1" if on else "0", k + "_admins": " ".join(ids), k + "_error": ""}
        if token:
            vals.update({k + "_token": self.enc(token), k + "_offset": "0"})
        self.put(vals)
        return None

    def test(self):
        status, j = self.call(self.token(), "getMe", timeout=(8, 15))
        if not j.get("ok"):
            raise ValueError(j.get("description") or f"HTTP {status}")
        for chat in self.admins():
            self.send(chat, "✅ ربات مدیریت AMPanel وصل است. /start را بزنید.")
        return j["result"].get("username", "")

    # ---------- Telegram I/O ----------
    def send_sub_card(self, chat, link, caption, keys=None):
        """Subscription link as a QR photo with the link in the caption; plain text if the photo cannot be sent."""
        text = f"{caption}\n\n🔗 لینک ساب:\n<code>{html.escape(link)}</code>"
        try:
            png = qr_card(link)
        except Exception:
            self.log.exception("QR card failed; sending the link as text")
            return self.send(chat, text, keys)
        markup = {"inline_keyboard": [[{"text": t, "callback_data": c} for t, c in row] for row in (keys or [])]} if keys else None
        data = {"chat_id": chat, "caption": text[:1000], "parse_mode": "HTML"}
        if markup:
            data["reply_markup"] = json.dumps(markup)
        status, res = self.call(self.token(), "sendPhoto", timeout=(8, 20), data=data,
                                files={"photo": ("subscription-qr.png", png, "image/png")})
        if not (isinstance(res, dict) and res.get("ok")):
            self.send(chat, text, keys)

    @staticmethod
    def _btn(text, c):
        """One inline button: 'webapp:https://…' opens a Telegram Mini App, 'https://…' a link, anything else is a callback."""
        c = str(c)
        if c.startswith("webapp:https://"):
            return {"text": text, "web_app": {"url": c[7:]}}
        return {"text": text, ("url" if c.startswith(("https://", "tg://")) else "callback_data"): c}

    def send(self, chat, text, keys=None, kbd=None):
        """keys = inline buttons under the message; kbd = rows of labels for the keyboard that stays at the bottom of the chat
        (Telegram allows only one of the two per message, inline buttons win)."""
        data = dict(chat_id=chat, text=text[:4000], parse_mode="HTML", disable_web_page_preview=True)
        if keys:
            data["reply_markup"] = {"inline_keyboard": [[self._btn(*item) for item in row] for row in keys]}
        elif kbd:
            # Telegram Bot API 9.4 supports primary/success/danger styling on reply-keyboard buttons too.
            keyboard = []
            for row in kbd:
                buttons = []
                for item in row:
                    if isinstance(item, (tuple, list)):
                        text, style = item[0], (item[1] if len(item) > 1 else None)
                    else:
                        text, style = item, None
                    button = {"text": text}
                    if style in ("primary", "success", "danger"):
                        button["style"] = style
                    buttons.append(button)
                keyboard.append(buttons)
            data["reply_markup"] = {"keyboard": keyboard, "resize_keyboard": True, "is_persistent": True}
        self.call(self.token(), "sendMessage", timeout=(8, 20), json=data)

    def start(self):
        threading.Thread(target=self._loop, name="ampanel-" + self.PREFIX, daemon=True).start()

    def _loop(self):
        while True:
            try:
                if not self.enabled() or not self.token():
                    time.sleep(5)
                    continue
                self.poll()
            except Exception as e:                      # keep the thread alive; show the reason in the panel
                self.log.warning("adminbot: %s", type(e).__name__)
                try:
                    self.put({self.PREFIX + "_error": str(e)[:200]})
                except Exception:
                    pass
                time.sleep(15)

    def poll(self):
        offset = int(self.get(self.PREFIX + "_offset") or 0)
        status, j = self.call(self.token(), "getUpdates", timeout=(8, 40), json=dict(
            offset=offset, timeout=25, allowed_updates=["message", "callback_query"]))
        if not j.get("ok"):
            # 409 = the token has a webhook or another poller; never delete it for the owner
            raise ValueError("این توکن جای دیگری استفاده می‌شود (webhook)" if status == 409
                             else j.get("description") or f"HTTP {status}")
        if self.get(self.PREFIX + "_error"):
            self.put({self.PREFIX + "_error": ""})
        for u in j.get("result") or []:
            self.put({self.PREFIX + "_offset": u["update_id"] + 1})   # before handling: never replay an action
            if not self.enabled():
                return
            try:
                self.handle(u)
            except Exception:
                self.log.exception("adminbot update failed")
                chat = ((u.get("message") or u.get("callback_query") or {}).get("from") or {}).get("id")
                if str(chat) in self.admins():
                    self.send(chat, "❌ انجام نشد؛ لاگ پنل را بررسی کنید.")

    # ---------- commands ----------
    def handle(self, u):
        cb = u.get("callback_query")
        msg = cb.get("message") if cb else u.get("message")
        uid = str(((cb or msg or {}).get("from") or {}).get("id", ""))
        chat = (msg or {}).get("chat") or {}
        if cb:
            self.call(self.token(), "answerCallbackQuery", timeout=(8, 10), json={"callback_query_id": cb["id"]})
        if chat.get("type") != "private":
            return
        if uid not in self.admins():
            if not cb:
                self.send(uid, f"دسترسی ندارید. آیدی شما: <code>{uid}</code>")
            return
        if cb:
            return self.button(uid, cb.get("data", ""))
        text = str(msg.get("text") or "").strip()
        if uid in self.broadcast_drafts:
            draft = self.broadcast_drafts.get(uid) or {}
            step = draft.get("step")
            if step and text and text not in ("/cancel", "لغو"):
                if step == "button_text":
                    draft["button_text"] = text[:64]
                    draft["step"] = "button_url"
                    return self.send(uid, "لینک مقصد دکمه را وارد کنید. برای رفتن به ربات و اجرای تست، لینک دیپ‌لینک تست ربات را وارد کنید؛ مثلا https://t.me/YourBot?start=test")
                if step == "button_url":
                    url = text.strip()
                    if not (url.startswith("https://") or url.startswith("tg://")) or len(url) > 512:
                        return self.send(uid, "لینک نامعتبر است. لینک باید با https:// یا tg:// شروع شود؛ دوباره وارد کنید.")
                    draft["button_url"] = url
                    draft.pop("step", None)
                    return self._broadcast_preview(uid)
            return self.broadcast_message_step(uid, msg)
        if text in ("/start", "/menu", "/help"):
            return self.send(uid, "🛠 <b>مدیریت AMPanel</b>\nبرای جستجو، اسم کاربر (یا بخشی از آن) را بفرستید.",
                             [[("📊 وضعیت", "stats"), ("⏳ رو به اتمام", "ending")], [("📣 پیام همگانی", "broadcast")], [("⚙️ ربات", "bot")]])
        if text and not text.startswith("/"):
            found = [c for c in self.clients() if text.casefold() in c["email"].casefold()]
            return self.listing(uid, found, "نتیجه")

    # ---------- broadcast composer (text/photo + optional URL button) ----------
    def broadcast_message_step(self, chat, msg):
        draft = self.broadcast_drafts.get(chat) or {}
        text = str(msg.get("text") or "").strip()
        photos = msg.get("photo") or []
        if photos:
            draft["photo"] = photos[-1].get("file_id", "")
            draft["text"] = str(msg.get("caption") or "").strip()[:1000]
            draft["kind"] = "photo"
        elif text and text not in ("/cancel", "لغو"):
            draft["text"] = text[:4000]
            draft["kind"] = "text"
        elif text in ("/cancel", "لغو"):
            self.broadcast_drafts.pop(chat, None)
            return self.send(chat, "ارسال همگانی لغو شد.", [[("📣 پیام همگانی", "broadcast")], [("🏠 منوی اصلی", "menu")]])
        else:
            return self.send(chat, "لطفاً متن پیام یا یک عکس (همراه کپشن اختیاری) ارسال کنید.")
        self.broadcast_drafts[chat] = draft
        return self.send(chat, "پیام دریافت شد. می‌خواهید دکمه زیر پست هم اضافه شود؟",
                         [[("➕ افزودن دکمه", "bc:addbtn"), ("بدون دکمه", "bc:nobtn")], [("❌ لغو", "bc:cancel")]])

    def _broadcast_preview(self, chat):
        draft = self.broadcast_drafts.get(chat) or {}
        if not draft.get("text") and not draft.get("photo"):
            return self.send(chat, "محتوای پیام خالی است؛ دوباره از منو شروع کنید.")
        keys = [[(draft["button_text"], draft["button_url"])] ] if draft.get("button_text") and draft.get("button_url") else None
        preview = "📝 <b>پیش‌نمایش پیام همگانی</b>\n\n" + (draft.get("text") or "<i>عکس بدون کپشن</i>")
        if draft.get("photo"):
            data = {"chat_id": chat, "photo": draft["photo"], "caption": preview[:1000], "parse_mode": "HTML"}
            if keys:
                data["reply_markup"] = json.dumps({"inline_keyboard": [[self._btn(t, u) for t, u in row] for row in keys]}, ensure_ascii=False)
            self.call(self.token(), "sendPhoto", timeout=(8, 20), json=data)
        else:
            self.send(chat, preview, keys)
        return self.send(chat, "اگر پیش‌نمایش درست است، ارسال برای مشتریان ربات را تأیید کنید.",
                         [[("✅ ارسال برای همه", "bc:send"), ("✏️ از نو", "bc:restart")], [("❌ لغو", "bc:cancel")]])

    def broadcast_targets(self):
        # Customer IDs are shared with the sales bot's customer registry, so this targets actual bot users.
        prefix = "salebot_"
        raw = self.get(prefix + "customers") or "{}"
        blocked_raw = self.get(prefix + "blocked") or "[]"
        try:
            customers = json.loads(raw) or {}
            blocked = set(json.loads(blocked_raw) or [])
        except (TypeError, ValueError):
            return []
        return [str(cid) for cid in customers if str(cid).isdigit() and str(cid) not in blocked]

    def _send_broadcast_item(self, chat, draft):
        rows = [[self._btn(draft["button_text"], draft["button_url"])]] if draft.get("button_text") and draft.get("button_url") else None
        markup = {"inline_keyboard": rows} if rows else None
        if draft.get("photo"):
            data = {"chat_id": chat, "photo": draft["photo"]}
            if draft.get("text"):
                data.update(caption=draft["text"][:1000], parse_mode="HTML")
            if markup:
                data["reply_markup"] = json.dumps(markup, ensure_ascii=False)
            status, result = self.call(self.token(), "sendPhoto", timeout=(8, 20), json=data)
        else:
            data = dict(chat_id=chat, text=draft.get("text", "")[:4000], parse_mode="HTML", disable_web_page_preview=True)
            if markup:
                data["reply_markup"] = markup
            status, result = self.call(self.token(), "sendMessage", timeout=(8, 20), json=data)
        return bool(isinstance(result, dict) and result.get("ok"))

    def _broadcast_run(self, targets, draft):
        sent = failed = 0
        for target in targets:
            try:
                if self._send_broadcast_item(target, draft):
                    sent += 1
                else:
                    failed += 1
            except Exception:
                failed += 1
            time.sleep(0.06)
        return sent, failed

    def clients(self):
        code, j = self.api("GET", "/api/clients")
        if code != 200:
            raise ValueError("client list failed")
        return j

    @staticmethod
    def days_left(c):
        exp = int(c.get("expiry") or 0)
        if exp == 0:
            return None
        ms = -exp if exp < 0 else exp - time.time() * 1000
        return max(0, math.ceil(ms / DAY_MS))

    def listing(self, chat, rows, title):
        if not rows:
            return self.send(chat, "موردی پیدا نشد.")
        keys = [[(c["email"][:50], f"v:{c['seq']}")] for c in rows if c.get("seq")][:15]
        note = "\n(فقط کاربران ثبت‌شده در AMPanel؛ حداکثر ۱۵ مورد)"
        self.send(chat, f"<b>{title}: {len(rows)}</b>{note}", keys)

    def card(self, chat, c):
        d, vol, used = self.days_left(c), float(c.get("volume") or 0), float(c.get("used") or 0)
        s = c["seq"]
        self.send(chat, f"👤 <code>{html.escape(c['email'])}</code>\n"
                  f"وضعیت: {'✅ فعال' if c.get('enable') else '⛔ غیرفعال'}\n"
                  f"مصرف: {used:.2f} از {f'{vol:g} GB' if vol else 'نامحدود'}\n"
                  f"روز باقی‌مانده: {'نامحدود' if d is None else d}\n"
                  f"پنل: {html.escape(str(c.get('panel') or '-'))}",
                  [[("➕ ۳۰ روز", f"a:days:{s}"), ("➕ ۱۰ گیگ", f"a:gb:{s}")],
                   [("⛔ قطع" if c.get("enable") else "✅ فعال‌سازی", f"a:{'off' if c.get('enable') else 'on'}:{s}")],
                   [("🔗 لینک ساب", f"sub:{s}"), ("📄 کانفیگ‌ها", f"cfg:{s}")]])

    def button(self, chat, data):
        kind, _, arg = data.partition(":")
        if kind == "menu":
            return self.send(chat, "🛠 <b>مدیریت AMPanel</b>\nبرای جستجو، اسم کاربر (یا بخشی از آن) را بفرستید.",
                             [[("📊 وضعیت", "stats"), ("⏳ رو به اتمام", "ending")], [("📣 پیام همگانی", "broadcast")], [("⚙️ ربات", "bot")]])
        if kind == "broadcast":
            self.broadcast_drafts[chat] = {}
            return self.send(chat, "📣 <b>ارسال پیام همگانی</b>\nمتن پیام را بفرستید یا عکس همراه کپشن اختیاری ارسال کنید.\nبرای لغو: /cancel")
        if kind == "bc":
            draft = self.broadcast_drafts.get(chat)
            if not draft:
                return self.send(chat, "فرایند ارسال پیدا نشد. دوباره از منو شروع کنید.")
            if arg == "cancel":
                self.broadcast_drafts.pop(chat, None)
                return self.send(chat, "ارسال لغو شد.", [[("🏠 منوی اصلی", "menu")]])
            if arg == "restart":
                self.broadcast_drafts[chat] = {}
                return self.send(chat, "پیام جدید را ارسال کنید (متن یا عکس همراه کپشن).")
            if arg == "addbtn":
                draft["step"] = "button_text"
                return self.send(chat, "اسم دکمه را وارد کنید. مثلا: 🧪 تست رایگان")
            if arg == "nobtn":
                draft.pop("button_text", None); draft.pop("button_url", None)
                return self._broadcast_preview(chat)
            if arg == "send":
                targets = self.broadcast_targets()
                if not targets:
                    self.broadcast_drafts.pop(chat, None)
                    return self.send(chat, "مشتری‌ای برای ارسال پیدا نشد؛ مطمئن شوید کاربران در ربات فروش ثبت شده‌اند.")
                snapshot = dict(draft)
                self.broadcast_drafts.pop(chat, None)
                threading.Thread(target=self._broadcast_run, args=(targets, snapshot), name="ampanel-adminbot-broadcast", daemon=True).start()
                return self.send(chat, f"🚀 ارسال پیام همگانی آغاز شد.\nتعداد گیرندگان: {len(targets)}")
        if kind == "bot":
            return self.send(chat, "ربات روشن است. بعد از خاموش کردن، فقط از داخل پنل روشن می‌شود.",
                             [[("خاموش کردن ربات", "stop")]])
        if kind == "stop":
            self.send(chat, "ربات خاموش شد.")
            return self.put({self.PREFIX + "_enabled": "0"})
        if kind in ("stats", "ending"):
            rows = self.clients()
            ending = [c for c in rows if (self.days_left(c) is not None and self.days_left(c) <= 3)
                      or (float(c.get("volume") or 0) > 0 and float(c.get("used") or 0) >= 0.9 * float(c["volume"]))]
            if kind == "ending":
                return self.listing(chat, ending, "رو به اتمام")
            return self.send(chat, f"📊 کاربران: {len(rows)}\nفعال: {sum(bool(c.get('enable')) for c in rows)}\n"
                                   f"رو به اتمام: {len(ending)}")
        if kind == "ok":
            item = self.pending.pop(arg, None)          # single use: a double tap cannot renew twice
            if not item or item[0] != chat or time.time() - item[3] > 120:
                return self.send(chat, "این درخواست منقضی شده است.")
            return self.apply(chat, item[1], item[2])
        action = ""
        if kind == "a":
            action, _, arg = arg.partition(":")
        c = next((x for x in self.clients() if str(x.get("seq")) == arg), None)
        if not c:
            return self.send(chat, "کاربر پیدا نشد.")
        path = "/api/clients/" + quote(c["email"], safe="")
        if kind == "v":
            return self.card(chat, c)
        if kind == "sub":
            code, j = self.api("GET", path + "/sub")
            link = j.get("link", "") if code == 200 and isinstance(j, dict) else ""
            if not link:
                return self.send(chat, "❌ " + html.escape(str(j.get("error", code))))
            return self.send_sub_card(chat, link, "🔗 سرویس " + html.escape(c["email"]))
        if kind == "cfg":
            code, j = self.api("GET", path + "/configs")
            links = j.get("links") or j.get("configs") or [] if isinstance(j, dict) else []
            if code != 200 or not links:
                return self.send(chat, "کانفیگی دریافت نشد.")
            for link in links[:10]:
                link = link.get("link", "") if isinstance(link, dict) else str(link)
                self.send(chat, f"<code>{html.escape(link)}</code>")
            return
        label = {"days": "افزودن ۳۰ روز", "gb": "افزودن ۱۰ گیگ", "off": "قطع", "on": "فعال‌سازی"}.get(action)
        if label:
            nonce = secrets.token_hex(8)
            self.pending[nonce] = (chat, arg, action, time.time())
            self.send(chat, f"{label} برای <code>{html.escape(c['email'])}</code>؟", [[("تأیید", f"ok:{nonce}")]])

    def apply(self, chat, seq, action):
        c = next((x for x in self.clients() if str(x.get("seq")) == seq), None)
        if not c:
            return self.send(chat, "کاربر پیدا نشد.")
        if action == "days":
            left = self.days_left(c)
            if left is None:
                return self.send(chat, "انقضای این کاربر نامحدود است.")
            body = {"days": left + 30, "start_after_first_use": int(c.get("expiry") or 0) < 0}
        elif action == "gb":
            if not float(c.get("volume") or 0):
                return self.send(chat, "حجم این کاربر نامحدود است.")
            body = {"volume": float(c["volume"]) + 10}
        else:
            body = {"enable": action == "on"}
        code, j = self.api("PUT", "/api/clients/" + quote(c["email"], safe=""), body)
        if code >= 300:
            return self.send(chat, "❌ " + html.escape(str(j.get("error", code))))
        self.send(chat, "⏳ ثبت شد ولی هنوز در صف است." if j.get("pending") else "✅ انجام شد.")
