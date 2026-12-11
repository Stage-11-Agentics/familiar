package ai.stage11.familiar.protocol

import java.io.File
import java.nio.file.Files
import java.util.concurrent.atomic.AtomicLong
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** When a buffer was heard: counted from the input's opening, whenever it is handed over. */
class CaptureClockTest {
    private val ms = 1_000_000L

    @Test
    fun `a buffer is dated by its frames from the input's opening, never by when it is handed over`() {
        val clock = CaptureClock(openedAt = 10_000 * ms)
        val early = CaptureClock.OPEN_EARLY_NS
        // The first buffer, handed over at once or held 2.3 s: the same time.
        assertEquals(10_000 * ms - early - 200_000, clock.heardAt(0, 3_200, now = 10_200 * ms))
        assertEquals(10_000 * ms - early - 200_000, clock.heardAt(0, 3_200, now = 12_500 * ms))
        // One second in: less a thousandth of the frames counted, for drift.
        assertEquals(11_000 * ms - early - 1_200_000, clock.heardAt(16_000, 3_200, now = 11_300 * ms))
        // A time the clock has not reached (frames faster than real time) is no time: never kept.
        assertEquals(Long.MIN_VALUE, clock.heardAt(32_000, 3_200, now = 11_000 * ms))
        // Android's timestamp: saying later than the count (first frame 40 ms after the ask, as the Pixel's), the count
        // holds; saying earlier (300 ms the hardware held from before), it holds, less its own lag and the drift
        // allowance over the distance and the buffer.
        assertEquals(10_000 * ms - early - 200_000,
                     clock.heardAt(0, 3_200, now = 10_200 * ms, stamp = InputStamp(3_200, 10_240 * ms)))
        assertEquals(9_700 * ms - 500_000 - 50 * ms,   // 50 ms: CaptureClock.STAMP_LATE_NS
                     clock.heardAt(0, 3_200, now = 10_200 * ms, stamp = InputStamp(4_800, 10_000 * ms)))
    }

    /** Runs [Capture] on [input] until [buffers] buffers went to [sink]. */
    private fun capture(
        clock: AtomicLong, input: AudioInput, buffers: Int, log: (String) -> Unit = {},
        report: (Hearing, String?) -> Unit = { _, _ -> }, sink: (ByteArray, Long) -> Unit,
    ) {
        var given = 0
        var running = true
        var opened = false
        Capture(
            open = { if (opened) null else input.also { opened = true } },
            sink = { pcm, at, _ -> sink(pcm, at); if (++given == buffers) running = false },
            report = report,
            running = { running },
            pause = { false },   // one input only: a loop that ends early ends the test, never hangs it
            nanoClock = clock::get,
            log = log,
        ).run()
    }

    /** An engine back on the record at 10 s after a while off it: what [capture] hands it is kept from then. */
    private fun backOnAt10(clock: AtomicLong, name: String): Pair<LocalSession, SessionEngine> {
        clock.set(1_000 * ms)
        val store = LocalSession.create(Files.createTempDirectory(name).toFile(), "ws://test/ws", StartParams())
        val engine = SessionEngine(store, FakeServer(), object : EngineListener {}, nanoClock = clock::get)
        engine.begin()
        engine.offRecord(true)
        engine.sync()
        clock.set(10_000 * ms)
        engine.offRecord(false)
        engine.sync()
        return store to engine
    }

    private fun private(store: LocalSession): Int =
        File(store.dir, LocalSession.AUDIO).readBytes().count { it == 0x55.toByte() } / 2

