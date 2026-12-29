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
import androidx.compose.ui.unit.dp

@Composable
fun AccountScreen(
    loggedIn: Boolean,
    serverUrl: String,
    busy: Boolean,
    onSignIn: () -> Unit,
    onLogout: () -> Unit
) {
    Column(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        ScreenTitle("حساب کاربری", "مدیریت ورود، خروج و اطلاعات سرور")
        if (!loggedIn) {
            LoginRequiredBlock(title = "حساب کاربری ندارید؟", onSignIn = onSignIn)
            return@Column
        }
        SectionCard {
            Text("وضعیت", style = MaterialTheme.typography.titleMedium, color = Brand.Navy)
            KeyValue("ورود", "حساب شما فعال است")
            KeyValue("سرور", serverUrl.ifBlank { "تنظیم نشده" })
        }
        SectionCard {
            Text("کیف پول", style = MaterialTheme.typography.titleMedium, color = Brand.Navy)
            Text(
                "کیف پول و مانده حساب در این نسخه پشتیبانی نمی‌شود، چون API مربوط به آن در سرور وجود ندارد.",
                color = Brand.Muted
            )
        }
        OutlinedButton(onClick = onLogout, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
            Text("خروج از حساب")
        }
    }
}
