package ai.stage11.familiar.protocol

/** Whether the microphone is giving us the room: RECORDING on screen, or NOT HEARING with why. */
enum class Hearing { CLOSED, HEARING, NOT_HEARING }

/** Android's timestamp of an input (`AudioRecord.getTimestamp`, monotonic): its frame [frame] was heard at [nanos]. */
data class InputStamp(val frame: Long, val nanos: Long)

/** One opened input as [Capture] reads it: Android's `AudioRecord` in `app/Microphone.kt`, a scripted one in the tests. */
interface AudioInput {
    /** When it was asked to start (System.nanoTime's clock), taken before it started. */
    val openedAt: Long
    /** A call or another app has the input now (Android's recording callback). */
    val silenced: Boolean
    /** Blocks for up to `buffer.size` bytes: how many it read, 0 for none, negative when the input failed. */
    fun read(buffer: ByteArray): Int
    /** Android's newest timestamp for the input, or null when it gives none now. */
    fun stamp(): InputStamp?
    /** Stops and releases it. */
    fun close()
}

/**
 * The microphone's loop, on its own thread (`app/Microphone.kt` gives it the input and the thread): PCM s16le mono 16
 * kHz in 0.2 s chunks to [sink], each with a time its first sample was not heard before ([CaptureClock]); none an input
 * hands over before its first timestamp is kept, and a second of nothing kept is NOT HEARING ([NO_STAMP_SAMPLES]). The
 * buffer read as [running] turns false (a read
 * the stop cut short included) is handed over, and nothing is read after it ([stop]). When the input fails or will not
 * open (a call, another app, the privacy switch, a dead input) it says NOT HEARING with why and opens it again until it
 * hears (after 1, 2, 4, then every 5 s); two seconds of exact zeros is NOT HEARING too (W16 Cellular's lesson: an
 * iPhone sat silent 13 minutes still saying RECORDING). CLOSED once it stops.
 */
