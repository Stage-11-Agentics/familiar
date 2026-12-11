package ai.stage11.familiar.protocol

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import java.nio.file.Files
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicLong
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** The Merge Captain's verification of w17/pixel-opus at 049905e6 (verify-049905e6.md): V4, its should-fix. */
class VerifyTest {
    /** Concentus behind a gate: a frame, once begun, waits for [go]. */
    private class Gated : OpusEncoder {
        private val permits = Semaphore(0)
        val begun = LinkedBlockingQueue<Int>()
        fun go(n: Int = 1_000) = permits.release(n)
        override fun encode(pcm: ByteArray): OpusPackets {
            begun.put(pcm.size / 2)
            permits.tryAcquire(20, TimeUnit.SECONDS)
            return ConcentusOpus().encode(pcm)
        }
    }

    private class Recorded : Link {
        val texts = CopyOnWriteArrayList<JsonObject>()
        val frames = CopyOnWriteArrayList<ByteArray>()
        override fun send(text: String): Boolean { texts += Json.parseToJsonElement(text) as JsonObject; return true }
        override fun send(bytes: ByteArray): Boolean { frames += bytes; return true }
        override val queuedBytes = 0L
        override fun close() {}
    }

    private class Server : Transport {
        val links = CopyOnWriteArrayList<Pair<Recorded, LinkEvents>>()
        private val opened = LinkedBlockingQueue<Int>()
        override fun open(url: String, events: LinkEvents): Link =
            Recorded().also { links += it to events; opened.put(links.size) }
        val link get() = links.last().first
        fun say(json: String) = links.last().second.text(json)
        fun drop() = links.last().second.closed("wifi gone")
        fun awaitLink(n: Int) {
            while (links.size < n) assertTrue(opened.poll(5, TimeUnit.SECONDS) != null, "no link $n within 5 s")
        }
        fun awaitHello(): JsonObject {
            val deadline = System.nanoTime() + 5_000_000_000L
            while (link.texts.isEmpty() && System.nanoTime() < deadline) Thread.sleep(5)
            return link.texts.first()
        }
    }

    /**
     * A hung encoder let go (6 s) while a new link's hello, which asked for `codec` `opus`, waits for its answer: the
     * server answers `opus` and reads every frame on that link as Opus. No PCM may go on it (each would be refused, and
     * End could never finish there): the link is dropped, and the next one asks for PCM.
     */
    @Test
    fun `V4 a hung encoder let go while a hello waits sends no PCM on a link the server answered opus`() {
        val nano = AtomicLong(0)
        val ticks = AtomicLong(0)   // the tick reads the wall clock each round while a hello waits for its answer
        val hung = Gated()
        val codecs = CopyOnWriteArrayList<String>()
        val store = LocalSession.create(Files.createTempDirectory("familiar-v4").toFile(), "ws://test/ws", StartParams())
        val server = Server()
        val engine = SessionEngine(store, server, object : EngineListener {
            override fun codec(name: String) { codecs += name }
        }, opus = hung, clock = { ticks.incrementAndGet(); System.currentTimeMillis() }, nanoClock = nano::get)
        engine.begin(); engine.sync()
        engine.audio(ByteArray(3_200 * 2), nano.get())
        server.say("""{"type":"started","session_id":"s-v4","next_sample":0,"codec":"opus"}""")
        server.say("""{"type":"status"}""")
        assertEquals(3_200, hung.begun.poll(5, TimeUnit.SECONDS))     // it hangs
        server.drop()                                                 // and the link drops meanwhile
        server.awaitLink(2)
        assertEquals("opus", server.awaitHello().str("codec"), "link 2 asked for Opus while the encoder was held")
        nano.addAndGet(SessionEngine.ENCODER_LIMIT_NS + 1)            // the tick lets the hung encoder go
        val before = ticks.get()      // the second tick counted from here began after the clock moved
        val until = System.nanoTime() + 5_000_000_000L
        while (ticks.get() < before + 2 && System.nanoTime() < until) Thread.sleep(5)
        assertTrue(ticks.get() >= before + 2, "a whole tick ran after the encoder's time ran out")
        val second = server.link
        server.say("""{"type":"resumed","session_id":"s-v4","next_sample":0,"codec":"opus"}""")   // a slow answer
        server.say("""{"type":"status"}""")
        engine.sync()
        assertTrue(second.frames.isEmpty(), "PCM frames on a link the server reads as Opus: ${second.frames.map { it.size }}")
        server.awaitLink(3)
        engine.sync()
        assertNull(server.awaitHello().str("codec"), "the next link asks for PCM")
        server.say("""{"type":"resumed","session_id":"s-v4","next_sample":0}""")
        server.say("""{"type":"status"}""")
        engine.sync()
        assertEquals(8 + 6_400, server.link.frames.single().size, "the audio went as PCM on the PCM link")
        assertEquals(listOf("opus", "pcm"), codecs.toList())
        hung.go()
        engine.close()
    }
}
