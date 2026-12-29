package com.stablevpn.app.servers

import android.util.Base64
import com.google.gson.JsonParser
import java.net.URI
import java.net.URLDecoder
import java.security.MessageDigest

/**
 * Parses subscription payloads. A payload is either plain text with one share link per line, or the
 * same text encoded as Base64 (the usual format for subscription URLs).
 */
object SubscriptionParser {
    private val supported = setOf("vless", "vmess", "trojan", "ss")

    fun parse(payload: String): List<ServerNode> {
        val text = decodeIfBase64(payload.trim())
        return text.lineSequence()
            .map { it.trim() }
            .filter { it.contains("://") }
            .mapNotNull { parseLink(it) }
            .distinctBy { it.id }
            .toList()
    }

    fun parseLink(link: String): ServerNode? {
        val scheme = link.substringBefore("://", "").lowercase()
        if (scheme !in supported) return null
        return try {
            when (scheme) {
                "vmess" -> parseVmess(link)
                "ss" -> parseShadowsocks(link)
                else -> parseUriStyle(link, scheme)
            }
        } catch (_: Exception) {
            null
        }
    }

    private fun decodeIfBase64(text: String): String {
        if (text.contains("://")) return text
        return try {
            String(Base64.decode(text, Base64.DEFAULT), Charsets.UTF_8)
        } catch (_: IllegalArgumentException) {
            text
        }
    }

    private fun parseUriStyle(link: String, scheme: String): ServerNode? {
        val uri = URI(link)
        val host = uri.host ?: return null
        return node(scheme, nameOf(uri, host), host, uri.port, link)
    }

    private fun parseVmess(link: String): ServerNode? {
        val body = link.substringAfter("://").substringBefore("#").trim()
        val json = String(Base64.decode(body, Base64.DEFAULT), Charsets.UTF_8)
        val obj = JsonParser.parseString(json).asJsonObject
        val host = obj.get("add")?.asString?.trim() ?: return null
        val port = obj.get("port")?.asString?.trim()?.toIntOrNull() ?: return null
        val name = obj.get("ps")?.asString?.takeIf { it.isNotBlank() } ?: host
        return node("vmess", name, host, port, link)
    }

    /** Supports both ss://base64(method:password@host:port)#name and the SIP002 form ss://userinfo@host:port#name. */
    private fun parseShadowsocks(link: String): ServerNode? {
        val uri = try { URI(link) } catch (_: Exception) { null }
        if (uri?.host != null && uri.port > 0) {
            return node("ss", nameOf(uri, uri.host), uri.host, uri.port, link)
        }
        val body = link.substringAfter("://").substringBefore("#").trim()
        val decoded = String(Base64.decode(body, Base64.DEFAULT), Charsets.UTF_8)
        val hostPort = decoded.substringAfterLast("@", "")
        val host = hostPort.substringBeforeLast(":", "")
        val port = hostPort.substringAfterLast(":", "").toIntOrNull() ?: return null
        val name = link.substringAfter("#", "").let { if (it.isBlank()) host else URLDecoder.decode(it, "UTF-8") }
        return node("ss", name, host, port, link)
    }

    private fun nameOf(uri: URI, fallback: String): String {
        val fragment = uri.rawFragment ?: return fallback
        return try {
            URLDecoder.decode(fragment, "UTF-8").ifBlank { fallback }
        } catch (_: Exception) {
            fallback
        }
    }

    private fun node(protocol: String, name: String, host: String, port: Int, raw: String): ServerNode? {
        if (host.isBlank() || port !in 1..65535) return null
        return ServerNode(id = stableId(raw), name = name, protocol = protocol, host = host, port = port, raw = raw)
    }

    fun stableId(value: String): String =
        MessageDigest.getInstance("SHA-256").digest(value.toByteArray(Charsets.UTF_8))
            .take(10).joinToString("") { "%02x".format(it) }
}
