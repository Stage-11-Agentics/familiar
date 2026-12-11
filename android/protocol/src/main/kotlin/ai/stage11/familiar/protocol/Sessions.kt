package ai.stage11.familiar.protocol

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import java.util.UUID

/** The screen: the start screen, a recording left open (RESUME or END), or the session recording. */
enum class Phase { IDLE, LEFT_OPEN, RECORDING }

/** A recording the app was closed in while it recorded, as a launch found it: nothing opens until RESUME or END. */
data class LeftOpen(val beganAt: String, val recordedSamples: Long, val unsentSamples: Long)

/** What the screen shows of the sessions. */
data class View(
    val phase: Phase = Phase.IDLE,
    val link: LinkState = LinkState.OFFLINE,
    val linkWhy: String? = null,
    /** *(w17)* The codec the live link's audio goes in (`opus` or `pcm`), once the server has answered. */
    val codec: String? = null,
    val beganAt: String? = null,
    val sessionId: String? = null,
    val offRecord: Boolean = false,
    val lastLine: String? = null,
    val feed: List<Item> = emptyList(),
    val problem: String? = null,
    /** *(w17)* The server refused this phone's Start (another phone records): its words, shown large. */
    val refused: String? = null,
    /** The proposal whose line is being said now (STOP shows while it is). */
    val speaking: String? = null,
    val leftOpen: LeftOpen? = null,
    /** Ended sessions still sending their rest in the background. */
    val finishing: Int = 0,
    /** *(w15)* The agent listening in the session on screen (`gregorovich`, `phosphor`): the band's first line. */
    val agent: String? = null,
    /** *(w15)* Off the record because a speaker asked for no AIs (null: on the record, or off by his own tap). */
    val noAIs: NoAIsLeave? = null,
    /** *(w15)* BACK ON THE RECORD asked first, while the talk is on: the band shows the question. */
    val askingBack: Boolean = false,
    /** *(w15)* The day's first Start: the badges' gate covers the live screen until one tap. */
    val badgeGate: Boolean = false,
    /** *(w15)* At a Start while notifications were never asked about, after the badges' gate: one line of why. */
    val notifyGate: Boolean = false,
    /** *(w15)* An ask card to bring into view (a tap on its notification); `seq` grows with each such tap. */
    val surface: Surface? = null,
    /**
     * *(w17)* The programme's version in the server's last `status` (`schedule`), null when it has none: a phone that
     * keeps the programme fetches it when this differs from the one it holds (PROTOCOL.md, The programme).
     */
    val schedule: String? = null,
    /** *(w17, the Pixel's Menu)* The live session's final transcript lines, oldest first (the Transcript). */
    val lines: List<String> = emptyList(),
    /** *(w17, the Menu's Tech)* The session's spend so far, from the server's `status` (`spend_usd`). */
    val spend: Double? = null,
    /**
     * *(w17, the talk key)* The session's mode (`talk`, `casual`): his tap waiting to be taken, else the server's
     * `status`; and the talk whose START is in force (`status` `talk`), which his END names.
     */
    val mode: String? = null,
    val talk: String? = null,
    /** *(w17, the Menu's Tech)* The listener's newest finished requests, newest first, one line each. */
    val requests: List<String> = emptyList(),
)

/** *(w15)* A card to bring into view, once per `seq`. */
data class Surface(val id: String, val seq: Int)

/** What the platform does for the sessions (on Android: the recording service, the speech engine, the main looper). */
interface Platform {
    /**
     * The microphone opens: only ever after his Start, RESUME or Back On, for the recording `input` names. Every
     * buffer it hands over carries that number to [Sessions.audio], which gives it to that recording alone and to none
     * after it.
     */
    fun openInput(input: Long)

    /**
     * The microphone closes: at End, at a stop, and off the record (Android's mic indicator goes out). *(w17)* It
     * returns once the input has handed over the buffer it read before the close ([Capture.stop]), waiting no longer
     * than [Capture.STOP_WAIT_MS]: a tap that closes it first (End, Off) keeps what was said before it.
     */
    fun closeInput()
    fun speak(id: String, text: String)
    /** Every line being said or waiting to be said stops now. */
    fun silence()
    /** Keep the process working while any session records or sends (the foreground service). */
    fun working(on: Boolean)
    fun changed(view: View)
    /** Runs `body` on the sessions' thread (the main thread), after `delayMs`. */
    fun post(delayMs: Long, body: () -> Unit)
    fun now(): Long = System.currentTimeMillis()

