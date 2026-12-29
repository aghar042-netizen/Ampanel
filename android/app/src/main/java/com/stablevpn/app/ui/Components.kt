package com.stablevpn.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.stablevpn.app.Load

/** White rounded card with a soft shadow, used for every content block. */
@Composable
fun SectionCard(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Card(
        modifier = modifier.fillMaxWidth(),
        shape = MaterialTheme.shapes.medium,
        colors = CardDefaults.cardColors(containerColor = Color.White),
        elevation = CardDefaults.cardElevation(defaultElevation = 2.dp)
    ) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
            content = content
        )
    }
}

@Composable
fun ScreenTitle(title: String, subtitle: String? = null) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(title, style = MaterialTheme.typography.headlineSmall, color = Brand.Navy)
        if (!subtitle.isNullOrBlank()) {
            Text(subtitle, style = MaterialTheme.typography.bodyMedium, color = Brand.Muted)
        }
    }
}

@Composable
fun LoadingBlock(text: String = "در حال دریافت اطلاعات…") {
    Column(
        modifier = Modifier.fillMaxWidth().padding(vertical = 32.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        CircularProgressIndicator(color = Brand.Electric)
        Text(text, color = Brand.Muted)
    }
}

@Composable
fun ErrorBlock(message: String, onRetry: (() -> Unit)?) {
    SectionCard {
        Text("اطلاعات دریافت نشد", style = MaterialTheme.typography.titleMedium, color = Brand.Danger)
        Text(message, color = Brand.Muted)
        if (onRetry != null) {
            OutlinedButton(onClick = onRetry, modifier = Modifier.fillMaxWidth()) { Text("تلاش مجدد") }
        }
    }
}

@Composable
fun EmptyBlock(title: String, body: String, actionLabel: String? = null, onAction: (() -> Unit)? = null) {
    SectionCard {
        Text(title, style = MaterialTheme.typography.titleMedium, color = Brand.Navy)
        Text(body, color = Brand.Muted)
        if (actionLabel != null && onAction != null) {
            Button(onClick = onAction, modifier = Modifier.fillMaxWidth()) { Text(actionLabel) }
        }
    }
}

/** Shown in place of private content for guests. It offers sign-in and never a guest checkout. */
@Composable
fun LoginRequiredBlock(title: String, onSignIn: () -> Unit) {
    EmptyBlock(
        title = title,
        body = "برای دسترسی به این بخش ابتدا وارد حساب شوید یا ثبت‌نام کنید.",
        actionLabel = "ورود یا ثبت‌نام",
        onAction = onSignIn
    )
}

@Composable
fun PrimaryButton(label: String, enabled: Boolean = true, onClick: () -> Unit) {
    Button(onClick = onClick, enabled = enabled, modifier = Modifier.fillMaxWidth()) { Text(label) }
}

@Composable
fun KeyValue(label: String, value: String) {
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text(label, style = MaterialTheme.typography.bodySmall, color = Brand.Muted)
        Text(value, style = MaterialTheme.typography.bodyLarge, color = Brand.Navy)
    }
}

/** Renders any Load state with a single consistent loading, error and empty treatment. */
@Composable
fun <T> LoadContent(
    state: Load<T>,
    onRetry: (() -> Unit)?,
    isEmpty: (T) -> Boolean,
    emptyContent: @Composable () -> Unit,
    content: @Composable (T) -> Unit
) {
    when (state) {
        is Load.Idle, is Load.Loading -> LoadingBlock()
        is Load.Failed -> ErrorBlock(state.message, onRetry)
        is Load.Ready<T> -> if (isEmpty(state.value)) emptyContent() else content(state.value)
    }
}

@Composable
fun FullScreenCentered(content: @Composable () -> Unit) {
    Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { content() }
}
