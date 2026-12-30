package com.stablevpn.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.google.gson.JsonParser
import com.stablevpn.app.CustomerOrder
import com.stablevpn.app.Load

@Composable
fun OrdersScreen(orders: Load<List<CustomerOrder>>, onRetry: () -> Unit) {
    Column(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        ScreenTitle("سفارش‌های من", "وضعیت بررسی و فعال‌سازی هر سفارش")
        LoadContent(
            state = orders,
            onRetry = onRetry,
            isEmpty = { it.isEmpty() },
            emptyContent = { EmptyBlock("سفارشی ثبت نشده است", "سفارش‌های شما پس از ثبت اینجا نمایش داده می‌شوند.") }
        ) { list ->
            list.forEach { order -> OrderCard(order) }
        }
    }
}

@Composable
private fun OrderCard(order: CustomerOrder) {
    SectionCard {
        Text("سفارش #${order.id}", style = MaterialTheme.typography.titleMedium, color = Brand.Navy)
        KeyValue("وضعیت", orderStatusLabel(order.status))
        KeyValue("پلن", planTitle(order.plan))
        KeyValue("مبلغ", "${order.amount} تومان")
        if (!order.note.isNullOrBlank()) {
            Text(order.note.orEmpty(), color = Color(0xFF5B6B82))
        }
    }
}

private fun orderStatusLabel(value: String): String = when (value.lowercase()) {
    "pending" -> "در انتظار بررسی"
    "provisioning" -> "در حال فعال‌سازی"
    "approved" -> "تأیید و فعال شده"
    "rejected" -> "رد شده"
    "failed" -> "نیازمند بررسی مجدد"
    else -> value.ifBlank { "نامشخص" }
}

/** Some orders store the plan as JSON. Show its title rather than the raw text. */
private fun planTitle(value: String): String {
    val trimmed = value.trim()
    if (!trimmed.startsWith("{")) return trimmed.ifBlank { "نامشخص" }
    return try {
        JsonParser.parseString(trimmed).asJsonObject.get("title")?.asString?.takeIf { it.isNotBlank() } ?: "نامشخص"
    } catch (_: Exception) {
        "نامشخص"
    }
}
