package se.energywizard.app.widget

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.action.ActionParameters
import androidx.glance.action.actionStartActivity
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.action.ActionCallback
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.width
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import androidx.glance.unit.ColorProvider
import se.energywizard.app.MainActivity
import se.energywizard.app.data.AppConfigStore
import se.energywizard.app.data.WidgetSummary
import java.util.Locale

class RefreshEnergyWidgetAction : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        WidgetRefreshWorker.enqueueImmediate(context)
    }
}

class EnergyPriceWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val store = AppConfigStore(context)
        val cfg = store.load()
        val summary = store.loadSummary()
        provideContent {
            EnergyPriceWidgetContent(isPaired = cfg.isPaired, summary = summary)
        }
    }
}

@Composable
private fun EnergyPriceWidgetContent(isPaired: Boolean, summary: WidgetSummary?) {
    val bgCanvas = Color(0xFFF4F7FA)
    val bgTray = Color(0xFFE3EEF7)
    val textPrimary = ColorProvider(Color(0xFF142433))
    val textMuted = ColorProvider(Color(0xFF52697D))

    Column(
        modifier = GlanceModifier
            .fillMaxSize()
            .cornerRadius(22.dp)
            .background(bgCanvas)
            .padding(14.dp)
            .clickable(actionStartActivity<MainActivity>())
    ) {
        if (!isPaired || summary == null) {
            Text(
                "EnergyWizard",
                style = TextStyle(color = textPrimary, fontSize = 15.sp, fontWeight = FontWeight.Bold)
            )
            Spacer(modifier = GlanceModifier.height(6.dp))
            Text(
                text = if (!isPaired) "Tryck för att ansluta med QR-kod" else "Hämtar elpris och flöde…",
                style = TextStyle(color = textMuted, fontSize = 12.sp)
            )
            return@Column
        }

        val priceColor = when (summary.price.level) {
            "cheap" -> Color(0xFF1E7A4C)
            "expensive" -> Color(0xFFB91C1C)
            else -> Color(0xFFB45309)
        }
        val priceLabel = summary.price.now?.let {
            String.format(Locale("sv", "SE"), "%.2f %s/kWh", it, summary.unit)
        } ?: "– ${summary.unit}/kWh"
        val levelText = when (summary.price.level) {
            "cheap" -> "Billigt just nu"
            "expensive" -> "Dyrt just nu"
            "normal" -> "Normalt elpris"
            else -> "Elpris nu"
        }

        Row(modifier = GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = GlanceModifier.defaultWeight()) {
                Text(levelText, style = TextStyle(color = textMuted, fontSize = 11.sp, fontWeight = FontWeight.Medium))
                Text(
                    priceLabel,
                    style = TextStyle(color = ColorProvider(priceColor), fontSize = 22.sp, fontWeight = FontWeight.Bold)
                )
            }
            Text(
                text = "Uppdatera",
                style = TextStyle(color = ColorProvider(Color(0xFF1D6FB8)), fontSize = 11.sp, fontWeight = FontWeight.Medium),
                modifier = GlanceModifier
                    .cornerRadius(10.dp)
                    .background(bgTray)
                    .padding(horizontal = 10.dp, vertical = 6.dp)
                    .clickable(actionRunCallback<RefreshEnergyWidgetAction>())
            )
        }

        Spacer(modifier = GlanceModifier.height(10.dp))

        Row(
            modifier = GlanceModifier
                .fillMaxWidth()
                .cornerRadius(14.dp)
                .background(bgTray)
                .padding(horizontal = 10.dp, vertical = 8.dp)
        ) {
            FlowCell("Sol", formatWatts(summary.flow.solarW), GlanceModifier.defaultWeight())
            Spacer(modifier = GlanceModifier.width(6.dp))
            FlowCell("Hus", formatWatts(summary.flow.houseW), GlanceModifier.defaultWeight())
            Spacer(modifier = GlanceModifier.width(6.dp))
            FlowCell("Nät", formatWatts(summary.flow.gridW), GlanceModifier.defaultWeight())
            summary.flow.batterySoc?.let { soc ->
                Spacer(modifier = GlanceModifier.width(6.dp))
                FlowCell("Batt", "$soc %", GlanceModifier.defaultWeight())
            }
        }

        summary.savings?.let { sav ->
            val parts = buildList {
                sav.todayKr?.let { add("Idag ${String.format(Locale("sv", "SE"), "%.0f", it)} ${summary.unit}") }
                sav.monthKr?.let { add("Mån ${String.format(Locale("sv", "SE"), "%.0f", it)} ${summary.unit}") }
            }
            if (parts.isNotEmpty()) {
                Spacer(modifier = GlanceModifier.height(8.dp))
                Text(
                    "Sparat · ${parts.joinToString(" · ")}",
                    style = TextStyle(color = ColorProvider(Color(0xFF1E7A4C)), fontSize = 11.sp, fontWeight = FontWeight.Medium)
                )
            }
        }
    }
}

@Composable
private fun FlowCell(label: String, value: String, modifier: GlanceModifier) {
    Column(modifier = modifier) {
        Text(label, style = TextStyle(color = ColorProvider(Color(0xFF52697D)), fontSize = 10.sp))
        Text(value, style = TextStyle(color = ColorProvider(Color(0xFF142433)), fontSize = 12.sp, fontWeight = FontWeight.Bold))
    }
}

private fun formatWatts(watts: Int?): String {
    if (watts == null) return "–"
    return if (kotlin.math.abs(watts) >= 1000) String.format(Locale("sv", "SE"), "%.1f kW", watts / 1000.0) else "$watts W"
}

class EnergyPriceWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = EnergyPriceWidget()
}
