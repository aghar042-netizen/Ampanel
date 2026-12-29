package com.stablevpn.app.servers

/**
 * The tunnel core that actually carries traffic (for example sing-box or Xray behind a VpnService).
 * Connect is only as real as the engine behind this interface.
 */
interface TunnelEngine {
    suspend fun start(server: ServerNode): Result<Unit>
    suspend fun stop()
}

/** Used until a core is bundled. It refuses to pretend that a tunnel is up. */
class NoTunnelEngine : TunnelEngine {
    override suspend fun start(server: ServerNode): Result<Unit> = Result.failure(
        IllegalStateException("هسته اتصال در این نسخه اضافه نشده است؛ برای اتصال واقعی، هسته sing-box یا Xray لازم است.")
    )

    override suspend fun stop() {}
}
