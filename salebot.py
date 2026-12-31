"""Single customer bot (long polling, off by default): buy a service, free test, my services, renew, support."""
import html, json, math, re, secrets, threading, time
from urllib.parse import quote

from adminbot import AdminBot, qr_card

esc = html.escape


DEFAULT_WELCOME = "👋 خوش آمدید! یکی از گزینه‌ها را انتخاب کنید."

# The keyboard that stays at the bottom of the chat, exactly as the rows look on the customer's screen (left to right).
# (label, button kind). A button only appears while its feature is on (see SaleBot.kbd_visible); empty rows disappear.
KBD_LAYOUT = [
    [("🧪 تست رایگان", "test")],
    [("🎁 اشتراک هدیه", "gift")],
    [("🧾 حساب کاربری", "acc"), ("🛒 خرید سرویس", "newbuy"), ("📞 پشتیبانی", "help")],
    [("✨ مینی‌اپ فروشگاه", "shop"), ("🤝 دعوت", "ref")],
    [("💰 کیف پول", "wal")],
    [("🎡 گردونه شانس", "wheel"), ("📚 آموزش", "edu")],
    [("⚙️ تنظیمات ربات", "bset")],
]
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


class _PersistentWaiting(dict):
    """A tiny dict-compatible checkout state store; every mutation is persisted."""
    def __init__(self, initial, save):
        super().__init__(initial or {})
        self._save = save
        self._guard = threading.RLock()

    def _flush(self):
        self._save({k: [v[0], v[1]] for k, v in self.items()})

    def __setitem__(self, key, value):
        with self._guard:
            super().__setitem__(str(key), tuple(value))
            self._flush()

    def pop(self, key, *default):
        with self._guard:
            value = super().pop(key, *default)
            self._flush()
            return value

    def setdefault(self, key, default=None):
        with self._guard:
            if key not in self:
                super().__setitem__(str(key), tuple(default) if default is not None else default)
                self._flush()
            return super().get(key)

    def clear(self):
        with self._guard:
            super().clear()
            self._flush()



