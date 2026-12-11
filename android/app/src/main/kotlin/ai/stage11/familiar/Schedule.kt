package ai.stage11.familiar

import ai.stage11.familiar.protocol.Programme
import ai.stage11.familiar.protocol.ProgrammeName
import ai.stage11.familiar.protocol.ProgrammeSession
import ai.stage11.familiar.protocol.ScheduleBoard
import ai.stage11.familiar.protocol.TalkTime
import android.content.Context
import android.util.Log
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.time.Instant
import java.util.Locale
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * *(w17)* The programme the phone keeps, as the iPhone's `ScheduleStore`: the last good one in `files/schedule.json`
 * (the server's body as it came, written whole), read at launch with no network and off the main thread. A fetch asks
 * `GET /schedule` with `If-None-Match: "<version>"` and takes only a 200 that reads as a programme: a 304, a 404 (no
 * programme, or the server's switch off), a timeout, an error or bad JSON keep what is held. Fetches go one at a time
 * on one thread, after the launch's read, so each names the version held: at launch, at the front, on each link that
 * comes up, and every minute while the Schedule is open.
 */
object Schedule {
    data class Held(val programme: Programme? = null, val storedAt: Instant? = null, val loaded: Boolean = false)

    private const val TAG = "Familiar"
    private val mutable = MutableStateFlow(Held())
    val state: StateFlow<Held> = mutable
    private var file: File? = null
    private val worker = Executors.newSingleThreadExecutor { Thread(it, "schedule") }
    /** A fetch waits its turn: one more asked for meanwhile adds nothing (it will name the newest version). */
    private val waiting = AtomicBoolean(false)
    private val client: OkHttpClient by lazy {
        OkHttpClient.Builder().connectTimeout(10, TimeUnit.SECONDS).readTimeout(10, TimeUnit.SECONDS)
            .callTimeout(60, TimeUnit.SECONDS).build()
    }

    /** The last fetch's outcome: `stored`, `same` (304), `none` (404), `failed: <why>`; empty before any. */
    @Volatile var last = ""
        private set

    @Synchronized
    fun init(context: Context) {
        if (file != null) return
        val f = File(context.filesDir, "schedule.json")
        file = f
        worker.execute {
            val programme = runCatching { if (f.isFile) Programme.parse(f.readText()) else null }.getOrNull()
            if (programme == null && f.isFile) Log.w(TAG, "schedule: the copy on disk does not read; kept for the next good one")
            mutable.value = Held(programme, programme?.let { Instant.ofEpochMilli(f.lastModified()) }, loaded = true)
            programme?.let { Log.i(TAG, "schedule: read the copy on disk, version ${it.version}") }
        }
    }

    /** Asks the server for the programme (the server's origin: `wss://host:port/ws` → `https://host:port/schedule`). */
    fun refresh(server: String, why: String) {
        val f = file ?: return
        if (!waiting.compareAndSet(false, true)) return
        worker.execute {
            waiting.set(false)
            fetch(Familiar.httpBase(server) + "/schedule", why, f)
        }
    }

    private fun fetch(url: String, why: String, f: File) {
        val held = mutable.value.programme?.version
        last = runCatching {
            // Built inside: a SERVER typed with no scheme, or a held version that is no header, is a fetch that failed,
            // never a crash of this thread (and of the app at each launch after it).
            val asked = Request.Builder().url(url).apply { if (held != null) header("If-None-Match", "\"$held\"") }.build()
            client.newCall(asked).execute().use { r ->
                when (r.code) {
                    200 -> {
                        val body = r.body?.string().orEmpty()
                        val programme = Programme.parse(body) ?: return@use "failed: not a programme"
                        val kept = runCatching {
                            val tmp = File(f.parentFile, f.name + ".tmp")
                            tmp.writeText(body)
                            check(tmp.renameTo(f)) { "rename" }
                        }.isSuccess
                        mutable.value = Held(programme, Instant.now(), loaded = true)
                        if (kept) "stored" else "stored in memory only"
                    }
                    304 -> "same"
                    404 -> "none"
                    else -> "failed: HTTP ${r.code}"
                }
            }
        }.getOrElse { "failed: ${it.message ?: it.javaClass.simpleName}" }
        Log.i(TAG, "schedule: fetch ($why), held ${held ?: "none"}: $last; holding ${mutable.value.programme?.version ?: "none"}")
    }
}

/**
 * The Schedule screen's own state, as the iPhone's `ScheduleScreen`: whether it is open, the day shown and its list as
 * drawn (held until it is drawn again), the person page open over it, and what the list follows.
 */
class ScheduleView {
    var open by mutableStateOf(false)
        private set
    var day by mutableStateOf<String?>(null)
        private set
    var board by mutableStateOf<ScheduleBoard?>(null)
        private set
    /** The programme drawn: a newer one held is not drawn in until `↑ UPDATED`. */
    var drawn by mutableStateOf<Programme?>(null)
        private set
    /** Counts the draws: the list goes to its resting place on each. */
    var redraws by mutableIntStateOf(0)
        private set
    /** A speaker's slug while their page is open over the Schedule. */
    var page by mutableStateOf<String?>(null)
    /** The list's clock: read again at each moment a countdown, a start or an end changes, and at midnight. */
    var counted by mutableIntStateOf(0)
        private set
    /** By session id, the first name shown on a row's third line once its count (`+2`) was tapped. */
    val turned = mutableStateMapOf<String, Int>()

    /** Opens on today (or the nearest day of the programme), from its resting place. */
    fun open(programme: Programme?, now: Instant) {
        page = null
        day = programme?.let { ScheduleBoard.openingDay(it, now) }
        draw(programme, now)
        open = true
    }

    fun close() {
        page = null
        open = false
    }

    /** The last tap on an ask's notification ([ai.stage11.familiar.protocol.Surface]'s `seq`) that closed it. */
    private var surfacedSeq = 0

    /**
     * *(w15)* A tap on a no-AIs notification (its `seq`): closed, so the feed shows the ask and its LEAVE (Astra's
     * verify of 45f6017a, item 4). Each tap once: a screen drawn again (a rotation) keeps a Schedule opened since.
     */
    fun surfaced(seq: Int) {
        if (seq <= surfacedSeq) return
        surfacedSeq = seq
        close()
    }

    /** A day's cell: that day, from its resting place. */
    fun pick(day: String, programme: Programme?, now: Instant) {
        this.day = day
        draw(programme, now)
    }

    /** `↑ UPDATED`, and back at the front: drawn again from the programme held (on the new today when it was today). */
    fun redraw(programme: Programme?, now: Instant) {
        if (programme == null) return draw(null, now)
        val days = programme.days.map { it.date }.toSet()
        if (board?.today == true || day?.let { it !in days } != false) day = ScheduleBoard.openingDay(programme, now)
        draw(programme, now)
    }

    /** A programme arrived: drawn now only when nothing is drawn yet (no row can move under a thumb). */
    fun arrived(programme: Programme?, now: Instant) {
        if (open && drawn == null && programme != null) {
            day = ScheduleBoard.openingDay(programme, now)
            draw(programme, now)
        }
    }

    /** Whether a newer programme is held than the one drawn. */
    fun updated(programme: Programme?): Boolean {
        val d = drawn ?: return false
        return programme != null && programme.version != d.version
    }

    fun tick() {
        counted++
    }

    fun turn(session: String, index: Int) {
        if (index > 0) turned[session] = index else turned.remove(session)
    }

    private fun draw(programme: Programme?, now: Instant) {
        turned.clear()
        // A page of someone the programme drawn no longer names closes.
        if (page?.let { programme?.speaker(it) } == null) page = null
        drawn = programme
        board = programme?.let { p -> day?.let { ScheduleBoard.make(p, it, now) } }
        redraws++
    }
}

/** One for the process: the Schedule keeps its day and place across a recreated activity. */
val scheduleView = ScheduleView()

private object Heights {
    val bar = 56.dp
    val days = 52.dp
    val caption = 30.dp
    val row = 76.dp
    val footer = 32.dp
    val time = 154.dp
    val countdown = 100.dp
    val nameGap = 16.dp
}

/**
 * The Schedule row (48): `Schedule`, its value (`2 ON NOW`, `NEXT 4:00 PM`, `NOT ON THIS PHONE`), `OPEN →`. Its value is
 * read again by the clock at each moment it can change, while it is on screen.
 */
@Composable
fun ScheduleDoor(onOpen: () -> Unit) {
    val held by Schedule.state.collectAsState()
    val programme = held.programme
    val now by produceState(Instant.now(), programme?.version) {
        while (true) {
            val next = ScheduleBoard.doorChange(programme, Instant.now()) ?: break
            val wait = (next.toEpochMilli() - System.currentTimeMillis()).coerceIn(0, 30_000) + 50
            delay(wait)
            value = Instant.now()
        }
    }
    Row(Modifier.fillMaxWidth().height(48.dp).footRule().clickable(onClick = onOpen),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("Schedule", style = Theme.sans(17f, FontWeight.Medium), color = Theme.text)
        Text(ScheduleBoard.door(programme, now), style = Theme.mono(11f, FontWeight.SemiBold, 0.66f), color = Theme.text2,
             maxLines = 1, textAlign = TextAlign.End, modifier = Modifier.weight(1f))
        Text("OPEN →", style = Theme.mono(12f, FontWeight.SemiBold, 0.72f), color = Theme.text)
    }
}

/**
 * *(w17)* What the session is doing, as the live screen's header says it: the Schedule's bars carry it while a session
 * records, as the iPhone's carries the recording key (NOT HEARING above all, PU7).
 */
data class StateWord(val word: String, val color: Color, val dot: Boolean = false, val plate: Boolean = false)

/**
 * *(w17)* The clock as state, for words that change with it: read again at each moment [next] names, and at least
 * every 30 s, so no countdown, NOW or day stays on screen past its moment (PU4). [keys]: what [next] reads.
 */
@Composable
fun clockAt(vararg keys: Any?, next: (Instant) -> Instant?): Instant {
    val now by produceState(Instant.now(), *keys) {
        while (true) {
            val at = Instant.now()
            value = at
            val wake = next(at)?.toEpochMilli() ?: Long.MAX_VALUE
            delay((wake - at.toEpochMilli()).coerceIn(0, 30_000) + 50)
        }
    }
    return now
}

/**
 * The Schedule over the whole screen (`ios/Familiar/ScheduleView.swift`): its bar (56: `← BACK`, the session's state
 * while one records, `SCHEDULE · FRI` or `↑ UPDATED` in its place, STOP there while a line is said), the days (52), one
 * list in zones. Every height is fixed and every place kept, so nothing moves under his thumb; the list is drawn at a
 * moment and held until drawn again.
 */
@Composable
fun ScheduleScreen(server: String, speaking: Boolean, canAsk: Boolean, state: StateWord?) {
    val view = scheduleView
    val held by Schedule.state.collectAsState()
    LaunchedEffect(held.programme?.version) { view.arrived(held.programme, Instant.now()) }
    // Asked again each minute while open: a 304 when it is the one held.
    LaunchedEffect(server) {
        while (true) {
            Schedule.refresh(server, "open")
            delay(60_000)
        }
    }
    BackHandler { if (view.page != null) view.page = null else view.close() }
    Box(Modifier.fillMaxSize().background(Theme.surface)) {
        Column(Modifier.fillMaxSize()) {
            ScheduleBar(held, speaking, state)
            val programme = view.drawn
            val board = view.board
            if (programme != null && board != null && !programme.isEmpty) {
                ScheduleDays(programme, board.day)
                ScheduleList(programme, board, held.storedAt)
            } else {
                Column(Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp, top = 18.dp),
                       verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("NO SCHEDULE ON THIS PHONE YET", style = Theme.mono(12f, FontWeight.Bold, 0.72f), color = Theme.text)
                    Text("It arrives the next time the phone reaches Atlas.", style = Theme.sans(13f), color = Theme.text2)
                }
            }
        }
        view.page?.let { slug ->
            val programme = view.drawn ?: held.programme
            programme?.speaker(slug)?.let { PersonPage(programme, it, server, canAsk, speaking, state) }
        }
    }
}

/**
 * A bar of the Schedule (56): its key at the left, the session's state word in one place after it (empty when no
 * session records), and at the right STOP while a line is said, else [right].
 */
@Composable
private fun Bar(state: StateWord?, speaking: Boolean, key: @Composable () -> Unit, right: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth().height(Heights.bar).footRule(Theme.edge).padding(horizontal = 12.dp),
        verticalAlignment = Alignment.CenterVertically) {
        key()
        Row(Modifier.weight(1f).padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            state?.let {
                if (it.dot) Box(Modifier.size(8.dp).background(Theme.recording, CircleShape))
                Text(it.word, color = it.color, style = Theme.mono(12f, FontWeight.Bold, 0.72f), maxLines = 1,
                     overflow = TextOverflow.Ellipsis,
                     modifier = if (it.plate) Modifier.background(Color.Black).padding(horizontal = 4.dp, vertical = 2.dp)
                                else Modifier)
            }
        }
        // STOP keeps this place while a line is said, on the Schedule and on a speaker's page alike.
        if (speaking) {
            Box(Modifier.height(Heights.bar).clickable { Familiar.stopSpeech() }, contentAlignment = Alignment.Center) {
                Text("STOP", style = Theme.mono(12f, FontWeight.Bold, 0.72f), color = Theme.onAccent,
                     modifier = Modifier.background(Theme.accent).padding(horizontal = 14.dp, vertical = 6.dp))
            }
        } else {
            right()
        }
    }
}

