package ai.stage11.familiar.protocol

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** The engine against a scripted server: what goes out, in what order, from which sample. */
class SessionEngineTest {
    private class Heard : EngineListener {
        @Volatile var finished = false
        @Volatile var ending = false
        @Volatile var refused: String? = null
        /** What the engine's guard caught (a `problem` for the screen). */
        val problems = java.util.concurrent.CopyOnWriteArrayList<String>()
        /** The `error`s handed to the screen. */
        val errors = java.util.concurrent.CopyOnWriteArrayList<String>()
        override fun ending(byServer: Boolean) { ending = true }
        override fun finished() { finished = true }
        override fun refused(code: String, message: String) { refused = message }
        override fun message(type: String, msg: JsonObject) {
            if (type == "problem") problems += msg.toString()
            if (type == "error") errors += msg.toString()
        }
    }

    private fun engine(
        server: FakeServer = FakeServer(),
        clock: () -> Long = System::currentTimeMillis,
        nano: () -> Long = { T0 },
    ): Triple<SessionEngine, FakeServer, Pair<LocalSession, Heard>> {
        val root = Files.createTempDirectory("familiar-engine").toFile()
        val store = LocalSession.create(root, "ws://test/ws", StartParams())
        val heard = Heard()
        val engine = SessionEngine(store, server, heard, clock = clock, nanoClock = nano)
        engine.begin()
        engine.sync()
        return Triple(engine, server, store to heard)
    }

    private companion object {
        /** The engine's clock in tests that do not move it: every buffer is heard as the gate last changed. */
        const val T0 = 1_000_000_000L
    }

    @Test
    fun `start, audio from the server's next sample, need resends, End sends stop after the last ack`() {
        val (engine, server, pair) = engine()
        val (store, heard) = pair
        val hello = server.link.texts.single()
        assertEquals("start", hello.str("type"))
        assertEquals(store.meta.startId, hello.str("start_id"))
        assertEquals(true, hello.bool("accepts_end"))
        assertEquals(16000L, hello.long("sample_rate"))

        engine.audio(ByteArray(8000 * 2), T0)      // 0.5 s recorded before the link is live: kept, not sent
        engine.sync()
        assertTrue(server.link.frames.isEmpty())

        server.say("""{"type":"started","session_id":"s-9","next_sample":0}""")
        engine.sync()
        assertTrue(server.link.frames.isEmpty(), "nothing goes before the link's first status")
        server.say("""{"type":"status","ai_out":false}""")
        engine.sync()
        assertEquals(listOf(0L to 3200, 3200L to 3200, 6400L to 1600), server.link.frames.toList())
        assertEquals("s-9", store.meta.sessionId)

        server.say("""{"type":"need","from_sample":3200}""")
        engine.sync()
        assertEquals(listOf(3200L to 3200, 6400L to 1600), server.link.frames.drop(3))

        engine.end()
        engine.sync()
        assertTrue(heard.ending)
        assertEquals(8000L, store.meta.endSample)
        engine.audio(ByteArray(3200), T0)           // after End: nothing more is kept
        engine.sync()
        assertEquals(8000L, store.samplesWritten)
        assertTrue("stop" !in server.link.order)
        server.say("""{"type":"ack","samples":8000}""")
        engine.sync()
        assertEquals("stop", server.link.order.last())

        server.say("""{"type":"stopped","session_id":"s-9"}""")
        engine.sync()
        assertTrue(heard.finished)
        assertTrue(store.stopped)
    }

    @Test
    fun `a dropped link resumes the named session and sends from its next sample, stop again on the new link`() {
        val (engine, server, pair) = engine()
        val (store, _) = pair
        server.say("""{"type":"started","session_id":"s-7","next_sample":0}""")
        server.say("""{"type":"status"}""")
        engine.audio(ByteArray(6400 * 2), T0)
        engine.end()
        engine.sync()
        server.say("""{"type":"ack","samples":6400}""")
        engine.sync()
        assertEquals("stop", server.link.order.last())

        server.drop()
        engine.sync()
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        engine.sync()
        assertEquals(2, server.links.size)
        val hello = server.link.texts.first()
        assertEquals("resume", hello.str("type"))
        assertEquals("s-7", hello.str("session_id"))
        assertEquals(true, hello.bool("ended"), "an ended recording's resume says so (w17)")
        server.say("""{"type":"resumed","session_id":"s-7","next_sample":3200}""")
        server.say("""{"type":"status"}""")
        engine.sync()
        assertEquals(listOf(3200L to 3200), server.link.frames.toList())
        assertEquals("stop", server.link.order.last())
        assertEquals(6400L, store.meta.samplesAcked)
    }

