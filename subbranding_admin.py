"""Per-admin override of the subscription page brand, support link and Telegram link.

Each field is resolved on its own: the client's admin, else the owner's setting, else the env value.
An inactive or deleted admin has no effect.
"""
import subbranding

# form key (same as subbranding.TEXT_KEYS) -> key of subbranding.resolve()
FIELDS = {"brand": "brand", "support_url": "support", "telegram_url": "telegram"}


def _db():
    from core import db
    return db()


def _table(c):
    c.execute("""CREATE TABLE IF NOT EXISTS admin_branding(admin_id INTEGER PRIMARY KEY,
                 brand TEXT NOT NULL DEFAULT '', support_url TEXT NOT NULL DEFAULT '',
                 telegram_url TEXT NOT NULL DEFAULT '')""")


def stored(admin_id):
    with _db() as c:
        _table(c)
        r = c.execute("SELECT * FROM admin_branding WHERE admin_id=?", (admin_id,)).fetchone()
    return {k: (r[k] if r else "") for k in FIELDS}


def resolve(get, env, rows):
    """Effective branding for one subscription. `rows` are the client rows behind the link."""
    out = subbranding.resolve(get, env)
    ids = {int(x.get("admin_id") or 0) for x in rows}
    if len(ids) != 1 or 0 in ids:      # owner's client, or an ambiguous link
        return out
    admin_id = ids.pop()
    with _db() as c:
        if not c.execute("SELECT 1 FROM admins WHERE id=? AND active=1", (admin_id,)).fetchone():
            return out
    for key, value in stored(admin_id).items():
        if value:
            out[FIELDS[key]] = value
    return out


def save(admin_id, data):
    """Validate and store the three fields (missing = unchanged, empty = inherit). Returns an error or None."""
    values, err = subbranding.parse({k: data[k] for k in FIELDS if k in data})
    if err:
        return err
    new = stored(admin_id)
    for key in FIELDS:
        store = subbranding.TEXT_KEYS[key][0]
        if store in values:
            new[key] = values[store]
    with _db() as c:
        c.execute("INSERT OR REPLACE INTO admin_branding(admin_id,brand,support_url,telegram_url) VALUES(?,?,?,?)",
                  (admin_id, new["brand"], new["support_url"], new["telegram_url"]))
    return None


def create_blueprint(auth, get, env, audit):
    """`get` reads an app setting, `env` returns the env fallbacks. The admin id comes only from the session."""
    from flask import Blueprint, jsonify, request, session
    bp = Blueprint("admin_branding", __name__)

    def state(admin_id):
        base = subbranding.resolve(get, env())
        return dict(values=stored(admin_id), inherited={k: base[v] for k, v in FIELDS.items()})

    @bp.route("/api/my-branding", methods=["GET", "POST"])
    @auth()
    def my_branding():
        user = session["u"]
        if user["role"] != "admin":
            return jsonify(error="این بخش مخصوص ادمین‌هاست؛ مالک از تنظیمات اشتراک استفاده می‌کند"), 403
        if request.method == "POST":
            err = save(user["id"], request.get_json(silent=True) or {})
            if err:
                return jsonify(error=err), 400
            audit("my_branding")
        return jsonify(state(user["id"]))

    return bp
