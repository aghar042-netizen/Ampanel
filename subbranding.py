"""Subscription-page branding: brand name, support / Telegram URLs, footer text, show-QR.

Stored in app_settings (editable in Settings > Subscription); the SUB_BRAND / SUB_SUPPORT_URL /
SUB_TELEGRAM_URL environment values are only the fallback when a setting is empty.
"""
import re

# form key -> (app_settings key, max length)
TEXT_KEYS = {
    "brand": ("sub_brand", 80),
    "support_url": ("sub_support_url", 300),
    "telegram_url": ("sub_telegram_url", 300),
    "footer": ("sub_footer", 300),
}
QR_KEY = "sub_show_qr"
PALETTE_KEY = "sub_palette"
PALETTES = ("default", "ocean", "sunset", "emerald")
_URL_OK = re.compile(r"^(https?://[^\s/]+[^\s]*|tg://[^\s]+)$", re.I)
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def _norm_url(v):
    v = str(v or "").strip()
    if v and re.match(r"^(t\.me|telegram\.me)/", v, re.I):
        v = "https://" + v
    return v


def parse(d):
    """Validate a settings payload. Keys missing from `d` are left untouched. Returns (values_to_store, error)."""
    out = {}
    for key, (store, limit) in TEXT_KEYS.items():
        if key not in d:
            continue
        v = str(d.get(key) or "").strip()
        if key.endswith("_url"):
            v = _norm_url(v)
            if v and not _URL_OK.match(v):
                return None, "آدرس باید با http:// یا https:// یا tg:// شروع شود"
        if _CTRL.search(v.replace("\n", " ")):
            return None, "کاراکتر نامعتبر در متن"
        if len(v) > limit:
            return None, f"حداکثر {limit} کاراکتر مجاز است"
        out[store] = v
    if "show_qr" in d:
        out[QR_KEY] = "1" if d.get("show_qr") in (True, 1, "1", "true", "on") else "0"
    if "palette" in d:
        pal = str(d.get("palette") or "default").strip().lower()
        if pal not in PALETTES:
            return None, "تم رنگی نامعتبر است"
        out[PALETTE_KEY] = pal
    return out, None


def stored(get):
    """Raw stored values (empty string = not set) for the settings form."""
    res = {key: str(get(store, "") or "").strip() for key, (store, _) in TEXT_KEYS.items()}
    raw = str(get(QR_KEY, "") or "")
    res["show_qr"] = True if raw == "" else raw == "1"
    pal = str(get(PALETTE_KEY, "") or "").strip().lower()
    res["palette"] = pal if pal in PALETTES else "default"
    return res


def resolve(get, env):
    """Effective values for the subscription page: stored setting, else env fallback (dict brand/support/telegram)."""
    s = stored(get)
    return dict(brand=s["brand"] or env.get("brand", ""),
                support=s["support_url"] or env.get("support", ""),
                telegram=s["telegram_url"] or env.get("telegram", ""),
                footer=s["footer"], show_qr=s["show_qr"], palette=s["palette"])