    @Test
    fun `a recording ended before the server named it starts as an upload (ended), never as a live start`() {
        val (engine, server, _) = engine()
        assertEquals(null, server.link.texts.single().bool("ended"))
        engine.audio(ByteArray(3200 * 2), T0)
        engine.end()
        engine.sync()
        server.drop()
        engine.sync()
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        engine.sync()
        val hello = server.link.texts.first()
        assertEquals("start", hello.str("type"))
        assertEquals(true, hello.bool("ended"))
    }

    @Test
    fun `the server's end is taken as End, and an off-the-record tap goes after the audio before it`() {
        val (engine, server, pair) = engine()
        val (store, heard) = pair
        server.say("""{"type":"started","session_id":"s-3","next_sample":0}""")
        server.say("""{"type":"status"}""")
        engine.audio(ByteArray(1000 * 2), T0)
        engine.offRecord(true)
        engine.audio(ByteArray(1000 * 2), T0)       // off the record: never taken
        engine.offRecord(false)
        engine.audio(ByteArray(1000 * 2), T0)
        engine.sync()
        assertEquals(listOf("start", "audio", "ai_out", "ai_in", "audio"), server.link.order.toList())
        assertEquals(listOf(0L to 1000, 1000L to 1000), server.link.frames.toList())

        server.say("""{"type":"end","session_id":"other","reason":"stopped from the server"}""")
        engine.sync()
        assertTrue(!heard.ending)
        server.say("""{"type":"end","session_id":"s-3","reason":"stopped from the server"}""")
        engine.sync()
        assertTrue(heard.ending)
        assertEquals(2000L, store.meta.endSample)
    }

    private fun reconnect(engine: SessionEngine, server: FakeServer) {
        server.drop()
        engine.sync()
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        engine.sync()
    }

