package se.energywizard.app.ui

import android.Manifest
import android.content.pm.PackageManager
import android.util.Size
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.Bolt
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.ExpandLess
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.Link
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.Visibility
import androidx.compose.material.icons.rounded.VisibilityOff
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.common.InputImage
import kotlinx.coroutines.launch
import se.energywizard.app.data.ApiResult
import se.energywizard.app.data.EnergyWizardApi
import se.energywizard.app.data.PairingParser
import se.energywizard.app.data.PairingPayload
import se.energywizard.app.ui.theme.EwColors
import java.util.concurrent.Executors

@Composable
fun PairingScreen(
    initialPairingUri: String?,
    canCancel: Boolean = false,
    api: EnergyWizardApi,
    onCancel: () -> Unit = {},
    onPaired: (payload: PairingPayload, activeUrl: String, role: String) -> Unit
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var uriInput by remember { mutableStateOf(initialPairingUri.orEmpty()) }
    var localUrl by remember { mutableStateOf("") }
    var remoteUrl by remember { mutableStateOf("") }
    var token by remember { mutableStateOf("") }
    var tokenVisible by remember { mutableStateOf(false) }
    var showManual by remember { mutableStateOf(false) }
    var errorMsg by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var scanning by remember { mutableStateOf(false) }

    var hasCameraPermission by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
        )
    }
    val permissionLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        hasCameraPermission = granted
        if (granted) scanning = true else errorMsg = "Kamerabehörighet nekades – klistra in länken manuellt nedan"
    }

    fun verifyAndSave(payload: PairingPayload) {
        scope.launch {
            busy = true
            errorMsg = null
            when (val res = api.resolveEndpoint(payload.localUrl, payload.remoteUrl, payload.token)) {
                is ApiResult.Success -> {
                    busy = false
                    onPaired(payload, res.data.baseUrl, res.data.ping.role)
                }
                is ApiResult.Unauthorized -> {
                    busy = false
                    errorMsg = "Enhetstoken avvisades (ogiltig eller återkallad)"
                }
                is ApiResult.Error -> {
                    busy = false
                    errorMsg = "Kunde inte ansluta: ${res.message}"
                }
            }
        }
    }

    LaunchedEffect(initialPairingUri) {
        if (!initialPairingUri.isNullOrBlank()) {
            PairingParser.parse(initialPairingUri)
                .onSuccess { verifyAndSave(it) }
                .onFailure { errorMsg = it.message }
        }
    }

    val fieldColors = OutlinedTextFieldDefaults.colors(
        focusedBorderColor = EwColors.Emerald,
        unfocusedBorderColor = EwColors.Hairline,
        focusedContainerColor = EwColors.Canvas,
        unfocusedContainerColor = EwColors.Canvas,
        focusedLabelColor = EwColors.Emerald,
        unfocusedLabelColor = EwColors.TextSecondary,
        cursorColor = EwColors.Emerald,
        focusedTextColor = EwColors.TextPrimary,
        unfocusedTextColor = EwColors.TextPrimary,
    )

    Surface(
        modifier = Modifier.fillMaxSize(),
        color = EwColors.Canvas,
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .statusBarsPadding()
                .navigationBarsPadding()
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp, vertical = 16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            if (canCancel) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    IconButton(onClick = onCancel) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Rounded.ArrowBack,
                            contentDescription = "Tillbaka",
                            tint = EwColors.TextPrimary,
                        )
                    }
                    Text(
                        text = "Byt server",
                        style = MaterialTheme.typography.titleMedium,
                        color = EwColors.TextPrimary,
                    )
                }
            } else {
                Spacer(modifier = Modifier.height(12.dp))
            }

            // Brand hero header
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Box(
                    modifier = Modifier
                        .size(52.dp)
                        .clip(RoundedCornerShape(16.dp))
                        .background(EwColors.Surface)
                        .padding(1.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    Surface(
                        modifier = Modifier.fillMaxSize(),
                        shape = RoundedCornerShape(15.dp),
                        color = EwColors.EmeraldTint,
                        border = BorderStroke(1.dp, EwColors.Emerald.copy(alpha = 0.35f)),
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            Icon(
                                imageVector = Icons.Rounded.Bolt,
                                contentDescription = null,
                                tint = EwColors.Emerald,
                                modifier = Modifier.size(28.dp),
                            )
                        }
                    }
                }
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(
                        text = "EnergyWizard",
                        style = MaterialTheme.typography.headlineMedium,
                        color = EwColors.TextPrimary,
                    )
                    Text(
                        text = "Anslut till din hemmaserver",
                        style = MaterialTheme.typography.bodyMedium,
                        color = EwColors.TextSecondary,
                    )
                }
            }

            // Primary QR pairing card (single focal anchor)
            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(20.dp),
                color = EwColors.Surface,
                border = BorderStroke(1.dp, EwColors.Hairline),
            ) {
                Column(
                    modifier = Modifier.padding(20.dp),
                    verticalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    Text(
                        text = "Skanna QR-kod",
                        style = MaterialTheme.typography.titleLarge,
                        color = EwColors.TextPrimary,
                    )
                    Text(
                        text = "Öppna EnergyWizard i webbläsaren, gå till Inställningar → Para Android-app och rikta kameran mot koden.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = EwColors.TextSecondary,
                    )

                    if (scanning && hasCameraPermission) {
                        QrScannerPreview(
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(290.dp)
                                .clip(RoundedCornerShape(16.dp)),
                            onQrScanned = { raw ->
                                scanning = false
                                uriInput = raw
                                PairingParser.parse(raw)
                                    .onSuccess { verifyAndSave(it) }
                                    .onFailure { errorMsg = it.message }
                            },
                        )
                        OutlinedButton(
                            onClick = { scanning = false },
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(48.dp),
                            shape = RoundedCornerShape(12.dp),
                            border = BorderStroke(1.dp, EwColors.Hairline),
                            colors = ButtonDefaults.outlinedButtonColors(contentColor = EwColors.TextPrimary),
                        ) {
                            Icon(Icons.Rounded.Close, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(modifier = Modifier.width(8.dp))
                            Text("Avbryt skanning")
                        }
                    } else {
                        Button(
                            onClick = {
                                errorMsg = null
                                if (hasCameraPermission) scanning = true
                                else permissionLauncher.launch(Manifest.permission.CAMERA)
                            },
                            enabled = !busy,
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(52.dp),
                            shape = RoundedCornerShape(14.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = EwColors.Emerald,
                                contentColor = EwColors.EmeraldInk,
                            ),
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.QrCodeScanner,
                                contentDescription = null,
                                modifier = Modifier.size(20.dp),
                            )
                            Spacer(modifier = Modifier.width(10.dp))
                            Text(
                                text = "Öppna kameran och skanna",
                                style = MaterialTheme.typography.labelLarge,
                            )
                        }
                    }
                }
            }

            // Busy / error feedback right below primary card
            if (busy) {
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(14.dp),
                    color = EwColors.Surface,
                    border = BorderStroke(1.dp, EwColors.Hairline),
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 14.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        CircularProgressIndicator(
                            modifier = Modifier.size(20.dp),
                            strokeWidth = 2.5.dp,
                            color = EwColors.Emerald,
                        )
                        Text(
                            text = "Verifierar anslutning och enhetstoken…",
                            style = MaterialTheme.typography.bodyMedium,
                            color = EwColors.TextPrimary,
                        )
                    }
                }
            }

            errorMsg?.let { message ->
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(14.dp),
                    color = EwColors.CoralTint,
                    border = BorderStroke(1.dp, EwColors.Coral.copy(alpha = 0.4f)),
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                        verticalAlignment = Alignment.Top,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.ErrorOutline,
                            contentDescription = null,
                            tint = EwColors.Coral,
                            modifier = Modifier.size(20.dp),
                        )
                        Text(
                            text = message,
                            style = MaterialTheme.typography.bodyMedium,
                            color = EwColors.Coral,
                        )
                    }
                }
            }

            // Secondary card: paste pairing link
            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(18.dp),
                color = EwColors.Surface,
                border = BorderStroke(1.dp, EwColors.Hairline),
            ) {
                Column(
                    modifier = Modifier.padding(18.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.Link,
                            contentDescription = null,
                            tint = EwColors.TextSecondary,
                            modifier = Modifier.size(18.dp),
                        )
                        Text(
                            text = "Klistra in parningslänk",
                            style = MaterialTheme.typography.titleSmall,
                            color = EwColors.TextPrimary,
                        )
                    }
                    OutlinedTextField(
                        value = uriInput,
                        onValueChange = { uriInput = it },
                        placeholder = { Text("ewpair://v1?token=ewt_…", color = EwColors.TextMuted) },
                        singleLine = true,
                        colors = fieldColors,
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedButton(
                        onClick = {
                            PairingParser.parse(uriInput)
                                .onSuccess { verifyAndSave(it) }
                                .onFailure { errorMsg = it.message }
                        },
                        enabled = !busy && uriInput.isNotBlank(),
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(48.dp),
                        shape = RoundedCornerShape(12.dp),
                        border = BorderStroke(1.dp, EwColors.Hairline),
                        colors = ButtonDefaults.outlinedButtonColors(
                            contentColor = EwColors.TextPrimary,
                            disabledContentColor = EwColors.TextMuted,
                        ),
                    ) {
                        Text("Anslut med länk", style = MaterialTheme.typography.labelLarge)
                    }
                }
            }

            // Collapsible manual configuration (keeps first screen calm and uncluttered)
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
                            .clickable { showManual = !showManual }
                            .padding(horizontal = 18.dp, vertical = 16.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Text(
                                text = "Manuell konfiguration",
                                style = MaterialTheme.typography.titleSmall,
                                color = EwColors.TextPrimary,
                            )
                            Text(
                                text = "Ange serveradress och enhetstoken separat",
                                style = MaterialTheme.typography.bodySmall,
                                color = EwColors.TextSecondary,
                            )
                        }
                        Icon(
                            imageVector = if (showManual) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore,
                            contentDescription = if (showManual) "Dölj" else "Visa",
                            tint = EwColors.TextSecondary,
                        )
                    }

                    AnimatedVisibility(
                        visible = showManual,
                        enter = expandVertically() + fadeIn(),
                        exit = shrinkVertically() + fadeOut(),
                    ) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(start = 18.dp, end = 18.dp, bottom = 18.dp),
                            verticalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            HorizontalDivider(color = EwColors.Hairline)
                            Spacer(modifier = Modifier.height(2.dp))
                            OutlinedTextField(
                                value = remoteUrl,
                                onValueChange = { remoteUrl = it },
                                label = { Text("Extern adress (HTTPS)") },
                                placeholder = { Text("https://din-domän.se/m", color = EwColors.TextMuted) },
                                singleLine = true,
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                                colors = fieldColors,
                                shape = RoundedCornerShape(12.dp),
                                modifier = Modifier.fillMaxWidth(),
                            )
                            OutlinedTextField(
                                value = localUrl,
                                onValueChange = { localUrl = it },
                                label = { Text("Lokal adress (valfri)") },
                                placeholder = { Text("http://energywizard.local:8502", color = EwColors.TextMuted) },
                                singleLine = true,
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                                colors = fieldColors,
                                shape = RoundedCornerShape(12.dp),
                                modifier = Modifier.fillMaxWidth(),
                            )
                            OutlinedTextField(
                                value = token,
                                onValueChange = { token = it },
                                label = { Text("Enhetstoken (ewt_…)") },
                                singleLine = true,
                                visualTransformation = if (tokenVisible) VisualTransformation.None else PasswordVisualTransformation(),
                                trailingIcon = {
                                    IconButton(onClick = { tokenVisible = !tokenVisible }) {
                                        Icon(
                                            imageVector = if (tokenVisible) Icons.Rounded.VisibilityOff else Icons.Rounded.Visibility,
                                            contentDescription = if (tokenVisible) "Dölj token" else "Visa token",
                                            tint = EwColors.TextSecondary,
                                        )
                                    }
                                },
                                colors = fieldColors,
                                shape = RoundedCornerShape(12.dp),
                                modifier = Modifier.fillMaxWidth(),
                            )
                            Button(
                                onClick = {
                                    PairingParser.validateManual(token, localUrl, remoteUrl)
                                        .onSuccess { verifyAndSave(it) }
                                        .onFailure { errorMsg = it.message }
                                },
                                enabled = !busy,
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(48.dp),
                                shape = RoundedCornerShape(12.dp),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = EwColors.SurfaceElevated,
                                    contentColor = EwColors.TextPrimary,
                                ),
                            ) {
                                Text("Verifiera och spara", style = MaterialTheme.typography.labelLarge)
                            }
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(12.dp))
        }
    }
}

