package ai.stage11.familiar.protocol

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import java.nio.file.Files
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong
import kotlin.math.sqrt
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** *(w17)* Opus frames in W16's format, and the engine choosing Opus or PCM by the server's answer. */
class OpusTest {
    @Test
    fun `an Opus frame decodes as the server decodes it to its own samples, in place`() {
        val pcm = ConcentusOpus.tone(3_200)
        val frame = OpusFrame.encode(48_000, pcm, ConcentusOpus())!!
        assertEquals(48_000L, Frame.firstSample(frame))
        val (samples, skip) = OpusFrame.header(frame)
        assertEquals(3_200, samples)
        assertTrue(skip in 1..OpusFrame.MAX_SKIP)
        assertTrue(frame.size < pcm.size / 4, "an Opus frame of 0.2 s is ${frame.size} bytes")
        val back = ConcentusOpus.unpack(frame)
        // Lossy, but in place: the decoded tone lines up with the input at lag 0, not a few samples off.
        val input = ShortArray(3_200) { ((pcm[2 * it].toInt() and 0xFF) or (pcm[2 * it + 1].toInt() shl 8)).toShort() }
        val atZero = correlation(input, back, 0)
        for (lag in listOf(-20, -10, -5, 5, 10, 20)) assertTrue(atZero > correlation(input, back, lag), "lag $lag")
        assertTrue(atZero > 0.9, "correlation $atZero")
    }

    @Test
    fun `a packet's samples come from its TOC byte`() {
        assertEquals(320, OpusFrame.packetSamples(byteArrayOf((9 shl 3).toByte())))          // SILK WB 20 ms
        assertEquals(640, OpusFrame.packetSamples(byteArrayOf(((9 shl 3) or 1).toByte())))   // two of them
        assertEquals(40, OpusFrame.packetSamples(byteArrayOf((16 shl 3).toByte())))          // CELT 2.5 ms
        assertEquals(960, OpusFrame.packetSamples(byteArrayOf(((31 shl 3) or 3).toByte(), 3))) // three CELT 20 ms
        assertEquals(0, OpusFrame.packetSamples(ByteArray(0)))
    }

    @Test
    fun `a frame the server would refuse is never made`() {
        val pcm = ConcentusOpus.tone(3_200)
        assertNull(OpusFrame.encode(0, pcm) { null })
        assertNull(OpusFrame.encode(0, pcm) { error("the codec died") })
        val made = ConcentusOpus().encode(pcm)
        assertNull(OpusFrame.encode(0, pcm) { OpusPackets(made.skip, made.packets.dropLast(2)) }, "too few packets")
        assertNull(OpusFrame.encode(0, pcm) { OpusPackets(OpusFrame.MAX_SKIP + 1, made.packets) }, "lead-in too long")
    }

    private class Link : ai.stage11.familiar.protocol.Link {
        val texts = CopyOnWriteArrayList<JsonObject>()
        val frames = CopyOnWriteArrayList<ByteArray>()
        /** What went, in order: a frame as `first+samples`, a message as its type. */
        val order = CopyOnWriteArrayList<String>()
        override fun send(text: String): Boolean {
            val msg = Json.parseToJsonElement(text) as JsonObject
            texts += msg
            order += msg.str("type")!!
            return true
        }
        override fun send(bytes: ByteArray): Boolean {
            frames += bytes
            order += "${Frame.firstSample(bytes)}+${OpusFrame.header(bytes).first}"
            return true
        }
        override val queuedBytes = 0L
        override fun close() {}
    }

    private class Server : Transport {
        val links = CopyOnWriteArrayList<Pair<Link, LinkEvents>>()
        private val opened = LinkedBlockingQueue<Int>()
        override fun open(url: String, events: LinkEvents): ai.stage11.familiar.protocol.Link =
            Link().also { links += it to events; opened.put(links.size) }
        val link get() = links.last().first
        fun say(json: String) = links.last().second.text(json)
        fun drop() = links.last().second.closed("dropped")

        /** Waits for the phone to open its [n]th link (the retry after a dropped one), not for a clock. */
        fun awaitLink(n: Int) {
            while (links.size < n) assertTrue(opened.poll(5, TimeUnit.SECONDS) != null, "no link $n within 5 s")
        }
    }

    /** Concentus behind a gate: each frame, once begun, waits for [go], so a test acts while it encodes. */
    private class Gated : OpusEncoder {
        private val permits = Semaphore(0)
        val begun = LinkedBlockingQueue<Int>()
        /** Lets [n] frames finish, begun or to come. */
        fun go(n: Int = 1_000) = permits.release(n)
        override fun encode(pcm: ByteArray): OpusPackets {
            begun.put(pcm.size / 2)
            permits.tryAcquire(10, TimeUnit.SECONDS)
            return ConcentusOpus().encode(pcm)
        }
    }

