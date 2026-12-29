package com.stablevpn.app.servers

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.google.gson.Gson
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.IOException
import java.util.concurrent.TimeUnit

/** Stores subscription sources encrypted on the device, and downloads subscription URLs. */
class SubscriptionRepository(context: Context) {
    private val gson = Gson()
    private val preferences = EncryptedSharedPreferences.create(
        context.applicationContext, "stablevpn_servers_secure",
        MasterKey.Builder(context.applicationContext).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
    )
    private val http = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .build()

    fun load(): List<SubscriptionSource> {
        val json = preferences.getString("sources", null) ?: return emptyList()
        return try {
            gson.fromJson(json, Array<SubscriptionSource>::class.java)?.toList().orEmpty()
        } catch (_: Exception) {
            emptyList()
        }
    }

    fun save(sources: List<SubscriptionSource>) {
        preferences.edit().putString("sources", gson.toJson(sources)).apply()
    }

    suspend fun fetch(url: String): String = withContext(Dispatchers.IO) {
        require(url.startsWith("https://", true) || url.startsWith("http://", true)) { "آدرس اشتراک معتبر نیست." }
        val request = Request.Builder().url(url).header("User-Agent", "StableVPN/1.0").build()
        http.newCall(request).execute().use { response ->
            if (!response.isSuccessful) throw IOException("دریافت اشتراک ناموفق بود (HTTP ${response.code})")
            response.body?.string().orEmpty()
        }
    }
}
