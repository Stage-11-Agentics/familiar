package ai.stage11.familiar

import ai.stage11.familiar.protocol.LinkState
import ai.stage11.familiar.protocol.MenuDrawer
import ai.stage11.familiar.protocol.OpusFrame
import androidx.compose.runtime.State
import ai.stage11.familiar.protocol.Phase
import ai.stage11.familiar.protocol.RulesText
import ai.stage11.familiar.protocol.Sessions
import ai.stage11.familiar.protocol.Tech
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlinx.coroutines.delay

/**
 * *(w17, Atin, Dec 4, 9:23 AM: "I don't see a menu icon in the top corner")* The iPhone's Menu on the Pixel
 * (ios/Familiar/MenuView.swift; PROTOCOL.md, the Menu): the key at the top left opens a sheet over the whole screen.
 * Live, it holds the Schedule, New cards, Transcript and Tech rows, END SESSION and the last line (build and agent;
 * server and link); on the start screen the Schedule, New cards and the last line. Transcript, Tech and New cards open
 * in its place with `← MENU`. The Pixel keeps none of the iPhone's four other settings, so it draws none of them.
 */
object Drawer {
    const val MENU = MenuDrawer.MENU
    const val TRANSCRIPT = MenuDrawer.TRANSCRIPT
    const val TECH = MenuDrawer.TECH
    const val NEW_CARDS = MenuDrawer.NEW_CARDS
    /** The sheet comes down in this long; END SESSION takes no tap until it rests. */
    const val OPENING_MS = 250
    const val CLOSING_MS = 200
}

/**
 * The sheet's state for the process ([MenuDrawer], tested in `protocol/`), as [scheduleView] is: a speaker's request
 * for no AIs closes it as it arrives (Familiar's `askArrived`), in front or not. [menuShown] is what the screen draws.
 */
val menuDrawer = MenuDrawer()
private val shownState = mutableStateOf<String?>(null).also { state -> menuDrawer.onChange = { state.value = it } }
val menuShown: State<String?> get() = shownState

/** The Menu key: the three-line mark in a key of 40 x 28, filled white while the sheet shows (`menu.open`). */
@Composable
fun MenuKey(open: Boolean, paused: Boolean, onClick: () -> Unit) {
    val fill = if (open) Theme.invBg else if (paused) androidx.compose.ui.graphics.Color.Black else Theme.chip
    val ink = if (open) Theme.invFg else if (paused) androidx.compose.ui.graphics.Color.White else Theme.text
    val edge = if (open) Theme.invBg else if (paused) androidx.compose.ui.graphics.Color.White else Theme.edge
    Box(Modifier.size(44.dp, 40.dp).clickable(onClick = onClick).testTag("menu.open")
            .semantics { stateDescription = if (open) "open" else "closed" },
        contentAlignment = Alignment.Center) {
        Column(Modifier.size(40.dp, 28.dp).background(fill).border(1.dp, edge),
               verticalArrangement = Arrangement.spacedBy(3.dp, Alignment.CenterVertically),
               horizontalAlignment = Alignment.CenterHorizontally) {
            repeat(3) { Box(Modifier.size(15.dp, 2.dp).background(ink)) }
        }
    }
}