class Capture(
    private val open: () -> AudioInput?,
    /** A buffer, the time its first sample was not heard before ([CaptureClock]), and its earliest ([StampAnchors]). */
    private val sink: (ByteArray, Long, Long) -> Unit,
    private val report: (Hearing, String?) -> Unit,
    private val running: () -> Boolean,
    /** Waits this many ms: false when it was stopped meanwhile. */
    private val pause: (Long) -> Boolean,
    private val nanoClock: () -> Long = System::nanoTime,
    private val log: (String) -> Unit = {},
) {
    fun run() {
        var failures = 0
        while (running()) {
            val input = open()
            if (input == null) {
                report(Hearing.NOT_HEARING, "the microphone would not open")
                failures += 1
                if (!pause(minOf(500L shl minOf(failures, 4), 5_000L))) break
                continue
            }
            failures = 0
            try {
                read(input)
            } finally {
                input.close()
            }
            if (running() && !pause(500)) break
        }
        report(Hearing.CLOSED, null)
    }

    /** Reads until the input fails or recording stops; says HEARING or NOT HEARING each time that changes. */
    private fun read(input: AudioInput) {
        val chunk = ByteArray(Frame.SAMPLES_PER_FRAME * Frame.BYTES_PER_SAMPLE)
        val clock = CaptureClock(input.openedAt)
        var frames = 0L   // read from this input since it opened
        var stamp: InputStamp? = null   // Android's newest timestamp of it: checks the count's date ([CaptureClock])
        var dated = false                // kept from here: it gave a timestamp
        var unkept = 0L                  // samples in a row no time could be put on: kept nowhere
        var told = false                 // the timestamp beating the count by over 0.5 s, logged once per input
        val anchors = StampAnchors()     // (w17, item 37) its checked timestamps: the earliest, with no drift
        var anchored = false             // logged once per input
        var zeroSamples = 0L
        var shown: Hearing? = null
        var shownWhy: String? = null
        while (running()) {
            val n = input.read(chunk)
            if (n < 0) {
                report(Hearing.NOT_HEARING, "the microphone stopped (error $n); reopening")
                return
            }
            if (n == 0) continue
            val count = n / Frame.BYTES_PER_SAMPLE
            val fresh = input.stamp()
            stamp = fresh ?: stamp
            val now = nanoClock()
            if (fresh != null && anchors.observe(fresh, frames + count, now) && !anchored) {
                anchored = true
                log("microphone: its timestamps check one another; a missed pause is mapped by them, with no drift")
            }
            // No buffer before the input's first timestamp is kept: audio the hardware held from before it opened comes
            // first, and only the timestamp can say how much. *(w17, Astra on f6fc0bb8, 3)* One that never gives one
            // keeps nothing (the count alone rested on the hardware holding under a second, which a phone may break).
            val stamped = stamp != null && stamp.frame >= 0   // one CaptureClock can date by
            if (!dated && stamped) {
                dated = true
                logFirst(input.openedAt, stamp!!, frames)
            } else if (!dated && frames == 0L) {
                log("microphone: no timestamp at the first read; nothing is kept until it gives one")
            }
            val heard = if (dated) clock.heardAt(frames, count, now, stamp) else Long.MIN_VALUE
            val counted = clock.heardAt(frames, count, now)
            if (!told && heard != Long.MIN_VALUE && counted != Long.MIN_VALUE && counted - heard > STAMP_BEATS_NS) {
                told = true
                log("microphone: Android's timestamp dates frame $frames ${(counted - heard) / 1_000_000} ms before " +
                    "the count: what is said just after Back On or Start is trimmed by that much")
            }
            // (w17, Astra on ce91b927) A buffer read before the stop was seen, a read the stop cut short included, was
            // said before the tap (End, Off): handed over, and nothing is read after it. The stop waits for this
            // hand-over ([stop]), so it reaches the recording ahead of the tap.
            // (w17, item 37) The earliest it can have been heard, for a pause learned of later: by a checked timestamp
            // when there is one (never late, and no drift), else the same time.
            val earliest = if (heard == Long.MIN_VALUE) heard else anchors.heardAt(frames) ?: heard
            sink(chunk.copyOf(n), heard, earliest)
            if (!running()) return
            frames += count
            zeroSamples = if (allZero(chunk, n)) zeroSamples + count else 0
            // (w17, Astra on f6fc0bb8, 3; the verifier's probe L4) A second handed over with nothing kept is never
            // HEARING: the room is not being recorded, and the screen says so, with why.
            unkept = if (heard == Long.MIN_VALUE) unkept + count else 0
            if (unkept >= NO_STAMP_SAMPLES && unkept - count < NO_STAMP_SAMPLES) {
                log("microphone: nothing kept for ${unkept * 1_000 / Frame.SAMPLE_RATE} ms (" +
                    (if (dated) "no time can be put on its audio" else "it gives no timestamp") + "): NOT HEARING")
            }
            val why = when {
                input.silenced -> "a call or another app has the microphone"
                zeroSamples >= SILENT_SAMPLES -> "the microphone gives only silence (is it switched off?)"
                unkept >= NO_STAMP_SAMPLES && !dated -> "the microphone gives no timestamp, so nothing is kept"
                unkept >= NO_STAMP_SAMPLES -> "the microphone's audio has no time that can be trusted, so nothing is kept"
                else -> null
            }
            val hearing = if (why == null) Hearing.HEARING else Hearing.NOT_HEARING
            if (hearing != shown || why != shownWhy) {
                shown = hearing
                shownWhy = why
                report(hearing, why)
            }
        }
    }

    /**
     * For diagnosis (`adb logcat -s Familiar`): when Android's first timestamp of the input says its first frame was
     * heard, against when it was asked to start, and how much was read before it (not kept). Earlier than the allowance
     * ([CaptureClock.OPEN_EARLY_NS]) is a phone whose buffers the timestamp dates, not the count.
     */
    private fun logFirst(openedAt: Long, stamp: InputStamp, before: Long) {
        val first = stamp.nanos - stamp.frame * CaptureClock.NANOS_PER_SAMPLE
        log("microphone: first frame heard ${(first - openedAt) / 1_000_000} ms after the input was " +
            "asked to start (allowance -${CaptureClock.OPEN_EARLY_NS / 1_000_000} ms)" +
            if (before > 0) "; the ${before * 1_000 / Frame.SAMPLE_RATE} ms read before its first timestamp not kept"
            else "")
    }

    companion object {
        /** Two seconds of exact zeros is not a quiet room: the input is muted or taken. */
        const val SILENT_SAMPLES = 2L * Frame.SAMPLE_RATE
        /** The timestamp dating a buffer this much before the count is logged: audio lost after each tap, not a leak. */
        const val STAMP_BEATS_NS = 500_000_000L
        /**
         * *(w17, Astra on f6fc0bb8, 3; the verifier's recommended default)* An input that hands over this much (a
         * second) with nothing kept, no timestamp yet or no time it can be given, says NOT HEARING with why: nothing is
         * recorded, and the screen never says HEARING meanwhile. It is read on, and kept from its first timestamp. The
         * Pixel 9 Pro gives one from its first read.
         */
        const val NO_STAMP_SAMPLES = 1L * Frame.SAMPLE_RATE
        /** The shortest wait between tries of a read that has not filled its buffer ([fill]). */
        const val FILL_WAIT_MS = 5L
        /** The longest a stop waits for the loop's last hand-over ([stop]): End or Off never waits longer on it. */
        const val STOP_WAIT_MS = 50L

        /**
         * Stops the loop on [thread], its `running` already false (`app/Microphone.kt`'s stop): its wait ends at this
         * interrupt ([fill]'s, or between opens), and this waits up to [STOP_WAIT_MS] for it to leave, so the buffer it
         * read before the stop has reached the recording when this returns, ahead of the tap that stopped it
         * ([Sessions.end], Off the record). A loop held past the bound (a read deaf to the interrupt) is left to finish
         * alone: what it hands over late goes nowhere, its recording ended or off the record by then.
         */
        fun stop(thread: Thread) {
            thread.interrupt()
            if (thread === Thread.currentThread()) return
            try {
                thread.join(STOP_WAIT_MS)
            } catch (_: InterruptedException) {
                Thread.currentThread().interrupt()
            }
        }

        /**
         * Fills [buffer] from an input read without blocking ([readNow]: the bytes it put in the buffer at an offset, 0
         * for none ready, negative when it failed), waiting [pause] between tries for about the time still missing.
         * Returns the whole buffer; what it has when [pause] says recording stopped (which [Capture] hands over, said
         * before the stop) or the input failed after a part; the input's error when it failed before any. Android's
         * blocking read waits until audio comes, so a stop while an input stalls held it, unreleased, for as long as
         * none came: this one leaves at the next wait, which the Pixel's stop interrupts (`app/Microphone.kt`).
         */
        fun fill(buffer: ByteArray, readNow: (ByteArray, Int, Int) -> Int, pause: (Long) -> Boolean): Int {
            var filled = 0
            while (filled < buffer.size) {
                val n = readNow(buffer, filled, buffer.size - filled)
                if (n < 0) return if (filled > 0) filled else n
                filled += n
                if (filled == buffer.size) break
                val missing = (buffer.size - filled) / Frame.BYTES_PER_SAMPLE * CaptureClock.NANOS_PER_SAMPLE
                if (!pause(maxOf((missing + 999_999) / 1_000_000, FILL_WAIT_MS))) break
            }
            return filled
        }

        private fun allZero(chunk: ByteArray, n: Int): Boolean {
            for (i in 0 until n) if (chunk[i].toInt() != 0) return false
            return true
        }
    }
}
