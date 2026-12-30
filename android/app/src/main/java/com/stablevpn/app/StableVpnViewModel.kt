package com.stablevpn.app

import android.app.Application
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.security.MessageDigest
import java.util.UUID


/** Fixed StableVPN customer API endpoint; users do not need to configure panel URLs. */
const val DEFAULT_STABLEVPN_BASE_URL = "https://am.azhdarshop.ir:2061/ufuouyg729tfouyg/"

/** Loading state for one screen's data. */
sealed interface Load<out T> {
    object Idle : Load<Nothing>
    object Loading : Load<Nothing>
    class Ready<T>(val value: T) : Load<T>
    class Failed(val message: String) : Load<Nothing>
}

data class UiState(
    val serverUrl: String = "",
    val loggedIn: Boolean = false,
    val plans: Load<List<Plan>> = Load.Idle,
    val service: Load<Subscription?> = Load.Idle,
    val orders: Load<List<CustomerOrder>> = Load.Idle,
    val cards: List<PaymentCard> = emptyList(),
    val busy: Boolean = false,
    val notice: String? = null
)

/**
 * One checkout operation. Its idempotency key is created once and reused on every retry of the same plan
 * and the same receipt. It is discarded only when the server gives a definitive answer (2xx or 4xx).
 */
data class CheckoutAttempt(val planId: Int, val key: String, val receiptHash: String?)

class StableVpnViewModel(application: Application) : AndroidViewModel(application) {
    private val repository = StableVpnRepository(application)
    private val state = MutableStateFlow(
        UiState(serverUrl = DEFAULT_STABLEVPN_BASE_URL, loggedIn = repository.hasSession())
    )
    val ui: StateFlow<UiState> = state.asStateFlow()

    private var attempt: CheckoutAttempt? = null
    private var pendingPlan: Plan? = null

    init {
        refreshPlans()
        if (state.value.loggedIn) refreshPrivate()
    }

    fun clearNotice() = state.update { it.copy(notice = null) }

    fun refreshPlans() {
        val url = state.value.serverUrl.trim()
        if (!url.startsWith("https://")) {
            state.update { it.copy(plans = Load.Idle) }
            return
        }
        viewModelScope.launch {
            state.update { it.copy(plans = Load.Loading) }
            val result: Load<List<Plan>> = try {
                Load.Ready(repository.loadPlans(url))
            } catch (e: SessionExpiredException) {
                expireSession()
                Load.Failed(e.message.orEmpty())
            } catch (e: Exception) {
                Load.Failed(messageOf(e))
            }
            state.update { it.copy(plans = result) }
        }
    }

    fun refreshPrivate() {
        val url = state.value.serverUrl.trim()
        if (!repository.hasSession() || !url.startsWith("https://")) return
        viewModelScope.launch {
            state.update { it.copy(busy = true, service = Load.Loading, orders = Load.Loading) }
            try {
                // Each part loads on its own, so a failing subscription does not hide orders or cards.
                val service = loadPart { repository.loadSubscription(url) }
                val orders = loadPart { repository.loadOrders(url) }
                val cards = try {
                    repository.loadCards(url)
                } catch (e: SessionExpiredException) {
                    throw e
                } catch (e: Exception) {
                    emptyList()
                }
                state.update { it.copy(service = service, orders = orders, cards = cards) }
            } catch (e: SessionExpiredException) {
                expireSession()
            } finally {
                state.update { it.copy(busy = false) }
            }
        }
    }

    fun authenticate(username: String, password: String, register: Boolean, onDone: () -> Unit) {
        val url = DEFAULT_STABLEVPN_BASE_URL
        viewModelScope.launch {
            state.update { it.copy(busy = true) }
            try {
                repository.authenticate(url, username, password, register)
                repository.rememberServerUrl(url)
                state.update {
                    it.copy(
                        serverUrl = url,
                        loggedIn = true,
                        notice = if (register) "حساب ساخته شد." else "با موفقیت وارد شدید."
                    )
                }
                refreshPlans()
                refreshPrivate()
                onDone()
            } catch (e: Exception) {
                state.update { it.copy(notice = messageOf(e)) }
            } finally {
                state.update { it.copy(busy = false) }
            }
        }
    }

    /** Clears the session and every private screen state. The server URL is kept. */
    fun logout() {
        val url = state.value.serverUrl
        viewModelScope.launch {
            state.update { it.copy(busy = true) }
            repository.logout(url)
            attempt = null
            pendingPlan = null
            state.update {
                it.copy(
                    loggedIn = false, service = Load.Idle, orders = Load.Idle, cards = emptyList(),
                    busy = false, notice = "از حساب خارج شدید."
                )
            }
        }
    }

