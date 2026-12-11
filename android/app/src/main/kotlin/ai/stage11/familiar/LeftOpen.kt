package ai.stage11.familiar

import ai.stage11.familiar.protocol.Clock
import ai.stage11.familiar.protocol.Frame
import ai.stage11.familiar.protocol.LeftOpen
import ai.stage11.familiar.protocol.LocalSession
import ai.stage11.familiar.protocol.ScheduleBoard
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import java.time.Instant
import java.time.ZoneId
import java.util.Locale

/**
 * *(w12)* "01 / Session left open", as the iPhone draws it (`ios/Familiar/LeftOpenView.swift`): a session the app was
 * closed in while it recorded, as the launch found it. Nothing is heard and nothing is sent until one of two keys:
 * RESUME goes on with the same session, input and all; END finishes it with what the phone holds, the input never
 * opened. Every row has a fixed height, so nothing moves.
 */
@Composable
fun LeftOpenScreen(open: LeftOpen?, onResume: () -> Unit, onEnd: () -> Unit) {
    val zone = ZoneId.systemDefault()
    // The day and "Began" change at midnight: read on a clock, not once (PU4).
    val now = clockAt(zone) { ScheduleBoard.midnight(it, zone) }
    val day = Clock.format(now, "EEE, MMM d", zone).uppercase(Locale.US)
    val began = open?.let { LocalSession.millis(it.beganAt) }?.let { Clock.beganAt(Instant.ofEpochMilli(it), now, zone) }
    fun length(samples: Long?) = Clock.duration((samples ?: 0) / Frame.SAMPLE_RATE)
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())
                   .padding(start = 18.dp, end = 18.dp, top = 18.dp, bottom = 8.dp)) {
            Caption("01 / Session left open · $day")
            Row(Modifier.padding(vertical = 18.dp), verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Square(SquareFill.EMPTY, 14.dp)
                Text("NOTHING IS RECORDING", style = Theme.mono(15f, FontWeight.Bold, 0.9f), color = Theme.text)
            }
            Text("A session is still open", style = Theme.sans(28f, FontWeight.SemiBold), color = Theme.text,
                 modifier = Modifier.padding(bottom = 10.dp))
            Text("The app closed while it was recording. It hears nothing until you resume. End finishes the session " +
                 "with what this phone holds.", style = Theme.sans(15f), color = Theme.text2,
                 modifier = Modifier.padding(bottom = 14.dp))
            ZoneHeading("A", "The session")
            Fact("Began", began ?: "—")
            Fact("On this phone", length(open?.recordedSamples))
            Fact("Not yet sent", length(open?.unsentSamples))
        }
        Row(Modifier.fillMaxWidth().headRule().padding(horizontal = 18.dp, vertical = 14.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(Modifier.weight(1f)) { WideKey("RESUME", inverted = true, onClick = onResume) }
            Box(Modifier.weight(1f)) { WideKey("END", inverted = false, onClick = onEnd) }
        }
    }
}

@Composable
private fun Fact(label: String, value: String) {
    Row(Modifier.fillMaxWidth().height(48.dp).footRule(), verticalAlignment = Alignment.CenterVertically) {
        Caption(label)
        Spacer(Modifier.weight(1f))
        Text(value.uppercase(Locale.US), style = Theme.mono(15f, FontWeight.SemiBold, 0.9f), color = Theme.text,
             maxLines = 1)
    }
}

/** The screen's large key (76): white with dark words, or the chip's grey with an edge. */
@Composable
fun WideKey(label: String, inverted: Boolean, onClick: () -> Unit) {
    Box(
        Modifier.fillMaxWidth().height(76.dp).background(if (inverted) Theme.invBg else Theme.chip)
            .border(1.dp, if (inverted) Theme.invBg else Theme.edge).clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(label, style = Theme.mono(18f, FontWeight.Bold, 18f * 0.08f),
             color = if (inverted) Theme.invFg else Theme.text, maxLines = 1)
    }
}