/** The sheet: its bar, then the Menu, or the Transcript, Tech or New cards in its place. */
@Composable
fun MenuSheet(s: UiState, drawer: String, onDrawer: (String?) -> Unit) {
    val live = s.phase == Phase.RECORDING
    var atRest by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        delay(Drawer.OPENING_MS + 30L)
        atRest = true
    }
    // *(the Merge Captain on f3b0327d, 2; the iPhone's AskWaiting)* An ask for no AIs waiting in the feed under it.
    val askWaiting = live && s.feed.any { it.ask?.open == true }
    // Ended (by End here, the server or another phone), the live views go: the Menu stays, as the start screen's.
    LaunchedEffect(live) { if (!live && (drawer == Drawer.TRANSCRIPT || drawer == Drawer.TECH)) onDrawer(Drawer.MENU) }
    BackHandler { onDrawer(if (drawer == Drawer.MENU) null else Drawer.MENU) }
    // Opaque, and it takes every touch: nothing under it can be tapped while it shows.
    Column(Modifier.fillMaxSize().background(Theme.surface).windowInsetsPadding(WindowInsets.safeDrawing)
               .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) {}
               .testTag("$drawer.view")) {
        Row(Modifier.fillMaxWidth().height(56.dp).padding(horizontal = 12.dp).footRule(Theme.edge),
            verticalAlignment = Alignment.CenterVertically) {
            val back = drawer != Drawer.MENU
            BarKey(if (back) "← MENU" else "✕ CLOSE", if (back) "menu.back" else "drawer.close") {
                if (back) onDrawer(Drawer.MENU) else menuDrawer.closeKey()
            }
            Spacer(Modifier.weight(1f))
            if (askWaiting) {
                // In the label's place, in the accent: a tap closes the sheet onto the ask and its LEAVE.
                Box(Modifier.height(40.dp).clickable { menuDrawer.close() }.testTag("menu.leave_ask"),
                    contentAlignment = Alignment.Center) {
                    Caption(RulesText.WAITING, size = 12f, color = Theme.accent)
                }
            } else if (s.speaking != null) {
                BarKey("STOP", "speech.stop", accent = true) { Familiar.stopSpeech() }
            } else {
                Text(barLabel(s, drawer), style = Theme.mono(12f, FontWeight.SemiBold, 0.72f), color = Theme.text2,
                     maxLines = 1, modifier = Modifier.testTag("menu.label"))
            }
        }
        Box(Modifier.weight(1f).fillMaxWidth()) {
            when (drawer) {
                Drawer.TRANSCRIPT -> TranscriptView(s.view.lines)
                Drawer.TECH -> TechView(s)
                Drawer.NEW_CARDS -> NewCardsView(s)
                else -> MenuView(s, live, atRest, onDrawer)
            }
        }
    }
}

/** At the bar's right: when the session began, or the view's name (`TRANSCRIPT · 212`, `TECH · $0.412`). */
private fun barLabel(s: UiState, drawer: String): String = when (drawer) {
    Drawer.TRANSCRIPT -> "TRANSCRIPT · ${s.view.lines.size}"
    Drawer.TECH -> "TECH · " + String.format(Locale.US, "$%.3f", s.view.spend ?: 0.0)
    Drawer.NEW_CARDS -> "NEW CARDS"
    else -> if (s.phase == Phase.RECORDING && s.startedAtMillis > 0) {
        "SINCE " + DateTimeFormatter.ofPattern("h:mm a", Locale.US)
            .format(Instant.ofEpochMilli(s.startedAtMillis).atZone(ZoneId.systemDefault()))
    } else ""
}

@Composable
private fun BarKey(label: String, tag: String, accent: Boolean = false, onClick: () -> Unit) {
    Box(Modifier.size(118.dp, 40.dp).background(if (accent) Theme.accent else Theme.chip)
            .border(1.dp, if (accent) Theme.accent else Theme.edge).clickable(onClick = onClick).testTag(tag),
        contentAlignment = Alignment.Center) {
        Text(label, style = Theme.mono(12f, FontWeight.Bold, 0.72f), color = if (accent) Theme.onAccent else Theme.text,
             maxLines = 1)
    }
}