    /** A guest who taps Buy is sent to sign in. The chosen plan is remembered for after sign-in. */
    fun rememberPendingPlan(plan: Plan) { pendingPlan = plan }
    fun pendingPlanPreview(): Plan? = pendingPlan
    fun postNotice(message: String) = state.update { it.copy(notice = message) }
    fun takePendingPlan(): Plan? = pendingPlan.also { pendingPlan = null }

    /** Starts a new checkout operation with a fresh idempotency key. */
    fun beginCheckout(plan: Plan) {
        attempt = CheckoutAttempt(plan.id, UUID.randomUUID().toString(), null)
    }

    fun cancelCheckout() { attempt = null }

    fun submitOrder(plan: Plan, receiptUri: Uri, onAccepted: (Int) -> Unit) {
        val url = state.value.serverUrl.trim()
        viewModelScope.launch {
            val receipt = try {
                withContext(Dispatchers.IO) { readReceipt(receiptUri) }
            } catch (e: IllegalArgumentException) {
                state.update { it.copy(notice = e.message) }
                return@launch
            }
            val hash = sha256Hex(receipt.bytes)
            val current = attempt?.takeIf { it.planId == plan.id && (it.receiptHash == null || it.receiptHash == hash) }
                ?: CheckoutAttempt(plan.id, UUID.randomUUID().toString(), hash)
            attempt = current.copy(receiptHash = hash)

            state.update { it.copy(busy = true) }
            try {
                val orderId = repository.placeOrder(url, plan.id, current.key, receipt)
                attempt = null
                state.update { it.copy(notice = "سفارش شماره $orderId ثبت شد و در انتظار بررسی است.") }
                refreshPrivate()
                onAccepted(orderId)
            } catch (e: SessionExpiredException) {
                attempt = null
                expireSession()
            } catch (e: ApiException) {
                // A 4xx is a definitive answer. Retrying with the same key cannot succeed, so start over next time.
                // 429 is temporary, so the same key stays valid for the retry.
                if (e.httpCode in 400..499 && e.httpCode != 429) attempt = null
                state.update { it.copy(notice = e.message) }
            } catch (e: IOException) {
                state.update {
                    it.copy(notice = "اتصال به سرور برقرار نشد. دوباره تلاش کنید؛ درخواست با همان کلید ارسال می‌شود.")
                }
            } catch (e: Exception) {
                state.update { it.copy(notice = messageOf(e)) }
            } finally {
                state.update { it.copy(busy = false) }
            }
        }
    }

    /** Runs one load and turns its failure into a screen-level message. Session expiry still propagates. */
    private suspend fun <T> loadPart(block: suspend () -> T): Load<T> = try {
        Load.Ready(block())
    } catch (e: SessionExpiredException) {
        throw e
    } catch (e: Exception) {
        Load.Failed(messageOf(e))
    }

    private fun expireSession() {
        repository.clearSession()
        attempt = null
        state.update {
            it.copy(
                loggedIn = false, service = Load.Idle, orders = Load.Idle, cards = emptyList(),
                notice = "نشست شما منقضی شده است؛ دوباره وارد شوید."
            )
        }
    }

    private fun readReceipt(uri: Uri): ReceiptFile {
        val resolver = getApplication<Application>().contentResolver
        val bytes = resolver.openInputStream(uri)?.use { input ->
            val output = ByteArrayOutputStream()
            val buffer = ByteArray(8192)
            var total = 0
            while (true) {
                val count = input.read(buffer)
                if (count < 0) break
                total += count
                if (total > ReceiptPolicy.MAX_BYTES) throw IllegalArgumentException("حجم رسید باید حداکثر ۵ مگابایت باشد.")
                output.write(buffer, 0, count)
            }
            output.toByteArray()
        } ?: throw IllegalArgumentException("خواندن فایل رسید ممکن نشد.")
        return ReceiptPolicy.inspect(bytes)
            ?: throw IllegalArgumentException("فقط تصویر JPG یا PNG مجاز است.")
    }

    private fun sha256Hex(bytes: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

    private fun messageOf(e: Exception): String = when (e) {
        is IOException -> "اتصال به سرور برقرار نشد."
        else -> e.message?.takeIf { it.isNotBlank() } ?: "عملیات ناموفق بود."
    }
}
