package com.stablevpn.app

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.google.gson.JsonParser
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.Multipart
import retrofit2.http.POST
import retrofit2.http.Part

data class Credentials(val username: String, val password: String)
data class RefreshRequest(val refresh_token: String)
data class AuthTokens(val token: String, val refresh_token: String)
data class Plan(val id: Int, val title: String = "", val description: String = "", val price: Long = 0, val gb: Double = 0.0, val days: Int = 0)
data class PaymentCard(val id: Int, val number: String = "", val holder: String = "", val bank: String = "")
data class CustomerOrder(val id: Int, val status: String = "", val plan: String = "", val amount: Long = 0, val created: Long = 0, val note: String? = null)
data class Subscription(val link: String = "", val volume: Double = 0.0, val expiry: Long = 0, val used: Double? = null, val status: String = "")
data class OrderCreated(val id: Int)

/** Validated receipt ready for upload. The MIME type comes from the file bytes, never from the picker. */
data class ReceiptFile(val bytes: ByteArray, val filename: String, val mime: String)

/** A server answer with a business or validation meaning, carrying the server's own message. */
class ApiException(val httpCode: Int, message: String) : Exception(message)

/** The session is gone and the user must sign in again. */
class SessionExpiredException : Exception("نشست شما منقضی شده است؛ دوباره وارد شوید.")

interface StableVpnApi {
    @POST("api/stablevpn/v1/register") suspend fun register(@Body credentials: Credentials): Response<AuthTokens>
    @POST("api/stablevpn/v1/login") suspend fun login(@Body credentials: Credentials): Response<AuthTokens>
    @POST("api/stablevpn/v1/auth/refresh") suspend fun refresh(@Body request: RefreshRequest): Response<AuthTokens>
    @POST("api/stablevpn/v1/logout") suspend fun logout(@Header("Authorization") authorization: String?): Response<Map<String, Any>>

    /** Public catalogue. The header is omitted when there is no session. */
    @GET("api/stablevpn/v1/plans") suspend fun plans(@Header("Authorization") authorization: String?): Response<List<Plan>>
    @GET("api/stablevpn/v1/cards") suspend fun cards(@Header("Authorization") authorization: String?): Response<List<PaymentCard>>
    @GET("api/stablevpn/v1/orders") suspend fun orders(@Header("Authorization") authorization: String?): Response<List<CustomerOrder>>
    @GET("api/stablevpn/v1/me/subscription") suspend fun subscription(@Header("Authorization") authorization: String?): Response<Subscription?>

    @Multipart
    @POST("api/stablevpn/v1/orders")
    suspend fun createOrder(
        @Header("Authorization") authorization: String?,
        @Header("Idempotency-Key") idempotencyKey: String,
        @Part("plan_id") planId: RequestBody,
        @Part receipt: MultipartBody.Part
    ): Response<OrderCreated>
}

class TokenStore(context: Context) {
    private val preferences = EncryptedSharedPreferences.create(
        context, "stablevpn_secure_session",
        MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
    )

    var accessToken: String
        get() = preferences.getString("access", "") ?: ""
        private set(value) { preferences.edit().putString("access", value).apply() }

    var refreshToken: String
        get() = preferences.getString("refresh", "") ?: ""
        private set(value) { preferences.edit().putString("refresh", value).apply() }

    /** The server address is a device setting, not part of the session. It survives logout. */
    var serverUrl: String
        get() = preferences.getString("server_url", "") ?: ""
        set(value) { preferences.edit().putString("server_url", value.trim()).apply() }

    fun save(tokens: AuthTokens) {
        preferences.edit().putString("access", tokens.token).putString("refresh", tokens.refresh_token).apply()
    }

    /** Removes only the session tokens. The saved server URL is kept. */
    fun clearSession() {
        preferences.edit().remove("access").remove("refresh").apply()
    }
}

class StableVpnRepository(context: Context) {
    private val store = TokenStore(context.applicationContext)
    private val refreshLock = Mutex()
    private var service: StableVpnApi? = null
    private var serviceBase = ""

    fun hasSession(): Boolean = store.accessToken.isNotBlank()
    fun savedServerUrl(): String = store.serverUrl
    fun rememberServerUrl(value: String) { store.serverUrl = value }
    /** Clears local session tokens while preserving the saved server URL. */
    fun clearSession() { store.clearSession() }

    private fun api(baseUrl: String): StableVpnApi {
        val normalized = baseUrl.trim().let { if (it.endsWith("/")) it else "$it/" }
        require(normalized.startsWith("https://", ignoreCase = true)) { "آدرس سرور باید با HTTPS شروع شود." }
        if (service == null || serviceBase != normalized) {
            service = Retrofit.Builder().baseUrl(normalized)
                .addConverterFactory(GsonConverterFactory.create()).build().create(StableVpnApi::class.java)
            serviceBase = normalized
        }
        return service!!
    }