/** The Menu itself: one page, no scroll. */
@Composable
private fun MenuView(s: UiState, live: Boolean, atRest: Boolean, onDrawer: (String?) -> Unit) {
    Column(Modifier.fillMaxSize().padding(horizontal = 12.dp)) {
        ScheduleDoor {
            onDrawer(null)
            scheduleView.open(Schedule.state.value.programme, Instant.now())
        }
        LinkRow("New cards", newCardsSummary(s), "newcards.open") { onDrawer(Drawer.NEW_CARDS) }
        if (live) {
            val lines = s.view.lines.size
            LinkRow("Transcript", if (lines == 1) "1 line" else "$lines lines", "transcript.open") {
                onDrawer(Drawer.TRANSCRIPT)
            }
            LinkRow("Tech", Tech.linkWords(s.link) + " · " + String.format(Locale.US, "$%.3f", s.view.spend ?: 0.0),
                    "tech.open") { onDrawer(Drawer.TECH) }
            Spacer(Modifier.height(8.dp))
            Row(Modifier.fillMaxWidth().height(64.dp).border(1.dp, Theme.ink)
                    .clickable {
                        // The sheet arrives under a finger: END SESSION takes no tap until it rests.
                        if (atRest) {
                            onDrawer(null)
                            Familiar.end()
                        }
                    }.testTag("session.end"),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(14.dp, Alignment.CenterHorizontally)) {
                Box(Modifier.size(14.dp).background(Theme.ink))
                Text("END SESSION", style = Theme.mono(14f, FontWeight.Bold, 1.1f), color = Theme.ink)
            }
            Spacer(Modifier.height(28.dp))   // the iPhone's line under END SESSION: room kept, so nothing moves
        }
        Spacer(Modifier.weight(1f))
        LastLine(s, live)
    }
}

/** A row that opens a view in the Menu's place: its name, what it holds, `OPEN →`. */
@Composable
private fun LinkRow(name: String, value: String, tag: String, onOpen: () -> Unit) {
    Row(Modifier.fillMaxWidth().height(48.dp).footRule().clickable(onClick = onOpen).testTag(tag),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(name, style = Theme.sans(17f, FontWeight.Medium), color = Theme.text)
        Text(value.uppercase(Locale.US), style = Theme.mono(11f, FontWeight.SemiBold, 0.66f), color = Theme.text2,
             maxLines = 1, overflow = TextOverflow.Ellipsis, textAlign = TextAlign.End, modifier = Modifier.weight(1f))
        Text("OPEN →", style = Theme.mono(12f, FontWeight.SemiBold, 0.72f), color = Theme.text)
    }
}

/** New cards' value: `VIBRATE · NORMAL · DEEP NORMAL`, `SILENT · MORE · DEEP OFF`. */
private fun newCardsSummary(s: UiState): String =
    "${if (s.buzz == Familiar.ON) "Vibrate" else "Silent"} · ${s.cards} · deep ${s.deep}"

/** The last line: `FAMILIAR 0.1 (1) · GREGOROVICH` at the left, `ATLAS :8795 · LINK LIVE` at the right. */
@Composable
private fun LastLine(s: UiState, live: Boolean) {
    val left = "Familiar ${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE}) · ${RulesText.agentName(s.view.agent)}"
    val right = Tech.serverShort(s.server) + if (live) " · " + Tech.linkWords(s.link) else ""
    Row(Modifier.fillMaxWidth().height(24.dp).headRule(), verticalAlignment = Alignment.CenterVertically) {
        Text(left.uppercase(Locale.US), style = Theme.mono(10f, tracking = 0.6f), color = Theme.text2, maxLines = 1,
             modifier = Modifier.weight(1f).testTag("menu.version"))
        Text(right.uppercase(Locale.US), style = Theme.mono(10f, tracking = 0.6f), color = Theme.text2, maxLines = 1,
             modifier = Modifier.testTag("menu.server"))
    }
}

/**
 * The Transcript: every final line of this session, oldest first, opened at the newest. It follows the newest only
 * while its end is in view: moved back by hand, a line that arrives moves nothing on screen.
 */
@Composable
private fun TranscriptView(lines: List<String>) {
    val list = rememberLazyListState(initialFirstVisibleItemIndex = (lines.size - 1).coerceAtLeast(0))
    val atEnd by remember {
        derivedStateOf {
            val last = list.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: -1
            last >= list.layoutInfo.totalItemsCount - 2
        }
    }
    LaunchedEffect(lines.size) { if (atEnd && lines.isNotEmpty()) list.scrollToItem(lines.size - 1) }
    if (lines.isEmpty()) {
        Text("Nothing heard yet in this session.", style = Theme.sans(15f), color = Theme.text2,
             modifier = Modifier.padding(16.dp))
        return
    }
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp), state = list,
               verticalArrangement = Arrangement.spacedBy(10.dp)) {
        itemsIndexed(lines) { _, line ->
            Text(line, style = Theme.sans(17f), color = Theme.text, modifier = Modifier.padding(vertical = 2.dp))
        }
    }
}

