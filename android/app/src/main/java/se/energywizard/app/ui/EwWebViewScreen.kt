package se.energywizard.app.ui

import android.annotation.SuppressLint
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Bolt
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material.icons.rounded.WifiOff
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.fragment.app.FragmentActivity
import kotlinx.coroutines.launch
import se.energywizard.app.data.ApiResult
import se.energywizard.app.data.AppConfig
import se.energywizard.app.data.EnergyWizardApi
import se.energywizard.app.data.PairingParser
import se.energywizard.app.security.BiometricHelper
import se.energywizard.app.ui.theme.EwColors

class EwNativeBridge(
    private val activity: FragmentActivity,
    private val biometricEnabled: () -> Boolean,
    private val webViewProvider: () -> WebView?
) {
    @JavascriptInterface
    fun requestBiometricConfirm(reason: String, callbackId: String) {
        val safeId = callbackId.filter { it.isLetterOrDigit() || it == '_' }.take(32)
        if (safeId.isEmpty()) return
        activity.runOnUiThread {
            if (!biometricEnabled() || !BiometricHelper.isAvailable(activity)) {
                dispatchResult(safeId, false)
                return@runOnUiThread
            }
            BiometricHelper.authenticate(
                activity = activity,
                title = "Bekräfta åtgärd",
                subtitle = reason.take(80).ifBlank { "Bekräfta med fingeravtryck eller skärmlås" },
                onSuccess = { dispatchResult(safeId, true) },
                onError = { dispatchResult(safeId, false) }
            )
        }
    }

    private fun dispatchResult(safeId: String, ok: Boolean) {
        webViewProvider()?.evaluateJavascript(
            "window.__ewNativeBiometric && window.__ewNativeBiometric('$safeId', $ok);",
            null
        )
    }
}