@Composable
private fun ScheduleBar(held: Schedule.Held, speaking: Boolean, state: StateWord?) {
    val view = scheduleView
    Bar(state, speaking, key = { BarKey("← BACK") { view.close() } }) {
        when {
            // ↑ UPDATED waits for STOP.
            view.updated(held.programme) -> Box(
                Modifier.height(Heights.bar).clickable { view.redraw(held.programme, Instant.now()) },
                contentAlignment = Alignment.Center,
            ) {
                Box(Modifier.height(24.dp).background(Theme.surface).border(1.dp, Theme.ink).padding(horizontal = 10.dp),
                    contentAlignment = Alignment.Center) {
                    Text("↑ UPDATED", style = Theme.mono(11f, FontWeight.Bold, 0.66f), color = Theme.ink)
                }
            }
            else -> Caption(view.board?.let { "Schedule · ${ScheduleBoard.dayWords(it.day, "EEE")}" } ?: "Schedule",
                            size = 11f)
        }
    }
}

@Composable
private fun BarKey(label: String, onClick: () -> Unit) {
    Box(Modifier.height(40.dp).background(Theme.chip).border(1.dp, Theme.edge).clickable(onClick = onClick)
            .padding(horizontal = 12.dp), contentAlignment = Alignment.Center) {
        Text(label, style = Theme.mono(12f, FontWeight.SemiBold, 0.72f), color = Theme.text)
    }
}

