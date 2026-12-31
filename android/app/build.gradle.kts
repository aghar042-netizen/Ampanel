import java.net.URI
import java.security.MessageDigest

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.stablevpn.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.stablevpn.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 7
        versionName = "1.0.7"
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a", "x86_64") }
    }

    buildFeatures { compose = true }
    packaging { jniLibs { useLegacyPackaging = true } }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

// The Xray core (about 60 MB) is downloaded once and checked against a fixed hash.
val downloadCore by tasks.registering {
    val target = file("libs/libv2ray.aar")
    val url = "https://github.com/2dust/AndroidLibXrayLite/releases/download/v26.12.22/libv2ray.aar"
    val sha256 = "6dd2e2a0d7a07713790b96109020667594db920153c5a0e924a7dbfa166330e0"
    doLast {
        fun hash() = MessageDigest.getInstance("SHA-256").digest(target.readBytes()).joinToString("") { "%02x".format(it) }
        if (!target.exists() || hash() != sha256) {
            target.parentFile.mkdirs()
            URI(url).toURL().openStream().use { input -> target.outputStream().use { input.copyTo(it) } }
            check(hash() == sha256) { "libv2ray.aar: SHA-256 mismatch" }
        }
    }
}
tasks.named("preBuild") { dependsOn(downloadCore) }

dependencies {
    implementation(files("libs/libv2ray.aar"))
    implementation(platform("androidx.compose:compose-bom:2024.12.01"))
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.security:security-crypto:1.1.0-alpha06")
    implementation("com.squareup.retrofit2:retrofit:2.11.0")
    implementation("com.squareup.retrofit2:converter-gson:2.11.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.google.android.gms:play-services-code-scanner:16.1.0")
    debugImplementation("androidx.compose.ui:ui-tooling")
}