    /**
     * Astra's verify of 60c404d2: an input whose hardware held 300 ms from before it was asked to start, more than
     * [CaptureClock.OPEN_EARLY_NS]. Counted frames date its second buffer (heard from 9.9 s) at 9.9996 s, so a reopen at
     * Back On (10 s) kept 1,593 samples said off the record, and a Start at 20 s kept what was heard before it. Android's
     * timestamp says when they were heard: the earlier of the two dates holds.
     */
    @Test
    fun `an input that hands over audio heard before it opened is held to Android's timestamp, at Back On and at Start`() {
        val clock = AtomicLong(1_000 * ms)
        val dir = Files.createTempDirectory("familiar-history").toFile()
        val store = LocalSession.create(dir, "ws://test/ws", StartParams())
        val engine = SessionEngine(store, FakeServer(), object : EngineListener {}, nanoClock = clock::get)
        engine.begin()
        engine.offRecord(true)
        engine.sync()
        clock.set(10_000 * ms)
        engine.offRecord(false)                                        // Back On at 10 s opens the input afresh
        engine.sync()
        capture(clock, ScriptedInput(clock, 10_000 * ms, history = 300 * ms, boundary = 10_000 * ms), 5) { pcm, at ->
            engine.audio(pcm, at)
        }
        engine.sync()
        assertEquals(0, private(store), "samples said off the record, before Back On")
        assertTrue(store.samplesWritten >= 3 * 3_200, "what was said after Back On is kept: ${store.samplesWritten}")
        engine.close()

        clock.set(20_000 * ms)                                          // his Start at 20 s
        val next = LocalSession.create(dir, "ws://test/ws", StartParams())
        val started = SessionEngine(next, FakeServer(), object : EngineListener {}, nanoClock = clock::get)
        started.begin()
        capture(clock, ScriptedInput(clock, 20_000 * ms, history = 300 * ms, boundary = 20_000 * ms), 5) { pcm, at ->
            started.audio(pcm, at)
        }
        started.sync()
        assertEquals(0, private(next), "samples heard before Start")
        assertTrue(next.samplesWritten >= 3 * 3_200, "what was heard after Start is kept: ${next.samplesWritten}")
        started.close()
    }

    /**
     * The fresh review of 120e38ab: the input opens 50 ms after Back On, its hardware held 300 ms, and Android gives no
     * timestamp at the first read. Counted alone, its first buffer kept 796 samples said off the record; a buffer read
     * before the input's first timestamp is not kept, and the timestamp dates the rest.
     */
    @Test
    fun `the first buffer of an input that gives no timestamp yet is not kept`() {
        val clock = AtomicLong(1_000 * ms)
        val store = LocalSession.create(Files.createTempDirectory("familiar-nostamp").toFile(), "ws://test/ws", StartParams())
        val engine = SessionEngine(store, FakeServer(), object : EngineListener {}, nanoClock = clock::get)
        engine.begin()
        engine.offRecord(true)
        engine.sync()
        clock.set(10_000 * ms)
        engine.offRecord(false)
        engine.sync()
        clock.set(10_050 * ms)
        val input = ScriptedInput(clock, 10_050 * ms, history = 300 * ms, boundary = 10_000 * ms, stampsFrom = 2)
        capture(clock, input, 5) { pcm, at -> engine.audio(pcm, at) }
        engine.sync()
        assertEquals(0, private(store), "samples said off the record, before Back On")
        assertTrue(store.samplesWritten >= 3 * 3_200, "what was said after Back On is kept: ${store.samplesWritten}")
        engine.close()
    }

    /**
     * Astra's verify of 45f6017a (item 1): the same input, its first timestamp only at read `stampsFrom`. Only the
     * first buffer was held back, so with the timestamp at read three the second, counted alone (dated 10.0496 s, heard
     * from 9.95 s), kept 800 samples said off the record. No buffer read before the input's first timestamp is kept;
     * from its read on, the timestamp dates them.
     */
    @Test
    fun `no buffer an input hands over before its first timestamp is kept, however late it comes`() {
        for (stampsFrom in 2..4) {
            val clock = AtomicLong()
            val (store, engine) = backOnAt10(clock, "familiar-latestamp")
            clock.set(10_050 * ms)
            val input = ScriptedInput(clock, 10_050 * ms, history = 300 * ms, boundary = 10_000 * ms,
                                      stampsFrom = stampsFrom)
            capture(clock, input, 6) { pcm, at -> engine.audio(pcm, at) }
            engine.sync()
            assertEquals(0, private(store), "timestamp from read $stampsFrom: samples said off the record")
            val after = (6 - stampsFrom) * 3_200   // the buffers read after the timestamp's
            assertTrue(store.samplesWritten in (after + 1)..(after + 3_200),
                       "timestamp from read $stampsFrom: nothing read before it is kept, what follows is: " +
                           "${store.samplesWritten}")
            engine.close()
        }
    }

