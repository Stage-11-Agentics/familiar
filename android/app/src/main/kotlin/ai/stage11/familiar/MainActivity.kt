package ai.stage11.familiar

import ai.stage11.familiar.protocol.Hearing
import ai.stage11.familiar.protocol.LinkState
import ai.stage11.familiar.protocol.Offer
import ai.stage11.familiar.protocol.Phase
import ai.stage11.familiar.protocol.Sessions
import android.Manifest
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Text
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import ai.stage11.familiar.protocol.Item
import ai.stage11.familiar.protocol.Markdown
import ai.stage11.familiar.protocol.OpusFrame
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.tween
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import ai.stage11.familiar.protocol.NoAIsAsk
import ai.stage11.familiar.protocol.NoAIsLeave
import ai.stage11.familiar.protocol.RulesText
import android.os.Build
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.width
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.ExperimentalComposeUiApi
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.testTagsAsResourceId
import java.time.Instant
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// *(w17)* The iPhone 0.8's palette (`Theme`): what needs him (NOT HEARING, a refusal) is in the accent, never yellow;
// off the record is black and white stripes.
private val Ground = Theme.surface
private val Rule = Theme.edge
private val Ink = Theme.text
private val Muted = Theme.text2
private val Live = Theme.accent
private val Warn = Theme.accent
private val Mono = FontFamily.Monospace

/**
 * *(w15)* The last tap on an ask's notification (its `Surface.seq`) the feed scrolled to: once per tap, for the
 * process, as the seq is (a recreated screen does not scroll to it again).
 */
private var surfaceScrolled = 0

class MainActivity : ComponentActivity() {
    /** *(w17)* The app went to the background since it was last in front: an open Schedule is drawn again then. */
    private var wasAway = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Only a fresh launch takes its intent: a recreated activity (a rotation, a theme change) keeps the one that
        // launched it, whose notification tap was taken then (a fresh tap comes through onNewIntent).
        if (savedInstanceState == null) takeServer(intent)
        Schedule.init(applicationContext)
        // No microphone here: a launch never turns it on (a recording left open waits for RESUME or END).
        setContent { Screen() }
    }

    // In front with the screen on: only then are cards seen (`rendered`), and only then may the service start.
    override fun onResume() {
        super.onResume()
        Familiar.visible(true)
        // *(w17)* The programme is asked for at each return to the front (a 304 when it is the one held).
        Schedule.refresh(Familiar.server(), "front")
        if (wasAway && scheduleView.open) scheduleView.redraw(Schedule.state.value.programme, Instant.now())
        wasAway = false
    }

    override fun onPause() {
        Familiar.visible(false)
        super.onPause()
    }

    override fun onStop() {
        wasAway = true
        super.onStop()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        takeServer(intent)
    }

    /**
     * Debug builds take a test server from adb: `am start -n ai.stage11.familiar/.MainActivity --es server wss://…`,
     * and *(w15)* `--ez reset_rules true` asks the day's badges and the notifications' line again. *(w15)* A tap on a
     * no-AIs notification brings its card into view.
     */
    private fun takeServer(intent: Intent?) {
        if (BuildConfig.DEBUG) {
            intent?.getStringExtra("server")?.let(Familiar::setServer)
            if (intent?.getBooleanExtra("reset_rules", false) == true) Familiar.resetRules()
        }
        if (intent?.action == AskAlerts.ACTION_OPEN) {
            val key = intent.getStringExtra(AskAlerts.EXTRA_KEY)
            val scope = intent.getStringExtra(AskAlerts.EXTRA_SCOPE)
            if (key != null && scope != null) Familiar.askAlertAnswered(leave = false, key = key, scope = scope)
        }
    }
}

