package com.stablevpn.app.servers

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import java.net.InetSocketAddress
import java.net.Socket

/**
 * Measures the TCP handshake time to a server endpoint. This is the connection-level latency.
 * It is not a protocol-level ping through the tunnel, which requires the tunnel engine.
 * Returns null when the endpoint does not answer within [timeoutMs].
 */
object TcpPing {
    private val limiter = Semaphore(8)

    suspend fun measure(host: String, port: Int, timeoutMs: Int = 2500): Int? =
        limiter.withPermit {
            withContext(Dispatchers.IO) {
                try {
                    Socket().use { socket ->
                        val started = System.nanoTime()
                        socket.connect(InetSocketAddress(host, port), timeoutMs)
                        ((System.nanoTime() - started) / 1_000_000).toInt()
                    }
                } catch (_: Exception) {
                    null
                }
            }
        }
}
