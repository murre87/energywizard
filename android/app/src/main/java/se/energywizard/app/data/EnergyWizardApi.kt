package se.energywizard.app.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

data class ResolvedEndpoint(
    val baseUrl: String,
    val isLocal: Boolean,
    val ping: MobilePingResponse
)

sealed class ApiResult<out T> {
    data class Success<T>(val data: T, val baseUrl: String) : ApiResult<T>()
    data object Unauthorized : ApiResult<Nothing>()
    data class Error(val message: String) : ApiResult<Nothing>()
}

class EnergyWizardApi {
    private val localClient = OkHttpClient.Builder()
        .connectTimeout(1500, TimeUnit.MILLISECONDS)
        .readTimeout(2500, TimeUnit.MILLISECONDS)
        .writeTimeout(2500, TimeUnit.MILLISECONDS)
        .followRedirects(false)
        .build()

    private val remoteClient = OkHttpClient.Builder()
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(10, TimeUnit.SECONDS)
        .writeTimeout(10, TimeUnit.SECONDS)
        .followRedirects(false)
        .build()

    suspend fun resolveEndpoint(
        localUrl: String,
        remoteUrl: String,
        token: String
    ): ApiResult<ResolvedEndpoint> = withContext(Dispatchers.IO) {
        val candidates = buildList {
            if (localUrl.isNotBlank()) add(localUrl.trimEnd('/') to true)
            if (remoteUrl.isNotBlank() && remoteUrl.trimEnd('/') != localUrl.trimEnd('/')) {
                add(remoteUrl.trimEnd('/') to false)
            }
        }
        if (candidates.isEmpty()) return@withContext ApiResult.Error("Ingen serveradress konfigurerad")

        var lastError = "Kunde inte nå EnergyWizard"
        for ((base, isLocal) in candidates) {
            val client = if (isLocal) localClient else remoteClient
            val req = Request.Builder()
                .url("$base/api/mobile/ping")
                .header("Authorization", "Bearer $token")
                .get()
                .build()
            try {
                client.newCall(req).execute().use { resp ->
                    if (resp.code == 401 || resp.code == 403) return@withContext ApiResult.Unauthorized
                    if (resp.isSuccessful) {
                        val ping = EwJson.decodeFromString<MobilePingResponse>(resp.body?.string().orEmpty())
                        if (ping.ok) return@withContext ApiResult.Success(ResolvedEndpoint(base, isLocal, ping), base)
                    }
                    lastError = "Servern svarade med HTTP ${resp.code}"
                }
            } catch (e: IOException) {
                lastError = e.message ?: "Nätverksfel"
            } catch (e: Exception) {
                lastError = e.message ?: "Kunde inte tolka svaret"
            }
        }
        ApiResult.Error(lastError)
    }

    suspend fun bootstrapWebViewCookies(baseUrl: String, token: String): ApiResult<List<String>> =
        withContext(Dispatchers.IO) {
            val cleanBase = baseUrl.trimEnd('/')
            val req = Request.Builder()
                .url("$cleanBase/api/mobile/session")
                .header("Authorization", "Bearer $token")
                .post("{}".toRequestBody(JSON_MEDIA_TYPE))
                .build()
            try {
                remoteClient.newCall(req).execute().use { resp ->
                    if (resp.code == 401 || resp.code == 403) return@withContext ApiResult.Unauthorized
                    if (!resp.isSuccessful) return@withContext ApiResult.Error("HTTP ${resp.code}")
                    ApiResult.Success(resp.headers("Set-Cookie"), cleanBase)
                }
            } catch (e: Exception) {
                ApiResult.Error(e.message ?: "Nätverksfel vid WebView-session")
            }
        }

    suspend fun fetchWidgetSummary(config: AppConfig): ApiResult<WidgetSummary> =
        withContext(Dispatchers.IO) {
            when (val resolved = resolveEndpoint(config.localUrl, config.remoteUrl, config.token)) {
                is ApiResult.Unauthorized -> ApiResult.Unauthorized
                is ApiResult.Error -> resolved
                is ApiResult.Success -> {
                    val base = resolved.baseUrl
                    val req = Request.Builder()
                        .url("$base/api/widget/summary")
                        .header("Authorization", "Bearer ${config.token}")
                        .get()
                        .build()
                    try {
                        remoteClient.newCall(req).execute().use { resp ->
                            if (resp.code == 401 || resp.code == 403) return@withContext ApiResult.Unauthorized
                            if (!resp.isSuccessful) return@withContext ApiResult.Error("HTTP ${resp.code}")
                            val summary = EwJson.decodeFromString<WidgetSummary>(resp.body?.string().orEmpty())
                            ApiResult.Success(summary, base)
                        }
                    } catch (e: Exception) {
                        ApiResult.Error(e.message ?: "Kunde inte hämta widgetdata")
                    }
                }
            }
        }

