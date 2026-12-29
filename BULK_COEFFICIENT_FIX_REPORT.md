# اصلاح واقعی ضریب گروهی — 2026-11-25

## رفتار اصلاح‌شده
- فرمول: حجم مبنا تقسیم بر ضریب؛ نمونه 20GB با ضریب 2 به 10GB تبدیل می‌شود.
- عملیات گروهی اکنون همه کلاینت‌های انتخاب‌شده را می‌فرستد؛ کلاینت‌های خارجی از فیلتر حذف نمی‌شوند.
- برای کلاینت محلی، مقدار `clients.volume` مبنای اصلی باقی می‌ماند و تغییر ضریب آن را بازنویسی نمی‌کند.
- برای کلاینت خارجی، حجم مبنا و ضریب در جدول `external_client_coefficients` ذخیره می‌شود تا تغییر بعدی ضریب دوباره بر حجم کاهش‌یافته تقسیم نکند.
- برای هر کاربر، پنل مالک همان کاربر از روی `panel_id` resolve می‌شود؛ سپس `totalGB` از طریق API واقعی 3x-ui به‌روزرسانی می‌شود.
- پس از اعمال، کش پنل پاک و اطلاعات کاربر دوباره از پنل خوانده می‌شود. تنها در صورت تطابق حجم ثبت‌شده با حجم درخواستی، عملیات موفق گزارش می‌شود.
- مجوز ادمین برای کلاینت‌های محلیِ متعلق به خودش حفظ شده است؛ اعمال روی کلاینت خارجی فقط برای مالک مجاز است.
- ضریب ذخیره‌شده برای کلاینت خارجی در فهرست کلاینت‌ها نیز نمایش داده می‌شود.

## اعتبارسنجی انجام‌شده
- `python -m py_compile app.py`: موفق
- `node --check` برای JavaScript داخل `index.html`: موفق
- تست یکپارچه Flask اجرا نشد؛ محیط فعلی وابستگی Flask را ندارد.
- تست زنده روی پنل 3x-ui انجام نشده؛ اطلاعات اتصال پنل در این محیط موجود نیست.

## نکته عملیاتی
این نسخه پس از استقرار، جدول جدید `external_client_coefficients` را خودکار در شروع برنامه ایجاد می‌کند. قبل از جایگزینی نسخه در سرور، از دیتابیس و فایل‌های فعلی پشتیبان بگیرید.


## 2026-11-25 — Coefficient on bulk-created clients

- Fixed the `/api/clients` creation path used by the Add Bulk UI: it now sends `base volume ÷ coefficient` as `totalGB` to the selected 3x-ui panel while retaining the original base volume and coefficient in AMPanel's database.
- Added a read-back verification after creating the group. If any client quota does not match the expected effective quota, creation is treated as failed and the existing rollback path removes the newly-created remote clients and DB rows.
- Centralized the quota formula in `_effective_quota_bytes` and reused it in the single-client edit path. Zero volume continues to mean unlimited.
- Python syntax compilation passed. Runtime/unit tests could not be run in this environment because Flask is not installed and package installation is unavailable. No live 3x-ui panel was available for integration testing.
