package com.stablevpn.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.unit.dp
import com.stablevpn.app.Load
import com.stablevpn.app.Subscription
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun ServiceScreen(
    service: Load<Subscription?>,
    onRenew: () -> Unit,
    onBuy: () -> Unit,
    onRetry: () -> Unit,
    onNotice: (String) -> Unit
) {
    val clipboard = LocalClipboardManager.current
    Column(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        ScreenTitle("سرویس من", "وضعیت اشتراک، حجم مصرفی و لینک اتصال")
        LoadContent(
            state = service,
            onRetry = onRetry,
            isEmpty = { it == null },
            emptyContent = {
                EmptyBlock(
                    title = "سرویس فعالی ندارید",
                    body = "پس از خرید و تأیید سفارش، سرویس شما اینجا نمایش داده می‌شود.",
                    actionLabel = "مشاهده پلن‌ها",
                    onAction = onBuy
                )
            }
        ) { sub ->
            if (sub == null) return@LoadContent
            SectionCard {
                Text("اشتراک", style = MaterialTheme.typography.titleMedium, color = Brand.Navy)
                KeyValue("وضعیت", statusLabel(sub.status))
                KeyValue("حجم کل", "%.2f گیگابایت".format(Locale.US, sub.volume))
                KeyValue("مصرف‌شده", sub.used?.let { "%.2f گیگابایت".format(Locale.US, it) } ?: "در دسترس نیست")
                KeyValue("انقضا", formatExpiry(sub.expiry))
            }
            SectionCard {
                Text("لینک اتصال", style = MaterialTheme.typography.titleMedium, color = Brand.Navy)
                if (sub.link.isBlank()) {
                    Text("لینک اشتراک هنوز ساخته نشده است.", color = Brand.Muted)
                } else {
                    OutlinedButton(
                        onClick = {
                            clipboard.setText(AnnotatedString(sub.link))
                            onNotice("لینک اشتراک کپی شد.")
                        },
                        modifier = Modifier.fillMaxWidth()
                    ) { Text("کپی لینک اشتراک") }
                }
            }
            PrimaryButton("تمدید اشتراک", onClick = onRenew)
        }
    }
}

private fun statusLabel(value: String): String = when (value.lowercase()) {
    "active" -> "فعال"
    "expired" -> "منقضی شده"
    else -> value.ifBlank { "نامشخص" }
}

private fun formatExpiry(value: Long): String {
    if (value <= 0) return "نامشخص"
    val millis = if (value < 10_000_000_000L) value * 1000 else value
    return SimpleDateFormat("yyyy/MM/dd HH:mm", Locale.getDefault()).format(Date(millis))
}