    /**
     * *(w17, Astra on f6fc0bb8, 3; the verifier's recommended default)* An input that never gives a timestamp keeps
     * nothing: no time can be put on its buffers that never errs late, and a count alone kept audio its hardware held
     * from before the tap (more than a second's worth). It says NOT HEARING with why once a second of it went unkept,
     * never HEARING while nothing is kept (the verifier's probe L4).
     */
    @Test
    fun `an input that never gives a timestamp keeps nothing and says NOT HEARING with why after its first second`() {
        val clock = AtomicLong()
        val (store, engine) = backOnAt10(clock, "familiar-nostampever")
        clock.set(10_050 * ms)
        val reports = mutableListOf<Pair<Hearing, String?>>()
        val input = ScriptedInput(clock, 10_050 * ms, history = 300 * ms, boundary = 10_000 * ms,
                                  stampsFrom = Int.MAX_VALUE)
        capture(clock, input, 8, report = { h, why -> reports += h to why }) { pcm, at -> engine.audio(pcm, at) }
        engine.sync()
        assertEquals(0L, store.samplesWritten, "nothing kept, the count never trusted")
        val (hearing, why) = reports.last { it.first != Hearing.CLOSED }   // CLOSED: the loop's own end
        assertEquals(Hearing.NOT_HEARING, hearing, "the screen never says HEARING while nothing is kept: $reports")
        assertTrue(why.orEmpty().contains("timestamp"), "with why: $why")
        engine.close()
    }

    /** The same input giving its first timestamp late (read seven): kept from that read on, HEARING again. */
    @Test
    fun `an input whose first timestamp comes after a second without is kept from it and says HEARING again`() {
        val clock = AtomicLong()
        val (store, engine) = backOnAt10(clock, "familiar-stamplate")
        clock.set(10_050 * ms)
        val reports = mutableListOf<Pair<Hearing, String?>>()
        val input = ScriptedInput(clock, 10_050 * ms, history = 300 * ms, boundary = 10_000 * ms, stampsFrom = 7)
        capture(clock, input, 9, report = { h, why -> reports += h to why }) { pcm, at -> engine.audio(pcm, at) }
        engine.sync()
        assertEquals(0, private(store), "samples said off the record, before Back On")
        assertTrue(store.samplesWritten in (2 * 3_200 + 1)..(3 * 3_200), "kept from its timestamp: ${store.samplesWritten}")
        assertTrue(reports.any { it.first == Hearing.NOT_HEARING }, "NOT HEARING while nothing was kept: $reports")
        assertEquals(Hearing.HEARING, reports.last { it.first != Hearing.CLOSED }.first,
                     "HEARING once it is kept again: $reports")
        engine.close()
    }

    /**
     * *(w17, the verifier's item 37)* An input open an hour: CaptureClock's time has drifted 3.6 s early (its allowance,
     * a thousandth), and a pause missed offline, mapped by it, cut 3.75 s after its end. The earliest time handed with
     * each buffer comes from its checked timestamps: within their own allowance of the truth, never after it.
     */
    @Test
    fun `an hour open, a buffer's earliest time is its checked timestamp's, with no drift, never late`() {
        val clock = AtomicLong(10_000 * ms)
        val input = ScriptedInput(clock, 10_000 * ms, history = 0, boundary = 0)
        val reads = 18_005                       // an hour and a second, 0.2 s a read
        var given = 0
        var running = true
        var last: Triple<Long, Long, Long>? = null   // the last buffer: its time, its earliest, when it truly began
        Capture(
            open = { input },
            sink = { pcm, at, earliest ->
                val began = 10_000 * ms + given.toLong() * 3_200 * CaptureClock.NANOS_PER_SAMPLE
                last = Triple(at, earliest, began)
                if (++given == reads) running = false
                check(pcm.size == 6_400)
            },
            report = { _, _ -> },
            running = { running },
            pause = { false },
            nanoClock = clock::get,
        ).run()
        val (at, earliest, truth) = last!!
        assertTrue(earliest <= truth, "never late: ${(earliest - truth) / ms} ms")
        val allowance = CaptureClock.STAMP_LATE_NS + StampAnchors.JITTER_NS
        assertTrue(truth - earliest <= allowance, "within the timestamps' allowance: ${(truth - earliest) / ms} ms")
        assertTrue(truth - at >= 3_500 * ms, "CaptureClock's own time drifted early: ${(truth - at) / ms} ms")
    }