    suspend fun sendCarAction(config: AppConfig, carId: String, kind: String): ApiResult<Unit> =
        withContext(Dispatchers.IO) {
            if (kind !in setOf("start", "auto", "stop")) return@withContext ApiResult.Error("Otillåten bilåtgärd")
            if (!CAR_ID_REGEX.matches(carId)) return@withContext ApiResult.Error("Ogiltigt bil-ID")
            when (val resolved = resolveEndpoint(config.localUrl, config.remoteUrl, config.token)) {
                is ApiResult.Unauthorized -> ApiResult.Unauthorized
                is ApiResult.Error -> resolved
                is ApiResult.Success -> {
                    val base = resolved.baseUrl
                    val req = Request.Builder()
                        .url("$base/api/car/$carId/action")
                        .header("Authorization", "Bearer ${config.token}")
                        .post("""{"kind":"$kind"}""".toRequestBody(JSON_MEDIA_TYPE))
                        .build()
                    try {
                        remoteClient.newCall(req).execute().use { resp ->
                            if (resp.code == 401 || resp.code == 403) return@withContext ApiResult.Unauthorized
                            if (!resp.isSuccessful) return@withContext ApiResult.Error("HTTP ${resp.code}")
                            ApiResult.Success(Unit, base)
                        }
                    } catch (e: Exception) {
                        ApiResult.Error(e.message ?: "Kunde inte skicka bilkommando")
                    }
                }
            }
        }


    /** Autouppdatering på servern (på som standard, opt-out). Android
     *  triggar bara serverns inställning; vakten/HA gör själva jobbet.
     *  Returnerar (på, aktiv) eller fel. Bara ägar-token får ändra. */
    suspend fun fetchAutoUpdate(config: AppConfig): ApiResult<Pair<Boolean, Boolean>> =
        autoUpdateCall(config, null)

    suspend fun setAutoUpdate(config: AppConfig, enabled: Boolean): ApiResult<Pair<Boolean, Boolean>> =
        autoUpdateCall(config, enabled)

    private suspend fun autoUpdateCall(
        config: AppConfig,
        enabled: Boolean?
    ): ApiResult<Pair<Boolean, Boolean>> = withContext(Dispatchers.IO) {
        when (val resolved = resolveEndpoint(config.localUrl, config.remoteUrl, config.token)) {
            is ApiResult.Unauthorized -> ApiResult.Unauthorized
            is ApiResult.Error -> resolved
            is ApiResult.Success -> {
                val base = resolved.baseUrl
                val builder = Request.Builder()
                    .header("Authorization", "Bearer ${config.token}")
                val req = if (enabled == null) {
                    builder.url("$base/api/update-trial").get().build()
                } else {
                    builder.url("$base/api/update-trial-auto")
                        .post("{\"enabled\":$enabled}".toRequestBody(JSON_MEDIA_TYPE))
                        .build()
                }
                try {
                    remoteClient.newCall(req).execute().use { resp ->
                        if (resp.code == 401 || resp.code == 403) return@withContext ApiResult.Unauthorized
                        if (!resp.isSuccessful) return@withContext ApiResult.Error("HTTP ${resp.code}")
                        val json = org.json.JSONObject(resp.body?.string().orEmpty())
                        ApiResult.Success(
                            json.optBoolean("auto_update", true) to json.optBoolean("auto_active", false),
                            base
                        )
                    }
                } catch (e: Exception) {
                    ApiResult.Error(e.message ?: "Nätverksfel")
                }
            }
        }
    }

    companion object {
        private val JSON_MEDIA_TYPE = "application/json; charset=utf-8".toMediaType()
        private val CAR_ID_REGEX = Regex("^[a-zA-Z0-9_-]{1,40}$")
    }
}
