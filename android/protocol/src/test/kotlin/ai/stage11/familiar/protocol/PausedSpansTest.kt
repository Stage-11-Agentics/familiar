package ai.stage11.familiar.protocol

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.file.Files
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/**
 * *(w17, Astra's verification of 45f6017a, items 2 and 3)* Pauses made elsewhere while the phone could not hear of them
 * (`paused_spans` on `resumed` and `started`; PROTOCOL.md, "Off the record takes nothing"): the phone maps each span onto
 * its own samples by the wall time it kept for every chunk, widened 0.25 s at each end, and removes exactly those, never
 * one the server holds; the rest stays and goes up. Synthetic audio only: sample n holds n mod 65521.
 */
class PausedSpansTest {
    private class Heard : EngineListener {
        val gates = CopyOnWriteArrayList<Boolean>()
        val problems = CopyOnWriteArrayList<String>()
        override fun gate(offRecord: Boolean) { gates += offRecord }
        override fun message(type: String, msg: JsonObject) { if (type == "problem") problems += msg.toString() }
    }

    /** The phone's wall clock (ms since 1970). */
    @Volatile private var wall = W0
    /** How far the phone's clock runs ahead of the server's (ms). */
    private var skew = 0L
    /** Samples the input has handed over so far: sample n of the room as heard. */
    private var heard = 0L
    private val server = FakeServer()
    private val listener = Heard()
    private val root: File = Files.createTempDirectory("familiar-spans").toFile()

    /** The recording the newest engine holds. */
    private lateinit var store: LocalSession

    private fun engine(given: LocalSession? = null): SessionEngine {
        store = given ?: LocalSession.create(root, "ws://test/ws", StartParams())
        return SessionEngine(store, server, listener, clock = { wall }, nanoClock = { T0 }).also {
            it.begin()
            it.sync()
        }
    }

    /** `seconds` of the room, one second at a time, each handed over as it ends. */
    private fun SessionEngine.record(seconds: Int) {
        repeat(seconds) {
            wall += 1_000
            audio(pcm(heard, Frame.SAMPLE_RATE), capturedAt = T0)
            heard += Frame.SAMPLE_RATE
        }
        sync()
    }

    /** Named and live, 2 s recorded and acked, then the link drops: what follows is recorded offline. */
    private fun SessionEngine.liveThenOffline(acked: Int = 2) {
        server.say("""{"type":"started","session_id":"s-1","next_sample":0}""")
        server.say(stamped("started"))
        server.say("""{"type":"status","ai_out":false}""")
        record(acked)
        server.say("""{"type":"ack","samples":${acked * Frame.SAMPLE_RATE}}""")
        sync()
        server.drop()
        sync()
    }

    /** The link comes back: the server answers the `resume` with what it holds and the pauses the phone missed. */
    /** `travel`: ms of the phone's clock between its hello and the server's stamp (the server's processing). */
    private fun SessionEngine.back(next: Long, spans: String, out: Boolean = false, reply: Boolean = true, travel: Long = 0) {
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        sync()
        wall += travel
        if (reply) answer(next, spans, out)
    }

    private fun SessionEngine.answer(next: Long, spans: String, out: Boolean = false) {
        server.say("""{"type":"resumed","session_id":"s-1","next_sample":$next,"paused_spans":$spans}""")
        server.say(stamped("reconnect"))
        server.say("""{"type":"status","ai_out":$out}""")
        sync()
    }

    /** The server's event of an attach, stamped by its clock now (as `started` and `resumed` are followed). */
    private fun stamped(kind: String) = """{"type":"event","kind":"$kind","at":"${LocalSession.at(wall - skew)}"}"""

    /** The server's time `ms` after the recording began, as the server writes it. */
    private fun at(ms: Long) = LocalSession.at(W0 + ms)

    private fun span(from: Long, to: Long?) = """{"from":"${at(from)}","to":${to?.let { "\"${at(it)}\"" } ?: "null"}}"""

    /** Samples `from` until `from + count` of the room as heard, s16le. */
    private fun pcm(from: Long, count: Int): ByteArray = ByteArray(count * 2).also { b ->
        for (i in 0 until count) {
            val v = ((from + i) % 65_521).toInt()
            b[2 * i] = v.toByte()
            b[2 * i + 1] = (v shr 8).toByte()
        }
    }

