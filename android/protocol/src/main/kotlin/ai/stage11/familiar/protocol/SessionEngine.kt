package ai.stage11.familiar.protocol

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import java.util.UUID
import java.util.concurrent.Callable
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit

enum class LinkState { OFFLINE, CONNECTING, LIVE }

/** What the engine tells the app, always on the engine's thread. */
interface EngineListener {
    /** A server message for the screen (`transcript`, `card`, `proposal`, `speak`, `status`, `listener`, ...). */
    fun message(type: String, msg: JsonObject) {}
    fun link(state: LinkState, why: String?) {}
    fun named(sessionId: String) {}
    /** End is kept: the input must close now. */
    fun ending(byServer: Boolean) {}
    /** The server has the whole session and stopped it. */
    fun finished() {}
    /** Off the record (`true`) or on: his tap, or a change another client made that the phone follows. */
    fun gate(offRecord: Boolean) {}
    /**
     * *(w17)* The server refused this phone's `start` because another phone records (`phone_busy`): the other phone
     * holds the room, so the second or two this one took is deleted and never uploaded; [finished] follows.
     */
    fun refused(code: String, message: String) {}
    /** *(w17)* The codec this link's audio goes in (`opus` or `pcm`), once the server has answered. */
    fun codec(name: String) {}

    /**
     * *(w15)* Why the session is off the record changed, as the engine reads the server (the echo of his LEAVE, a
     * reconnect's `status` out for `no_ais`, a pause no tap of his made): `was` is what the engine had kept, so the
     * screen takes `now` only while it still shows `was` (a tap of his since then wins).
     */
    fun noAIs(was: NoAIsLeave?, now: NoAIsLeave?) {}
}

/** *(w17)* Which phone this is, sent on every `start` and `resume`: a stable id per install and a name. */
data class Phone(val id: String, val name: String)

/**
 * The phone's side of one session (PROTOCOL.md, WebSocket `/ws`; ios/Familiar/SessionEngine.swift is the model).
 *
 * Audio is appended to the local file first, then sent from it in frames. A dropped link is retried; the `resume`
 * (or, while the server has not named the session, the same `start_id` again) answers with `next_sample`, and sending
 * goes on from there. Nothing goes on a link before its first `status`. End keeps the last sample on disk, closes the
 * input, sends the rest, and sends `stop` once that sample is acked, again on every new link until `stopped`. The
 * server's `end` is taken exactly as End. Everything runs on one thread; the public calls post to it.
 *
 * *(w17)* With an [OpusEncoder], every `start` and `resume` asks for `codec` `opus`; a link the server answers `opus`
 * sends its frames as Opus (W16's format, [OpusFrame]), any other link PCM. The file stays PCM: each frame is encoded
 * from it as it goes, so `need`, `resumed` and trimming work by sample index as before. Encoding runs on a thread of
 * its own, one frame at a time, so a backlog never holds this thread: taps, server messages and the input's audio go
 * between frames, and a frame whose link, start or file changed while it was encoded is dropped and made again. A
 * frame that will not encode, or one the server cannot read (`error` with `audio`), ends Opus for this engine: the
 * link is dropped and the next one goes on in PCM. One that ran out of time is made again on the same link
 * ([MAX_STALLS] within [STALL_WINDOW_NS] end Opus), and an encoder that never answers is let go after
 * [ENCODER_LIMIT_NS], so End never waits on the platform's codec; a link whose hello asked for Opus before then and
 * that the server answers `opus` is dropped, as no frame on it may be PCM.
 */