/** Tech: the link, the server, the session, the microphone and the spend, then the listener's requests, newest first. */
@Composable
private fun TechView(s: UiState) {
    val link = when (s.link) {
        LinkState.LIVE -> if (s.codec == OpusFrame.CODEC) "LIVE · OPUS" else "LIVE · PCM"
        LinkState.CONNECTING -> "CONNECTING"
        LinkState.OFFLINE -> "OFFLINE · KEPT ON PHONE"
    }
    val mic = s.hearing.name.replace('_', ' ') + (s.hearingWhy?.let { " · $it" } ?: "")
    val agentMode = "${RulesText.agentName(s.view.agent)} · ${s.view.mode ?: "—"}${if (s.offRecord) " · off the record" else ""}"
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 12.dp)) {
        item { TechRow("Link", link) }
        item { TechRow("Server", s.server) }
        item { TechRow("Session", s.view.sessionId ?: "—") }
        item { TechRow("Agent · mode", agentMode.uppercase(Locale.US)) }
        item { TechRow("Microphone", mic.uppercase(Locale.US)) }
        item { TechRow("Spend", String.format(Locale.US, "$%.4f", s.view.spend ?: 0.0)) }
        item {
            Caption("Listener", size = 11f, modifier = Modifier.padding(top = 16.dp, bottom = 6.dp))
        }
        if (s.view.requests.isEmpty()) {
            item {
                Text("No listener reports in this session yet. A server from before wave 5 never sends them.",
                     style = Theme.sans(14f), color = Theme.text2)
            }
        }
        itemsIndexed(s.view.requests) { _, line ->
            Text(line, style = Theme.mono(11f, tracking = 0.4f), color = Theme.text,
                 modifier = Modifier.fillMaxWidth().footRule().padding(vertical = 8.dp))
        }
    }
}

@Composable
private fun TechRow(name: String, value: String) {
    Row(Modifier.fillMaxWidth().footRule().padding(vertical = 12.dp), verticalAlignment = Alignment.Top,
        horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(name, style = Theme.sans(15f, FontWeight.Medium), color = Theme.text, modifier = Modifier.width(110.dp))
        Text(value, style = Theme.mono(12f, FontWeight.SemiBold, 0.4f), color = Theme.text2, modifier = Modifier.weight(1f))
    }
}

/**
 * NEW CARDS: Vibrate ON or OFF (a buzz for each new card, at most one every 10 s), How many FEWER, NORMAL or MORE and
 * Deeper cards OFF, FEWER, NORMAL or MORE (both sent to the session's server at once and on every link as `prefs`).
 */
@Composable
private fun NewCardsView(s: UiState) {
    Column(Modifier.fillMaxSize().padding(horizontal = 12.dp)) {
        SettingRow("Vibrate", "buzz", listOf(
            Triple("On", Familiar.ON, "A buzz for each new card"),
            Triple("Off", Familiar.OFF, "New cards come silently"),
        ), s.buzz, width = 88.dp) { Familiar.setBuzz(it) }
        SettingRow("How many", "volume", listOf(
            Triple("Fewer", "fewer", "Only the strongest"),
            Triple("Normal", Familiar.NORMAL, "The usual amount"),
            Triple("More", "more", "Anything worth a look"),
        ), s.cards, width = 72.dp) { Familiar.setCards(cards = it) }
        SettingRow("Deeper cards", "deep", listOf(
            Triple("Off", Familiar.OFF, "Only the quick cards"),
            Triple("Fewer", "fewer", "The stronger model, less often"),
            Triple("Normal", Familiar.NORMAL, "The stronger model's cards"),
            Triple("More", "more", "The stronger model, more often"),
        ), s.deep, width = null) { Familiar.setCards(deep = it) }
        Text("At most one buzz every ${Familiar.BUZZ_EVERY_MS / 1000} s, with the phone locked too. How many and " +
             "Deeper cards (how often the stronger model looks) go to the server at once.",
             style = Theme.sans(13f), color = Theme.text2,
             modifier = Modifier.fillMaxWidth().padding(top = 12.dp).testTag("newcards.note"))
    }
}