    /** The room as heard, samples `0 until total`, less `[lo, hi)`. */
    private fun without(total: Long, lo: Long, hi: Long): ByteArray = pcm(0, lo.toInt()) + pcm(hi, (total - hi).toInt())

    private fun fileOf(store: LocalSession) = File(store.dir, LocalSession.AUDIO).readBytes()

    /** What `link` sent, as one stretch of the file from `first`: its frames in order, with no gap. */
    private fun uploaded(link: FakeLink, first: Long): ByteArray {
        var next = first
        val out = ByteArrayOutputStream()
        link.frames.zip(link.payloads).forEach { (frame, pcm) ->
            assertEquals(next, frame.first, "the frames follow one another")
            out.write(pcm)
            next += frame.second
        }
        return out.toByteArray()
    }

    private fun bytes(samples: Long) = (samples * Frame.BYTES_PER_SAMPLE).toInt()

    @Test
    fun `a stalled input handing over late at a missed pause's end lets none of the pause out (S1)`() {
        // (w17, Astra on f6fc0bb8, 1; the verifier's probe S1) Offline, a viewer is off from 5 s to 8 s. The input's
        // thread is held: 7.8 to 9.0 s is handed over together at 9.2 s, so by hand-over it dates from 9.0 s, outside
        // the widened pause. By CaptureClock's time (here the truth: a clock the engine reads beside the wall) it was
        // heard from 7.8 s, and 7.8 to 8.25 s leaves with the pause.
        val nanos = { T0 + (wall - W0) * 1_000_000 }
        store = LocalSession.create(root, "ws://test/ws", StartParams())
        val engine = SessionEngine(store, server, listener, clock = { wall }, nanoClock = nanos)
        engine.begin()
        engine.sync()
        /** 0.2 s chunk `k` (samples from k * 3,200), handed over at `handedMs` after the recording began. */
        fun hand(k: Int, handedMs: Long) {
            wall = W0 + handedMs
            val from = k * 3_200L
            engine.audio(pcm(from, 3_200), capturedAt = T0 + from * CaptureClock.NANOS_PER_SAMPLE)
            engine.sync()
        }
        server.say("""{"type":"started","session_id":"s-1","next_sample":0}""")
        server.say(stamped("started"))
        server.say("""{"type":"status","ai_out":false}""")
        for (k in 0 until 10) hand(k, (k + 1) * 200L)          // 0 to 2 s, live
        server.say("""{"type":"ack","samples":32000}""")
        engine.sync()
        server.drop()
        engine.sync()
        for (k in 10 until 39) hand(k, (k + 1) * 200L)         // 2 to 7.8 s offline, on time
        for (k in 39 until 46) hand(k, 9_200L)                 // 7.8 to 9.2 s, all at 9.2 s
        for (k in 46 until 60) hand(k, (k + 1) * 200L)         // 9.2 to 12 s, on time
        val early = LocalSession.readMeta(store.dir)!!.clock.map { it.early }
        engine.back(next = 32_000, spans = "[${span(5_000, 8_000)}]")
        val lo = 4_750L * 16
        val hi = 8_250L * 16 + 1
        val kept = without(192_000, lo, hi)
        assertContentEquals(kept, fileOf(store), "4.75 to 8.25 s leaves, the late hand-over too; nothing more")
        assertContentEquals(kept.copyOfRange(bytes(32_000), kept.size), uploaded(server.link, 32_000))
        assertEquals(listOf(0L, 1_200L, 1_000L, 800L, 600L, 400L, 200L, 0L), early,
            "each run's early bound was on disk before the cut (a kill keeps it)")
        engine.close()
    }

