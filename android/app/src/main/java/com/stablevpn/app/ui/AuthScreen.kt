package com.stablevpn.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp

/** Sign-in and registration use the StableVPN service endpoint configured by the app. */
@Composable
fun AuthScreen(
    pendingPlanTitle: String?,
    busy: Boolean,
    onSubmit: (username: String, password: String, register: Boolean) -> Unit,
    onBack: () -> Unit
) {
    var username by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var register by remember { mutableStateOf(false) }

    val formValid = username.trim().length in 3..32 && password.length in 8..128

    Column(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        ScreenTitle(
            if (register) "ساخت حساب کاربری" else "ورود به حساب",
            if (pendingPlanTitle != null) "پس از ورود، پلن «$pendingPlanTitle» یا پلن تمدید حساب خود را انتخاب کنید."
            else "برای خرید، تمدید و مشاهده سرویس، وارد حساب شوید."
        )

        SectionCard {
            OutlinedTextField(
                value = username,
                onValueChange = { username = it },
                label = { Text("نام کاربری") },
                supportingText = { Text("۳ تا ۳۲ نویسه") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
            OutlinedTextField(
                value = password,
                onValueChange = { password = it },
                label = { Text("رمز عبور") },
                supportingText = { Text("حداقل ۸ نویسه") },
                visualTransformation = PasswordVisualTransformation(),
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
            PrimaryButton(
                label = when {
                    busy -> "لطفاً صبر کنید…"
                    register -> "ثبت‌نام"
                    else -> "ورود"
                },
                enabled = formValid && !busy,
                onClick = { onSubmit(username.trim(), password, register) }
            )
            OutlinedButton(onClick = { register = !register }, modifier = Modifier.fillMaxWidth()) {
                Text(if (register) "قبلاً حساب دارم؛ ورود" else "حساب ندارم؛ ثبت‌نام")
            }
        }

        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("بازگشت") }
    }
}