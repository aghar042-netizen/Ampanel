package com.stablevpn.app.servers

/** One proxy endpoint parsed from a share link. [raw] is kept so the link can be re-used by the engine. */
data class ServerNode(
    val id: String,
    val name: String,
    val protocol: String,
    val host: String,
    val port: Int,
    val raw: String
)

/** A subscription URL, or a group of links pasted or scanned directly (url = null). */
data class SubscriptionSource(
    val id: String,
    val title: String,
    val url: String?,
    val servers: List<ServerNode>,
    val updatedAt: Long
)

enum class ConnectionState { DISCONNECTED, CONNECTING, CONNECTED }