@OptIn(ExperimentalComposeUiApi::class)
@Composable
private fun Screen() {
    val s by Familiar.state.collectAsState()

    // *(w17)* Start goes at once, as the iPhone's: no check of /healthz first. Another phone recording is the
    // server's to say (`phone_busy`, its words shown at the stage's foot).
    val permissions = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { got ->
        if (got[Manifest.permission.RECORD_AUDIO] == true) Familiar.start()
    }
    // RESUME opens the input: the same asks as Start, then the session it found goes on.
    val resumePermissions = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { got ->
        if (got[Manifest.permission.RECORD_AUDIO] == true) Familiar.resume()
    }
    // (w15) Notifications are asked about on their own line after the badges' gate (NotifyGate), never with Start.
    val asks = arrayOf(Manifest.permission.RECORD_AUDIO)
    val notifyAsk = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {}
    val off = s.offRecord && s.phase == Phase.RECORDING
    // Proposals expire and MORE stops waiting on the clock, with nothing tapped.
    val now by produceState(System.currentTimeMillis()) {
        while (true) {
            value = System.currentTimeMillis()
            delay(1_000)
        }
    }

    // *(w17)* Each link that comes up asks for the programme (a 304 when it is the one held).
    LaunchedEffect(s.link, s.server) {
        if (s.link == LinkState.LIVE) Schedule.refresh(s.server, "link")
    }
    // *(w17)* So does a new version in the server's `status` (a talk moved while he records), Schedule open or not (PU5).
    val announced = s.view.schedule
    LaunchedEffect(announced) {
        // A fetch that failed is tried again every 30 s while the version announced is not the one held (Astra on
        // 8cf744a0: a repeated `status` with the same version changes nothing here, so nothing else would retry it).
        while (announced != null && announced != Schedule.state.value.programme?.version) {
            Schedule.refresh(s.server, "status")
            delay(30_000)
        }
    }

    // *(w17)* What the feed's screen holds, kept here above the switch so a round trip through the Schedule loses none
    // of it (PU3): his typed line, the place in the feed, an unsaved SERVER. The line goes when the session does.
    var draft by rememberSaveable { mutableStateOf("") }
    var serverEdit by rememberSaveable(s.server) { mutableStateOf(s.server) }
    LaunchedEffect(s.phase) { if (s.phase != Phase.RECORDING) draft = "" }
    val list = rememberLazyListState()
    val ready = remember { mutableStateMapOf<String, Boolean>() }
    var topSeen by remember { mutableStateOf(s.feed.firstOrNull()?.id) }
    // (w15) A tap on an ask's notification closes the Schedule, so the feed shows and brings the ask into view with its
    // LEAVE (Astra's verify of 45f6017a, item 4; an ask's arrival closes it too, Familiar's `askArrived`). Bringing it
    // into view is the feed's, below.
    LaunchedEffect(s.view.surface) { s.view.surface?.let { scheduleView.surfaced(it.seq) } }
    // *(w17, Atin, Dec 4: "I don't see a menu icon in the top corner")* The Menu's sheet: what it shows ([menuDrawer],
    // held for the process; an ask for no AIs closes it as it arrives, Familiar's `askArrived`), or null. The last view
    // shown stays drawn while the sheet goes up.
    val drawer by menuShown
    var drawerShown by remember { mutableStateOf(Drawer.MENU) }
    LaunchedEffect(drawer) { drawer?.let { drawerShown = it } }
    fun onDrawer(next: String?) = if (next == null) menuDrawer.close() else menuDrawer.show(next)
    // A tap on an ask's notification brings the feed (with its LEAVE) into view, as it closes the Schedule.
    LaunchedEffect(s.view.surface) { if (s.view.surface != null) menuDrawer.close() }

    Box(Modifier.fillMaxSize().semantics { testTagsAsResourceId = true }) {
    Column(
        Modifier
            .fillMaxSize()
            .background(Ground)
            .windowInsetsPadding(WindowInsets.safeDrawing),
    ) {
        val noAIs = s.view.noAIs
        if (off && noAIs != null) {
            // (w15) Off for a speaker's request: the band's whole face says so, with the one key back.
            NoAIsFace(noAIs, s.view.askingBack)
        } else if (off) {
            // Off the record: unmistakable, the full width in the iPhone's black and white stripes.
            Column(Modifier.fillMaxWidth().striped().padding(horizontal = 16.dp, vertical = 14.dp),
                   verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("OFF THE RECORD", color = Color.White, style = Theme.mono(26f, FontWeight.Bold, 2f),
                     modifier = Modifier.background(Color.Black).padding(horizontal = 8.dp, vertical = 2.dp))
                Text("Nothing is recorded, heard or sent to a model.", color = Color.White, style = Theme.sans(15f),
                     modifier = Modifier.background(Color.Black).padding(horizontal = 8.dp, vertical = 2.dp))
            }
        }
        if (s.phase == Phase.LEFT_OPEN) {
            // *(w17)* The whole screen, as the iPhone's: nothing is heard or sent until RESUME or END.
            LeftOpenScreen(s.view.leftOpen, onResume = { resumePermissions.launch(asks) },
                           onEnd = { Familiar.endLeftOpen() })
        } else if (scheduleView.open) {
            ScheduleScreen(s.server, speaking = s.speaking != null, canAsk = s.phase == Phase.RECORDING && !off,
                           state = if (s.phase == Phase.RECORDING) stateWord(s) else null)
        } else {
        Column(Modifier.weight(1f).padding(horizontal = 16.dp, vertical = 12.dp)) {
            Header(s, menuOpen = drawer != null) { menuDrawer.key() }
            ScheduleDoor { scheduleView.open(Schedule.state.value.programme, Instant.now()) }
            Spacer(Modifier.height(10.dp))
            // *(w17)* One slot of fixed height, from Start (the design keeper, Dec 3, items 9 and 10): the last line
            // heard in two lines always (empty before the first and off the record), or NOT HEARING in its place, so
            // the cards under it never move on their own.
            if (s.phase == Phase.RECORDING) {
                // (w15) Who is listening, in words a neighbour can read; one line always, as the iPhone's AgentLine
                // ("not listening", dimmed, off the record), so nothing under it moves.
                val words = "${RulesText.agentName(s.view.agent)} ${if (off) "not listening" else "listening"}"
                // *(w17, the iPhone's TalkKey)* The talk key at its right end, on or off the record (not on the
                // no-AIs face); the line gives up the key's width and 8.
                Row(Modifier.fillMaxWidth().height(24.dp), verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(words, color = Ink.copy(alpha = if (off) 0.3f else 1f), style = Theme.sans(20f, FontWeight.Bold),
                         maxLines = 1, overflow = TextOverflow.Ellipsis,
                         modifier = Modifier.weight(1f).testTag("rules.agent"))
                    if (!(off && s.view.noAIs != null)) TalkKey(s.view.mode)
                }
                Spacer(Modifier.height(6.dp))
            }
            if (s.phase == Phase.RECORDING || s.lastLine != null) {
                HeardSlot(
                    line = if (off) null else s.lastLine,
                    notHearing = if (s.hearing == Hearing.NOT_HEARING && s.phase == Phase.RECORDING && !off) {
                        "NOT HEARING · ${s.hearingWhy ?: "the microphone is not giving sound"}"
                    } else null,
                )
                Spacer(Modifier.height(8.dp))
            }
            // A new card goes in at the top; the list keeps its place on the card that was first, so one read at the
            // top is brought up to the new card. One scrolled down to older cards stays where it is. Back from the
            // Schedule, only a card that came meanwhile does this (`list` and `topSeen` are kept above the switch).
            val recording = s.phase == Phase.RECORDING
            // (w15) An ask card shows while it waits (only while its session records) and once answered; one closed
            // unanswered (the session went off another way, or ended) is gone, as on the iPhone.
            val shown = s.feed.filter { item -> item.ask?.let { it.answer != null || (recording && !it.closed) } ?: true }
            val top = shown.firstOrNull()?.id
            LaunchedEffect(top) {
                if (top != topSeen) {
                    topSeen = top
                    if (list.firstVisibleItemIndex <= 1) list.animateScrollToItem(0)
                }
            }
            // (w15) A tap on an ask's notification brings its card into view, once: back from the Schedule later, the
            // feed keeps his place (PU3).
            LaunchedEffect(s.view.surface) {
                val surface = s.view.surface ?: return@LaunchedEffect
                if (surface.seq <= surfaceScrolled) return@LaunchedEffect
                surfaceScrolled = surface.seq
                val at = shown.indexOfFirst { it.id == surface.id }
                if (at >= 0) list.animateScrollToItem(at)
            }
            // (w15) While an ask waits above the card in view, the feed's top line says so; one tap lands on it.
            val askAt = shown.indexOfFirst { it.ask?.open == true }
            val askAbove by remember(askAt) { derivedStateOf { askAt >= 0 && list.firstVisibleItemIndex > askAt } }
            val scroll = rememberCoroutineScope()
            // A card is seen once it is whole on screen (a person card once its photo drew or its 3 s ran out), in
            // front with the screen on: each is reported `rendered` then, never on arrival. *(the Merge Captain on
            // f3b0327d)* Never while the Menu's sheet covers the feed, as the iPhone: those under it count on its close.
            LaunchedEffect(list) {
                snapshotFlow {
                    if (!s.visible || drawer != null) emptyList() else {
                        val info = list.layoutInfo
                        info.visibleItemsInfo.filter {
                            val top = it.offset
                            val bottom = it.offset + it.size
                            val whole = top >= info.viewportStartOffset && bottom <= info.viewportEndOffset
                            val fills = top <= info.viewportStartOffset && bottom >= info.viewportEndOffset
                            (whole || fills) && (it.key as? String)?.let { key -> ready[key] } == true
                        }.mapNotNull { it.key as? String }
                    }
                }.collect { Familiar.seen(it) }
            }
            Box(Modifier.weight(1f).fillMaxWidth()) {
                LazyColumn(Modifier.fillMaxSize(), state = list,
                    verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    items(shown, key = { it.id }) { item ->
                        CardView(item, s.server, live = s.phase == Phase.RECORDING, speaking = s.speaking == item.id,
                                 now = now) { ready[item.id] = true }
                    }
                }
                // Over the list's top edge, so nothing under it moves.
                if (askAbove && recording) {
                    Text(RulesText.ASK_ABOVE, color = Live, fontFamily = Mono, fontSize = 14.sp,
                         fontWeight = FontWeight.Bold, letterSpacing = 2.sp,
                         modifier = Modifier.fillMaxWidth().background(Ground).border(1.dp, Live)
                             .clickable { scroll.launch { list.animateScrollToItem(askAt) } }
                             .padding(vertical = 10.dp, horizontal = 12.dp).testTag("feed.latest"))
                }
            }
            s.problem?.let { Text(it, color = Warn, fontFamily = Mono, fontSize = 12.sp, maxLines = 3) }
        }
        // *(w17)* Another phone records (`phone_busy`): the server's words, as the iPhone's strip, at the stage's foot
        // until a Start is answered.
        if (s.phase == Phase.IDLE) s.refused?.let { PhoneBusyStrip(it) }
        Column(Modifier.headRule().padding(horizontal = 16.dp).padding(top = 12.dp, bottom = 12.dp)) {
            if (s.speaking != null) {
                BigKey("STOP", KeyLook.ACCENT) { Familiar.stopSpeech() }
                Spacer(Modifier.height(8.dp))
            }
            when (s.phase) {
                Phase.IDLE -> {
                    // Ended sessions finish unseen; Start never waits for them.
                    if (s.view.finishing > 0) {
                        Caption("SENDING ${s.view.finishing} ENDED SESSION${if (s.view.finishing > 1) "S" else ""}",
                                size = 11f)
                        Spacer(Modifier.height(6.dp))
                    }
                    ServerField(s.server, serverEdit) { serverEdit = it }
                    Spacer(Modifier.height(8.dp))
                    WideKey("START", inverted = true) { permissions.launch(asks) }
                }
                Phase.LEFT_OPEN -> Unit
                Phase.RECORDING -> {
                    ChatField(off, draft) { draft = it }
                    Spacer(Modifier.height(8.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Box(Modifier.weight(1.4f)) {
                            if (off) BigKey("BACK ON THE RECORD", KeyLook.STRIPED) { Familiar.offRecord(false) }
                            else BigKey("OFF THE RECORD", KeyLook.CHIP) { Familiar.offRecord(true) }
                        }
                        Box(Modifier.weight(1f)) { BigKey("END", KeyLook.CHIP) { Familiar.end() } }
                    }
                }
            }
        }
        }
    }
    // *(w17)* The Menu's sheet over the whole screen: down from the top in 0.25 s, up and away in 0.2 s. Not over the
    // session left open's screen, which has its own two keys.
    AnimatedVisibility(
        visible = drawer != null && s.phase != Phase.LEFT_OPEN,
        enter = slideInVertically(tween(Drawer.OPENING_MS)) { -it },
        exit = slideOutVertically(tween(Drawer.CLOSING_MS)) { -it },
    ) {
        MenuSheet(s, drawer ?: drawerShown, ::onDrawer)
    }
    // (w15) The day's first Start: the badges' gate, then (never asked before) the notifications' line. They cover the
    // live screen until one tap; recording began at Start and goes on under them.
    if (s.phase == Phase.RECORDING && (s.view.badgeGate || s.view.notifyGate)) {
        Gate(badge = s.view.badgeGate) {
            Familiar.notifyContinue()
            if (Build.VERSION.SDK_INT >= 33) notifyAsk.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }
    }
}

/**
 * *(w17)* The iPhone's `PhoneBusyStrip`: white, 56 high, a dark square and the server's words in capitals ("YOUR
 * IPHONE IS RECORDING. END IT THERE FIRST.").
 */
@Composable
private fun PhoneBusyStrip(words: String) {
    Row(Modifier.fillMaxWidth().height(56.dp).background(Theme.invBg).padding(horizontal = 12.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Box(Modifier.size(10.dp).background(Theme.invFg))
        Text(words.uppercase(), color = Theme.invFg, style = Theme.mono(13f, FontWeight.Bold, 0.78f), maxLines = 2,
             overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
    }
}

/**
 * *(w17)* The iPhone's state word, in the header and the Schedule's bars: RECORDING in the text colour behind the red
 * dot; NOT HEARING in the accent; PAUSED white on a black plate off the record.
 */
private fun stateWord(s: UiState): StateWord = when {
    s.phase == Phase.IDLE -> StateWord("READY", Muted)
    s.phase == Phase.LEFT_OPEN -> StateWord("SESSION LEFT OPEN", Ink)
    s.offRecord -> StateWord(if (s.view.noAIs != null) "PAUSED · NO AIS" else "PAUSED", Color.White, plate = true)
    s.hearing == Hearing.NOT_HEARING -> StateWord("NOT HEARING", Warn)
    else -> StateWord("RECORDING", Ink, dot = true)
}

@Composable
private fun Header(s: UiState, menuOpen: Boolean, onMenu: () -> Unit) {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(s.phase) {
        while (s.phase == Phase.RECORDING) {
            now = System.currentTimeMillis()
            delay(1_000)
        }
    }
    val state = stateWord(s)
    val link = when (s.link) {
        LinkState.LIVE -> if (s.codec == OpusFrame.CODEC) "LIVE · OPUS" else "LIVE"
        LinkState.CONNECTING -> "CONNECTING"
        LinkState.OFFLINE -> if (s.phase == Phase.RECORDING) "OFFLINE · KEPT ON PHONE" else "—"
    }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        // *(w17)* The Menu key, top left as the iPhone's.
        MenuKey(open = menuOpen, paused = s.offRecord && s.phase == Phase.RECORDING, onClick = onMenu)
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Caption("Familiar", size = 11f)
            // One height in every state (24 at the usual font size), so PAUSED's plate moves nothing (item 11).
            Row(Modifier.height(with(LocalDensity.current) { 20.sp.toDp() } + 4.dp),
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (state.dot) Box(Modifier.size(10.dp).background(Theme.recording, CircleShape))
                Text(state.word, color = state.color, style = Theme.mono(16f, FontWeight.Bold, 0.8f).copy(lineHeight = 20.sp),
                     modifier = if (state.plate) Modifier.background(Color.Black).padding(horizontal = 6.dp, vertical = 2.dp)
                                else Modifier)
            }
            Caption("Atlas $link", size = 11f)
        }
        val seconds = if (s.phase != Phase.RECORDING) 0 else ((now - s.startedAtMillis) / 1000).coerceAtLeast(0)
        Text(
            "%02d:%02d:%02d".format(seconds / 3600, seconds / 60 % 60, seconds % 60),
            color = if (s.phase == Phase.RECORDING) Ink else Muted, style = Theme.mono(28f, FontWeight.Medium),
        )
    }
}

/**
 * *(w17)* The HEARD slot: a label and two lines, always that tall (it follows the phone's font size, never its
 * content). NOT HEARING takes its place, framed in the accent, at the same height.
 */
@Composable
private fun HeardSlot(line: String?, notHearing: String?) {
    val tall = with(LocalDensity.current) { 14.sp.toDp() + 40.sp.toDp() } + 6.dp
    Box(Modifier.fillMaxWidth().height(tall)) {
        if (notHearing != null) {
            Box(Modifier.fillMaxSize().border(1.dp, Warn).padding(horizontal = 10.dp), contentAlignment = Alignment.CenterStart) {
                Text(notHearing, color = Warn, style = Theme.mono(13f, FontWeight.Bold, 0.78f).copy(lineHeight = 18.sp),
                     maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
        } else {
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Caption("Heard", size = 11f, modifier = Modifier.height(with(LocalDensity.current) { 14.sp.toDp() }))
                Text(line ?: "", color = Muted, style = Theme.sans(16f).copy(lineHeight = 20.sp), minLines = 2,
                     maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

/** The six ratings after a side, as the iPhone shows them (ios/Familiar/AppModel.swift `Feedback`). */
private val LikeReasons = listOf("excellent" to "Excellent", "right_time" to "Right time", "new_to_me" to "New to me",
    "right_level" to "Right level", "useful" to "Useful")
private val DislikeReasons = listOf("not_great" to "Not great", "wrong_time" to "Wrong time",
    "too_basic" to "Too basic", "too_technical" to "Too tech", "miss" to "Miss")
private val LikeSide = setOf("like") + LikeReasons.map { it.first }

@Composable
private fun CardView(item: Item, server: String, live: Boolean, speaking: Boolean, now: Long, ready: () -> Unit) {
    if (item.isMine) {
        Mine(item)
        return
    }
    item.ask?.let {
        AskCard(item, it, live)
        return
    }
    if (item.person?.photoUrl == null) LaunchedEffect(item.id) { ready() }
    val edge = if (item.isProposal) Live else Rule
    Column(Modifier.fillMaxWidth().border(1.dp, edge).padding(14.dp)) {
        Caption(if (item.isProposal) "Say it?" else item.kind, size = 11f, color = if (item.isProposal) Live else Muted)
        item.person?.let { PersonBody(it, item, server, ready) } ?: Linked(item.text, 20)
        if (item.isProposal) ProposalKeys(item, live, speaking, now)
        if (item.hasMore) More(item, live, now)
        if (live) Ratings(item)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PersonBody(p: ai.stage11.familiar.protocol.Person, item: Item, server: String, ready: () -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        p.photoUrl?.let { path ->
            // Seen once the photo drew, or failed, or 3 s after the card first showed (PROTOCOL.md, w4).
            LaunchedEffect(item.id) {
                delay(3_000)
                ready()
            }
            val photo by produceState<ImageBitmap?>(null, path) {
                value = withContext(Dispatchers.IO) { Photos.load(server, path) }
                ready()
            }
            photo?.let {
                Image(it, contentDescription = p.name, contentScale = ContentScale.Crop,
                      modifier = Modifier.size(96.dp).border(1.dp, Rule))
                Spacer(Modifier.size(12.dp))
            }
        }
        Column(Modifier.weight(1f)) {
            Text(p.name, color = Ink, fontSize = 26.sp, fontWeight = FontWeight.Bold, lineHeight = 30.sp)
            p.heardAs?.let { Text("heard as “$it”", color = Muted, fontSize = 13.sp) }
            p.status?.let { Text(it.uppercase(), color = Warn, fontFamily = Mono, fontSize = 12.sp) }
            p.speaking?.let { Text(it, color = Muted, fontSize = 14.sp) }
        }
    }
    if (p.links.isNotEmpty()) {
        val uri = LocalUriHandler.current
        Spacer(Modifier.height(8.dp))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            p.links.take(10).forEach { link ->
                Box(Modifier.background(Theme.chip).border(1.dp, Rule).clickable { runCatching { uri.openUri(link.url) } }
                    .padding(horizontal = 12.dp, vertical = 12.dp)) {
                    Text((link.label ?: link.kind).uppercase(), color = Ink, style = Theme.mono(12f, FontWeight.SemiBold, 0.72f))
                }
            }
        }
    }
    if (p.oneLine.isNotBlank()) {
        Spacer(Modifier.height(8.dp))
        Linked(p.oneLine, 18)
    }
    if (item.text.isNotBlank() && item.text != p.oneLine) {
        Spacer(Modifier.height(6.dp))
        Linked(item.text, 16, Muted)
    }
}

/** Text with its Markdown links drawn as their names, each one tappable (the feed's cards and a speaker's page). */
@Composable
fun Linked(text: String, size: Int, color: Color = Ink) {
    val shown = buildAnnotatedString {
        for (span in Markdown.spans(text)) {
            val url = span.url
            if (url == null) {
                append(span.text)
            } else {
                withLink(LinkAnnotation.Url(url)) {
                    withStyle(SpanStyle(textDecoration = TextDecoration.Underline)) { append(span.text) }
                }
            }
        }
    }
    Text(shown, color = color, fontSize = size.sp, lineHeight = (size * 1.35f).sp)
}

@Composable
private fun ProposalKeys(item: Item, live: Boolean, speaking: Boolean, now: Long) {
    Spacer(Modifier.height(10.dp))
    val said = if (speaking) "SAYING IT…" else when (item.offer(now)) {
        Offer.SAYING -> "SAYING IT…"
        Offer.SAID -> "SAID"
        Offer.STOPPED -> "STOPPED"
        Offer.SENT -> "SAY IT · SENT"
        Offer.SENDING -> "SAY IT · SENDING…"
        Offer.NOT_SENT -> "SAY IT · NOT SENT: ${item.answerError}"
        Offer.NOT_SAID -> "NOT SAID"
        Offer.CLOSED -> "CLOSED · ${item.closed!!.replace('_', ' ').uppercase()}"
        Offer.EXPIRED -> "CLOSED · EXPIRED"
        Offer.OPEN -> null
    }
    if (said != null || !live) {
        Text(said ?: "", color = Muted, fontFamily = Mono, fontSize = 13.sp)
        return
    }
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Box(Modifier.weight(1f)) { BigKey("SAY IT", KeyLook.INVERTED) { Familiar.answer(item.id, true) } }
        Box(Modifier.weight(1f)) { BigKey("NO", KeyLook.CHIP) { Familiar.answer(item.id, false) } }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Ratings(item: Item) {
    val verdict = item.verdict
    val side = when {
        verdict == null -> null
        verdict in LikeSide -> Sessions.LIKE
        else -> Sessions.DISLIKE
    }
    // Sent once (PROTOCOL.md, w7): from then on the keys are locked, and the line says how it went.
    val locked = item.ratingRef != null
    fun tap(v: String) {
        if (!locked) Familiar.rate(item.id, v)
    }
    Spacer(Modifier.height(10.dp))
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Box(Modifier.weight(1f)) { Chip("LIKE", side == Sessions.LIKE) { tap(Sessions.LIKE) } }
        Box(Modifier.weight(1f)) { Chip("DON'T LIKE", side == Sessions.DISLIKE) { tap(Sessions.DISLIKE) } }
    }
    if (side != null) {
        Spacer(Modifier.height(6.dp))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            (if (side == Sessions.LIKE) LikeReasons else DislikeReasons).forEach { (v, label) ->
                Chip(label.uppercase(), verdict == v, wide = false) { tap(v) }
            }
        }
    }
    if (locked) {
        val line = when {
            item.ratingError != null -> "NOT SENT · ${item.ratingError}"
            item.ratingSent -> "SENT"
            else -> "SENDING"
        }
        Text(line, color = Muted, fontFamily = Mono, fontSize = 12.sp, modifier = Modifier.padding(top = 6.dp))
    }
}

@Composable
private fun More(item: Item, live: Boolean, now: Long) {
    val more = item.more
    when {
        more != null -> {
            Spacer(Modifier.height(8.dp))
            Text("MORE", color = Muted, fontFamily = Mono, fontSize = 11.sp, letterSpacing = 2.sp)
            Linked(more, 17)
        }
        // Waiting only while the session records and within MORE's wait: never WRITING for good.
        live && item.morePending(now) -> {
            Spacer(Modifier.height(8.dp))
            Text("MORE · WRITING…", color = Muted, fontFamily = Mono, fontSize = 13.sp)
        }
        live -> {
            Spacer(Modifier.height(8.dp))
            (item.moreError ?: if (item.moreAsked) "no answer" else null)?.let {
                Text("No more: $it", color = Warn, fontSize = 13.sp)
            }
            Chip("MORE", false) { Familiar.more(item.id) }
        }
    }
}

@Composable
private fun Chip(label: String, on: Boolean, wide: Boolean = true, onClick: () -> Unit) {
    Box(
        (if (wide) Modifier.fillMaxWidth() else Modifier).height(44.dp).background(if (on) Theme.invBg else Theme.chip)
            .border(1.dp, if (on) Theme.invBg else Rule).clickable(onClick = onClick).padding(horizontal = 10.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(label, color = if (on) Theme.invFg else Ink, style = Theme.mono(12f, FontWeight.SemiBold, 0.72f), maxLines = 1)
    }
}

@Composable
private fun Mine(item: Item) {
    Column(Modifier.fillMaxWidth().padding(start = 40.dp).border(1.dp, Rule).background(Theme.chip).padding(12.dp)) {
        Caption("You", size = 11f)
        Text(item.text, color = Ink, fontSize = 18.sp, lineHeight = 24.sp)
        item.refused?.let { Text("No answer: $it", color = Warn, fontSize = 14.sp) }
    }
}

/** CHAT: [text] is kept by the screen, so the Schedule opened over it loses nothing. */
@Composable
private fun ChatField(off: Boolean, text: String, onText: (String) -> Unit) {
    fun send() {
        if (Familiar.say(text)) onText("")
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        BasicTextField(
            value = text,
            onValueChange = onText,
            enabled = !off,
            textStyle = TextStyle(color = Ink, fontSize = 18.sp),
            cursorBrush = SolidColor(Live),
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
            keyboardActions = KeyboardActions(onSend = { send() }),
            modifier = Modifier.weight(1f).background(Theme.field).border(1.dp, Rule).padding(12.dp),
            decorationBox = { inner ->
                if (text.isEmpty()) {
                    Text(if (off) "Off the record: nothing is sent" else "Type to the agent", color = Muted,
                         fontSize = 18.sp)
                }
                inner()
            },
        )
        Text(
            "SEND", color = if (off || text.isBlank()) Muted else Live, fontFamily = Mono, fontSize = 16.sp,
            fontWeight = FontWeight.Bold,
            modifier = Modifier.clickable(enabled = !off) { send() }.padding(14.dp),
        )
    }
}

/**
 * *(w17)* The iPhone's keys: INVERTED white with dark words (Start, Resume, Say it), CHIP grey with an edge (End, No,
 * Off the record), ACCENT (STOP), STRIPED black inside a striped edge (back on the record, off the record).
 */
private enum class KeyLook { INVERTED, CHIP, ACCENT, STRIPED }

@Composable
private fun BigKey(label: String, look: KeyLook, onClick: () -> Unit) {
    val (fill, edge, words) = when (look) {
        KeyLook.INVERTED -> Triple(Theme.invBg, Theme.invBg, Theme.invFg)
        KeyLook.CHIP -> Triple(Theme.chip, Theme.edge, Theme.text)
        KeyLook.ACCENT -> Triple(Theme.accent, Theme.accent, Theme.onAccent)
        KeyLook.STRIPED -> Triple(Color.Black, Color.Black, Color.White)
    }
    Box(
        Modifier.fillMaxWidth().height(64.dp).background(fill).border(1.dp, edge)
            .then(if (look == KeyLook.STRIPED) Modifier.stripedEdge(6.dp) else Modifier)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        // Two lines when the half-width key is too narrow (BACK ON THE RECORD), never cut.
        Text(label, color = words, style = Theme.mono(16f, FontWeight.Bold, 16f * 0.08f).copy(lineHeight = 20.sp),
             maxLines = 2, textAlign = TextAlign.Center, modifier = Modifier.padding(horizontal = 10.dp))
    }
}

/** The server's address; [text] (an edit not yet saved) is kept by the screen, as CHAT's line is. */
@Composable
private fun ServerField(server: String, text: String, onText: (String) -> Unit) {
    Text("SERVER", color = Muted, fontFamily = Mono, fontSize = 11.sp, letterSpacing = 2.sp)
    Row(verticalAlignment = Alignment.CenterVertically) {
        BasicTextField(
            value = text,
            onValueChange = onText,
            singleLine = true,
            textStyle = TextStyle(color = Ink, fontFamily = Mono, fontSize = 13.sp),
            cursorBrush = SolidColor(Live),
            modifier = Modifier.weight(1f).border(1.dp, Rule).padding(8.dp),
        )
        if (text != server) {
            Text(
                "SAVE", color = Live, fontFamily = Mono, fontSize = 13.sp,
                modifier = Modifier.clickable { Familiar.setServer(text) }.padding(10.dp),
            )
        }
    }
}

// (w15) the conference's rules ----------------------------------------------------------------------------------------

/** A 40 dp key of the rules (LEAVE, STAY, BACK ON THE RECORD, STAY OFF, YES): white, the accent, or outlined. */
@Composable
private fun RuleKey(label: String, tag: String, modifier: Modifier, fill: Color? = null, edge: Color = Ink,
                    height: Int = 40, onClick: () -> Unit) {
    Box(
        modifier.height(height.dp).background(fill ?: Color.Transparent).border(1.dp, fill ?: edge)
            .clickable(onClick = onClick).testTag(tag),
        contentAlignment = Alignment.Center,
    ) {
        Text(label, color = if (fill == Ink) Ground else if (fill != null) Color.White else edge, fontFamily = Mono,
             fontSize = 14.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.sp, maxLines = 1)
    }
}

/**
 * Off the record because a speaker asked for no AIs: the band's whole face, the notice in large type and under it when
 * he left and the one key back. While the talk is on, BACK asks first, in the same places: the question, STAY OFF and
 * YES. A tap elsewhere on it opens nothing.
 */
@Composable
private fun NoAIsFace(leave: NoAIsLeave, asking: Boolean) {
    // On black, as the iPhone's (LiveView's HearingBand), beside the plain pause's stripes.
    Column(Modifier.fillMaxWidth().background(Color.Black).padding(horizontal = 16.dp, vertical = 12.dp)) {
        Text(
            if (asking) RulesText.ASK_BACK else RulesText.NOTICE, color = Color.White, fontSize = 21.sp,
            fontWeight = FontWeight.Bold, lineHeight = 26.sp, maxLines = 2,
            modifier = Modifier.fillMaxWidth().height(52.dp).testTag(if (asking) "rules.ask" else "rules.noais"),
        )
        Spacer(Modifier.height(4.dp))
        Row(Modifier.fillMaxWidth().height(40.dp), verticalAlignment = Alignment.CenterVertically) {
            if (asking) {
                RuleKey("STAY OFF", "rules.ask.stay", Modifier.width(120.dp), edge = Color.White) { Familiar.stayOff() }
                Spacer(Modifier.weight(1f))
                RuleKey("YES", "rules.ask.yes", Modifier.width(120.dp), fill = Live) { Familiar.backOnRecord() }
            } else {
                Text(RulesText.leftAt(leave), color = Color.White, fontFamily = Mono, fontSize = 12.sp,
                     fontWeight = FontWeight.SemiBold, maxLines = 1, modifier = Modifier.testTag("rules.left_at"))
                Spacer(Modifier.weight(1f))
                RuleKey(RulesText.BACK, "rules.back", Modifier.width(196.dp), fill = Live) { Familiar.offRecord(false) }
            }
        }
    }
}

/**
 * An ask card (`rules.card.<id>`, its value `open`, `left` or `stayed`): its head, the words heard (or the talk's
 * title), one mono line, and in the rating keys' place LEAVE (white, first) and STAY, 40 dp high. Answered, it keeps its
 * size and one line stands in the keys' place. No page and no rating: a tap off its keys does nothing.
 */
@Composable
private fun AskCard(item: Item, ask: NoAIsAsk, live: Boolean) {
    val tag = "rules.card.${item.id}"
    Column(
        Modifier.fillMaxWidth().border(1.dp, Rule).padding(14.dp)
            .semantics { stateDescription = ask.state }.testTag(tag),
    ) {
        Text(ask.head(item.at), color = Muted, fontFamily = Mono, fontSize = 11.sp, letterSpacing = 2.sp,
             modifier = Modifier.testTag("$tag.head"))
        Spacer(Modifier.height(6.dp))
        Text(ask.text, color = Ink, fontSize = 24.sp, lineHeight = 30.sp, fontWeight = FontWeight.Medium, maxLines = 3,
             modifier = Modifier.testTag("$tag.text"))
        Text(ask.line, color = Muted, fontFamily = Mono, fontSize = 11.sp, letterSpacing = 1.sp, maxLines = 1,
             modifier = Modifier.padding(top = 6.dp).testTag("$tag.line"))
        Spacer(Modifier.height(12.dp))
        Box(Modifier.fillMaxWidth().height(40.dp), contentAlignment = Alignment.CenterStart) {
            if (ask.open && live) {
                Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    RuleKey("LEAVE", "$tag.leave", Modifier.weight(1f), fill = Ink) { Familiar.leaveForAsk(item.id) }
                    RuleKey("STAY", "$tag.stay", Modifier.weight(1f)) { Familiar.stayForAsk(item.id) }
                }
            } else {
                Text(ask.answerLine, color = Ink, fontFamily = Mono, fontSize = 12.sp, fontWeight = FontWeight.Bold,
                     letterSpacing = 1.sp, maxLines = 1, modifier = Modifier.testTag("$tag.answer"))
            }
        }
    }
}

/**
 * The day's first Start: one tap says both badges are showing, or that none is needed where he is (`badge.gate`).
 * Then, at a Start while notifications were never asked about, one line of why and CONTINUE, which brings the
 * system's question once (`notify.gate`). Each covers the live screen until its tap; the recording goes on under it.
 */
@Composable
private fun Gate(badge: Boolean, onContinue: () -> Unit) {
    Column(
        Modifier.fillMaxSize().background(Color(0xFF141416)).windowInsetsPadding(WindowInsets.safeDrawing)
            .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) {}
            .padding(24.dp).testTag(if (badge) "badge.gate" else "notify.gate"),
        verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
    ) {
        Text(if (badge) "THE CONFERENCE'S RULE" else "NOTIFICATIONS", color = Live, fontFamily = Mono,
             fontSize = 11.sp, letterSpacing = 2.sp)
        if (badge) {
            Text(RulesText.GATE, color = Ink, fontSize = 26.sp, lineHeight = 32.sp, fontWeight = FontWeight.Bold)
            Text(RulesText.GATE_NOTE, color = Muted, fontSize = 16.sp, lineHeight = 22.sp)
            RuleKey("BADGES SHOWING", "badge.shown", Modifier.fillMaxWidth(), fill = Ink, height = 52) {
                Familiar.confirmBadges(true)
            }
            RuleKey("NO BADGE NEEDED HERE", "badge.none", Modifier.fillMaxWidth(), height = 44) {
                Familiar.confirmBadges(false)
            }
        } else {
            Text(RulesText.NOTIFY_WHY, color = Ink, fontSize = 22.sp, lineHeight = 28.sp, fontWeight = FontWeight.Bold,
                 modifier = Modifier.testTag("notify.why"))
            RuleKey("CONTINUE", "notify.ask", Modifier.fillMaxWidth(), fill = Ink, height = 52, onClick = onContinue)
        }
    }
}
