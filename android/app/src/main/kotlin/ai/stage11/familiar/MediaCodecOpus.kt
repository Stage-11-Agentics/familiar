package ai.stage11.familiar

import ai.stage11.familiar.protocol.Frame
import ai.stage11.familiar.protocol.OpusEncoder
import ai.stage11.familiar.protocol.OpusFrame
import ai.stage11.familiar.protocol.OpusPackets
import ai.stage11.familiar.protocol.OpusStalled
import android.media.MediaCodec
import android.media.MediaCodecList
import android.media.MediaFormat
import android.util.Log
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale

/**
 * *(w17)* The phone's Opus encoder for the audio frames (OpusFrame, W16's format): Android's own (MediaCodec
 * `audio/opus`, libopus underneath, API 29+), mono 16 kHz at 24 kbit/s in 20 ms packets. Each frame goes through a
 * freshly configured codec, so it decodes alone; the PCM is followed by 20 ms of silence past the samples, so the
 * packets cover the encoder's lead-in after them. The lead-in is the codec's own delay (Android's `AOPUSDLY` or
 * `csd-1`, in nanoseconds), else a non-zero OpusHead pre-skip (48 kHz, RFC 7845), else the last frame's. Runs on the
 * session engine's encoder thread, never the engine's own. A frame with no end of stream within 2 s, or a codec error
 * Android calls transient or recoverable, is a stall ([OpusStalled]: the codec is let go without a `stop()` and made
 * again for the next try), not a failure. Each frame logs its cost
 * (`adb logcat -s FamiliarOpus`): configure and start, encoding, stop, in ms.
 */
class MediaCodecOpus private constructor(private val name: String) : OpusEncoder {
    private var codec: MediaCodec? = null
    private var lastSkip: Int? = null

    override fun encode(pcm: ByteArray): OpusPackets? = try {
        encodeOnce(codec ?: MediaCodec.createByCodecName(name).also { codec = it }, pcm)
    } catch (e: OpusStalled) {
        Log.w(TAG, "Opus frame stalled: ${e.message}")
        close()
        throw e
    } catch (e: MediaCodec.CodecException) {
        close()
        if (e.isTransient || e.isRecoverable) {
            Log.w(TAG, "Opus frame stalled on a passing codec error: $e")
            throw OpusStalled("a passing codec error (${e.diagnosticInfo})")
        }
        Log.w(TAG, "Opus frame not encoded: $e")
        null
    } catch (e: Exception) {
        Log.w(TAG, "Opus frame not encoded: $e")
        close()
        null
    }

    override fun close() {
        codec?.let { runCatching { it.release() } }
        codec = null
    }

