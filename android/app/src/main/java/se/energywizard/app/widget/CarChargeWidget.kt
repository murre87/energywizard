package se.energywizard.app.widget

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.Button
import androidx.glance.ButtonDefaults
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.action.ActionParameters
import androidx.glance.action.actionParametersOf
import androidx.glance.action.actionStartActivity
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.action.ActionCallback
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.appwidget.updateAll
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
import se.energywizard.app.data.ApiResult
import se.energywizard.app.data.AppConfigStore
import se.energywizard.app.data.CarWidgetSummary
import se.energywizard.app.data.EnergyWizardApi
import se.energywizard.app.data.WidgetSummary
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private val PARAM_CAR_ID = ActionParameters.Key<String>("car_id")
private val PARAM_ACTION_KIND = ActionParameters.Key<String>("action_kind")

class CarWidgetActionCallback : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        val carId = parameters[PARAM_CAR_ID] ?: return
        val kind = parameters[PARAM_ACTION_KIND] ?: return
        val store = AppConfigStore(context)
        val cfg = store.load()
        if (!cfg.isPaired) return
        val api = EnergyWizardApi()
        if (api.sendCarAction(cfg, carId, kind) is ApiResult.Success) {
            when (val refreshed = api.fetchWidgetSummary(cfg)) {
                is ApiResult.Success -> {
                    store.saveSummary(refreshed.data)
                    CarChargeWidget().updateAll(context)
                    EnergyPriceWidget().updateAll(context)
                }
                else -> WidgetRefreshWorker.enqueueImmediate(context)
            }
        }
    }
}

class CarChargeWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val store = AppConfigStore(context)
        val cfg = store.load()
        val summary = store.loadSummary()
        val car = summary?.cars?.firstOrNull { it.id == cfg.selectedCarId } ?: summary?.cars?.firstOrNull()
        provideContent { CarChargeWidgetContent(isPaired = cfg.isPaired, summary = summary, car = car) }
    }
}

@Composable
private fun CarChargeWidgetContent(isPaired: Boolean, summary: WidgetSummary?, car: CarWidgetSummary?) {
    val bgCanvas = Color(0xFFF4F7FA)
    val bgButtonSecondary = Color(0xFFE3EEF7)
    val primary = Color(0xFF1D6FB8)
    val primaryInk = Color(0xFFFFFFFF)
    val status = Color(0xFF1E7A4C)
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
        if (!isPaired || summary == null || car == null) {
            Text(
                "EnergyWizard · Elbil",
                style = TextStyle(color = textPrimary, fontSize = 15.sp, fontWeight = FontWeight.Bold)
            )
            Spacer(modifier = GlanceModifier.height(6.dp))
            Text(
                text = if (!isPaired) "Tryck för att ansluta med QR-kod" else "Ingen bil hittades i installationen",
                style = TextStyle(color = textMuted, fontSize = 12.sp)
            )
            return@Column
        }

        val socLabel = car.soc?.let { "$it %" } ?: "– %"
        val statusText = when {
            car.charging -> {
                val kw = car.powerKw?.let { String.format(Locale("sv", "SE"), "%.1f kW", it) } ?: ""
                if (kw.isNotEmpty()) "Laddar · $kw" else "Laddar"
            }
            car.plugged -> "Inkopplad · ${modeLabel(car.mode)}"
            else -> "Ej inkopplad"
        }

        Row(modifier = GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = GlanceModifier.defaultWeight()) {
                Text(car.name, style = TextStyle(color = textPrimary, fontSize = 15.sp, fontWeight = FontWeight.Bold))
                Text(
                    statusText,
                    style = TextStyle(
                        color = ColorProvider(if (car.charging) status else Color(0xFF52697D)),
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                    )
                )
            }
            Text(
                socLabel,
                style = TextStyle(
                    color = if (car.charging) ColorProvider(status) else textPrimary,
                    fontSize = 24.sp,
                    fontWeight = FontWeight.Bold,
                )
            )
        }

        formatWindow(car.nextStart, car.nextEnd)?.let { win ->
            Spacer(modifier = GlanceModifier.height(6.dp))
            Text("Nästa laddning: $win", style = TextStyle(color = textMuted, fontSize = 11.sp))
        }

        if (summary.canControlCar) {
            Spacer(modifier = GlanceModifier.height(10.dp))
            Row(modifier = GlanceModifier.fillMaxWidth()) {
                Button(
                    text = "Ladda nu",
                    onClick = actionRunCallback<CarWidgetActionCallback>(
                        actionParametersOf(PARAM_CAR_ID to car.id, PARAM_ACTION_KIND to "start")
                    ),
                    colors = ButtonDefaults.buttonColors(
                        backgroundColor = ColorProvider(primary),
                        contentColor = ColorProvider(primaryInk),
                    ),
                    modifier = GlanceModifier.defaultWeight(),
                )
                Spacer(modifier = GlanceModifier.width(8.dp))
                Button(
                    text = "Auto",
                    onClick = actionRunCallback<CarWidgetActionCallback>(
                        actionParametersOf(PARAM_CAR_ID to car.id, PARAM_ACTION_KIND to "auto")
                    ),
                    colors = ButtonDefaults.buttonColors(
                        backgroundColor = ColorProvider(bgButtonSecondary),
                        contentColor = textPrimary,
                    ),
                    modifier = GlanceModifier.defaultWeight(),
                )
            }
        }
    }
}

private fun modeLabel(mode: String): String = when (mode) {
    "manual" -> "Manuell"
    "hold" -> "Pausad"
    else -> "Auto"
}

private fun formatWindow(startSec: Long?, endSec: Long?): String? {
    if (startSec == null || endSec == null) return null
    val zone = ZoneId.systemDefault()
    val fmt = DateTimeFormatter.ofPattern("HH:mm")
    return "${Instant.ofEpochSecond(startSec).atZone(zone).format(fmt)}–${Instant.ofEpochSecond(endSec).atZone(zone).format(fmt)}"
}

class CarChargeWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = CarChargeWidget()
}
