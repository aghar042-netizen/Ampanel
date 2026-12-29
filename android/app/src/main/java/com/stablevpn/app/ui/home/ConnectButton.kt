package com.stablevpn.app.ui.home

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.PowerSettingsNew
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.compositeOver
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.unit.dp
import com.stablevpn.app.servers.ConnectionState
import com.stablevpn.app.ui.Brand

/**
 * The main connect control. Idle: a steady electric gradient. Connecting: a sky ring sweeps around and
 * a soft halo pulses. Connected: a green glow breathes slowly. Colors cross-fade between states.
 */
@Composable
fun ConnectButton(state: ConnectionState, onClick: () -> Unit) {
    val transition = rememberInfiniteTransition(label = "connect")
    val pulse by transition.animateFloat(
        initialValue = 1f,
        targetValue = 1.32f,
        animationSpec = infiniteRepeatable(tween(1400, easing = FastOutSlowInEasing), RepeatMode.Restart),
        label = "pulse"
    )
    val sweep by transition.animateFloat(
        initialValue = 0f,
        targetValue = 360f,
        animationSpec = infiniteRepeatable(tween(1100, easing = LinearEasing), RepeatMode.Restart),
        label = "sweep"
    )

    val accent by animateColorAsState(
        targetValue = when (state) {
            ConnectionState.DISCONNECTED -> Brand.Electric
            ConnectionState.CONNECTING -> Brand.Sky
            ConnectionState.CONNECTED -> Brand.Success
        },
        animationSpec = tween(500),
        label = "accent"
    )

    val label = when (state) {
        ConnectionState.DISCONNECTED -> "اتصال"
        ConnectionState.CONNECTING -> "در حال اتصال"
        ConnectionState.CONNECTED -> "متصل"
    }

    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(modifier = Modifier.size(220.dp), contentAlignment = Alignment.Center) {
            if (state != ConnectionState.DISCONNECTED) {
                Box(
                    modifier = Modifier
                        .size(168.dp)
                        .graphicsLayer {
                            scaleX = pulse
                            scaleY = pulse
                            alpha = (2f - pulse) * 0.35f
                        }
                        .background(accent, CircleShape)
                )
            }
            if (state == ConnectionState.CONNECTING) {
                Canvas(modifier = Modifier.size(184.dp).rotate(sweep)) {
                    drawArc(
                        color = accent,
                        startAngle = 0f,
                        sweepAngle = 110f,
                        useCenter = false,
                        topLeft = Offset(4.dp.toPx(), 4.dp.toPx()),
                        size = Size(size.width - 8.dp.toPx(), size.height - 8.dp.toPx()),
                        style = Stroke(width = 6.dp.toPx(), cap = StrokeCap.Round)
                    )
                }
            }
            Box(
                modifier = Modifier
                    .size(150.dp)
                    .shadow(elevation = 14.dp, shape = CircleShape, ambientColor = accent, spotColor = accent)
                    .clip(CircleShape)
                    .background(Brush.radialGradient(listOf(accent.copy(alpha = 0.85f).compositeOver(Color.White), accent)))
                    .clickable(onClick = onClick),
                contentAlignment = Alignment.Center
            ) {
                Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Icon(Icons.Filled.PowerSettingsNew, contentDescription = label, tint = Color.White, modifier = Modifier.size(42.dp))
                    Text(label, color = Color.White, style = MaterialTheme.typography.titleSmall)
                }
            }
        }
    }
}
