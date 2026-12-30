package com.stablevpn.app.vpn

import android.content.Intent
import android.net.VpnService

/**
 * Step 1 skeleton for the real tunnel service.
 *
 * It does not create a TUN interface yet, so the device's normal internet
 * is never interrupted. It stops itself as soon as it is started.
 * The tunnel core will be connected here in the next step.
 */
class StableVpnService : VpnService() {
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        stopSelf(startId)
        return START_NOT_STICKY
    }
}