    private fun engine(
        encoder: OpusEncoder?,
        gates: MutableCollection<Boolean> = CopyOnWriteArrayList(),
        nano: () -> Long = System::nanoTime,
    ): Triple<SessionEngine, Server, MutableList<String>> {
        val store = LocalSession.create(Files.createTempDirectory("familiar-opus").toFile(), "ws://test/ws", StartParams())
        val server = Server()
        val codecs = CopyOnWriteArrayList<String>()
        val engine = SessionEngine(store, server, object : EngineListener {
            override fun codec(name: String) { codecs += name }
            override fun gate(offRecord: Boolean) { gates += offRecord }
        }, opus = encoder, nanoClock = nano)
        engine.begin()
        engine.sync()
        return Triple(engine, server, codecs)
    }

    @Test
    fun `a link answered opus sends Opus frames of up to 1 s, and the file and sample indexes stay PCM`() {
        val (engine, server, codecs) = engine(ConcentusOpus())
        assertEquals("opus", server.link.texts.single().str("codec"))
        engine.audio(ConcentusOpus.tone(24_000), System.nanoTime())   // 1.5 s waiting: a backlog
        server.say("""{"type":"started","session_id":"s-1","next_sample":0,"codec":"opus"}""")
        server.say("""{"type":"status"}""")
        engine.sync()
        assertEquals(listOf("opus"), codecs.toList())
        val sent = server.link.frames.map { Frame.firstSample(it) to OpusFrame.header(it).first }
        assertEquals(listOf(0L to 16_000, 16_000L to 8_000), sent)
        server.say("""{"type":"need","from_sample":8000}""")          // a resend starts anywhere: its own encoder
        engine.audio(ConcentusOpus.tone(3_200, from = 24_000), System.nanoTime())
        engine.sync()
        val again = server.link.frames.drop(2).map { Frame.firstSample(it) to OpusFrame.header(it).first }
        assertEquals(listOf(8_000L to 16_000, 24_000L to 3_200), again)
        assertTrue(ConcentusOpus.unpack(server.link.frames.last()).size == 3_200)
        engine.close()
    }

    @Test
    fun `a server that answers pcm, or nothing, gets PCM, and without an encoder nothing asks for Opus`() {
        val (engine, server, codecs) = engine(ConcentusOpus())
        engine.audio(ByteArray(3_200 * 2), System.nanoTime())
        server.say("""{"type":"started","session_id":"s-2","next_sample":0}""")
        server.say("""{"type":"status"}""")
        engine.sync()
        assertEquals(listOf("pcm"), codecs.toList())
        assertEquals(8 + 6_400, server.link.frames.single().size)
        engine.close()

        val (plain, plainServer, _) = engine(null)
        assertNull(plainServer.link.texts.single().str("codec"))
        plain.close()
    }

    @Test
    fun `a frame that will not encode ends Opus, the link drops and the next one asks for PCM`() {
        val (engine, server, _) = engine(OpusEncoder { null })
        engine.audio(ByteArray(3_200 * 2), System.nanoTime())
        server.say("""{"type":"started","session_id":"s-3","next_sample":0,"codec":"opus"}""")
        server.say("""{"type":"status"}""")
        engine.sync()
        assertTrue(server.link.frames.isEmpty())
        server.awaitLink(2)
        engine.sync()
        assertEquals(2, server.links.size)
        val hello = server.link.texts.single()
        assertEquals("resume", hello.str("type"))
        assertNull(hello.str("codec"))
        server.say("""{"type":"resumed","session_id":"s-3","next_sample":0}""")
        server.say("""{"type":"status"}""")
        engine.sync()
        assertEquals(8 + 6_400, server.link.frames.single().size)
        engine.close()
    }

    @Test
    fun `a backlog encodes off the engine's thread, and a tap and the input's audio are taken while a frame encodes`() {
        val gated = Gated()
        val gates = LinkedBlockingQueue<Boolean>()
        val (engine, server, _) = engine(gated, gates)
        engine.audio(ConcentusOpus.tone(16_000), System.nanoTime())   // 1 s recorded while the link was down
        server.say("""{"type":"started","session_id":"s-4","next_sample":0,"codec":"opus"}""")
        server.say("""{"type":"status"}""")
        assertEquals(16_000, gated.begun.poll(5, TimeUnit.SECONDS), "the first frame is being encoded")
        // While it encodes: 0.2 s more from the input, then OFF THE RECORD. Both are taken now, not after the frame.
        engine.audio(ConcentusOpus.tone(3_200, from = 16_000), System.nanoTime())
        engine.offRecord(true)
        assertEquals(true, gates.poll(2, TimeUnit.SECONDS), "the tap is shown while the frame is still encoding")
        assertTrue(server.link.frames.isEmpty())
        gated.go()
        engine.sync()
        // In the file's order: the audio before the tap, every sample of it, then the tap.
        assertEquals(listOf("start", "0+16000", "16000+3200", "ai_out"), server.link.order.toList())
        engine.close()
    }

