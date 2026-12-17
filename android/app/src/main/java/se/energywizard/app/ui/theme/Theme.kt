package se.energywizard.app.ui.theme

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// #957 Nordisk blå, samma token som webbdashboarden: ljust, platt, blå accent.
// Emerald-namnen är primärfärgen (blå). Grönt används bara som status i widgetarna.
object EwColors {
    val Canvas = Color(0xFFF4F7FA)
    val Surface = Color(0xFFFFFFFF)
    val SurfaceElevated = Color(0xFFE3EEF7)
    val Hairline = Color(0xFFD6E2EC)
    val Emerald = Color(0xFF1D6FB8)
    val EmeraldInk = Color(0xFFFFFFFF)
    val EmeraldTint = Color(0x1F1D6FB8)
    val Sky = Color(0xFF0F4C81)
    val Amber = Color(0xFFB45309)
    val Coral = Color(0xFFB91C1C)
    val CoralTint = Color(0x1FB91C1C)
    val TextPrimary = Color(0xFF142433)
    val TextSecondary = Color(0xFF52697D)
    val TextMuted = Color(0xFF7A90A4)
}

private val EwLightColorScheme = lightColorScheme(
    primary = EwColors.Emerald,
    onPrimary = EwColors.EmeraldInk,
    primaryContainer = EwColors.EmeraldTint,
    onPrimaryContainer = Color(0xFF0F4C81),
    secondary = EwColors.Sky,
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = EwColors.SurfaceElevated,
    onSecondaryContainer = EwColors.TextPrimary,
    background = EwColors.Canvas,
    onBackground = EwColors.TextPrimary,
    surface = EwColors.Surface,
    onSurface = EwColors.TextPrimary,
    surfaceVariant = EwColors.SurfaceElevated,
    onSurfaceVariant = EwColors.TextSecondary,
    outline = EwColors.Hairline,
    outlineVariant = EwColors.Hairline,
    error = EwColors.Coral,
    onError = Color(0xFFFFFFFF),
    errorContainer = EwColors.CoralTint,
    onErrorContainer = Color(0xFFFECACA),
)

private val EwTypography = Typography(
    headlineMedium = TextStyle(
        fontWeight = FontWeight.Bold,
        fontSize = 26.sp,
        lineHeight = 32.sp,
        letterSpacing = (-0.4).sp,
    ),
    headlineSmall = TextStyle(
        fontWeight = FontWeight.Bold,
        fontSize = 22.sp,
        lineHeight = 28.sp,
        letterSpacing = (-0.25).sp,
    ),
    titleLarge = TextStyle(
        fontWeight = FontWeight.SemiBold,
        fontSize = 18.sp,
        lineHeight = 24.sp,
        letterSpacing = (-0.1).sp,
    ),
    titleMedium = TextStyle(
        fontWeight = FontWeight.SemiBold,
        fontSize = 16.sp,
        lineHeight = 22.sp,
    ),
    titleSmall = TextStyle(
        fontWeight = FontWeight.SemiBold,
        fontSize = 14.sp,
        lineHeight = 20.sp,
    ),
    bodyLarge = TextStyle(
        fontWeight = FontWeight.Normal,
        fontSize = 15.sp,
        lineHeight = 22.sp,
        letterSpacing = 0.1.sp,
    ),
    bodyMedium = TextStyle(
        fontWeight = FontWeight.Normal,
        fontSize = 14.sp,
        lineHeight = 20.sp,
        letterSpacing = 0.1.sp,
    ),
    bodySmall = TextStyle(
        fontWeight = FontWeight.Normal,
        fontSize = 12.sp,
        lineHeight = 17.sp,
        letterSpacing = 0.15.sp,
    ),
    labelLarge = TextStyle(
        fontWeight = FontWeight.SemiBold,
        fontSize = 14.sp,
        lineHeight = 20.sp,
    ),
    labelMedium = TextStyle(
        fontWeight = FontWeight.Medium,
        fontSize = 12.sp,
        lineHeight = 16.sp,
    ),
)

private val EwShapes = Shapes(
    small = RoundedCornerShape(10.dp),
    medium = RoundedCornerShape(14.dp),
    large = RoundedCornerShape(18.dp),
    extraLarge = RoundedCornerShape(24.dp),
)

@Composable
fun EnergyWizardTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = EwLightColorScheme,
        typography = EwTypography,
        shapes = EwShapes,
        content = content,
    )
}
