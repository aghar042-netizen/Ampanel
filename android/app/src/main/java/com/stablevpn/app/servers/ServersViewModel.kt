package com.stablevpn.app.servers

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.async
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.io.IOException
import com.stablevpn.app.vpn.TunnelState
import com.stablevpn.app.vpn.XrayVpnService

data class ServersUi(
    val sources: List<SubscriptionSource> = emptyList(),
    /** null means "all subscriptions". */
    val filterSourceId: String? = null,
    val selectedServerId: String? = null,
    /** Latency per server id. A null value means the last test timed out. A missing key means not tested. */
    val pings: Map<String, Int?> = emptyMap(),
    val testing: Boolean = false,
    val updating: Boolean = false,
    val connection: ConnectionState = ConnectionState.DISCONNECTED,
    val notice: String? = null
) {
    val visibleServers: List<ServerNode>
        get() = (if (filterSourceId == null) sources else sources.filter { it.id == filterSourceId })
            .flatMap { it.servers }

    val selectedServer: ServerNode?
        get() = sources.flatMap { it.servers }.firstOrNull { it.id == selectedServerId }

    val hasUrlSource: Boolean
        get() = sources.any { it.url != null }
}

class ServersViewModel(application: Application) : AndroidViewModel(application) {
    private val repository = SubscriptionRepository(application)
    private val state = MutableStateFlow(ServersUi(sources = repository.load()))
    val ui: StateFlow<ServersUi> = state.asStateFlow()

    init {
        viewModelScope.launch {
            TunnelState.flow.collect { tunnel ->
                state.update {
                    it.copy(
                        connection = tunnel.state,
                        selectedServerId = tunnel.serverId ?: it.selectedServerId,
                        notice = tunnel.message ?: it.notice
                    )
                }
                // Show each message once, not again when the screen is recreated.
                if (tunnel.message != null) TunnelState.flow.compareAndSet(tunnel, tunnel.copy(message = null))
            }
        }
    }

    /** Adds the purchased subscription to the home list once. */
    fun addPurchased(link: String) {
        if (state.value.sources.none { it.url == link }) addFromText(link)
    }

    fun clearNotice() = state.update { it.copy(notice = null) }
    fun postNotice(message: String) = state.update { it.copy(notice = message) }

    /** Accepts a subscription URL, or one or more share links. Used by both paste and QR scan. */
    fun addFromText(input: String) {
        val text = input.trim()
        if (text.isEmpty()) {
            postNotice("متنی برای افزودن پیدا نشد.")
            return
        }
        viewModelScope.launch {
            state.update { it.copy(updating = true) }
            try {
                val isUrl = text.startsWith("http://", true) || text.startsWith("https://", true)
                val source = if (isUrl) {
                    val servers = SubscriptionParser.parse(repository.fetch(text))
                    if (servers.isEmpty()) throw IllegalArgumentException("در این اشتراک سرور معتبری پیدا نشد.")
                    SubscriptionSource(
                        id = SubscriptionParser.stableId(text),
                        title = text.substringAfter("://").substringBefore("/"),
                        url = text, servers = servers, updatedAt = System.currentTimeMillis()
                    )
                } else {
                    val servers = SubscriptionParser.parse(text)
                    if (servers.isEmpty()) {
                        throw IllegalArgumentException("لینک معتبری پیدا نشد. لینک‌های vless، vmess، trojan یا ss را وارد کنید.")
                    }
                    SubscriptionSource(
                        id = SubscriptionParser.stableId(text),
                        title = "لینک‌های وارد شده", url = null, servers = servers,
                        updatedAt = System.currentTimeMillis()
                    )
                }
                upsert(source)
                postNotice("${source.servers.size} سرور به «${source.title}» اضافه شد.")
            } catch (e: Exception) {
                postNotice(messageOf(e))
            } finally {
                state.update { it.copy(updating = false) }
            }
        }
    }

    /** Downloads every subscription URL again. A failed source keeps its previous servers. */
    fun refreshSubscriptions() {
        val urlSources = state.value.sources.filter { it.url != null }
        if (urlSources.isEmpty()) {
            postNotice("اشتراک با آدرس برای به‌روزرسانی وجود ندارد.")
            return
        }
        viewModelScope.launch {
            state.update { it.copy(updating = true) }
            var failed = 0
            for (source in urlSources) {
                try {
                    val servers = SubscriptionParser.parse(repository.fetch(source.url!!))
                    if (servers.isEmpty()) throw IllegalArgumentException("سروری در اشتراک نیست.")
                    upsert(source.copy(servers = servers, updatedAt = System.currentTimeMillis()))
                } catch (_: Exception) {
                    failed++
                }
            }
            state.update { it.copy(updating = false) }
            postNotice(
                if (failed == 0) "اشتراک‌ها به‌روز شدند."
                else "$failed اشتراک به‌روز نشد؛ سرورهای قبلی حفظ شدند."
            )
        }
    }

    fun setFilter(sourceId: String?) = state.update { it.copy(filterSourceId = sourceId) }

    fun selectServer(serverId: String) {
        if (state.value.connection != ConnectionState.DISCONNECTED) postNotice("برای تغییر سرور، اول اتصال را قطع کنید.")
        else state.update { it.copy(selectedServerId = serverId) }
    }

    /** Measures real Xray-core URL delay through each proxy, sequentially using a temporary VPN tunnel. */
    fun testPings() {
        val servers = state.value.visibleServers
        if (servers.isEmpty()) {
            postNotice("سروری برای تست پینگ وجود ندارد.")
            return
        }
        if (state.value.connection != ConnectionState.DISCONNECTED) {
            postNotice("برای تست تأخیر واقعی، ابتدا اتصال VPN را قطع کنید.")
            return
        }
        viewModelScope.launch {
            state.update { it.copy(testing = true) }
            try {
                for (server in servers) {
                    val result = kotlinx.coroutines.coroutineScope {
                        val waitForResult = async {
                            withTimeoutOrNull(18_000) {
                                TunnelState.pingResults.first { it.first == server.id }.second
                            }
                        }
                        try {
                            XrayVpnService.startTest(getApplication(), server.raw, server.id, server.name)
                            waitForResult.await()
                        } catch (e: Exception) {
                            null
                        }
                    }
                    state.update { it.copy(pings = it.pings + (server.id to result)) }
                    // Give Android a moment to release the temporary TUN before the next test.
                    kotlinx.coroutines.delay(350)
                }
            } finally {
                state.update { it.copy(testing = false) }
            }
        }
    }

    /** Call only after Android's VPN permission has been granted. */
    fun toggleConnection() {
        val app = getApplication<Application>()
        if (state.value.connection != ConnectionState.DISCONNECTED) {
            XrayVpnService.stop(app)
            return
        }
        val server = state.value.selectedServer
        if (server == null) {
            postNotice("ابتدا یک سرور را انتخاب کنید.")
            return
        }
        XrayVpnService.start(app, server.raw, server.id, server.name)
    }

    private fun upsert(source: SubscriptionSource) {
        val current = state.value.sources
        val next = if (current.any { it.id == source.id }) {
            current.map { if (it.id == source.id) source else it }
        } else {
            current + source
        }
        repository.save(next)
        state.update { it.copy(sources = next) }
    }

    private fun messageOf(e: Exception): String = when (e) {
        is IOException -> "اتصال به اشتراک برقرار نشد."
        else -> e.message?.takeIf { it.isNotBlank() } ?: "عملیات ناموفق بود."
    }
}
