package com.stablevpn.app.vpn

import com.stablevpn.app.servers.ConnectionState
import kotlinx.coroutines.flow.MutableStateFlow

data class Tunnel(
    val state: ConnectionState = ConnectionState.DISCONNECTED,
    val serverId: String? = null,
    val message: String? = null
)

/** Shared by the VPN service and the UI; they run in the same process. */
object TunnelState {
    val flow = MutableStateFlow(Tunnel())
}