    @Test
    fun `an input open an hour cuts no more than the allowance past a missed pause's end`() {
        // (w17, the verifier's item 37) An hour in, CaptureClock's time runs 3.6 s early (a thousandth of the time open);
        // the earliest time handed with each buffer is its checked timestamp's, 60 ms early at most ([StampAnchors]).
        // A pause missed offline (5 to 8 s) then cuts 0.25 s past its end and the 0.1 s step, not 3.85 s.
        val drift = 3_600L * 1_000_000
        val allowance = (CaptureClock.STAMP_LATE_NS + StampAnchors.JITTER_NS)
        val nanos = { T0 + (wall - W0) * 1_000_000 }
        wall = W0 - 3_700_000                                  // the engine made an hour ago: nothing here is before it
        store = LocalSession.create(root, "ws://test/ws", StartParams())
        val engine = SessionEngine(store, server, listener, clock = { wall }, nanoClock = nanos)
        wall = W0
        engine.begin()
        engine.sync()
        fun hand(k: Int) {
            wall = W0 + (k + 1) * 200L
            val from = k * 3_200L
            val heard = T0 + from * CaptureClock.NANOS_PER_SAMPLE
            engine.audio(pcm(from, 3_200), capturedAt = heard - drift, earliest = heard - allowance)
            engine.sync()
        }
        server.say("""{"type":"started","session_id":"s-1","next_sample":0}""")
        server.say(stamped("started"))
        server.say("""{"type":"status","ai_out":false}""")
        for (k in 0 until 10) hand(k)
        server.say("""{"type":"ack","samples":32000}""")
        engine.sync()
        server.drop()
        engine.sync()
        for (k in 10 until 60) hand(k)                          // 2 to 12 s offline; a viewer off from 5 s to 8 s
        engine.back(next = 32_000, spans = "[${span(5_000, 8_000)}]")
        val kept = without(192_000, 4_750L * 16, 8_350L * 16 + 1)   // 0.25 s each side, and the 0.1 s step after
        assertContentEquals(kept, fileOf(store), "the pause and its allowance leave; the hour's drift does not")
        engine.close()
    }

    @Test
    fun `a pause made and ended elsewhere while offline leaves the file exactly, widened, and none of it goes up`() {
        val engine = engine()
        engine.liveThenOffline()
        engine.record(10)                                  // 2 to 12 s offline; a viewer is off from 5 s to 8 s
        engine.back(next = 32_000, spans = "[${span(5_000, 8_000)}]")
        val lo = 4_750L * 16                               // widened 0.25 s at each end: 4.75 s to 8.25 s inclusive
        val hi = 8_250L * 16 + 1
        val kept = without(192_000, lo, hi)
        assertContentEquals(kept, fileOf(store), "exactly the span leaves; both sides stay")
        assertEquals(192_000L - (hi - lo), store.samplesWritten)
        assertContentEquals(kept.copyOfRange(bytes(32_000), kept.size), uploaded(server.link, 32_000),
            "the upload holds none of it")
        assertFalse(store.meta.offRecord, "a pause already ended is not followed")
        assertTrue(listener.gates.isEmpty())
        engine.close()
    }

    @Test
    fun `a pause still open after 5 s recorded offline keeps those 5 s, cuts from its own start, and is followed`() {
        val engine = engine()
        engine.liveThenOffline()
        engine.record(8)                                   // 2 to 10 s offline; a viewer went off at 7 s, still off
        engine.back(next = 32_000, spans = "[${span(7_000, null)}]", out = true)
        val lo = 6_750L * 16
        assertContentEquals(pcm(0, lo.toInt()), fileOf(store), "the 5 s before the pause stay, less its 0.25 s")
        assertTrue(store.meta.offRecord, "the phone follows the open pause")
        assertEquals(listOf(true), listener.gates.toList())
        assertContentEquals(pcm(32_000, (lo - 32_000).toInt()), uploaded(server.link, 32_000))
        engine.record(1)                                   // off the record: nothing taken
        assertEquals(lo, store.samplesWritten)
        server.say("""{"type":"event","kind":"ai_in","at":"${at(11_500)}"}""")
        engine.sync()
        assertFalse(store.meta.offRecord)
        assertEquals(listOf(true, false), listener.gates.toList())
        engine.close()
    }

