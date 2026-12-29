# StableVPN داخل AMPanel — مرحله اول

## معماری
- Backend اپلیکیشن داخل Flask موجود AMPanel ثبت شده است؛ سرویس مدیریتی دوم ساخته نشده است.
- API کاربر: `/api/stablevpn/v1/` با Bearer Token مستقل از نشست Owner/Admin.
- API مدیریت: `/api/stablevpn/admin/` و فقط با مجوز Owner سمت سرور.
- صفحه مدیریت: `/stablevpn` و لینک آن در نوار کناری AMPanel برای Owner نمایش داده می‌شود.
- پرداخت فقط کارت‌به‌کارت و تأیید دستی است؛ درگاه آنلاین فعال نیست.

## نصب و به‌روزرسانی
1. پیش از جایگزینی فایل‌ها، از کل پوشه نصب و دیتابیس AMPanel نسخه پشتیبان تهیه کنید.
2. فایل‌های ZIP را در مسیر نصب فعلی AMPanel جایگزین کنید؛ دیتابیس را حذف یا با دیتابیس پروژه دیگری جایگزین نکنید.
3. AMPanel را اجرا/راه‌اندازی مجدد کنید. Migrationهای ۱۹ و ۲۰ به‌صورت خودکار اجرا می‌شوند. Migration ۲۰ فقط جدول محدودیت درخواست و ایندکس‌های `svpn_*` را اضافه می‌کند.
4. با Owner وارد شوید و از منوی StableVPN اطلاعات کارت و پلن‌ها را تنظیم کنید.
5. پوشه `svpn_receipts` کنار دیتابیس را نیز در برنامه بکاپ قرار دهید؛ فایل‌ها با مجوز محدود ذخیره می‌شوند.

## API کاربر
تمام مسیرهای مشتری به‌جز `POST /guest`، `POST /register` و `POST /login` نیازمند `Authorization: Bearer TOKEN` هستند. مسیرهای `OPTIONS` فقط برای preflight مرورگرند.
- `POST /guest` → ساخت نشست مهمان
- `POST /register` و `POST /login` → دریافت Access/Refresh Token
- `POST /auth/refresh` و `POST /logout` (خروج فقط با نشست معتبر)
- `GET /plans`، `GET /cards`، `GET /payment-methods` و `GET /servers` (همگی با Bearer Token)
- `POST /orders` (multipart: `plan_id`, `receipt`; هدر `Idempotency-Key`)
- `GET /orders` و `GET /orders/{id}/receipt`
- `GET /me/subscription`

## API مدیریت (Owner-only)
- `GET /data`, `GET /stats`, `GET /subscriptions`
- `GET /inbounds?panel_id=ID` — منابع فعال از Provider همان پنل
- `POST /plans`, `POST /settings`
- `POST /orders/{id}/approve`, `POST /orders/{id}/reject`
- `GET /orders/{id}/receipt`
- `POST /users/{id}/status` — مسدود/فعال‌سازی؛ مسدودسازی نشست‌های موجود را باطل می‌کند.

## تغییرات امنیتی و فنی این مرحله
- Rate limit در SQLite به‌صورت مشترک بین Workerها و پس از Restart باقی می‌ماند.
- اعتبارسنجی نشست کاربر با وضعیت فعال حساب انجام می‌شود.
- CORS عمومی `*` حذف و به Originهای شناخته‌شده WebView محدود شده است.
- انتخاب پلن فقط از منابع فعال Provider پنل انتخابی پذیرفته می‌شود؛ شناسه نامعتبر/غیرفعال رد می‌شود. ساخت کاربر از مسیر assignment چندپنلی AMPanel عبور می‌کند تا Inbound در 3x-ui و Group در PasarGuard با Provider صحیح ساخته شوند. تمدید هر دو نوع پنل از Provider همان پنل انجام می‌شود و حجم، انقضا و فعال بودن سرویس پس از تغییر دوباره از پنل خوانده و بررسی می‌شود.
- اطلاعات رسید با نام تصادفی و مجوز فایل خصوصی ذخیره می‌شود؛ مسیر فایل در زمان ارائه نیز بررسی می‌شود.
- نمایش داشبورد بر اساس آمار دیتابیس واقعی است.

