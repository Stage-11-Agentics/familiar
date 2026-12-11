package ai.stage11.familiar.protocol

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.jupiter.api.Assumptions.assumeTrue
import java.io.File
import java.nio.file.Files
import java.util.concurrent.CountDownLatch
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotEquals
import kotlin.test.assertNotNull
import kotlin.test.assertTrue

/**
 * *(w15)* The organisers' two rules, the engine against the real server with W15 Rules (`familiar serve` started by
 * android/tools/fake_server.py `--no-ais-every 1`: a speaker asks for no AIs at the end of every 21 s round):
 * the day's badges reach the server as its `badge` event; the transcript's request comes back as `no_ais_ask`; STAY is
 * logged as `no_ais_stay` with what the phone had recorded at his tap; a second request is held by the server through
 * a relaunch and replayed, the same event, on resume; LEAVE tapped offline after another relaunch is kept on disk and
 * reaches the server as `ai_out` with reason `no_ais`; nothing is stored while out; back on with `ai_in`; then End.
 * Skipped unless `-PfamiliarE2eWs=<ws url>` names such a server and `-PfamiliarE2eNoAis=1` says it scripts the request
 * (android/tools/e2e-remote with FAMILIAR_E2E_NO_AIS=1; main has W15 Rules since 49b8af66).
 */
class RulesEndToEndTest {
    private val messages = LinkedBlockingQueue<Pair<String, JsonObject>>()

    private class Opened(val engine: SessionEngine, val store: LocalSession, val done: CountDownLatch)

    private fun open(store: LocalSession): Opened {
        val done = CountDownLatch(1)
        val engine = SessionEngine(store, OkHttpTransport(), object : EngineListener {
            override fun message(type: String, msg: JsonObject) { messages += type to msg }
            override fun finished() = done.countDown()
        }, Phone("e2e-pixel", "Pixel"))
        return Opened(engine, store, done)
    }

    /** The process dies: the engine stops with no End; the recording stays on disk as it was. */
    private fun die(o: Opened): LocalSession {
        o.engine.close()
        val until = System.nanoTime() + TimeUnit.SECONDS.toNanos(5)
        while (!o.engine.isClosed && System.nanoTime() < until) Thread.sleep(10)
        messages.clear()
        return LocalSession.open(o.store.dir) ?: error("the recording did not survive")
    }

    private fun waitFor(what: String, seconds: Long = 40, match: (String, JsonObject) -> Boolean): JsonObject {
        val until = System.nanoTime() + TimeUnit.SECONDS.toNanos(seconds)
        while (System.nanoTime() < until) {
            val (type, msg) = messages.poll(1, TimeUnit.SECONDS) ?: continue
            if (match(type, msg)) return msg
        }
        error("no $what within $seconds s")
    }

    private fun event(kind: String) = { type: String, msg: JsonObject -> type == "event" && msg.str("kind") == kind }

    private var sent = 0

    private fun hear(engine: SessionEngine, seconds: Int) {
        val chunk = ByteArray(Frame.SAMPLES_PER_FRAME * 2)
        repeat(seconds * Frame.SAMPLE_RATE / Frame.SAMPLES_PER_FRAME) {
            for (s in 0 until Frame.SAMPLES_PER_FRAME) {
                val v = ((sent + s) % 400 - 200) * 40
                chunk[2 * s] = v.toByte()
                chunk[2 * s + 1] = (v shr 8).toByte()
            }
            sent += Frame.SAMPLES_PER_FRAME
            engine.audio(chunk.copyOf(), System.nanoTime())
        }
    }

