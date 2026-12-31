package com.stablevpn.app.ui

import android.app.Activity
import android.net.VpnService
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.ui.platform.LocalContext
import com.stablevpn.app.Load
import com.stablevpn.app.servers.ConnectionState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.ShoppingCart
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.stablevpn.app.Plan
import com.stablevpn.app.StableVpnViewModel
import com.stablevpn.app.servers.ServersViewModel
import com.stablevpn.app.ui.home.VpnHomeScreen

enum class AppTab(val label: String, val icon: ImageVector, val needsLogin: Boolean) {
    HOME("خانه", Icons.Filled.Home, false),
    PLANS("پلن‌ها", Icons.Filled.ShoppingCart, false),
    SERVICE("سرویس من", Icons.Filled.CheckCircle, true),
    ORDERS("سفارش‌ها", Icons.AutoMirrored.Filled.List, true),
    ACCOUNT("حساب", Icons.Filled.Person, true)
}

@Composable
fun StableVpnRoot(vm: StableVpnViewModel = viewModel(), servers: ServersViewModel = viewModel()) {
    val ui by vm.ui.collectAsState()
    val serversUi by servers.ui.collectAsState()
    var tab by remember { mutableStateOf(AppTab.HOME) }
    var showAuth by remember { mutableStateOf(false) }
    var checkoutPlan by remember { mutableStateOf<Plan?>(null) }
    var pendingPingPermission by remember { mutableStateOf(false) }
    val snackbar = remember { SnackbarHostState() }

    LaunchedEffect(ui.notice) {
        val message = ui.notice ?: return@LaunchedEffect
        snackbar.showSnackbar(message)
        vm.clearNotice()
    }
    LaunchedEffect(serversUi.notice) {
        val message = serversUi.notice ?: return@LaunchedEffect
        snackbar.showSnackbar(message)
        servers.clearNotice()
    }

    val context = LocalContext.current
    val vpnPermission = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            if (pendingPingPermission) servers.testPings() else servers.toggleConnection()
        } else servers.postNotice("برای تست تأخیر واقعی، اجازه VPN لازم است.")
        pendingPingPermission = false
    }
    val purchasedLink = (ui.service as? Load.Ready)?.value?.link
    LaunchedEffect(purchasedLink) {
        if (!purchasedLink.isNullOrBlank()) servers.addPurchased(purchasedLink)
    }

    val overlayOpen = showAuth || checkoutPlan != null

    LaunchedEffect(tab, checkoutPlan) {
        if (ui.loggedIn) vm.refreshPrivate() else if (tab == AppTab.PLANS) vm.refreshPlans()
    }

    BackHandler(enabled = overlayOpen) {
        if (checkoutPlan != null) {
            vm.cancelCheckout()
            checkoutPlan = null
        } else {
            vm.takePendingPlan()
            showAuth = false
        }
    }

    fun buy(plan: Plan) {
        if (ui.loggedIn) {
            vm.beginCheckout(plan)
            checkoutPlan = plan
        } else {
            vm.rememberPendingPlan(plan)
            showAuth = true
        }
    }

    Scaffold(
        containerColor = Brand.Background,
        snackbarHost = { SnackbarHost(snackbar) },
        bottomBar = {
            if (!overlayOpen) {
                NavigationBar(containerColor = Color.White) {
                    AppTab.entries.forEach { item ->
                        NavigationBarItem(
                            selected = tab == item,
                            onClick = { tab = item },
                            icon = { Icon(item.icon, contentDescription = item.label) },
                            label = { Text(item.label) }
                        )
                    }
                }
            }
        }
    ) { padding ->
        Box(Modifier.fillMaxSize().padding(padding)) {
            val plan = checkoutPlan
            when {
                plan != null && ui.loggedIn -> CheckoutScreen(
                    plan = plan,
                    cards = ui.cards,
                    busy = ui.busy,
                    onSubmit = { uri ->
                        vm.submitOrder(plan, uri) {
                            checkoutPlan = null
                            tab = AppTab.ORDERS
                        }
                    },
                    onBack = {
                        vm.cancelCheckout()
                        checkoutPlan = null
                    }
                )

                showAuth -> AuthScreen(
                    pendingPlanTitle = vm.pendingPlanPreview()?.title,
                    busy = ui.busy,
                    onSubmit = { username, password, register ->
                        vm.authenticate(username, password, register) {
                            showAuth = false
                            // Plans differ per account, so let the user pick from the reloaded list.
                            if (vm.takePendingPlan() != null) tab = AppTab.PLANS
                        }
                    },
                    onBack = {
                        vm.takePendingPlan()
                        showAuth = false
                    }
                )

                else -> when (tab) {
                    AppTab.HOME -> VpnHomeScreen(
                        ui = serversUi,
                        onFilter = { servers.setFilter(it) },
                        onSelect = { servers.selectServer(it) },
                        onAddText = { servers.addFromText(it) },
                        onRefresh = { servers.refreshSubscriptions() },
                        onTestPings = {
                            if (serversUi.connection != ConnectionState.DISCONNECTED) {
                                servers.postNotice("برای تست تأخیر واقعی، ابتدا اتصال VPN را قطع کنید.")
                            } else {
                                val consent = VpnService.prepare(context)
                                if (consent != null) {
                                    pendingPingPermission = true
                                    vpnPermission.launch(consent)
                                } else servers.testPings()
                            }
                        },
                        onToggleConnection = {
                            val consent = if (serversUi.connection == ConnectionState.DISCONNECTED) VpnService.prepare(context) else null
                            if (consent != null) vpnPermission.launch(consent) else servers.toggleConnection()
                        },
                        onNotice = { servers.postNotice(it) }
                    )

                    AppTab.PLANS -> PlansScreen(
                        plans = ui.plans,
                        loggedIn = ui.loggedIn,
                        serverConfigured = ui.serverUrl.isNotBlank(),
                        onBuy = { selected -> buy(selected) },
                        onRetry = { vm.refreshPlans() }
                    )

                    AppTab.SERVICE -> GatedPage(
                        title = "سرویس من",
                        loggedIn = ui.loggedIn,
                        onSignIn = { showAuth = true }
                    ) {
                        ServiceScreen(
                            service = ui.service,
                            onRenew = { tab = AppTab.PLANS },
                            onBuy = { tab = AppTab.PLANS },
                            onRetry = { vm.refreshPrivate() },
                            onNotice = { message -> vm.postNotice(message) }
                        )
                    }

                    AppTab.ORDERS -> GatedPage(
                        title = "سفارش‌های من",
                        loggedIn = ui.loggedIn,
                        onSignIn = { showAuth = true }
                    ) {
                        OrdersScreen(orders = ui.orders, onRetry = { vm.refreshPrivate() })
                    }

                    AppTab.ACCOUNT -> AccountScreen(
                        loggedIn = ui.loggedIn,
                        busy = ui.busy,
                        onSignIn = { showAuth = true },
                        onLogout = { vm.logout() }
                    )
                }
            }
        }
    }
}

@Composable
private fun GatedPage(
    title: String,
    loggedIn: Boolean,
    onSignIn: () -> Unit,
    content: @Composable () -> Unit
) {
    if (loggedIn) {
        content()
    } else {
        Column(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            ScreenTitle(title)
            LoginRequiredBlock(title = title, onSignIn = onSignIn)
        }
    }
}