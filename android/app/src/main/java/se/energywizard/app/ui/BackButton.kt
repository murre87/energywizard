package se.energywizard.app.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import se.energywizard.app.ui.theme.EwColors

// Tillbaka-knapp (Emil 2027-01-01): den nakna pilen satt för tätt mot
// titeln och såg ful ut. Nu en lugn cirkelyta med kant, 44 dp träffyta
// och tydligt avstånd till texten bredvid (avståndet sätts av raden).
@Composable
fun EwBackButton(onClick: () -> Unit) {
    Surface(
        shape = CircleShape,
        color = EwColors.Surface,
        border = BorderStroke(1.dp, EwColors.Hairline),
        shadowElevation = 1.dp,
    ) {
        IconButton(onClick = onClick, modifier = Modifier.size(44.dp)) {
            Icon(
                imageVector = Icons.AutoMirrored.Rounded.ArrowBack,
                contentDescription = "Tillbaka",
                tint = EwColors.TextPrimary,
                modifier = Modifier.size(22.dp),
            )
        }
    }
}
