package ai.stage11.familiar.protocol

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import java.nio.file.Files
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** Review of w17/pixel-opus at a056d215: two properties the change should hold. */
class ReviewTest {
    private class Link : ai.stage11.familiar.protocol.Link {
        val texts = CopyOnWriteArrayList<JsonObject>()
        val frames = CopyOnWriteArrayList<ByteArray>()
        override fun send(text: String): Boolean { texts += Json.parseToJsonElement(text) as JsonObject; return true }
        override fun send(bytes: ByteArray): Boolean { frames += bytes; return true }
        override val queuedBytes = 0L
        override fun close() {}
    }

    private class Server : Transport {
        val links = CopyOnWriteArrayList<Pair<Link, LinkEvents>>()
        val opened = java.util.concurrent.LinkedBlockingQueue<Int>()
        override fun open(url: String, events: LinkEvents): ai.stage11.familiar.protocol.Link =
            Link().also { links += it to events; opened.put(links.size) }
        val link get() = links.last().first
        fun say(json: String) = links.last().second.text(json)
    }

    /** Packets a server-side check accepts by count (SILK WB 20 ms, one frame each), after [costMs] of work. */
    private class Stub(val costMs: Long) : OpusEncoder {
        val calls = AtomicInteger()
        override fun encode(pcm: ByteArray): OpusPackets {
            calls.incrementAndGet()
            if (costMs > 0) Thread.sleep(costMs)
            val n = (pcm.size / 2 + 104 + 319) / 320
            return OpusPackets(104, List(n) { byteArrayOf((9 shl 3).toByte(), 0) })
        }
    }

    @Test
    fun `R1 an Opus frame the server refuses (error audio true) ends Opus, and the next link asks for PCM`() {
        val store = LocalSession.create(Files.createTempDirectory("familiar-r1").toFile(), "ws://test/ws", StartParams())
        val server = Server()
        val encoder = Stub(0)
        val engine = SessionEngine(store, server, object : EngineListener {}, opus = encoder)
        engine.begin(); engine.sync()
        engine.audio(ByteArray(3_200 * 2), System.nanoTime())
        server.say("""{"type":"started","session_id":"s-r1","next_sample":0,"codec":"opus"}""")
        server.say("""{"type":"status"}""")
        engine.sync()
        assertEquals(1, server.link.frames.size)
        // The server's answer to a frame it cannot read (familiar/server.py on_audio), then, as the next frame starts
        // past what it holds, `need`. Ten rounds of it.
        repeat(10) {
            server.say("""{"type":"error","code":"bad_message","message":"an Opus packet did not decode (-4)","audio":true}""")
            engine.audio(ByteArray(3_200 * 2), System.nanoTime())
            engine.sync()
            if (server.links.size == 1) server.say("""{"type":"need","from_sample":0}""")
            engine.sync()
        }
        // The retry's link, waited for as it opens (none comes if the refused link was kept).
        while (server.links.size < 2 && server.opened.poll(2, TimeUnit.SECONDS) != null) Unit
        engine.sync()
        println("R1: links ${server.links.size}, Opus frames sent on link 1: ${server.links.first().first.frames.size}, " +
            "of them starting at sample 0: ${server.links.first().first.frames.count { Frame.firstSample(it) == 0L }}, " +
            "encoder calls ${encoder.calls.get()}, acked ${store.meta.samplesAcked}")
        assertEquals(2, server.links.size, "the refused link is dropped for a new one")
        assertNull(server.link.texts.first().str("codec"), "the new link asks for PCM")
        engine.close()
    }

    private fun tapDelay(encoder: OpusEncoder?, seconds: Int): Triple<Long, Int, Int> {
        val store = LocalSession.create(Files.createTempDirectory("familiar-r2").toFile(), "ws://test/ws", StartParams())
        val server = Server()
        val gated = CountDownLatch(1)
        val framesAtGate = AtomicInteger(-1)
        val engine = SessionEngine(store, server, object : EngineListener {
            override fun gate(offRecord: Boolean) { framesAtGate.set(server.link.frames.size); gated.countDown() }
        }, opus = encoder)
        engine.begin(); engine.sync()
        engine.audio(ByteArray(seconds * 16_000 * 2), System.nanoTime())   // recorded while the link was down
        engine.sync()
        val codec = if (encoder != null) ""","codec":"opus"""" else ""
        server.say("""{"type":"started","session_id":"s-r2","next_sample":0$codec}""")
        server.say("""{"type":"status"}""")                    // the link is live: the backlog goes
        Thread.sleep(50)
        val tapped = System.nanoTime()
        engine.offRecord(true)                                 // he taps OFF THE RECORD
        assertTrue(gated.await(120, TimeUnit.SECONDS))
        val ms = (System.nanoTime() - tapped) / 1_000_000
        val result = Triple(ms, framesAtGate.get(), server.link.frames.size)
        engine.close()
        return result
    }

    @Test
    fun `R2 a tap is taken while a backlog goes out, Opus as PCM`() {
        val (pcmMs, pcmAt, _) = tapDelay(null, 120)
        println("R2: PCM, 120 s backlog: OFF THE RECORD shown ${pcmMs} ms after the tap ($pcmAt frames sent by then)")
        for (cost in listOf(20L, 50L)) {
            val stub = Stub(cost)
            val (ms, at, _) = tapDelay(stub, 120)
            println("R2: Opus at $cost ms a frame, 120 s backlog: OFF THE RECORD shown ${ms} ms after the tap " +
                "($at frames sent by then, ${stub.calls.get()} encoded in one pass)")
            assertTrue(ms < 500, "the tap waited $ms ms behind the backlog's encoding")
        }
    }
}