    /**
     * Only checked timestamps date: an overrun (the input left unread: Android pairs its last kept frame with the newest
     * heard, a time too late for it) never becomes one, and frames dropped between two are never dated back across.
     */
    @Test
    fun `an overrun's timestamp and one across dropped frames never date a frame late`() {
        val truth = { frame: Long -> 5_000 * ms + frame * CaptureClock.NANOS_PER_SAMPLE }
        val anchors = StampAnchors()
        for (k in 1..3) anchors.observe(InputStamp(k * 3_200L, truth(k * 3_200L)), k * 3_200L, now = truth(k * 3_200L))
        val good = anchors.heardAt(9_600)!!
        assertTrue(good <= truth(9_600) && truth(9_600) - good <= 60 * ms)
        // An overrun: the input left unread a second; Android pairs frame 12,800, the last it kept, with 1.8 s.
        assertFalse(anchors.observe(InputStamp(12_800, truth(28_800)), read = 9_600, now = truth(28_800)))
        assertTrue(anchors.heardAt(12_800)!! <= truth(12_800), "dated forward from the last good one")

        // Apart: a second of frames dropped from frame 12,800 on (each heard a second later than its count says).
        val dropping = StampAnchors()
        for (k in 1..3) dropping.observe(InputStamp(k * 3_200L, truth(k * 3_200L)), k * 3_200L, now = truth(k * 3_200L))
        val heard = { frame: Long -> if (frame < 12_800) truth(frame) else truth(frame) + 1_000 * ms }
        assertFalse(dropping.observe(InputStamp(12_800, heard(12_800)), 12_800, now = heard(12_800)),
                    "across the drop: no check")
        assertTrue(dropping.observe(InputStamp(16_000, heard(16_000)), 16_000, now = heard(16_000)),
                   "after it, two check again")
        for (frame in listOf(11_200L, 12_800L, 14_400L, 16_000L, 19_200L)) {
            val earliest = dropping.heardAt(frame)!!
            assertTrue(earliest <= heard(frame), "frame $frame never dated late")
        }
        assertTrue(heard(19_200) - dropping.heardAt(19_200)!! <= 61 * ms, "and from the new anchor, no drift")
    }

    /**
     * *(w17, the verifier's item 45 on c5bddd59; probes H4 to H8)* Timestamps that agree with one another but are late
     * past the allowance, or number frames behind those read, never date: the input's buffers keep [CaptureClock]'s time,
     * never a later one. Late by exactly the allowance still dates (the last frame read was heard before it was read).
     */
    @Test
    fun `timestamps late past the allowance or numbered behind never date a buffer, through the loop`() {
        fun buffers(lag: Long, behind: Long = 0): List<Triple<Long, Long, Long>> {   // each: its time, earliest, truth
            val clock = AtomicLong(10_000 * ms)
            val first = 10_000 * ms
            val input = object : AudioInput by ScriptedInput(clock, first, history = 0, boundary = 0, lag = lag) {
                override fun stamp(): InputStamp {
                    val heard = (clock.get() - first) / CaptureClock.NANOS_PER_SAMPLE
                    return InputStamp(heard - behind, first + heard * CaptureClock.NANOS_PER_SAMPLE + lag)
                }
            }
            val out = mutableListOf<Triple<Long, Long, Long>>()
            var running = true
            Capture(
                open = { input },
                sink = { _, at, earliest ->
                    out += Triple(at, earliest, first + out.size * 3_200L * CaptureClock.NANOS_PER_SAMPLE)
                    if (out.size == 50) running = false
                },
                report = { _, _ -> },
                running = { running },
                pause = { false },
                nanoClock = clock::get,
            ).run()
            return out
        }
        val allowance = CaptureClock.STAMP_LATE_NS + StampAnchors.JITTER_NS
        val atAllowance = buffers(lag = allowance)
        assertEquals(atAllowance.drop(2).map { it.third }, atAllowance.drop(2).map { it.second },
                     "late by the allowance: dated from the third buffer (two checked), at the truth, never after")
        for ((name, kept) in listOf("500 ms late" to buffers(lag = 500 * ms),
                                    "numbered 0.5 s behind" to buffers(lag = 10 * ms, behind = 8_000))) {
            val late = kept.filter { (_, earliest, truth) -> earliest > truth }
            assertEquals(emptyList(), late.map { (_, earliest, truth) -> (earliest - truth) / ms },
                         "$name: buffers dated late, by ms")
            assertTrue(kept.all { (at, earliest, _) -> earliest == at }, "$name: CaptureClock's time, as with none")
        }
    }
}
