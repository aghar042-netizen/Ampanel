## نصب خودکار روی سرور جدید

برای نصب تازه روی Ubuntu/Debian، فایل ZIP را آپلود و استخراج کنید و از پوشه پروژه `sudo bash install.sh` را اجرا کنید. این اسکریپت وابستگی‌ها، systemd، Nginx و SSL رایگان Let's Encrypt را تنظیم می‌کند. دامنه باید از قبل به IP سرور اشاره کند و پورت‌های 80 و 443 باز باشند. راهنمای کامل در `INSTALL.md` است. نصب‌کننده در صورت وجود `/opt/ampanel` متوقف می‌شود تا دیتابیس یا تنظیمات قبلی بازنویسی نشوند.

# اجرا روی سرور (Ubuntu)

```bash
cd /opt/ampanel && python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt   # شامل bcrypt برای رمز ادمین‌های واردشده از HMPanel
cp .env.example .env && nano .env      # OWNER_PASS, SECRET_KEY, PUBLIC_URL, BOT_API_KEY, COOKIE_SECURE=1, TRUST_PROXY=1
```
`/etc/systemd/system/ampanel.service`:
```ini
[Unit]
Description=AMPanel
After=network.target
[Service]
WorkingDirectory=/opt/ampanel
EnvironmentFile=/opt/ampanel/.env
ExecStart=/opt/ampanel/.venv/bin/gunicorn -w 1 --threads 8 -b 127.0.0.1:8080 app:app
Restart=always
[Install]
WantedBy=multi-user.target
```
`systemctl daemon-reload && systemctl enable --now ampanel`، سپس Nginx/Caddy با HTTPS روی `127.0.0.1:8080`.
(`-w 1` عمداً؛ قفل‌ها و کش‌ها داخل پروسس‌اند.) از `panel.db` و `SECRET_KEY` بکاپ بگیرید؛ بدون همان SECRET_KEY رمز پنل‌های ذخیره‌شده خوانده نمی‌شود.

## Nginx (ضروری برای آپلود رسید)
اگر `client_max_body_size` تنظیم نشود، Nginx آپلود بالای ۱ مگابایت را با خطای 413 رد می‌کند و رسید هرگز به پنل نمی‌رسد.
```nginx
server {
    server_name panel.example.com;
    client_max_body_size 12m;            # رسید پرداخت تا ۸ مگابایت
    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;     # برای بررسی Origin لازم است
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

## دسترسی سرور به تلگرام
سرور باید بتواند به `api.telegram.org` وصل شود. اگر سرور در ایران است یا تلگرام فیلتر است، یکی از این دو را در `.env` بگذارید:
```
TELEGRAM_PROXY=socks5h://127.0.0.1:1080      # یا http://host:port
TELEGRAM_API_BASE=https://your-relay.example.com   # رله/ریورس‌پروکسی Bot API
```
بعد از ذخیره توکن و Chat ID، در صفحه «بکاپ تلگرام» دکمه **تست اتصال (پیام ساده)** را بزنید؛ اگر پیام رسید، ارسال رسیدها هم کار می‌کند.



## Panel sync (v16)
Client data of every 3x-ui panel is cached per panel and refreshed in the background (default every 20 s, only while someone uses the dashboard).
- `AMPANEL_SYNC_TTL` - seconds before a snapshot is considered old (default 20).
- `AMPANEL_SYNC_BG=0` - disable the background loop (snapshots are then refreshed only by requests/Retry).
- Keep `-w 1 --threads 8`: caches live in process memory; extra workers work but each polls the panels on its own.
- Troubleshooting: owner endpoint `GET /api/panels/sync-status`; log lines start with `xui panel=<id> endpoint=...` (no secrets are logged).

## AMPanel portable backup and migration (v4)

- Create an encrypted backup from the owner panel and keep the password separately.
- The v4 archive includes every application SQLite table (settings, audit, API tokens, orders, payment ledger, admin/client records and migrations) plus uploaded bulk-order receipt files.
- Panel passwords/API tokens and Telegram backup credentials remain encrypted at rest in SQLite. **Keep the same `SECRET_KEY` from the source `.env` on the replacement host**; without it, encrypted credentials cannot be decrypted. Keep other required environment values (`OWNER_USER`, `OWNER_PASS`, `PUBLIC_URL`, `DB_PATH`, and integration settings) as appropriate.
- Install the same AMPanel code version and Python dependencies on the replacement host, restore the encrypted archive, then restart the service. Re-check panel connectivity and Telegram/API delivery before switching traffic.
- Restore first creates a SQLite safety copy. Test restores on a separate host/database before replacing production.
- Older v3 archives remain importable but contain only the limited tables they originally exported; they are not complete migration archives.

## Admin traffic credit accounting

`admins.volume` is now treated as remaining prepaid traffic credit, not the sum of client allocation caps. Creating a client with a 10 GB cap does not debit 10 GB. A background poll reads cumulative 3x-ui upload/download counters every `AMPANEL_USAGE_POLL_SECONDS` (default 60, minimum 30), bills only the counter delta, and stores an immutable ledger row. The first successful observation establishes a baseline; it does not retroactively bill historical traffic. Failed/stale panel snapshots are ignored. Counter decreases are treated as counter resets. If credit is exhausted, the account is clamped at zero and the unpaid portion is recorded separately rather than making credit negative.

Owner-only client ownership APIs:
- `GET /api/client-admins?admin_id=<id>`
- `POST /api/client-admins/assign` with `{ "email": "...", "admin_id": 123 }` (`admin_id: 0` unassigns)
- `GET /api/client-admins/history?email=...`

Traffic ledger:
- `GET /api/admin-usage` (admin's own ledger)
- `GET /api/admin-usage?admin_id=<id>` (owner view)
