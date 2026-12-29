# StableVPN Android app

Native Android customer app built with Kotlin and Jetpack Compose. It connects directly to the existing AMPanel customer API; it does not embed the web panel or require a separate backend.

## Requirements

- Android Studio with Android SDK Platform 35
- JDK 17
- Gradle 8.9 (Android Gradle Plugin 8.7.3)

Open the `android/` directory in Android Studio and let Gradle sync. To build from a shell with Gradle 8.9 installed:

```bash
gradle --no-daemon :app:assembleDebug
```

The debug APK is written to `app/build/outputs/apk/debug/app-debug.apk`.

## Connect to AMPanel

On first launch, enter the public AMPanel base URL, including HTTPS and optional reverse-proxy prefix, for example:

`https://panel.example.com/`

The app appends `/api/stablevpn/v1/` routes itself. HTTP and cleartext connections are intentionally rejected. Configure TLS and a valid certificate on AMPanel before using the app.

## MVP features

- Customer registration and login
- Encrypted local storage for access and refresh tokens
- Automatic refresh-token rotation after an API 401 response
- Plan and payment-card retrieval
- JPG/PNG receipt upload (maximum 5 MB) with an idempotency key
- Order status history
- Subscription usage, expiry and copyable subscription link
- Logout and session cleanup

The app never contains AMPanel owner credentials, panel credentials, payment secrets, or server-side API keys. Payment approval and provisioning remain in the existing Owner-only AMPanel workflow.

## Important limits

- Online payment is not implemented; the current backend exposes manual card-to-card payment only.
- Android receipt upload uses the system document picker. The API remains responsible for validating file signatures and size.
- Live provisioning still requires a staging panel and the server-side smoke tests documented in `STABLEVPN_FA.md`.
