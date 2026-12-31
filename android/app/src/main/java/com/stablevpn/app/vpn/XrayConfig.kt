package com.stablevpn.app.vpn

import com.google.gson.Gson
import com.google.gson.JsonParser
import java.net.URLDecoder
import java.util.Base64

/** Turns one vless / vmess / trojan / ss share link into an Xray configuration. */
object XrayConfig {
    fun build(link: String): String = Gson().toJson(
        mapOf(
            "log" to mapOf("loglevel" to "warning"),
            "inbounds" to listOf(
                mapOf(
                    "tag" to "tun", "protocol" to "tun",
                    "settings" to mapOf("name" to "xray0", "mtu" to 1500),
                    "sniffing" to mapOf("enabled" to true, "destOverride" to listOf("http", "tls", "quic"), "routeOnly" to true)
                )
            ),
            "outbounds" to listOf(outbound(link.trim()))
        )
    )

    private fun outbound(link: String): Map<String, Any> = when (val scheme = link.substringBefore("://").lowercase()) {
        "vmess" -> vmess(link)
        "vless", "trojan", "ss" -> uri(scheme, link)
        else -> throw IllegalArgumentException("این نوع لینک پشتیبانی نمی‌شود.")
    }

    private fun decode(value: String): String {
        val clean = value.trim().replace('-', '+').replace('_', '/').trimEnd('=')
        return String(Base64.getDecoder().decode(clean), Charsets.UTF_8)
    }

    // A literal "+" must stay "+" (passwords, keys); spaces arrive as %20.
    private fun unescape(value: String): String = URLDecoder.decode(value.replace("+", "%2B"), "UTF-8")

    private fun uri(scheme: String, link: String): Map<String, Any> {
        var body = link.substringAfter("://").substringBefore("#")
        val query = body.substringAfter("?", "")
        body = body.substringBefore("?")
        // Old ss form: the whole "method:password@host:port" is Base64.
        if (scheme == "ss" && !body.contains("@")) body = decode(body.trimEnd('/'))
        val user = body.substringBeforeLast("@", "")
        val server = body.substringAfterLast("@").trimEnd('/')
        val host = server.substringBeforeLast(":").removePrefix("[").removeSuffix("]")
        val port = server.substringAfterLast(":").toInt()
        require(user.isNotEmpty() && host.isNotEmpty()) { "لینک سرور ناقص است." }
        val q = query.split("&").filter { it.contains("=") }
            .associate { it.substringBefore("=") to unescape(it.substringAfter("=")) }

        // Xray 26 takes one server directly in "settings" (no vnext / servers lists).
        val settings = mutableMapOf<String, Any>("address" to host, "port" to port)
        when (scheme) {
            "vless" -> {
                settings["id"] = unescape(user)
                settings["encryption"] = q["encryption"] ?: "none"
                q["flow"]?.takeIf { it.isNotBlank() }?.let { settings["flow"] = it }
            }
            "trojan" -> settings["password"] = unescape(user)
            else -> {
                val plain = unescape(user).let { if (it.contains(":")) it else decode(it) }
                settings["method"] = plain.substringBefore(":")
                settings["password"] = plain.substringAfter(":")
            }
        }
        val security = q["security"] ?: if (scheme == "trojan") "tls" else "none"
        return mapOf(
            "tag" to "proxy",
            "protocol" to if (scheme == "ss") "shadowsocks" else scheme,
            "settings" to settings,
            "streamSettings" to stream(q + ("security" to security), host)
        )
    }

    private fun vmess(link: String): Map<String, Any> {
        val o = JsonParser.parseString(decode(link.substringAfter("://").substringBefore("#"))).asJsonObject
        fun field(name: String) = o.get(name)?.takeIf { !it.isJsonNull }?.asString?.trim().orEmpty()
        val net = field("net").ifBlank { "tcp" }
        val q = mutableMapOf(
            "type" to net, "host" to field("host"), "path" to field("path"),
            "security" to if (field("tls") == "tls") "tls" else "none",
            "sni" to field("sni"), "alpn" to field("alpn"), "fp" to field("fp"),
            "headerType" to field("type"), "authority" to field("authority")
        )
        if (net == "grpc") {
            q["serviceName"] = field("path")
            q["mode"] = field("type")
        }
        return mapOf(
            "tag" to "proxy", "protocol" to "vmess",
            "settings" to mapOf(
                "address" to field("add"), "port" to field("port").toInt(),
                "id" to field("id"), "security" to field("scy").ifBlank { "auto" }
            ),
            "streamSettings" to stream(q, field("add"))
        )
    }

    private fun stream(q: Map<String, String>, server: String): Map<String, Any> {
        fun value(name: String) = q[name]?.takeIf { it.isNotBlank() }
        val network = (value("type") ?: "tcp").lowercase()
        val path = value("path") ?: "/"
        val host = value("host").orEmpty()
        val out = mutableMapOf<String, Any>("network" to network)
        when (network) {
            "tcp", "raw" -> if (value("headerType") == "http") {
                val request = mutableMapOf<String, Any>("path" to path.split(","))
                if (host.isNotEmpty()) request["headers"] = mapOf("Host" to host.split(","))
                out["tcpSettings"] = mapOf("header" to mapOf("type" to "http", "request" to request))
            }
            "ws" -> out["wsSettings"] = mapOf("path" to path, "host" to host)
            "httpupgrade" -> out["httpupgradeSettings"] = mapOf("path" to path, "host" to host)
            "xhttp", "splithttp" -> {
                val xhttp = mutableMapOf<String, Any>("path" to path, "host" to host, "mode" to (value("mode") ?: "auto"))
                value("extra")?.let { xhttp["extra"] = JsonParser.parseString(it) }
                out["xhttpSettings"] = xhttp
            }
            "grpc" -> out["grpcSettings"] = mapOf(
                "serviceName" to value("serviceName").orEmpty(),
                "authority" to value("authority").orEmpty(),
                "multiMode" to (value("mode") == "multi")
            )
            else -> throw IllegalArgumentException("روش انتقال «$network» در این نسخه پشتیبانی نمی‌شود.")
        }
        val security = value("security") ?: "none"
        out["security"] = security
        val sni = value("sni") ?: host.substringBefore(",").ifBlank { server }
        when (security) {
            "tls" -> {
                val tls = mutableMapOf<String, Any>("serverName" to sni, "fingerprint" to (value("fp") ?: "chrome"))
                value("alpn")?.let { tls["alpn"] = it.split(",") }
                out["tlsSettings"] = tls
            }
            "reality" -> out["realitySettings"] = mapOf(
                "serverName" to sni, "fingerprint" to (value("fp") ?: "chrome"),
                "publicKey" to value("pbk").orEmpty(), "shortId" to value("sid").orEmpty(),
                "spiderX" to value("spx").orEmpty(), "mldsa65Verify" to value("pqv").orEmpty()
            )
        }
        return out
    }
}