    /**
     * *(w15)* An ask card came: its strong haptic (in front only) and its one notification, whose one action, LEAVE,
     * runs from the lock screen ([Sessions.askAlertAnswered] with `key` and `scope`).
     */
    fun askArrived(ask: NoAIsAsk, key: String, scope: String) {}
    /** *(w15)* These ask cards' notifications go (answered, closed). */
    fun askGone(keys: List<String>, scope: String) {}
    /** *(w15)* Every ask notification goes: a Start or a resume begins with none. */
    fun asksCleared() {}
    /** *(w15)* The badges were not yet confirmed on the phone's local day. */
    fun badgeDue(): Boolean = false
    /** *(w15)* The badges are confirmed for the day. */
    fun badgeConfirmed() {}
    /** *(w15)* Notifications were never asked about. */
    fun notifyUndetermined(): Boolean = false
}

/**
 * The app's sessions (ios/Familiar/AppModel.swift is the model): at most one on screen recording, any number of ended
 * ones finishing in the background on engines of their own, so a new Start never waits for one (PROTOCOL.md, the
 * iPhone app, w10). A launch never turns the microphone on: a recording the app was killed in waits for RESUME or END
 * (w12). Everything runs on the platform's thread; engines report through [Platform.post].
 */
class Sessions(
    private val root: File,
    private val platform: Platform,
    private val newEngine: (LocalSession, EngineListener) -> SessionEngine,
) {
    /**
     * `input`: the input open for it now (0: none, an ended recording finishing); a new one at each Back On. Read on the
     * input's thread too.
     */
    private class Running(val engine: SessionEngine, val dir: File, @Volatile var input: Long = 0)
    private class Choice(val verdict: String, val seq: Int)

    /** The session on screen, recording; read on the input's thread too. */
    @Volatile private var live: Running? = null
    private val finishing = mutableListOf<Running>()
    private var leftOpen: LocalSession? = null
    private var feed = Feed()
    /** The session whose feed is on screen (the live one, or the last one after End). */
    private var feedDir: File? = null
    private var view = View()
    private var visible = false
    private var onScreen: Set<String> = emptySet()
    /** Cards and proposals of the live session reported `rendered`. */
    private val rendered = mutableSetOf<String>()
    /** A side (LIKE, DON'T LIKE) waiting for its reason, per card. */
    private val choosing = mutableMapOf<String, Choice>()
    private var choices = 0
    /** *(w17, NEW CARDS)* His `prefs`, given to each session's engine as it starts. */
    private var prefs: JsonObject? = null
    /** *(w17, the talk key)* The `at` of his last mode tap until a `status` names it as taken. */
    private var pendingMode: String? = null
    /** Lines of the live session given to the speech engine and not yet done: only these may report `spoken`. */
    private val voicing = mutableSetOf<String>()
    /** *(w15)* This session's ask notifications' scope: an answer on another's (an earlier session's) does nothing. */
    private var alertScope = ""
    private var surfaces = 0
    /** The inputs opened so far: each recording's is its own number, never used again. */
    private var inputs = 0L

    /** Once per process: the newest feed on screen, ended recordings sent in the background, one left open shown. */
    fun launch() {
        // (w15) An ask's notification from a process that died answers nothing now (its scope is gone): none stays.
        platform.asksCleared()
        showNewestFeed()
        takeUp()
        LocalSession.forgetAcked(root)   // recordings finished before this launch, the server holding all of each
    }

    /** Start: a new recording, unless one records or one left open waits for his answer. False when none began. */
    fun start(server: String, params: StartParams): Boolean {
        if (live != null || leftOpen != null) return false
        attach(LocalSession.create(root, server, params), fresh = true)
        // (w15) The day's first Start asks for the badges, then (never asked before) about notifications. Recording
        // began at Start as always: the gates cover the screen, never the recording.
        set(view.copy(badgeGate = platform.badgeDue(), notifyGate = platform.notifyUndetermined()))
        return true
    }

    /** RESUME: the recording left open goes on as it was, the same session, and the input opens now. */
    fun resume() {
        val store = leftOpen ?: return
        if (live != null) return
        leftOpen = null
        attach(store, fresh = false)
    }

    /** END on a recording left open: its End is kept at what the phone holds, it goes up unseen, the input never opens. */
    fun endLeftOpen() {
        val store = leftOpen ?: return
        leftOpen = null
        store.markEnd()
        finishInBackground(store)
        set()
        takeUp()
    }

    /**
     * End: the input closes, speech stops, and the screen goes to Start at once; the session finishes on its own
     * engine, unseen (the rest of its audio, then `stop`), however long its server takes.
     */
    fun end() {
        val running = live ?: return
        commitAll(running)   // a side still waiting for its reason goes now, before the session's stop
        // (w17, Astra on ce91b927) The input closes first, while the recording still takes its buffers: the one read
        // as End landed, said before the tap, reaches the engine ahead of its End.
        platform.closeInput()
        running.engine.end()
        ended(running)
    }

    /**
     * His one tap: off the record (his own pause) or back on. *(w15)* Off for a speaker's request, the record key is
     * BACK ON THE RECORD's, which may ask first ([backTapped]); never locked.
     */
    fun offRecord(out: Boolean) {
        if (!out && view.noAIs != null) {
            backTapped()
            return
        }
        setRecord(out, null)
    }

    private fun setRecord(out: Boolean, leave: NoAIsLeave?) {
        val running = live ?: return
        if (out) dropAsks()   // (w15) an ask he has not answered closes, nothing sent
        set(view.copy(noAIs = if (out) leave else null, askingBack = false))
        // (w17) Off, the input closes first, as at End: the buffer read as he tapped is kept ahead of the tap's ai_out.
        if (out) platform.closeInput()
        running.engine.offRecord(out, leave)
    }

    // (w15) the conference's rules ------------------------------------------------------------------------------------

    /**
     * A request for no AIs: the server's `no_ais_ask` event (`by` `server`, heard in the transcript; `schedule`, a
     * talk marked without AIs). On the record and not ending, one card of the phone's own comes into the feed as any
     * card does, asking him to LEAVE or STAY, with a strong haptic and one notification; nothing else changes. One
     * request, one card: an ask that is the same request as one this session already raised (open, answered or
     * closed; [NoAIsAsk.isSameRequest]) raises no card, haptic or notification, as the server's replay to a phone that
     * resumes. (The iPhone also hears requests in its own on-device words, `by` `phone`; the Pixel has no recognizer,
     * GrapheneOS ships none, so its asks come only from the server, whenever the link is up: Rules.kt.)
     */
    fun noAIsAsked(ask: NoAIsAsk) {
        val running = live ?: return
        if (view.offRecord || feedDir != running.dir) return
        if (feed.items.any { item -> item.ask?.let(ask::isSameRequest) == true }) return
        var n = feed.items.count { it.ask != null }
        var id: String
        do {
            n += 1
            id = NoAIsAsk.ID_PREFIX + n
        } while (feed.items.any { it.id == id })
        local(ask.message(id, LocalSession.at(platform.now())))
        platform.askArrived(ask, id, alertScope)
    }

    /**
     * LEAVE: his one tap off the record, with the reason (`ai_out` `reason` `no_ais` and the ask's `by`, `heard`,
     * `at`), so the band shows why and BACK ON THE RECORD may ask first while the talk is on. The notification's
     * LEAVE is the same.
     */
    fun leaveForAsk(key: String) {
        if (live == null || view.offRecord) return
        val ask = answer(key, AskAnswer.LEFT) ?: return
        setRecord(true, ask.leave)
    }

    /** STAY: the card answered, `no_ais_stay` sent at once, ahead of the audio not yet sent; still on the record. */
    fun stayForAsk(key: String) {
        val running = live ?: return
        val ask = answer(key, AskAnswer.STAYED) ?: return
        running.engine.sendStay(ask.fields())
    }

    /**
     * His answer on an ask's notification, for this session only (`scope`): LEAVE is the card's LEAVE; a tap on the
     * notification brings the card into view. A card answered or closed stays as it is.
     */
    fun askAlertAnswered(leave: Boolean, key: String, scope: String) {
        if (leave && live == null) leaveLeftOpen(key, scope)
        if (scope != alertScope || live == null) return
        val ask = feed.items.firstOrNull { it.id == key }?.ask ?: return
        if (ask.closed) return
        if (leave) leaveForAsk(key) else set(view.copy(surface = Surface(key, ++surfaces)))
    }

    /**
     * LEAVE on the notification of a process that died with the card open (W15's review): the recording is left
     * open, its notification's scope names it. The card is answered LEFT and the leave kept in its folder, so RESUME
     * comes back off the record with the reason; the microphone stays shut until RESUME, as always.
     */
    private fun leaveLeftOpen(key: String, scope: String) {
        val store = leftOpen ?: return
        if (scope.substringBefore('.') != store.meta.startId || feedDir != store.dir) return
        val item = feed.items.firstOrNull { it.id == key } ?: return
        val ask = item.ask?.takeIf { it.open } ?: return
        val answered = ask.copy(answer = AskAnswer.LEFT, answeredAt = LocalSession.at(platform.now()))
        SessionEngine.leaveLeftOpen(store, answered.leave)
        local(answered.message(key, item.at))
        platform.askGone(listOf(key), scope)
    }

    /**
     * BACK ON THE RECORD (the record key's tap is the same): while the talk is on (before its `until`), or while the
     * leave itself is not yet known, it asks first; with no talk known, or after its end, back on at once. Coming back
     * is only ever this tap.
     */
    fun backTapped() {
        if (live == null || !view.offRecord) return
        if (view.noAIs?.asksFirst(platform.now()) == true) {
            set(view.copy(askingBack = true))
            return
        }
        backOnRecord()
    }

    /** YES to the band's question, or BACK ON THE RECORD with nothing to ask: back on the record (`ai_in`). */
    fun backOnRecord() = setRecord(false, null)

    /** STAY OFF: the notice comes back, still off the record. */
    fun stayOff() = set(view.copy(askingBack = false))

    /** One tap on the badges' gate: kept for the day, and sent to the session (`badge`). */
    fun confirmBadges(shown: Boolean) {
        platform.badgeConfirmed()
        set(view.copy(badgeGate = false))
        live?.engine?.sendBadge(shown)
    }

    /** CONTINUE on the notifications' line: the system's question comes next (the screen asks it, once). */
    fun notifyContinue() = set(view.copy(notifyGate = false))

    /** The ask card `key` answered, once: kept with the feed, its notification gone. */
    private fun answer(key: String, answer: AskAnswer): NoAIsAsk? {
        val item = feed.items.firstOrNull { it.id == key } ?: return null
        val ask = item.ask?.takeIf { it.open } ?: return null
        val answered = ask.copy(answer = answer, answeredAt = LocalSession.at(platform.now()))
        local(answered.message(key, item.at))
        platform.askGone(listOf(key), alertScope)
        return answered
    }

    /** Asks he has not answered close, nothing sent: the session went off another way, or ended. */
    private fun dropAsks() {
        val open = feed.items.filter { it.ask?.open == true }
        if (open.isEmpty()) return
        for (item in open) local(item.ask!!.copy(closed = true).message(item.id, item.at))
        platform.askGone(open.map { it.id }, alertScope)
    }

    /**
     * From the input's thread: a buffer from the input opened for recording `input`, its first sample heard no earlier
     * than `capturedAt` (System.nanoTime's clock). Taken only while that recording is the live one: a buffer an input
     * hands over late, after its recording ended (its thread held past End), never reaches a recording started since.
     * `earliest` has no default, as [SessionEngine.audio]'s.
     */
    fun audio(input: Long, pcm: ByteArray, capturedAt: Long, earliest: Long) {
        val running = live ?: return
        if (running.input != input) return
        running.engine.audio(pcm, capturedAt, earliest)
    }

    /**
     * The app is in front with the screen on (`true`), or not: nothing is seen while it is not, and what is on screen
     * is seen as it comes back (a pause and resume may bring no new layout).
     */
    fun visible(on: Boolean) {
        visible = on
        if (!on) return
        // The process is kept working only from the foreground (Android refuses a microphone service started behind).
        if (live != null || finishing.isNotEmpty()) platform.working(true)
        report()
    }

    /**
     * The cards and proposals whole on screen now. Each is reported `rendered` once, and only while the app is in
     * front: one that arrived locked, in the background or scrolled away is not seen (PROTOCOL.md: `rendered` means
     * drawn; a night card's render is when it counts as shown).
     */
    fun seen(ids: Collection<String>) {
        onScreen = ids.toSet()
        report()
    }

    /**
     * His rating (PROTOCOL.md, the iPhone app, w7: feedback is sent once). A reason goes at once, as one `react` with
     * the reason's verdict; a side alone waits [SIDE_WAIT_MS] for its reason, a second tap on it sends it now, the
     * other side starts the wait afresh, and End sends it. Once sent the card's rating is locked; the react is kept
     * and sent again with its ref until the server's event for that ref.
     */
    fun rate(id: String, verdict: String) {
        val running = live ?: return
        val item = feed.items.firstOrNull { it.id == id } ?: return
        if (item.ratingRef != null) return
        val side = verdict == LIKE || verdict == DISLIKE
        if (side && choosing[id]?.verdict != verdict) {
            val choice = Choice(verdict, ++choices)
            choosing[id] = choice
            // Shown at once, kept nowhere: only what is sent belongs in the feed's file.
            if (feed.apply(buildJsonObject { put("type", "rated"); put("id", id); put("verdict", verdict) })) {
                set(view.copy(feed = feed.items))
            }
            platform.post(SIDE_WAIT_MS) { if (choosing[id] === choice && live === running) commit(running, id, verdict) }
            return
        }
        commit(running, id, verdict)
    }

    /** MORE on a card: asked again on each new link until answered or its wait runs out (then MORE is offered again). */
    fun more(id: String) {
        val running = live ?: return
        val item = feed.items.firstOrNull { it.id == id } ?: return
        val now = platform.now()
        if (!item.hasMore || item.more != null || item.morePending(now)) return
        local(buildJsonObject { put("type", "more_asked"); put("id", id); put("at", LocalSession.at(now)) })
        running.engine.askMore(id, now)
    }

    /**
     * Say it (`keep`) or not (`dismiss`) on a proposal still open: kept and sent again with its ref until the server
     * takes it, so a tap lost with the link never reads SENT with nothing said; nothing past its `expires_at`.
     */
    fun answer(id: String, accept: Boolean) {
        val running = live ?: return
        val item = feed.items.firstOrNull { it.id == id && it.isProposal } ?: return
        if (item.offer(platform.now()) != Offer.OPEN) return
        val ref = newRef("k")
        local(buildJsonObject { put("type", "answered"); put("id", id); put("accept", accept); put("ref", ref) })
        running.engine.sendKept(ref, buildJsonObject {
            put("type", "react"); put("id", id); put("verdict", if (accept) "keep" else "dismiss"); put("via", "phone")
            put("ref", ref)
        })
    }

    /**
     * A typed line to the agent (`say` with a ref), shown in the feed as his and kept until the server settles it.
     * Off the record nothing is sent: false, and the screen keeps the draft.
     */
    fun say(text: String): Boolean {
        val trimmed = text.trim()
        val running = live ?: return false
        if (trimmed.isEmpty() || view.offRecord) return false
        val ref = newRef("q")
        local(buildJsonObject {
            put("type", "mine"); put("id", "y-$ref"); put("text", trimmed); put("ref", ref)
            put("at", LocalSession.at(platform.now()))
        })
        running.engine.sendKept(ref, buildJsonObject { put("type", "say"); put("text", trimmed); put("ref", ref) })
        return true
    }

    /**
     * *(w17, the Pixel's Menu, NEW CARDS)* How many (`cards`) and Deeper cards (`deep`), sent as `prefs` to the live
     * session's server now and on every link, and to every session started from here on.
     */
    fun setPrefs(cards: String, deep: String) {
        val message = buildJsonObject { put("type", "prefs"); put("cards", cards); put("deep", deep) }
        prefs = message
        live?.engine?.setPrefs(message)
    }

    /**
     * *(w17, the talk key; the iPhone's TalkKey)* START TALK sends `mode` `talk` with no talk (the Menu's Spoken lines
     * NEVER on the wire); TALK MODE · END sends `casual`, naming the talk a card's START started when there is one. The
     * tap has one time, its `at`, kept and sent until a `status` takes it. False with no live session.
     */
    fun tapTalk(): Boolean {
        val running = live ?: return false
        val mode = if (view.mode == TALK) CASUAL else TALK
        val at = LocalSession.at(platform.now())
        pendingMode = at
        running.engine.sendMode(buildJsonObject {
            put("type", "mode"); put("mode", mode)
            if (mode == CASUAL) view.talk?.let { put("talk", it) }
            put("at", at)
        })
        set(view.copy(mode = mode))
        return true
    }

    /**
     * STOP: the voice stops at once and drops what waits; every such line shows as stopped and the server hears
     * `react` stop for each, as the iPhone's `stopSpeech`. (w17, Astra on 8cf744a0) The line being said may not be the
     * one the screen names (`saying`, from the speech engine, beside every line still to come): none goes unreported.
     */
    fun stopSpeech(saying: String?) {
        val ids = LinkedHashSet<String>().apply {
            saying?.let(::add)
            addAll(voicing)
            view.speaking?.let(::add)
        }
        if (ids.isEmpty()) return
        platform.silence()
        voicing.clear()
        for (id in ids) {
            local(buildJsonObject { put("type", "speech"); put("id", id); put("state", Speech.STOPPED.name) })
            live?.engine?.send(buildJsonObject {
                put("type", "react"); put("id", id); put("verdict", "stop"); put("via", "phone")
            })
        }
        set(view.copy(speaking = null))
    }

    /** The speech engine said line `id` to its end. Only a line End, a stop or off the record did not cut is `spoken`. */
    fun spoken(id: String, startedAt: String, endedAt: String) {
        if (!voicing.remove(id)) return
        local(buildJsonObject { put("type", "speech"); put("id", id); put("state", Speech.SPOKEN.name) })
        live?.engine?.send(buildJsonObject {
            put("type", "spoken"); put("id", id); put("started_at", startedAt); put("ended_at", endedAt)
        })
        if (view.speaking == id) set(view.copy(speaking = null))
    }

    fun speechStopped(id: String) {
        voicing.remove(id)
        if (feed.items.firstOrNull { it.id == id }?.speech == Speech.SPEAKING) {
            local(buildJsonObject { put("type", "speech"); put("id", id); put("state", Speech.STOPPED.name) })
        }
        if (view.speaking == id) set(view.copy(speaking = null))
    }

    fun speechFailed(id: String?, why: String) {
        if (id != null) speechStopped(id)
        set(view.copy(problem = "Say it: $why"))
    }

    /** Waits for everything every engine was given (tests). */
    fun sync() {
        (listOfNotNull(live) + finishing).forEach { it.engine.sync() }
    }

    /** The process goes away (tests): every engine closes, every recording kept on disk as it is. */
    fun close() {
        (listOfNotNull(live) + finishing).forEach {
            it.engine.close()
            runCatching { it.engine.sync() }   // its last write is done before another process takes the folder
        }
        live = null
        finishing.clear()
        leftOpen?.close()
        leftOpen = null
    }

    // sessions --------------------------------------------------------------------------------------------------------

    /**
     * Every recording not yet stopped that no engine here holds: an ended one finishes in the background; the oldest
     * other one is shown left open, its input closed, while nothing records (a launch never turns the microphone on).
     */
    private fun takeUp() {
        val held = (listOfNotNull(live) + finishing).map { it.dir }.toSet() + listOfNotNull(leftOpen?.dir)
        for (store in LocalSession.unfinished(root, held)) {
            when {
                store.ending -> finishInBackground(store)
                leftOpen == null && live == null -> leftOpen = store
                else -> store.close()   // another left open: shown once this one is answered, or at the next launch
            }
        }
        leftOpen?.let { showFeed(it.dir) }
        set()
    }

    private fun run(store: LocalSession, input: Long = 0): Running {
        lateinit var running: Running
        val engine = newEngine(store, listenerFor { running })
        running = Running(engine, store.dir, input)
        prefs?.let(engine::setPrefs)   // (w17) never sent by one already ending
        engine.begin()
        return running
    }

    private fun finishInBackground(store: LocalSession) {
        finishing += run(store)
        platform.working(true)
    }

    private fun attach(store: LocalSession, fresh: Boolean) {
        if (fresh) {
            feed = Feed()
            feedDir = store.dir
        } else {
            showFeed(store.dir)
        }
        rendered.clear()
        if (fresh) onScreen = emptySet()   // after RESUME the same feed stays on screen, and is seen now
        choosing.clear()
        voicing.clear()
        // (w15) A Start or a resume begins with no ask notification, and a scope of its own: an earlier one's does
        // nothing. Off for a speaker's request, it says so as it was; an ask left unanswered when it went off closes.
        alertScope = store.meta.startId + "." + LocalSession.newStartId()   // its recording's, so a relaunch knows it
        platform.asksCleared()
        val off = store.meta.offRecord
        val running = run(store, input = ++inputs)
        live = running
        if (off) dropAsks()
        set(view.copy(
            link = LinkState.CONNECTING, linkWhy = null, codec = null, beganAt = store.meta.beganAt,
            sessionId = store.meta.sessionId, offRecord = off, lastLine = null, problem = null, feed = feed.items,
            refused = null, speaking = null, agent = store.meta.params.agent,
            noAIs = if (off) store.meta.noAis else null, askingBack = false, badgeGate = false, notifyGate = false,
            surface = null, lines = emptyList(), spend = null, mode = null, talk = null, requests = emptyList(),
        ))
        pendingMode = null
        platform.working(true)
        // (w17) A recording RESUMEd off the record opens its input only at Back On.
        if (!store.meta.offRecord) platform.openInput(running.input)
        report()
        // A MORE still waiting when the app went away is asked again, within its wait.
        val now = platform.now()
        for (item in feed.items) {
            if (item.morePending(now)) running.engine.askMore(item.id, LocalSession.millis(item.moreAskedAt)!!)
        }
    }

    /** The session on screen ended (his End, the server's `end`, a refusal): the screen is the start screen again. */
    private fun ended(running: Running) {
        if (live !== running) return
        dropAsks()   // (w15) an ask he has not answered is over with the session, nothing sent
        live = null
        finishing += running
        platform.closeInput()
        silence()
        rendered.clear()
        onScreen = emptySet()
        set(view.copy(link = LinkState.OFFLINE, linkWhy = null, offRecord = false).noRules())
    }

    private fun finished(running: Running) {
        running.engine.close()
        if (live === running) {
            // Stopped while it recorded (`stopped`, `unknown_session`): nothing more is taken or said.
            dropAsks()
            live = null
            platform.closeInput()
            silence()
            set(view.copy(link = LinkState.OFFLINE, linkWhy = null, offRecord = false).noRules())
        }
        finishing.remove(running)
        LocalSession.forgetAcked(root)   // its audio goes once the server holds every sample of it
        set()
        if (live == null && finishing.isEmpty()) platform.working(false)
    }

    /**
     * Back on the record (his tap or the server's gate): the input, closed for the pause, opens afresh under a new
     * number, and anything the one before still hands over is refused. A buffer is dated by frames counted from its input's opening
     * ([CaptureClock]), a count that errs early by a thousandth of the time since; counted from an opening after Back
     * On, what is said after it is kept, and only about the first [CaptureClock.OPEN_EARLY_NS] of it is lost.
     */
    private fun reopen(running: Running) {
        running.input = ++inputs
        platform.openInput(running.input)
    }

    /** Speech stops now, queued lines too; none of them reports `spoken`. */
    private fun silence() {
        platform.silence()
        voicing.clear()
        view.speaking?.let { id ->
            if (feed.items.firstOrNull { it.id == id }?.speech == Speech.SPEAKING) {
                local(buildJsonObject { put("type", "speech"); put("id", id); put("state", Speech.STOPPED.name) })
            }
        }
        set(view.copy(speaking = null))
    }

    private fun listenerFor(owner: () -> Running) = object : EngineListener {
        private fun main(body: (Running) -> Unit) = platform.post(0) { body(owner()) }

        override fun message(type: String, msg: JsonObject) = main { reduce(it, type, msg) }
        override fun link(state: LinkState, why: String?) = main {
            if (it === live) set(view.copy(link = state, linkWhy = why))
        }
        override fun codec(name: String) = main { if (it === live) set(view.copy(codec = name)) }
        override fun named(sessionId: String) = main { if (it === live) set(view.copy(sessionId = sessionId)) }
        override fun ending(byServer: Boolean) = main {
            if (it === live) commitAll(it)
            ended(it)
        }
        override fun finished() = main { finished(it) }
        override fun gate(offRecord: Boolean) = main {
            if (it !== live) return@main
            if (offRecord) {
                silence()   // off the record nothing is said (the server cancels what it owed)
                dropAsks()  // (w15) gone off another way (a viewer's pause): an ask he has not answered closes
                // (w17, W15's review #7) Nor heard: the input closes, so Android's mic indicator goes out for the
                // pause (a no-AIs leave included). The iPhone keeps its input running (iOS would suspend the app);
                // here the foreground service keeps the process, and Back On opens the input afresh.
                platform.closeInput()
            } else {
                reopen(it)
            }
            // (w15) Back on however it came (another client's `ai_in`, the server's status): no reason stands.
            set(view.copy(offRecord = offRecord, askingBack = view.askingBack && offRecord,
                          noAIs = view.noAIs.takeIf { offRecord }))
        }
        override fun noAIs(was: NoAIsLeave?, now: NoAIsLeave?) = main {
            // (w15) Taken only while the screen still shows what the engine had kept: a tap of his since then wins.
            if (it !== live || view.noAIs != was || (now != null && !view.offRecord)) return@main
            set(view.copy(noAIs = now, askingBack = view.askingBack && now != null))
        }
        override fun refused(code: String, message: String) = main {
            // The words are for the screen this session was on: not for a session started since.
            val shown = it === live || live == null
            ended(it)
            if (shown) set(view.copy(refused = message))
        }
    }

    private fun reduce(from: Running, type: String, msg: JsonObject) {
        // An ended session finishing unseen: its cards wait on the server; only the feed on screen takes them.
        if (from.dir != feedDir) return
        val isLive = from === live
        // (A card sent again because its `rendered` was lost with a link is reported again by the engine.)
        if (type in Feed.KEPT && feed.apply(msg)) {
            keep(msg)
            set(view.copy(feed = feed.items))
        }
        // An ended session shows nothing more: nothing of it is said, rendered or reported.
        if (!isLive) return
        when (type) {
            "speak" -> {
                // Only a line this session has not said yet, and never off the record.
                val id = msg.str("id") ?: return
                val item = feed.items.firstOrNull { it.id == id }
                if (view.offRecord || id in voicing || (item != null && item.speech != Speech.NONE)) return
                if (item != null) {
                    local(buildJsonObject { put("type", "speech"); put("id", id); put("state", Speech.SPEAKING.name) })
                }
                voicing += id
                set(view.copy(speaking = id))
                platform.speak(id, Markdown.plain(msg.str("text").orEmpty()))
            }
            "transcript" -> if (msg.bool("final") != false) msg.str("text").let { text ->
                // (w17, the Menu's Transcript) every final line, the newest [LINES_KEPT]
                set(view.copy(lastLine = text, lines = if (text == null) view.lines else (view.lines + text).takeLast(LINES_KEPT)))
            }
            // (w15) The server heard a request for no AIs, or a talk without AIs is under way: a card asks.
            "event" -> NoAIsAsk.from(msg, LocalSession.at(platform.now()))?.let(::noAIsAsked)
            // *(w17)* The programme's version, each second: the screen fetches a new one (one view change per version).
            // *(w17, the Menu)* With it the spend for Tech, and the mode for the talk key: the server's once his last
            // tap is taken (its `mode_at`), never while it waits. The view changes only when one of them does.
            "status" -> {
                if (pendingMode != null && msg.str("mode_at") == pendingMode) pendingMode = null
                val waits = pendingMode != null
                val next = view.copy(
                    schedule = msg.str("schedule"),
                    spend = msg.double("spend_usd") ?: view.spend,
                    mode = if (waits) view.mode else msg.str("mode") ?: view.mode,
                    talk = if (waits || "talk" !in msg) view.talk else msg.str("talk"),
                )
                if (next != view) set(next)
            }
            // *(w17, the Menu's Tech)* each finished listener request, newest first: outcome, latency, cost
            "listener" -> if (msg.str("state") == "done") {
                set(view.copy(requests = (listOf(Tech.request(msg)) + view.requests).take(REQUESTS_KEPT)))
            }
            "error", "problem" -> {
                if (msg.str("ref") != null) return   // a refused line, rating or answer: its card says why
                set(view.copy(problem = msg.str("message") ?: msg.str("code") ?: "error"))
            }
        }
    }

    private fun report() {
        val running = live ?: return
        if (!visible || feedDir != running.dir) return
        for (id in onScreen) {
            val item = feed.items.firstOrNull { it.id == id } ?: continue
            // His own lines and *(w15)* the phone's own ask cards are never the server's: never reported.
            if (item.isMine || item.ask != null || !rendered.add(id)) continue
            running.engine.rendered(id)
        }
    }

    private fun commit(running: Running, id: String, verdict: String) {
        choosing.remove(id)
        val ref = newRef("r")
        local(buildJsonObject { put("type", "rated"); put("id", id); put("verdict", verdict); put("ref", ref) })
        running.engine.sendKept(ref, buildJsonObject {
            put("type", "react"); put("id", id); put("verdict", verdict); put("via", "phone"); put("ref", ref)
        })
    }

    private fun commitAll(running: Running) {
        for ((id, choice) in choosing.toMap()) commit(running, id, choice.verdict)
    }

    // the feed --------------------------------------------------------------------------------------------------------

    /** A message of the phone's own for the feed: applied, kept in the session's feed file, shown. */
    private fun local(msg: JsonObject) {
        if (feed.apply(msg)) {
            keep(msg)
            set(view.copy(feed = feed.items))
        }
    }

    private fun keep(msg: JsonObject) {
        val dir = feedDir ?: return
        runCatching { File(dir, Feed.FILE).appendText(msg.toString() + "\n") }
    }

    private fun showFeed(dir: File) {
        if (feedDir == dir) return
        val loaded = Feed()
        runCatching {
            File(dir, Feed.FILE).takeIf { it.isFile }?.forEachLine { line ->
                runCatching { Json.parseToJsonElement(line) as JsonObject }.getOrNull()?.let(loaded::apply)
            }
        }
        loaded.settleSpeech()
        feed = loaded
        feedDir = dir
        set(view.copy(feed = feed.items))
    }

    /** At launch: the newest session's feed, so a relaunch shows what was there. */
    private fun showNewestFeed() {
        val newest = (root.listFiles { f -> f.isDirectory && f.name.startsWith("rec-") } ?: emptyArray())
            .maxByOrNull { File(it, LocalSession.META).lastModified() } ?: return
        showFeed(newest)
    }

    private fun set(next: View = view) {
        val open = leftOpen
        val full = next.copy(
            phase = when {
                live != null -> Phase.RECORDING
                open != null -> Phase.LEFT_OPEN
                else -> Phase.IDLE
            },
            leftOpen = open?.let {
                LeftOpen(it.meta.beganAt, it.samplesWritten, it.samplesWritten - minOf(it.meta.samplesAcked, it.samplesWritten))
            },
            finishing = finishing.size,
        )
        if (full == view) return
        view = full
        platform.changed(full)
    }

    /** *(w15)* No session on screen records: none of the rules' state stands. */
    private fun View.noRules(): View =
        copy(noAIs = null, askingBack = false, badgeGate = false, notifyGate = false, surface = null)

    companion object {
        const val LIKE = "like"
        const val DISLIKE = "dislike"
        /** A side alone waits this long for its reason, then goes (PROTOCOL.md, the iPhone app, w7). */
        const val SIDE_WAIT_MS = 6_000L
        /** *(w17, the talk key)* The session's two modes (`mode`). */
        const val TALK = "talk"
        const val CASUAL = "casual"
        /** *(w17, the Menu)* The Transcript's lines and Tech's requests kept for the screen. */
        const val LINES_KEPT = 2_000
        const val REQUESTS_KEPT = 50

        private fun newRef(prefix: String) = prefix + UUID.randomUUID().toString().replace("-", "")
    }
}