    @Test
    fun `a frame the file was cut under while it encoded is never sent, and the cut file's frame goes instead`() {
        val gated = Gated()
        val (engine, server, _) = engine(gated)
        engine.audio(ConcentusOpus.tone(16_000), System.nanoTime())
        server.say("""{"type":"started","session_id":"s-5","next_sample":0,"codec":"opus"}""")
        server.say("""{"type":"status"}""")
        assertEquals(16_000, gated.begun.poll(5, TimeUnit.SECONDS))
        // A viewer paused at sample 8000: the server discarded what came after it, and so does the phone.
        server.say("""{"type":"event","kind":"ai_out","samples":8000}""")
        gated.go()
        engine.sync()
        assertEquals(listOf("0+8000"), server.link.frames.map { "${Frame.firstSample(it)}+${OpusFrame.header(it).first}" })
        engine.close()
    }

    @Test
    fun `a frame in flight when the server asks from elsewhere, or its link drops, is never sent`() {
        val gated = Gated()
        val (engine, server, _) = engine(gated)
        engine.audio(ConcentusOpus.tone(32_000), System.nanoTime())
        server.say("""{"type":"started","session_id":"s-7","next_sample":0,"codec":"opus"}""")
        server.say("""{"type":"status"}""")
        assertEquals(16_000, gated.begun.poll(5, TimeUnit.SECONDS))   // 0 to 16000
        gated.go(1)
        assertEquals(16_000, gated.begun.poll(5, TimeUnit.SECONDS))   // 0 went; 16000 to 32000 in flight
        server.say("""{"type":"need","from_sample":8000}""")
        gated.go(1)                                                   // lands after the cursor moved: made again
        assertEquals(16_000, gated.begun.poll(5, TimeUnit.SECONDS))   // 8000 to 24000 in flight
        val first = server.link
        server.drop()
        gated.go()                                                    // lands after its link went
        server.awaitLink(2)
        engine.sync()
        assertEquals(listOf("start", "0+16000"), first.order.toList())
        server.say("""{"type":"resumed","session_id":"s-7","next_sample":8000,"codec":"opus"}""")
        server.say("""{"type":"status"}""")
        engine.sync()
        assertEquals(listOf("resume", "8000+16000", "24000+8000"), server.link.order.toList())
        engine.close()
    }

    @Test
    fun `a frame that runs out of time is made again on the same link, and Opus goes on`() {
        val calls = AtomicInteger()
        val (engine, server, codecs) = engine(object : OpusEncoder {
            override fun encode(pcm: ByteArray): OpusPackets {
                if (calls.getAndIncrement() == 0) throw OpusStalled("a busy phone")
                return ConcentusOpus().encode(pcm)
            }
        })
        engine.audio(ConcentusOpus.tone(3_200), System.nanoTime())
        server.say("""{"type":"started","session_id":"s-6","next_sample":0,"codec":"opus"}""")
        server.say("""{"type":"status"}""")
        engine.sync()
        assertEquals(1, server.links.size, "a stall keeps the link")
        assertEquals(listOf(0L to 3_200), server.link.frames.map { Frame.firstSample(it) to OpusFrame.header(it).first })
        assertEquals(listOf("opus"), codecs.toList())
        engine.close()
    }

    @Test
    fun `stalls that keep coming end Opus, and an encoder that never answers is let go, PCM from the next link`() {
        val stalling = engine(OpusEncoder { throw OpusStalled("a busy phone") })
        stalling.first.audio(ByteArray(3_200 * 2), System.nanoTime())
        stalling.second.say("""{"type":"started","session_id":"s-8","next_sample":0,"codec":"opus"}""")
        stalling.second.say("""{"type":"status"}""")
        stalling.second.awaitLink(2)
        stalling.first.sync()
        assertNull(stalling.second.link.texts.single().str("codec"), "${SessionEngine.MAX_STALLS} stalls: the next link asks for PCM")
        stalling.first.close()

        val clock = AtomicLong(0)
        val hung = Gated()
        val (engine, server, _) = engine(hung, nano = clock::get)
        engine.audio(ByteArray(3_200 * 2), clock.get())
        server.say("""{"type":"started","session_id":"s-9","next_sample":0,"codec":"opus"}""")
        server.say("""{"type":"status"}""")
        assertEquals(3_200, hung.begun.poll(5, TimeUnit.SECONDS))     // and it never comes back
        clock.addAndGet(SessionEngine.ENCODER_LIMIT_NS + 1)           // the next tick lets it go
        server.awaitLink(2)
        engine.sync()                                                 // its hello has gone
        assertNull(server.link.texts.single().str("codec"))
        server.say("""{"type":"resumed","session_id":"s-9","next_sample":0}""")
        server.say("""{"type":"status"}""")
        engine.sync()
        assertEquals(8 + 6_400, server.link.frames.single().size, "the audio went as PCM, not held by the encoder")
        hung.go()
        engine.close()
    }

    private fun correlation(a: ShortArray, b: ShortArray, lag: Int): Double {
        var ab = 0.0; var aa = 0.0; var bb = 0.0
        for (i in 200 until a.size - 200) {
            val x = a[i].toDouble(); val y = b[i + lag].toDouble()
            ab += x * y; aa += x * x; bb += y * y
        }
        return ab / sqrt(aa * bb)
    }
}
