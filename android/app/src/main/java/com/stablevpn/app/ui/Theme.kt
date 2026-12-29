package com.stablevpn.app.ui

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

object Brand {
    val Navy = Color(0xFF0B1F3A)
    val Electric = Color(0xFF1D6BFF)
    val Sky = Color(0xFF38BDF8)
    val SkyTint = Color(0xFFE6F4FF)
    val Background = Color(0xFFF5FAFF)
    val Muted = Color(0xFF5B6B82)
    val Danger = Color(0xFFD93025)
    val Success = Color(0xFF0E9F6E)
}

private val StableShapes = Shapes(
    small = RoundedCornerShape(12.dp),
    medium = RoundedCornerShape(18.dp),
    large = RoundedCornerShape(24.dp)
)

@Composable
fun StableVpnTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = lightColorScheme(
            primary = Brand.Electric,
            onPrimary = Color.White,
            primaryContainer = Brand.SkyTint,
            onPrimaryContainer = Brand.Navy,
            secondary = Brand.Sky,
            onSecondary = Brand.Navy,
            background = Brand.Background,
            onBackground = Brand.Navy,
            surface = Color.White,
            onSurface = Brand.Navy,
            surfaceVariant = Brand.SkyTint,
            onSurfaceVariant = Brand.Muted,
            error = Brand.Danger
        ),
        shapes = StableShapes,
        content = content
    )
}
