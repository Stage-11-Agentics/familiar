package ai.stage11.familiar.protocol

/** What an Opus encoder made of one frame's PCM: its lead-in in 16 kHz samples, and its packets in order. */
class OpusPackets(val skip: Int, val packets: List<ByteArray>)

/**
 * *(w17)* An Opus encoder for the audio frames (mono, 16 kHz, about 24 kbit/s). Each call starts from a fresh encoder,
 * so every frame decodes alone, and feeds enough silence after the samples that the packets cover the samples and the
 * encoder's lead-in. Null when it could not encode: the engine then goes on in PCM. [OpusStalled] when it ran out of
 * time on this frame (a busy phone) or met a passing fault: the engine asks for the same frame again, so the encoder
 * must be ready for it (a platform codec is made afresh). Called on the engine's encoder thread alone, [close] too.
 */
fun interface OpusEncoder {
    fun encode(pcm: ByteArray): OpusPackets?

    /** Lets go of what the encoder holds (a platform codec); called once, when its engine is done with it. */
    fun close() {}
}

/** *(w17)* An encoder that ran out of time on one frame, as against one that cannot encode (PO3). */
class OpusStalled(message: String) : Exception(message)

/**
 * *(w16)* An Opus audio frame (PROTOCOL.md, "Audio frame"; familiar/opus.py on the server): the 8-byte big-endian
 * sample index, then `>IH` (the samples the frame carries and the encoder's lead-in `skip`), then each packet as a
 * 2-byte big-endian length and its bytes. The server decodes the packets, drops the first `skip` samples and keeps
 * the next `samples`; it refuses a frame whose packets do not cover them.
 */
object OpusFrame {
    const val CODEC = "opus"
    const val MAX_SAMPLES = 160_000
    const val MAX_SKIP = 1_600
    const val MAX_PACKET = 1_275 * 3
    const val PACKET_SAMPLES = Frame.SAMPLE_RATE / 50

    /** A backlog goes in frames of up to 1 s (a fresh encoder's lead-in and padding cost 16% at 0.2 s, 5% at 1 s). */
    const val FRAME_SAMPLES = 16_000

    /** The frame for [pcm] (s16le mono 16 kHz) at [firstSample], or null if [encoder] failed or made a frame the
     * server would refuse. Throws [OpusStalled] when the encoder ran out of time. */
    fun encode(firstSample: Long, pcm: ByteArray, encoder: OpusEncoder): ByteArray? {
        val samples = pcm.size / Frame.BYTES_PER_SAMPLE
        require(pcm.size % Frame.BYTES_PER_SAMPLE == 0 && samples in 1..MAX_SAMPLES) {
            "an Opus frame carries 1 to $MAX_SAMPLES whole samples"
        }
        val made = try {
            encoder.encode(pcm)
        } catch (e: OpusStalled) {
            throw e
        } catch (t: Throwable) {
            null
        } ?: return null
        if (made.skip !in 0..MAX_SKIP || made.packets.isEmpty()) return null
        if (made.packets.any { it.isEmpty() || it.size > MAX_PACKET }) return null
        if (made.packets.sumOf { packetSamples(it) } < samples + made.skip) return null
        val size = Frame.HEADER_BYTES + 6 + made.packets.sumOf { 2 + it.size }
        val out = ByteArray(size)
        val header = Frame.encode(firstSample, ByteArray(0))
        System.arraycopy(header, 0, out, 0, Frame.HEADER_BYTES)
        var at = Frame.HEADER_BYTES
        at = putBig(out, at, samples.toLong(), 4)
        at = putBig(out, at, made.skip.toLong(), 2)
        for (packet in made.packets) {
            at = putBig(out, at, packet.size.toLong(), 2)
            System.arraycopy(packet, 0, out, at, packet.size)
            at += packet.size
        }
        return out
    }

    /** The samples (at 16 kHz) one Opus packet decodes to, from its TOC byte (RFC 6716, section 3.1); 0 if malformed. */
    fun packetSamples(packet: ByteArray): Int {
        if (packet.isEmpty()) return 0
        val toc = packet[0].toInt() and 0xFF
        val config = toc ushr 3
        // Each frame's length in 1/400 s (2.5 ms) units.
        val quarterUnits = when {
            config < 12 -> intArrayOf(4, 8, 16, 24)[config % 4]     // SILK: 10, 20, 40, 60 ms
            config < 16 -> intArrayOf(4, 8)[config % 2]             // hybrid: 10, 20 ms
            else -> intArrayOf(1, 2, 4, 8)[config % 4]              // CELT: 2.5, 5, 10, 20 ms
        }
        val frames = when (toc and 0x3) {
            0 -> 1
            1, 2 -> 2
            else -> if (packet.size < 2) 0 else packet[1].toInt() and 0x3F
        }
        return frames * quarterUnits * Frame.SAMPLE_RATE / 400
    }

    /** The samples and lead-in an Opus frame says it carries (tests and logs). */
    fun header(frame: ByteArray): Pair<Int, Int> {
        require(frame.size >= Frame.HEADER_BYTES + 6) { "an Opus frame has a 14-byte header" }
        val samples = getBig(frame, Frame.HEADER_BYTES, 4).toInt()
        val skip = getBig(frame, Frame.HEADER_BYTES + 4, 2).toInt()
        return samples to skip
    }

    /** The packets of an Opus frame, in order (tests). */
    fun packets(frame: ByteArray): List<ByteArray> {
        val out = mutableListOf<ByteArray>()
        var at = Frame.HEADER_BYTES + 6
        while (at < frame.size) {
            val n = getBig(frame, at, 2).toInt()
            require(n > 0 && at + 2 + n <= frame.size) { "a packet's length runs past the frame" }
            out += frame.copyOfRange(at + 2, at + 2 + n)
            at += 2 + n
        }
        return out
    }

    private fun putBig(out: ByteArray, at: Int, value: Long, bytes: Int): Int {
        for (i in 0 until bytes) out[at + i] = (value ushr (8 * (bytes - 1 - i))).toByte()
        return at + bytes
    }

    private fun getBig(data: ByteArray, at: Int, bytes: Int): Long {
        var value = 0L
        for (i in 0 until bytes) value = (value shl 8) or (data[at + i].toLong() and 0xFF)
        return value
    }
}
