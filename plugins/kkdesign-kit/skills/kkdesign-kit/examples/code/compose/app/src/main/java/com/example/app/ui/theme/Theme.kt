package com.example.app.ui.theme

import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

private val LightColors = lightColorScheme(
    primary = BrandPrimary,
    surface = Color(0xFFFFFFFF),
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFF5B8DEF),
    surface = Color(0xFF181818),   // drift: DS dark surface is #111111
)

object Spacing {
    val space2 = 8.dp
    val space4 = 16.dp
}