class SessionEngine(
    private val store: LocalSession,
    private val transport: Transport,
    private val listener: EngineListener,
    private val phone: Phone? = null,
    opus: OpusEncoder? = null,
    private val clock: () -> Long = System::currentTimeMillis,
    private val nanoClock: () -> Long = System::nanoTime,
    private val executor: ScheduledExecutorService = Executors.newSingleThreadScheduledExecutor { r ->
        Thread(r, "familiar-session").apply { isDaemon = true }
    },
    /** *(w17)* Lines for diagnosis (`adb logcat -s Familiar`): what left the recording, and why. */
    private val log: (String) -> Unit = {},
) {
    private class Outgoing(val text: String, val barrier: Long, val key: String? = null)

    /**
     * *(w17)* A frame given to the encoder thread: its link, the file's cut count, its first sample, its samples, and
     * when it was given ([nanoClock]).
     */
    private class Encoding(val gen: Int, val cuts: Int, val first: Long, val samples: Int, val began: Long)

    private val outbox = ArrayDeque<Outgoing>()
    private var opus: OpusEncoder? = opus
    private var linkOpus = false
    /** *(w17)* Where Opus frames are encoded, off this thread (PO1); [opus] is used and closed there alone. */
    private val coder: ExecutorService? = opus?.let {
        Executors.newSingleThreadExecutor { r -> Thread(r, "familiar-opus").apply { isDaemon = true } }
    }
    /** The frame being encoded now: at most one, so frames go in sample order. Only this thread sets it. */
    private var encoding: Encoding? = null
    /** Times the file was cut under the send cursor: a frame read before a cut may hold audio that is gone. */
    private var cuts = 0
    /** When recent Opus frames ran out of time ([nanoClock]), within [STALL_WINDOW_NS]. */
    private val stalls = ArrayDeque<Long>()
    private val kept = Kept(File(store.dir, Kept.FILE))
    private var link: Link? = null
    private var generation = 0
    private var live = false
    private var statusSeen = false
    /** *(w17, the Pixel's Menu)* His NEW CARDS settings as `prefs` (`cards`, `deep`), sent first on every link. */
    private var prefs: JsonObject? = null
    private var helloAt = 0L
    private var nextToSend = 0L
    private var stopSentOn = -1
    private var retries = 0
    /** Links this engine has opened. */
    private var links = 0
    /**
     * A Start's own recording, nothing in it yet as this engine began (not one RESUMEd or uploaded). *(w17, Astra on
     * f6fc0bb8, 4)* Its engine is the first ([LocalSession.Meta.begun]): an empty recording a killed process left, RESUMEd,
     * is not one.
     */
    private val freshStart = store.pending && !store.ending && store.samplesWritten == 0L && !store.meta.begun

    init {
        runCatching { store.markBegun() }   // before the engine's thread first runs, as [onSince] is set
    }
    private var finished = false
    private var closed = false
    /**
     * Audio heard before this ([nanoClock]) is never taken: first the moment this engine was made (his Start or RESUME,
     * so no recording takes what was heard before it began), then each time the gate goes back on (said off the record).
     * Read only on the engine's thread; set here, before the engine's thread first runs.
     */
    private var onSince = nanoClock()
    /** *(w17)* Ticks until a removal still pending ([LocalSession.pendingRemovalFrom]) is tried again, and the tries. */
    private var removalWait = 0
    private var removalTries = 0
    /**
     * *(w17)* The server's clock less this phone's (ms), as this link bounds it: at least every event's `at` less when
     * it came, at most the `started` or `reconnect` event's `at` less when the hello went. Null: not bounded yet. The
     * Pixel's clock may run seconds off the server's (Android sets it only when off by more than about 2 s; one Pixel
     * 9 Pro measured 0.67 s ahead, Dec 3), so pauses in the server's time are moved onto the phone's by it.
     */
    private var offsetLo: Long? = null
    private var offsetHi: Long? = null
    /** *(w17)* This link's `paused_spans` (the server's time), cut at its first `status`, before any audio goes. */
    private var missed: List<LocalSession.WallSpan>? = null
    private var missedHeld = 0L
    /** MORE asked and not answered yet: card id, and when it was first asked ([clock]). */
    private val asks = LinkedHashMap<String, Long>()
    /** Cards and proposals reported `rendered`: the link generation the report went out on (0 while it waits). */
    private val renders = HashMap<String, Int>()

    /** Opens the link and starts the tick. */
    fun begin() = post {
        // (w17) Barriers catch up with a removal finished where they could not move (an open, a kill between files),
        // and one still pending is tried now, here on the engine's thread.
        // Neither may keep the link from opening: a write that fails here is tried again (the tick, the next launch).
        runCatching { kept.follow(store.meta.removals, store.meta.lastRemoval?.let { it::moved }, store.samplesWritten) }
        runCatching { if (store.pendingRemovalFrom != null) removed(store.retryRemoval()) }
        executor.scheduleWithFixedDelay({ guard { tick() } }, TICK_MS, TICK_MS, TimeUnit.MILLISECONDS)
        if (store.stopped) finish() else connect()
    }

    /**
     * PCM s16le mono 16 kHz from the input, its first sample heard no earlier than `capturedAt` ([nanoClock]'s time;
     * [CaptureClock] gives it, never later than the truth). Dropped once End is kept, and while off the record (never
     * taken). The input hands over 0.2 s at a time, so a buffer that began before Back On (or before this recording
     * began) keeps only what was heard after it: the rest was said off the record, or belongs to no recording here.
     *
     * *(w17)* Each chunk's wall time is kept with it ([LocalSession.append]), for the pauses this phone may learn of only
     * later (`paused_spans`). It is the wall clock when the input hands the chunk over, less the chunk's length: never
     * early, and late by the read's latency (tens of ms; as long as the input's thread is held, when it is, a chunk at
     * a time: each later one is dated afresh, as runs split at 0.1 s off pace). `capturedAt` is
     * not used for it: it is a bound that errs early on purpose, by up to its drift allowance (a millisecond for every
     * second the input has been open), which over an hour would date a pause's first seconds outside it. *(Astra on
     * f6fc0bb8, 1)* It is kept beside it as the chunk's earliest ([LocalSession.ClockRun.early]): a chunk handed over late
     * (a held thread) is dated late, and a pause's end reaches back to it by that bound, never letting a sample said
     * inside the pause out. Every error removes too much, never too little. *(w17, the verifier's item 47)* No default
     * for `earliest`: the compiler guards that the live path hands it over (tests that need none use the extension in
     * `TestAudio.kt`).
     */
    fun audio(pcm: ByteArray, capturedAt: Long, earliest: Long) {
        val handed = clock()   // on the input's thread: a busy engine thread never makes it late
        val handedNanos = nanoClock()
        post {
            if (finished || store.ending || store.meta.offRecord) return@post
            var skip = 0
            if (capturedAt < onSince) {
                val samples = (pcm.size / Frame.BYTES_PER_SAMPLE).toLong()
                val early = onSince - capturedAt   // negative only when the subtraction overflowed: ages before
                if (early < 0 || early >= samples * CaptureClock.NANOS_PER_SAMPLE) return@post
                skip = (((early + CaptureClock.NANOS_PER_SAMPLE - 1) / CaptureClock.NANOS_PER_SAMPLE) *
                    Frame.BYTES_PER_SAMPLE).toInt()
            }
            if (skip >= pcm.size) return@post
            val kept = ((pcm.size - skip) / Frame.BYTES_PER_SAMPLE).toLong()
            // The kept part's first sample at its earliest (never late; with no drift by a checked timestamp, the
            // verifier's item 37), onto the wall clock, rounded early.
            val heard = earliest + skip / Frame.BYTES_PER_SAMPLE * CaptureClock.NANOS_PER_SAMPLE
            val wallEarliest = handed - Math.floorDiv(handedNanos - heard + 999_999, 1_000_000)
            store.append(pcm, skip, pcm.size - skip, at = handed - kept * 1_000 / Frame.SAMPLE_RATE,
                earliest = wallEarliest)
            pump()
        }
    }

    /** End, as the phone's End button. */
    fun end() = post { endNow(byServer = false) }

    /** The screen has drawn message `id` (a card or a proposal): reported once, and again only if its link lost it. */
    fun rendered(id: String) = post {
        if (id in renders) return@post
        renders[id] = 0
        enqueue(renderedOf(id), 0, RENDERED + id)
    }

    /** Off the record now, as kept on the phone (read on any thread at attach). */
    val offRecordNow: Boolean get() = store.meta.offRecord

    /**
     * Off the record (`ai_out`) or back on (`ai_in`): audio stops being taken at once, and the tap goes after the audio
     * recorded before it, kept and sent again on every link until the server's gate agrees. *(w15)* `leave`: his LEAVE
     * on a no-AIs card, whose `ai_out` carries `reason` `no_ais`, `by`, `heard` and `at`, kept with the session.
     */
    fun offRecord(out: Boolean, leave: NoAIsLeave? = null) = post {
        if (finished || store.meta.offRecord == out) return@post
        store.setOffRecord(out, if (out) leave else null)
        if (!out) onSince = nanoClock()
        listener.gate(out)
        val entry = kept.addGate(store.samplesWritten, gate(out, leave), at = clock())
        enqueue(entry.message, entry.barrier, entry.key)
    }

    /**
     * *(w15)* The day's first Start: the agents' badges are showing (`shown`), or none is needed where he is. Kept and
     * sent again on every link until the server's `badge` event; it waits for no audio.
     */
    fun sendBadge(shown: Boolean) = post {
        if (finished) return@post
        val entry = kept.add(BADGE, 0, RulesText.badge(shown))
        enqueue(entry.message, entry.barrier, entry.key)
    }

    /**
     * *(w15)* STAY on a no-AIs card: `no_ais_stay` with the ask's `by`, `heard` and `at`, and `samples`, what the phone
     * had recorded at his tap. It goes at once, ahead of any audio not yet sent, so the server never asks that
     * backlog's own reading of the request again; kept until the server's `no_ais_stay` event, so a relaunch sends it
     * again, and a cut of the recording before it lowers its `samples` (kept as its barrier).
     */
    fun sendStay(fields: JsonObject) = post {
        if (finished) return@post
        val entry = kept.add(STAY + UUID.randomUUID().toString().replace("-", ""), store.samplesWritten,
            buildJsonObject { put("type", STAY_TYPE); fields.forEach { (k, v) -> put(k, v) } })
        val out = outgoing(entry)
        outbox.removeAll { it.key == entry.key }
        // Ahead of the audio not yet sent, but never ahead of a tap of his still queued (an `ai_in` behind a backlog):
        // his taps reach the server in the order he made them.
        val ahead = outbox.indexOfFirst { it.barrier > 0 }
        val afterTaps = outbox.indexOfLast { it.key?.startsWith(Kept.GATE) == true } + 1
        val at = if (ahead < 0) outbox.size else maxOf(ahead, afterTaps)
        outbox.add(at, out)
        pump()
    }

    /** Any other client message (`rendered`, `spoken`, ...), after the audio recorded before it; sent once. */
    fun send(message: JsonObject) = post { enqueue(message, store.samplesWritten) }

    /**
     * A message with a `ref` (`say`, `react`, `energy_feedback`): kept on disk and sent again on every new link until
     * the server settles that ref (its `react` event, a card or proposal carrying it, or an `error` naming it).
     */
    fun sendKept(ref: String, message: JsonObject) = post {
        if (finished) return@post
        val entry = kept.add(ref, store.samplesWritten, message)
        enqueue(entry.message, entry.barrier, entry.key)
    }

    /**
     * *(w17, the Pixel's Menu; PROTOCOL.md `prefs`)* His NEW CARDS settings (`{"type":"prefs","cards":...,"deep":...}`):
     * the first of what this link sends once its first `status` has come, on every link, and at once when he changes
     * them (the same pair again sends nothing). Never on a session already ending.
     */
    fun setPrefs(message: JsonObject) = post {
        if (message == prefs) return@post
        prefs = message
        queuePrefs()
        pump()
    }

    /**
     * *(w17, the Pixel's talk key; PROTOCOL.md `mode`)* His `mode` tap, with its `at`: kept on disk and sent again on
     * every new link until a `status` names its time as `mode_at` (that tap and the ones kept before it), as the iPhone
     * keeps its mode taps.
     */
    fun sendMode(message: JsonObject) = post {
        if (finished || store.ending) return@post
        val entry = kept.add(MODE + message.str("at"), store.samplesWritten, message)
        enqueue(entry.message, entry.barrier, entry.key)
    }

    /** The screen gives up on a ref: never sent again, nor a copy already queued on this link. */
    fun forget(ref: String) = post { confirmed(listOf(ref)) }

    /**
     * MORE on a card, asked at `askedAt` ([clock]). The server answers only the link that asked, so it is asked again on
     * each new link until its `more` comes back, [MORE_WAIT_MS] pass, or End (PROTOCOL.md, the iPhone app, w13).
     */
    fun askMore(id: String, askedAt: Long = clock()) = post {
        if (finished || store.ending) return@post
        asks[id] = askedAt
        enqueue(moreOf(id), 0, MORE + id)
    }

    /** The app is going away: the link closes, the recording stays on disk and is resumed later. */
    fun close() = post {
        closed = true
        endEncoder()
        coder?.shutdown()
        drop("closed by the app")
        store.close()
        executor.shutdown()
    }

    /** Waits for everything posted so far, and for every Opus frame it led to (tests). */
    fun sync() {
        try {
            while (!executor.isShutdown) {
                val busy = executor.submit(Callable { encoding != null }).get(5, TimeUnit.SECONDS)
                if (!busy) return
                // The frame lands on this engine's thread once encoded: posted before the next check.
                val coder = coder ?: return
                coder.submit {}.get(5, TimeUnit.SECONDS)
            }
        } catch (_: RejectedExecutionException) {
            // Closed meanwhile.
        }
    }

    val sessionId: String? get() = store.meta.sessionId

    /** Closed: its thread has stopped. */
    val isClosed: Boolean get() = executor.isShutdown

    // the link ------------------------------------------------------------------------------------------------------

    private fun connect() {
        if (finished || closed) return
        generation += 1
        links += 1
        val gen = generation
        live = false
        statusSeen = false
        linkOpus = false
        offsetLo = null
        offsetHi = null
        missed = null
        helloAt = clock()
        listener.link(LinkState.CONNECTING, null)
        val opened = try {
            transport.open(store.meta.server, object : LinkEvents {
                override fun text(text: String) = post { if (gen == generation) handle(text) }
                override fun closed(why: String) = post { if (gen == generation) lost(why) }
            })
        } catch (e: Exception) {
            // A server address OkHttp cannot read throws here: a lost link like any other, tried again.
            lost("could not open the link: ${e.message ?: e.javaClass.simpleName}")
            return
        }
        link = opened
        opened.send(hello().toString())
    }

    private fun hello(): JsonObject {
        val meta = store.meta
        return buildJsonObject {
            if (!store.pending) {
                put("type", "resume")
                put("session_id", meta.sessionId)
            } else {
                put("type", "start")
                put("realm", meta.params.realm)
                put("agent", meta.params.agent)
                put("canon", "private")
                put("mode", meta.params.mode)
                put("input", meta.params.input)
                put("sample_rate", Frame.SAMPLE_RATE)
                put("energy", meta.params.energy)
                put("start_id", meta.startId)
                put("began_at", meta.beganAt)
            }
            // (w17) A recording already ended on the phone is an upload, on `start` or `resume`: never refused for
            // another phone, never taking over from it.
            if (store.ending) put("ended", true)
            put("accepts_end", true)
            if (opus != null) put("codec", OpusFrame.CODEC)     // (w17) an older server ignores it: PCM
            if (phone != null) put("phone", buildJsonObject { put("id", phone.id); put("name", phone.name) })
        }
    }

    private fun drop(why: String) {
        link?.close()
        link = null
        live = false
        generation += 1
        if (!finished) listener.link(LinkState.OFFLINE, why)
    }

    private fun lost(why: String) {
        if (finished || closed) return
        drop(why)
        val delay = minOf(BASE_RETRY_MS shl minOf(retries, 6), MAX_RETRY_MS)
        retries += 1
        executor.schedule({ guard { if (link == null) connect() } }, delay, TimeUnit.MILLISECONDS)
    }

    private fun handle(text: String) {
        val msg = runCatching { Json.parseToJsonElement(text) as? JsonObject }.getOrNull() ?: return
        val type = msg.str("type") ?: return
        when (type) {
            "started" -> {
                val id = msg.str("session_id") ?: return
                if (store.pending) {
                    store.adopt(id)
                    listener.named(id)
                } else if (id != store.meta.sessionId) {
                    return
                }
                attached(msg)
            }
            "resumed" -> {
                if (msg.str("session_id")?.let { it != store.meta.sessionId } == true) return
                attached(msg)
            }
            "status" -> {
                // (w17) The link's offset is bounded by now (its `started` or `reconnect` event came first): the pauses
                // it named leave the file before anything is sent on it.
                missed?.let { spans -> missed = null; cut(spans, held = missedHeld) }
                statusSeen = true
                // (w17, the talk key) His mode taps up to the one this `status` names as taken leave `kept`.
                msg.str("mode_at")?.let { at ->
                    val taps = kept.all.filter { it.key.startsWith(MODE) }
                    val upTo = taps.indexOfFirst { it.message.str("at") == at }
                    if (upTo >= 0) confirmed(taps.take(upTo + 1).map { it.key })
                }
                msg.bool("ai_out")?.let { out ->
                    gateReported(out, null, plain = out && msg.str("ai_out_reason") != NoAIsLeave.REASON)
                    // (w15) Why it is off, as the server says, while no tap of his waits: a leave the phone missed is
                    // kept with no time made up (its own `ai_out` brings it); out with no reason is a plain pause.
                    if (kept.gates.isEmpty()) {
                        when {
                            !out -> reportNoAIs(null)
                            msg.str("ai_out_reason") == NoAIsLeave.REASON ->
                                if (store.meta.noAis == null) reportNoAIs(NoAIsLeave(by = "server"))
                            "ai_out_reason" in msg -> reportNoAIs(null)
                        }
                    }
                }
            }
            "event" -> when (msg.str("kind").also { kind -> bound(msg, kind) }) {
                "ai_out" -> {
                    // (w15) Whether it answers a tap of his, read before the gate confirms that tap.
                    val plain = msg.str("reason") != NoAIsLeave.REASON
                    val answersTap = kept.gates.firstOrNull()?.let { answers(it, true, plain) } == true
                    gateReported(true, msg.long("samples"), msg.str("at")?.let { LocalSession.millis(it) ?: Long.MIN_VALUE },
                        plain)
                    noAIsEchoed(msg, answersTap)
                }
                "ai_in" -> {
                    gateReported(false, null)
                    if (kept.gates.isEmpty()) reportNoAIs(null)
                }
                "react", "energy_feedback" -> msg.str("ref")?.let { settle(listOf(it)) }
                // (w15) The server has the day's badges, or his STAY (the oldest still kept): neither goes again.
                "badge" -> confirmed(listOf(BADGE))
                STAY_TYPE -> kept.all.firstOrNull { it.key.startsWith(STAY) }?.let { confirmed(listOf(it.key)) }
            }
            "card", "proposal" -> {
                settle(refsOf(msg))
                // The server holds a card until this phone's `rendered` reaches it: one sent again after the report
                // went out on a link that has since died did not reach it, so the report goes again.
                val id = msg.str("id")
                val on = renders[id]
                if (id != null && on != null && on != 0 && on != generation) {
                    renders[id] = 0
                    enqueue(renderedOf(id), 0, RENDERED + id)
                }
            }
            "ack" -> msg.long("samples")?.let(store::acked)
            "more" -> msg.str("id")?.let { id ->
                asks.remove(id)
                outbox.removeAll { it.key == MORE + id }
            }
            "need" -> msg.long("from_sample")?.let { nextToSend = minOf(it, store.samplesWritten) }
            "end" -> {
                // Only an `end` naming this session; it is taken exactly as End.
                if (!store.pending && msg.str("session_id") == store.meta.sessionId) endNow(byServer = true)
            }
            "stopped" -> {
                val id = msg.str("session_id")
                if (id != null && !store.pending && id != store.meta.sessionId) return
                listener.message(type, msg)
                finish(byServer = true)   // only this lets the phone forget the audio (LocalSession.forgetAcked)
                return
            }
            "error" -> {
                if (linkOpus && msg.bool("audio") == true) {
                    // (w17, PO2) The server could not read one of this link's Opus frames: the same bytes would be
                    // refused every round. PCM from here, on a new link that asks for none (the iPhone does the same).
                    endOpus("the server could not read an Opus frame (${msg.str("message") ?: "bad_message"}); PCM from the next link")
                    return
                }
                msg.str("ref")?.let { settle(listOf(it)) }
                val code = msg.str("code")
                if (code == BAD_MESSAGE && refusedRule(msg.str("message"))) {
                    pump()   // (w15) a server before W15 Rules: nothing on the screen (refusedRule)
                    return
                }
                if (code in REFUSED_PHONE && store.pending && !store.ending) {
                    // Another phone records and holds the room (the server's one-phone rule).
                    if (freshStart && links == 1 && store.samplesWritten <= REFUSED_DROP_SAMPLES) {
                        // (w17, the Captain, Dec 3, 4:44 PM) The answer to a Start's first link, a second or two
                        // after his tap: what it took is deleted here and never uploaded, so the refusal leaves no
                        // session on the server.
                        listener.refused(code!!, msg.str("message") ?: "Another phone is recording.")
                        store.truncate(0)   // never below what the server acked: nothing, as it refused the start
                        cuts += 1           // an Opus frame being encoded is dropped as it lands
                        finish()
                        return
                    }
                    // (the Merge Captain's verifier, 5:01 PM) Anything else may hold audio no phone has: a Start made
                    // offline and refused once the link came, a RESUME, a slow first answer. It is never thrown away:
                    // it ends where it stands, the input closes, and it goes up as an ended upload, never refused.
                    endNow(byServer = true)
                    listener.refused(code!!, msg.str("message") ?: "Another phone is recording.")
                    lost("refused: $code")
                    return
                }
                if (code == "unknown_session" || (store.ending && store.pending && code in REFUSED_FOR_GOOD)) {
                    listener.message(type, msg)
                    finish()
                    return
                }
            }
        }
        if (type in FOR_SCREEN) listener.message(type, msg)
        pump()
    }

    private fun attached(msg: JsonObject) {
        val next = msg.long("next_sample") ?: 0
        store.acked(next)
        // (w17, Astra's items 2 and 3 on 45f6017a; the iPhone's missedPauses) The pauses other clients made while this
        // phone could not hear of them, ended or still open: each leaves the file by the phone's own clock, from its own
        // start (never from `next`, which says only what the server received), never a sample the server holds. One
        // still open, with no tap of his waiting, is followed: nothing more is recorded into it.
        val spans = (msg["paused_spans"] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        val open = spans.any { it["to"].isNullOrJsonNull() }
        if (open && kept.gates.isEmpty() && !store.meta.offRecord) {
            store.setOffRecord(true)
            listener.gate(true)
        }
        if (spans.isNotEmpty()) {
            missed = spans.map(::wallSpan)
            missedHeld = next
        }
        if (opus == null && msg.str("codec") == OpusFrame.CODEC) {
            // (w17, the Merge Captain's V4) This link's hello asked for Opus, and the encoder was let go since (it hung
            // past [ENCODER_LIMIT_NS] while the answer was on its way). The server reads every frame here as Opus: PCM
            // would be refused, round after round, and End could not finish on it. A new link asks for none.
            lost("the server took Opus after its encoder was let go; PCM from the next link")
            return
        }
        nextToSend = minOf(next, store.samplesWritten)
        linkOpus = opus != null && msg.str("codec") == OpusFrame.CODEC
        listener.codec(if (linkOpus) OpusFrame.CODEC else PCM)
        // A tap whose barrier the server's audio has passed was taken: audio after a tap went only after it.
        kept.remove(kept.gates.filter { it.barrier < next }.map { it.key })
        resendKept()
        live = true
        retries = 0
        listener.link(LinkState.LIVE, null)
    }

    /** Every kept message, and every MORE still within its wait, goes again on this link, in barrier order. */
    private fun resendKept() {
        val waiting = outbox.filter { it.key == null }
        val now = clock()
        asks.entries.removeAll { now - it.value >= MORE_WAIT_MS }
        // (w15) A STAY sorts after the taps kept before it (its own barrier stays 0: it waits for no audio of its own).
        var tapsBefore = 0L
        val keptOut = kept.all.map { entry ->
            if (entry.isGate) tapsBefore = maxOf(tapsBefore, entry.barrier)
            outgoing(entry) to if (entry.key.startsWith(STAY)) tapsBefore else entry.barrier
        }
        val again = keptOut +
            asks.keys.map { Outgoing(moreOf(it).toString(), 0, MORE + it) }.map { it to it.barrier } +
            renders.filterValues { it == 0 }.keys.map { Outgoing(renderedOf(it).toString(), 0, RENDERED + it) }
                .map { it to it.barrier }
        outbox.clear()
        outbox.addAll((again + waiting.map { it to it.barrier }).sortedBy { it.second }.map { it.first })
        queuePrefs()
    }

    /** His `prefs` at the head of what this link sends (it goes once the link's first `status` has come). */
    private fun queuePrefs() {
        val message = prefs ?: return
        if (finished || store.ending) return
        outbox.removeAll { it.key == PREFS }
        outbox.addFirst(Outgoing(message.toString(), 0, PREFS))
    }

    private fun settle(refs: List<String>) {
        if (refs.isNotEmpty()) confirmed(refs.filter { !it.startsWith(Kept.GATE) })
    }

    /**
     * *(w17, the Merge Captain's T1)* What the server has confirmed leaves `kept` and any copy of it a resume queued on
     * this link: a tap whose echo died with the old link, confirmed by the new link's `status`, never goes twice.
     */
    private fun confirmed(keys: List<String>) {
        if (keys.isEmpty()) return
        kept.remove(keys)
        outbox.removeAll { it.key in keys }
    }

    private fun refsOf(msg: JsonObject): List<String> {
        val refs = (msg["refs"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content }
        return (refs.orEmpty() + listOfNotNull(msg.str("ref"))).distinct()
    }

    /**
     * The server's off-the-record gate (a `status`, or an `ai_out`/`ai_in` event). It confirms his oldest waiting tap
     * when it matches; while a tap of his waits, nothing else follows from it. Otherwise a change the phone did not
     * ask for is another client's: followed, and a viewer's `ai_out` cuts what was recorded after the server's
     * `samples` (the server discarded it; sent after an `ai_in` it would be stored). *(w17)* With its time `at` (every
     * event since w2 has one), what leaves is what the phone recorded from that time on, by its own clock, never below
     * `samples`: a backlog still going up when the pause came was said before it, and stays.
     */
    private fun gateReported(out: Boolean, samples: Long?, at: Long? = null, plain: Boolean = false) {
        val oldest = kept.gates.firstOrNull()
        val answered = oldest?.takeIf { answers(it, out, plain) }
        if (answered != null) confirmed(listOf(answered.key))
        if (kept.gates.isNotEmpty()) return
        val follows = out != store.meta.offRecord
        if (follows) {
            store.setOffRecord(out)
            if (!out) onSince = nanoClock()
            listener.gate(out)
        }
        if (!out) return
        // (w17, review of 5f0f7bf4, 2) Cut whether or not the phone was already off: a `status` that said so first, or
        // his own later Off that this pause seemed to answer, leaves the audio from the pause to his Off on the phone,
        // to go up after a return. For a true echo of his own Off the server's `samples` is at his tap: nothing leaves.
        // (review of a8839afe, 8) The echo of his own Off, a pause that cannot have begun before his tap: nothing he
        // recorded before the tap leaves, even when the server holds less (a `need` still open).
        val earliest = at?.let { it - (offsetHi ?: UNKNOWN_OFFSET_MS) }
        val his = answered?.at?.takeIf { tapped -> earliest != null && tapped < earliest }?.let { answered.barrier } ?: 0
        if (at != null) cut(listOf(LocalSession.WallSpan(at, null)), held = maxOf(samples ?: 0, his), arrived = clock())
        else if (follows && samples != null) truncateTo(samples)
    }

    /**
     * Whether the server's gate (`out`; `plain`: off with no reason, a viewer's plain pause or a `status` naming none)
     * answers his kept tap `tap`. *(w17, the iPhone's rule: SessionEngine.swift serverGate, the Merge Captain's
     * verification of 09eea77a, item 3)* A plain report never answers his LEAVE (an `ai_out` with reason no_ais): only an
     * `ai_out` with that reason does, the server's own when his LEAVE lands during a plain pause (`leave_while_out`,
     * main b3d09204). So a viewer's plain pause crossing his LEAVE neither clears it nor lets a viewer's `ai_in` bring him
     * back on: his LEAVE still goes, and the server keeps its reason.
     */
    private fun answers(tap: Kept.Entry, out: Boolean, plain: Boolean): Boolean =
        (tap.type == "ai_out") == out && !(plain && tap.message.str("reason") == NoAIsLeave.REASON)

    /**
     * *(w17)* Bounds the server's clock less the phone's by an event: it was stamped `at` no later than it came here,
     * and a `started` or `reconnect` event no earlier than this link's hello went.
     */
    private fun bound(msg: JsonObject, kind: String?) {
        val at = LocalSession.millis(msg.str("at")) ?: return
        val now = clock()
        offsetLo = maxOf(offsetLo ?: Long.MIN_VALUE, at - now)
        if (kind == "started" || kind == "reconnect") offsetHi = minOf(offsetHi ?: Long.MAX_VALUE, at - helloAt)
        val lo = offsetLo
        val hi = offsetHi
        if (lo != null && hi != null && lo > hi) offsetHi = lo   // a clock stepped under the link: the newest holds
        if (kind == "started" || kind == "reconnect") log("clock: the server's less the phone's is $lo to $offsetHi ms")
    }

    /** *(w17)* A `paused_spans` item: `from` unreadable reaches back to the first sample, `to` unreadable stays open. */
    private fun wallSpan(item: JsonObject): LocalSession.WallSpan = LocalSession.WallSpan(
        LocalSession.millis(item.str("from")) ?: Long.MIN_VALUE,
        if (item["to"].isNullOrJsonNull()) null else LocalSession.millis(item.str("to")),
    )

    /**
     * *(w17)* Removes the samples recorded inside `spans` (wall time, widened 0.25 s at each end) from the file, none of
     * the first `held` (the server says it holds them) nor any it acked. *(the iPhone's samples(during:held:))* Never
     * what his own Back On put back on the record: tapped after a pause began and not yet confirmed, it goes to the
     * server after that pause, in order, and the audio from it to his next Off is his.
     */
    private fun cut(spans: List<LocalSession.WallSpan>, held: Long, arrived: Long? = null) {
        val floor = maxOf(store.meta.samplesAcked, held)
        val gates = kept.gates
        // (w17, review of 5f0f7bf4, 4) The server's times onto the phone's clock, by every offset the link allows: the
        // earliest the pause can have begun here, the latest it can have ended. Not bounded yet: by Android's own
        // allowance, either way. A pause began no later (here) than the event that tells of it came.
        val hi = offsetHi ?: UNKNOWN_OFFSET_MS
        val lo = offsetLo ?: -UNKNOWN_OFFSET_MS
        val found = spans.flatMap { server ->
            val began = if (server.from == Long.MIN_VALUE) server.from else server.from - hi
            val span = LocalSession.WallSpan(arrived?.let { minOf(began, it) } ?: began, server.to?.let { it - lo })
            // His Back On counts as after the pause only when it surely was: after the latest it can have begun here.
            val surelyAfter = if (server.from == Long.MIN_VALUE) Long.MIN_VALUE else server.from - lo
            var inside = store.samples(during = span)
            gates.forEachIndexed { i, tap ->
                val tapped = tap.at ?: return@forEachIndexed
                if (tap.type != "ai_in" || tapped < surelyAfter) return@forEachIndexed
                val until = gates.drop(i + 1).firstOrNull { it.type == "ai_out" }?.barrier ?: Long.MAX_VALUE
                inside = inside.flatMap { part -> without(part, tap.barrier, until) }
            }
            inside
        }.mapNotNull { if (it.to > floor) LocalSession.Span(maxOf(it.from, floor), it.to) else null }
        if (found.isEmpty()) return
        if (store.unclocked > 0 && found.any { it.from < store.unclocked }) {
            log("paused_spans: ${store.unclocked} samples kept with no clock (an older app's): mapped by bounds, " +
                "every one that could fall in a pause removed")
        }
        cuts += 1   // an Opus frame being encoded may hold audio that is leaving: dropped as it lands
        removed(store.remove(found))
    }

    private fun without(part: LocalSession.Span, from: Long, until: Long): List<LocalSession.Span> = listOfNotNull(
        if (part.from < from) LocalSession.Span(part.from, minOf(part.to, from)) else null,
        if (part.to > until) LocalSession.Span(maxOf(part.from, until), part.to) else null,
    )

    /**
     * *(w17)* A removal's outcome: the send cursor, every barrier and the Opus frame in flight move with the file. One
     * still pending is tried again on the tick; nothing at or past it goes out meanwhile ([pump]).
     */
    private fun removed(outcome: LocalSession.Outcome) {
        when (outcome) {
            is LocalSession.Outcome.Removed -> {
                removalTries = 0
                cuts += 1   // a pending one finished on the tick: a frame read before it is made again
                val removal = outcome.removal
                log("paused_spans: removed ${removal.spans.joinToString { "${it.from} to ${it.to}" }}; " +
                    "${store.samplesWritten} samples kept, ${store.meta.samplesAcked} acked")
                nextToSend = minOf(removal.moved(nextToSend), store.samplesWritten)
                kept.follow(store.meta.removals, removal::moved, store.samplesWritten)
                moveOutbox(removal::moved)
                pump()
            }
            LocalSession.Outcome.Pending -> {
                removalWait = minOf(2 shl minOf(removalTries, 5), 50)   // ticks: 0.2 s, doubling to 5 s
                removalTries += 1
                log("paused_spans: a removal could not be written (try $removalTries); the old file stays whole")
                listener.message("problem", buildJsonObject {
                    put("message", "could not remove an off-the-record span from the recording; trying again")
                })
            }
            LocalSession.Outcome.None -> {}
        }
    }

    /** A server whose `ai_out` names no time: what the phone recorded after its `samples` leaves the file. */
    private fun truncateTo(samples: Long) {
        val keep = store.truncate(samples)
        cuts += 1   // an Opus frame being encoded may hold audio that is gone now: dropped as it lands
        nextToSend = minOf(nextToSend, keep)
        kept.clamp(keep)
        moveOutbox { minOf(it, keep) }
    }

    /** Barriers of what waits to go move with the file; *(w15)* a STAY still waiting says where his tap is now. */
    private fun moveOutbox(by: (Long) -> Long) {
        val stays = kept.all.filter { it.key.startsWith(STAY) }.associateBy { it.key }
        val moved = outbox.map { item ->
            stays[item.key]?.let(::outgoing) ?: Outgoing(item.text, by(item.barrier), item.key)
        }
        outbox.clear()
        outbox.addAll(moved)
    }

    /** What a kept message sends: *(w15)* a STAY goes ahead of the audio, its `samples` its barrier. */
    private fun outgoing(entry: Kept.Entry): Outgoing {
        if (!entry.key.startsWith(STAY)) return Outgoing(entry.message.toString(), entry.barrier, entry.key)
        val message = buildJsonObject {
            entry.message.forEach { (k, v) -> put(k, v) }
            put("samples", entry.barrier)
        }
        return Outgoing(message.toString(), 0, entry.key)
    }

    /**
     * *(w15)* An `ai_out` event's reason, while off. It is kept only with the leave it echoes ([NoAIsLeave.matches]):
     * an earlier LEAVE's echo, come late after his return and his own pause, never reasons that pause. With no leave of
     * his kept, a reason is taken only for a pause no tap of his made (a viewer's); a plain `ai_out` with no tap of his
     * waiting is the session's state now: a plain pause, no reason.
     */
    private fun noAIsEchoed(msg: JsonObject, answersTap: Boolean) {
        if (!store.meta.offRecord) return
        val waiting = kept.gates.isNotEmpty()
        val plain = msg.str("reason") != NoAIsLeave.REASON
        val known = store.meta.noAis
        if (known != null) {
            if (known.matches(msg)) reportNoAIs(NoAIsLeave.from(msg, known))
            else if (plain && !waiting) reportNoAIs(null)
        } else if (!plain && !answersTap && !waiting) {
            reportNoAIs(NoAIsLeave.from(msg, null))
        }
    }

    /** *(w15)* Why the session is off, kept in the session and told to the screen as a change from what was kept. */
    private fun reportNoAIs(leave: NoAIsLeave?) {
        val was = store.meta.noAis
        if (was == leave) return
        store.setNoAis(leave)
        listener.noAIs(was, leave)
    }

    /**
     * *(w15)* A server before W15 Rules (main before 49b8af66, Dec 3) refuses `badge` and `no_ais_stay`
     * as `bad_message` "unknown message type 'badge'", with no `ref`. Such a server keeps neither, so the oldest such
     * entry is settled (never sent again) and nothing reaches the screen. True when `message` is that refusal.
     */
    private fun refusedRule(message: String?): Boolean {
        val type = when {
            message == null || !message.startsWith("unknown message type") -> return false
            message.contains("'$BADGE'") -> BADGE
            message.contains("'$STAY_TYPE'") -> STAY
            // (w17, the Pixel's NEW CARDS) A server before w18 refuses `prefs`: the phone acts on nothing in that
            // error (PROTOCOL.md `prefs`), and it is sent again on the next link as always.
            message.contains("'$PREFS'") -> return true
            else -> return false
        }
        kept.all.firstOrNull { it.key.startsWith(type) }?.let { confirmed(listOf(it.key)) }
        return true
    }

    // ending --------------------------------------------------------------------------------------------------------

    private fun endNow(byServer: Boolean) {
        if (finished || store.ending) return
        store.markEnd()
        // An ended session asks nothing more.
        asks.clear()
        outbox.removeAll { it.key?.startsWith(MORE) == true }
        listener.ending(byServer)
        pump()
    }

    /**
     * Nothing more goes on any link. `byServer`: the server's own `stopped`, saying it holds the session whole; an
     * `unknown_session` or a final refusal is not one (a server that lost the session never holds it).
     */
    private fun finish(byServer: Boolean = false) {
        if (finished) return
        finished = true
        store.markStopped(byServer)
        link?.close()
        link = null
        generation += 1
        listener.finished()
    }

    // sending -------------------------------------------------------------------------------------------------------

    private fun enqueue(message: JsonObject, barrier: Long, key: String? = null) {
        if (finished) return
        if (key != null) outbox.removeAll { it.key == key }
        outbox.addLast(Outgoing(message.toString(), barrier, key))
        pump()
    }

    /**
     * Sends what may go now, in order: audio up to the next message's barrier, then the message; once End is kept
     * and every sample before it is acked, `stop`, once per link. At most [MAX_QUEUED_BYTES] wait in the socket; the
     * tick sends the rest.
     */
    private fun pump() {
        val link = link ?: return
        if (!live || !statusSeen || finished) return
        while (link.queuedBytes < MAX_QUEUED_BYTES) {
            val written = store.samplesWritten
            val limit = outbox.firstOrNull()?.let { minOf(it.barrier, written) } ?: written
            // (w17) A removal still pending: nothing at or past its first span goes, nor anything waiting behind it.
            val upTo = minOf(limit, store.pendingRemovalFrom ?: Long.MAX_VALUE)
            if (nextToSend < upTo) {
                // (w17) An Opus frame goes to the encoder thread and is sent as it lands; what follows it waits.
                if (linkOpus) return encodeNext(upTo)
                val pcm = store.read(nextToSend, minOf(Frame.SAMPLES_PER_FRAME.toLong(), upTo - nextToSend).toInt())
                if (pcm.isEmpty()) return
                if (!link.send(Frame.encode(nextToSend, pcm))) return
                nextToSend += pcm.size / Frame.BYTES_PER_SAMPLE
                continue
            }
            if (nextToSend < limit) return
            val head = outbox.firstOrNull()
            if (head != null) {
                if (!link.send(head.text)) return
                outbox.removeFirst()
                head.key?.takeIf { it.startsWith(RENDERED) }?.let { renders[it.removePrefix(RENDERED)] = generation }
                continue
            }
            val end = store.meta.endSample
            if (end != null && store.meta.samplesAcked >= end && stopSentOn != generation && encoding == null) {
                if (link.send(STOP)) stopSentOn = generation
            }
            return
        }
    }

    /**
     * *(w17, PO1)* Gives the next Opus frame (up to 1 s, up to [limit]) to the encoder thread, unless one is there
     * already. This thread goes on meanwhile: messages whose barrier the sent audio has passed still go.
     */
    private fun encodeNext(limit: Long) {
        if (encoding != null) return
        val encoder = opus ?: return
        val coder = coder ?: return
        val pcm = store.read(nextToSend, minOf(OpusFrame.FRAME_SAMPLES.toLong(), limit - nextToSend).toInt())
        if (pcm.isEmpty()) return
        val job = Encoding(generation, cuts, nextToSend, pcm.size / Frame.BYTES_PER_SAMPLE, nanoClock())
        encoding = job
        try {
            coder.execute {
                var frame: ByteArray? = null
                var stalled = false
                try {
                    frame = OpusFrame.encode(job.first, pcm, encoder)
                } catch (_: OpusStalled) {
                    stalled = true
                } catch (_: Throwable) {
                    // Not encoded: as a null frame.
                }
                post { landed(job, frame, stalled) }
            }
        } catch (_: RejectedExecutionException) {
            encoding = null   // closed meanwhile
        }
    }

    /**
     * An Opus frame back from the encoder thread. Sent only if nothing moved under it while it was encoded: the same
     * link, the send cursor still at its first sample (no `need`, `resumed` or cut moved it), the file not cut since
     * it was read. Otherwise dropped, and the frame at the cursor made again. Audio after it, and messages whose
     * barrier is past its first sample, waited for it, so the order is the order of the file.
     */
    private fun landed(job: Encoding, frame: ByteArray?, stalled: Boolean) {
        if (encoding !== job) return
        encoding = null
        if (finished || closed) return
        val link = link
        if (link == null || !live || !linkOpus || job.gen != generation || job.cuts != cuts || job.first != nextToSend) {
            pump()
            return
        }
        when {
            frame != null -> {
                if (!link.send(frame)) return
                nextToSend = job.first + job.samples
                pump()
            }
            stalled -> {
                // (PO3) A busy phone, not a broken encoder: nothing went, so the same frame is made again on this link
                // (the encoder makes a fresh codec). Only stalls that keep coming end Opus.
                val now = nanoClock()
                stalls.addLast(now)
                while (now - stalls.first() > STALL_WINDOW_NS) stalls.removeFirst()
                if (stalls.size >= MAX_STALLS) {
                    endOpus("$MAX_STALLS Opus frames ran out of time within ${STALL_WINDOW_NS / NANOS} s; PCM from the next link")
                } else {
                    pump()
                }
            }
            else -> endOpus("a frame did not encode as Opus; PCM from the next link")
        }
    }

    /** Ends Opus for this engine (PCM from the next link, which asks for none) and drops this link. */
    private fun endOpus(why: String) {
        endEncoder()
        lost(why)
    }

    /** The encoder goes: closed on its own thread, after the frame it may be encoding. */
    private fun endEncoder() {
        val encoder = opus ?: return
        opus = null
        try {
            coder?.execute { runCatching { encoder.close() } }
        } catch (_: RejectedExecutionException) {
            // Its thread has stopped: nothing runs on it any more.
        }
    }

    private fun tick() {
        if (finished) return
        store.saveIfDirty()
        if (store.pendingRemovalFrom != null && --removalWait <= 0) removed(store.retryRemoval())
        val job = encoding
        if (job != null && nanoClock() - job.began > ENCODER_LIMIT_NS) {
            // (w17) The platform's codec hangs past its own deadline: it is let go (its late frame is ignored), so
            // audio, End and stop never wait on it. PCM from the next link.
            encoding = null
            endEncoder()
            if (link != null && linkOpus) lost("the Opus encoder stopped answering; PCM from the next link")
        }
        if (link != null && !live && clock() - helloAt > HELLO_WAIT_MS) {
            lost("no answer to the hello")
            return
        }
        pump()
    }

    private fun moreOf(id: String) = buildJsonObject { put("type", "more"); put("id", id) }
    private fun renderedOf(id: String) = buildJsonObject { put("type", "rendered"); put("id", id) }

    // threading -----------------------------------------------------------------------------------------------------

    private fun post(body: () -> Unit) {
        if (executor.isShutdown) return
        runCatching { executor.execute { guard(body) } }
    }

    private fun guard(body: () -> Unit) {
        try {
            body()
        } catch (t: Throwable) {
            listener.message("problem", buildJsonObject { put("message", t.toString()) })
        }
    }

    companion object {
        const val TICK_MS = 100L
        const val HELLO_WAIT_MS = 15_000L
        const val BASE_RETRY_MS = 250L
        const val MAX_RETRY_MS = 2_000L
        const val MAX_QUEUED_BYTES = 256L * 1024
        /**
         * *(w17)* How far the phone's clock may be from the server's while no link has bounded it: Android sets its clock
         * from the network only when it is off by more than about this.
         */
        const val UNKNOWN_OFFSET_MS = 2_000L
        /** *(w17)* Opus frames that run out of time within [STALL_WINDOW_NS] before Opus ends (PCM from then on). */
        const val MAX_STALLS = 3
        const val STALL_WINDOW_NS = 60_000_000_000L
        /** *(w17)* A frame not back from the encoder in this long: the encoder is let go, PCM from the next link. */
        const val ENCODER_LIMIT_NS = 6_000_000_000L
        /** How long MORE is asked again on new links before the screen says there is no answer (PROTOCOL.md, w13). */
        const val MORE_WAIT_MS = 45_000L
        private val STOP = buildJsonObject { put("type", "stop") }.toString()
        const val PCM = "pcm"
        private const val NANOS = 1_000_000_000L
        private const val MORE = "more:"
        private const val RENDERED = "rendered:"
        /** *(w15)* Kept keys: the day's badges (one per session) and each STAY. */
        private const val BADGE = "badge"
        private const val STAY = "stay-"
        private const val PREFS = "prefs"
        private const val MODE = "mode-"
        private const val STAY_TYPE = "no_ais_stay"
        private const val BAD_MESSAGE = "bad_message"

        /** His off-the-record tap as it is kept and sent: `ai_out` (*(w15)* with a no-AIs leave's reason) or `ai_in`. */
        private fun gate(out: Boolean, leave: NoAIsLeave?): JsonObject = buildJsonObject {
            put("type", if (out) "ai_out" else "ai_in")
            if (out) leave?.fields(this)
        }

        /**
         * *(w15)* His LEAVE on a recording no engine holds: left open after the process died, its ask's notification
         * still on the lock screen. Kept in the recording's folder as [offRecord] keeps it, so RESUME comes back off
         * the record, says why, and sends the `ai_out` with its reason. No-op when already off.
         */
        fun leaveLeftOpen(store: LocalSession, leave: NoAIsLeave) {
            if (store.meta.offRecord || store.stopped || store.ending) return
            store.setOffRecord(true, leave)
            Kept(java.io.File(store.dir, Kept.FILE)).apply {
                // (w17) In the file's numbering as it is now, a removal an open finished included: moved once, not again.
                follow(store.meta.removals, store.meta.lastRemoval?.let { it::moved }, store.samplesWritten)
            }.addGate(store.samplesWritten, gate(true, leave), at = System.currentTimeMillis())
        }

        /** The server's refusals of a `start` that no retry changes (familiar/protocol.py `validate_start`). */
        /** *(w17)* A `start` refused because another phone holds the session (`phone_busy`). */
        val REFUSED_PHONE = setOf("phone_busy")

        /** *(w17)* The most a refused Start's first link may hold and still be deleted: 3 s ("a second or two"). */
        const val REFUSED_DROP_SAMPLES = 3L * Frame.SAMPLE_RATE

        val REFUSED_FOR_GOOD = setOf("realm_required", "realm_invalid", "canon_refused", "agent_invalid", "mode_invalid")

        val FOR_SCREEN = setOf(
            "started", "resumed", "transcript", "card", "proposal", "speak", "event", "status", "error", "listener",
            "more", "energy", "end",
        )
    }
}