## تست و محدودیت‌های تأیید
- Workflow خودکار GitHub Actions در `.github/workflows/stablevpn-tests.yml` اضافه شده است؛ این Workflow وابستگی‌های Runtime و `pytest` را نصب، فایل‌های StableVPN را Compile، تست مستقل `python -m unittest -v test_stablevpn` و مجموعه رگرسیون هدفمند شامل Migrationها، Providerهای 3x-ui/PasarGuard، ساخت/تمدید چندپنلی و StableVPN را اجرا می‌کند؛ تست پنل‌دسترسی PasarGuard نیز در یک مرحله مستقل اجرا می‌شود. برای جلوگیری از باقی ماندن اجرای‌های قدیمی، اجرای CI تکراری روی همان branch لغو می‌شود.
- تست‌های یکپارچه اضافه‌شده، ثبت‌نام مستقل، جلوگیری از نام کاربری تکراری، ورود/خروج، الزام Bearer Token برای اطلاعات کارت، چرخش Refresh Token، لغو نشست حساب مسدودشده، Idempotency ترتیبی و هم‌زمان سفارش، وضعیت سفارش ناموفق و مسیر ساخت/تمدید شبیه‌سازی‌شده PasarGuard را پوشش می‌دهند.
- برای تست واقعی Providerها روی سرور AMPanel، ابزار `tools/stablevpn_live_panel_smoke.py` فقط با `STABLEVPN_LIVE_TEST=1` اجرا می‌شود و فقط پنلی را می‌پذیرد که نامش شامل `staging` یا `test` باشد. این ابزار یک کاربر موقت یکتا می‌سازد، حجم/انقضا را تغییر می‌دهد، هر مرحله را از پنل می‌خواند و در پایان کاربر آزمایشی را حذف می‌کند. نمونه اجرا:
  `STABLEVPN_LIVE_TEST=1 STABLEVPN_TEST_PANEL_ID=12 STABLEVPN_TEST_RESOURCE_ID=4 python tools/stablevpn_live_panel_smoke.py`
- تست انتها‌به‌انتها خرید واقعی StableVPN، تأیید سفارش، باز شدن لینک اشتراک، تمدید و پاک‌سازی داده‌های آزمایشی:
  `STABLEVPN_LIVE_TEST=1 STABLEVPN_TEST_PANEL_ID=12 STABLEVPN_TEST_RESOURCE_ID=4 python tools/stablevpn_live_order_smoke.py`
- تست مستقل StableVPN و ۱۲ تست `test_admin_panel_access.py` در GitHub Actions موفق شده‌اند. مجموعه هدفمند Provider/Multi-panel در حال اجراست.
- اجرای کل پوشه `tests` یک تست قدیمی `test_adminbot.py` را به دلیل نبود `ADMINBOT` در `app.py` متوقف می‌کند؛ همین نبود اتصال `ADMINBOT/SALEBOT` در `main` نیز وجود دارد و به تغییرات StableVPN مربوط نیست. برای جلوگیری از پنهان‌کردن این بدهی فنی، CI این تغییر فقط تست‌های مرتبط با StableVPN، Migration و Multi-provider را به‌عنوان معیار پذیرش اجرا می‌کند.
- ابزار تست واقعی Provider در مخزن آماده شده اما تا زمانی که روی سرور دارای پنل آزمایشی اجرا نشود، تست واقعی 3x-ui/PasarGuard و provisioning/renewal تأییدشده محسوب نمی‌شود. تست بازیابی پس از قطع ارتباط نیز هنوز نیازمند اجرای عملی در staging است.
- مرحله Android و اتصال واقعی اپ به این API هنوز شروع نشده است؛ تا عبور پنل از تست‌های خودکار و تست عملی Provider، این نسخه Production-ready محسوب نمی‌شود.