    @Test
    fun `a typed line and a rating go again on every new link until the server settles their refs`() {
        val (engine, server, pair) = engine()
        val (store, _) = pair
        server.say("""{"type":"started","session_id":"s-5","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.sendKept("q1", Json.parseToJsonElement("""{"type":"say","text":"hello","ref":"q1"}""") as JsonObject)
        engine.sendKept("r1", Json.parseToJsonElement(
            """{"type":"react","id":"c1","verdict":"like","via":"phone","ref":"r1"}""") as JsonObject)
        engine.sync()
        assertEquals(listOf("start", "say", "react"), server.link.order.toList())

        reconnect(engine, server)
        server.say("""{"type":"resumed","session_id":"s-5","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.sync()
        assertEquals(listOf("resume", "say", "react"), server.link.order.toList(), "both again on the new link")

        // The rating's event and the card that answers the line settle them; kept on disk until then.
        server.say("""{"type":"event","kind":"react","id":"e1","ref":"r1"}""")
        server.say("""{"type":"card","id":"c2","kind":"answer","text":"hi","refs":["q1"],"ref":"q1"}""")
        engine.sync()
        assertEquals("[]", java.io.File(store.dir, Kept.FILE).readText())
        reconnect(engine, server)
        server.say("""{"type":"resumed","session_id":"s-5","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.sync()
        assertEquals(listOf("resume"), server.link.order.toList(), "nothing settled goes again")
    }

    @Test
    fun `an off-the-record tap lost with the link goes again before the audio after it, and a viewer's pause is cut`() {
        val (engine, server, pair) = engine()
        val (store, _) = pair
        server.say("""{"type":"started","session_id":"s-6","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.audio(ByteArray(1000 * 2), T0)
        engine.sync()
        server.drop()
        engine.sync()
        engine.offRecord(true)                  // tapped with no link
        engine.audio(ByteArray(500 * 2), T0)         // not taken
        engine.offRecord(false)
        engine.audio(ByteArray(700 * 2), T0)
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        engine.sync()
        server.say("""{"type":"resumed","session_id":"s-6","next_sample":600,"paused_spans":[]}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.sync()
        assertEquals(listOf("resume", "audio", "ai_out", "ai_in", "audio"), server.link.order.toList())
        assertEquals(listOf(600L to 400, 1000L to 700), server.link.frames.toList())
        server.say("""{"type":"event","kind":"ai_out","samples":1000}""")
        server.say("""{"type":"event","kind":"ai_in"}""")
        server.say("""{"type":"ack","samples":1700}""")
        engine.sync()
        assertEquals("[]", java.io.File(store.dir, Kept.FILE).readText())

        // A viewer goes off the record at sample 1700: the phone follows, and what it recorded after leaves the file.
        engine.audio(ByteArray(300 * 2), T0)
        engine.sync()
        server.say("""{"type":"event","kind":"ai_out","samples":1700}""")
        engine.audio(ByteArray(300 * 2), T0)
        engine.sync()
        assertTrue(store.meta.offRecord)
        assertEquals(1700L, store.samplesWritten)
        server.say("""{"type":"event","kind":"ai_in"}""")
        engine.audio(ByteArray(200 * 2), T0)
        engine.sync()
        assertTrue(!store.meta.offRecord)
        assertEquals(1700L to 200, server.link.frames.last())
    }

    @Test
    fun `a tap the server took though its echo was lost goes on the next link once at most, never after its status`() {
        // (w17, the Merge Captain's T1) Link 1 sends his tap; the echo dies with it. Link 2's resume queues the tap
        // again, and its `status` says the session is already off: the tap is confirmed and never goes a second time.
        val (engine, server, _) = engine()
        server.say("""{"type":"started","session_id":"s-4","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.audio(ByteArray(1000 * 2), T0)
        engine.sync()
        engine.offRecord(true)
        engine.sync()
        assertEquals("ai_out", server.link.order.last())
        server.drop()
        engine.sync()
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        engine.sync()
        assertEquals(2, server.links.size)
        server.say("""{"type":"resumed","session_id":"s-4","next_sample":1000,"paused_spans":[]}""")
        server.say("""{"type":"status","ai_out":true}""")
        engine.sync()
        assertEquals(listOf("resume"), server.link.order.toList())
    }

    @Test
    fun `his LEAVE made offline is never answered by a viewer's plain pause, it goes and a viewer's ai_in leaves him off`() {
        // (w17, Astra on f6fc0bb8, 2; the iPhone's rule) Offline, he LEAVEs on the Schedule's no-AIs card while a viewer
        // has paused the session plainly. The resume's `status` (out, no reason) must not count as his LEAVE: it goes,
        // the server takes its reason (`leave_while_out`), and until its own `ai_out` no_ais says so it stays kept.
        val (engine, server, pair) = engine()
        val (store, _) = pair
        server.say("""{"type":"started","session_id":"s-5","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.audio(ByteArray(1000 * 2), T0)
        engine.sync()
        server.drop()
        engine.sync()
        engine.offRecord(true, NoAIsLeave(by = "schedule"))
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        engine.sync()
        server.say("""{"type":"resumed","session_id":"s-5","next_sample":1000,"paused_spans":[]}""")
        server.say("""{"type":"status","ai_out":true,"ai_out_reason":null}""")
        engine.sync()
        val leave = server.link.texts.single { it.str("type") == "ai_out" }
        assertEquals(NoAIsLeave.REASON, leave.str("reason"), "his LEAVE goes, with its reason")
        server.say("""{"type":"event","kind":"ai_in","samples":1000}""")   // the viewer's Back On, before his LEAVE lands
        engine.sync()
        assertTrue(store.meta.offRecord, "a viewer's ai_in never brings him back on over his LEAVE")
        assertTrue(java.io.File(store.dir, Kept.FILE).readText().contains(NoAIsLeave.REASON))
        server.say("""{"type":"event","kind":"ai_out","reason":"no_ais","by":"schedule","samples":1000}""")
        engine.sync()
        assertEquals("[]", java.io.File(store.dir, Kept.FILE).readText(), "the server's own LEAVE answers it")
        assertTrue(store.meta.offRecord)
    }

    // review of 7b38e6f ---------------------------------------------------------------------------------------------

    /** PCM whose first `private` samples carry one value and the rest another, so a file or a frame shows which. */
    private fun marked(private: Int, public: Int, privateByte: Byte = 0x55, publicByte: Byte = 0x11): ByteArray =
        ByteArray((private + public) * 2) { i -> if (i < private * 2) privateByte else publicByte }

    private fun bytesOf(store: LocalSession): ByteArray = java.io.File(store.dir, LocalSession.AUDIO).readBytes()

    @Test
    fun `Back On keeps nothing said off the record in a buffer that began before it, his tap and the server's`() {
        var now = 1_000_000_000L
        val (engine, server, pair) = engine(nano = { now })
        val (store, _) = pair
        server.say("""{"type":"started","session_id":"s-2","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        // His tap: off, then back on; the buffer the input hands over next began 150 ms before Back On.
        engine.offRecord(true)
        engine.sync()
        now = 5_000_000_000L
        engine.offRecord(false)
        engine.sync()
        engine.audio(marked(private = 2400, public = 800), capturedAt = now - 150_000_000L)
        engine.sync()
        assertTrue(bytesOf(store).none { it == 0x55.toByte() }, "nothing said off the record is on disk")
        assertEquals(800L, store.samplesWritten)
        assertEquals(listOf(0L to 800), server.link.frames.toList(), "nor on the wire")

        // The server's: once his taps are confirmed, a viewer goes off the record and back on; the next buffer began
        // 100 ms before the phone heard it.
        server.say("""{"type":"event","kind":"ai_out","samples":0}""")
        server.say("""{"type":"event","kind":"ai_in"}""")
        server.say("""{"type":"event","kind":"ai_out","samples":800}""")
        engine.sync()
        assertTrue(store.meta.offRecord, "the phone follows the viewer")
        engine.sync()
        now = 9_000_000_000L
        server.say("""{"type":"event","kind":"ai_in"}""")
        engine.sync()
        engine.audio(marked(private = 1600, public = 1600, publicByte = 0x22), capturedAt = now - 100_000_000L)
        engine.sync()
        assertTrue(bytesOf(store).none { it == 0x55.toByte() })
        assertEquals(800L + 1600, store.samplesWritten)
        assertEquals(800L to 1600, server.link.frames.last())
    }

    // review of 0eed43e5 ---------------------------------------------------------------------------------------------

    private val ms = 1_000_000L

    @Test
    fun `a buffer said off the record and handed over late is never kept, after his Back On or the server's`() {
        var now = 0L
        val (engine, server, pair) = engine(nano = { now })
        val (store, _) = pair
        server.say("""{"type":"started","session_id":"s-px2","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.offRecord(true)
        engine.sync()
        // The input was asked to start at 0 (one-second buffer). He speaks off the record from 0 to 200 ms; the input's
        // thread reads that buffer and is then held.
        val clock = CaptureClock(openedAt = 0)
        now = 1_000 * ms
        engine.offRecord(false)                                    // Back On at 1,000 ms
        engine.sync()
        // The held thread hands its buffer over at 2,300 ms; then the room on the record, 1.25 s into the input.
        engine.audio(marked(private = 3200, public = 0), clock.heardAt(0, 3200, now = 2_300 * ms))
        engine.audio(marked(private = 0, public = 3200), clock.heardAt(20_000, 3200, now = 2_400 * ms))
        engine.sync()
        assertTrue(bytesOf(store).none { it == 0x55.toByte() }, "nothing said off the record is on disk")
        assertEquals(3200L, store.samplesWritten, "what was said on the record after Back On is kept")
        assertEquals(listOf(0L to 3200), server.link.frames.toList(), "nor on the wire")

        // The server's gate: his taps confirmed, a viewer goes off the record, and the `status` says back on at 5 s.
        server.say("""{"type":"event","kind":"ai_out","samples":0}""")
        server.say("""{"type":"event","kind":"ai_in"}""")
        server.say("""{"type":"event","kind":"ai_out","samples":3200}""")
        engine.sync()
        assertTrue(store.meta.offRecord, "the phone follows the viewer")
        now = 5_000 * ms
        server.say("""{"type":"status","ai_out":false}""")
        engine.sync()
        assertTrue(!store.meta.offRecord)
        // A buffer heard at 4,000 to 4,200 ms, off the record, handed over at 6,300 ms.
        engine.audio(marked(private = 3200, public = 0), clock.heardAt(64_000, 3200, now = 6_300 * ms))
        engine.sync()
        assertTrue(bytesOf(store).none { it == 0x55.toByte() }, "nothing said off the record is on disk")
        assertEquals(3200L, store.samplesWritten)
        assertEquals(listOf(0L to 3200), server.link.frames.toList())
    }

    @Test
    fun `a recording takes nothing heard before it began`() {
        var now = 10_000 * ms
        val (engine, server, pair) = engine(nano = { now })         // his Start at 10 s
        val (store, _) = pair
        server.say("""{"type":"started","session_id":"s-new","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        now = 12_000 * ms
        // Another recording's buffer, heard a second before this one began, and one that straddles its Start.
        engine.audio(marked(private = 3200, public = 0), capturedAt = 9_000 * ms)
        engine.audio(marked(private = 1600, public = 1600), capturedAt = 10_000 * ms - 100 * ms)
        engine.sync()
        assertTrue(bytesOf(store).none { it == 0x55.toByte() }, "nothing heard before Start is on disk")
        assertEquals(1600L, store.samplesWritten)
        assertEquals(listOf(0L to 1600), server.link.frames.toList())
    }

    /** The Opus verifier's pin of the trim's overflow guard (onSince less Long.MIN_VALUE wraps negative). */
    @Test
    fun `a buffer with no time (CaptureClock's Long MIN_VALUE) is dropped whole, quietly`() {
        val (engine, _, pair) = engine()
        engine.audio(marked(private = 3200, public = 0), capturedAt = Long.MIN_VALUE)
        engine.sync()
        assertEquals(0L to emptyList(), pair.first.samplesWritten to pair.second.problems.toList())
    }

    @Test
    fun `a link that throws as it opens is a lost link, and is tried again`() {
        val server = FakeServer().apply { throwing = 1 }
        val (engine, _, _) = engine(server)
        assertEquals(0, server.links.size)
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        engine.sync()
        assertEquals(1, server.links.size, "a second open follows within the first retry")
        assertEquals("start", server.link.hello.str("type"))
    }

    @Test
    fun `a phone_busy refusal answering a Start's first link deletes its second or two and uploads nothing`() {
        val (engine, server, pair) = engine()
        val (store, heard) = pair
        engine.audio(ByteArray(64_000), T0)         // 2 s recorded before the server answered
        engine.sync()
        server.say("""{"type":"error","code":"phone_busy","message":"Your iPhone is recording. End it there first."}""")
        engine.sync()
        assertEquals("Your iPhone is recording. End it there first.", heard.refused)
        assertTrue(heard.finished, "nothing more goes on any link")
        assertEquals(0L, java.io.File(store.dir, LocalSession.AUDIO).length(), "the other phone holds the room")
        val meta = LocalSession.readMeta(store.dir)!!
        assertNotNull(meta.stoppedAt)
        assertFalse(meta.serverStopped)
        engine.audio(ByteArray(3200), T0)
        engine.sync()
        assertEquals(0L, store.samplesWritten, "nothing more is taken after the refusal")

        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        engine.sync()
        assertEquals(1, server.links.size, "no upload: a refusal leaves no session on the server")
    }

    /** The refusal on a later link, or after more than 3 s: the whole recording ends where it stands and goes up. */
    private fun refusedKeepsAndUploads(engine: SessionEngine, server: FakeServer, store: LocalSession, heard: Heard,
                                       samples: Long) {
        server.say("""{"type":"error","code":"phone_busy","message":"Your iPhone is recording. End it there first."}""")
        engine.sync()
        assertEquals("Your iPhone is recording. End it there first.", heard.refused)
        assertTrue(heard.ending, "the input closes: the recording is ended where it stands")
        assertEquals(samples * 2, java.io.File(store.dir, LocalSession.AUDIO).length(), "nothing is deleted")
        engine.audio(ByteArray(3200), T0)
        engine.sync()
        assertEquals(samples, store.samplesWritten, "nothing more is taken after the refusal")
        Thread.sleep(SessionEngine.BASE_RETRY_MS shl 2)
        engine.sync()
        val hello = server.link.hello
        assertEquals("start", hello.str("type"))
        assertEquals(store.meta.startId, hello.str("start_id"))
        assertEquals(true, hello.bool("ended"), "an upload, which the server never refuses")
        server.say("""{"type":"started","session_id":"s-up","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.sync()
        assertEquals(samples.toInt(), server.link.frames.sumOf { it.second })
        server.say("""{"type":"ack","samples":$samples}""")
        engine.sync()
        assertEquals("stop", server.link.order.last())
    }

    @Test
    fun `a Start made offline and refused once the link came keeps all it recorded and uploads it`() {
        val (engine, server, pair) = engine()
        val (store, heard) = pair
        server.drop()                                // no network: the first link never answered
        engine.audio(ByteArray(64_000), T0)          // 2 s recorded offline
        engine.sync()
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        engine.sync()
        assertEquals(2, server.links.size, "a second link")
        refusedKeepsAndUploads(engine, server, store, heard, 32_000)
    }

    @Test
    fun `an empty recording a killed process left, RESUMEd and refused on its first link, keeps what it recorded`() {
        // (w17, Astra on f6fc0bb8, 4) Start, then the process died before any audio: the recording is empty and
        // unnamed. RESUME is not that Start: the 2 s recorded since are his, kept and uploaded.
        val root = Files.createTempDirectory("familiar-engine").toFile()
        val made = LocalSession.create(root, "ws://test/ws", StartParams())
        SessionEngine(made, FakeServer(), Heard()).close()   // the Start's engine, its process killed at once
        made.close()
        val store = LocalSession.open(made.dir)!!
        val server = FakeServer()
        val heard = Heard()
        val engine = SessionEngine(store, server, heard, nanoClock = { T0 })
        engine.begin()
        engine.sync()
        engine.audio(ByteArray(64_000), T0)          // 2 s after RESUME, before the server answered
        engine.sync()
        refusedKeepsAndUploads(engine, server, store, heard, 32_000)
    }

    @Test
    fun `a refusal after more than 3 s on the first link keeps all it recorded and uploads it`() {
        val (engine, server, pair) = engine()
        val (store, heard) = pair
        engine.audio(ByteArray(160_000), T0)         // 5 s: a slow first answer, the room no phone may hold
        engine.sync()
        refusedKeepsAndUploads(engine, server, store, heard, 80_000)
    }

    @Test
    fun `any other refusal of a start keeps the recording whole`() {
        val (engine, server, pair) = engine()
        val (store, _) = pair
        engine.audio(ByteArray(32_000), T0)
        engine.sync()
        server.say("""{"type":"error","code":"engines_failed","message":"the server's engines failed"}""")
        engine.sync()
        assertEquals(32_000L, java.io.File(store.dir, LocalSession.AUDIO).length())
        assertNull(LocalSession.readMeta(store.dir)!!.stoppedAt)
    }

    @Test
    fun `MORE lost with its link is asked again on each new link until its answer comes, for 45 s at most`() {
        var now = 1_000_000L
        val (engine, server, _) = engine(clock = { now })
        server.say("""{"type":"started","session_id":"s-8","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.askMore("c1")
        engine.sync()
        assertEquals(1, server.link.sent("more").size)

        reconnect(engine, server)
        server.say("""{"type":"resumed","session_id":"s-8","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.sync()
        assertEquals(listOf("c1"), server.link.sent("more").map { it.str("id") }, "asked again on the new link")

        server.say("""{"type":"more","id":"c1","text":"Two more sentences."}""")
        engine.askMore("c2")
        engine.sync()
        now += SessionEngine.MORE_WAIT_MS + 1_000
        reconnect(engine, server)
        server.say("""{"type":"resumed","session_id":"s-8","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.sync()
        assertTrue(server.link.sent("more").isEmpty(), "c1 is answered; c2 waited past its 45 s")
    }

    @Test
    fun `a rendered lost with its link goes again when the server sends its card again, and only then`() {
        val (engine, server, _) = engine()
        server.say("""{"type":"started","session_id":"s-r","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        server.say("""{"type":"card","id":"c1","kind":"comment","text":"A fact"}""")
        engine.rendered("c1")
        engine.sync()
        assertEquals(1, server.link.sent("rendered").size)

        // The link died before the server had it: the server holds c1 and sends it again on the next attach.
        reconnect(engine, server)
        server.say("""{"type":"resumed","session_id":"s-r","next_sample":0}""")
        server.say("""{"type":"card","id":"c1","kind":"comment","text":"A fact"}""")
        server.say("""{"type":"status","ai_out":false}""")
        server.say("""{"type":"card","id":"c1","kind":"comment","text":"A fact"}""")   // a proposal-like replay
        engine.sync()
        assertEquals(listOf("c1"), server.link.sent("rendered").map { it.str("id") }, "once on the new link")

        // One still waiting to go when the card comes again goes once.
        reconnect(engine, server)
        engine.rendered("c2")
        server.say("""{"type":"resumed","session_id":"s-r","next_sample":0}""")
        server.say("""{"type":"card","id":"c2","kind":"comment","text":"Another"}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.sync()
        assertEquals(listOf("c2"), server.link.sent("rendered").map { it.str("id") })
    }

    /** *(w17, the Pixel's Menu)* NEW CARDS' `prefs` and the talk key's `mode` taps on the wire (PROTOCOL.md). */
    @Test
    fun `prefs go first on every link once its status came and at once on a change, a mode tap until a status takes it`() {
        val (engine, server, pair) = engine()
        val heard = pair.second
        fun prefs(cards: String) = Json.parseToJsonElement("""{"type":"prefs","cards":"$cards","deep":"normal"}""") as JsonObject
        engine.setPrefs(prefs("more"))
        engine.sync()
        assertEquals(listOf("start"), server.link.order.toList(), "nothing before the link's first status")
        server.say("""{"type":"started","session_id":"s-8","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        engine.sync()
        assertEquals(listOf("start", "prefs"), server.link.order.toList())
        // A server before w18 refuses it on the same link: nothing on the screen, the session goes on.
        server.say("""{"type":"error","code":"bad_message","message":"unknown message type 'prefs'"}""")
        engine.sync()
        assertTrue(heard.errors.isEmpty(), "the phone acts on nothing in that error: ${heard.errors}")
        engine.setPrefs(prefs("more"))   // the same pair again sends nothing
        engine.setPrefs(prefs("fewer"))
        val at = "2026-12-04T09:30:00.000-08:00"
        engine.sendMode(Json.parseToJsonElement("""{"type":"mode","mode":"talk","at":"$at"}""") as JsonObject)
        engine.sync()
        assertEquals(listOf("start", "prefs", "prefs", "mode"), server.link.order.toList())
        assertEquals("fewer", server.link.sent("prefs").last().str("cards"))

        reconnect(engine, server)
        server.say("""{"type":"resumed","session_id":"s-8","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false,"mode":"casual","mode_at":null}""")
        engine.sync()
        assertEquals(listOf("resume", "prefs", "mode"), server.link.order.toList(), "prefs first; the tap, not yet taken")
        assertEquals("fewer", server.link.sent("prefs").single().str("cards"))
        server.say("""{"type":"status","ai_out":false,"mode":"talk","mode_at":"$at"}""")
        engine.sync()
        reconnect(engine, server)
        server.say("""{"type":"resumed","session_id":"s-8","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false,"mode":"talk","mode_at":"$at"}""")
        engine.sync()
        assertEquals(listOf("resume", "prefs"), server.link.order.toList(), "a tap the server took never goes again")
    }
}