@SuppressLint("SetJavaScriptEnabled")
@Composable
fun EwWebViewScreen(
    activity: FragmentActivity,
    config: AppConfig,
    api: EnergyWizardApi,
    onActiveUrlResolved: (String, String) -> Unit,
    onUnauthorized: () -> Unit,
    onOpenSettings: () -> Unit
) {
    val scope = rememberCoroutineScope()
    var resolvedUrl by remember { mutableStateOf<String?>(null) }
    var isLocalConnection by remember { mutableStateOf(false) }
    var errorMsg by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }
    var webViewRef by remember { mutableStateOf<WebView?>(null) }
    val allowedOrigins = remember(config) { config.allowedOrigins() }

    fun connectAndBootstrap() {
        scope.launch {
            loading = true
            errorMsg = null
            when (val ep = api.resolveEndpoint(config.localUrl, config.remoteUrl, config.token)) {
                is ApiResult.Unauthorized -> {
                    CookieManager.getInstance().removeAllCookies(null)
                    onUnauthorized()
                }
                is ApiResult.Error -> {
                    loading = false
                    errorMsg = ep.message
                }
                is ApiResult.Success -> {
                    val base = ep.data.baseUrl
                    isLocalConnection = ep.data.isLocal
                    onActiveUrlResolved(base, ep.data.ping.role)
                    when (val sess = api.bootstrapWebViewCookies(base, config.token)) {
                        is ApiResult.Unauthorized -> {
                            CookieManager.getInstance().removeAllCookies(null)
                            onUnauthorized()
                        }
                        is ApiResult.Error -> {
                            loading = false
                            errorMsg = sess.message
                        }
                        is ApiResult.Success -> {
                            val cm = CookieManager.getInstance()
                            cm.setAcceptCookie(true)
                            sess.data.forEach { cm.setCookie(base, it) }
                            cm.flush()
                            resolvedUrl = "$base/"
                            loading = false
                        }
                    }
                }
            }
        }
    }

    LaunchedEffect(config.localUrl, config.remoteUrl, config.token) { connectAndBootstrap() }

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
            // Compact Nordic top chrome bar (52dp, clean unboxed metadata)
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(52.dp)
                    .padding(start = 16.dp, end = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Row(
                    modifier = Modifier.weight(1f),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Icon(
                        imageVector = Icons.Rounded.Bolt,
                        contentDescription = null,
                        tint = EwColors.Emerald,
                        modifier = Modifier.size(20.dp),
                    )
                    Text(
                        text = config.appName,
                        style = MaterialTheme.typography.titleMedium,
                        color = EwColors.TextPrimary,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    if (resolvedUrl != null) {
                        Text(
                            text = if (isLocalConnection) "· Hemma" else "· Fjärr",
                            style = MaterialTheme.typography.bodySmall,
                            color = EwColors.TextSecondary,
                            maxLines = 1,
                        )
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconButton(onClick = { if (resolvedUrl != null) webViewRef?.reload() else connectAndBootstrap() }) {
                        Icon(
                            imageVector = Icons.Rounded.Refresh,
                            contentDescription = "Uppdatera",
                            tint = EwColors.TextSecondary,
                        )
                    }
                    IconButton(onClick = onOpenSettings) {
                        Icon(
                            imageVector = Icons.Rounded.Settings,
                            contentDescription = "Inställningar",
                            tint = EwColors.TextSecondary,
                        )
                    }
                }
            }
            HorizontalDivider(color = EwColors.Hairline)

            Box(modifier = Modifier.fillMaxSize()) {
                when {
                    loading -> Surface(
                        modifier = Modifier
                            .align(Alignment.Center)
                            .padding(horizontal = 28.dp),
                        shape = RoundedCornerShape(20.dp),
                        color = EwColors.Surface,
                        border = BorderStroke(1.dp, EwColors.Hairline),
                    ) {
                        Column(
                            modifier = Modifier.padding(horizontal = 28.dp, vertical = 24.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(14.dp),
                        ) {
                            CircularProgressIndicator(
                                color = EwColors.Emerald,
                                strokeWidth = 3.dp,
                                modifier = Modifier.size(32.dp),
                            )
                            Text(
                                text = "Ansluter till EnergyWizard…",
                                style = MaterialTheme.typography.titleSmall,
                                color = EwColors.TextPrimary,
                            )
                        }
                    }

                    errorMsg != null -> Surface(
                        modifier = Modifier
                            .align(Alignment.Center)
                            .fillMaxWidth()
                            .padding(horizontal = 24.dp),
                        shape = RoundedCornerShape(20.dp),
                        color = EwColors.Surface,
                        border = BorderStroke(1.dp, EwColors.Hairline),
                    ) {
                        Column(
                            modifier = Modifier.padding(24.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.WifiOff,
                                contentDescription = null,
                                tint = EwColors.Amber,
                                modifier = Modifier.size(34.dp),
                            )
                            Text(
                                text = "Kunde inte nå servern",
                                style = MaterialTheme.typography.titleMedium,
                                color = EwColors.TextPrimary,
                                textAlign = TextAlign.Center,
                            )
                            Text(
                                text = errorMsg.orEmpty(),
                                style = MaterialTheme.typography.bodyMedium,
                                color = EwColors.TextSecondary,
                                textAlign = TextAlign.Center,
                            )
                            Spacer(modifier = Modifier.height(4.dp))
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                OutlinedButton(
                                    onClick = onOpenSettings,
                                    modifier = Modifier
                                        .weight(1f)
                                        .height(48.dp),
                                    shape = RoundedCornerShape(12.dp),
                                    border = BorderStroke(1.dp, EwColors.Hairline),
                                    colors = ButtonDefaults.outlinedButtonColors(contentColor = EwColors.TextPrimary),
                                ) {
                                    Text("Inställningar")
                                }
                                Button(
                                    onClick = { connectAndBootstrap() },
                                    modifier = Modifier
                                        .weight(1f)
                                        .height(48.dp),
                                    shape = RoundedCornerShape(12.dp),
                                    colors = ButtonDefaults.buttonColors(
                                        containerColor = EwColors.Emerald,
                                        contentColor = EwColors.EmeraldInk,
                                    ),
                                ) {
                                    Text("Försök igen")
                                }
                            }
                        }
                    }

                    resolvedUrl != null -> {
                        val target = resolvedUrl!!.trimEnd('/') + "/?ew_theme=light"
                        val bridge = remember(activity, config.biometricEnabled) {
                            EwNativeBridge(activity, { config.biometricEnabled }, { webViewRef })
                        }
                        AndroidView(
                            modifier = Modifier.fillMaxSize(),
                            factory = { ctx ->
                                WebView(ctx).apply {
                                    webViewRef = this
                                    setBackgroundColor(0xFFF4F7FA.toInt())
                                    settings.apply {
                                        javaScriptEnabled = true
                                        domStorageEnabled = true
                                        allowFileAccess = false
                                        allowContentAccess = false
                                        @Suppress("DEPRECATION") allowFileAccessFromFileURLs = false
                                        @Suppress("DEPRECATION") allowUniversalAccessFromFileURLs = false
                                        mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
                                    }
                                    CookieManager.getInstance().setAcceptThirdPartyCookies(this, false)
                                    addJavascriptInterface(bridge, "EnergyWizardNative")
                                    webViewClient = object : WebViewClient() {
                                        override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                                            val origin = PairingParser.originOf(request?.url?.toString().orEmpty())
                                            return origin == null || origin !in allowedOrigins
                                        }
                                    }
                                    loadUrl(target)
                                }
                            },
                            update = { wv -> if (wv.url == null) wv.loadUrl(target) }
                        )
                    }
                }
            }
        }
    }
}