    private fun encodeOnce(codec: MediaCodec, pcm: ByteArray): OpusPackets? {
        val began = System.nanoTime()
        codec.configure(format(), null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
        codec.start()
        val started = System.nanoTime()
        var made: OpusPackets? = null
        var stalled = false
        try {
            val samples = pcm.size / Frame.BYTES_PER_SAMPLE
            val packets = (samples + PAD + OpusFrame.PACKET_SAMPLES - 1) / OpusFrame.PACKET_SAMPLES
            val input = pcm.copyOf(packets * OpusFrame.PACKET_SAMPLES * Frame.BYTES_PER_SAMPLE)
            val out = mutableListOf<ByteArray>()
            var skip: Int? = null
            var fed = 0
            var inputDone = false
            val info = MediaCodec.BufferInfo()
            val deadline = System.nanoTime() + DEADLINE_NS
            while (true) {
                if (System.nanoTime() > deadline) {
                    stalled = true
                    throw OpusStalled("no end of stream within ${DEADLINE_NS / 1_000_000} ms")
                }
                if (!inputDone) {
                    val i = codec.dequeueInputBuffer(WAIT_US)
                    if (i >= 0) {
                        val buffer = codec.getInputBuffer(i) ?: return null
                        buffer.clear()
                        val n = minOf(buffer.remaining(), input.size - fed).let { it - it % Frame.BYTES_PER_SAMPLE }
                        buffer.put(input, fed, n)
                        val at = fed / Frame.BYTES_PER_SAMPLE * 1_000_000L / Frame.SAMPLE_RATE
                        fed += n
                        inputDone = fed >= input.size
                        codec.queueInputBuffer(i, 0, n, at, if (inputDone) MediaCodec.BUFFER_FLAG_END_OF_STREAM else 0)
                    }
                }
                val o = codec.dequeueOutputBuffer(info, WAIT_US)
                if (o == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    skip = skip ?: leadIn(codec.outputFormat)
                } else if (o >= 0) {
                    val buffer = codec.getOutputBuffer(o)
                    if (buffer != null && info.size > 0) {
                        buffer.position(info.offset)
                        buffer.limit(info.offset + info.size)
                        val bytes = ByteArray(info.size).also { buffer.get(it) }
                        if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) skip = skip ?: leadIn(bytes)
                        else out += bytes
                    }
                    codec.releaseOutputBuffer(o, false)
                    if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) break
                }
            }
            val lead = skip ?: lastSkip ?: return null
            lastSkip = lead
            made = OpusPackets(lead, out)
            return made
        } finally {
            val stopping = System.nanoTime()
            // A stalled codec is released without a stop (encode() lets it go); one that will not stop is let go too.
            if (!stalled && runCatching { codec.stop() }.isFailure) close()
            made?.let { m ->
                val done = System.nanoTime()
                Log.d(TAG, "frame of ${pcm.size / Frame.BYTES_PER_SAMPLE} samples: ${ms(done - began)} ms (configure " +
                    "and start ${ms(started - began)}, encode ${ms(stopping - started)}, stop ${ms(done - stopping)}), " +
                    "${m.packets.size} packets, ${m.packets.sumOf { it.size }} bytes")
            }
        }
    }

    private fun ms(ns: Long) = String.format(Locale.ROOT, "%.1f", ns / 1_000_000.0)

    private fun format() = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_OPUS, Frame.SAMPLE_RATE, 1).apply {
        setInteger(MediaFormat.KEY_BIT_RATE, BIT_RATE)
        setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, OpusFrame.FRAME_SAMPLES * 2 * Frame.BYTES_PER_SAMPLE)
    }

    companion object {
        private const val TAG = "FamiliarOpus"
        private const val BIT_RATE = 24_000
        /** Silence fed after the samples: more than libopus' lead-in at 16 kHz (104 samples). */
        private const val PAD = OpusFrame.PACKET_SAMPLES
        private const val WAIT_US = 5_000L
        private const val DEADLINE_NS = 2_000_000_000L

        /** The phone's Opus encoder, or null where it has none (its links then ask for PCM). */
        fun create(): MediaCodecOpus? = runCatching {
            val format = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_OPUS, Frame.SAMPLE_RATE, 1)
            format.setInteger(MediaFormat.KEY_BIT_RATE, BIT_RATE)
            MediaCodecList(MediaCodecList.REGULAR_CODECS).findEncoderForFormat(format)?.let(::MediaCodecOpus)
        }.onFailure { Log.w(TAG, "no Opus encoder: $it") }.getOrNull()

        /** The lead-in in 16 kHz samples from the codec's output format: the delay in csd-1, else what csd-0 says. */
        fun leadIn(format: MediaFormat): Int? {
            format.getByteBuffer("csd-1")?.bytes()?.takeIf { it.size >= 8 }?.let {
                return nanosToSamples(ByteBuffer.wrap(it).order(ByteOrder.LITTLE_ENDIAN).long)
            }
            return format.getByteBuffer("csd-0")?.let { leadIn(it.bytes()) }
        }

        /**
         * The lead-in from codec-specific data: Android's marked form (`AOPUSDLY`, its length, then the delay in
         * nanoseconds), else a non-zero OpusHead pre-skip (48 kHz samples; Android's encoder writes 0 there).
         */
        fun leadIn(csd: ByteArray): Int? {
            val dly = indexOf(csd, "AOPUSDLY".toByteArray())
            if (dly >= 0 && csd.size >= dly + 24) {
                return nanosToSamples(ByteBuffer.wrap(csd, dly + 16, 8).order(ByteOrder.LITTLE_ENDIAN).long)
            }
            val head = indexOf(csd, "OpusHead".toByteArray())
            if (head >= 0 && csd.size >= head + 12) {
                val preSkip = (csd[head + 10].toInt() and 0xFF) or ((csd[head + 11].toInt() and 0xFF) shl 8)
                if (preSkip > 0) return (preSkip * Frame.SAMPLE_RATE + 24_000) / 48_000
            }
            return null
        }

        private fun nanosToSamples(ns: Long): Int = ((ns * Frame.SAMPLE_RATE + 500_000_000L) / 1_000_000_000L).toInt()

        private fun ByteBuffer.bytes(): ByteArray = duplicate().let { b -> ByteArray(b.remaining()).also { b.get(it) } }

        private fun indexOf(data: ByteArray, needle: ByteArray): Int {
            outer@ for (i in 0..data.size - needle.size) {
                for (j in needle.indices) if (data[i + j] != needle[j]) continue@outer
                return i
            }
            return -1
        }
    }
}