class SaleBot(AdminBot):
    PREFIX = "salebot"

    def __init__(self, *a, admin_id=0, admin_ok=None, siblings=None, public_url=""):
        """admin_id=0 is the owner's bot; otherwise it is that admin's own bot (own settings, own token,
        and every action runs through the panel API as that admin, so quotas and permissions apply)."""
        super().__init__(*a)
        self.admin_id = int(admin_id or 0)
        self.public_url = public_url if callable(public_url) else str(public_url or "").strip().rstrip("/")
        self.PREFIX = "salebot" if not self.admin_id else f"salebota{self.admin_id}"
        self.P = self.PREFIX + "_"
        self.admin_ok, self.siblings = admin_ok, siblings or (lambda: [])
        self.lock, self.checked = threading.RLock(), 0
        try:
            saved_waiting = self.load("waiting", {})
            saved_waiting = {str(k): (v[0], v[1]) for k, v in saved_waiting.items()
                             if isinstance(v, (list, tuple)) and len(v) == 2 and isinstance(v[1], dict)}
        except Exception:
            saved_waiting = {}
        self.waiting = _PersistentWaiting(saved_waiting, lambda value: self.store("waiting", value))
        self.joined = {}          # chat -> time of the last successful channel-membership check
        self.top, self.wlock = {}, threading.Lock()         # chat -> 0 (waiting for the top-up amount) or the amount (waiting for the receipt)
        self.coding, self.clock = set(), threading.Lock()   # chats about to send a discount code; guards the codes table
        self.tkwait = set()       # chats whose next text message goes to support (step 2: support tickets)
        self.tkreply = {}         # admin chat -> ticket id it is answering (button flow)
        self.admin_wait = {}      # admin chat -> interactive admin action awaiting details
        self.custom_volume_wait = set()  # customer chats awaiting a custom GB amount
        self.xfer = {}            # chat -> wallet transfer in progress (step: to / amt / ok)
        self.spinlock, self.mbtry = threading.Lock(), 0     # wheel of fortune spins; last try to set the chat menu button

    def enabled(self):
        return super().enabled() and (not self.admin_id or not self.admin_ok or self.admin_ok(self.admin_id))

    def other_prefixes(self):
        return ({"adminbot", "salebot"} | set(self.siblings())) - {self.PREFIX}

    def load(self, key, default):
        return json.loads(self.get(self.P + key) or "null") or default

    def store(self, key, value):
        self.put({self.P + key: json.dumps(value, ensure_ascii=False)})

    def send(self, chat, text, keys=None, kbd=None):
        """Apply administrator-defined labels to inline actions and reply-keyboard buttons."""
        try:
            entries = self.sales().get("menu", {}).get("button_overrides") or []
            by_key = {str(x.get("key") or ""): x for x in entries if isinstance(x, dict)}
        except Exception:
            by_key = {}
        if keys:
            cooked = []
            for row in keys:
                out = []
                for item in row:
                    if not isinstance(item, (tuple, list)) or len(item) < 2:
                        out.append(item); continue
                    label, action = str(item[0]), str(item[1])
                    prefix = action.split(":", 1)[0]
                    spec = by_key.get("cb:" + prefix) or by_key.get("label:" + label)
                    out.append((spec.get("label") if spec else label, action))
                cooked.append(out)
            keys = cooked
        if kbd:
            cooked = []
            for row in kbd:
                out = []
                for item in row:
                    label = str(item[0]) if isinstance(item, (tuple, list)) else str(item)
                    style = item[1] if isinstance(item, (tuple, list)) and len(item) > 1 else "primary"
                    spec = by_key.get("label:" + label)
                    if spec:
                        label, style = spec.get("label") or label, spec.get("style") or style
                    out.append((label, style))
                cooked.append(out)
            kbd = cooked
        return super().send(chat, text, keys=keys, kbd=kbd)

    # ---------- products (plans) ----------
    @staticmethod
    def money(v):
        return f"{int(v):,} تومان"

    @staticmethod
    def digits(text):
        d = "".join(ch for ch in str(text or "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")) if ch.isdigit())
        return int(d) if d else 0

    def plan_list(self):
        """Every product (active or not) as edited in the dashboard; falls back to the old 'GB | days | price' text."""
        raw = self.get(self.P + "plans_json")
        if raw:
            try:
                return json.loads(raw)
            except ValueError:
                pass
        out = []
        for line in self.get(self.P + "plans").splitlines():
            p = [x.strip() for x in line.split("|")]
            if len(p) == 3 and p[0].isdigit() and p[1].isdigit() and p[2]:
                out.append(dict(pid=secrets.token_hex(3), name="", gb=int(p[0]), days=int(p[1]),
                                price=self.digits(p[2]), active=True))
        return out[:20]

    def plans(self):
        """Active products as the buy buttons / orders use them."""
        return [dict(pid=p["pid"], name=p.get("name", ""), gb=p["gb"], days=p["days"], amount=p["price"],
                     price=self.money(p["price"]), panel=self.panel_ok(p.get("panel")), coef=self.coef_ok(p.get("coef", 1)))
                for p in self.plan_list() if p.get("active", True)][:12]

    def save_plans(self, items):
        # Validate the complete submitted collection before writing anything. This avoids
        # partially saved or ambiguous product configurations from malformed dashboard data.
        if not isinstance(items, list):
            return "فهرست محصولات نامعتبر است"
        if len(items) > 20:
            return "حداکثر ۲۰ محصول می‌توانید ثبت کنید"
        out, seen_ids = [], set()
        for it in items:
            if not isinstance(it, dict):
                return "اطلاعات یکی از محصولات نامعتبر است"
            try:
                gb_raw = str(it.get("gb") if it.get("gb") is not None else 0).replace(",", ".").strip()
                gb = float(gb_raw)
                days = int(float(str(it.get("days") if it.get("days") is not None else 0).replace(",", "").strip()))
                price = int(float(str(it.get("price") if it.get("price") is not None else 0).replace(",", "").strip()))
            except (TypeError, ValueError, OverflowError):
                return "حجم، مدت و قیمت باید عدد معتبر باشند"
            if not math.isfinite(gb) or gb < 0 or days < 0 or price < 0 or gb > 100000 or days > 3650 or price > 10**10:
                return "مقدار حجم، مدت یا قیمت نامعتبر است"
            pid = str(it.get("pid") or secrets.token_hex(6)).strip()[:12]
            if not pid or pid in seen_ids:
                return "شناسه محصولات تکراری یا نامعتبر است؛ صفحه را تازه‌سازی و دوباره ذخیره کنید"
            seen_ids.add(pid)
            if self.panel_half(it.get("panel")):
                return "برای محصول «%s» پنل انتخاب شده ولی هیچ اینباند/گروهی تیک نخورده است" % (str(it.get("name") or gb)[:30])
            out.append(dict(pid=pid, name=str(it.get("name") or "").strip()[:40],
                            gb=int(gb) if gb == int(gb) else gb, days=days, price=price, active=bool(it.get("active", True)),
                            panel=self.panel_ok(it.get("panel")), coef=self.coef_ok(it.get("coef", 1))))
        before = {p.get("pid"): bool(p.get("active", True)) for p in self.plan_list()}
        self.put({self.P + "plans_json": json.dumps(out, ensure_ascii=False), self.P + "plans": ""})
        woke = [p for p in out if p["active"] and not before.get(p["pid"], True) and before.get(p["pid"]) is False]
        for p in woke:
            self.wait_release(p)
        return None

    # ---------- product waitlist (ShopVPN idea, roadmap step 4) ----------
    WL_MAX = 500

    def wait_add(self, chat, pid):
        with self.lock:
            wl = self.load("waitlist", {})
            lst = wl.setdefault(str(pid), [])
            if chat not in lst:
                lst.append(chat)
            wl[str(pid)] = lst[-self.WL_MAX:]
            self.store("waitlist", wl)
            return len(wl[str(pid)])

    def wait_release(self, plan):
        """The product came back: tell everyone who waited for it (one quick-buy button), in a background thread."""
        with self.lock:
            wl = self.load("waitlist", {})
            chats = wl.pop(str(plan["pid"]), [])
            self.store("waitlist", wl)
        if not chats:
            return
        blocked = set(self.load("blocked", []))
        text = f"🎉 <b>{esc(plan.get('name') or self.label(plan))}</b> دوباره موجود شد."
        keys = [[("🛒 خرید همین پلن", f"bp:{plan['pid']}")]]

        def run():
            for chat in chats:
                if chat in blocked:
                    continue
                try:
                    self.send(chat, text, keys)
                except Exception:
                    pass
                time.sleep(0.06)
        threading.Thread(target=run, name="ampanel-salebot-waitlist", daemon=True).start()

    # ---------- dashboard data ----------
    def order_amount(self, o):
        return int(o.get("amount") if o.get("amount") is not None else self.digits(o.get("price")))

    def dashboard(self):
        orders, customers = self.load("orders", []), self.load("customers", {})
        tests, links, blocked = self.load("tests", {}), self.load("links", {}), set(self.load("blocked", []))
        now = int(time.time())
        done = [o for o in orders if o["status"] == "approved"]
        day = lambda ts: int(ts) // 86400
        today = day(now)
        spent, bought = {}, {}
        for o in done:
            spent[o["chat"]] = spent.get(o["chat"], 0) + self.order_amount(o)
            bought[o["chat"]] = bought.get(o["chat"], 0) + 1
        series = []
        for i in range(13, -1, -1):
            d = today - i
            sel = [o for o in done if day(o.get("done") or o["ts"]) == d]
            series.append(dict(d=time.strftime("%m/%d", time.gmtime(d * 86400)), orders=len(sel),
                               revenue=sum(self.order_amount(o) for o in sel),
                               joined=sum(1 for c in customers.values() if day(c.get("t0", 0)) == d)))
        stats = dict(
            customers=len(customers), new_7d=sum(1 for c in customers.values() if now - c.get("t0", 0) < 7 * 86400),
            buyers=len(bought), orders=len(orders), pending=sum(o["status"] == "pending" for o in orders),
            approved=len(done), rejected=sum(o["status"] == "rejected" for o in orders),
            revenue=sum(self.order_amount(o) for o in done),
            revenue_30d=sum(self.order_amount(o) for o in done if now - (o.get("done") or o["ts"]) < 30 * 86400),
            revenue_today=sum(self.order_amount(o) for o in done if day(o.get("done") or o["ts"]) == today),
            tests=len(tests), services=sum(len(v) for v in links.values()), blocked=len(blocked))
        rows = []
        for chat, c in customers.items():
            rows.append(dict(chat=chat, name=c.get("n", ""), username=c.get("u", ""), first=c.get("t0", 0), last=c.get("t1", 0),
                             services=len(links.get(chat, [])), orders=bought.get(chat, 0), spent=spent.get(chat, 0),
                             test=chat in tests, blocked=chat in blocked))
        rows.sort(key=lambda r: -r["last"])
        shown = []
        for o in orders[-200:][::-1]:
            c = customers.get(o["chat"], {})
            shown.append(dict({k: v for k, v in o.items() if k != "file"}, amount=self.order_amount(o), receipt=bool(o.get("file")),
                              kind="renew" if o.get("email") and not o.get("created") else "new",
                              customer=c.get("n") or o["chat"], username=c.get("u", "")))
        return dict(stats=stats, series=series, customers=rows[:300], orders=shown)

    def state(self):
        agency_orders = []
        for order in self.load("agency_orders", [])[-200:][::-1]:
            # Never expose encrypted credentials or receipt file IDs through the dashboard state.
            agency_orders.append({**{k: v for k, v in order.items() if k not in ("password_enc", "file")},
                                  "receipt": bool(order.get("file")), "file_kind": order.get("file_kind", "photo")})
        return dict(super().state(), plan_list=self.plan_list(), payment=self.get(self.P + "payment"),
                    support=self.get(self.P + "support"), welcome=self.get(self.P + "welcome") or DEFAULT_WELCOME, report_on=self.report_settings()[0], report_hour=self.report_settings()[1], **self.dashboard(),
                    service=self.load("service", {}), sales=self.sales(), codes=self.code_rows(),
                    agency_products=self.load("agency_products", [])[:100], agency_categories=self.agency_categories(), agency_custom=self.load("agency_custom", {}), agency_routing=self.load("agency_routing", {}), agency_orders=agency_orders,
                    wallet_info=dict(total=sum(self.load("wallet", {}).values()), holders=sum(1 for v in self.load("wallet", {}).values() if v),
                                     pending=sum(1 for t in self.load("topups", []) if t["status"] == "pending")), wallet_transactions=self.wallet_transactions(), sales_stats=self.sales_stats(), topups=self.topup_rows(), tickets=self.tk_rows(),
                    bot_username=self.get(self.P + "username"), channel_error=self.get(self.P + "chan_err"))

    def save(self, d):
        err = super().save(d)
        if not err:
            self.put({self.P + k: str(d.get(k) or "")[:1500] for k in ("payment", "support", "welcome")})
            if "report" in d or "report_hour" in d:
                self.put({self.P + "report": "1" if d.get("report") in (True, 1, "1", "true", "on") else "0",
                          self.P + "report_hour": str(self.num(d.get("report_hour"), 0, 23, 21, int))})
            svc = d.get("service") if isinstance(d.get("service"), dict) else {}
            ids = [str(x) for x in (svc.get("ids") or []) if str(x).strip()][:50]
            self.store("service", dict(panel_id=int(svc.get("panel_id") or 0), rtype=str(svc.get("rtype") or "inbound"),
                                       ids=ids) if ids and str(svc.get("panel_id") or "").isdigit() else {})
        return err

    # ---------- sales settings: tests, gift, channels, referral, retention, link bank ----------
    @staticmethod
    def num(v, lo, hi, default=0, cast=float):
        try:
            x = cast(float(str(v).replace(",", "").strip()))
        except (TypeError, ValueError):
            return default
        return min(max(x, lo), hi)

    @staticmethod
    def coef_ok(v):
        """Traffic coefficient of a product/test (1 = normal). Anything unusable becomes 1."""
        try:
            x = float(str(v).replace(",", ".").strip())
        except (TypeError, ValueError):
            return 1
        return 1 if not (0.01 <= x <= 1000) else (int(x) if x == int(x) else round(x, 4))

    @staticmethod
    def panel_rows(p):
        """A panel choice is one {panel_id, rtype, ids} dict (older saves) or a list of them (several panels)."""
        return [x for x in (p if isinstance(p, list) else [p]) if isinstance(x, dict)][:10]

    @classmethod
    def panel_ok(cls, p):
        """Normalised choice: {} (none), one dict (single panel, same shape as before) or a list (several panels)."""
        out = {}
        for x in cls.panel_rows(p):
            ids = [str(i).strip() for i in (x.get("ids") or []) if str(i).strip()][:50]
            if not ids or not str(x.get("panel_id") or "").isdigit():
                continue
            row = dict(panel_id=int(x["panel_id"]), rtype="group" if x.get("rtype") == "group" else "inbound", ids=ids)
            k = (row["panel_id"], row["rtype"])
            if k in out:                                    # same panel twice: merge the ticks
                out[k]["ids"] = sorted(set(out[k]["ids"]) | set(ids))
            else:
                out[k] = row
        rows = list(out.values())
        return {} if not rows else rows[0] if len(rows) == 1 else rows

    @classmethod
    def panel_half(cls, p):
        """True when a panel was chosen but no inbound/group was ticked (it would silently fall back to the default panel)."""
        return any(str(x.get("panel_id") or "").isdigit() and not [i for i in (x.get("ids") or []) if str(i).strip()]
                   for x in cls.panel_rows(p))

    @staticmethod
    def channel_id(text):
        t = re.sub(r"^https?://t\.me/", "", str(text or "").strip()).strip("/")
        if re.fullmatch(r"-100\d{5,}", t):
            return t
        t = t.lstrip("@")
        return "@" + t if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{3,}", t) else ""

    def default_sales(self):
        return dict(test=dict(enabled=False, plans=[]), gift=dict(enabled=False, delay=0, options=[]),
                    channels=dict(enabled=False, list=[]),
                    referral=dict(enabled=False, trigger="purchase", inviter_gb=0, inviter_days=0, invitee_gb=0,
                                  invitee_days=0, max_rewards=0),
                    retention=dict(remind_enabled=True, remind_days=3, remind_pct=80, remind_remaining_gb=2,
                                   discount_pct=0, winback_enabled=False, winback_days=7, winback_text=""),
                    referral_guard=dict(enabled=False, window_minutes=60, min_invites=5, auto_hold=True),
                    early_renewal=dict(enabled=False, min_days_left=2, discount_pct=8),
                    wallet=dict(enabled=True, min_topup=10000, cashback_pct=0),
                    custom_volume=dict(enabled=False, price_per_gb=0, min_gb=1, max_gb=1000), bank=[], cards=[],
                    menu=dict(miniapp_url="", agency=dict(enabled=True, text=""), tutorial=dict(enabled=False, items=[]),
                              wheel=dict(enabled=False, cooldown=24, prizes=[]), button_overrides=[], layout=[["test"],["gift"],["acc","newbuy","help"],["shop","ref"],["wal"],["wheel","edu"],["bset"]], buttons={
                                  "test": {"label": "🧪 تست رایگان", "style": "glass"},
                                  "gift": {"label": "🎁 اشتراک هدیه", "style": "glass"},
                                  "acc": {"label": "🧾 حساب کاربری", "style": "glass"},
                                  "newbuy": {"label": "🛒 خرید سرویس", "style": "glass"},
                                  "help": {"label": "📞 پشتیبانی", "style": "glass"},
                                  "shop": {"label": "✨ مینی‌اپ فروشگاه", "style": "glass"},
                                  "ref": {"label": "🤝 دعوت", "style": "glass"},
                                  "wal": {"label": "💰 کیف پول", "style": "glass"},
                                  "wheel": {"label": "🎡 گردونه شانس", "style": "glass"},
                                  "edu": {"label": "📚 آموزش", "style": "glass"},
                                  "bset": {"label": "⚙️ تنظیمات ربات", "style": "glass"}}))

    def sales(self):
        base, raw = self.default_sales(), self.get(self.P + "sales")
        if raw:
            try:
                stored = json.loads(raw)
            except ValueError:
                stored = {}
            for k, v in list(base.items()):
                if isinstance(v, dict) and isinstance(stored.get(k), dict):
                    v.update(stored[k])
                elif k in stored and not isinstance(v, dict):
                    base[k] = stored[k]
        elif self.get(self.P + "test_enabled") == "1":          # older single test setting -> one test plan
            base["test"] = dict(enabled=True, plans=[dict(
                id="t0", title="🧪 کانفیگ تست", enabled=True, prefix="test", panel=self.load("service", {}),
                gb=self.num(self.get(self.P + "test_gb"), 0.01, 100000, 1), days=self.num(self.get(self.P + "test_days"), 0, 3650, 1, int))])
        # One-time migration for existing installations: enable the requested wallet main-menu item.
        if raw:
            try:
                stored_cfg = json.loads(raw) if isinstance(raw, str) else {}
            except ValueError:
                stored_cfg = {}
            if not stored_cfg.get("wallet_button_migrated"):
                base["wallet"]["enabled"] = True
                base["wallet_button_migrated"] = True
                self.put({self.P + "sales": json.dumps(base, ensure_ascii=False)})
        return base

    def save_sales(self, d):
        out = self.default_sales()
        out["wallet_button_migrated"] = True

        def items(rows, default_title, default_prefix):
            res = []
            for it in (rows or [])[:10]:
                if isinstance(it, dict):
                    if self.panel_half(it.get("panel")):
                        raise ValueError("برای «%s» پنل انتخاب شده ولی هیچ اینباند/گروهی تیک نخورده است" % (str(it.get("title") or default_title)[:30]))
                    res.append(dict(id=str(it.get("id") or secrets.token_hex(3))[:12],
                                    title=str(it.get("title") or "").strip()[:40] or default_title,
                                    enabled=bool(it.get("enabled", True)), gb=self.num(it.get("gb"), 0.01, 100000, 1),
                                    days=self.num(it.get("days"), 0, 3650, 1, int), panel=self.panel_ok(it.get("panel")), coef=self.coef_ok(it.get("coef", 1)),
                                    prefix=re.sub(r"[^A-Za-z0-9_-]", "", str(it.get("prefix") or default_prefix))[:12] or default_prefix))
            return res
        t, g, c = (d.get(k) if isinstance(d.get(k), dict) else {} for k in ("test", "gift", "channels"))
        try:
            out["test"] = dict(enabled=bool(t.get("enabled")), plans=items(t.get("plans"), "🧪 کانفیگ تست", "test"))
            out["gift"] = dict(enabled=bool(g.get("enabled")), delay=self.num(g.get("delay"), 0, 10080, 0, int),
                               options=items(g.get("options"), "🎁 اشتراک هدیه", "gift"))
        except ValueError as e:
            return str(e)
        raw = c.get("list")
        lines = raw.splitlines() if isinstance(raw, str) else (raw if isinstance(raw, list) else [])
        chans = []
        for line in lines[:20]:
            if str(line).strip():
                ch = self.channel_id(line)
                if not ch:
                    return "آیدی کانال نامعتبر است: " + str(line)[:40]
                if ch not in chans:
                    chans.append(ch)
        out["channels"] = dict(enabled=bool(c.get("enabled")), list=chans)
        if out["channels"]["enabled"] and not chans:
            return "برای عضویت اجباری حداقل یک کانال وارد کنید"
        r = d.get("referral") if isinstance(d.get("referral"), dict) else {}
        out["referral"] = dict(enabled=bool(r.get("enabled")), trigger="join" if r.get("trigger") == "join" else "purchase",
                               inviter_gb=self.num(r.get("inviter_gb"), 0, 100000, 0), inviter_days=self.num(r.get("inviter_days"), 0, 3650, 0, int),
                               invitee_gb=self.num(r.get("invitee_gb"), 0, 100000, 0), invitee_days=self.num(r.get("invitee_days"), 0, 3650, 0, int),
                               max_rewards=self.num(r.get("max_rewards"), 0, 100000, 0, int))
        e = d.get("retention") if isinstance(d.get("retention"), dict) else {}
        out["retention"] = dict(remind_enabled=bool(e.get("remind_enabled", True)), remind_days=self.num(e.get("remind_days"), 1, 30, 3, int),
                                remind_pct=self.num(e.get("remind_pct"), 50, 99, 80, int),
                                remind_remaining_gb=self.num(e.get("remind_remaining_gb"), 0, 100000, 2),
                                discount_pct=self.num(e.get("discount_pct"), 0, 90, 0, int),
                                winback_enabled=bool(e.get("winback_enabled")), winback_days=self.num(e.get("winback_days"), 1, 90, 7, int),
                                winback_text=str(e.get("winback_text") or "")[:500])
        guard = d.get("referral_guard") if isinstance(d.get("referral_guard"), dict) else {}
        out["referral_guard"] = dict(enabled=bool(guard.get("enabled")),
                                     window_minutes=self.num(guard.get("window_minutes"), 1, 10080, 60, int),
                                     min_invites=self.num(guard.get("min_invites"), 2, 10000, 5, int),
                                     auto_hold=bool(guard.get("auto_hold", True)))
        early = d.get("early_renewal") if isinstance(d.get("early_renewal"), dict) else {}
        out["early_renewal"] = dict(enabled=bool(early.get("enabled")),
                                    min_days_left=self.num(early.get("min_days_left"), 1, 90, 2, int),
                                    discount_pct=self.num(early.get("discount_pct"), 0, 90, 8, int))
        w = d.get("wallet") if isinstance(d.get("wallet"), dict) else {}
        out["wallet"] = dict(enabled=bool(w.get("enabled")), min_topup=self.num(w.get("min_topup"), 1000, 10**9, 10000, int),
                             cashback_pct=self.num(w.get("cashback_pct"), 0, 50, 0, int))
        cv = d.get("custom_volume") if isinstance(d.get("custom_volume"), dict) else {}
        min_gb = self.num(cv.get("min_gb"), 0.1, 100000, 1)
        max_gb = self.num(cv.get("max_gb"), min_gb, 100000, 1000)
        price_per_gb = self.num(cv.get("price_per_gb"), 1, 10**9, 0, int)
        if max_gb < min_gb:
            return "حداکثر حجم خرید دلخواه باید برابر یا بیشتر از حداقل حجم باشد"
        if cv.get("enabled") and price_per_gb <= 0:
            return "برای خرید حجم دلخواه، قیمت هر گیگ باید بیشتر از صفر باشد"
        out["custom_volume"] = dict(enabled=bool(cv.get("enabled")), price_per_gb=price_per_gb,
                                    min_gb=min_gb, max_gb=max_gb)
        raw = d.get("bank")
        lines = raw.splitlines() if isinstance(raw, str) else (raw if isinstance(raw, list) else [])
        out["bank"] = [str(x).strip()[:2000] for x in lines if str(x).strip()][:500]
        if "cards" in d:
            out["cards"], err = self.cards_ok(d.get("cards"))
            if err:
                return err
        else:
            out["cards"] = self.sales()["cards"]            # an older client that does not send cards must not wipe them
        if isinstance(d.get("menu"), dict):
            out["menu"], err = self.menu_ok(d["menu"])
            if err:
                return err
        else:
            out["menu"] = self.sales()["menu"]
        self.put({self.P + "sales": json.dumps(out, ensure_ascii=False)})
        return None

    def sales_stats(self):
        gifts, refs = self.load("gifts", {}), self.load("refs", {})
        n = lambda *st: sum(1 for e in gifts.values() if e.get("s") in st)
        return dict(tests=len(self.load("tests", {})), invited=len(refs), rewarded=len(self.load("refpaid", {})),
                    gift=dict(delivered=n("delivered"), queued=n("queued", "offered"), later=n("later"), failed=n("failed")),
                    bank=len(self.sales()["bank"]))

    def reset(self, what):
        if what == "tests":
            self.store("tests", {})
        elif what == "gifts":
            self.store("gifts", {})

    def bank_pop(self):
        s = self.sales()
        if not s["bank"]:
            return ""
        link = s["bank"].pop(0)
        self.put({self.P + "sales": json.dumps(s, ensure_ascii=False)})
        return link

    def test(self):
        status, j = self.call(self.token(), "getMe", timeout=(8, 15))
        if not j.get("ok"):
            raise ValueError(j.get("description") or f"HTTP {status}")
        self.put({self.P + "username": j["result"].get("username", "")})
        for chat in self.admins():
            self.send(chat, "✅ <b>ربات فروش با موفقیت وصل شد.</b>\n" + (f"نام ربات: @{esc(j['result'].get('username', ''))}\n" if j["result"].get("username") else "")
                      + "برای آزمایش، ربات را با یک حساب دیگر باز کنید و /start بفرستید.")
        return j["result"].get("username", "")

    # ---------- customers ----------
    def touch(self, chat, frm):
        """Remember who talks to the bot (name, @username, first/last seen) for the customers tab."""
        now = int(time.time())
        with self.lock:
            cs = self.load("customers", {})
            c = cs.get(chat)
            name = " ".join(x for x in (frm.get("first_name"), frm.get("last_name")) if x)[:60]
            if c and now - c.get("t1", 0) < 600 and c.get("n") == name:
                return False
            cs[chat] = dict(n=name, u=str(frm.get("username") or "")[:40], t0=(c or {}).get("t0", now), t1=now)
            self.store("customers", dict(sorted(cs.items(), key=lambda kv: -kv[1]["t1"])[:5000]))
            return c is None

    def set_blocked(self, chat, on):
        with self.lock:
            b = set(self.load("blocked", []))
            (b.add if on else b.discard)(chat)
            self.store("blocked", sorted(b))

    def broadcast(self, text):
        text = str(text or "").strip()[:1500]
        if not text:
            return 0
        blocked = set(self.load("blocked", []))
        targets = [c for c in self.load("customers", {}) if c not in blocked]

        def run():
            for chat in targets:
                try:
                    self.send(chat, esc(text))
                except Exception:
                    pass
                time.sleep(0.06)
        threading.Thread(target=run, name="ampanel-salebot-broadcast", daemon=True).start()
        return len(targets)

    def receipt_file_id(self, oid):
        o = next((x for x in self.load("orders", []) + self.load("topups", []) if x["id"] == oid), None)
        return (o or {}).get("file", "")

    @staticmethod
    def label(p):
        volume = "نامحدود" if float(p.get("gb") or 0) == 0 else f"{p['gb']:g} گیگ"
        duration = "بدون انقضا" if int(p.get("days") or 0) == 0 else f"{int(p['days'])} روز"
        return f"{p['name'] + ' · ' if p.get('name') else ''}{volume} · {duration} · {p['price']}"

    def mine(self, chat):
        emails = self.load("links", {}).get(chat, [])
        return [c for c in self.clients() if c["email"] in emails and c.get("seq")]

    # ---------- bank cards (card to card payment) ----------
    @staticmethod
    def luhn(num):
        total = 0
        for i, ch in enumerate(reversed(num)):
            d = int(ch) * (2 if i % 2 else 1)
            total += d - 9 if d > 9 else d
        return total % 10 == 0

    @classmethod
    def card_number(cls, v):
        return "".join(ch for ch in str(v or "").translate(_DIGITS) if ch.isdigit())

    def cards_ok(self, rows):
        """Clean the card list from the panel -> (cards, None) or (None, Persian error). Blank rows are dropped."""
        res = []
        for it in (rows or [])[:10]:
            if not isinstance(it, dict):
                continue
            bank, num, holder = str(it.get("bank") or "").strip()[:40], self.card_number(it.get("number")), str(it.get("holder") or "").strip()[:60]
            if not (bank or num or holder):
                continue
            if not bank:
                return None, "نام بانک را برای هر کارت وارد کنید"
            if len(num) != 16 or not self.luhn(num):
                return None, f"شماره کارت «{bank}» درست نیست؛ باید ۱۶ رقم معتبر باشد"
            if any(c["number"] == num for c in res):
                return None, f"شماره کارت «{bank}» دو بار وارد شده است"
            res.append(dict(id=str(it.get("id") or secrets.token_hex(3))[:12], bank=bank, number=num, holder=holder,
                            enabled=bool(it.get("enabled", True))))
        return res, None

    def save_cards(self, rows):
        cards, err = self.cards_ok(rows)
        if err:
            return err
        s = self.sales()
        s["cards"] = cards
        self.put({self.P + "sales": json.dumps(s, ensure_ascii=False)})
        return None

    def cards_text(self):
        """What the customer sees to pay: every enabled card (bank, tap-to-copy number, holder) and then the optional note."""
        blocks = []
        for c in self.sales()["cards"]:
            if c["enabled"]:
                blocks.append(f"🏦 <b>{esc(c['bank'])}</b>\n<code>{c['number']}</code>" + (f"\nبه نام: {esc(c['holder'])}" if c["holder"] else ""))
        note = str(self.get(self.P + "payment") or "").strip()
        if note:
            blocks.append(esc(note))
        return "\n\n".join(blocks)

    # ---------- bottom keyboard (reply keyboard) and the extra menu features ----------
    @staticmethod
    def kbd_norm(text):
        return str(text or "").replace("\ufe0f", "").strip()

    def menu_ok(self, m):
        """Validate the 'menu' section (mini app, agency, tutorial, wheel) -> (clean, None) or (None, Persian error)."""
        out = self.default_sales()["menu"]
        url = str(m.get("miniapp_url") or "").strip()
        if url and not (url.startswith("https://") and " " not in url and len(url) <= 300):
            return None, "آدرس مینی‌اپ باید با https:// شروع شود و فاصله نداشته باشد"
        out["miniapp_url"] = url
        a = m.get("agency") if isinstance(m.get("agency"), dict) else {}
        out["agency"] = dict(enabled=bool(a.get("enabled", True)), text=str(a.get("text") or "").strip()[:1500])
        t = m.get("tutorial") if isinstance(m.get("tutorial"), dict) else {}
        items = []
        for it in (t.get("items") or [])[:10]:
            if isinstance(it, dict) and str(it.get("title") or "").strip() and str(it.get("text") or "").strip():
                items.append(dict(id=str(it.get("id") or secrets.token_hex(3))[:12], title=str(it["title"]).strip()[:40], text=str(it["text"]).strip()[:3500]))
        out["tutorial"] = dict(enabled=bool(t.get("enabled")), items=items)
        if out["tutorial"]["enabled"] and not items:
            return None, "برای بخش آموزش حداقل یک آموزش با عنوان و متن بنویسید"
        w = m.get("wheel") if isinstance(m.get("wheel"), dict) else {}
        prizes = []
        for it in (w.get("prizes") or [])[:12]:
            if not isinstance(it, dict):
                continue
            kind = it.get("kind") if it.get("kind") in ("none", "wallet", "gb") else "none"
            value = 0 if kind == "none" else (self.num(it.get("value"), 0, 10**7, 0, int) if kind == "wallet" else self.num(it.get("value"), 0, 1000, 0))
            if kind != "none" and value <= 0:
                return None, "مقدار جایزهٔ گردونه باید بیشتر از صفر باشد"
            label = str(it.get("label") or "").strip()[:30] or ("😅 پوچ" if kind == "none" else self.money(value) if kind == "wallet" else f"{value:g} گیگ")
            prizes.append(dict(label=label, kind=kind, value=value, days=self.num(it.get("days"), 1, 3650, 7, int) if kind == "gb" else 0,
                               weight=self.num(it.get("weight"), 1, 1000, 10, int)))
        out["wheel"] = dict(enabled=bool(w.get("enabled")), cooldown=self.num(w.get("cooldown"), 1, 720, 24, int), prizes=prizes)
        if out["wheel"]["enabled"] and not prizes:
            return None, "برای گردونهٔ شانس حداقل یک جایزه تعریف کنید"
        defaults = self.default_sales()["menu"]["buttons"]
        supplied = m.get("buttons") if isinstance(m.get("buttons"), dict) else {}
        buttons = {}
        for key, base in defaults.items():
            item = supplied.get(key) if isinstance(supplied.get(key), dict) else {}
            label = str(item.get("label") or base["label"]).strip()[:64] or base["label"]
            style = item.get("style") if item.get("style") in ("glass", "primary", "success", "danger") else "glass"
            buttons[key] = dict(label=label, style=style, enabled=bool(item.get("enabled", True)))
        out["buttons"] = buttons
        # Keep a complete, safe and deterministic keyboard layout. Unknown/duplicate keys are ignored.
        allowed = list(defaults.keys())
        raw_layout = m.get("layout") if isinstance(m.get("layout"), list) else out.get("layout")
        layout, seen = [], set()
        for row in (raw_layout or [])[:20]:
            if not isinstance(row, list):
                continue
            clean_row = []
            for key in row[:4]:
                key = str(key or "")
                if key in allowed and key not in seen:
                    clean_row.append(key); seen.add(key)
            if clean_row:
                layout.append(clean_row)
        for key in allowed:
            if key not in seen:
                layout.append([key])
        out["layout"] = layout
        overrides = []
        for entry in (m.get("button_overrides") or [])[:100]:
            if not isinstance(entry, dict):
                continue
            key = str(entry.get("key") or "").strip()[:100]
            label = str(entry.get("label") or "").strip()[:64]
            style = entry.get("style") if entry.get("style") in ("glass", "primary", "success", "danger") else "glass"
            if key and label:
                overrides.append(dict(key=key, label=label, style=style))
        out["button_overrides"] = overrides
        return out, None

    def wheel_prizes(self):
        cfg = self.sales()
        return [p for p in cfg["menu"]["wheel"]["prizes"] if p["kind"] != "wallet" or cfg["wallet"]["enabled"]]

    def kbd_visible(self, chat):
        cfg = self.sales()
        gift = cfg["gift"]["enabled"] and self.load("gifts", {}).get(chat, {}).get("s") in ("queued", "offered", "later")
        feature_visible = {k for k, on in (
            ("test", cfg["test"]["enabled"] and any(p["enabled"] for p in cfg["test"]["plans"])),
            ("gift", gift), ("acc", True), ("newbuy", True), ("help", True), ("shop", True), ("bset", True),
            ("ref", cfg["referral"]["enabled"]),
            ("wal", cfg["wallet"]["enabled"]),
            ("wheel", cfg["menu"]["wheel"]["enabled"] and bool(self.wheel_prizes())),
            ("edu", cfg["menu"]["tutorial"]["enabled"] and bool(cfg["menu"]["tutorial"]["items"]))) if on}
        button_config = cfg.get("menu", {}).get("buttons", {})
        return {k for k in feature_visible if not isinstance(button_config.get(k), dict) or button_config[k].get("enabled", True)}

    def kbd_rows(self, chat):
        """Persistent reply-keyboard rows with customizable labels and Telegram Bot API 9.4 colors."""
        vis = self.kbd_visible(chat)
        buttons = self.sales()["menu"].get("buttons") or self.default_sales()["menu"]["buttons"]
        rows = []
        legacy = {kind: label for row in KBD_LAYOUT for label, kind in row}
        layout = self.sales().get("menu", {}).get("layout") or [[kind for _, kind in row] for row in KBD_LAYOUT]
        for row in layout:
            items = []
            for kind in row:
                if kind not in vis:
                    continue
                spec = buttons.get(kind) if isinstance(buttons.get(kind), dict) else {}
                label = str(spec.get("label") or legacy.get(kind) or kind)[:64]
                style = spec.get("style") if spec.get("style") in ("glass", "primary", "success", "danger") else "glass"
                items.append((label, style))
            if items:
                rows.append(items)
        return rows

    def kbd_kind(self, chat, text):
        """Resolve the current customized keyboard label to its internal action."""
        t, vis = self.kbd_norm(text), self.kbd_visible(chat)
        buttons = self.sales()["menu"].get("buttons") or self.default_sales()["menu"]["buttons"]
        legacy = {kind: label for row in KBD_LAYOUT for label, kind in row}
        layout = self.sales().get("menu", {}).get("layout") or [[kind for _, kind in row] for row in KBD_LAYOUT]
        for row in layout:
            for kind in row:
                spec = buttons.get(kind) if isinstance(buttons.get(kind), dict) else {}
                label = str(spec.get("label") or legacy.get(kind) or kind)
                if self.kbd_norm(label) == t:
                    return kind if kind in vis else ""
        return ""

    def menu(self, chat):
        greet = str(self.get(self.P + "welcome") or "").strip()[:1000]
        greet = esc(greet) if greet else esc(DEFAULT_WELCOME)
        self.send(chat, greet + "\nبرای اتصال سرویس قبلی، <b>لینک ساب</b> را همین‌جا بفرستید.", kbd=self.kbd_rows(chat))

    def account_view(self, chat):
        cfg, cs, svc = self.sales(), self.load("customers", {}).get(chat, {}), self.mine(chat)
        bought = sum(1 for o in self.load("orders", []) if o["chat"] == chat and o["status"] == "approved")
        lines = ["🧾 <b>حساب کاربری</b>", f"👤 {esc(cs.get('n') or '—')}" + (f" · @{esc(cs['u'])}" if cs.get("u") else ""), f"🆔 <code>{chat}</code>"]
        if cs.get("t0"):
            lines.append(f"📅 عضویت: {max(0, (int(time.time()) - int(cs['t0'])) // 86400)} روز پیش")
        lines.append(f"📦 سرویس‌ها: {len(svc)} (فعال: {sum(1 for c in svc if c.get('enable'))})")
        lines.append(f"🛒 خریدهای تأییدشده: {bought}")
        keys = [[("📊 سرویس‌های من", "my")], [("📦 سفارش‌های من", "history")]]
        if cfg["wallet"]["enabled"]:
            lines.append(f"💰 موجودی کیف پول: <b>{self.money(self.bal(chat))}</b>")
            keys.append([("💰 کیف پول", "wal")])
        if cfg["referral"]["enabled"]:
            lines.append(f"👥 دوستان دعوت‌شده: {sum(1 for v in self.load('refs', {}).values() if v == chat)}")
        self.send(chat, "\n".join(lines), keys)

    def order_history(self, chat):
        """Show a customer's own recent purchases with a per-order tracking action."""
        rows = [o for o in self.load("orders", []) if str(o.get("chat")) == str(chat)]
        rows = sorted(rows, key=lambda o: int(o.get("ts") or 0), reverse=True)[:12]
        if not rows:
            return self.send(chat, "هنوز سفارشی برای شما ثبت نشده است.", [[("🛒 خرید سرویس", "newbuy")]])
        labels = {"pending": "⏳ در انتظار بررسی", "approved": "✅ تأییدشده", "rejected": "❌ ردشده", "expired": "⌛ منقضی‌شده"}
        lines = ["📦 <b>سفارش‌های اخیر شما</b>"]
        keys = []
        for o in rows:
            lines.append(f"<code>{esc(o.get('id', ''))}</code> · {esc(self.label(o))} · {labels.get(o.get('status'), 'نامشخص')} · {self.money(self.order_amount(o))}")
            keys.append([(f"🔎 پیگیری {str(o.get('id', ''))[:8]}", f"track:{o.get('id', '')}")])
        self.send(chat, "\n".join(lines), keys)

    def track_order(self, chat, oid):
        o = next((x for x in self.load("orders", []) if str(x.get("id")) == str(oid) and str(x.get("chat")) == str(chat)), None)
        if not o:
            return self.send(chat, "سفارش پیدا نشد یا متعلق به این حساب نیست.")
        labels = {"pending": "⏳ در انتظار بررسی رسید", "approved": "✅ تأیید شده", "rejected": "❌ رد شده", "expired": "⌛ منقضی شده"}
        kind = "تمدید سرویس" if o.get("email") else "خرید سرویس"
        lines = ["🔎 <b>وضعیت سفارش</b>", f"شناسه: <code>{esc(o.get('id', ''))}</code>", f"نوع: {kind}",
                 f"محصول: {esc(self.label(o))}", f"مبلغ: <b>{self.money(self.order_amount(o))}</b>",
                 f"وضعیت: <b>{labels.get(o.get('status'), 'نامشخص')}</b>"]
        if o.get("done"):
            lines.append("آخرین تغییر: " + time.strftime("%Y-%m-%d %H:%M", time.localtime(int(o["done"]))))
        if o.get("email") and o.get("status") == "approved":
            lines.append("سرویس: <code>" + esc(o["email"]) + "</code>")
        return self.send(chat, "\n".join(lines), [[("📦 سفارش‌های من", "history"), ("🧾 حساب کاربری", "acc")]])

    def shop_view(self, chat):
        url = self.sales()["menu"]["miniapp_url"]
        if not url:                          # no mini app yet: the same shop, inside the chat
            return self.button(chat, "newbuy")
        self.send(chat, "✨ <b>مینی‌اپ فروشگاه</b>\nبرای باز کردن فروشگاه دکمهٔ زیر را بزنید.", [[("🛍 باز کردن فروشگاه", "webapp:" + url)]])

    # ---------- reseller account sales ----------
    def agency_categories(self, include_inactive=True):
        """Return custom agency categories. Migrate legacy tunnel/direct settings in memory on first read."""
        rows = self.load("agency_categories", None)
        if not isinstance(rows, list):
            legacy_routes = self.load("agency_routing", {})
            legacy_products = self.load("agency_products", [])
            rows = []
            for key, label in (("tunnel", "تونل"), ("direct", "مستقیم")):
                route = legacy_routes.get(key, []) if isinstance(legacy_routes, dict) else []
                legacy_custom = self.load("agency_custom", {})
                custom = dict(legacy_custom) if str(legacy_custom.get("type") or "direct") == key else {"enabled": False}
                rows.append({"id": key, "name": label, "active": True, "routing": route, "custom": custom})
            self.store("agency_categories", rows)
            if rows:
                migrated = []
                for product in legacy_products:
                    if not isinstance(product, dict):
                        continue
                    item = dict(product)
                    item["category_id"] = str(item.pop("type", "direct") or "direct")
                    migrated.append(item)
                self.store("agency_products", migrated)
        clean = [x for x in rows if isinstance(x, dict) and (include_inactive or x.get("active", True))]
        return clean

    def agency_category(self, category_id, include_inactive=False):
        category_id = str(category_id or "").strip()
        return next((x for x in self.agency_categories(include_inactive=include_inactive) if str(x.get("id")) == category_id), None)

    def agency_category_name(self, category_id):
        category = self.agency_category(category_id, include_inactive=True)
        return str((category or {}).get("name") or category_id or "نمایندگی")

    def agency_products(self):
        rows = self.load("agency_products", [])
        active_categories = {str(x.get("id")) for x in self.agency_categories(False)}
        return [p for p in rows if isinstance(p, dict) and p.get("active", True) and str(p.get("category_id") or p.get("type") or "direct") in active_categories][:100]

    def agency_routing(self, category_id):
        """Return the default route for an administrator-defined category."""
        category = self.agency_category(category_id)
        if not category:
            return []
        return self.panel_rows(category.get("routing", []))

    def agency_product_routing(self, product):
        """Product route overrides category routing; old products inherit the category route."""
        if not isinstance(product, dict):
            return []
        selected = product.get("routing")
        if isinstance(selected, list) and selected:
            return self.panel_rows(selected)
        return self.agency_routing(product.get("category_id") or product.get("type"))

    def agency_allowed(self, category_id):
        """Convert category-specific inbound/group selections to admins.allowed keys."""
        rows = self.agency_routing(category_id)
        allowed = []
        for row in rows:
            pid = int(row.get("panel_id") or 0)
            rtype = "group" if row.get("rtype") == "group" else "inbound"
            for rid in row.get("ids") or []:
                rid = str(rid).strip()
                if rid.isdigit():
                    allowed.append(f"{pid}:g{rid}" if rtype == "group" else f"{pid}:{rid}")
        return sorted(set(allowed))

    def agency_product_allowed(self, product):
        allowed = []
        for row in self.agency_product_routing(product):
            pid = int(row.get("panel_id") or 0)
            rtype = "group" if row.get("rtype") == "group" else "inbound"
            for rid in row.get("ids") or []:
                rid = str(rid).strip()
                if pid > 0 and rid.isdigit():
                    allowed.append(f"{pid}:g{rid}" if rtype == "group" else f"{pid}:{rid}")
        return sorted(set(allowed))

    def save_agency(self, data):
        """Validate and persist custom categories, their routes, and products."""
        raw_categories = data.get("categories") if isinstance(data.get("categories"), list) else None
        # Backward compatibility for clients that still send the former fixed tunnel/direct model.
        if raw_categories is None:
            legacy_routing = data.get("routing") if isinstance(data.get("routing"), dict) else {}
            raw_categories = []
            for key, label in (("tunnel", "تونل"), ("direct", "مستقیم")):
                raw_categories.append({"id": key, "name": label, "active": True,
                    "routing": legacy_routing.get(key, []),
                    "custom": dict(data.get("custom") or {}, type=key) if str((data.get("custom") or {}).get("type") or "direct") == key else {"enabled": False}})
        if len(raw_categories) > 30:
            return "حداکثر ۳۰ دسته‌بندی نمایندگی مجاز است"
        categories, category_ids = [], set()
        for row in raw_categories:
            if not isinstance(row, dict):
                return "اطلاعات یکی از دسته‌بندی‌ها نامعتبر است"
            cid = str(row.get("id") or secrets.token_hex(5)).strip()[:32]
            name = str(row.get("name") or "").strip()[:50]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", cid) or not name:
                return "شناسه و نام دسته‌بندی باید معتبر و نام خالی نباشد"
            if cid in category_ids:
                return "شناسه دسته‌بندی‌ها تکراری است"
            category_ids.add(cid)
            selected = row.get("routing") if isinstance(row.get("routing"), list) else []
            if self.panel_half(selected):
                return f"برای هر پنل دسته «{name}» حداقل یک اینباند/گروه انتخاب کنید"
            normalized = self.panel_ok(selected)
            route_rows = [r for r in self.panel_rows(normalized) if r.get("panel_id")]
            seen_routes = set()
            for rr in route_rows:
                pid = int(rr.get("panel_id") or 0)
                rtype = str(rr.get("rtype") or "")
                route_key = (pid, rtype)
                if pid <= 0 or route_key in seen_routes or rtype not in ("group", "inbound"):
                    return f"مسیر پنل یا منبع دسته «{name}» نامعتبر یا تکراری است"
                seen_routes.add(route_key)
            custom = row.get("custom") if isinstance(row.get("custom"), dict) else {}
            try:
                minimum = self.num(custom.get("min_gb"), 0.1, 100000, 1)
                maximum = self.num(custom.get("max_gb"), 0.1, 100000, 1000)
                price_per_gb = self.num(custom.get("price_per_gb"), 1, 10**9, 0, int)
                days = self.num(custom.get("days"), 0, 3650, 0, int)
                max_clients = self.num(custom.get("max_clients"), 0, 100000, 0, int)
            except (TypeError, ValueError):
                return f"تنظیمات حجم دلخواه دسته «{name}» نامعتبر است"
            if maximum < minimum:
                return f"حداکثر حجم دسته «{name}» باید برابر یا بیشتر از حداقل حجم باشد"
            if custom.get("enabled") and price_per_gb <= 0:
                return f"قیمت حجم دلخواه دسته «{name}» باید بیشتر از صفر باشد"
            categories.append({"id": cid, "name": name, "active": bool(row.get("active", True)),
                "routing": route_rows, "custom": {"enabled": bool(custom.get("enabled")), "price_per_gb": price_per_gb,
                "min_gb": minimum, "max_gb": maximum, "days": days, "max_clients": max_clients}})
        rows = data.get("products") if isinstance(data.get("products"), list) else []
        if len(rows) > 100:
            return "حداکثر ۱۰۰ محصول نمایندگی مجاز است"
        clean, ids = [], set()
        for row in rows:
            if not isinstance(row, dict):
                return "اطلاعات یکی از محصولات نمایندگی نامعتبر است"
            name = str(row.get("name") or "نمایندگی").strip()[:50]
            try:
                gb = float(str(row.get("gb") or 0).replace(",", "."))
                price = int(float(str(row.get("price") or 0).replace(",", "")))
                days = int(float(str(row.get("days") or 0).replace(",", "")))
                max_clients = int(float(str(row.get("max_clients") or 0).replace(",", "")))
            except (TypeError, ValueError, OverflowError):
                return "حجم، قیمت، اعتبار و سقف کاربران باید عدد معتبر باشند"
            if not math.isfinite(gb) or gb <= 0 or gb > 100000 or price <= 0 or price > 10**10 or not 0 <= days <= 3650 or not 0 <= max_clients <= 100000:
                return f"مقادیر محصول «{name}» خارج از محدوده مجاز است"
            pid = str(row.get("id") or secrets.token_hex(5)).strip()[:16]
            legacy_type = str(row.get("type") or "").strip().lower()
            if not row.get("category_id") and legacy_type and legacy_type not in ("tunnel", "direct"):
                return f"نوع نمایندگی محصول «{name}» نامعتبر است"
            cid = str(row.get("category_id") or legacy_type or "direct").strip()
            if not pid or pid in ids:
                return "شناسه محصولات نمایندگی تکراری است"
            if cid not in category_ids:
                return f"دسته‌بندی محصول «{name}» وجود ندارد"
            ids.add(pid)
            product_routes = row.get("routing") if isinstance(row.get("routing"), list) else []
            if self.panel_half(product_routes):
                return f"برای محصول «{name}» حداقل یک اینباند/گروه انتخاب کنید"
            normalized_product_routes = [r for r in self.panel_rows(self.panel_ok(product_routes)) if r.get("panel_id")]
            seen_product_routes = set()
            for rr in normalized_product_routes:
                route_key = (int(rr.get("panel_id") or 0), str(rr.get("rtype") or ""))
                if route_key[0] <= 0 or route_key[1] not in ("group", "inbound") or route_key in seen_product_routes:
                    return f"مسیر پنل محصول «{name}» نامعتبر یا تکراری است"
                seen_product_routes.add(route_key)
            clean.append(dict(id=pid, name=name, category_id=cid, type=cid, gb=gb, price=price, days=days,
                              max_clients=max_clients, active=bool(row.get("active", True)), routing=normalized_product_routes))
        self.store("agency_categories", categories)
        self.store("agency_products", clean)
        # Read-only compatibility snapshots for older bot builds; category data is canonical.
        self.store("agency_routing", {c["id"]: c["routing"] for c in categories})
        legacy_custom = data.get("custom") if isinstance(data.get("custom"), dict) else {"enabled": False}
        self.store("agency_custom", legacy_custom)
        return None

    def edu_view(self, chat, item=""):
        t = self.sales()["menu"]["tutorial"]
        if not (t["enabled"] and t["items"]):
            return self.send(chat, "آموزشی ثبت نشده است.")
        if len(t["items"]) == 1 and not item:
            item = t["items"][0]["id"]
        it = next((x for x in t["items"] if x["id"] == item), None)
        if it:
            return self.send(chat, f"📚 <b>{esc(it['title'])}</b>\n\n{esc(it['text'])}", [[("↩️ فهرست آموزش‌ها", "edu")]] if len(t["items"]) > 1 else None)
        self.send(chat, "📚 <b>آموزش</b>\nیکی از موضوع‌ها را انتخاب کنید:", [[(x["title"], f"edi:{x['id']}")] for x in t["items"]])

    def wheel_view(self, chat):
        w = self.sales()["menu"]["wheel"]
        prizes = self.wheel_prizes()
        if not (w["enabled"] and prizes):
            return self.send(chat, "گردونهٔ شانس فعال نیست.")
        left = int(self.load("wheel", {}).get(chat, 0)) + w["cooldown"] * 3600 - int(time.time())
        lines = ["🎡 <b>گردونه شانس</b>", f"هر {w['cooldown']} ساعت یک بار می‌توانید بچرخانید.", "", "جایزه‌ها:"] + [f"• {esc(p['label'])}" for p in prizes]
        if left > 0:
            return self.send(chat, "\n".join(lines) + f"\n\n⏳ چرخش بعدی: {left // 3600} ساعت و {left % 3600 // 60} دقیقه دیگر")
        self.send(chat, "\n".join(lines), [[("🎡 بچرخان!", "spin")]])

    def wheel_spin(self, chat):
        w, prizes = self.sales()["menu"]["wheel"], self.wheel_prizes()
        if not (w["enabled"] and prizes):
            return self.send(chat, "گردونهٔ شانس فعال نیست.")
        with self.spinlock:
            spins, now = self.load("wheel", {}), int(time.time())
            prev = int(spins.get(chat, 0))
            if prev + w["cooldown"] * 3600 > now:
                return self.wheel_view(chat)
            pick = secrets.randbelow(sum(p["weight"] for p in prizes))
            prize = prizes[-1]
            for p in prizes:
                if pick < p["weight"]:
                    prize = p
                    break
                pick -= p["weight"]
            spins[chat] = now
            self.store("wheel", spins)
        if prize["kind"] == "none":
            return self.send(chat, f"🎡 {esc(prize['label'])}\nاین بار شانس با شما یار نبود؛ بعداً دوباره امتحان کنید.")
        if prize["kind"] == "wallet":
            bal = self.wallet_add(chat, int(prize["value"]))
            return self.send(chat, f"🎉 <b>تبریک!</b> {self.money(prize['value'])} به کیف پول شما اضافه شد.\nموجودی: {self.money(bal)}")
        if self.grant(chat, prize["value"], prize["days"], f"🎉 جایزهٔ گردونه شانس: {prize['label']}"):
            return
        with self.spinlock:                      # the prize could not be given: the spin does not count
            spins = self.load("wheel", {})
            spins[chat] = prev
            self.store("wheel", spins)
        for a in self.admins():
            self.send(a, f"⚠️ جایزهٔ گردونه برای <code>{chat}</code> ثبت نشد (ساخت/افزایش سرویس خطا داد). پنل و اینباند سرویس‌های جدید را بررسی کنید.")
        self.send(chat, "الان امکان ثبت جایزه نبود؛ چرخش شما حساب نشد. کمی بعد دوباره امتحان کنید.")

    def bot_settings_view(self, chat):
        muted = chat in self.load("muted", [])
        lines = ["⚙️ <b>تنظیمات ربات</b>", f"🆔 آیدی عددی شما: <code>{chat}</code>",
                 f"🔔 یادآوری انقضا و اتمام حجم: <b>{'خاموش' if muted else 'روشن'}</b>"]
        keys = [[("🔔 روشن کردن یادآوری" if muted else "🔕 خاموش کردن یادآوری", "bs:rem")],
                [("🔗 جدا کردن سرویس‌ها از این چت", "bs:unl")]]
        if chat in self.admins():
            lines.append("\n🛠 <b>مدیریت سریع</b>\nیکی از بخش‌های زیر را انتخاب کنید:")
            keys += [[("🛒 سفارش‌های در انتظار", "am:orders"), ("💳 شارژهای در انتظار", "am:topups")],
                     [("📨 تیکت‌های پشتیبانی", "am:tickets"), ("📊 گزارش فروش", "am:report")],
                     [("🏷 کدهای تخفیف", "am:codes"), ("➕ ساخت کد تخفیف", "am:addcode")],
                     [("💰 مدیریت کیف پول", "am:wallet"), ("🔎 جستجوی مشتری", "am:lookup")],
                     [("📢 بررسی عضویت کانال", "am:checkch")]]
        self.send(chat, "\n".join(lines), keys)

    def bot_settings_act(self, chat, arg):
        if arg == "rem":
            muted = set(self.load("muted", []))
            muted ^= {chat}
            self.store("muted", sorted(muted))
        elif arg == "unl":
            return self.send(chat, "سرویس‌های متصل به این چت جدا می‌شوند (خود سرویس‌ها حذف نمی‌شوند؛ با فرستادن لینک ساب دوباره وصل می‌شوند). ادامه می‌دهید؟",
                             [[("✅ بله، جدا کن", "bs:unl2"), ("↩️ انصراف", "bset")]])
        elif arg == "unl2":
            links = self.load("links", {})
            links.pop(chat, None)
            self.store("links", links)
            self.send(chat, "✅ سرویس‌ها از این چت جدا شدند.")
        self.bot_settings_view(chat)

    def menu_button_sync(self):
        """Make the blue button next to the message box open the mini app (or reset it when the address is removed)."""
        url = self.sales()["menu"]["miniapp_url"]
        if (self.get(self.P + "menubtn") or "") == url or time.time() - self.mbtry < 600:
            return
        self.mbtry = time.time()
        body = dict(menu_button={"type": "web_app", "text": "فروشگاه", "web_app": {"url": url}} if url else {"type": "default"})
        status, j = self.call(self.token(), "setChatMenuButton", timeout=(8, 15), json=body)
        if isinstance(j, dict) and j.get("ok"):
            self.put({self.P + "menubtn": url})
        else:
            self.log.warning("salebot setChatMenuButton failed: %s", (j or {}).get("description") if isinstance(j, dict) else status)

    # ---------- support tickets (roadmap step 2) ----------
    TK_MAX_TICKETS, TK_MAX_MSGS, TK_MAX_LEN = 500, 60, 1500

    def tk_store(self, tickets):
        self.store("tickets", tickets[-self.TK_MAX_TICKETS:])

    @staticmethod
    def tk_last(t):
        return (t["msgs"] or [{}])[-1].get("text", "")

    def tk_rows(self):
        out = []
        for t in reversed(self.load("tickets", [])[-50:]):
            out.append(dict(id=t["id"], chat=t["chat"], name=t.get("name", ""), username=t.get("username", ""),
                            status=t["status"], ts=t["ts"], count=len(t["msgs"]), last=self.tk_last(t)[:120],
                            last_from=(t["msgs"] or [{}])[-1].get("f", "")))
        return out

    def tk_ask(self, chat):
        self.tkwait.add(chat)
        self.send(chat, "✍️ پیام خود را بنویسید تا برای پشتیبانی ارسال شود (حداکثر ۱۵۰۰ نویسه).")

    def tk_receive(self, chat, frm, text):
        text = str(text or "").strip()[:self.TK_MAX_LEN]
        self.tkwait.discard(chat)
        if not text:
            return self.send(chat, "پیام خالی است. دوباره بنویسید.", [[("✍️ ارسال پیام به پشتیبانی", "tk_new")]])
        now = int(time.time())
        name = self.load("customers", {}).get(chat, {}).get("n", "") or " ".join(x for x in (frm.get("first_name"), frm.get("last_name")) if x)
        user = str(frm.get("username") or "")
        with self.lock:
            tickets = self.load("tickets", [])
            t = next((x for x in reversed(tickets) if x["chat"] == chat and x["status"] == "open"), None)
            if t is None:
                t = dict(id=max([x["id"] for x in tickets] or [0]) + 1, chat=chat, name=name[:60], username=user[:40],
                         status="open", ts=now, msgs=[])
                tickets.append(t)
            t["msgs"] = (t["msgs"] + [dict(f="c", text=text, ts=now)])[-self.TK_MAX_MSGS:]
            t["ts"] = now
            tid = t["id"]
            self.tk_store(tickets)
        head = f"🆘 <b>تیکت #{tid}</b> از {esc(name or chat)}" + (f" (@{esc(user)})" if user else "") + f"\nآیدی: <code>{chat}</code>"
        keys = [[("✍️ پاسخ", f"tkr:{tid}"), ("🔒 بستن", f"tkc:{tid}")]]
        for a in self.admins():
            self.send(a, f"{head}\n\n{esc(text)}", keys)
        self.send(chat, f"✅ پیام شما برای پشتیبانی ارسال شد (تیکت #{tid}). به‌زودی پاسخ می‌گیرید.", [[("✍️ پیام دیگر", "tk_new")]])

    def tk_reply(self, admin_chat, text):
        """/reply <ticket> <text> (kept for power users; the buttons do the same)."""
        parts = text.split(None, 2)
        if len(parts) < 3 or not parts[1].isdigit():
            return self.send(admin_chat, "فرمت: <code>/reply شماره_تیکت متن پاسخ</code>")
        return self.tk_answer(admin_chat, int(parts[1]), parts[2])

    def tk_post(self, tid, body):
        """Store an admin answer and send it to the customer. Returns (ok, text); the caller decides where the text goes."""
        body, now = str(body or "").strip()[:self.TK_MAX_LEN], int(time.time())
        if not body:
            return False, "پاسخ خالی است."
        with self.lock:
            tickets = self.load("tickets", [])
            t = next((x for x in tickets if x["id"] == tid), None)
            if t is None:
                return False, f"تیکت #{tid} پیدا نشد."
            if t["status"] != "open":
                return False, f"تیکت #{tid} بسته است."
            t["msgs"] = (t["msgs"] + [dict(f="a", text=body, ts=now)])[-self.TK_MAX_MSGS:]
            t["ts"] = now
            customer = t["chat"]
            self.tk_store(tickets)
        self.send(customer, f"💬 <b>پاسخ پشتیبانی</b> (تیکت #{tid})\n\n{esc(body)}", [[("✍️ پیام دیگر", "tk_new")]])
        return True, f"✅ پاسخ برای تیکت #{tid} ارسال شد."

    def tk_end(self, tid):
        """Close a ticket and tell the customer. Returns (ok, text)."""
        with self.lock:
            tickets = self.load("tickets", [])
            t = next((x for x in tickets if x["id"] == tid), None)
            if t is None:
                return False, f"تیکت #{tid} پیدا نشد."
            if t["status"] == "closed":
                return False, f"تیکت #{tid} از قبل بسته است."
            t["status"] = "closed"
            t["ts"] = int(time.time())
            customer = t["chat"]
            self.tk_store(tickets)
        self.send(customer, f"ℹ️ تیکت #{tid} بسته شد. اگر سؤال دیگری دارید، دوباره پیام بدهید.")
        return True, f"✅ تیکت #{tid} بسته شد."

    def tk_answer(self, admin_chat, tid, body):
        ok, text = self.tk_post(tid, body)
        self.tkreply.pop(admin_chat, None)
        if admin_chat:
            self.send(admin_chat, text if ok else "❌ " + text, [[("📨 تیکت‌های باز", "tkl:0")]])
        return ok

    def tk_shut(self, admin_chat, tid):
        ok, text = self.tk_end(tid)
        if admin_chat:
            self.send(admin_chat, text if ok else "❌ " + text, [[("📨 تیکت‌های باز", "tkl:0")]])
        return ok

    def tk_close(self, admin_chat, text):
        """/closeticket <ticket> (kept for power users; the buttons do the same)."""
        parts = text.split()
        if len(parts) < 2 or not parts[1].isdigit():
            return self.send(admin_chat, "فرمت: <code>/closeticket شماره_تیکت</code>")
        return self.tk_shut(admin_chat, int(parts[1]))

    def tk_panel(self, tid, action, text=""):
        """The panel's reply / close buttons. Returns (ok, message)."""
        if not str(tid).isdigit():
            return False, "تیکت پیدا نشد."
        if action == "reply":
            return self.tk_post(int(tid), text)
        return self.tk_end(int(tid))

    def tk_detail(self, tid):
        if not str(tid).isdigit():
            return None
        t = next((x for x in self.load("tickets", []) if x["id"] == int(tid)), None)
        if t is None:
            return None
        return dict(id=t["id"], chat=t["chat"], name=t.get("name", ""), username=t.get("username", ""),
                    status=t["status"], msgs=t["msgs"])

    def tk_list(self, admin_chat):
        open_ = [t for t in self.load("tickets", []) if t["status"] == "open"][-10:]
        if not open_:
            return self.send(admin_chat, "📨 تیکت باز ندارید.")
        lines, keys = [f"📨 <b>تیکت‌های باز ({len(open_)})</b>"], []
        for t in reversed(open_):
            lines.append(f"#{t['id']} · {esc(t.get('name') or t['chat'])}: {esc(self.tk_last(t)[:60])}")
            keys.append([(f"✍️ پاسخ #{t['id']}", f"tkr:{t['id']}"), ("🔒 بستن", f"tkc:{t['id']}")])
        self.send(admin_chat, "\n".join(lines), keys)

    def admin_pending_orders(self, chat):
        """Fallback review queue when Telegram's original receipt notification was missed."""
        pending = [o for o in self.load("orders", []) if o.get("status") == "pending"][-20:]
        if not pending:
            return self.send(chat, "✅ سفارش در انتظار بررسی ندارید.")
        self.send(chat, f"🛒 <b>سفارش‌های در انتظار بررسی ({len(pending)})</b>")
        customers = self.load("customers", {})
        for o in reversed(pending):
            c = customers.get(o.get("chat"), {})
            who = esc(c.get("n") or o.get("chat", "—"))
            username = (" · @" + esc(c.get("u"))) if c.get("u") else ""
            kind = "تمدید" if o.get("email") else "خرید جدید"
            body = (f"🧾 <b>{kind}</b> · <code>{esc(o.get('id', ''))}</code>\n"
                    f"مشتری: {who}{username} · <code>{esc(o.get('chat', ''))}</code>\n"
                    f"محصول: {esc(self.label(o))}\nمبلغ: <b>{self.money(o.get('amount', 0))}</b>\n"
                    f"رسید: {'ثبت شده' if o.get('file') else 'بدون رسید / پرداخت کیف پول'}")
            keys = [[("✅ تأیید", f"ok:{o['id']}"), ("❌ رد", f"no:{o['id']}")]]
            if o.get("file"):
                kind = o.get("file_kind", "photo")
                method, field = (("sendDocument", "document") if kind == "document" else ("sendPhoto", "photo"))
                self.call(self.token(), method, timeout=(8, 20), json=dict(
                    chat_id=chat, **{field: o["file"]}, caption=body[:900],
                    reply_markup={"inline_keyboard": [[{"text": "✅ تأیید", "callback_data": f"ok:{o['id']}"},
                                                       {"text": "❌ رد", "callback_data": f"no:{o['id']}"}]]}))
            else:
                self.send(chat, body, keys)

    def admin_pending_topups(self, chat):
        """Fallback queue for pending wallet top-ups."""
        pending = [t for t in self.load("topups", []) if t.get("status") == "pending"][-20:]
        if not pending:
            return self.send(chat, "✅ درخواست شارژ در انتظار بررسی ندارید.")
        self.send(chat, f"💰 <b>درخواست‌های شارژ در انتظار بررسی ({len(pending)})</b>")
        customers = self.load("customers", {})
        for t in reversed(pending):
            c = customers.get(t.get("chat"), {})
            who = esc(c.get("n") or t.get("chat", "—"))
            body = (f"💰 <b>شارژ کیف پول</b> · <code>{esc(t.get('id', ''))}</code>\n"
                    f"مشتری: {who} · <code>{esc(t.get('chat', ''))}</code>\n"
                    f"مبلغ: <b>{self.money(t.get('amount', 0))}</b>\n"
                    f"رسید: {'ثبت شده' if t.get('file') else 'ثبت نشده'}")
            keys = [[("✅ تأیید", f"tok:{t['id']}"), ("❌ رد", f"tno:{t['id']}")]]
            if t.get("file"):
                kind = t.get("file_kind", "photo")
                method, field = (("sendDocument", "document") if kind == "document" else ("sendPhoto", "photo"))
                self.call(self.token(), method, timeout=(8, 20), json=dict(
                    chat_id=chat, **{field: t["file"]}, caption=body[:900],
                    reply_markup={"inline_keyboard": [[{"text": "✅ تأیید", "callback_data": f"tok:{t['id']}"},
                                                       {"text": "❌ رد", "callback_data": f"tno:{t['id']}"}]]}))
            else:
                self.send(chat, body, keys)

    # ---------- stale requests (found in the gap review) ----------
    PENDING_TTL = 24 * 3600

    def expire_pending(self, now=None):
        """A purchase/renewal or top-up nobody decided within 24 hours is marked expired and the customer is told,
        so it stops blocking a new request. Returns how many were expired."""
        now = int(now or time.time())
        told = []
        with self.lock:
            orders = self.load("orders", [])
            for o in orders:
                if o["status"] == "pending" and now - int(o.get("ts") or 0) > self.PENDING_TTL:
                    o.update(status="expired", done=now, by="auto")
                    told.append((o["chat"], "سفارش"))
            if told:
                self.store("orders", orders)
            tops = self.load("topups", [])
            n_top = 0
            for t in tops:
                if t["status"] == "pending" and now - int(t.get("ts") or 0) > self.PENDING_TTL:
                    t.update(status="expired", done=now, by="auto")
                    told.append((t["chat"], "شارژ کیف پول"))
                    n_top += 1
            if n_top:
                self.store("topups", tops)
        for chat, what in told:
            self.send(chat, f"⌛ درخواست {what} شما به‌دلیل بی‌پاسخ ماندن بیش از ۲۴ ساعت منقضی شد. اگر هنوز می‌خواهید، دوباره اقدام کنید.",
                      [[("🛒 خرید سرویس", "newbuy"), ("💰 کیف پول", "wal")]])
        return len(told)

    # ---------- daily sales report (roadmap step 3) ----------
    def report_settings(self):
        """(enabled, hour) — the report goes out once a day at this hour (server time), to every admin."""
        try:
            hour = int(self.get(self.P + "report_hour") or 21)
        except ValueError:
            hour = 21
        return str(self.get(self.P + "report") or "") == "1", min(max(hour, 0), 23)

    def sales_report(self, since, until=None):
        until = int(until or time.time())
        orders, tops = self.load("orders", []), self.load("topups", [])
        win = lambda ts: since <= int(ts or 0) < until
        done = [o for o in orders if o["status"] == "approved" and win(o.get("done") or o["ts"])]
        new = [o for o in done if o.get("created")]
        top = [t for t in tops if t["status"] == "approved" and win(t.get("done") or t["ts"])]
        return dict(since=since, until=until, sales=len(done), new=len(new), renew=len(done) - len(new),
                    revenue=sum(self.order_amount(o) for o in done),
                    topups=sum(int(t["amount"]) for t in top), topup_n=len(top),
                    joined=sum(1 for c in self.load("customers", {}).values() if win(c.get("t0"))),
                    pending=sum(1 for o in orders if o["status"] == "pending"),
                    topup_pending=sum(1 for t in tops if t["status"] == "pending"),
                    tickets_open=sum(1 for t in self.load("tickets", []) if t["status"] == "open"))

    def report_text(self, r, title):
        when = lambda ts: time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
        return (f"📊 <b>{title}</b>\n"
                f"از {when(r['since'])} تا {when(r['until'])}\n\n"
                f"💰 درآمد فروش: <b>{self.money(r['revenue'])}</b>\n"
                f"🛒 فروش: {r['sales']} (جدید {r['new']} · تمدید {r['renew']})\n"
                f"👛 شارژ کیف پول: {self.money(r['topups'])} ({r['topup_n']} مورد)\n"
                f"👤 مشتری جدید: {r['joined']}\n"
                f"⏳ در انتظار بررسی: {r['pending']} سفارش · {r['topup_pending']} شارژ\n"
                f"🆘 تیکت‌های باز: {r['tickets_open']}")

    def report_tick(self, now=None):
        """Called from poll(): sends the daily report once, at the first check at or after the set hour."""
        on, hour = self.report_settings()
        now = now or time.localtime()
        day = time.strftime("%Y-%m-%d", now)
        if not on or now.tm_hour < hour or self.get(self.P + "report_day") == day:
            return False
        since = int(float(self.get(self.P + "report_last") or 0)) or int(time.time()) - 86400
        self.put({self.P + "report_day": day, self.P + "report_last": str(int(time.time()))})
        text = self.report_text(self.sales_report(since), "گزارش روزانه فروش")
        for a in self.admins():
            self.send(a, text)
        return True

    def report_now(self, admin_chat):
        """/report: the last 24 hours, to the admin who asked."""
        self.send(admin_chat, self.report_text(self.sales_report(int(time.time()) - 86400), "گزارش ۲۴ ساعت گذشته"))

    # ---------- wallet ----------
    def bal(self, chat):
        return int(self.load("wallet", {}).get(str(chat), 0))

    def wallet_add(self, chat, amount):
        """Add (or, when negative, take) money; returns the new balance, or None when it would go below zero."""
        with self.wlock:
            w = self.load("wallet", {})
            b = int(w.get(str(chat), 0)) + int(amount)
            if b < 0:
                return None
            w[str(chat)] = b
            self.store("wallet", w)
            return b

    def wallet_view(self, chat):
        self.send(chat, f"💰 <b>کیف پول</b>\nموجودی: <b>{self.money(self.bal(chat))}</b>\nآیدی عددی شما: <code>{chat}</code>",
                  [[("➕ شارژ کیف پول", "wt")], [("📜 تاریخچه تراکنش‌ها", "wh")], [("💸 انتقال به کاربر دیگر", "wx")]])

    def wallet_transactions(self):
        """Unified wallet transaction feed shared with the web admin panel."""
        rows = []
        for t in self.load("topups", []):
            if t.get("status") == "approved":
                rows.append(dict(ts=int(t.get("done") or t.get("ts") or 0), customer=str(t.get("chat") or ""),
                                 amount=int(t.get("amount") or 0), type="شارژ تأییدشده", reference=str(t.get("id") or "")))
        for o in self.load("orders", []):
            if o.get("status") != "approved":
                continue
            cid = str(o.get("chat") or "")
            ts = int(o.get("done") or o.get("ts") or 0)
            if o.get("paid") == "wallet":
                rows.append(dict(ts=ts, customer=cid, amount=-int(self.order_amount(o) or 0), type="پرداخت خرید سرویس", reference=str(o.get("id") or "")))
            if int(o.get("cashback") or 0) > 0:
                rows.append(dict(ts=ts, customer=cid, amount=int(o.get("cashback") or 0), type="کش‌بک خرید", reference=str(o.get("id") or "")))
        for x in self.load("wallet_log", []):
            amt, ts = int(x.get("amount") or 0), int(x.get("ts") or 0)
            if x.get("frm"):
                rows.append(dict(ts=ts, customer=str(x.get("frm")), amount=-amt, type="انتقال خروجی", reference=str(x.get("to") or "")))
            if x.get("to"):
                rows.append(dict(ts=ts, customer=str(x.get("to")), amount=amt, type="انتقال دریافتی", reference=str(x.get("frm") or "")))
        for x in self.load("admin_wallet_log", []):
            rows.append(dict(ts=int(x.get("ts") or 0), customer=str(x.get("customer") or ""),
                            amount=int(x.get("delta") or 0), type="تغییر دستی مدیر", reference=str(x.get("admin") or "")))
        rows.sort(key=lambda r: r["ts"], reverse=True)
        return rows[:100]

    def wallet_history(self, chat):
        """Build a customer-facing wallet activity view from the same records used by panel approval and sales."""
        cid = str(chat)
        entries = []
        for t in self.load("topups", []):
            if str(t.get("chat")) == cid and t.get("status") == "approved":
                entries.append((int(t.get("done") or t.get("ts") or 0), int(t.get("amount") or 0), "شارژ تأییدشده", str(t.get("id") or "")))
        for o in self.load("orders", []):
            if str(o.get("chat")) != cid or o.get("status") != "approved":
                continue
            if o.get("paid") == "wallet":
                entries.append((int(o.get("done") or o.get("ts") or 0), -int(self.order_amount(o) or 0), "پرداخت خرید سرویس", str(o.get("id") or "")))
            if int(o.get("cashback") or 0) > 0:
                entries.append((int(o.get("done") or o.get("ts") or 0), int(o.get("cashback") or 0), "کش‌بک خرید", str(o.get("id") or "")))
        for x in self.load("wallet_log", []):
            if str(x.get("frm")) == cid:
                entries.append((int(x.get("ts") or 0), -int(x.get("amount") or 0), "انتقال به کاربر", str(x.get("to") or "")))
            if str(x.get("to")) == cid:
                entries.append((int(x.get("ts") or 0), int(x.get("amount") or 0), "دریافت انتقال", str(x.get("frm") or "")))
        for x in self.load("admin_wallet_log", []):
            if str(x.get("customer")) == cid:
                delta = int(x.get("delta") or 0)
                entries.append((int(x.get("ts") or 0), delta, "تغییر موجودی توسط مدیر", str(x.get("admin") or "")))
        entries.sort(key=lambda x: x[0], reverse=True)
        if not entries:
            return self.send(chat, "📜 <b>تاریخچه کیف پول</b>\nهنوز تراکنشی ثبت نشده است.", [[("↩️ بازگشت به کیف پول", "wal")]])
        lines = ["📜 <b>۱۲ تراکنش اخیر کیف پول</b>"]
        for ts, delta, title, ref in entries[:12]:
            date = time.strftime("%Y/%m/%d %H:%M", time.localtime(ts)) if ts else "—"
            sign = "+" if delta >= 0 else "−"
            lines.append(f"\n{date} · {title}\n{sign}{self.money(abs(delta))}" + (f" · <code>{esc(ref[:20])}</code>" if ref else ""))
        self.send(chat, "\n".join(lines), [[("↩️ بازگشت به کیف پول", "wal")]])

    # ---------- wallet transfer (roadmap step 6, first part) ----------
    XFER_MIN = 1000

    def xfer_start(self, chat):
        self.xfer[chat] = dict(step="to")
        self.send(chat, "آیدی عددی گیرنده را بفرستید. گیرنده باید قبلاً ربات را باز کرده باشد.", [[("↩️ لغو", "xcancel")]])

    def xfer_text(self, chat, text):
        st = self.xfer.get(chat) or {}
        text = str(text or "").strip()
        if st.get("step") == "to":
            if not text.isdigit():
                return self.send(chat, "آیدی باید فقط عدد باشد. دوباره بفرستید.", [[("↩️ لغو", "xcancel")]])
            if text == chat:
                return self.send(chat, "نمی‌توانید به خودتان انتقال دهید.", [[("↩️ لغو", "xcancel")]])
            if text not in self.load("customers", {}):
                return self.send(chat, "این آیدی در ربات پیدا نشد. از گیرنده بخواهید ربات را باز کند.", [[("↩️ لغو", "xcancel")]])
            self.xfer[chat] = dict(step="amt", to=text)
            return self.send(chat, f"مبلغ انتقال را به تومان بفرستید (حداقل {self.money(self.XFER_MIN)}).", [[("↩️ لغو", "xcancel")]])
        if st.get("step") == "amt":
            amt = self.digits(text)
            if amt < self.XFER_MIN:
                return self.send(chat, f"مبلغ باید حداقل {self.money(self.XFER_MIN)} باشد.", [[("↩️ لغو", "xcancel")]])
            if amt > self.bal(chat):
                return self.send(chat, f"موجودی کافی نیست. موجودی شما: {self.money(self.bal(chat))}", [[("↩️ لغو", "xcancel")]])
            self.xfer[chat] = dict(step="ok", to=st["to"], amount=amt)
            return self.send(chat, f"انتقال <b>{self.money(amt)}</b> به آیدی <code>{st['to']}</code>؟ این کار برگشت ندارد.",
                             [[("✅ تأیید انتقال", "xok")], [("↩️ لغو", "xcancel")]])
        self.xfer.pop(chat, None)

    def xfer_do(self, chat):
        st = self.xfer.pop(chat, None)
        if not st or st.get("step") != "ok":
            return self.send(chat, "این انتقال دیگر معتبر نیست. دوباره شروع کنید.", [[("💰 کیف پول", "wal")]])
        amt, to = int(st["amount"]), st["to"]
        if self.wallet_add(chat, -amt) is None:
            return self.send(chat, "موجودی کافی نیست؛ انتقال انجام نشد.", [[("💰 کیف پول", "wal")]])
        if self.wallet_add(to, amt) is None:                         # cannot happen for a positive amount; refund to be safe
            self.wallet_add(chat, amt)
            return self.send(chat, "❌ انتقال انجام نشد؛ مبلغ به کیف پول شما برگشت.", [[("💰 کیف پول", "wal")]])
        with self.wlock:
            log = self.load("wallet_log", [])
            log.append(dict(ts=int(time.time()), frm=chat, to=to, amount=amt))
            self.store("wallet_log", log[-2000:])
        self.send(chat, f"✅ {self.money(amt)} به آیدی {to} منتقل شد. موجودی جدید: {self.money(self.bal(chat))}", [[("💰 کیف پول", "wal")]])
        self.send(to, f"💸 {self.money(amt)} از طرف یک کاربر به کیف پول شما اضافه شد. موجودی: {self.money(self.bal(to))}", [[("💰 کیف پول", "wal")]])

    def topup_amount(self, chat, text):
        w, amt = self.sales()["wallet"], self.digits(text)
        if amt < w["min_topup"] or amt > 10**9:
            return self.send(chat, f"مبلغ باید حداقل {self.money(w['min_topup'])} باشد. دوباره بفرستید.")
        self.top[chat] = amt
        self.send(chat, f"شارژ <b>{self.money(amt)}</b>\n{self.cards_text() or '⚠️ شماره کارت هنوز ثبت نشده است؛ با پشتیبانی تماس بگیرید.'}\n\nعکس رسید یا فایل PDF را بفرستید.")

    def topup_receipt(self, chat, file_id, file_kind="photo"):
        amt = self.top.get(chat)
        if amt is None:
            return self.menu(chat)
        with self.lock:
            tops = self.load("topups", [])
            if any(t["chat"] == chat and t["status"] == "pending" for t in tops):
                return self.send(chat, "یک شارژ در انتظار بررسی دارید.")
            self.top.pop(chat, None)
            t = dict(id=secrets.token_hex(6), chat=chat, amount=amt, status="pending", ts=int(time.time()), file=file_id, file_kind=file_kind)
            self.store("topups", (tops + [t])[-1000:])
        for admin in self.admins():
            method = "sendDocument" if file_kind == "document" else "sendPhoto"
            media_key = "document" if file_kind == "document" else "photo"
            self.call(self.token(), method, timeout=(8, 20), json=dict(
                chat_id=admin, **{media_key: file_id}, caption=f"درخواست شارژ کیف پول\n{chat} · {self.money(amt)}",
                reply_markup={"inline_keyboard": [[{"text": "✅ تأیید", "callback_data": f"tok:{t['id']}"},
                                                   {"text": "❌ رد", "callback_data": f"tno:{t['id']}"}]]}))
        self.send(chat, "رسید ثبت شد؛ بعد از بررسی کیف پول شارژ می‌شود.")

    def topup_decide(self, tid, approve, who="telegram"):
        with self.lock:
            tops = self.load("topups", [])
            t = next((x for x in tops if x["id"] == tid), None)
            if not t or t["status"] != "pending":
                return False, "این درخواست قبلاً بررسی شده است."
            t.update(status="approved" if approve else "rejected", done=int(time.time()), by=who)
            self.store("topups", tops)
        if approve:
            b = self.wallet_add(t["chat"], t["amount"])
            self.send(t["chat"], f"✅ کیف پول شما {self.money(t['amount'])} شارژ شد.\nموجودی: {self.money(b)}")
            return True, "✅ شارژ تأیید شد."
        self.send(t["chat"], "❌ رسید شارژ تأیید نشد؛ با پشتیبانی تماس بگیرید.")
        return True, "رد شد."

    def decide_topup(self, tid, approve, who="panel"):
        """Approve or reject a wallet top-up from the web panel (same code path as the Telegram buttons)."""
        return self.topup_decide(tid, approve, who)

    def topup_rows(self):
        """Newest 40 top-up requests for the web panel (the Telegram file id never leaves the server)."""
        customers = self.load("customers", {})
        rows = []
        for t in reversed(self.load("topups", [])[-40:]):
            c = customers.get(t["chat"], {})
            rows.append(dict({k: v for k, v in t.items() if k != "file"}, receipt=bool(t.get("file")),
                             customer=c.get("n") or t["chat"], username=c.get("u", "")))
        return sorted(rows, key=lambda r: r["status"] != "pending")

    def cashback(self, o):
        """Give back cashback_pct % of an approved order to the customer's wallet (once per order)."""
        w = self.sales()["wallet"]
        if not w["enabled"] or not w["cashback_pct"] or o.get("cashback"):
            return 0
        amount = int(self.order_amount(o) * w["cashback_pct"] / 100)
        if amount <= 0:
            return 0
        if self.wallet_add(o["chat"], amount) is None:
            return 0
        with self.lock:
            orders = self.load("orders", [])
            for x in orders:
                if x["id"] == o["id"]:
                    x["cashback"] = amount
            self.store("orders", orders)
        self.send(o["chat"], f"🎁 {self.money(amount)} کش‌بک به کیف پول شما اضافه شد.")
        return amount

    def wallet_pay(self, chat):
        """Pay the chosen plan from the wallet: take the money, create the order and approve it at once (refund when the panel fails)."""
        if chat not in self.waiting or not self.sales()["wallet"]["enabled"]:
            return self.menu(chat)
        email, plan = self.waiting[chat]
        code = plan.get("code")
        with self.lock:
            orders = self.load("orders", [])
            if any(o["chat"] == chat and o["email"] == email and o["status"] == "pending" for o in orders):
                return self.send(chat, "یک درخواست در انتظار بررسی دارید.")
            if code and not self.code_take(chat, code):
                return self.send(chat, "کد تخفیف دیگر معتبر نیست؛ دوباره پلن را انتخاب کنید.", [[("🛒 خرید سرویس", "newbuy")]])
            if self.wallet_add(chat, -plan["amount"]) is None:
                if code:
                    self.code_release(chat, code)
                return self.send(chat, f"موجودی کافی نیست. موجودی شما: {self.money(self.bal(chat))}", [[("➕ شارژ کیف پول", "wt")]])
            order = dict(id=secrets.token_hex(6), chat=chat, email=email, status="pending", ts=int(time.time()), file="", paid="wallet", **plan)
            self.store("orders", (orders + [order])[-2000:])
        self.waiting.pop(chat, None)
        ok, text = self.review(order["id"], True, "wallet")
        if not ok:
            with self.lock:
                orders = self.load("orders", [])
                o = next((x for x in orders if x["id"] == order["id"]), None)
                if o:
                    o.update(status="rejected", done=int(time.time()), by="wallet", note=text[:200])
                    self.store("orders", orders)
            self.wallet_add(chat, plan["amount"])
            if code:
                self.code_release(chat, code)
            self.log.warning("salebot wallet order failed: %s", text)
            return self.send(chat, "❌ انجام سفارش ممکن نشد؛ مبلغ به کیف پول برگشت. با پشتیبانی تماس بگیرید.")
        self.send(chat, f"💰 از کیف پول پرداخت شد. موجودی: {self.money(self.bal(chat))}")

    def admin_wallet(self, chat, text):
        parts = text.split()
        sign = -1 if len(parts) > 2 and parts[2].startswith("-") else 1
        if len(parts) < 3 or not parts[1].isdigit() or not self.digits(parts[2]):
            return self.send(chat, "فرمت: <code>/wallet آیدی_عددی +50000</code> (یا -50000 برای کسر)")
        b = self.wallet_add(parts[1], sign * min(self.digits(parts[2]), 10**9))
        if b is None:
            return self.send(chat, "❌ موجودی مشتری برای این کسر کافی نیست.")
        # Keep an immutable-style audit trail for manual administrator balance changes.
        with self.wlock:
            audit = self.load("admin_wallet_log", [])
            audit.append(dict(ts=int(time.time()), admin=str(chat), customer=str(parts[1]),
                              delta=sign * min(self.digits(parts[2]), 10**9), balance=b))
            self.store("admin_wallet_log", audit[-2000:])
        self.send(chat, f"✅ موجودی {parts[1]}: {self.money(b)}\nتغییر در سوابق مدیریتی ثبت شد.")
        self.send(parts[1], f"💰 موجودی کیف پول شما به {self.money(b)} تغییر کرد.")

    def admin_customer_lookup(self, admin_chat, raw_chat):
        """Admin-only customer overview: balance, recent purchases/top-ups, and linked service count."""
        customer_id = str(raw_chat or "").strip()
        if not customer_id.isdigit():
            return self.send(admin_chat, "❌ آیدی مشتری باید فقط شامل عدد باشد. دوباره از دکمه جستجوی مشتری استفاده کنید.")
        if customer_id not in self.load("customers", {}):
            return self.send(admin_chat, "❌ این مشتری در ربات ثبت نشده است.", [[("🔎 جستجوی مشتری", "am:lookup")]])
        customer = self.load("customers", {}).get(customer_id, {})
        orders = [o for o in self.load("orders", []) if str(o.get("chat")) == customer_id]
        topups = [t for t in self.load("topups", []) if str(t.get("chat")) == customer_id]
        wallet_changes = [x for x in self.load("admin_wallet_log", []) if str(x.get("customer")) == customer_id]
        links = self.load("links", {}).get(customer_id, [])
        status = {"pending": "در انتظار", "approved": "تأییدشده", "rejected": "ردشده", "expired": "منقضی"}
        lines = ["🔎 <b>پرونده مشتری</b>", f"👤 نام: {esc(customer.get('n') or 'ثبت نشده')}"]
        if customer.get("u"):
            lines.append(f"🔗 نام کاربری: @{esc(customer['u'])}")
        lines += [f"🆔 آیدی: <code>{customer_id}</code>", f"💰 موجودی کیف پول: <b>{self.money(self.bal(customer_id))}</b>",
                  f"🛍 تعداد سفارش‌ها: {len(orders)}", f"💳 تعداد درخواست‌های شارژ: {len(topups)}",
                  f"🔌 سرویس‌های متصل‌شده: {len(links)}", f"🧾 تغییرات دستی کیف پول: {len(wallet_changes)}"]
        if orders:
            lines.append("\n<b>آخرین سفارش‌ها</b>")
            for o in sorted(orders, key=lambda x: int(x.get("ts", 0)), reverse=True)[:5]:
                lines.append(f"• <code>{esc(o.get('id', ''))}</code> · {esc(status.get(o.get('status'), o.get('status', '—')))} · {self.money(o.get('amount', 0))}")
        if topups:
            lines.append("\n<b>آخرین شارژها</b>")
            for t in sorted(topups, key=lambda x: int(x.get("ts", 0)), reverse=True)[:3]:
                lines.append(f"• <code>{esc(t.get('id', ''))}</code> · {esc(status.get(t.get('status'), t.get('status', '—')))} · {self.money(t.get('amount', 0))}")
        return self.send(admin_chat, "\n".join(lines), [[("🔎 جستجوی مشتری دیگر", "am:lookup")], [("⚙️ تنظیمات مدیریت", "bset")]])

    # ---------- discount codes ----------
    @staticmethod
    def norm_code(text):
        c = str(text or "").strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")).upper()
        return c if re.fullmatch(r"[A-Z0-9_-]{2,20}", c) else ""

    def code_add(self, code, pct, max_uses=0, days=0):
        """Create or update a code (the use counter of an existing code is kept). Returns an error text or None."""
        code = self.norm_code(code)
        if not code:
            return "نام کد باید ۲ تا ۲۰ حرف انگلیسی/عدد باشد"
        if not 1 <= pct <= 90:
            return "درصد تخفیف باید بین ۱ تا ۹۰ باشد"
        with self.clock:
            codes = self.load("codes", {})
            old = codes.get(code, {})
            codes[code] = dict(pct=int(pct), max=max(int(max_uses), 0), used=int(old.get("used", 0)), by=old.get("by", []),
                               exp=int(time.time()) + int(days) * 86400 if days else 0, on=True)
            self.store("codes", dict(list(codes.items())[-200:]))
        return None

    def code_del(self, code):
        with self.clock:
            codes = self.load("codes", {})
            if codes.pop(self.norm_code(code), None) is None:
                return False
            self.store("codes", codes)
            return True

    @staticmethod
    def code_error(e, chat):
        """Why `chat` cannot use code entry `e` right now ('' when it can)."""
        if not e or not e.get("on", True):
            return "کد تخفیف معتبر نیست."
        if e.get("exp") and e["exp"] < time.time():
            return "مهلت این کد تمام شده است."
        if e.get("max") and e.get("used", 0) >= e["max"]:
            return "ظرفیت استفاده از این کد تمام شده است."
        if chat in e.get("by", []):
            return "شما قبلاً از این کد استفاده کرده‌اید."
        return ""

    def code_take(self, chat, code):
        """Reserve one use for this customer when the order is created."""
        with self.clock:
            codes = self.load("codes", {})
            e = codes.get(code)
            if self.code_error(e, chat):
                return False
            e["used"], e["by"] = e.get("used", 0) + 1, e.get("by", []) + [chat]
            self.store("codes", codes)
            return True

    def code_release(self, chat, code):
        """A rejected order gives its use back."""
        with self.clock:
            codes = self.load("codes", {})
            e = codes.get(code)
            if e and chat in e.get("by", []):
                e["by"] = [x for x in e["by"] if x != chat]
                e["used"] = max(e.get("used", 0) - 1, 0)
                self.store("codes", codes)

    def codes_live(self):
        return any(not self.code_error(e, "") for e in self.load("codes", {}).values())

    def code_rows(self):
        return [dict(code=k, pct=e["pct"], max=e.get("max", 0), used=e.get("used", 0), exp=e.get("exp", 0), on=e.get("on", True))
                for k, e in self.load("codes", {}).items()]

    def codes_op(self, d):
        """Panel action {op: add|del, code, pct, max, days}; returns an error text or None."""
        if d.get("op") == "del":
            return None if self.code_del(d.get("code")) else "کدی با این نام نیست"
        n = lambda k: int(self.num(d.get(k), 0, 100000, 0))
        return self.code_add(d.get("code"), n("pct"), n("max"), min(n("days"), 3650))

    def apply_code(self, chat, text):
        code = self.norm_code(text)
        if chat not in self.waiting:
            return self.send(chat, "اول یک پلن انتخاب کنید.", [[("🛒 خرید سرویس", "newbuy")]])
        email, plan = self.waiting[chat]
        if plan.get("code"):
            return self.send(chat, "یک کد تخفیف قبلاً روی این سفارش اعمال شده است.")
        e = self.load("codes", {}).get(code)
        err = self.code_error(e, chat)
        if err:
            return self.send(chat, "❌ " + err, [[("🏷 کد دیگر", "dc")]])
        amount = plan["amount"] * (100 - e["pct"]) // 100
        plan = dict(plan, amount=amount, price=self.money(amount) + f" (کد {code}: {e['pct']}٪ تخفیف)", code=code, pct=e["pct"])
        self.waiting[chat] = (email, plan)
        self.payment_msg(chat, plan)

    def custom_volume_amount(self, chat, text):
        """Create a one-off GB-only product, priced by the configured rate per GB."""
        cfg = self.sales()["custom_volume"]
        raw = str(text or "").translate(_DIGITS).replace(",", ".").strip()
        try:
            gb = float(raw)
        except (TypeError, ValueError):
            return self.send(chat, "حجم نامعتبر است؛ فقط عدد گیگابایت مثل 5 یا 2.5 وارد کنید.")
        if not math.isfinite(gb) or gb < cfg["min_gb"] or gb > cfg["max_gb"]:
            return self.send(chat, f"حجم باید بین {cfg['min_gb']:g} و {cfg['max_gb']:g} گیگابایت باشد.")
        gb = round(gb, 3)
        amount = int(round(gb * cfg["price_per_gb"]))
        if amount <= 0:
            return self.send(chat, "مبلغ سفارش نامعتبر است. تنظیم قیمت هر گیگ را بررسی کنید.")
        svc = self.panel_ok(self.load("service", {}))
        if not svc:
            self.custom_volume_wait.discard(chat)
            return self.send(chat, "❌ سرویس قابل ساخت نیست؛ پنل و اینباندهای فروش را در تنظیمات ربات انتخاب کنید.")
        plan = dict(pid="custom", name="حجم دلخواه", gb=gb, days=0, amount=amount,
                    price=self.money(amount), panel=svc, coef=1, custom_volume=True)
        self.custom_volume_wait.discard(chat)
        self.waiting[chat] = (None, plan)
        return self.payment_msg(chat, plan)

    def payment_msg(self, chat, plan):
        """Step 1 of paying: show the order and let the customer choose how to pay."""
        self.waiting.setdefault(chat, (None, plan))
        self.waiting[chat] = (self.waiting[chat][0], plan)
        bal = self.bal(chat)
        keys = [[("💳 کارت به کارت", "pm:card")]]
        if self.sales()["wallet"]["enabled"]:
            if bal >= plan["amount"]:
                keys.append([(f"💰 پرداخت از کیف پول ({self.money(bal)})", "wp")])
            else:
                keys.append([(f"💰 کیف پول: موجودی کافی نیست ({self.money(bal)})", "wt")])
        if not plan.get("code") and self.codes_live():
            keys.append([("🏷 کد تخفیف", "dc")])
        keys.append([("✖️ لغو خرید", "buycancel")])
        self.send(chat, f"🧾 <b>سفارش شما</b>\n{esc(self.label(plan))}\n💰 مبلغ قابل پرداخت: <b>{esc(plan['price'])}</b>\n\n"
                        "روش پرداخت را انتخاب کنید:", keys)

    def pay_card(self, chat):
        """Step 2 (card to card): the card number set in the bot settings, then wait for the receipt photo."""
        if chat not in self.waiting:
            return self.menu(chat)
        plan = self.waiting[chat][1]
        card = self.cards_text()
        if not card:
            for a in self.admins():
                self.send(a, f"⚠️ مشتری <code>{chat}</code> می‌خواست با کارت به کارت پرداخت کند، ولی در تنظیمات ربات هیچ کارت بانکی ثبت نشده و متن پرداخت هم خالی است.")
            body = "⚠️ شماره کارت هنوز ثبت نشده است. لطفاً با پشتیبانی تماس بگیرید."
        else:
            body = card
        self.send(chat, f"💳 <b>پرداخت کارت به کارت</b>\nمبلغ: <b>{esc(plan['price'])}</b>\n\n{body}\n\n"
                        "عکس رسید یا فایل PDF رسید را همین‌جا بفرستید.",
                  [[("↩️ تغییر روش پرداخت", "pm:back"), ("✖️ لغو خرید", "buycancel")]])

    def admin_codes(self, chat, text):
        parts = text.split()
        cmd = parts[0].lower().split("@")[0]
        if cmd == "/codes":
            rows = self.code_rows()
            if not rows:
                return self.send(chat, "کدی ثبت نشده است.\nساخت: <code>/code NAME 20 [سقف‌استفاده] [روز‌اعتبار]</code>")
            return self.send(chat, "🏷 <b>کدهای تخفیف</b>\n" + "\n".join(
                f"<code>{esc(r['code'])}</code> · {r['pct']}٪ · {r['used']}/{r['max'] or '∞'}"
                + (f" · تا {time.strftime('%Y-%m-%d', time.gmtime(r['exp']))}" if r["exp"] else "") for r in rows))
        if cmd == "/delcode":
            return self.send(chat, "🗑 حذف شد." if len(parts) > 1 and self.code_del(parts[1]) else "کدی با این نام نیست.")
        nums = [self.digits(x) for x in parts[2:5]] + [0, 0, 0]
        err = self.code_add(parts[1], nums[0], nums[1], nums[2]) if len(parts) > 2 else "فرمت: /code NAME 20 [سقف‌استفاده] [روز‌اعتبار]"
        self.send(chat, "❌ " + err if err else f"✅ کد <code>{esc(self.norm_code(parts[1]))}</code> ثبت شد.")

    # ---------- forced channel membership ----------
    def channels(self):
        c = self.sales()["channels"]
        return c["list"] if c["enabled"] else []

    def missing_channels(self, chat, force=False):
        chans = self.channels()
        if not chans or (not force and time.time() - self.joined.get(chat, 0) < 600):
            return []
        miss, broken = [], False
        for ch in chans:
            status, j = self.call(self.token(), "getChatMember", timeout=(8, 15), json={"chat_id": ch, "user_id": int(chat)})
            if not j.get("ok"):
                broken = True        # the bot is not an admin of that channel: never lock customers out because of it
                why = str(j.get("description") or f"HTTP {status}")[:140]
                self.put({self.P + "chan_err": f"{ch}: " + why})
                self.warn_admins(f"⚠️ عضویت اجباری کار نمی‌کند: بررسی عضویت در {ch} ممکن نیست ({why}).\n"
                                 "ربات را در همان کانال <b>ادمین</b> کنید و آیدی کانال را بررسی کنید. تا آن موقع مشتری‌ها بدون عضویت عبور می‌کنند.\n"
                                 "برای تست: /checkch")
                continue
            r = j.get("result") or {}
            if not (r.get("status") in ("creator", "administrator", "member") or (r.get("status") == "restricted" and r.get("is_member"))):
                miss.append(ch)
        if not broken and self.get(self.P + "chan_err"):
            self.put({self.P + "chan_err": ""})
        if not miss:
            self.joined[chat] = time.time()
        return miss

    def warn_admins(self, text):
        """At most one warning per 6 hours, so a broken channel does not spam the admins."""
        if time.time() - float(self.get(self.P + "warn_ts") or 0) < 6 * 3600:
            return
        self.put({self.P + "warn_ts": str(time.time())})
        for a in self.admins():
            self.send(a, text)

    def check_channels(self, chat):
        """/checkch for admins: can the bot read each channel's member list, and is this admin a member (admins skip the lock)."""
        chans = self.sales()["channels"]
        if not chans["list"]:
            return self.send(chat, "هیچ کانالی در تنظیمات عضویت اجباری ثبت نشده است.")
        lines = ["📢 <b>بررسی عضویت اجباری</b>" + ("" if chans["enabled"] else " (غیرفعال است)")]
        for ch in chans["list"]:
            status, j = self.call(self.token(), "getChatMember", timeout=(8, 15), json={"chat_id": ch, "user_id": int(chat)})
            lines.append(f"{'✅' if j.get('ok') else '❌'} {esc(ch)} — " + (f"ربات کانال را می‌بیند؛ وضعیت شما: {(j.get('result') or {}).get('status')}"
                         if j.get("ok") else esc(str(j.get("description") or f"HTTP {status}")[:140]) + " ← ربات باید ادمین کانال باشد"))
        lines.append("ℹ️ ادمین‌های ربات از قفل عضویت معاف‌اند؛ برای تست با اکانت دیگری وارد ربات شوید.")
        self.send(chat, "\n".join(lines))

    def gate(self, chat, cb):
        if not self.channels():
            return True
        miss = self.missing_channels(chat, bool(cb and cb.get("data") == "chk"))
        if not miss:
            return True
        keys = [[("📢 " + ch, "https://t.me/" + ch.lstrip("@"))] for ch in miss if ch.startswith("@")]
        self.send(chat, "برای استفاده از ربات ابتدا در کانال‌های زیر عضو شوید، سپس «بررسی عضویت» را بزنید.\n" + "\n".join(miss),
                  keys + [[("✅ بررسی عضویت", "chk")]])
        return False

    # ---------- welcome gift ----------
    def gift_enroll(self, chat):
        g = self.sales()["gift"]
        if not g["enabled"]:
            return
        gifts = self.load("gifts", {})
        if chat not in gifts:
            gifts[chat] = dict(s="queued", due=int(time.time()) + g["delay"] * 60, n=0)
            self.store("gifts", gifts)

    def gift_options(self):
        return [o for o in self.sales()["gift"]["options"] if o["enabled"]]

    def gift_offer(self, chat, opts):
        if len(opts) == 1:
            return self.gift_give(chat, opts[0])
        self.send(chat, "🎁 یک اشتراک هدیه برای شما آماده است؛ یکی را انتخاب کنید:",
                  [[(o["title"], f"gf:{o['id']}")] for o in opts] + [[("⏳ بعداً", "gf:later")]])
        gifts = self.load("gifts", {})
        gifts[chat] = dict(gifts.get(chat) or {}, s="offered")
        self.store("gifts", gifts)

    def gift_give(self, chat, opt):
        """Deliver one gift. The quota is only used after a successful delivery; a failure is retried (3 times)."""
        gifts = self.load("gifts", {})
        e = gifts.get(chat) or dict(s="queued", n=0)
        if e.get("s") == "delivered":
            return
        name, err = self.create(chat, opt["gb"], opt["days"], opt.get("panel") or None, opt.get("prefix") or "gift", opt.get("coef", 1))
        if err:
            e["n"], e["err"] = e.get("n", 0) + 1, err[:100]
            e["s"], e["due"] = ("queued", int(time.time()) + 3600) if e["n"] < 3 else ("failed", 0)
            self.log.warning("salebot gift failed: %s", err)
        else:
            e.update(s="delivered", opt=opt["id"], at=int(time.time()))
        gifts[chat] = e
        self.store("gifts", gifts)
        if not err:
            self.deliver(chat, name, "🎁 اشتراک هدیه شما آماده است.")

    def gift_tick(self):
        if not self.sales()["gift"]["enabled"]:
            return
        opts, now, done = self.gift_options(), time.time(), 0
        if not opts:
            return
        for chat, e in list(self.load("gifts", {}).items()):
            if e.get("s") == "queued" and e.get("due", 0) <= now and done < 15:
                done += 1
                self.gift_offer(chat, opts)

    # ---------- referral ----------
    def ref_record(self, chat, payload, is_new):
        r = self.sales()["referral"]
        if not (r["enabled"] and is_new and payload.startswith("ref")):
            return
        inviter = payload[3:]
        refs = self.load("refs", {})
        if not inviter.isdigit() or inviter == chat or chat in refs or inviter not in self.load("customers", {}):
            return
        refs[chat] = inviter
        self.store("refs", refs)
        stamps = self.load("ref_ts", {})
        stamps[chat] = int(time.time())
        self.store("ref_ts", stamps)
        self.referral_is_held(inviter)
        if r["trigger"] == "join":
            self.ref_reward(chat)

    def referral_is_held(self, inviter):
        """Rate-limit unusually rapid referral bursts; Telegram IDs alone cannot prove fake identity."""
        cfg = self.sales().get("referral_guard", {})
        if not cfg.get("enabled") or not cfg.get("auto_hold", True):
            return False
        held = self.load("ref_hold_notice", {})
        if str(inviter) in held:
            return True
        refs = self.load("refs", {})
        stamps = self.load("ref_ts", {})
        reviewed = self.load("ref_reviewed", {})
        cutoff = max(int(time.time()) - int(cfg.get("window_minutes", 60)) * 60,
                     int(reviewed.get(str(inviter), 0) or 0))
        recent = [child for child, owner in refs.items()
                  if owner == inviter and int(stamps.get(child, 0) or 0) > cutoff]
        if len(recent) < int(cfg.get("min_invites", 5)):
            return False
        if str(inviter) not in held:
            for admin in self.admins():
                self.send(admin, f"⚠️ الگوی دعوت غیرعادی برای کاربر <code>{esc(inviter)}</code> شناسایی شد: {len(recent)} دعوت در {cfg.get('window_minutes', 60)} دقیقه. پاداش‌ها تا بررسی دستی متوقف شدند. این هشدار به‌تنهایی اثبات جعلی بودن حساب‌ها نیست.")
            held[str(inviter)] = int(time.time())
            self.store("ref_hold_notice", held)
        return True

    def ref_reward(self, chat):
        r, refs, paid = self.sales()["referral"], self.load("refs", {}), self.load("refpaid", {})
        inviter = refs.get(chat)
        if not (r["enabled"] and inviter) or chat in paid or self.referral_is_held(inviter):
            return
        if r["max_rewards"] and sum(1 for k in paid if refs.get(k) == inviter) >= r["max_rewards"]:
            return
        paid[chat] = int(time.time())
        self.store("refpaid", paid)
        if r["invitee_gb"] or r["invitee_days"]:
            self.grant(chat, r["invitee_gb"], r["invitee_days"], "🎁 هدیهٔ ورود با لینک دعوت")
        if r["inviter_gb"] or r["inviter_days"]:
            self.grant(inviter, r["inviter_gb"], r["inviter_days"], "🎁 پاداش دعوت دوستان")

    def grant(self, chat, gb, days, title):
        """Add volume/days to the customer's newest service, or create a small service when they have none."""
        try:
            rows = {c["email"]: c for c in self.clients()}
            mine = [rows[e] for e in self.load("links", {}).get(chat, []) if e in rows]
            if not mine:
                name, err = self.create(chat, gb or 1, days, None, "ref")
                if err:
                    self.log.warning("salebot reward failed: %s", err)
                    return False
                self.deliver(chat, name, title)
                return True
            c, body, left = mine[-1], {}, self.days_left(mine[-1])
            if days and left is not None:
                body.update(days=left + int(days), start_after_first_use=int(c.get("expiry") or 0) < 0)
            if gb and float(c.get("volume") or 0):
                body["volume"] = float(c["volume"]) + float(gb)
            if not body:
                return False
            code, _ = self.api("PUT", "/api/clients/" + quote(c["email"], safe=""), body)
            if code < 300:
                self.send(chat, f"{title}\n+{float(gb):g} گیگ · +{int(days)} روز به سرویس شما اضافه شد.")
            return code < 300
        except Exception:
            self.log.exception("salebot reward failed")
            return False

    def fetch_username(self):
        status, j = self.call(self.token(), "getMe", timeout=(8, 15))
        if j.get("ok"):
            self.put({self.P + "username": j["result"].get("username", "")})

    def handle(self, u):
        cb = u.get("callback_query")
        msg = (cb.get("message") if cb else u.get("message")) or {}
        chat = str(((cb or msg).get("from") or {}).get("id", ""))
        if cb:
            self.call(self.token(), "answerCallbackQuery", timeout=(8, 10), json={"callback_query_id": cb["id"]})
        if (msg.get("chat") or {}).get("type") != "private":
            return
        if chat in self.load("blocked", []) and chat not in self.admins():
            return
        is_new = self.touch(chat, (cb or msg).get("from") or {})
        text0 = "" if cb else str(msg.get("text") or "").strip()
        if text0.startswith("/start ") and not text0.startswith("/start  "):
            self.ref_record(chat, text0.split(None, 1)[1].strip(), is_new)
        if chat not in self.admins():
            if not self.gate(chat, cb):
                return
            self.gift_enroll(chat)
        if cb:
            return self.button(chat, cb.get("data", ""))
        if msg.get("photo"):
            self.coding.discard(chat)
            if self.top.get(chat):
                return self.topup_receipt(chat, msg["photo"][-1]["file_id"], "photo")
            return self.receipt(chat, msg["photo"][-1]["file_id"], "photo")
        if msg.get("document"):
            self.coding.discard(chat)
            doc = msg["document"]
            mime = str(doc.get("mime_type") or "").lower()
            if mime not in ("application/pdf", "image/jpeg", "image/png", "image/webp"):
                return self.send(chat, "فقط فایل PDF یا تصویر رسید (JPG/PNG/WEBP) قابل قبول است.")
            if self.top.get(chat) is not None:
                return self.topup_receipt(chat, doc["file_id"], "document")
            return self.receipt(chat, doc["file_id"], "document")
        text = str(msg.get("text") or "").strip()
        if text.lower().split("@", 1)[0] in ("/cancel", "لغو خرید"):
            self.waiting.pop(chat, None)
            self.custom_volume_wait.discard(chat)
            self.coding.discard(chat)
            return self.send(chat, "فرایند خرید لغو شد.", [[("🛒 خرید سرویس", "newbuy"), ("🧾 حساب کاربری", "acc")]])
        kind = self.kbd_kind(chat, text)
        if kind:                                  # a button of the bottom keyboard: it also ends whatever the customer was typing
            self.tkreply.pop(chat, None)
            return self.button(chat, kind)
        if chat in self.admins() and chat in self.admin_wait and text and not text.startswith("/"):
            action = self.admin_wait.pop(chat)
            if action == "wallet":
                parts = text.split()
                return self.admin_wallet(chat, "/wallet " + " ".join(parts))
            if action == "addcode":
                parts = text.split()
                return self.admin_codes(chat, "/code " + " ".join(parts))
            if action == "lookup":
                return self.admin_customer_lookup(chat, text)
        if chat in self.admins() and text.split(None, 1)[:1] and text.split()[0].lower().split("@")[0] in ("/code", "/codes", "/delcode", "/checkch"):
            if text.split()[0].lower().split("@")[0] == "/checkch":
                return self.check_channels(chat)
            return self.admin_codes(chat, text)
        if chat in self.admins() and text.split()[:1] and text.split()[0].lower().split("@")[0] == "/wallet":
            return self.admin_wallet(chat, text)
        if chat in self.admins() and text.split()[:1] and text.split()[0].lower().split("@")[0] == "/refrelease":
            parts = text.split()
            if len(parts) != 2 or not parts[1].isdigit():
                return self.send(chat, "فرمت: <code>/refrelease آیدی_عددی</code>")
            held = self.load("ref_hold_notice", {})
            if parts[1] not in held:
                return self.send(chat, "برای این کاربر محدودیت رفرال فعالی ثبت نشده است.")
            held.pop(parts[1], None)
            self.store("ref_hold_notice", held)
            refs, stamps = self.load("refs", {}), self.load("ref_ts", {})
            reviewed = self.load("ref_reviewed", {})
            reviewed[parts[1]] = max([int(stamps.get(child, 0) or 0) for child, owner in refs.items() if owner == parts[1]] or [int(time.time())])
            self.store("ref_reviewed", reviewed)
            self.send(parts[1], "✅ بررسی دستی انجام شد و محدودیت پاداش دعوت شما برداشته شد.")
            return self.send(chat, "محدودیت رفرال کاربر برداشته شد.")
        if chat in self.admins() and chat in self.tkreply and text and not text.startswith("/"):
            return self.tk_answer(chat, self.tkreply.pop(chat), text)
        if chat in self.admins() and text.split()[:1] and text.split()[0].lower().split("@")[0] == "/orders":
            return self.admin_pending_orders(chat)
        if chat in self.admins() and text.split()[:1] and text.split()[0].lower().split("@")[0] == "/topups":
            return self.admin_pending_topups(chat)
        if chat in self.admins() and text.split()[:1] and text.split()[0].lower().split("@")[0] == "/tickets":
            return self.tk_list(chat)
        if chat in self.admins() and text.split()[:1] and text.split()[0].lower().split("@")[0] == "/report":
            return self.report_now(chat)
        if chat in self.admins() and text.split()[:1] and text.split()[0].lower().split("@")[0] == "/reply":
            return self.tk_reply(chat, text)
        if chat in self.admins() and text.split()[:1] and text.split()[0].lower().split("@")[0] == "/closeticket":
            return self.tk_close(chat, text)
        if chat in self.custom_volume_wait and text and not text.startswith("/"):
            return self.custom_volume_amount(chat, text)
        if self.top.get(chat) == 0 and text and not text.startswith("/"):
            return self.topup_amount(chat, text)
        if chat in self.coding and text and not text.startswith("/"):
            self.coding.discard(chat)
            return self.apply_code(chat, text)
        if chat in self.xfer and text and not text.startswith("/"):
            return self.xfer_text(chat, text)
        if chat in self.tkwait and text and not text.startswith("/"):
            return self.tk_receive(chat, (cb or msg).get("from") or {}, text)
        if "://" not in text:
            return self.menu(chat)
        tail = text.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
        found = next((c for c in self.clients() if len(tail) >= 8 and c.get("seq")
                      and str(c.get("sub") or "").rstrip("/").rsplit("/", 1)[-1] == tail), None)
        if not found:
            return self.send(chat, "سرویسی با این لینک پیدا نشد.")
        links = self.load("links", {})
        links[chat] = sorted(set(links.get(chat, [])) | {found["email"]})
        self.store("links", links)
        self.send(chat, "✅ سرویس متصل شد.", [[("📊 سرویس‌های من", "my")]])

    def button(self, chat, data):
        kind, _, arg = data.partition(":")
        if kind == "m":
            return self.button(chat, arg)
        if not kind.startswith("x"):
            self.xfer.pop(chat, None)            # any other button leaves a pending transfer
        if kind != "dc":
            self.coding.discard(chat)
        if kind != "wt":
            self.top.pop(chat, None)
        if kind in ("tok", "tno"):
            if chat in self.admins():
                self.send(chat, self.topup_decide(arg, kind == "tok")[1])
            return
        if kind == "history":
            return self.order_history(chat)
        if kind == "track":
            return self.track_order(chat, arg)
        if kind == "wal":
            return self.wallet_view(chat) if self.sales()["wallet"]["enabled"] else self.menu(chat)
        if kind == "wh":
            return self.wallet_history(chat) if self.sales()["wallet"]["enabled"] else self.menu(chat)
        if kind == "wt":
            w = self.sales()["wallet"]
            if not w["enabled"]:
                return self.menu(chat)
            self.top[chat] = 0
            return self.send(chat, f"💰 مبلغ شارژ را به تومان بفرستید (حداقل {self.money(w['min_topup'])}).")
        if kind == "cv":
            cfg = self.sales()["custom_volume"]
            if not cfg["enabled"] or cfg["price_per_gb"] <= 0:
                return self.menu(chat)
            self.custom_volume_wait.add(chat)
            return self.send(chat, f"📦 حجم دلخواه را به گیگابایت وارد کنید.\nحداقل: {cfg['min_gb']:g} GB · حداکثر: {cfg['max_gb']:g} GB\nقیمت هر گیگ: {self.money(cfg['price_per_gb'])}\n\nمثلاً: 5 یا 2.5", [[("↩️ لغو", "buycancel")]])
        if kind == "pm":
            if arg == "card":
                return self.pay_card(chat)
            if chat in self.waiting:
                return self.payment_msg(chat, self.waiting[chat][1])
            return self.menu(chat)
        if kind == "buycancel":
            self.waiting.pop(chat, None)
            self.coding.discard(chat)
            return self.send(chat, "فرایند خرید لغو شد.", [[("🛒 خرید سرویس", "newbuy"), ("🧾 حساب کاربری", "acc")]])
        if kind == "wp":
            return self.wallet_pay(chat)
        if kind == "dc":
            if chat not in self.waiting:
                return self.menu(chat)
            self.coding.add(chat)
            return self.send(chat, "🏷 کد تخفیف را بفرستید.")
        if kind in ("ok", "no"):
            if chat in self.admins():
                self.decide(chat, arg, kind == "ok")
            return
        if kind != "tk_new":
            self.tkwait.discard(chat)
        if kind == "wx":
            return self.xfer_start(chat)
        if kind == "xcancel":
            self.xfer.pop(chat, None)
            return self.send(chat, "انتقال لغو شد.", [[("💰 کیف پول", "wal")]])
        if kind == "xok":
            return self.xfer_do(chat)
        if kind in ("tkr", "tkc", "tkx", "tkl"):
            if chat not in self.admins():
                return
            if kind == "tkl":
                return self.tk_list(chat)
            if kind == "tkx":
                self.tkreply.pop(chat, None)
                return self.send(chat, "لغو شد.")
            tid = int(arg) if arg.isdigit() else 0
            if kind == "tkc":
                return self.tk_shut(chat, tid)
            self.tkreply[chat] = tid
            return self.send(chat, f"✍️ پاسخ خود را برای تیکت #{tid} بنویسید.", [[("↩️ لغو", "tkx:0")]])
        if kind == "help":
            self.send(chat, esc(self.get(self.P + "support") or "پشتیبانی هنوز تنظیم نشده است."))
            return self.send(chat, "برای ارسال پیام به پشتیبانی، دکمه‌ی زیر را بزنید.", [[("✍️ ارسال پیام به پشتیبانی", "tk_new")]])
        if kind == "tk_new":
            return self.tk_ask(chat)
        if kind == "newbuy":
            plans = self.plans()
            paused = [p for p in self.plan_list() if not p.get("active", True) and p.get("pid")][:6]
            if not plans and not paused:
                return self.send(chat, "فعلاً پلنی تعریف نشده است.")
            rows = [[(self.label(p), f"np:{i}")] for i, p in enumerate(plans)]
            rows += [[(f"⏸ {self.label(p)} · ناموجود، خبرم کن", f"wl:{p['pid']}")] for p in paused]
            if self.sales()["custom_volume"]["enabled"]:
                rows.append([("📦 خرید حجم دلخواه", "cv")])
            return self.send(chat, "پلن مورد نظر را انتخاب کنید:", rows)
        if kind == "wl":
            if not any(p.get("pid") == arg for p in self.plan_list()):
                return self.send(chat, "این پلن پیدا نشد.")
            self.wait_add(chat, arg)
            return self.send(chat, "✅ ثبت شد. به محض موجود شدن این پلن خبرتان می‌کنیم.")
        if kind == "bp":
            plan = next((p for p in self.plans() if p["pid"] == arg), None)
            if not plan:
                return self.send(chat, "این پلن فعلاً موجود نیست.", [[("🛒 خرید سرویس", "newbuy")]])
            self.waiting[chat] = (None, plan)
            return self.payment_msg(chat, plan)
        if kind == "np":
            plans = self.plans()
            if arg.isdigit() and int(arg) < len(plans):
                plan = plans[int(arg)]
                self.waiting[chat] = (None, plan)
                self.payment_msg(chat, plan)
            return
        if kind == "chk":
            return self.menu(chat)
        if kind == "acc":
            return self.account_view(chat)
        if kind == "shop":
            return self.shop_view(chat)
        if kind == "edu":
            return self.edu_view(chat)
        if kind == "edi":
            return self.edu_view(chat, arg)
        if kind == "wheel":
            return self.wheel_view(chat)
        if kind == "spin":
            return self.wheel_spin(chat)
        if kind == "am":
            if chat not in self.admins():
                return
            if arg == "orders": return self.admin_pending_orders(chat)
            if arg == "topups": return self.admin_pending_topups(chat)
            if arg == "tickets": return self.tk_list(chat)
            if arg == "report": return self.report_now(chat)
            if arg == "codes": return self.admin_codes(chat, "/codes")
            if arg == "checkch": return self.check_channels(chat)
            if arg in ("wallet", "addcode", "lookup"):
                self.admin_wait[chat] = arg
                prompt = ("آیدی عددی مشتری را بفرستید؛ نمونه: 123456789" if arg == "lookup" else
                          "آیدی عددی کاربر و مبلغ را بفرستید؛ نمونه: 123456789 +50000 یا 123456789 -20000" if arg == "wallet" else
                          "مشخصات کد را بفرستید: نام‌کد درصد [سقف‌استفاده] [روز‌اعتبار]؛ نمونه: OFF20 20 100 30")
                return self.send(chat, "✍️ " + prompt, [[("↩️ بازگشت به تنظیمات", "bset")]])
        if kind == "bset":
            return self.bot_settings_view(chat)
        if kind == "bs":
            return self.bot_settings_act(chat, arg)
        if kind in ("test", "tp"):
            return self.free_test(chat, arg)
        if kind == "ref":
            return self.send(chat, self.ref_text(chat))
        if kind == "gift":
            gifts = self.load("gifts", {})
            if gifts.get(chat, {}).get("s") == "delivered" or not self.sales()["gift"]["enabled"]:
                return self.send(chat, "اشتراک هدیه‌ای برای شما در دسترس نیست.")
            opts = self.gift_options()
            return self.gift_offer(chat, opts) if opts else self.send(chat, "اشتراک هدیه‌ای برای شما در دسترس نیست.")
        if kind == "gf":
            gifts = self.load("gifts", {})
            if gifts.get(chat, {}).get("s") == "delivered":
                return self.send(chat, "اشتراک هدیه را قبلاً دریافت کرده‌اید.")
            if arg == "later":
                gifts[chat] = dict(gifts.get(chat) or {}, s="later")
                self.store("gifts", gifts)
                return self.send(chat, "باشه؛ هر وقت خواستید از منو «اشتراک هدیه» را بزنید.")
            opt = next((o for o in self.gift_options() if o["id"] == arg), None)
            return self.gift_give(chat, opt) if opt else self.send(chat, "این گزینه دیگر فعال نیست.")
        services = self.mine(chat)          # a customer can only ever reach their own linked services
        if kind == "my":
            if not services:
                return self.send(chat, "هنوز سرویسی به این چت وصل نیست. برای خرید دکمهٔ زیر را بزنید یا لینک ساب سرویس قبلی‌تان را بفرستید.",
                                 [[("🛒 خرید سرویس", "newbuy")]])
            return self.send(chat, "سرویس‌های شما:", [[(c["email"][:50], f"v:{c['seq']}")] for c in services])
        arg, _, index = arg.partition(":")
        c = next((x for x in services if str(x["seq"]) == arg), None)
        if not c:
            return self.send(chat, "سرویس پیدا نشد.")
        if kind == "v":
            d, vol = self.days_left(c), float(c.get("volume") or 0)
            return self.send(chat, f"👤 <code>{esc(c['email'])}</code>\n{'✅ فعال' if c.get('enable') else '⛔ غیرفعال'}\n"
                             f"مصرف: {float(c.get('used') or 0):.2f} از {f'{vol:g} GB' if vol else 'نامحدود'}\n"
                             f"روز باقی‌مانده: {'نامحدود' if d is None else d}",
                             [[("🔄 تمدید", f"buy:{arg}")], [("🔗 لینک ساب", f"sub:{arg}"), ("📄 کانفیگ‌ها", f"cfg:{arg}")]])
        if kind in ("sub", "cfg"):
            return super().button(chat, data)          # seq was verified as this customer's above
        plans = self.renew_plans(c)
        if kind == "buy":
            if not plans:
                return self.send(chat, "فعلاً پلنی تعریف نشده است.")
            return self.send(chat, "پلن تمدید را انتخاب کنید:",
                             [[(self.label(p), f"plan:{arg}:{i}")]
                              for i, p in enumerate(plans)])
        if kind == "plan" and index.isdigit() and int(index) < len(plans):
            plan = plans[int(index)]
            self.waiting[chat] = (c["email"], plan)
            self.payment_msg(chat, plan)

    def renew_plans(self, client=None):
        cfg = self.sales()
        pct = int(cfg["retention"]["discount_pct"] or 0)
        early = cfg.get("early_renewal", {})
        days_left = self.days_left(client) if client else None
        if early.get("enabled") and days_left is not None and days_left <= int(early.get("min_days_left", 2)):
            pct = max(pct, int(early.get("discount_pct", 8)))
        out = []
        for plan in self.plans():
            if pct:
                amount = plan["amount"] * (100 - pct) // 100
                plan = dict(plan, amount=amount, price=self.money(amount) + f" ({pct}٪ تخفیف تمدید)")
            out.append(plan)
        return out

    def ref_text(self, chat):
        r, user = self.sales()["referral"], self.get(self.P + "username")
        n = sum(1 for v in self.load("refs", {}).values() if v == chat)
        reward = lambda gb, days: " + ".join(x for x in (f"{float(gb):g} گیگ" if gb else "", f"{int(days)} روز" if days else "") if x)
        lines = ["👥 <b>دعوت دوستان</b>"]
        if user:
            lines.append(f"لینک اختصاصی شما:\n<code>https://t.me/{esc(user)}?start=ref{chat}</code>")
        when = "بعد از اولین خرید" if r["trigger"] == "purchase" else "بعد از ورود"
        if reward(r["inviter_gb"], r["inviter_days"]):
            lines.append(f"پاداش شما {when} دوست دعوت‌شده: {reward(r['inviter_gb'], r['inviter_days'])}")
        if reward(r["invitee_gb"], r["invitee_days"]):
            lines.append(f"هدیهٔ دوست شما: {reward(r['invitee_gb'], r['invitee_days'])}")
        lines.append(f"دعوت‌های شما: {n}")
        return "\n".join(lines)

    def receipt(self, chat, file_id, file_kind="photo"):
        if chat not in self.waiting:
            return self.menu(chat)
        email, plan = self.waiting[chat]
        with self.lock:
            orders = self.load("orders", [])
            if any(o["chat"] == chat and o["email"] == email and o["status"] == "pending" for o in orders):
                return self.send(chat, "یک درخواست در انتظار بررسی دارید؛ پس از تعیین تکلیف آن می‌توانید سفارش دیگری ثبت کنید.")
            if plan.get("code") and not self.code_take(chat, plan["code"]):
                self.waiting.pop(chat, None)
                return self.send(chat, "کد تخفیف دیگر معتبر نیست؛ دوباره پلن را انتخاب کنید.", [[("🛒 خرید سرویس", "newbuy")]])
            self.waiting.pop(chat, None)
            order = dict(id=secrets.token_hex(6), chat=chat, email=email, status="pending", ts=int(time.time()),
                         file=file_id, file_kind=file_kind, **plan)
            self.store("orders", (orders + [order])[-2000:])
        for admin in self.admins():
            method = "sendDocument" if file_kind == "document" else "sendPhoto"
            media_key = "document" if file_kind == "document" else "photo"
            self.call(self.token(), method, timeout=(8, 20), json=dict(
                chat_id=admin, **{media_key: file_id},
                caption=f"{'درخواست خرید' if email is None else 'درخواست تمدید'}\nکد سفارش: {order['id']}\nمشتری: {chat}\n{email or ''}\n{self.label(plan)}\nمبلغ: {self.money(plan.get('amount', 0))}",
                reply_markup={"inline_keyboard": [[{"text": "✅ تأیید", "callback_data": f"ok:{order['id']}"},
                                                   {"text": "❌ رد", "callback_data": f"no:{order['id']}"}]]}))
        self.send(chat, f"رسید سفارش <code>{order['id']}</code> ثبت شد؛ بعد از بررسی نتیجه را اعلام می‌کنیم.")

    def decide(self, admin, oid, approve, who="telegram"):
        """Approve or reject an order. `admin` is the Telegram chat to answer (None when decided from the panel)."""
        ok, text = self.review(oid, approve, who)
        if admin:
            self.send(admin, text)
        return ok, text

    def review(self, oid, approve, who):
        with self.lock:
            orders = self.load("orders", [])
            o = next((x for x in orders if x["id"] == oid), None)
            if not o or o["status"] != "pending":
                return False, "این درخواست قبلاً بررسی شده است."
            if approve and o["email"] is None:
                # A deterministic remote username makes retries safe if the process stops
                # after the panel created the client but before the local order was committed.
                deterministic_name = "tg" + re.sub(r"\D", "", str(o.get("chat", "")))[:16] + "o" + str(o.get("id", ""))[:16]
                existing = next((c for c in self.clients() if c.get("email") == deterministic_name), None)
                if existing:
                    name, err = deterministic_name, None
                    links = self.load("links", {})
                    links[str(o["chat"])] = sorted(set(links.get(str(o["chat"]), [])) | {name})
                    self.store("links", links)
                else:
                    name, err = self.create(o["chat"], o["gb"], o["days"], o.get("panel") or None,
                                            coef=o.get("coef", 1), name_override=deterministic_name)
                if err:
                    return False, "❌ ساخت سرویس انجام نشد: " + err
                o.update(email=name, status="approved", created=True, done=int(time.time()), by=who)
                self.store("orders", orders)
                reply = "✅ سرویس ساخته و برای مشتری ارسال شد."
            else:
                if approve:
                    # Persist the absolute renewal target before the remote write. If the process
                    # stops after the panel accepts PUT, retrying uses the same body and cannot
                    # add the same days/GB a second time.
                    body = o.get("apply_body")
                    if not isinstance(body, dict):
                        c = next((x for x in self.clients() if x["email"] == o["email"]), None)
                        if not c:
                            return False, "کاربر پیدا نشد."
                        body, left = {"enable": True}, self.days_left(c)
                        if int(o.get("days") or 0) == 0:
                            body.update(days=0, start_after_first_use=False)
                        elif left is not None:
                            body.update(days=left + int(o["days"]), start_after_first_use=int(c.get("expiry") or 0) < 0)
                        old_volume = float(c.get("volume") or 0)
                        add_volume = float(o.get("gb") or 0)
                        if add_volume == 0:
                            body["volume"] = 0
                        elif old_volume > 0:
                            body["volume"] = old_volume + add_volume
                        o["apply_body"] = body
                        self.store("orders", orders)
                    code, j = self.api("PUT", "/api/clients/" + quote(o["email"], safe=""), body)
                    if code >= 300:
                        return False, "❌ تمدید انجام نشد: " + str(j.get("error", code))
                o.update(status="approved" if approve else "rejected", done=int(time.time()), by=who)
                self.store("orders", orders)
                reply = "✅ تمدید شد." if approve else "رد شد."
        if not approve and o.get("code"):
            self.code_release(o["chat"], o["code"])
        if approve:
            self.ref_reward(o["chat"])          # referral reward when the invited customer makes a purchase
            self.cashback(o)                    # wallet cashback on the approved order
        if approve and o.get("created"):
            self.deliver(o["chat"], o["email"])
        else:
            self.send(o["chat"], "✅ سرویس شما تمدید شد." if approve else "❌ رسید تأیید نشد؛ با پشتیبانی تماس بگیرید.")
        return True, reply

    def create(self, chat, gb, days, svc=None, prefix="tg", coef=1, name_override=None):
        """Create a new service through the panel's own API; returns (email, error)."""
        svc = svc or self.load("service", {})
        svc = self.panel_ok(svc)
        if not svc:
            return None, "اینباند سرویس در تنظیمات ربات انتخاب نشده است"
        name = str(name_override or f"{re.sub(r'[^A-Za-z0-9_-]', '', prefix)[:12] or 'tg'}{chat}{secrets.token_hex(2)}")[:64]
        code, j = self.api("POST", "/api/clients", dict(
            name=name, volume=gb, days=days, coef=self.coef_ok(coef), start_after_first_use=False,
            assignments=[dict(panel_id=x["panel_id"], rtype=x["rtype"], ids=x["ids"]) for x in self.panel_rows(self.panel_ok(svc))]))
        if code >= 300:
            return None, str(j.get("error", code))
        links = self.load("links", {})
        links[chat] = sorted(set(links.get(chat, [])) | {name})
        self.store("links", links)
        return name, None

    qr_card = staticmethod(qr_card)

    def deliver(self, chat, name, title="✅ سرویس شما آماده است."):
        code, j = self.api("GET", "/api/clients/" + quote(name, safe="") + "/sub")
        link = j.get("link", "") if code == 200 and isinstance(j, dict) else ""
        keys = [[("📊 سرویس‌های من", "my")]]
        if not link:
            return self.send(chat, title + "\nاز «سرویس‌های من» لینک را بگیرید.", keys)
        self.send_sub_card(chat, link, title, keys)

    def free_test(self, chat, tid=""):
        t = self.sales()["test"]
        plans = [p for p in t["plans"] if p["enabled"]]
        if not t["enabled"] or not plans:
            return self.send(chat, "تست رایگان فعال نیست.")
        if chat in self.load("tests", {}):
            return self.send(chat, "شما قبلاً تست رایگان گرفته‌اید.")
        plan = next((p for p in plans if p["id"] == tid), None)
        if not plan:
            if len(plans) > 1:          # several test plans: the customer picks one
                return self.send(chat, "نوع تست را انتخاب کنید:",
                                 [[(f"{p['title']} · {p['gb']:g} گیگ / {p['days']} روز", f"tp:{p['id']}")] for p in plans])
            plan = plans[0]
        with self.lock:
            used, link = self.load("tests", {}), ""
            if chat in used:
                return self.send(chat, "شما قبلاً تست رایگان گرفته‌اید.")
            if not plan["panel"] and (link := self.bank_pop()):
                name, err = None, None            # a plan without its own panel hands out a link from the manual bank
            else:
                name, err = self.create(chat, plan["gb"], plan["days"], plan["panel"] or None, plan["prefix"], plan.get("coef", 1))
            if err:
                self.log.warning("salebot test failed: %s", err)
                for a in self.admins():
                    self.send(a, f"⚠️ ساخت تست برای {chat} انجام نشد:\n{esc(str(err)[:300])}\n"
                                 "در تنظیمات تست، پنل و حداقل یک اینباند/گروه را انتخاب کنید.")
                return self.send(chat, "ساخت تست انجام نشد؛ با پشتیبانی تماس بگیرید.")
            used[chat] = int(time.time())
            self.store("tests", used)
        if link:
            self.send(chat, f"🧪 کانفیگ تست شما:\n<code>{esc(link)}</code>")
        else:
            self.deliver(chat, name, "🧪 تست شما آماده است.")

    def poll(self):
        super().poll()
        try:
            if not self.get(self.P + "username"):
                self.fetch_username()
            self.gift_tick()
            self.report_tick()
            self.expire_pending()
            self.menu_button_sync()
        except Exception:
            self.log.exception("salebot background step failed")
        if time.time() - self.checked > 3600:
            self.checked = time.time()
            self.alerts()

    def alerts(self):
        """Hourly: expiry/volume reminders (once per state) and win-back messages (once per expired service)."""
        r, links = self.sales()["retention"], self.load("links", {})
        if not links or not (r["remind_enabled"] or r["winback_enabled"]):
            return
        sent, won, now, ts = self.load("alerted", {}), self.load("winback", {}), {}, time.time()
        rows, muted = {c["email"]: c for c in self.clients()}, set(self.load("muted", []))
        for chat, emails in links.items():
            if chat in muted:                      # the customer turned reminders off in the bot settings
                continue
            for c in (rows[e] for e in emails if e in rows):
                d, vol = self.days_left(c), float(c.get("volume") or 0)
                if r["remind_enabled"]:
                    used = float(c.get("used") or 0)
                    remaining = max(0.0, vol - used) if vol else None
                    low = [n for n, hit in (("days", d is not None and d <= r["remind_days"]),
                                            ("gb", vol and used >= r["remind_pct"] / 100 * vol),
                                            ("remaining_gb", remaining is not None and r.get("remind_remaining_gb", 0) > 0 and remaining <= r["remind_remaining_gb"])) if hit]
                    for n in low:
                        key = f"{chat}|{c['email']}|{n}"
                        now[key] = 1
                        if key not in sent:
                            self.send(chat, f"⚠️ سرویس <code>{esc(c['email'])}</code> " +
                                      (f"کمتر از {r['remind_days']} روز اعتبار دارد." if n == "days" else
                                       f"بیش از {r['remind_pct']}٪ حجم را مصرف کرده." if n == "gb" else
                                       f"کمتر از {r.get('remind_remaining_gb', 0):g} گیگ حجم باقی مانده."),
                                      [[("🔄 تمدید", f"buy:{c['seq']}")]] if c.get("seq") else None)
                exp = int(c.get("expiry") or 0)
                gone = ts - exp / 1000 if exp > 0 else 0
                key = f"{chat}|{c['email']}"
                if r["winback_enabled"] and c.get("seq") and r["winback_days"] * 86400 <= gone < (r["winback_days"] + 45) * 86400 and key not in won:
                    won[key] = int(ts)
                    note = f"\n🏷 تخفیف تمدید: {r['discount_pct']}٪" if r["discount_pct"] else ""
                    self.send(chat, esc(r["winback_text"] or "دلمان برایتان تنگ شده! سرویس شما تمام شده؛ همین حالا تمدید کنید.") + note,
                              [[("🔄 تمدید", f"buy:{c['seq']}")]])
        self.store("alerted", now)
        self.store("winback", won)