    @Test
    fun `no sample the server holds is removed, and a relaunch after the cut keeps it cut`() {
        val engine = engine()
        engine.liveThenOffline(acked = 3)
        engine.record(3)                                   // 3 to 6 s offline
        // A viewer was off from 2.5 s to 4 s: the server holds 0 to 3 s, so only what it lacks leaves.
        engine.back(next = 48_000, spans = "[${span(2_500, 4_000)}]")
        val hi = 4_250L * 16 + 1
        val kept = without(96_000, 48_000, hi)
        assertContentEquals(kept, fileOf(store))
        engine.close()

        // A relaunch: the file and its clock as the cut left them; the same pause named again takes nothing more.
        val again = LocalSession.open(store.dir)!!
        assertEquals(96_000L - (hi - 48_000), again.samplesWritten)
        val second = engine(again)
        second.answer(next = 48_000, spans = "[${span(2_500, 4_000)}]")
        assertContentEquals(kept, fileOf(again), "the audio does not come back, and nothing more leaves")
        assertContentEquals(kept.copyOfRange(bytes(48_000), kept.size), uploaded(server.link, 48_000))
        second.close()
    }

    @Test
    fun `a cut that cannot be written leaves the old file whole and nothing past it goes up, across a relaunch`() {
        val engine = engine()
        engine.liveThenOffline()
        engine.record(4)                                   // 2 to 6 s offline; a viewer was off from 3 s to 4 s
        // The file beside it cannot be made (a folder holds its name): the rewrite fails.
        val blocker = File(store.dir, "${LocalSession.AUDIO}.next").apply { mkdirs() }
        File(blocker, "x").writeText("x")
        engine.back(next = 32_000, spans = "[${span(3_000, 4_000)}]")
        val lo = 2_750L * 16
        val hi = 4_250L * 16 + 1
        assertContentEquals(pcm(0, 96_000), fileOf(store), "the old file, whole")
        assertContentEquals(pcm(32_000, (lo - 32_000).toInt()), uploaded(server.link, 32_000),
            "nothing past the span's start goes up while the cut is pending")
        assertTrue(listener.problems.isNotEmpty(), "the screen is told")
        engine.close()

        // Relaunched while the folder is still there: still pending, the old file whole; once it can, the cut is made.
        val again = LocalSession.open(store.dir)!!
        assertContentEquals(pcm(0, 96_000), fileOf(again))
        File(blocker, "x").delete()
        blocker.delete()
        val second = engine(again)
        second.answer(next = 32_000, spans = "[]")         // the server names it no more: the phone kept it
        Thread.sleep(400)                                  // the engine tries again on its tick
        second.sync()
        val kept = without(96_000, lo, hi)
        assertContentEquals(kept, fileOf(again))
        assertContentEquals(kept.copyOfRange(bytes(32_000), kept.size), uploaded(server.link, 32_000))
        second.close()
    }

    @Test
    fun `his own Back On after a missed pause began keeps what followed it, and his taps go in order`() {
        val engine = engine()
        engine.liveThenOffline()
        engine.record(4)                                   // 2 to 6 s offline; a viewer went off at 5 s, still off
        engine.offRecord(true)                             // his Off at 6 s, offline
        engine.record(2)                                   // not taken
        engine.offRecord(false)                            // his Back On at 8 s
        engine.record(2)                                   // 8 to 10 s: his
        engine.back(next = 32_000, spans = "[${span(5_000, null)}]", out = true)
        val lo = 4_750L * 16
        assertContentEquals(pcm(0, lo.toInt()) + pcm(128_000, 32_000), fileOf(store),
            "the pause leaves up to his Off; from his Back On the audio is his")
        assertFalse(store.meta.offRecord, "his Back On waits to reach the server: the phone stays on")
        val link = server.link
        val order = link.order.filterIndexed { i, type -> type != "audio" || link.order.getOrNull(i - 1) != "audio" }
        // (w17, the Merge Captain's T1) The resume's `status` says the session is out already (the viewer's pause): it
        // answers his Off, which never goes (the server's go_out would do nothing). His Back On goes after the audio
        // before it.
        assertEquals(listOf("resume", "audio", "ai_in", "audio"), order)
        val before = link.order.takeWhile { it != "ai_in" }.count { it == "audio" }
        assertEquals(lo - 32_000, link.frames.take(before).sumOf { it.second.toLong() }, "his Back On after what preceded it")
        assertContentEquals(pcm(32_000, (lo - 32_000).toInt()) + pcm(128_000, 32_000), uploaded(link, 32_000))
        engine.close()
    }