@Composable
private fun QrScannerPreview(modifier: Modifier, onQrScanned: (String) -> Unit) {
    val lifecycleOwner = LocalLifecycleOwner.current
    val executor = remember { Executors.newSingleThreadExecutor() }
    var handled by remember { mutableStateOf(false) }
    DisposableEffect(Unit) { onDispose { executor.shutdown() } }

    Box(modifier = modifier.background(Color.Black)) {
        AndroidView(
            modifier = Modifier.fillMaxSize(),
            factory = { ctx ->
                val previewView = PreviewView(ctx)
                val cameraProviderFuture = ProcessCameraProvider.getInstance(ctx)
                cameraProviderFuture.addListener({
                    val provider = cameraProviderFuture.get()
                    val preview = Preview.Builder().build().also { it.setSurfaceProvider(previewView.surfaceProvider) }
                    val scanner = BarcodeScanning.getClient()
                    val analysis = ImageAnalysis.Builder()
                        .setTargetResolution(Size(1280, 720))
                        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                        .build()
                    analysis.setAnalyzer(executor) { proxy ->
                        val mediaImage = proxy.image
                        if (mediaImage != null && !handled) {
                            scanner.process(InputImage.fromMediaImage(mediaImage, proxy.imageInfo.rotationDegrees))
                                .addOnSuccessListener { barcodes ->
                                    val qr = barcodes.firstOrNull {
                                        it.format == Barcode.FORMAT_QR_CODE && !it.rawValue.isNullOrBlank()
                                    }?.rawValue
                                    if (qr != null && !handled) {
                                        handled = true
                                        onQrScanned(qr)
                                    }
                                }
                                .addOnCompleteListener { proxy.close() }
                        } else {
                            proxy.close()
                        }
                    }
                    try {
                        provider.unbindAll()
                        provider.bindToLifecycle(lifecycleOwner, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
                    } catch (_: Exception) {
                    }
                }, ContextCompat.getMainExecutor(ctx))
                previewView
            }
        )

        // Crisp emerald viewfinder frame overlay
        Canvas(modifier = Modifier.fillMaxSize()) {
            val boxSize = size.minDimension * 0.64f
            val left = (size.width - boxSize) / 2f
            val top = (size.height - boxSize) / 2f
            val right = left + boxSize
            val bottom = top + boxSize
            val corner = 26.dp.toPx()
            val stroke = 3.5.dp.toPx()
            val color = EwColors.Emerald

            // Top-left
            drawLine(color, Offset(left, top), Offset(left + corner, top), strokeWidth = stroke, cap = StrokeCap.Round)
            drawLine(color, Offset(left, top), Offset(left, top + corner), strokeWidth = stroke, cap = StrokeCap.Round)
            // Top-right
            drawLine(color, Offset(right, top), Offset(right - corner, top), strokeWidth = stroke, cap = StrokeCap.Round)
            drawLine(color, Offset(right, top), Offset(right, top + corner), strokeWidth = stroke, cap = StrokeCap.Round)
            // Bottom-left
            drawLine(color, Offset(left, bottom), Offset(left + corner, bottom), strokeWidth = stroke, cap = StrokeCap.Round)
            drawLine(color, Offset(left, bottom), Offset(left, bottom - corner), strokeWidth = stroke, cap = StrokeCap.Round)
            // Bottom-right
            drawLine(color, Offset(right, bottom), Offset(right - corner, bottom), strokeWidth = stroke, cap = StrokeCap.Round)
            drawLine(color, Offset(right, bottom), Offset(right, bottom - corner), strokeWidth = stroke, cap = StrokeCap.Round)
        }
    }
}
