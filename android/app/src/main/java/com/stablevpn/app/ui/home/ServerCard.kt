package com.stablevpn.app.ui.home

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.stablevpn.app.servers.ServerNode
import com.stablevpn.app.ui.Brand

@Composable
fun ServerCard(server: ServerNode, pingMs: Int?, tested: Boolean, selected: Boolean, onSelect: () -> Unit) {
    Card(
        onClick = onSelect,
        modifier = Modifier.fillMaxWidth(),
        shape = MaterialTheme.shapes.medium,
        colors = CardDefaults.cardColors(containerColor = Color.White),
        elevation = CardDefaults.cardElevation(defaultElevation = if (selected) 4.dp else 1.dp),
        border = if (selected) BorderStroke(2.dp, Brand.Electric) else null
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            RadioButton(selected = selected, onClick = onSelect)
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(server.name, style = MaterialTheme.typography.titleSmall, color = Brand.Navy)
                Text(
                    "${server.protocol.uppercase()}  •  ${server.host}:${server.port}",
                    style = MaterialTheme.typography.bodySmall,
                    color = Brand.Muted
                )
            }
            PingBadge(pingMs = pingMs, tested = tested)
        }
    }
}

@Composable
private fun PingBadge(pingMs: Int?, tested: Boolean) {
    val (text, color) = when {
        !tested -> "—" to Brand.Muted
        pingMs == null -> "تایم‌اوت" to Brand.Danger
        pingMs < 150 -> "$pingMs ms" to Brand.Success
        pingMs < 300 -> "$pingMs ms" to Color(0xFFB7791F)
        else -> "$pingMs ms" to Brand.Danger
    }
    Text(text, style = MaterialTheme.typography.labelLarge, color = color, modifier = Modifier.width(72.dp))
}