/**
 * One cell per day, of equal widths (46 high, cells 44, the chosen cell white): `FRI 4`, with the 8 dp accent square
 * before today's. The square is a fact about the clock, read again at each tick of the list's clock.
 */
@Composable
private fun ScheduleDays(programme: Programme, shown: String) {
    val view = scheduleView
    val today = remember(view.counted, programme.zone) { ScheduleBoard.dateOf(Instant.now(), programme.zoneId) }
    Box(Modifier.fillMaxWidth().height(Heights.days).padding(horizontal = 12.dp), contentAlignment = Alignment.Center) {
        Row(Modifier.fillMaxWidth().height(46.dp).border(1.dp, Theme.edge).padding(1.dp)) {
            programme.days.forEachIndexed { index, day ->
                val on = day.date == shown
                if (index > 0) Box(Modifier.width(1.dp).height(44.dp).background(Theme.edge))
                Row(
                    Modifier.weight(1f).height(44.dp).background(if (on) Theme.invBg else Color.Transparent)
                        .clickable { view.pick(day.date, Schedule.state.value.programme, Instant.now()) },
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
                ) {
                    if (day.date == today) Box(Modifier.size(8.dp).background(Theme.accent))
                    Text(ScheduleBoard.dayWords(day.date, "EEE d"), style = Theme.mono(12f, FontWeight.SemiBold, 0.72f),
                         color = if (on) Theme.invFg else Theme.text, maxLines = 1)
                }
            }
        }
    }
}