    @Test
    fun `the badges, STAY, a held ask through a relaunch, an offline LEAVE kept across another, all as the server reads them`() {
        val ws = System.getProperty("familiar.e2e.ws").orEmpty()
        assumeTrue(ws.isNotEmpty() && System.getProperty("familiar.e2e.noais") == "1",
                   "no server scripting a request named (-PfamiliarE2eWs, -PfamiliarE2eNoAis=1)")
        val began = System.nanoTime()
        val root = Files.createTempDirectory("familiar-rules-e2e").toFile()
        var o = open(LocalSession.create(root, ws, StartParams(input = "e2e")))
        o.engine.begin()

        // The day's first Start: both badges showing, kept until the server's event says so.
        o.engine.sendBadge(true)
        val badge = waitFor("badge event", match = event("badge"))
        assertEquals(true, badge.bool("shown"))
        assertEquals(listOf("gregorovich", "phosphor"), badge.array("agents")!!.map { (it as JsonPrimitive).content })

        // Round one's last line is a speaker's request: the transcript hears it, and the server asks the phone.
        hear(o.engine, 20)
        val first = NoAIsAsk.from(waitFor("the first no_ais_ask", match = event("no_ais_ask")), LocalSession.now())!!
        println("e2e rules: ask ${first.eventId} by ${first.by}: \"${first.heard}\" at ${first.at}")
        assertEquals("server", first.by)
        assertTrue(first.heard.orEmpty().contains("no ais"), "the words heard: ${first.heard}")
        assertNotNull(LocalSession.millis(first.at))

        // STAY: logged with what the phone had recorded at his tap; nothing else changes.
        o.engine.sync()
        val atTap = o.store.samplesWritten
        o.engine.sendStay(first.fields())
        val stay = waitFor("no_ais_stay event", match = event("no_ais_stay"))
        assertEquals("server", stay.str("by"))
        assertEquals(LocalSession.millis(first.at), LocalSession.millis(stay.str("requested_at")))
        assertEquals(atTap, stay.long("samples"), "the event says where his tap was")

        // Round two's request is a new one. Unanswered, the process dies: the server holds the ask and gives the
        // same event again to the phone that resumes.
        hear(o.engine, 21)
        val second = NoAIsAsk.from(waitFor("the second no_ais_ask", match = event("no_ais_ask")), LocalSession.now())!!
        assertNotEquals(first.eventId, second.eventId)
        o = open(die(o))
        o.engine.begin()
        val replay = waitFor("the held ask replayed on resume") { type, msg ->
            event("no_ais_ask")(type, msg) && msg.str("id") == second.eventId
        }
        assertEquals(LocalSession.millis(second.at), LocalSession.millis(replay.str("requested_at")))

        // It dies again; offline after the relaunch he taps LEAVE (the card is in the feed on disk). The tap is kept
        // in the recording's folder, and the next launch's link takes it to the server with its reason.
        o = open(die(o))
        val leave = second.copy(answer = AskAnswer.LEFT, answeredAt = LocalSession.now()).leave
        o.engine.offRecord(true, leave)
        o = open(die(o))
        assertEquals(leave, o.store.meta.noAis, "the reason was on disk before any link")
        o.engine.begin()
        var echo: JsonObject? = null
        var statusOut = false
        waitFor("ai_out event and a status out for no AIs") { type, msg ->
            if (event("ai_out")(type, msg)) echo = msg
            if (type == "status" && msg.str("ai_out_reason") == "no_ais") statusOut = true
            echo != null && statusOut
        }
        val out = echo!!
        assertEquals("no_ais", out.str("reason"))
        assertEquals("server", out.str("by"))
        assertEquals(LocalSession.millis(second.at), LocalSession.millis(out.str("requested_at")))
        o.engine.sync()
        assertEquals(leave, o.store.meta.noAis, "the echo (no talk on this schedule) leaves his reason as it was")

        // Out: what the input hands over is never stored, so never sent.
        val before = o.store.samplesWritten
        hear(o.engine, 2)
        o.engine.sync()
        assertEquals(before, o.store.samplesWritten)

        // Back on: his tap only, `ai_in`; the reason goes with it.
        o.engine.offRecord(false)
        waitFor("ai_in event", match = event("ai_in"))
        o.engine.sync()
        assertEquals(null, o.store.meta.noAis)
        assertEquals("[]", File(o.store.dir, Kept.FILE).readText(), "everything kept was settled")

        o.engine.end()
        assertTrue(o.done.await(30, TimeUnit.SECONDS), "no `stopped` within 30 s of End")
        o.engine.sync()
        assertEquals(o.store.samplesWritten, o.store.meta.samplesAcked)
        println("e2e rules: session ${o.store.meta.sessionId} stopped, ${(System.nanoTime() - began) / 1_000_000} ms")
        o.engine.close()
    }
}
