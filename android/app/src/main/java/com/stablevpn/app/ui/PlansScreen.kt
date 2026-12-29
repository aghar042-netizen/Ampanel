package com.stablevpn.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.stablevpn.app.Load
import com.stablevpn.app.Plan

@Composable
fun PlansScreen(
    plans: Load<List<Plan>>,
    loggedIn: Boolean,
    serverConfigured: Boolean,
    onBuy: (Plan) -> Unit,
    onRetry: () -> Unit
) {
    Column(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        ScreenTitle("پلن‌ها", "قیمت‌ها عمومی است. برای خرید، ورود یا ثبت‌نام لازم است.")
        if (!serverConfigured) {
            EmptyBlock("سرور تنظیم نشده", "ابتدا از بخش ورود، آدرس سرور را وارد کنید.")
            return@Column
        }
        LoadContent(
            state = plans,
            onRetry = onRetry,
            isEmpty = { it.isEmpty() },
            emptyContent = { EmptyBlock("پلنی برای نمایش نیست", "در حال حاضر پلن فعالی ثبت نشده است.") }
        ) { list ->
            list.forEach { plan ->
                PlanCard(plan = plan, loggedIn = loggedIn, onBuy = { onBuy(plan) })
            }
        }
    }
}

@Composable
private fun PlanCard(plan: Plan, loggedIn: Boolean, onBuy: () -> Unit) {
    SectionCard {
        Text(plan.title, style = MaterialTheme.typography.titleMedium, color = Brand.Navy)
        if (plan.description.isNotBlank()) {
            Text(plan.description, color = Brand.Muted)
        }
        Text("حجم: ${plan.gb} گیگابایت  •  مدت: ${plan.days} روز", color = Brand.Navy)
        Text("${plan.price} تومان", style = MaterialTheme.typography.titleLarge, color = Brand.Electric)
        PrimaryButton(if (loggedIn) "خرید این پلن" else "ورود و خرید", onClick = onBuy)
    }
}