/**
 * The day's list, in zones, scrolling. It rests with NOW at the top (NEXT when nothing is on; another day from the
 * top); EARLIER is one drag above. Countdowns tick in place; its last line says how old the copy is.
 */
@Composable
private fun ScheduleList(programme: Programme, board: ScheduleBoard, storedAt: Instant?) {
    val view = scheduleView
    val list = rememberLazyListState()
    // The zone it rests on, at the top, on each draw.
    LaunchedEffect(view.redraws) {
        val rest = board.rest
        val at = if (rest == null) 0 else board.zones.takeWhile { it.kind != rest }.sumOf { 1 + it.rows.size }
        list.scrollToItem(at)
    }
    // Wakes at each moment a countdown, a start or an end changes, and at midnight, at most 30 s at a time.
    LaunchedEffect(board.version, board.day, view.redraws) {
        val zone = programme.zoneId
        while (true) {
            val now = Instant.now()
            val next = TalkTime.nextChange(board.rows, now, zone) ?: ScheduleBoard.midnight(now, zone)
            delay((next.toEpochMilli() - now.toEpochMilli()).coerceIn(0, 30_000) + 50)
            if (!Instant.now().isBefore(next)) view.tick()
        }
    }
    // The moment the rows read the clock: each tick of the list's clock, and each draw.
    val now = remember(view.counted, view.redraws) { Instant.now() }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val rowWidth = maxWidth - 24.dp
        // Room under a short list, so it can rest with its zone at the top.
        val restAt = board.rest?.let { r -> board.zones.indexOfFirst { it.kind == r } } ?: -1
        val below = if (restAt < 0) maxHeight else board.zones.drop(restAt)
            .fold(Heights.footer) { sum, z -> sum + Heights.caption + Heights.row * z.rows.size }
        val filler = if (restAt < 0) 0.dp else (maxHeight - below).coerceAtLeast(0.dp)
        LazyColumn(Modifier.fillMaxSize().padding(horizontal = 12.dp), state = list) {
            board.zones.forEach { zone ->
                item(key = "zone." + zone.kind.word) { ZoneCaption(board, zone, now) }
                // Keyed by place too: two rows may carry one id (two held slots at one time on one stage).
                zone.rows.forEachIndexed { index, session ->
                    item(key = "row." + zone.kind.word + "." + index + "." + session.id) {
                        ScheduleRow(programme, session, now, rowWidth)
                    }
                }
            }
            item(key = "asof") {
                Box(Modifier.fillMaxWidth().height(Heights.footer), contentAlignment = Alignment.CenterStart) {
                    Text(ScheduleBoard.asOf(programme, storedAt), style = Theme.mono(10.5f, tracking = 0.63f),
                         color = Theme.dim, maxLines = 1)
                }
            }
            item(key = "filler") { Spacer(Modifier.height(filler)) }
        }
    }
}

