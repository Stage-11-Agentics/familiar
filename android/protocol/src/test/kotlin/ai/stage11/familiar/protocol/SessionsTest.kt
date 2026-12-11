package ai.stage11.familiar.protocol

import kotlinx.serialization.json.JsonObject
import java.io.File
import java.nio.file.Files
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** The app's sessions as the screen drives them, against a scripted server and a counting platform. */
class SessionsTest {
    private val root: File = Files.createTempDirectory("familiar-sessions").toFile()
    private val made = CopyOnWriteArrayList<Sessions>()

    private class Rig(val sessions: Sessions, val platform: FakePlatform, val server: FakeServer,
                      val engines: List<SessionEngine>) {
        /** Lets every engine and the main thread run what they were given. */
        fun settle() {
            repeat(4) {
                sessions.sync()
                platform.drain()
            }
        }

        val view: View get() = platform.view
        fun item(id: String): Item = view.feed.first { it.id == id }
    }

    private fun rig(now: Long = 1_764_806_400_000L, dir: File = root): Rig {
        val platform = FakePlatform(now)
        val server = FakeServer()
        val engines = CopyOnWriteArrayList<SessionEngine>()
        val sessions = Sessions(dir, platform) { store, listener ->
            SessionEngine(store, server, listener, Phone("test-pixel", "Pixel"), clock = { platform.now })
                .also { engines += it }
        }
        made += sessions
        return Rig(sessions, platform, server, engines)
    }

    @AfterTest
    fun closeAll() = made.forEach { it.close() }

    /** An engine closes on its own thread: waits a moment for every one of them. */
    private fun closed(engines: List<SessionEngine>): Boolean {
        repeat(100) {
            if (engines.all { it.isClosed }) return true
            Thread.sleep(10)
        }
        return false
    }

