"""قالب‌بندی زیبا و یکدست برای همهٔ پیام‌های تلگرام AMPanel (parse_mode=HTML).

همهٔ توابع این ماژول فقط رشته می‌سازند (بدون شبکه و بدون دیتابیس) و هر مقدار پویا را escape می‌کنند.
"""
import html
import re

LINE = "━━━━━━━━━━━━━━━━"
_TAG_RE = re.compile(r"<[^>]+>")


def esc(v):
    return html.escape(str(v if v is not None else "—"), quote=False)


def strip_html(text):
    """نسخهٔ متن ساده (برای حالتی که تلگرام HTML را نپذیرد)."""
    return html.unescape(_TAG_RE.sub("", str(text)))


def fmt_bytes(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "—"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return (f"{n:.0f} {unit}" if unit == "B" else f"{n:.2f} {unit}")
        n /= 1024.0


def fmt_duration(seconds):
    s = int(max(0, seconds or 0))
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    parts = []
    if d:
        parts.append(f"{d}d")
    if h or d:
        parts.append(f"{h}h")
    parts.append(f"{m}m")
    return " ".join(parts)


def bar(percent, width=10):
    """نوار پیشرفت ▰▰▰▱▱ برای درصد 0..100."""
    try:
        p = max(0.0, min(100.0, float(percent)))
    except (TypeError, ValueError):
        return "▱" * width
    filled = int(round(p / 100 * width))
    return "▰" * filled + "▱" * (width - filled)


def level_icon(percent, warn=70, crit=90):
    try:
        p = float(percent)
    except (TypeError, ValueError):
        return "⚪"
    return "🔴" if p >= crit else "🟡" if p >= warn else "🟢"


def _row(icon, label, value):
    return f"{icon} {esc(label)}: {value}"


def card(icon, title, rows=(), footer="", tags=()):
    """کارت استاندارد: عنوان، خط جداکننده، ردیف‌ها (HTML آماده)، پانویس و هشتگ."""
    out = [f"{icon} <b>{esc(title)}</b>", LINE]
    out.extend(r for r in rows if r)
    if footer:
        out += [LINE, footer]
    if tags:
        out.append(" ".join("#" + t for t in tags))
    return "\n".join(out)


def backup_caption(*, when, name, size_bytes, encrypted, manual, host="", counts=None, next_run=""):
    rows = [
        _row("🕒", "زمان", f"<code>{esc(when)}</code>"),
        _row("🖥", "سرور", f"<code>{esc(host)}</code>") if host else "",
        _row("📦", "فایل", f"<code>{esc(name)}</code>"),
        _row("📏", "حجم", f"<b>{esc(fmt_bytes(size_bytes))}</b>"),
        _row("🔐", "رمزنگاری", "فعال ✅" if encrypted else "غیرفعال ⚠️"),
        _row("⚙️", "نوع", "دستی" if manual else "خودکار (زمان‌بندی‌شده)"),
    ]
    c = counts or {}
    if c:
        rows.append(LINE)
        rows.append(f"👥 ادمین‌ها: <b>{esc(c.get('admins', '—'))}</b>  ·  👤 کلاینت‌ها: <b>{esc(c.get('clients', '—'))}</b>  ·  🌐 پنل‌ها: <b>{esc(c.get('panels', '—'))}</b>")
    footer = _row("⏭", "بکاپ بعدی", f"<code>{esc(next_run)}</code>") if next_run else ""
    return card("💾", "بکاپ AMPanel", rows, footer, ("backup", "ampanel"))[:1000]


def report_text(*, when, host="", cpu=None, mem=None, disk=None, uptime=None, load=None,
                panels_ok=None, panels_total=None, clients=None, online=None,
                traffic_today=None, traffic_total=None):
    def gauge(icon, label, pct):
        if pct is None:
            return _row(icon, label, "<code>N/A</code>")
        return f"{icon} {esc(label)}: <code>{bar(pct)}</code> <b>{pct:.1f}%</b> {level_icon(pct)}"

    rows = [gauge("🧠", "CPU", cpu), gauge("💾", "RAM", mem), gauge("💽", "Disk", disk)]
    if uptime is not None:
        rows.append(_row("⏱", "Uptime", f"<code>{esc(fmt_duration(uptime))}</code>"))
    if load:
        rows.append(_row("⚖️", "Load", f"<code>{esc(load)}</code>"))
    rows.append(LINE)
    if panels_total is not None:
        ok = panels_ok if panels_ok is not None else 0
        icon = "🟢" if ok == panels_total else "🟡" if ok else "🔴"
        rows.append(_row("🌐", "پنل‌ها", f"<b>{ok}/{panels_total}</b> متصل {icon}"))
    if clients is not None:
        extra = f" (آنلاین: <b>{esc(online)}</b>)" if online is not None else ""
        rows.append(_row("👥", "کلاینت‌ها", f"<b>{esc(clients)}</b>{extra}"))
    if traffic_today is not None:
        rows.append(_row("📈", "ترافیک امروز", f"<b>{esc(fmt_bytes(traffic_today))}</b>"))
    if traffic_total is not None:
        rows.append(_row("📊", "مجموع ترافیک پنل", f"<b>{esc(fmt_bytes(traffic_total))}</b>"))
    footer = _row("🕒", "زمان", f"<code>{esc(when)}</code>")
    if host:
        footer += "\n" + _row("🖥", "سرور", f"<code>{esc(host)}</code>")
    return card("📊", "گزارش دوره‌ای AMPanel", rows, footer, ("report", "ampanel"))


EVENT_META = {
    "cpu_high": ("🔥", "هشدار: مصرف CPU بالاست", "warning"),
    "memory_high": ("🧠", "هشدار: مصرف RAM بالاست", "warning"),
    "xray_crash": ("🚨", "هشدار: هستهٔ Xray از کار افتاد", "critical"),
    "nodes_down": ("🔴", "نود در دسترس نیست", "critical"),
    "nodes_up": ("🟢", "نود دوباره متصل شد", "ok"),
    "outbound_down": ("🔴", "اوت‌باند قطع شد", "critical"),
    "outbound_up": ("🟢", "اوت‌باند دوباره وصل شد", "ok"),
}


def event_text(event, message, when=""):
    icon, title, level = EVENT_META.get(event, ("⚠️", "رویداد AMPanel", "warning"))
    rows = [f"📝 {esc(message)}"]
    if when:
        rows.append(_row("🕒", "زمان", f"<code>{esc(when)}</code>"))
    return card(icon, title, rows, "", (level, "ampanel"))


def test_text(when=""):
    rows = ["اتصال ربات به این گفت‌وگو برقرار است.", "رسیدها، بکاپ‌ها و گزارش‌ها اینجا ارسال می‌شوند. ✅"]
    if when:
        rows.append(_row("🕒", "زمان", f"<code>{esc(when)}</code>"))
    return card("✅", "تست اتصال AMPanel", rows, "", ("test", "ampanel"))


def bulk_caption(*, order_id, admin, admin_id, volume_gb, unit_price, total, note="", panel_url=""):
    rows = [
        _row("👤", "ادمین", f"<b>{esc(admin)}</b> <code>(ID {esc(admin_id)})</code>"),
        _row("📦", "حجم", f"<b>{volume_gb:g} GB</b>"),
        _row("💵", "قیمت هر گیگ", f"{unit_price:,} تومان"),
        _row("💰", "مبلغ کل", f"<b>{total:,} تومان</b>"),
        _row("📝", "یادداشت", esc(note or "—")),
        _row("⏳", "وضعیت", "در انتظار بررسی"),
    ]
    footer = f"🔗 برای تأیید یا رد، وارد پنل شوید:\n{esc(panel_url)}" if panel_url else ""
    return card("🧾", f"درخواست خرید ترافیک عمده #{order_id}", rows, footer, ("bulk", "order"))[:1000]


def review_text(*, order_id, approved, reason="", by=""):
    rows = []
    if reason:
        rows.append(_row("💬", "دلیل", esc(reason)))
    if by:
        rows.append(_row("👮", "توسط", esc(by)))
    title = f"درخواست خرید عمده #{order_id} " + ("تأیید شد" if approved else "رد شد")
    return card("✅" if approved else "❌", title, rows, "", ("bulk", "approved" if approved else "rejected"))


# ---------------------------------------------------------------------------
# Sales ledger messages (per-sale, per-payment, daily/weekly report, overdue reminder)
# ---------------------------------------------------------------------------
_PAY_LABEL = {"paid": "✅ پرداخت‌شده", "unpaid": "🕓 نسیه (پرداخت‌نشده)", "partial": "🟡 پرداخت بخشی"}
_METHOD_LABEL = {"card": "کارت‌به‌کارت", "cash": "نقد", "crypto": "ارز دیجیتال", "other": "سایر", "legacy": "—"}


def _t(n):
    return f"{int(n):,} تومان"


def _who(name):
    return esc(name) if name else "—"


def sale_text(*, order_id, customer, volume_gb, months, coef, price, profit, pay_state, remaining,
              due="", today_count=None, today_revenue=None):
    rows = [
        _row("👤", "مشتری", f"<b>{_who(customer)}</b>"),
        _row("📦", "پلن", f"{volume_gb:g} GB · {months:g} ماه · ×{coef:g}"),
        _row("💰", "مبلغ", f"<b>{_t(price)}</b>"),
        _row("📈", "سود", f"<b>{_t(profit)}</b>"),
        _row("💳", "پرداخت", _PAY_LABEL.get(pay_state, "—")),
    ]
    if remaining > 0:
        rows.append(_row("⏳", "باقی‌مانده", f"<b>{_t(remaining)}</b>"))
        if due:
            rows.append(_row("📅", "سررسید", f"<code>{esc(due)}</code>"))
    footer = f"📊 جمع امروز: {today_count} فروش · {_t(today_revenue)}" if today_count is not None else ""
    return card("🛒", f"فروش جدید #{order_id}", rows, footer, ("sale", "ampanel"))


def payment_text(*, order_id, customer, amount, method, remaining, total_owed=None, orders=None):
    rows = [
        _row("👤", "مشتری", f"<b>{_who(customer)}</b>"),
        _row("💵", "مبلغ دریافتی", f"<b>{_t(amount)}</b>"),
        _row("💳", "روش", esc(_METHOD_LABEL.get(method, "سایر"))),
    ]
    if orders and orders > 1:
        rows.append(_row("🧾", "تسویه روی", f"{orders} فروش (قدیمی‌ترین اول)"))
    rows.append(_row("⏳", "باقی‌ماندهٔ بدهی", "<b>تسویه کامل ✅</b>" if remaining <= 0 else f"<b>{_t(remaining)}</b>"))
    footer = f"📒 کل طلب از همهٔ مشتری‌ها: {_t(total_owed)}" if total_owed else ""
    title = f"دریافت پرداخت · فروش #{order_id}" if order_id else "دریافت پرداخت مشتری"
    return card("💵", title, rows, footer, ("payment", "ampanel"))


def sales_report_text(*, weekly, start, end, count, revenue, cost, profit, volume_gb, collected, top_customer,
                      receivable_total, receivable_customers, overdue_total, overdue_count, debtors, when=""):
    margin = f"{profit / revenue * 100:.0f}%" if revenue > 0 else "—"
    period = f"{start} ← {end}" if weekly else end
    rows = [
        _row("🛒", "تعداد فروش", f"<b>{count}</b>"),
        _row("💰", "فروش", f"<b>{_t(revenue)}</b>"),
        _row("🏷️", "هزینه", _t(cost)),
        _row("📈", "سود", f"<b>{_t(profit)}</b> ({margin})"),
        _row("📦", "حجم فروخته‌شده", f"{volume_gb:g} GB"),
        _row("💵", "وصولی (پول دریافتی)", f"<b>{_t(collected)}</b>"),
    ]
    if top_customer:
        rows.append(_row("🏆", "بهترین مشتری", f"{esc(top_customer[0])} · {_t(top_customer[1])}"))
    footer_rows = []
    if receivable_total > 0:
        footer_rows.append(_row("📒", "طلب باز", f"<b>{_t(receivable_total)}</b> از {receivable_customers} مشتری"))
        if overdue_count:
            footer_rows.append(_row("🔴", "سررسیدگذشته", f"<b>{_t(overdue_total)}</b> ({overdue_count} فروش)"))
        for name, amount, late in debtors:
            footer_rows.append(f"   {'🔴' if late else '▫️'} {_who(name)}: {_t(amount)}")
    else:
        footer_rows.append("📒 طلب بازی وجود ندارد ✅")
    if when:
        footer_rows.append(_row("🕒", "زمان", f"<code>{esc(when)}</code>"))
    title = ("گزارش هفتگی فروش" if weekly else "گزارش روزانه فروش") + f" · {period}"
    return card("📊", title, rows, "\n".join(footer_rows), ("sales", "weekly" if weekly else "daily"))


def overdue_text(*, count, total, items, when=""):
    rows = [_row("🔴", "فروش سررسیدگذشته", f"<b>{count}</b> · {_t(total)}")]
    rows += [f"   ▫️ {_who(n)}: {_t(a)} ({d} روز تأخیر)" for n, a, d in items]
    if count > len(items):
        rows.append(f"   … و {count - len(items)} مورد دیگر")
    footer = _row("🕒", "زمان", f"<code>{esc(when)}</code>") if when else ""
    return card("⏰", "یادآوری بدهی‌های سررسیدگذشته", rows, footer, ("overdue", "ampanel"))