/** The zone's caption (30): a lettered box, its words, a rule to the edge. EARLIER has no letter and is dim. */
@Composable
private fun ZoneCaption(board: ScheduleBoard, zone: ScheduleBoard.Zone, now: Instant) {
    Row(Modifier.fillMaxWidth().height(Heights.caption), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        zone.letter?.let { LetterBox(it) }
        Caption(board.caption(zone, now), color = if (zone.kind == ScheduleBoard.Kind.EARLIER) Theme.dim else Theme.text2)
        Box(Modifier.weight(1f).height(1.dp).background(Theme.edge))
    }
}

/**
 * A row, 76, three lines. When and where in mono capitals: the time in its space of 154 (it holds `11:30 AM–12:30 PM`),
 * so the stage starts at one x on every row; the countdown at the right in its space of 100: `NOW` in the accent and
 * bold, `ENDED` dim, the others in the second colour. The title (the topic when there is one), with `›` when it is only
 * the one speaker's name and opens their page. Who: whole names, each with `›` when it opens a page, 16 apart, and the
 * count of those that do not fit (`+2`): a tap shows the rest in the same line, and `←` there shows the first again.
 * Ended: dim. One person with a page: the whole row opens it; several: only a name does; nobody: nothing.
 */
@Composable
private fun ScheduleRow(programme: Programme, session: ProgrammeSession, now: Instant, width: Dp) {
    val view = scheduleView
    val zone = programme.zoneId
    val on = session.isOn(now)
    val over = session.isOver(now)
    val ink = if (over) Theme.dim else Theme.ink
    val names = session.named
    fun opens(name: ProgrammeName) = name.slug?.let { programme.speaker(it) } != null
    val whole = if (session.speakers.size == 1) session.speakers.firstOrNull { opens(it) } else null
    val countdown = TalkTime.countdown(session, now).uppercase(Locale.US)
    Box(
        Modifier.fillMaxWidth().height(Heights.row).footRule()
            .then(if (whole != null) Modifier.clickable { view.page = whole.slug } else Modifier),
    ) {
        Column(Modifier.fillMaxWidth().padding(top = 8.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            val line = Theme.mono(12f, FontWeight.Bold, 0.72f)
            Row(Modifier.fillMaxWidth().height(18.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(ScheduleBoard.span(session, zone), style = line, color = ink, maxLines = 1,
                     modifier = Modifier.width(Heights.time))
                Text(session.stageWords, style = line, color = ink, maxLines = 1, overflow = TextOverflow.Clip,
                     modifier = Modifier.weight(1f))
                Text(countdown, style = Theme.mono(11f, if (on && !over) FontWeight.Bold else FontWeight.Medium, 0.66f),
                     color = if (over) Theme.dim else if (on) Theme.accent else Theme.text2, maxLines = 1,
                     textAlign = TextAlign.End, modifier = Modifier.width(Heights.countdown))
            }
            Box(Modifier.fillMaxWidth().height(22.dp), contentAlignment = Alignment.CenterStart) {
                Text(if (names.isEmpty() && whole != null) "${session.headline} ›" else session.headline,
                     style = Theme.sans(17f, FontWeight.Medium), color = ink,
                     maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        Who(session, names, whole != null, over, width, ::opens)
    }
}

/** The third line, at the row's foot: each name a key 44 high, or plain text; the names that do not fit counted. */
@Composable
private fun Who(session: ProgrammeSession, names: List<ProgrammeName>, whole: Boolean, dim: Boolean, width: Dp,
                opens: (ProgrammeName) -> Boolean) {
    if (names.isEmpty()) return
    val view = scheduleView
    val measurer = rememberTextMeasurer()
    val density = LocalDensity.current
    val nameStyle = Theme.sans(15f)
    val countStyle = Theme.mono(12f)
    fun label(n: ProgrammeName) = if (opens(n)) "${n.name} ›" else n.name
    val from = minOf(view.turned[session.id] ?: 0, maxOf(names.size - 1, 0))
    val rest = names.drop(from)
    val shown = remember(rest, width, from) {
        with(density) {
            fun measure(text: String, style: androidx.compose.ui.text.TextStyle) =
                measurer.measure(text, style).size.width.toFloat()
            val widths = rest.map { measure(label(it), nameStyle) }
            val gap = Heights.nameGap.toPx()
            val room = width.toPx()
            var fit = minOf(1, rest.size)
            for (count in rest.size downTo 1) {
                var total = widths.take(count).sum() + gap * (count - 1)
                if (count < rest.size) total += gap + measure("+${rest.size - count}", countStyle)
                else if (from > 0) total += gap + measure("←", countStyle)
                if (total <= room) { fit = count; break }
            }
            fit
        }
    }
    val left = rest.size - shown
    Row(Modifier.fillMaxSize(), verticalAlignment = Alignment.Bottom) {
        rest.take(shown).forEachIndexed { index, name ->
            val gap = if (index == 0) 0.dp else Heights.nameGap
            val text = @Composable {
                Text(label(name), style = nameStyle, color = if (dim) Theme.dim else Theme.ink, maxLines = 1,
                     overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(bottom = 5.dp))
            }
            if (!whole && opens(name)) {
                Box(Modifier.padding(start = gap).height(44.dp).clickable { view.page = name.slug },
                    contentAlignment = Alignment.BottomStart) { text() }
            } else {
                Box(Modifier.padding(start = gap), contentAlignment = Alignment.BottomStart) { text() }
            }
        }
        if (left > 0 || from > 0) {
            Spacer(Modifier.weight(1f))
            Box(
                Modifier.height(44.dp).widthIn(min = 44.dp)
                    .clickable { view.turn(session.id, if (left > 0) from + shown else 0) },
                contentAlignment = Alignment.BottomEnd,
            ) {
                Text(if (left > 0) "+$left" else "←", style = countStyle, color = if (dim) Theme.dim else Theme.text2,
                     modifier = Modifier.padding(bottom = 6.dp))
            }
        }
    }
}

/**
 * A speaker's page over the Schedule, from the programme alone: their photo when it loads, name, line (its Markdown
 * links as their names), their sessions with countdowns on a clock of their own, their links. Its bar keeps the
 * session's state and STOP, and no tap goes through it to the Schedule beneath. In a live session a line typed here
 * goes as CHAT's own line, saying whose page it was typed on (`About Ines Okafor: <his words>`), and the Schedule gives
 * way to the feed.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PersonPage(programme: Programme, speaker: ai.stage11.familiar.protocol.ProgrammeSpeaker, server: String,
                       canAsk: Boolean, speaking: Boolean, state: StateWord?) {
    val view = scheduleView
    val p = speaker.person
    val zone = programme.zoneId
    val sessions = remember(programme, speaker) {
        speaker.sessions.mapNotNull { id -> programme.sessions.firstOrNull { it.id == id } }
            .ifEmpty { programme.sessions.filter { s -> s.speakers.any { it.slug == speaker.slug } } }
    }
    val now = clockAt(sessions, zone) { at ->
        listOfNotNull(TalkTime.nextChange(sessions, at, zone), ScheduleBoard.midnight(at, zone)).min()
    }
    Column(Modifier.fillMaxSize().background(Theme.surface)
               .pointerInput(Unit) { awaitPointerEventScope { while (true) awaitPointerEvent() } }) {
        Bar(state, speaking, key = { BarKey("✕ CLOSE") { view.page = null } }) { Caption("Person", size = 11f) }
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 18.dp, vertical = 18.dp)) {
            p.photoUrl?.let { path ->
                val photo by produceState<ImageBitmap?>(null, path) {
                    value = withContext(Dispatchers.IO) { Photos.load(server, path) }
                }
                photo?.let {
                    Image(it, contentDescription = p.name, contentScale = ContentScale.Crop,
                          modifier = Modifier.size(120.dp).border(1.dp, Theme.edge))
                    Spacer(Modifier.height(14.dp))
                }
            }
            Text(p.name, style = Theme.sans(28f, FontWeight.SemiBold), color = Theme.text)
            p.status?.let { Caption(it, size = 11f, color = Theme.accent, modifier = Modifier.padding(top = 4.dp)) }
            if (p.oneLine.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                // Its Markdown links as their names, tappable, as the feed's person card draws them (PROTOCOL.md, card).
                Linked(p.oneLine, 17, Theme.text)
            }
            if (sessions.isNotEmpty()) {
                ZoneHeading("A", "Sessions")
                sessions.forEach { s ->
                    val over = s.isOver(now)
                    Column(Modifier.fillMaxWidth().footRule().padding(vertical = 10.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("${TalkTime.day(s.startsAt, now, zone).uppercase(Locale.US)} ${ScheduleBoard.span(s, zone)} · ${s.stageWords}",
                                 style = Theme.mono(12f, FontWeight.Bold, 0.72f), color = if (over) Theme.dim else Theme.ink,
                                 maxLines = 1, modifier = Modifier.weight(1f))
                            Text(TalkTime.countdown(s, now).uppercase(Locale.US), style = Theme.mono(11f, tracking = 0.66f),
                                 color = if (over) Theme.dim else if (s.isOn(now)) Theme.accent else Theme.text2)
                        }
                        Text(s.headline, style = Theme.sans(17f, FontWeight.Medium), color = if (over) Theme.dim else Theme.text)
                    }
                }
            }
            if (p.links.isNotEmpty()) {
                val uri = LocalUriHandler.current
                ZoneHeading("B", "Links")
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    p.links.take(10).forEach { link ->
                        Box(Modifier.height(44.dp).background(Theme.chip).border(1.dp, Theme.edge)
                                .clickable { runCatching { uri.openUri(link.url) } }.padding(horizontal = 12.dp),
                            contentAlignment = Alignment.Center) {
                            Text((link.label ?: link.kind).uppercase(Locale.US), style = Theme.mono(12f, FontWeight.SemiBold, 0.72f),
                                 color = Theme.text)
                        }
                    }
                }
            }
        }
        if (canAsk) AskAbout(p.name)
    }
}

@Composable
private fun AskAbout(name: String) {
    var text by remember(name) { mutableStateOf("") }
    fun send() {
        val typed = text.trim()
        if (typed.isEmpty()) return
        if (Familiar.say("About $name: $typed")) {
            text = ""
            scheduleView.close()
        }
    }
    Row(Modifier.fillMaxWidth().headRule().padding(horizontal = 18.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically) {
        BasicTextField(
            value = text,
            onValueChange = { text = it },
            textStyle = Theme.sans(17f).copy(color = Theme.text),
            cursorBrush = SolidColor(Theme.accent),
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
            keyboardActions = KeyboardActions(onSend = { send() }),
            modifier = Modifier.weight(1f).background(Theme.field).border(1.dp, Theme.edge).padding(12.dp),
            decorationBox = { inner ->
                if (text.isEmpty()) Text("Ask about ${name.substringBefore(' ')}", style = Theme.sans(17f), color = Theme.dim)
                inner()
            },
        )
        Text("SEND", style = Theme.mono(12f, FontWeight.Bold, 0.72f),
             color = if (text.isBlank()) Theme.dim else Theme.text,
             modifier = Modifier.clickable { send() }.padding(14.dp))
    }
}
