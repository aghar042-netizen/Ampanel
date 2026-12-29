package com.stablevpn.app.ui

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.stablevpn.app.PaymentCard
import com.stablevpn.app.Plan

/** Checkout is only reachable by a signed-in user. There is no guest route. */
@Composable
fun CheckoutScreen(
    plan: Plan,
    cards: List<PaymentCard>,
    busy: Boolean,
    onSubmit: (Uri) -> Unit,
    onBack: () -> Unit
) {
    var receipt by remember { mutableStateOf<Uri?>(null) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri -> receipt = uri }

    Column(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        ScreenTitle("ثبت سفارش", "پرداخت کارت‌به‌کارت و بارگذاری تصویر رسید")

        SectionCard {
            Text(plan.title, style = androidx.compose.material3.MaterialTheme.typography.titleMedium, color = Brand.Navy)
            KeyValue("حجم و مدت", "${plan.gb} گیگابایت  •  ${plan.days} روز")
            KeyValue("مبلغ", "${plan.price} تومان")
        }

        SectionCard {
            Text("اطلاعات پرداخت", style = androidx.compose.material3.MaterialTheme.typography.titleMedium, color = Brand.Navy)
            if (cards.isEmpty()) {
                Text("اطلاعات کارت هنوز تنظیم نشده است. با پشتیبانی تماس بگیرید.", color = Brand.Muted)
            } else {
                cards.forEach { card ->
                    KeyValue(card.bank.ifBlank { "کارت" }, "${card.number}\n${card.holder}")
                }
            }
        }

        SectionCard {
            Text("تصویر رسید", style = androidx.compose.material3.MaterialTheme.typography.titleMedium, color = Brand.Navy)
            Text("فقط فایل JPG یا PNG تا ۵ مگابایت پذیرفته می‌شود.", color = Brand.Muted)
            OutlinedButton(onClick = { picker.launch("image/*") }, modifier = Modifier.fillMaxWidth()) {
                Text(if (receipt == null) "انتخاب تصویر رسید" else "تغییر تصویر رسید")
            }
            if (receipt != null) Text("تصویر رسید انتخاب شد.", color = Brand.Success)
        }

        PrimaryButton(
            label = if (busy) "در حال ارسال…" else "ثبت سفارش و ارسال رسید",
            enabled = receipt != null && !busy,
            onClick = { receipt?.let(onSubmit) }
        )
        OutlinedButton(onClick = onBack, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("انصراف") }
    }
}
