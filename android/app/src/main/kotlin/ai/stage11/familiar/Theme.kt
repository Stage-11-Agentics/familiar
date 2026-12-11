package ai.stage11.familiar

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.util.Locale
import kotlin.math.sqrt

/** Datasheet Mono, as the iPhone sets it (`ios/Familiar/Theme.swift`, 0.8): the same palette and type. */
object Theme {
    val surface = Color(0xFF111214)
    val field = Color(0xFF0C0D0F)
    val chip = Color(0xFF1A1B1F)
    val edge = Color(0xFF2C2E33)
    val ruleSoft = Color(0xFF1F2024)
    val ink = Color.White
    val text = Color.White.copy(alpha = 0.92f)
    val text2 = Color.White.copy(alpha = 0.58f)
    val dim = Color.White.copy(alpha = 0.40f)
    val accent = Color(0xFFFF4F1F)
    /** The record dot: red, as recording reads everywhere; the accent says what needs him (NOT HEARING). */
    val recording = Color(0xFFFF3B30)
    val onAccent = Color(0xFF111214)
    val invBg = Color.White
    val invFg = Color(0xFF111214)

    fun mono(size: Float, weight: FontWeight = FontWeight.Medium, tracking: Float = 0f) =
        TextStyle(fontFamily = FontFamily.Monospace, fontSize = size.sp, fontWeight = weight, letterSpacing = tracking.sp)

    fun sans(size: Float, weight: FontWeight = FontWeight.Normal) =
        TextStyle(fontFamily = FontFamily.Default, fontSize = size.sp, fontWeight = weight,
                  lineHeight = (size * 1.3f).sp)
}

/** The small uppercase mono label (`.lbl`): tracked at 6 percent of its size. */
@Composable
fun Caption(text: String, size: Float = 10.5f, color: Color = Theme.text2, modifier: Modifier = Modifier) {
    Text(text.uppercase(Locale.US), style = Theme.mono(size, tracking = size * 0.06f), color = color, maxLines = 1,
         modifier = modifier)
}

/** A square marker (`.sq`): outlined, filled, or live (accent). */
enum class SquareFill { EMPTY, ON, LIVE }

@Composable
fun Square(fill: SquareFill = SquareFill.EMPTY, size: Dp = 9.dp) {
    val line = if (fill == SquareFill.LIVE) Theme.accent else Theme.ink
    val body = when (fill) {
        SquareFill.LIVE -> Theme.accent
        SquareFill.ON -> Theme.ink
        SquareFill.EMPTY -> Color.Transparent
    }
    Box(Modifier.size(size).background(body).border(1.dp, line))
}

/** A zone heading: a lettered box, a title, and a rule to the edge. */
@Composable
fun ZoneHeading(letter: String, title: String) {
    Row(Modifier.fillMaxWidth().padding(top = 18.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        LetterBox(letter)
        Caption(title)
        Box(Modifier.weight(1f).height(1.dp).background(Theme.edge))
    }
}

@Composable
fun LetterBox(letter: String) {
    Box(Modifier.size(16.dp).border(1.dp, Theme.ink), contentAlignment = Alignment.Center) {
        Text(letter, style = Theme.mono(10f, FontWeight.SemiBold), color = Theme.text)
    }
}

/** A rule along a view's foot (the iPhone's 1 pt overlay). */
fun Modifier.footRule(color: Color = Theme.ruleSoft): Modifier = drawBehind {
    drawRect(color, topLeft = Offset(0f, size.height - 1.dp.toPx()), size = size.copy(height = 1.dp.toPx()))
}

/** A rule along a view's head. */
fun Modifier.headRule(color: Color = Theme.edge): Modifier = drawBehind {
    drawRect(color, size = size.copy(height = 1.dp.toPx()))
}

/**
 * Off the record (the iPhone's w7 stripes, Atin, Nov 30: "a white and black striped outline ... the stripes run at a
 * 45-degree angle"): black and white stripes rising at 45 degrees, 5 dp wide across. Static and opaque.
 */
object Stripes {
    val width = 5.dp

    fun DrawScope.stripes() {
        drawRect(Color.Black)
        val band = width.toPx() * sqrt(2f)
        val period = band * 2
        val h = size.height
        val path = Path()
        var c = -period - h
        while (c < size.width + h) {
            path.moveTo(c, 0f)
            path.lineTo(c + band, 0f)
            path.lineTo(c + band - h, h)
            path.lineTo(c - h, h)
            path.close()
            c += period
        }
        drawPath(path, Color(0xFFE6E6E6))
    }
}

/** The whole view in stripes, under its content. */
fun Modifier.striped(): Modifier = drawBehind { with(Stripes) { stripes() } }

/** An edge of stripes, `width` wide, inside the view's bounds (off the record). */
fun Modifier.stripedEdge(width: Dp): Modifier = drawWithContent {
    drawContent()
    val w = width.toPx()
    val ring = Path().apply {
        addRect(androidx.compose.ui.geometry.Rect(0f, 0f, size.width, size.height))
        addRect(androidx.compose.ui.geometry.Rect(w, w, size.width - w, size.height - w))
        fillType = androidx.compose.ui.graphics.PathFillType.EvenOdd
    }
    clipPath(ring) { with(Stripes) { stripes() } }
}