    /** Uses the server's {"error": "..."} message when present, so the user sees the real reason. */
    private fun failure(response: Response<*>): ApiException {
        val raw = try { response.errorBody()?.string().orEmpty() } catch (_: Exception) { "" }
        val serverMessage = try {
            JsonParser.parseString(raw).asJsonObject.get("error")?.asString
        } catch (_: Exception) { null }
        val message = serverMessage?.takeIf { it.isNotBlank() } ?: when (response.code()) {
            401 -> "نیاز به ورود"
            403 -> "دسترسی مجاز نیست"
            404 -> "مورد پیدا نشد"
            415 -> "فرمت فایل پشتیبانی نمی‌شود"
            429 -> "تعداد درخواست زیاد است؛ کمی صبر کنید"
            else -> "خطای سرور (HTTP ${response.code()})"
        }
        return ApiException(response.code(), message)
    }

    private fun <T> unwrap(response: Response<T>): T {
        if (!response.isSuccessful) throw failure(response)
        return response.body() ?: throw ApiException(response.code(), "پاسخ سرور خالی است.")
    }

    private fun requireSession() {
        if (!hasSession()) throw SessionExpiredException()
    }

    /**
     * Refreshes the session once for concurrent callers. The lock serializes the refresh, and a caller
     * that finds the token already replaced by another refresh simply uses the new token. The refresh
     * token is therefore consumed exactly once.
     */
    private suspend fun refreshAfter(api: StableVpnApi, usedAccess: String) {
        refreshLock.withLock {
            if (store.accessToken.isNotBlank() && store.accessToken != usedAccess) return
            val refresh = store.refreshToken
            if (refresh.isBlank()) {
                store.clearSession()
                throw SessionExpiredException()
            }
            val renewed = api.refresh(RefreshRequest(refresh))
            val tokens = renewed.body()
            if (renewed.isSuccessful && tokens != null) {
                store.save(tokens)
            } else if (renewed.code() == 401 || renewed.code() == 403) {
                store.clearSession()
                throw SessionExpiredException()
            } else {
                // Temporary server trouble or rate limiting: keep the session so the user is not signed out.
                throw failure(renewed)
            }
        }
    }

    private suspend fun <T> withSession(baseUrl: String, call: suspend (StableVpnApi, String?) -> Response<T>): Response<T> {
        val api = api(baseUrl)
        val used = store.accessToken
        val first = call(api, used.takeIf { it.isNotBlank() }?.let { "Bearer $it" })
        if (first.code() != 401) return first
        refreshAfter(api, used)
        val second = call(api, "Bearer ${store.accessToken}")
        if (second.code() == 401) {
            store.clearSession()
            throw SessionExpiredException()
        }
        return second
    }

    suspend fun authenticate(baseUrl: String, username: String, password: String, register: Boolean) {
        val api = api(baseUrl)
        val response = if (register) api.register(Credentials(username, password)) else api.login(Credentials(username, password))
        store.save(unwrap(response))
    }

    /** Plans are public. A session, when present, is validated by the server and may reveal renewal plans. */
    suspend fun loadPlans(baseUrl: String): List<Plan> {
        if (!hasSession()) return unwrap(api(baseUrl).plans(null))
        return unwrap(withSession(baseUrl) { api, auth -> api.plans(auth) })
    }

    suspend fun loadCards(baseUrl: String): List<PaymentCard> {
        requireSession()
        return unwrap(withSession(baseUrl) { api, auth -> api.cards(auth) })
    }

    suspend fun loadOrders(baseUrl: String): List<CustomerOrder> {
        requireSession()
        return unwrap(withSession(baseUrl) { api, auth -> api.orders(auth) })
    }

    suspend fun loadSubscription(baseUrl: String): Subscription? {
        requireSession()
        val response = withSession(baseUrl) { api, auth -> api.subscription(auth) }
        if (!response.isSuccessful) throw failure(response)
        return response.body()
    }

    /** One idempotency key is supplied by the caller and reused across retries of the same checkout. */
    suspend fun placeOrder(baseUrl: String, planId: Int, idempotencyKey: String, receipt: ReceiptFile): Int {
        requireSession()
        val part = MultipartBody.Part.createFormData(
            "receipt", receipt.filename, receipt.bytes.toRequestBody(receipt.mime.toMediaType())
        )
        val planBody = planId.toString().toRequestBody("text/plain".toMediaType())
        val response = withSession(baseUrl) { api, auth ->
            api.createOrder(auth, idempotencyKey, planBody, part)
        }
        return unwrap(response).id
    }

    /** Revokes the session on the server when possible, then removes local tokens. The server URL stays. */
    suspend fun logout(baseUrl: String) {
        try {
            if (hasSession()) withSession(baseUrl) { api, auth -> api.logout(auth) }
        } catch (_: Exception) {
            // Local sign-out must succeed even when the server is unreachable.
        } finally {
            store.clearSession()
        }
    }
}
