package ai.stage11.familiar.protocol

import io.github.jaredmdobson.concentus.OpusApplication
import io.github.jaredmdobson.concentus.OpusDecoder
import io.github.jaredmdobson.concentus.OpusEncoder as Concentus

/** The tests' Opus encoder: Concentus (libopus in Java), as the phone's encoder is asked to behave. */
class ConcentusOpus : OpusEncoder {
    override fun encode(pcm: ByteArray): OpusPackets {
        val encoder = Concentus(Frame.SAMPLE_RATE, 1, OpusApplication.OPUS_APPLICATION_VOIP)
        encoder.setBitrate(24_000)
        val skip = encoder.lookahead
        val samples = pcm.size / 2
        val packets = (samples + skip + OpusFrame.PACKET_SAMPLES - 1) / OpusFrame.PACKET_SAMPLES
        val input = ShortArray(packets * OpusFrame.PACKET_SAMPLES)
        for (i in 0 until samples) input[i] = ((pcm[2 * i].toInt() and 0xFF) or (pcm[2 * i + 1].toInt() shl 8)).toShort()
        val out = ByteArray(OpusFrame.MAX_PACKET)
        return OpusPackets(skip, List(packets) { p ->
            val n = encoder.encode(input, p * OpusFrame.PACKET_SAMPLES, OpusFrame.PACKET_SAMPLES, out, 0, out.size)
            out.copyOf(n)
        })
    }

    companion object {
        /** The frame's PCM as the server's `opus.unpack` makes it: decoded, its first `skip` samples dropped. */
        fun unpack(frame: ByteArray): ShortArray {
            val (samples, skip) = OpusFrame.header(frame)
            val decoder = OpusDecoder(Frame.SAMPLE_RATE, 1)
            val out = ArrayList<Short>()
            val buf = ShortArray(Frame.SAMPLE_RATE * 120 / 1000)
            for (packet in OpusFrame.packets(frame)) {
                val k = decoder.decode(packet, 0, packet.size, buf, 0, buf.size, false)
                for (i in 0 until k) out += buf[i]
                if (out.size >= skip + samples) break
            }
            check(out.size >= skip + samples) { "decoded ${out.size} samples, under ${skip + samples}" }
            return ShortArray(samples) { out[skip + it] }
        }

        /** [samples] of a 440 Hz tone, s16le. */
        fun tone(samples: Int, from: Int = 0): ByteArray {
            val pcm = ByteArray(samples * 2)
            for (i in 0 until samples) {
                val v = (8_000 * Math.sin(2 * Math.PI * 440 * (from + i) / Frame.SAMPLE_RATE)).toInt()
                pcm[2 * i] = v.toByte()
                pcm[2 * i + 1] = (v shr 8).toByte()
            }
            return pcm
        }
    }
}
