package com.stablevpn.app.ui.home

import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalIconButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import com.stablevpn.app.servers.ServerNode
import com.stablevpn.app.servers.ServersUi
import com.stablevpn.app.ui.Brand
import com.stablevpn.app.ui.EmptyBlock
import com.stablevpn.app.ui.PrimaryButton
import com.stablevpn.app.ui.ScreenTitle

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun VpnHomeScreen(
    ui: ServersUi,
    onFilter: (String?) -> Unit,
    onSelect: (String) -> Unit,
    onAddText: (String) -> Unit,
    onRefresh: () -> Unit,
    onTestPings: () -> Unit,
    onToggleConnection: () -> Unit,
    onNotice: (String) -> Unit
) {
    val context = LocalContext.current
    var showAddSheet by remember { mutableStateOf(false) }
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val servers = ui.visibleServers.sortedWith(
        compareBy<ServerNode> { server ->
            val ms = ui.pings[server.id]
            when {
                ms != null -> ms
                ui.pings.containsKey(server.id) -> Int.MAX_VALUE - 1
                else -> Int.MAX_VALUE
            }
        }.thenBy { it.name }
    )

    LazyColumn(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 18.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
        contentPadding = androidx.compose.foundation.layout.PaddingValues(vertical = 14.dp)
    ) {
        item {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                LazyRow(
                    modifier = Modifier.weight(1f),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    item {
                        FilterChip(
                            selected = ui.filterSourceId == null,
                            onClick = { onFilter(null) },
                            label = { Text("همه") }
                        )
                    }
                    items(ui.sources) { source ->
                        FilterChip(
                            selected = ui.filterSourceId == source.id,
                            onClick = { onFilter(source.id) },
                            label = { Text(source.title, maxLines = 1) }
                        )
                    }
                }
                FilledTonalIconButton(onClick = { showAddSheet = true }) {
                    Icon(Icons.Filled.Add, contentDescription = "افزودن اشتراک")
                }
            }
        }

        item {
            Column(
                modifier = Modifier.fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                Spacer(Modifier.height(4.dp))
                ConnectButton(state = ui.connection, onClick = onToggleConnection)
                val selected = ui.selectedServer
                Text(
                    text = when {
                        selected != null -> selected.name
                        ui.sources.isEmpty() -> "برای شروع، یک اشتراک اضافه کنید."
                        else -> "یک سرور از فهرست زیر انتخاب کنید."
                    },
                    style = MaterialTheme.typography.titleSmall,
                    color = Brand.Navy
                )
            }
        }

        item {
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedButton(
                    onClick = onTestPings,
                    enabled = ui.visibleServers.isNotEmpty() && !ui.testing,
                    modifier = Modifier.weight(1f)
                ) { Text(if (ui.testing) "در حال تست…" else "تست پینگ") }
                OutlinedButton(
                    onClick = onRefresh,
                    enabled = ui.hasUrlSource && !ui.updating,
                    modifier = Modifier.weight(1f)
                ) { Text(if (ui.updating) "در حال بروزرسانی…" else "به‌روزرسانی اشتراک") }
            }
        }

        if (ui.sources.isEmpty()) {
            item {
                EmptyBlock(
                    title = "اشتراکی وجود ندارد",
                    body = "با دکمه‌ی + بالا، اشتراک را اسکن کنید یا از کلیپ‌بورد وارد کنید."
                )
            }
        } else if (servers.isEmpty()) {
            item { EmptyBlock(title = "سروری در این گروه نیست", body = "گروه دیگری را انتخاب کنید یا اشتراک جدید اضافه کنید.") }
        }

        items(servers, key = { it.id }) { server ->
            ServerCard(
                server = server,
                pingMs = ui.pings[server.id],
                tested = ui.pings.containsKey(server.id),
                selected = ui.selectedServerId == server.id,
                onSelect = { onSelect(server.id) }
            )
        }
    }

    if (showAddSheet) {
        ModalBottomSheet(
            onDismissRequest = { showAddSheet = false },
            sheetState = sheetState
        ) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Text("افزودن اشتراک", style = MaterialTheme.typography.titleLarge, color = Brand.Navy)
                Text("یکی از دو روش را انتخاب کنید.", color = Brand.Muted)
                PrimaryButton("اسکن QR") {
                    showAddSheet = false
                    scanQr(context, onAddText, onNotice)
                }
                OutlinedButton(
                    onClick = {
                        showAddSheet = false
                        val text = readClipboard(context)
                        if (text.isNullOrBlank()) onNotice("کلیپ‌بورد خالی است یا متنی ندارد.")
                        else onAddText(text)
                    },
                    modifier = Modifier.fillMaxWidth()
                ) { Text("وارد کردن از کلیپ‌بورد") }
                Spacer(Modifier.height(12.dp))
            }
        }
    }
}

private fun readClipboard(context: Context): String? {
    val manager = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager ?: return null
    val clip = manager.primaryClip ?: return null
    if (clip.itemCount == 0) return null
    return clip.getItemAt(0).coerceToText(context)?.toString()
}

/** Google Code Scanner: no camera permission is needed, the scanner runs in a system UI. */
private fun scanQr(context: Context, onText: (String) -> Unit, onNotice: (String) -> Unit) {
    GmsBarcodeScanning.getClient(context)
        .startScan()
        .addOnSuccessListener { barcode ->
            val value = barcode.rawValue
            if (value.isNullOrBlank()) onNotice("کدی در تصویر پیدا نشد.") else onText(value)
        }
        .addOnFailureListener { onNotice("اسکن انجام نشد. دوباره تلاش کنید.") }
}