    @Test
    fun `a pause made elsewhere while the backlog goes up keeps what was recorded before it`() {
        val engine = engine()
        engine.liveThenOffline()
        engine.record(6)                                   // 2 to 8 s offline
        engine.back(next = 32_000, spans = "[]")           // the backlog goes up
        // The server has taken 4 s when a viewer goes off at 8 s: the 4 s it lacks were said before the pause.
        server.say("""{"type":"event","kind":"ai_out","at":"${at(8_000)}","samples":64000}""")
        engine.sync()
        assertTrue(store.meta.offRecord)
        assertContentEquals(pcm(0, 7_750 * 16), fileOf(store))
        engine.close()
    }

    @Test
    fun `audio kept with no clock (an older app's) loses all that could fall in a pause, never what the server holds`() {
        // 10 s by an app that kept no clock: 5 s, 5 s of nothing (his own pause), 5 s; last written at 15 s.
        val made = LocalSession.create(root, "ws://test/ws", StartParams())
        made.adopt("s-1")
        made.close()
        File(made.dir, LocalSession.META).writeText(
            LocalSession.encode(LocalSession.readMeta(made.dir)!!.copy(beganAt = at(0))).toString())
        File(made.dir, LocalSession.AUDIO).writeBytes(pcm(0, 160_000))
        File(made.dir, LocalSession.AUDIO).setLastModified(W0 + 15_000)
        wall = W0 + 20_000
        val engine = engine(LocalSession.open(made.dir)!!)
        // Viewers were off from 3 s to 4 s (samples 48,000 on) and from 11 s to 12 s (samples 96,000 to 112,000).
        engine.answer(next = 32_000, spans = "[${span(3_000, 4_000)},${span(11_000, 12_000)}]")
        val kept = pcm(0, 32_000) + pcm(68_001, 92_000 - 68_001)
        assertContentEquals(kept, fileOf(store), "every sample that could fall inside goes; what the server holds stays")
        engine.close()
    }

    // review of 5f0f7bf4 -----------------------------------------------------------------------------------------------

    @Test
    fun `a phone clock 0_67 s ahead of the server's (a Pixel 9 Pro, Dec 3) still removes exactly the pause`() {
        skew = 670
        wall = W0 + skew
        val engine = engine()
        engine.liveThenOffline()
        engine.record(10)                                  // 2 to 12 s offline; a viewer is off from 5 s to 8 s
        // 0.1 s between the hello and the server's stamp: the pause may have begun up to 0.1 s earlier than it says
        // here, never later, and it ended where it says (the stamp came as it was made).
        engine.back(next = 32_000, spans = "[${span(5_000, 8_000)}]", travel = 100)
        val lo = 4_650L * 16
        val hi = 8_250L * 16 + 1
        assertContentEquals(without(192_000, lo, hi), fileOf(store), "the pause in the server's time, moved onto the phone's")
        engine.close()
    }

    @Test
    fun `a pause the phone already followed on a status is still cut when its event comes`() {
        val engine = engine()
        server.say("""{"type":"started","session_id":"s-1","next_sample":0}""")
        server.say(stamped("started"))
        server.say("""{"type":"status","ai_out":false}""")
        engine.record(4)                                   // 0 to 4 s, sent as it comes
        // A viewer went off at 3 s, when the server held 0 to 3 s; its status reaches the phone before its event.
        server.say("""{"type":"status","ai_out":true}""")
        engine.sync()
        assertTrue(store.meta.offRecord)
        server.say("""{"type":"event","kind":"ai_out","at":"${at(3_000)}","samples":48000}""")
        engine.sync()
        assertContentEquals(pcm(0, 48_000), fileOf(store), "what followed the pause leaves; what the server holds stays")
        engine.close()
    }