    private fun Rig.live(sessionId: String) {
        server.say("""{"type":"started","session_id":"$sessionId","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        settle()
    }

    /** The live recording's input hands over `samples` of PCM, all `byte`, heard at `at` (System.nanoTime's clock). */
    private fun Rig.hear(samples: Int, at: Long = System.nanoTime(), byte: Byte = 0) {
        sessions.audio(platform.input, ByteArray(samples * 2) { byte }, at)
    }

    private fun Rig.reconnect(sessionId: String) {
        server.drop()
        settle()
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        settle()
        server.say("""{"type":"resumed","session_id":"$sessionId","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        settle()
    }

    /** A recording the app was killed in: `seconds` of audio, named by the server. */
    private fun killedWhileRecording(seconds: Int, sessionId: String?): File {
        val store = LocalSession.create(root, "ws://test/ws", StartParams())
        store.append(ByteArray(seconds * Frame.SAMPLE_RATE * 2))
        sessionId?.let(store::adopt)
        store.close()
        return store.dir
    }

    private fun reacts(link: FakeLink, id: String): List<JsonObject> =
        link.sent("react").filter { it.str("id") == id }

    // PX1 -------------------------------------------------------------------------------------------------------------

    @Test
    fun `a launch shows a recording left open and opens no input and no link until RESUME`() {
        killedWhileRecording(1, "s-1")
        val r = rig()
        r.sessions.launch()
        r.settle()
        Thread.sleep(300)
        r.settle()
        assertEquals(0, r.platform.opens, "a launch never turns the microphone on")
        assertEquals(Phase.LEFT_OPEN, r.view.phase)
        assertEquals(16_000L, r.view.leftOpen?.recordedSamples)
        assertTrue(r.server.links.isEmpty())

        r.sessions.resume()
        r.settle()
        assertEquals(1, r.platform.opens)
        assertEquals(Phase.RECORDING, r.view.phase)
        assertEquals("resume", r.server.link.hello.str("type"))
        assertEquals("s-1", r.server.link.hello.str("session_id"))
    }

    @Test
    fun `a recording left open off the record opens its input at Back On, not at RESUME`() {
        val dir = killedWhileRecording(1, "s-1")
        LocalSession.open(dir)!!.apply { setOffRecord(true); close() }
        val r = rig()
        r.sessions.launch()
        r.settle()
        r.sessions.resume()
        r.settle()
        assertEquals(Phase.RECORDING, r.view.phase)
        assertTrue(r.view.offRecord)
        assertEquals(0, r.platform.opens, "paused: no microphone")
        r.sessions.offRecord(false)
        r.settle()
        assertEquals(1, r.platform.opens)
        assertTrue(r.platform.inputOpen)
    }

    @Test
    fun `END on a recording left open sends it as ended, and never opens the input`() {
        val dir = killedWhileRecording(1, "s-1")
        val r = rig()
        r.sessions.launch()
        r.settle()
        r.sessions.endLeftOpen()
        r.settle()
        assertEquals(Phase.IDLE, r.view.phase)
        val hello = r.server.link.hello
        assertEquals("resume", hello.str("type"))
        assertEquals(true, hello.bool("ended"))
        r.server.say("""{"type":"resumed","session_id":"s-1","next_sample":0}""")
        r.server.say("""{"type":"status","ai_out":false}""")
        r.settle()
        assertEquals(16_000, r.server.link.frames.sumOf { it.second })
        r.server.say("""{"type":"ack","samples":16000}""")
        r.settle()
        r.server.say("""{"type":"stopped","session_id":"s-1"}""")
        r.settle()
        assertEquals(0, r.platform.opens)
        assertEquals(0, r.view.finishing)
        assertFalse(r.platform.working)
        assertNotNull(LocalSession.open(dir)!!.also { it.close() }.meta.stoppedAt)
    }

    @Test
    fun `with the screen off, an upload that finishes or is refused for good opens no input for one left open`() {
        killedWhileRecording(1, "s-left")
        fun ended(sessionId: String?) = LocalSession.create(root, "ws://test/ws", StartParams()).apply {
            append(ByteArray(3200 * 2))
            sessionId?.let { adopt(it) }
            markEnd()
            close()
        }
        ended("s-up")
        ended(null)                              // never named: its upload goes as a `start` with `ended`
        val r = rig()
        r.sessions.launch()
        r.sessions.visible(false)
        r.settle()
        assertEquals(Phase.LEFT_OPEN, r.view.phase)
        assertEquals(2, r.server.opened.size, "the two ended uploads, and no link for the one left open")
        val (named, pending) = r.server.opened.partition { it.link.hello.str("type") == "resume" }
        pending.single().say("""{"type":"error","code":"realm_invalid","message":"no such realm"}""")
        r.settle()
        named.single().say("""{"type":"resumed","session_id":"s-up","next_sample":0}""")
        named.single().say("""{"type":"status","ai_out":false}""")
        r.settle()
        named.single().say("""{"type":"ack","samples":3200}""")
        r.settle()
        named.single().say("""{"type":"stopped","session_id":"s-up"}""")
        r.settle()
        assertEquals(0, r.view.finishing)
        assertEquals(0, r.platform.opens, "neither a finish nor a refusal turns the microphone on")
        assertEquals(Phase.LEFT_OPEN, r.view.phase)
        assertEquals(2, r.server.opened.size)
    }

    // PX3 -------------------------------------------------------------------------------------------------------------

    /** Answers every upload link the phone has open: named, then acked to its end, then stopped. */
    private fun Rig.serveUploads() {
        for ((n, opened) in server.opened.withIndex()) {
            if (opened.link.closed) continue
            val id = opened.link.hello.str("session_id") ?: "s-up$n"
            opened.say("""{"type":"started","session_id":"$id","next_sample":0}""")
            opened.say("""{"type":"status","ai_out":false}""")
            settle()
            opened.say("""{"type":"ack","samples":${opened.link.frames.sumOf { it.second }}}""")
            settle()
            opened.say("""{"type":"stopped","session_id":"$id"}""")
            settle()
        }
    }

    @Test
    fun `after an offline End, Start records at once into its own file, and both finish when the link is back`() {
        val r = rig()
        r.sessions.launch()
        assertTrue(r.sessions.start("ws://test/ws", StartParams()))
        r.settle()
        r.hear(3200)
        r.settle()
        r.sessions.end()
        r.settle()
        assertEquals(Phase.IDLE, r.view.phase, "START is on screen straight after End")
        assertFalse(r.platform.inputOpen)
        assertTrue(r.sessions.start("ws://test/ws", StartParams()), "a new Start never waits for an ended session")
        r.settle()
        assertEquals(Phase.RECORDING, r.view.phase)
        assertTrue(r.platform.inputOpen)
        r.hear(1600)
        r.settle()
        r.sessions.end()
        r.settle()
        assertEquals(2, r.view.finishing)

        // Still offline, the app is killed; the relaunch sends both in the background and Start works at once.
        r.sessions.close()
        val again = rig()
        again.sessions.launch()
        again.settle()
        assertEquals(Phase.IDLE, again.view.phase)
        assertEquals(0, again.platform.opens)
        assertEquals(2, again.view.finishing)
        assertTrue(again.sessions.start("ws://test/ws", StartParams()))
        again.settle()
        assertEquals(1, again.platform.opens)
        again.sessions.end()
        again.settle()

        // The link comes back: every recording goes up whole and is stopped.
        again.serveUploads()
        again.settle()
        assertEquals(0, again.view.finishing)
        val dirs = root.listFiles()!!.filter { it.name.startsWith("rec-") }
        val metas = dirs.map { LocalSession.readMeta(it)!! }
        assertEquals(3, metas.size)
        for (m in metas) {
            assertNotNull(m.stoppedAt)
            assertEquals(m.endSample, m.samplesAcked)
        }
        assertEquals(setOf(3200L, 1600L, 0L), metas.map { it.endSample }.toSet())
        assertTrue(closed(again.engines), "every engine's thread stops once its session is stopped")
        assertTrue(dirs.none { File(it, LocalSession.AUDIO).exists() }, "the server holds all of each: no audio kept")
    }

    // review of 0eed43e5 ---------------------------------------------------------------------------------------------

    private fun audioOf(dir: File): ByteArray = File(dir, LocalSession.AUDIO).readBytes()

    @Test
    fun `a late buffer from an ended recording's input never reaches the next recording`() {
        val r = rig()
        r.sessions.launch()
        r.sessions.start("ws://test/ws", StartParams())       // A
        r.settle()
        r.live("s-a")
        r.sessions.offRecord(true)
        r.settle()
        // A's input reads a buffer said off the record; its thread is held before handing it over.
        val inputA = r.platform.input
        val heldAt = System.nanoTime()
        r.sessions.end()
        r.settle()
        assertTrue(r.sessions.start("ws://test/ws", StartParams()))   // B
        r.settle()
        r.live("s-b")
        val b = root.listFiles()!!.single { LocalSession.readMeta(it)?.sessionId == "s-b" }
        // A's thread is let go: its held buffer, and the next it read before it saw its stop (heard after B began).
        assertTrue(r.platform.input != inputA, "B's input is its own")
        r.sessions.audio(inputA, ByteArray(3200 * 2) { 0x55 }, heldAt)
        r.sessions.audio(inputA, ByteArray(3200 * 2) { 0x66 }, System.nanoTime())
        // B's own input.
        r.hear(1600, byte = 0x11)
        r.settle()
        assertTrue(audioOf(b).all { it == 0x11.toByte() }, "nothing of A's input is in B's file")
        assertEquals(3200, audioOf(b).size)
        assertEquals(listOf(0L to 1600), r.server.link.frames.toList(), "nor on B's link")
    }

    @Test
    fun `Back On opens the input afresh, his tap's and the server's, and a buffer from the input before is refused`() {
        val r = rig()
        r.sessions.launch()
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        r.live("s-on")
        val dir = root.listFiles()!!.single { LocalSession.readMeta(it)?.sessionId == "s-on" }
        r.sessions.offRecord(true)
        r.settle()
        assertFalse(r.platform.inputOpen, "off the record the input is closed: Android's mic indicator goes out")
        val before = r.platform.input
        r.sessions.offRecord(false)
        r.settle()
        assertEquals(2, r.platform.opens, "his Back On opens the input afresh")
        assertTrue(r.platform.inputOpen)
        // The input open while off the record hands over what it read (dated by its own count, so possibly late).
        r.sessions.audio(before, ByteArray(3200 * 2) { 0x55 }, System.nanoTime())
        r.hear(1600, byte = 0x11)
        r.settle()
        assertTrue(audioOf(dir).all { it == 0x11.toByte() }, "nothing from the input open while off the record")
        assertEquals(3200, audioOf(dir).size)

        // The server's gate: his taps confirmed, a viewer goes off the record, and a `status` says back on.
        r.server.say("""{"type":"event","kind":"ai_out","samples":0}""")
        r.server.say("""{"type":"event","kind":"ai_in"}""")
        r.server.say("""{"type":"event","kind":"ai_out","samples":1600}""")
        r.settle()
        assertTrue(r.view.offRecord)
        assertFalse(r.platform.inputOpen, "a viewer's pause (a no-AIs leave) closes it too")
        val viewers = r.platform.input
        r.server.say("""{"type":"status","ai_out":false}""")
        r.settle()
        assertEquals(3, r.platform.opens, "the server's Back On opens it afresh too")
        r.sessions.audio(viewers, ByteArray(3200 * 2) { 0x66 }, System.nanoTime())
        r.hear(1600, byte = 0x22)
        r.settle()
        assertTrue(audioOf(dir).none { it == 0x66.toByte() || it == 0x55.toByte() })
        assertEquals(6400, audioOf(dir).size)
    }

    @Test
    fun `a recording the server answers unknown_session keeps its audio, acked to its last sample or not`() {
        val r = rig()
        r.sessions.launch()
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        r.hear(1600)
        r.live("s-lost")
        r.server.say("""{"type":"ack","samples":1600}""")
        r.settle()
        val dir = root.listFiles()!!.single { LocalSession.readMeta(it)?.sessionId == "s-lost" }
        // The server lost the session (a wiped or other root, a test server restarted fresh).
        r.server.drop()
        r.settle()
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        r.settle()
        assertEquals("resume", r.server.link.hello.str("type"))
        r.server.say("""{"type":"error","code":"unknown_session","message":"no such session"}""")
        r.settle()
        assertEquals(Phase.IDLE, r.view.phase)
        assertNotNull(LocalSession.readMeta(dir)?.stoppedAt, "nothing more is sent")
        assertEquals(3200L, File(dir, LocalSession.AUDIO).length(), "only the server's own stopped lets the audio go")
        r.sessions.close()
        rig().sessions.launch()
        assertEquals(3200L, File(dir, LocalSession.AUDIO).length(), "nor at the next launch")
    }

    @Test
    fun `a recording acked to its last sample keeps its audio until its server says stopped`() {
        val r = rig()
        r.sessions.launch()
        r.sessions.start("ws://test/ws", StartParams())       // A, ended and still sending
        r.settle()
        r.hear(3200)
        r.live("s-a")
        r.sessions.end()
        r.settle()
        val a = r.server.opened.last()
        r.sessions.start("ws://test/ws", StartParams())       // B: every sample acked, then ended, no `stopped` yet
        r.settle()
        r.hear(1600)
        r.live("s-b")
        r.server.say("""{"type":"ack","samples":1600}""")
        r.settle()
        r.sessions.end()
        r.settle()
        val b = root.listFiles()!!.single { LocalSession.readMeta(it)?.sessionId == "s-b" }
        assertEquals(1600L, LocalSession.readMeta(b)?.samplesAcked)
        // A finishes: its audio goes; B's stays.
        a.say("""{"type":"ack","samples":3200}""")
        r.settle()
        a.say("""{"type":"stopped","session_id":"s-a"}""")
        r.settle()
        val aDir = root.listFiles()!!.single { LocalSession.readMeta(it)?.sessionId == "s-a" }
        assertFalse(File(aDir, LocalSession.AUDIO).exists(), "the server holds all of A and said stopped")
        assertEquals(3200L, File(b, LocalSession.AUDIO).length(), "B is acked but not stopped: kept")
    }

    // The phone's copies ------------------------------------------------------------------------------------------

    @Test
    fun `a recording the server holds in full loses its audio and keeps its feed, one not fully acked keeps it all`() {
        // Finished before this launch: one acked to its last sample, one stopped with a second unacked.
        fun stopped(sessionId: String, acked: Long): File {
            val store = LocalSession.create(root, "ws://test/ws", StartParams())
            store.append(ByteArray(Frame.SAMPLE_RATE * 2))
            store.adopt(sessionId)
            store.markEnd()
            store.acked(acked)
            store.markStopped(byServer = true)
            store.close()
            return store.dir
        }
        val whole = stopped("s-old", 16_000)
        val short = stopped("s-short", 15_999)
        val r = rig()
        r.sessions.launch()
        r.settle()
        assertFalse(File(whole, LocalSession.AUDIO).exists(), "a launch forgets what the server holds in full")
        assertEquals(32_000L, File(short, LocalSession.AUDIO).length(), "a sample unacked: the audio stays")

        // This session: its audio stays until the server has acked every sample and said `stopped`.
        assertTrue(r.sessions.start("ws://test/ws", StartParams()))
        r.settle()
        r.hear(3200)
        r.live("s-2")
        r.server.say("""{"type":"card","id":"c1","kind":"comment","text":"hello"}""")
        r.settle()
        r.sessions.end()
        r.settle()
        val dir = root.listFiles()!!.single { LocalSession.readMeta(it)?.sessionId == "s-2" }
        r.server.say("""{"type":"ack","samples":3200}""")
        r.settle()
        assertEquals(6400L, File(dir, LocalSession.AUDIO).length(), "acked but not yet stopped: kept")
        r.server.say("""{"type":"stopped","session_id":"s-2"}""")
        r.settle()
        assertFalse(File(dir, LocalSession.AUDIO).exists())
        assertNotNull(LocalSession.readMeta(dir)?.stoppedAt)
        assertTrue(File(dir, Feed.FILE).readText().contains("c1"), "the feed stays for the READY screen")
        assertEquals(32_000L, File(short, LocalSession.AUDIO).length())
    }

    // PX4, PX10 -------------------------------------------------------------------------------------------------------

    @Test
    fun `a phone_busy refusal ends the session on screen, deletes its recording, and sends nothing more`() {
        val r = rig()
        r.sessions.launch()
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        r.hear(16_000)
        r.settle()
        val dir = root.listFiles()!!.single()
        r.server.say("""{"type":"error","code":"phone_busy","message":"Your iPhone is recording. End it there first."}""")
        r.settle()
        assertEquals(Phase.IDLE, r.view.phase)
        assertEquals("Your iPhone is recording. End it there first.", r.view.refused)
        assertFalse(r.platform.inputOpen)
        assertEquals(0L, File(dir, LocalSession.AUDIO).length(), "the iPhone holds the room: nothing of it stays here")
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        r.settle()
        assertEquals(1, r.server.links.size, "no upload: a refusal leaves no session on the server")
        assertEquals(0, r.view.finishing)
        assertFalse(r.platform.working)
        assertTrue(closed(r.engines), "its thread stops at once")
    }

    @Test
    fun `a RESUMEd recording the server never named, refused phone_busy, keeps its audio and goes up as ended`() {
        val dir = killedWhileRecording(2, null)      // 2 s the server never took: no phone but this one holds them
        val r = rig()
        r.sessions.launch()
        r.settle()
        r.sessions.resume()
        r.settle()
        assertEquals("start", r.server.link.hello.str("type"))
        r.server.say("""{"type":"error","code":"phone_busy","message":"Your iPhone is recording. End it there first."}""")
        r.settle()
        assertEquals(Phase.IDLE, r.view.phase)
        assertEquals(64_000L, File(dir, LocalSession.AUDIO).length(), "nothing deleted")
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        r.settle()
        assertEquals(true, r.server.link.hello.bool("ended"))
        r.serveUploads()
        assertEquals(32_000, r.server.link.frames.sumOf { it.second })
    }

    // PX5 -------------------------------------------------------------------------------------------------------------

    @Test
    fun `End silences speech at once, and nothing that session asks to say afterwards is said`() {
        for (byServer in listOf(false, true)) {
            val r = rig(dir = Files.createTempDirectory("familiar-speech").toFile())
            r.sessions.launch()
            r.sessions.start("ws://test/ws", StartParams())
            r.settle()
            r.live("s-4")
            r.server.say("""{"type":"proposal","id":"p1","text":"Say hello","expires_at":"2099-01-01T00:00:00.000Z"}""")
            r.server.say("""{"type":"speak","id":"p1","text":"Say hello"}""")
            r.settle()
            assertEquals(listOf("p1"), r.platform.said.toList())
            val before = r.platform.silenced
            if (byServer) r.server.say("""{"type":"end","session_id":"s-4","reason":"stopped from the server"}""")
            else r.sessions.end()
            r.settle()
            assertTrue(r.platform.silenced > before, "silent at End (by server: $byServer)")
            assertNull(r.view.speaking)

            r.server.say("""{"type":"proposal","id":"p2","text":"Late","expires_at":"2099-01-01T00:00:00.000Z"}""")
            r.server.say("""{"type":"speak","id":"p2","text":"Late"}""")
            r.settle()
            r.sessions.spoken("p1", "2026-12-03T10:00:00.000-08:00", "2026-12-03T10:00:02.000-08:00")
            r.settle()
            assertEquals(listOf("p1"), r.platform.said.toList(), "nothing said after End (by server: $byServer)")
            assertTrue(r.server.link.sent("spoken").isEmpty(), "no spoken for a line End cut")
            r.sessions.close()
        }
    }

    @Test
    fun `STOP reports react stop for the line being said and every line waiting, and no spoken follows`() {
        val r = rig()
        r.sessions.launch()
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        r.live("s-stop")
        for (id in listOf("p1", "p2")) {
            r.server.say("""{"type":"proposal","id":"$id","text":"Line $id","expires_at":"2099-01-01T00:00:00.000Z"}""")
            r.server.say("""{"type":"speak","id":"$id","text":"Line $id"}""")
        }
        r.settle()
        assertEquals(listOf("p1", "p2"), r.platform.said.toList())
        assertEquals("p2", r.view.speaking, "the screen names the newest line")
        r.sessions.stopSpeech("p1")   // the speech engine is still saying p1 (Astra's case)
        r.settle()
        assertNull(r.view.speaking)
        assertEquals(listOf("stop"), reacts(r.server.link, "p1").map { it.str("verdict") }, "the line being said")
        assertEquals(listOf("stop"), reacts(r.server.link, "p2").map { it.str("verdict") }, "the line waiting")
        r.sessions.spoken("p1", "2026-12-03T10:00:00.000-08:00", "2026-12-03T10:00:02.000-08:00")
        r.settle()
        assertTrue(r.server.link.sent("spoken").isEmpty(), "a stopped line is never spoken")
    }

    // PX6 -------------------------------------------------------------------------------------------------------------

    @Test
    fun `a card is reported rendered once it is on screen, never on arrival and never while hidden`() {
        val r = rig()
        r.sessions.launch()
        r.sessions.visible(true)
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        r.live("s-6")
        r.sessions.visible(false)
        r.server.say("""{"type":"card","id":"c1","kind":"day","text":"Morning Star"}""")
        r.server.say("""{"type":"card","id":"c2","kind":"comment","text":"A fact"}""")
        r.settle()
        r.sessions.seen(listOf("c1", "c2"))      // laid out behind the lock screen
        r.sessions.seen(listOf("c2"))            // c1 scrolled away
        r.settle()
        assertTrue(r.server.link.sent("rendered").isEmpty(), "nothing is seen on arrival or while locked")

        r.sessions.visible(true)                 // unlocked: what is on screen is seen, with no new layout
        r.settle()
        assertEquals(listOf("c2"), r.server.link.sent("rendered").map { it.str("id") })
        r.sessions.seen(listOf("c1", "c2"))
        r.sessions.seen(listOf("c1", "c2"))
        r.settle()
        assertEquals(listOf("c2", "c1"), r.server.link.sent("rendered").map { it.str("id") }, "once each")
    }

    @Test
    fun `after RESUME, a card already on screen is reported rendered with no new layout`() {
        val dir = killedWhileRecording(1, "s-6")
        File(dir, Feed.FILE).writeText("""{"type":"card","id":"c1","kind":"comment","text":"A fact"}""" + "\n")
        val r = rig()
        r.sessions.launch()
        r.sessions.visible(true)
        r.sessions.seen(listOf("c1"))            // the left-open session's feed, on screen behind RESUME
        r.settle()
        assertTrue(r.server.links.isEmpty())
        r.sessions.resume()
        r.settle()
        r.server.say("""{"type":"resumed","session_id":"s-6","next_sample":0}""")
        r.server.say("""{"type":"status","ai_out":false}""")
        r.server.say("""{"type":"card","id":"c1","kind":"comment","text":"A fact"}""")   // held, sent again
        r.settle()
        assertEquals(listOf("c1"), r.server.link.sent("rendered").map { it.str("id") })
    }

    @Test
    fun `the programme's version in each status reaches the screen, so the phone fetches a new one (PU5)`() {
        val r = rig()
        r.sessions.launch()
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        r.live("s-pu5")
        assertNull(r.view.schedule, "a status with no `schedule` says none")
        r.server.say("""{"type":"status","ai_out":false,"schedule":"aaaa1111"}""")
        r.settle()
        assertEquals("aaaa1111", r.view.schedule)
        r.server.say("""{"type":"status","ai_out":false,"schedule":"bbbb2222"}""")
        r.settle()
        assertEquals("bbbb2222", r.view.schedule, "a corrected programme, said while the session records")
    }

    @Test
    fun `a refusal handled after End and a new Start leaves the new session's screen alone`() {
        val r = rig()
        r.sessions.launch()
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        r.server.say("""{"type":"error","code":"phone_busy","message":"Your iPhone is recording. End it there first."}""")
        r.sessions.sync()                        // the engine has reported; the main thread has not run it yet
        r.sessions.end()
        assertTrue(r.sessions.start("ws://test/ws", StartParams()))
        r.settle()
        assertEquals(Phase.RECORDING, r.view.phase)
        assertNull(r.view.refused, "the words belong to a session no longer on screen")
    }

    // PX7 -------------------------------------------------------------------------------------------------------------

    @Test
    fun `a rating is one react, then locked, and a side alone goes after 6 s, on a second tap, or at End`() {
        val r = rig()
        r.sessions.launch()
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        r.live("s-7")
        for (c in 1..4) r.server.say("""{"type":"card","id":"c$c","kind":"comment","text":"card $c"}""")
        r.settle()

        r.sessions.rate("c1", "like")
        r.sessions.rate("c1", "excellent")
        r.sessions.rate("c1", "useful")
        r.sessions.rate("c1", "dislike")
        r.sessions.rate("c2", "dislike")
        r.sessions.rate("c2", "dislike")
        r.sessions.rate("c2", "miss")
        r.sessions.rate("c3", "like")
        r.settle()
        assertEquals(listOf("excellent"), reacts(r.server.link, "c1").map { it.str("verdict") })
        assertEquals(listOf("dislike"), reacts(r.server.link, "c2").map { it.str("verdict") })
        assertTrue(reacts(r.server.link, "c3").isEmpty(), "a side waits for its reason")
        r.platform.advance(6_000)
        r.settle()
        assertEquals(listOf("like"), reacts(r.server.link, "c3").map { it.str("verdict") })

        r.sessions.rate("c4", "dislike")
        r.sessions.end()
        r.settle()
        assertEquals(listOf("dislike"), reacts(r.server.link, "c4").map { it.str("verdict") }, "End sends it")
        val refs = r.server.link.sent("react").map { it.str("ref") }
        assertEquals(4, refs.toSet().size)

        r.reconnect("s-7")
        assertEquals(refs.toSet(), r.server.link.sent("react").map { it.str("ref") }.toSet(), "the same refs again")
        assertEquals(4, r.server.link.sent("react").size)
    }

    // PX8 -------------------------------------------------------------------------------------------------------------

    @Test
    fun `a keep and a MORE lost with the link go again, and a proposal that expired while away takes no answer`() {
        val r = rig(now = java.time.OffsetDateTime.parse("2026-12-03T10:00:00.000-08:00").toInstant().toEpochMilli())
        r.sessions.launch()
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        r.live("s-8")
        r.server.say("""{"type":"proposal","id":"p1","text":"Ask her","expires_at":"2026-12-03T10:00:30.000-08:00"}""")
        r.server.say("""{"type":"card","id":"c1","kind":"comment","text":"A fact"}""")
        r.settle()
        r.sessions.answer("p1", true)
        r.sessions.more("c1")
        r.settle()
        val keep = reacts(r.server.link, "p1").single()
        assertEquals("keep", keep.str("verdict"))
        assertEquals(Offer.SENDING, r.item("p1").offer(r.platform.now))
        assertEquals(1, r.server.link.sent("more").size)

        r.reconnect("s-8")
        assertEquals(keep.str("ref"), reacts(r.server.link, "p1").single().str("ref"), "the keep goes again")
        assertEquals(listOf("c1"), r.server.link.sent("more").map { it.str("id") }, "MORE is asked again")
        r.server.say("""{"type":"event","kind":"react","target_id":"p1","verdict":"keep","ref":"${keep.str("ref")}"}""")
        r.server.say("""{"type":"more","id":"c1","text":"Two more sentences."}""")
        r.settle()
        assertEquals(Offer.SENT, r.item("p1").offer(r.platform.now))
        assertEquals("Two more sentences.", r.item("c1").more)

        // A proposal that closes while the link is down: the server replays only open ones.
        r.server.say("""{"type":"proposal","id":"p2","text":"Ask him","expires_at":"2026-12-03T10:00:30.000-08:00"}""")
        r.settle()
        r.platform.advance(31_000)
        r.reconnect("s-8")
        r.sessions.answer("p2", true)
        r.settle()
        assertTrue(r.server.links.none { reacts(it, "p2").isNotEmpty() }, "no SAY IT after its expires_at")
        assertEquals(Offer.EXPIRED, r.item("p2").offer(r.platform.now))
    }

    @Test
    fun `a MORE unanswered when the app was killed is asked again after RESUME, and offered again after 45 s`() {
        val r = rig()
        r.sessions.launch()
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        r.live("s-9")
        r.server.say("""{"type":"card","id":"c1","kind":"fact","text":"A fact"}""")
        r.settle()
        r.sessions.more("c1")
        r.settle()
        r.sessions.close()

        val again = rig(now = r.platform.now + 5_000)
        again.sessions.launch()
        again.settle()
        again.sessions.resume()
        again.settle()
        again.server.say("""{"type":"resumed","session_id":"s-9","next_sample":0}""")
        again.server.say("""{"type":"status","ai_out":false}""")
        again.settle()
        assertEquals(listOf("c1"), again.server.link.sent("more").map { it.str("id") })
        assertTrue(again.item("c1").morePending(again.platform.now))
        again.platform.advance(SessionEngine.MORE_WAIT_MS)
        assertFalse(again.item("c1").morePending(again.platform.now), "never WRITING for good")
        again.sessions.more("c1")
        again.settle()
        assertEquals(2, again.server.link.sent("more").size, "MORE can be asked again")
    }

    // Astra on ce91b927: the tail a tap cuts short --------------------------------------------------------------------

    /** The live recording's microphone, run as `app/Microphone.kt` runs it. */
    private class Mic(val thread: Thread, val reading: CountDownLatch, val waiting: CountDownLatch)

    /**
     * [Capture] on a thread of its own over an input read without blocking ([Capture.fill]), stopped at
     * [Platform.closeInput] as `app/Microphone.kt` stops it ([Capture.stop]). `give(fill, room)` is one try of read
     * `fill` (from 1): the bytes it gives of the `room` left, each `0x11 * fill`. Every wait is 10 s, so only the
     * stop's interrupt ends one.
     */
    private fun Rig.microphone(give: (fill: Int, room: Int) -> Int): Mic {
        val number = platform.input
        val running = AtomicBoolean(true)
        val reading = CountDownLatch(1)
        val waiting = CountDownLatch(1)
        fun pause(@Suppress("UNUSED_PARAMETER") ms: Long): Boolean = try {
            waiting.countDown()
            Thread.sleep(10_000)
            running.get()
        } catch (_: InterruptedException) {
            false
        }
        val input = object : AudioInput {
            // Dated after this recording began: the engine keeps all it is given (no trim at its Start).
            override val openedAt = System.nanoTime() + 1_000_000_000L
            override val silenced = false
            private var fills = 0
            private var given = 0L
            override fun read(buffer: ByteArray): Int {
                fills += 1
                reading.countDown()
                return Capture.fill(buffer, { b, offset, room ->
                    val n = give(fills, room)
                    b.fill((0x11 * fills).toByte(), offset, offset + maxOf(n, 0))
                    given += n / 2
                    n
                }, ::pause)
            }
            override fun stamp() = InputStamp(given, openedAt + given * CaptureClock.NANOS_PER_SAMPLE)
            override fun close() {}
        }
        var opened = false
        val thread = Thread {
            Capture(
                open = { if (opened) null else input.also { opened = true } },
                sink = { pcm, at, earliest -> sessions.audio(number, pcm, at, earliest) },
                report = { _, _ -> },
                running = running::get,
                pause = ::pause,
                nanoClock = { System.nanoTime() + 10_000_000_000L },
            ).run()
        }
        platform.closing = {
            running.set(false)
            Capture.stop(thread)
        }
        thread.isDaemon = true
        thread.start()
        return Mic(thread, reading, waiting)
    }

    /** 0.2 s, then 0.1 s and nothing more yet: [tap] lands 100 ms into the second read, while it waits for the rest. */
    private fun tailCutBy(tap: Rig.() -> Unit): Pair<Rig, File> {
        val r = rig()
        r.sessions.launch()
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        r.live("s-tail")
        val dir = root.listFiles()!!.single { LocalSession.readMeta(it)?.sessionId == "s-tail" }
        val mic = r.microphone { fill, room -> if (fill == 1) room else minOf(room, 3_200) }
        assertTrue(mic.waiting.await(5, TimeUnit.SECONDS), "the second read waits for its rest")
        r.tap()
        r.settle()
        mic.thread.join(2_000)
        r.settle()
        assertFalse(mic.thread.isAlive, "the microphone's loop has left")
        val audio = audioOf(dir)
        assertEquals(6_400 + 3_200, audio.size, "the 100 ms read before the tap is in the file")
        assertTrue(audio.copyOfRange(0, 6_400).all { it == 0x11.toByte() })
        assertTrue(audio.copyOfRange(6_400, audio.size).all { it == 0x22.toByte() })
        return r to dir
    }

    @Test
    fun `End 100 ms into a read keeps the tail read before the tap, ahead of its End`() {
        val (_, dir) = tailCutBy { sessions.end() }
        assertEquals(4_800L, LocalSession.readMeta(dir)!!.endSample, "End is kept after the tail")
    }

    @Test
    fun `Off the record 100 ms into a read keeps the tail read before the tap, ahead of its ai_out`() {
        val (r, _) = tailCutBy { sessions.offRecord(true) }
        assertFalse(r.platform.inputOpen)
        assertEquals(listOf(0L to 3_200, 3_200L to 1_600), r.server.link.frames.toList(), "the tail goes as audio")
        assertEquals("ai_out", r.server.link.order.last { it == "audio" || it == "ai_out" }, "before the tap's ai_out")
    }

    /**
     * End never waits on a stalled input: its loop held in a read that ignores the stop's interrupt, End is kept at
     * once (the close is bounded), and the buffer the read hands over when it comes back goes nowhere.
     */
    @Test
    fun `End with a stalled read keeps End at once, and the buffer it hands over late goes nowhere`() {
        val r = rig()
        r.sessions.launch()
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        r.live("s-stall")
        val dir = root.listFiles()!!.single { LocalSession.readMeta(it)?.sessionId == "s-stall" }
        val release = CountDownLatch(1)
        val mic = r.microphone { _, room ->
            while (true) {
                try {
                    release.await()
                    break
                } catch (_: InterruptedException) {
                    // A read Android holds deaf to the interrupt.
                }
            }
            room
        }
        assertTrue(mic.reading.await(5, TimeUnit.SECONDS), "the loop reads")
        val tappedAt = System.nanoTime()
        r.sessions.end()
        val took = (System.nanoTime() - tappedAt) / 1_000_000
        assertTrue(took < 500, "End returned in $took ms")
        r.settle()
        assertEquals(0L, LocalSession.readMeta(dir)!!.endSample)
        release.countDown()
        mic.thread.join(2_000)
        r.settle()
        assertFalse(mic.thread.isAlive)
        assertEquals(0, audioOf(dir).size, "nothing read across End's close reaches the ended recording")
    }

    // The Pixel's Menu (w17, Atin, Dec 4) ------------------------------------------------------------------------------

    @Test
    fun `NEW CARDS goes as prefs, the talk key holds its tap until a status takes it, and the Transcript and Tech fill`() {
        val r = rig()
        r.sessions.launch()
        r.sessions.setPrefs("more", "fewer")   // as the app does at launch, before any Start
        assertTrue(r.sessions.start("ws://test/ws", StartParams()))
        r.settle()
        r.live("s-m")
        val link = r.server.link
        val prefs = link.sent("prefs").single()
        assertEquals("more" to "fewer", prefs.str("cards") to prefs.str("deep"))
        assertEquals("prefs", link.order.first { it != "start" }, "the first of what the link sends")

        assertTrue(r.sessions.tapTalk())
        r.settle()
        assertEquals(Sessions.TALK, r.view.mode, "TALK MODE · END at once")
        val start = link.sent("mode").single()
        assertEquals(Sessions.TALK, start.str("mode"))
        assertNull(start.str("talk"), "START TALK names no talk")
        // A status made before the tap landed changes nothing while it waits.
        r.server.say("""{"type":"status","ai_out":false,"mode":"casual","talk":null,"mode_at":null}""")
        r.settle()
        assertEquals(Sessions.TALK, r.view.mode)
        r.server.say("""{"type":"status","ai_out":false,"mode":"talk","talk":"t-12","mode_at":"${start.str("at")}"}""")
        r.settle()
        assertEquals("t-12", r.view.talk)
        r.platform.now += 2_000
        assertTrue(r.sessions.tapTalk())
        r.settle()
        val end = link.sent("mode").last()
        assertEquals(Sessions.CASUAL to "t-12", end.str("mode") to end.str("talk"), "END names the talk in force")
        assertEquals(Sessions.CASUAL, r.view.mode)

        r.sessions.setPrefs("normal", "off")
        r.settle()
        assertEquals("off", link.sent("prefs").last().str("deep"), "a change goes at once")

        r.server.say("""{"type":"transcript","text":"one","final":true}""")
        r.server.say("""{"type":"transcript","text":"on","final":false}""")
        r.server.say("""{"type":"transcript","text":"two","final":true}""")
        r.server.say("""{"type":"listener","id":"r1","state":"thinking","trigger":"pause"}""")
        r.server.say("""{"type":"listener","id":"r1","state":"done","outcome":"card","held":null,""" +
                     """"calls":[{"model":"m","usd":0.0012,"latency_s":1.4}],"spend_usd":0.0012}""")
        r.server.say("""{"type":"status","ai_out":false,"spend_usd":0.0012,"mode":"casual","mode_at":"${end.str("at")}"}""")
        r.settle()
        assertEquals(listOf("one", "two"), r.view.lines, "final lines only, oldest first")
        assertEquals(0.0012, r.view.spend)
        assertEquals(listOf("CARD · 1 CALL · 1.4 S · $0.0012"), r.view.requests)
        assertEquals(Sessions.CASUAL, r.view.mode)
    }
}
