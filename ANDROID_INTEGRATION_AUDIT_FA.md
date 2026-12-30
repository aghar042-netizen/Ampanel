# بررسی اصلاحیه اندروید Stable VPN — 2026-12-30

## دامنه بررسی
این گزارش بر اساس مقایسه اصلاحیه Ampanel-fixed.zip با شاخه main مخزن و بررسی مسیرهای اپلیکیشن، API فروش AMPanel و کد VPN تهیه شده است. این گزارش به‌تنهایی به معنی تأیید انتشار یا تست روی سرور عملیاتی نیست.

## نتیجه
اصلاحیه شامل سه کامیت محلی و 22 فایل تغییرکرده است. تغییرات اصلی: ایمن‌سازی انتشار APK، توسعه parser لینک‌های VLESS/VMess/Trojan/Shadowsocks، ساخت Xray config builder، اسکلت VpnService و تست‌های parser/config.

## خرید و تمدید
- اپ از API موجود /api/stablevpn/v1 برای ثبت‌نام، ورود، دریافت پلن، کارت بانکی، سفارش، وضعیت اشتراک و سفارش‌ها استفاده می‌کند.
- ثبت سفارش با رسید JPG/PNG و Idempotency-Key انجام می‌شود.
- تمدید از طریق پلن‌های renew که backend متناسب با panel/inbound اشتراک فعلی برمی‌گرداند انجام می‌شود.
- تأیید سفارش در پنل، provision را اجرا می‌کند و کاربر/سرویس را در AMPanel و پنل مقصد ایجاد یا تمدید می‌کند.
- اصلاحیه کلاد در این بخش API خرید/تمدید را تغییر نداده است؛ پس برای اتصال خرید و تمدید به پنل، تغییرات اصلی قبلاً در stablevpn.py بوده‌اند، نه این patch اندروید.

## موارد باقی‌مانده مهم
1. هسته VPN قابل اجرا در اپ هنوز وجود ندارد: NativeCore به libstablevpn_core.so وابسته است اما build script فقط executable با نام libxray.so می‌سازد.
2. پل TUN-to-SOCKS وجود ندارد؛ بنابراین ترافیک VPN از رابط TUN به Xray منتقل نمی‌شود.
3. MainActivity هنوز مجوز VPN را با VpnService.prepare() نمی‌گیرد.
4. VpnService شروع هسته را فراخوانی می‌کند ولی تا وقتی کتابخانه JNI ساخته و بسته‌بندی نشود، اتصال عمداً fail-closed می‌شود.
5. لینک اشتراک حساب خریداری‌شده به‌صورت خودکار به لیست سرورهای اپ اضافه/refresh نمی‌شود؛ کاربر در حال حاضر باید منبع اشتراک را دستی اضافه کند.
6. بعد از ثبت سفارش، اپ وضعیت سفارش و سرویس را یک‌بار refresh می‌کند؛ برای تأیید مدیر و provisioning دیرتر، polling/اعلان/refresh خودکار کامل دیده نشد.
7. پرداخت آنلاین پیاده‌سازی نشده؛ API payment-methods مقدار online خالی برمی‌گرداند و checkout فعلی رسید کارت‌به‌کارت می‌گیرد.
8. Workflow انتشار release به secrets امضای تولیدی نیاز دارد: STABLEVPN_KEYSTORE_B64، STABLEVPN_KEYSTORE_PASSWORD، STABLEVPN_KEY_ALIAS و STABLEVPN_KEY_PASSWORD.
9. نسخه فعلی APK هنوز 1.0.5 و versionCode=5 است؛ پیش از انتشار باید نسخه افزایش یابد و tag هم با versionName برابر باشد.
10. Workflow native-core فقط arm64 را می‌سازد؛ ABIهای دیگر و تست دستگاه واقعی پوشش داده نشده‌اند.

## اعتبارسنجی انجام‌شده
- فایل‌های Kotlin مستقل از Android (ServerModels، SubscriptionParser و XrayConfigBuilder) با kotlinc کامپایل شدند.
- تست دستی parser برای VLESS، Trojan و VMess و تولید JSON پیکربندی موفق بود.
- تست‌های Python فروش به علت نبود Flask در محیط بررسی حتی collect نشدند؛ بنابراین هیچ ادعای pass شدن آن‌ها مطرح نیست.
- Android SDK/Gradle wrapper در محیط بررسی موجود نبود؛ build کامل APK، تست emulator و تست اتصال واقعی اجرا نشد.
- مستند خود اصلاحیه نیز صراحتاً نبود TUN bridge، نبود JNI library و نبود تست دستگاه را تأیید می‌کند.

## پیشنهاد ترتیب کار
1. اول تکمیل مسیر TUN-to-SOCKS و انتخاب یک طراحی واحد برای اجرای Xray (process یا JNI)، سپس build و تست واقعی VPN.
2. اضافه‌کردن درخواست مجوز VPN و lifecycle/network-change handling.
3. اتصال خودکار اشتراک برگشتی از /me/subscription به SubscriptionRepository و refresh آن پس از approve/renew.
4. اضافه‌کردن refresh/polling سفارش‌ها تا pending به approved/failed تغییر کند.
5. تست end-to-end خرید جدید، تمدید، رد سفارش، timeout/retry و جلوگیری از ساخت/تمدید تکراری روی AMPanel آزمایشی.
6. پس از تست کامل، تنظیم signing secrets و انتشار tag نسخه جدید.

## وضعیت GitHub
این گزارش برای بازبینی در شاخه review/cloud-android-vpn-integration قرار می‌گیرد. شاخه main نباید تا عبور از تست‌های end-to-end تغییر کند.