/**
 * One setting's row, as the iPhone's: its name and one line that says what the chosen cell does, then its cells
 * (`setting.<id>.<value>`, state `on` for the chosen). `width` null: the cells go under the name, one strip in equal
 * shares (Deeper cards' four).
 */
@Composable
private fun SettingRow(name: String, id: String, cells: List<Triple<String, String, String>>, chosen: String,
                       width: Dp?, pick: (String) -> Unit) {
    val help = cells.firstOrNull { it.second == chosen }?.third.orEmpty()
    val label = @Composable { modifier: Modifier ->
        Column(modifier) {
            Text(name, style = Theme.sans(17f, FontWeight.Medium), color = Theme.text, maxLines = 1)
            Text(help, style = Theme.sans(13f), color = Theme.text2, maxLines = 1, overflow = TextOverflow.Ellipsis,
                 modifier = Modifier.testTag("setting.$id.help"))
        }
    }
    val strip = @Composable { modifier: Modifier ->
        Row(modifier.height(46.dp).border(1.dp, Theme.edge).padding(1.dp)) {
            cells.forEachIndexed { index, (word, value, _) ->
                val on = value == chosen
                if (index > 0) Box(Modifier.width(1.dp).fillMaxHeight().background(Theme.edge))
                Box(Modifier.then(if (width != null) Modifier.width(width) else Modifier.weight(1f)).fillMaxHeight()
                        .background(if (on) Theme.invBg else androidx.compose.ui.graphics.Color.Transparent)
                        .clickable { pick(value) }.testTag("setting.$id.$value")
                        .semantics { stateDescription = if (on) "on" else "off" },
                    contentAlignment = Alignment.Center) {
                    Text(word.uppercase(Locale.US), style = Theme.mono(12f, FontWeight.SemiBold, 0.72f),
                         color = if (on) Theme.invFg else Theme.text, maxLines = 1)
                }
            }
        }
    }
    if (width != null) {
        Row(Modifier.fillMaxWidth().height(58.dp).footRule(), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            label(Modifier.weight(1f))
            strip(Modifier)
        }
    } else {
        Column(Modifier.fillMaxWidth().height(106.dp).footRule(), verticalArrangement = Arrangement.Center) {
            label(Modifier)
            Spacer(Modifier.height(6.dp))
            strip(Modifier.fillMaxWidth())
        }
    }
}

/**
 * *(the iPhone's TalkKey)* At the right end of the agent line while a session is live: START TALK, outlined, sends
 * `mode` `talk` with no talk; in talk mode TALK MODE · END in the accent sends `casual`. Nothing for 1 s after his last
 * tap on it (`talk.toggle`, state `casual` or `talk`).
 */
@Composable
fun TalkKey(mode: String?) {
    val on = mode == Sessions.TALK
    var tappedAt by remember { mutableLongStateOf(0L) }
    Box(Modifier.width(132.dp).height(24.dp).background(if (on) Theme.accent else Theme.chip)
            .border(1.dp, if (on) Theme.accent else Theme.edge)
            .clickable {
                val now = System.currentTimeMillis()
                if (now - tappedAt >= 1_000) {
                    tappedAt = now
                    Familiar.tapTalk()
                }
            }
            .testTag("talk.toggle").semantics { stateDescription = if (on) "talk" else "casual" },
        contentAlignment = Alignment.Center) {
        Text(if (on) "TALK MODE · END" else "START TALK", style = Theme.mono(11f, FontWeight.Bold, 0.66f),
             color = if (on) Theme.onAccent else Theme.text, maxLines = 1)
    }
}
