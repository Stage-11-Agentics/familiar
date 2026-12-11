package ai.stage11.familiar.protocol

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.jupiter.api.Assumptions.assumeTrue
import java.nio.file.Files
import java.util.concurrent.CountDownLatch
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

/**
 * The Kotlin engine against the real Familiar server (`familiar serve` with the e2e harness's fake model and scripted
 * speech, started by android/tools/e2e.sh): audio in, a transcript line and a card out; a typed line kept until the
 * proposal that answers its ref, a rating until its `react` event, Say it until `speak`, off the record and back on;
 * then End and `stopped`.
 * Skipped unless `-PfamiliarE2eWs=<ws url>` names the server. *(w17)* With `-PfamiliarE2eCodec=opus` the engine asks
 * for Opus (the Concentus encoder standing in for the phone's) and the server (W16's, FAMILIAR_OPUS on) must answer
 * `opus`: every sample still acked, and a fraction of PCM's bytes on the wire.
 */
class EndToEndTest {
    @Test
    fun `audio from the engine brings back a transcript line and a card, and End stops the session`() {
        val ws = System.getProperty("familiar.e2e.ws").orEmpty()
        assumeTrue(ws.isNotEmpty(), "no server named (-PfamiliarE2eWs)")
        val began = System.nanoTime()
        val messages = LinkedBlockingQueue<Pair<String, JsonObject>>()
        val done = CountDownLatch(1)
        val root = Files.createTempDirectory("familiar-e2e").toFile()
        val store = LocalSession.create(root, ws, StartParams(input = "e2e"))
        val gates = LinkedBlockingQueue<Boolean>()
        val opus = System.getProperty("familiar.e2e.codec") == OpusFrame.CODEC
        val codecs = LinkedBlockingQueue<String>()
        val transport = CountingTransport(OkHttpTransport())
        val engine = SessionEngine(store, transport, object : EngineListener {
            override fun message(type: String, msg: JsonObject) { messages += type to msg }
            override fun finished() = done.countDown()
            override fun gate(offRecord: Boolean) { gates += offRecord }
            override fun codec(name: String) { codecs += name }
        }, Phone("e2e-pixel", "Pixel"), opus = if (opus) ConcentusOpus() else null)
        engine.begin()

        // 20 s of a signal, faster than real time, as the phone sends a backlog; the script's lines fall due on it.
        val chunk = ByteArray(Frame.SAMPLES_PER_FRAME * 2)
        repeat(100) { i ->
            for (s in 0 until Frame.SAMPLES_PER_FRAME) {
                val v = ((i * Frame.SAMPLES_PER_FRAME + s) % 400 - 200) * 40
                chunk[2 * s] = v.toByte()
                chunk[2 * s + 1] = (v shr 8).toByte()
            }
            engine.audio(chunk.copyOf(), System.nanoTime())
        }

        val lines = mutableListOf<String>()
        var card: JsonObject? = null
        val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(40)
        while (card == null && System.nanoTime() < deadline) {
            val (type, msg) = messages.poll(1, TimeUnit.SECONDS) ?: continue
            when (type) {
                "transcript" -> if (msg.bool("final") == true) lines += msg.str("text")!!
                "card" -> card = msg
            }
        }
        println("e2e: lines=${lines.size} first=\"${lines.firstOrNull()}\" card=${card?.str("kind")}:\"${card?.str("text")}\"")
        assertTrue(lines.isNotEmpty(), "no transcript line came back")
        val shown = card ?: error("no card came back within 40 s")
        assertEquals("comment", shown.str("kind"))
        engine.rendered(shown.str("id")!!)

        fun waitFor(what: String, match: (String, JsonObject) -> Boolean): JsonObject {
            val until = System.nanoTime() + TimeUnit.SECONDS.toNanos(40)
            while (System.nanoTime() < until) {
                val (type, msg) = messages.poll(1, TimeUnit.SECONDS) ?: continue
                if (match(type, msg)) return msg
            }
            error("no $what within 40 s")
        }

        // A typed line, kept until the proposal that answers it carries its ref.
        engine.sendKept("qe2e", buildJsonObject { put("type", "say"); put("text", "what should I say to her?"); put("ref", "qe2e") })
        val proposal = waitFor("proposal for the typed line") { type, msg -> type == "proposal" && msg.str("ref") == "qe2e" }
        val pid = proposal.str("id")!!
        // A rating, kept until its `react` event.
        engine.sendKept("re2e", buildJsonObject {
            put("type", "react"); put("id", shown.str("id")!!); put("verdict", "like"); put("via", "phone"); put("ref", "re2e")
        })
        waitFor("react event") { type, msg -> type == "event" && msg.str("kind") == "react" && msg.str("ref") == "re2e" }
        // Say it: the accept brings `speak`; the phone says when it was spoken.
        engine.send(buildJsonObject { put("type", "react"); put("id", pid); put("verdict", "keep"); put("via", "phone") })
        waitFor("speak") { type, msg -> type == "speak" && msg.str("id") == pid }
        engine.send(buildJsonObject {
            put("type", "spoken"); put("id", pid); put("started_at", LocalSession.now()); put("ended_at", LocalSession.now())
        })
        waitFor("spoken event") { type, msg -> type == "event" && msg.str("kind") == "spoken" }
        // Off the record and back on, each confirmed by the server's event.
        engine.offRecord(true)
        waitFor("ai_out event") { type, msg -> type == "event" && msg.str("kind") == "ai_out" }
        engine.offRecord(false)
        waitFor("ai_in event") { type, msg -> type == "event" && msg.str("kind") == "ai_in" }
        assertEquals(listOf(true, false), gates.toList())
        engine.sync()
        assertEquals("[]", java.io.File(store.dir, Kept.FILE).readText(), "everything kept was settled")
        println("e2e: typed line -> proposal $pid, rating recorded, said, off the record and back")

        engine.end()
        assertTrue(done.await(30, TimeUnit.SECONDS), "no `stopped` within 30 s of End")
        engine.sync()
        assertTrue(store.stopped)
        assertEquals(store.samplesWritten, store.meta.samplesAcked)
        assertEquals(320_000L, store.samplesWritten)
        val pcmBytes = store.samplesWritten * 2
        println("e2e: codec ${codecs.toSet()}, audio on the wire ${transport.audioBytes.get()} bytes " +
            "(${100 * transport.audioBytes.get() / pcmBytes}% of PCM's $pcmBytes)")
        if (opus) {
            assertEquals(setOf(OpusFrame.CODEC), codecs.toSet(), "every link went in Opus")
            assertTrue(transport.audioBytes.get() < pcmBytes / 4, "Opus is a fraction of PCM")
        }
        println("e2e: session ${store.meta.sessionId} stopped, ${store.meta.samplesAcked} samples acked, " +
            "${(System.nanoTime() - began) / 1_000_000} ms")
        engine.close()
    }
}

/** Counts the audio bytes a transport's links send. */
class CountingTransport(private val inner: Transport) : Transport {
    val audioBytes = java.util.concurrent.atomic.AtomicLong()
    override fun open(url: String, events: LinkEvents): Link {
        val link = inner.open(url, events)
        return object : Link by link {
            override fun send(bytes: ByteArray): Boolean = link.send(bytes).also { if (it) audioBytes.addAndGet(bytes.size.toLong()) }
        }
    }
}
