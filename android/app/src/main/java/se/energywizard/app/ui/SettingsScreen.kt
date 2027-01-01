package se.energywizard.app.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.DeleteOutline
import androidx.compose.material.icons.rounded.Fingerprint
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Widgets
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.flow.take
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import se.energywizard.app.R
import se.energywizard.app.data.ApiResult
import se.energywizard.app.data.AppConfig
import se.energywizard.app.data.EnergyWizardApi
import se.energywizard.app.net.LanDiscovery
import se.energywizard.app.ui.theme.EwColors
import se.energywizard.app.widget.WidgetRefreshWorker

@Composable
fun SettingsScreen(
    config: AppConfig,
    api: EnergyWizardApi,
    onBiometricToggle: (Boolean) -> Unit,
    onBack: () -> Unit,
    onRepair: () -> Unit,
    onUnpair: () -> Unit
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var discoveredText by remember { mutableStateOf<String?>(null) }
    var searching by remember { mutableStateOf(false) }
    var widgetFeedback by remember { mutableStateOf(false) }
    var confirmUnpair by remember { mutableStateOf(false) }
    // Autouppdatering på servern: på som standard (opt-out), grindad av
    // flagga tills Emil godkänt för flottan. Null = läget okänt ännu.
    var autoUpdate by remember { mutableStateOf<Boolean?>(null) }
    var autoActive by remember { mutableStateOf(false) }
    var autoError by remember { mutableStateOf(false) }
    LaunchedEffect(config.token) {
        if (config.role.lowercase() == "owner") {
            when (val r = api.fetchAutoUpdate(config)) {
                is ApiResult.Success -> { autoUpdate = r.data.first; autoActive = r.data.second }
                else -> autoError = true
            }
        }
    }

    val roleLabel = when (config.role.lowercase()) {
        "owner" -> "Ägare"
        "family" -> "Familj"
        "guest" -> "Gäst"
        else -> config.role
    }

    Surface(
        modifier = Modifier.fillMaxSize(),
        color = EwColors.Canvas,
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .statusBarsPadding()
                .navigationBarsPadding(),
        ) {
            // Compact top bar
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(56.dp)
                    .padding(horizontal = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                IconButton(onClick = onBack) {
                    Icon(
                        imageVector = Icons.AutoMirrored.Rounded.ArrowBack,
                        contentDescription = "Tillbaka",
                        tint = EwColors.TextPrimary,
                    )
                }
                Text(
                    text = "Inställningar",
                    style = MaterialTheme.typography.titleLarge,
                    color = EwColors.TextPrimary,
                )
            }
            HorizontalDivider(color = EwColors.Hairline)

            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 20.dp, vertical = 18.dp),
                verticalArrangement = Arrangement.spacedBy(18.dp),
            ) {
                // Section 1: Connection details
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        text = "Anslutning",
                        style = MaterialTheme.typography.titleSmall,
                        color = EwColors.TextSecondary,
                        modifier = Modifier.padding(horizontal = 4.dp),
                    )
                    Surface(
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(18.dp),
                        color = EwColors.Surface,
                        border = BorderStroke(1.dp, EwColors.Hairline),
                    ) {
                        Column(modifier = Modifier.fillMaxWidth()) {
                            InfoRow("Aktiv adress", config.activeUrl.ifBlank { "Inte ansluten" })
                            HorizontalDivider(color = EwColors.Hairline, modifier = Modifier.padding(horizontal = 16.dp))
                            InfoRow("Lokal adress", config.localUrl.ifBlank { "Ej angiven" })
                            HorizontalDivider(color = EwColors.Hairline, modifier = Modifier.padding(horizontal = 16.dp))
                            InfoRow("Extern adress", config.remoteUrl.ifBlank { "Ej angiven" })
                            HorizontalDivider(color = EwColors.Hairline, modifier = Modifier.padding(horizontal = 16.dp))
                            InfoRow("Behörighet", roleLabel)
                            HorizontalDivider(color = EwColors.Hairline)

                            Column(
                                modifier = Modifier.padding(14.dp),
                                verticalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                OutlinedButton(
                                    onClick = {
                                        scope.launch {
                                            searching = true
                                            discoveredText = "Söker på lokalt nätverk…"
                                            val found = withTimeoutOrNull(4_000L) {
                                                var result: String? = null
                                                LanDiscovery(context).discover().take(1).collect { host ->
                                                    result = "${host.name}: ${host.url}"
                                                }
                                                result
                                            }
                                            discoveredText = found ?: "Ingen lokal EnergyWizard hittades via mDNS"
                                            searching = false
                                        }
                                    },
                                    enabled = !searching,
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .height(46.dp),
                                    shape = RoundedCornerShape(12.dp),
                                    border = BorderStroke(1.dp, EwColors.Hairline),
                                    colors = ButtonDefaults.outlinedButtonColors(contentColor = EwColors.TextPrimary),
                                ) {
                                    Icon(Icons.Rounded.Search, contentDescription = null, modifier = Modifier.size(18.dp))
                                    Spacer(modifier = Modifier.width(8.dp))
                                    Text(if (searching) "Söker lokalt nätverk…" else "Sök lokal server (mDNS)")
                                }
                                discoveredText?.let {
                                    Text(
                                        text = it,
                                        style = MaterialTheme.typography.bodySmall,
                                        color = EwColors.TextSecondary,
                                        modifier = Modifier.padding(horizontal = 4.dp),
                                    )
                                }
                            }
                        }
                    }
                }

                // Section 2: Security & Widgets
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        text = "Säkerhet & hemskärm",
                        style = MaterialTheme.typography.titleSmall,
                        color = EwColors.TextSecondary,
                        modifier = Modifier.padding(horizontal = 4.dp),
                    )
                    Surface(
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(18.dp),
                        color = EwColors.Surface,
                        border = BorderStroke(1.dp, EwColors.Hairline),
                    ) {
                        Column(modifier = Modifier.fillMaxWidth()) {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 16.dp, vertical = 14.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(12.dp),
                            ) {
                                Icon(
                                    imageVector = Icons.Rounded.Fingerprint,
                                    contentDescription = null,
                                    tint = EwColors.Emerald,
                                    modifier = Modifier.size(22.dp),
                                )
                                Column(
                                    modifier = Modifier.weight(1f),
                                    verticalArrangement = Arrangement.spacedBy(2.dp),
                                ) {
                                    Text(
                                        text = "Biometrisk bekräftelse",
                                        style = MaterialTheme.typography.titleSmall,
                                        color = EwColors.TextPrimary,
                                    )
                                    Text(
                                        text = "Kräv fingeravtryck eller skärmlås vid känsliga åtgärder",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = EwColors.TextSecondary,
                                    )
                                }
                                Switch(
                                    checked = config.biometricEnabled,
                                    onCheckedChange = onBiometricToggle,
                                    colors = SwitchDefaults.colors(
                                        checkedThumbColor = EwColors.EmeraldInk,
                                        checkedTrackColor = EwColors.Emerald,
                                        uncheckedThumbColor = EwColors.TextSecondary,
                                        uncheckedTrackColor = EwColors.SurfaceElevated,
                                        uncheckedBorderColor = EwColors.Hairline,
                                    ),
                                )
                            }

                            HorizontalDivider(color = EwColors.Hairline, modifier = Modifier.padding(horizontal = 16.dp))

                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clickable {
                                        WidgetRefreshWorker.enqueueImmediate(context)
                                        widgetFeedback = true
                                    }
                                    .padding(horizontal = 16.dp, vertical = 15.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(12.dp),
                            ) {
                                Icon(
                                    imageVector = if (widgetFeedback) Icons.Rounded.CheckCircle else Icons.Rounded.Widgets,
                                    contentDescription = null,
                                    tint = if (widgetFeedback) EwColors.Emerald else EwColors.Sky,
                                    modifier = Modifier.size(22.dp),
                                )
                                Column(
                                    modifier = Modifier.weight(1f),
                                    verticalArrangement = Arrangement.spacedBy(2.dp),
                                ) {
                                    Text(
                                        text = "Uppdatera widgets nu",
                                        style = MaterialTheme.typography.titleSmall,
                                        color = EwColors.TextPrimary,
                                    )
                                    Text(
                                        text = if (widgetFeedback) "Uppdatering skickad till hemskärmens widgets" else "Hämta senaste elpris, flöde och bilstatus direkt",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = if (widgetFeedback) EwColors.Emerald else EwColors.TextSecondary,
                                    )
                                }
                            }
                        }
                    }
                }

                // Autouppdatering (bara ägaren): triggar serverns inställning
                if (config.role.lowercase() == "owner") {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(
                            text = stringResource(R.string.auto_update_title),
                            style = MaterialTheme.typography.titleSmall,
                            color = EwColors.TextSecondary,
                            modifier = Modifier.padding(horizontal = 4.dp),
                        )
                        Surface(
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(18.dp),
                            color = EwColors.Surface,
                            border = BorderStroke(1.dp, EwColors.Hairline),
                        ) {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 16.dp, vertical = 14.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(12.dp),
                            ) {
                                Column(
                                    modifier = Modifier.weight(1f),
                                    verticalArrangement = Arrangement.spacedBy(2.dp),
                                ) {
                                    Text(
                                        text = stringResource(R.string.auto_update_title),
                                        style = MaterialTheme.typography.titleSmall,
                                        color = EwColors.TextPrimary,
                                    )
                                    Text(
                                        text = stringResource(R.string.auto_update_desc) +
                                            if (!autoActive && autoUpdate != false) " " + stringResource(R.string.auto_update_not_active) else "",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = EwColors.TextSecondary,
                                    )
                                    if (autoError) {
                                        Text(
                                            text = "Kunde inte läsa läget från servern just nu.",
                                            style = MaterialTheme.typography.bodySmall,
                                            color = EwColors.Coral,
                                        )
                                    }
                                }
                                Switch(
                                    checked = autoUpdate ?: true,
                                    enabled = autoUpdate != null,
                                    onCheckedChange = { enabled ->
                                        scope.launch {
                                            when (val r = api.setAutoUpdate(config, enabled)) {
                                                is ApiResult.Success -> {
                                                    autoUpdate = r.data.first
                                                    autoActive = r.data.second
                                                    autoError = false
                                                }
                                                else -> autoError = true
                                            }
                                        }
                                    },
                                    colors = SwitchDefaults.colors(
                                        checkedThumbColor = EwColors.EmeraldInk,
                                        checkedTrackColor = EwColors.Emerald,
                                        uncheckedThumbColor = EwColors.TextSecondary,
                                        uncheckedTrackColor = EwColors.SurfaceElevated,
                                        uncheckedBorderColor = EwColors.Hairline,
                                    ),
                                )
                            }
                        }
                    }
                }

                // Section 3: Server & device actions
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(
                        text = "Enhet",
                        style = MaterialTheme.typography.titleSmall,
                        color = EwColors.TextSecondary,
                        modifier = Modifier.padding(horizontal = 4.dp),
                    )
                    OutlinedButton(
                        onClick = onRepair,
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(50.dp),
                        shape = RoundedCornerShape(14.dp),
                        border = BorderStroke(1.dp, EwColors.Hairline),
                        colors = ButtonDefaults.outlinedButtonColors(
                            containerColor = EwColors.Surface,
                            contentColor = EwColors.TextPrimary,
                        ),
                    ) {
                        Icon(Icons.Rounded.QrCodeScanner, contentDescription = null, modifier = Modifier.size(18.dp))
                        Spacer(modifier = Modifier.width(8.dp))
                        Text("Para om eller byt server", style = MaterialTheme.typography.labelLarge)
                    }

                    OutlinedButton(
                        onClick = { confirmUnpair = true },
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(50.dp),
                        shape = RoundedCornerShape(14.dp),
                        border = BorderStroke(1.dp, EwColors.Coral.copy(alpha = 0.45f)),
                        colors = ButtonDefaults.outlinedButtonColors(
                            containerColor = EwColors.CoralTint,
                            contentColor = EwColors.Coral,
                        ),
                    ) {
                        Icon(Icons.Rounded.DeleteOutline, contentDescription = null, modifier = Modifier.size(18.dp))
                        Spacer(modifier = Modifier.width(8.dp))
                        Text("Koppla från och radera token", style = MaterialTheme.typography.labelLarge)
                    }
                }
            }
        }
    }

    if (confirmUnpair) {
        AlertDialog(
            onDismissRequest = { confirmUnpair = false },
            containerColor = EwColors.Surface,
            titleContentColor = EwColors.TextPrimary,
            textContentColor = EwColors.TextSecondary,
            title = { Text("Koppla från servern?") },
            text = {
                Text("Enhetstoken och sparade kakor tas bort från den här telefonen. Du behöver skanna en ny QR-kod för att ansluta igen.")
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        confirmUnpair = false
                        onUnpair()
                    },
                    colors = ButtonDefaults.textButtonColors(contentColor = EwColors.Coral),
                ) {
                    Text("Koppla från")
                }
            },
            dismissButton = {
                TextButton(
                    onClick = { confirmUnpair = false },
                    colors = ButtonDefaults.textButtonColors(contentColor = EwColors.TextSecondary),
                ) {
                    Text("Avbryt")
                }
            },
        )
    }
}

@Composable
private fun InfoRow(label: String, value: String) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodySmall,
            color = EwColors.TextSecondary,
        )
        Text(
            text = value,
            style = MaterialTheme.typography.bodyMedium,
            color = EwColors.TextPrimary,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}
