package se.energywizard.app

import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.webkit.CookieManager
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.compose.animation.Crossfade
import androidx.compose.animation.core.tween
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import se.energywizard.app.data.AppConfigStore
import se.energywizard.app.data.EnergyWizardApi
import se.energywizard.app.ui.EwWebViewScreen
import se.energywizard.app.ui.PairingScreen
import se.energywizard.app.ui.SettingsScreen
import se.energywizard.app.ui.theme.EnergyWizardTheme
import se.energywizard.app.widget.WidgetRefreshWorker

private enum class Screen { PAIRING, WEBVIEW, SETTINGS }

class MainActivity : AppCompatActivity() {
    private var incomingPairingUri by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
        )
        super.onCreate(savedInstanceState)
        handleIntent(intent)
        val store = AppConfigStore(this)
        val api = EnergyWizardApi()

        setContent {
            var config by remember { mutableStateOf(store.load()) }
            var screen by remember {
                mutableStateOf(if (incomingPairingUri != null || !config.isPaired) Screen.PAIRING else Screen.WEBVIEW)
            }
            LaunchedEffect(incomingPairingUri) {
                if (!incomingPairingUri.isNullOrBlank()) screen = Screen.PAIRING
            }

            EnergyWizardTheme {
                Crossfade(
                    targetState = screen,
                    animationSpec = tween(durationMillis = 180),
                    label = "screen_transition",
                ) { activeScreen ->
                    when (activeScreen) {
                        Screen.PAIRING -> PairingScreen(
                            initialPairingUri = incomingPairingUri,
                            canCancel = config.isPaired,
                            api = api,
                            onCancel = { screen = Screen.SETTINGS },
                            onPaired = { payload, activeUrl, role ->
                                incomingPairingUri = null
                                store.savePairing(payload, activeUrl, role)
                                config = store.load()
                                WidgetRefreshWorker.enqueueImmediate(this)
                                screen = Screen.WEBVIEW
                            }
                        )
                        Screen.WEBVIEW -> EwWebViewScreen(
                            activity = this,
                            config = config,
                            api = api,
                            onActiveUrlResolved = { baseUrl, role ->
                                store.updateActiveUrl(baseUrl, role)
                                config = store.load()
                                WidgetRefreshWorker.enqueueImmediate(this)
                            },
                            onUnauthorized = {
                                store.clearAll()
                                config = store.load()
                                screen = Screen.PAIRING
                            },
                            onOpenSettings = { screen = Screen.SETTINGS }
                        )
                        Screen.SETTINGS -> SettingsScreen(
                            config = config,
                            api = api,
                            onBiometricToggle = { enabled ->
                                store.setBiometricEnabled(enabled)
                                config = store.load()
                            },
                            onBack = { screen = Screen.WEBVIEW },
                            onRepair = { screen = Screen.PAIRING },
                            onUnpair = {
                                CookieManager.getInstance().removeAllCookies(null)
                                store.clearAll()
                                config = store.load()
                                screen = Screen.PAIRING
                            }
                        )
                    }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIntent(intent)
    }

    private fun handleIntent(intent: Intent?) {
        val data = intent?.data ?: return
        if (data.scheme.equals("ewpair", ignoreCase = true) && data.host.equals("v1", ignoreCase = true)) {
            incomingPairingUri = data.toString()
        }
    }
}