    @Test
    fun `a viewer's pause its event says began before his own later Off is cut back to its start`() {
        val engine = engine()
        server.say("""{"type":"started","session_id":"s-1","next_sample":0}""")
        server.say(stamped("started"))
        server.say("""{"type":"status","ai_out":false}""")
        engine.record(4)                                   // 0 to 4 s, sent as it comes
        engine.offRecord(true)                             // his Off at 4 s; a viewer's, at 3 s, had not reached him
        engine.sync()
        server.say("""{"type":"event","kind":"ai_out","at":"${at(3_000)}","samples":48000}""")
        engine.sync()
        assertContentEquals(pcm(0, 48_000), fileOf(store), "3 s to 4 s was said in the viewer's pause")
        engine.close()
    }

    @Test
    fun `a cut a kill interrupted is finished at the next open or done again, never twice, barriers moved once`() {
        for (case in listOf("staged beside", "renamed", "never renamed", "tail truncated", "tail not truncated")) {
            val tail = case.startsWith("tail")
            val cut = if (tail) pcm(0, 64_000) else pcm(0, 32_000) + pcm(48_000, 48_000)
            val size = if (tail) 64_000L else 80_000L
            val made = LocalSession.create(root, "ws://test/ws", StartParams())
            repeat(6) { k -> made.append(pcm(k * 16_000L, 16_000), at = W0 + k * 1_000L) }
            made.adopt("s-1")
            Kept(File(made.dir, Kept.FILE)).addGate(80_000, buildJsonObject { put("type", "ai_out") }, at = W0 + 5_000)
            made.close()
            val gone = if (tail) LocalSession.Span(64_000, 96_000) else LocalSession.Span(32_000, 48_000)
            val removal = LocalSession.Removal(listOf(gone), staged = true, size = size)
            File(made.dir, LocalSession.META).writeText(
                LocalSession.encode(LocalSession.readMeta(made.dir)!!.copy(removing = removal)).toString())
            when (case) {
                "staged beside" -> File(made.dir, LocalSession.NEXT).writeBytes(cut)   // killed before the rename
                "renamed", "tail truncated" -> File(made.dir, LocalSession.AUDIO).writeBytes(cut)   // killed after it
            }                                                                          // else: the old file, whole
            val opened = LocalSession.open(made.dir)!!
            val whole = case == "never renamed" || case == "tail not truncated"
            assertEquals(if (whole) 96_000L else size, opened.samplesWritten, case)
            engine(opened).close()
            assertContentEquals(cut, fileOf(opened), case)
            assertEquals(1, LocalSession.readMeta(made.dir)!!.removals, case)
            assertEquals(64_000L, Kept(File(made.dir, Kept.FILE)).gates.single().barrier, "$case: the barrier moved")
            engine(LocalSession.open(made.dir)!!).close()
            assertContentEquals(cut, fileOf(store), "$case: never cut twice")
            assertEquals(64_000L, Kept(File(made.dir, Kept.FILE)).gates.single().barrier, "$case: moved once")
            assertEquals(1, LocalSession.readMeta(made.dir)!!.removals, "$case: one removal")
        }
    }

    @Test
    fun `a recording ended offline before its started came is cut on started, its End moves, and stop follows`() {
        val engine = engine()                              // its start went; no answer came
        engine.record(6)                                   // 0 to 6 s; a viewer is off from 2 s to 3 s
        engine.end()
        engine.sync()
        server.drop()
        engine.back(next = 0, spans = "[]", reply = false)
        assertEquals("start", server.link.hello.str("type"))
        server.say("""{"type":"started","session_id":"s-1","next_sample":0,"paused_spans":[${span(2_000, 3_000)}]}""")
        server.say(stamped("reconnect"))
        server.say("""{"type":"status","ai_out":false}""")
        engine.sync()
        val lo = 1_750L * 16
        val hi = 3_250L * 16 + 1
        val kept = without(96_000, lo, hi)
        assertContentEquals(kept, fileOf(store))
        val end = 96_000L - (hi - lo)
        assertEquals(end, store.meta.endSample, "the End moves with the file")
        assertContentEquals(kept, uploaded(server.link, 0))
        server.say("""{"type":"ack","samples":$end}""")
        engine.sync()
        assertEquals("stop", server.link.order.last())
        engine.close()
    }

    private companion object {
        const val W0 = 1_764_806_400_000L
        const val T0 = 1_000_000_000L
    }
}
