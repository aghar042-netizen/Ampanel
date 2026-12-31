package com.stablevpn.app.vpn

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.VpnService
import android.os.Build
import android.os.ParcelFileDescriptor
import android.util.Log
import com.stablevpn.app.MainActivity
import com.stablevpn.app.servers.ConnectionState
import go.Seq
import libv2ray.CoreCallbackHandler
import libv2ray.CoreController
import libv2ray.Libv2ray
import java.util.concurrent.Executors

/** Device-wide VPN: Android hands its TUN descriptor to the Xray core. */
class XrayVpnService : VpnService() {
    // Start and stop run one after another, off the main thread.
    private val worker = Executors.newSingleThreadExecutor()
    private var tun: ParcelFileDescriptor? = null
    private var core: CoreController? = null

    private val callback = object : CoreCallbackHandler {
        override fun startup(): Long = 0
        override fun shutdown(): Long = 0
        override fun onEmitStatus(code: Long, message: String?): Long = 0
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val link = intent?.getStringExtra(EXTRA_LINK)
        if (link == null) {
            worker.execute { finish(null) }
            return START_NOT_STICKY
        }
        val serverId = intent.getStringExtra(EXTRA_ID)
        val testOnly = intent.getBooleanExtra(EXTRA_TEST_ONLY, false)
        showNotification(if (testOnly) "تست تأخیر سرور" else intent.getStringExtra(EXTRA_NAME).orEmpty())
        if (!testOnly) TunnelState.flow.value = Tunnel(ConnectionState.CONNECTING, serverId)
        worker.execute { connect(link, serverId, testOnly) }
        return START_NOT_STICKY
    }

    private fun connect(link: String, serverId: String?, testOnly: Boolean = false) {
        try {
            release()
            val config = XrayConfig.build(link)
            Seq.setContext(applicationContext)
            Libv2ray.initCoreEnv(filesDir.absolutePath, "")
            val builder = Builder()
                .setSession("Stable VPN")
                .setMtu(1500)
                .addAddress("10.10.14.1", 30)
                .addRoute("0.0.0.0", 0)
                // IPv6 goes into the tunnel too, so it cannot leak around the VPN.
                .addAddress("fd00:10:14::1", 126)
                .addRoute("::", 0)
                .addDnsServer("1.1.1.1")
                .addDnsServer("8.8.8.8")
                // The core runs in this app; excluding it stops its own traffic looping into the tunnel.
                .addDisallowedApplication(packageName)
            if (Build.VERSION.SDK_INT >= 29) builder.setMetered(false)
            val descriptor = builder.establish() ?: throw IllegalStateException("اجازه VPN داده نشده است.")
            tun = descriptor
            val controller = Libv2ray.newCoreController(callback)
            core = controller
            controller.startLoop(config, descriptor.fd)
            check(controller.isRunning) { "هسته اجرا نشد." }
            // "Connected" only after a real request went through the server.
            val delayMs = try {
                controller.measureDelay("https://www.gstatic.com/generate_204").toInt()
            } catch (e: Exception) {
                if (testOnly && serverId != null) TunnelState.pingResults.tryEmit(serverId to null)
                throw IllegalStateException("سرور پاسخ نداد؛ سرور دیگری را امتحان کنید.", e)
            }
            if (testOnly) {
                if (serverId != null) TunnelState.pingResults.tryEmit(serverId to delayMs.coerceAtLeast(0))
                finish(null)
                return
            }
            TunnelState.flow.value = Tunnel(ConnectionState.CONNECTED, serverId, "اتصال برقرار شد.")
        } catch (e: Throwable) {
            Log.w("XrayVpnService", "connect failed", e)
            if (testOnly && serverId != null) TunnelState.pingResults.tryEmit(serverId to null)
            finish(if (testOnly) null else (e.message ?: "اتصال ناموفق بود."))
        }
    }

    private fun release() {
        try {
            core?.stopLoop()
        } catch (e: Exception) {
            Log.w("XrayVpnService", "stop failed", e)
        }
        core = null
        tun?.close()
        tun = null
    }

    private fun finish(message: String?) {
        release()
        TunnelState.flow.value = Tunnel(message = message)
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    /** The user switched the VPN off in system settings, or another VPN app took over. */
    override fun onRevoke() {
        worker.execute { finish("اتصال VPN توسط سیستم قطع شد.") }
    }

    override fun onDestroy() {
        worker.execute {
            release()
            TunnelState.flow.value = Tunnel(message = TunnelState.flow.value.message)
        }
        worker.shutdown()
        super.onDestroy()
    }

    private fun showNotification(server: String) {
        getSystemService(NotificationManager::class.java)
            .createNotificationChannel(NotificationChannel(CHANNEL, "VPN", NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(this, 1, Intent(this, javaClass), PendingIntent.FLAG_IMMUTABLE)
        val notification = Notification.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_lock_lock)
            .setContentTitle("Stable VPN")
            .setContentText(server)
            .setContentIntent(open)
            .setOngoing(true)
            .addAction(Notification.Action.Builder(null, "قطع اتصال", stop).build())
            .build()
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(1, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SYSTEM_EXEMPTED)
        } else {
            startForeground(1, notification)
        }
    }

    companion object {
        private const val CHANNEL = "vpn"
        private const val EXTRA_LINK = "link"
        private const val EXTRA_ID = "id"
        private const val EXTRA_NAME = "name"
        private const val EXTRA_TEST_ONLY = "test_only"

        fun startTest(context: Context, link: String, id: String, name: String) {
            context.startForegroundService(
                Intent(context, XrayVpnService::class.java)
                    .putExtra(EXTRA_LINK, link).putExtra(EXTRA_ID, id)
                    .putExtra(EXTRA_NAME, name).putExtra(EXTRA_TEST_ONLY, true)
            )
        }

        fun start(context: Context, link: String, id: String, name: String) {
            context.startForegroundService(
                Intent(context, XrayVpnService::class.java)
                    .putExtra(EXTRA_LINK, link).putExtra(EXTRA_ID, id).putExtra(EXTRA_NAME, name)
            )
        }

        /** An intent without a link means "disconnect". */
        fun stop(context: Context) {
            context.startService(Intent(context, XrayVpnService::class.java))
        }
    }
}
