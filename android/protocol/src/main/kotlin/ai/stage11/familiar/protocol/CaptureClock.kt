package ai.stage11.familiar.protocol

import kotlin.math.abs

/**
 * When the first sample of each buffer read from one input was heard (System.nanoTime's clock), never later than it
 * was: the engine keeps nothing heard before Back On or before its recording began, so a time that erred late would
 * keep words said off the record.
 *
 * The time a buffer is handed over says nothing of how old it is: the input's thread may be held for any time after a
 * read. Two dates are taken, and the earlier holds:
 * - Frames counted: the frame `n` samples into an input asked to start at `openedAt` was heard no earlier than `n`
 *   samples' time after it, read at the nominal rate less one part in [DRIFT_PART] (an input's clock may run a little
 *   fast of the phone's; dropped frames only make it later), less [OPEN_EARLY_NS] (its first frames may have waited in
 *   the hardware's own buffer). Both are assumptions about the hardware, and a phone may break them.
 * - Android's timestamp, which checks them: its frame `f` heard at `t` puts frame `n` at `t` less `f - n` samples, less
 *   the same drift allowance over that distance and the buffer, less [STAMP_LATE_NS] (`t` is read after the frame was
 *   captured: the driver's position, or the end of the server's read). It can err late (an input left unread keeps its
 *   oldest audio and AudioFlinger's `updateTrackFrameInfo` pairs the last frame kept with the newest heard), never
 *   alone: when it says later than the count, the count holds; when it says earlier (the hardware held more than
 *   [OPEN_EARLY_NS], or the input ran faster than the allowance), it holds. The last timestamp the input gave is used
 *   while it gives none; [Capture] keeps no buffer an input hands over before its first timestamp, but for an input
 *   that gives none in its first second ([Capture.NO_STAMP_SAMPLES]), dated by the count alone after that second.
 *
 * Every sample of the buffer, read at the nominal rate from the time returned, was heard no earlier than that reading.
 * The count drifts early over hours, so Back On opens the input afresh ([Sessions]): what is kept after it is counted
 * from its opening.
 */
class CaptureClock(private val openedAt: Long) {
    /**
     * The buffer of `count` samples that begins `frames` samples into this input, handed over at `now`; `stamp`, the
     * input's newest timestamp, if it gave one. A time the clock has not reached (frames faster than real time:
     * something is wrong) is no time at all: [Long.MIN_VALUE], which the engine never keeps.
     */
    fun heardAt(frames: Long, count: Int, now: Long, stamp: InputStamp? = null): Long {
        if (frames < 0 || count < 0) return Long.MIN_VALUE
        val slack = (frames + count) * NANOS_PER_SAMPLE / DRIFT_PART
        var at = openedAt - OPEN_EARLY_NS + frames * NANOS_PER_SAMPLE - slack
        if (stamp != null && stamp.frame >= 0) {
            val apart = stamp.frame - frames
            val drift = (abs(apart) + count) * NANOS_PER_SAMPLE / DRIFT_PART
            at = minOf(at, stamp.nanos - apart * NANOS_PER_SAMPLE - drift - STAMP_LATE_NS)
        }
        return if (at <= now) at else Long.MIN_VALUE
    }

    companion object {
        /** An input's clock runs fast of the phone's by less than one part in this: ten times a poor crystal's error. */
        const val DRIFT_PART = 1_000L
        /** How long an input's first frames may have been held by the hardware before it was asked to start. */
        const val OPEN_EARLY_NS = 200_000_000L
        /**
         * How long after a frame was captured Android's timestamp may say it was: the driver reads its position, or
         * the server ends its read, after the frame. On the Pixel the count still holds with it (first frame 12 to 79 ms
         * after the ask), so it costs nothing there.
         */
        const val STAMP_LATE_NS = 50_000_000L
        const val NANOS_PER_SAMPLE = 1_000_000_000L / Frame.SAMPLE_RATE
    }
}

/**
 * *(w17, the verifier's item 37 on 8e876044)* The earliest a buffer of one input can have been heard, by Android's
 * timestamps alone, with none of the count's drift: [CaptureClock]'s time drifts early a millisecond for every second
 * the input has been open, so a pause missed offline, mapped by it, cut up to 3.75 s of on-the-record audio after its
 * end an hour in ([LocalSession.ClockRun.early]). Used for that bound only; the trim at Back On keeps [CaptureClock].
 *
 * A timestamp can err late: while an input is left unread, Android pairs the last frame it kept with the newest heard
 * (an overrun). So only an anchor dates: a fresh timestamp the one before it checks (real time moved on by at least
 * [MIN_PROGRESS_NS], the frames by as much, within [JITTER_NS] and the drift allowance, so none were dropped between
 * and neither is an overrun's pairing, and little was left unread at either). A buffer is dated forward from the newest
 * anchor at or before its first frame, never back from one past it: frames dropped after an anchor only make the truth
 * later. With no anchor yet (the input's first reads, or none that check), null: [CaptureClock]'s time holds.
 *
 * *(w17, the verifier's item 45 on c5bddd59)* Two timestamps check each other, not the clock: ones all late by more
 * than the allowance, or numbering frames behind those read, agree with one another and would date every buffer late,
 * which only the span margin then covered (0.15 s said in a pause kept, at 500 ms late). So an anchor must also date the
 * last frame already read no later than now (it was heard before it was read): one that does not is never an anchor,
 * and the input's buffers keep [CaptureClock]'s time, which the count bounds.
 */
class StampAnchors {
    private var last: InputStamp? = null
    private var lastRead = 0L
    private val anchors = ArrayDeque<InputStamp>()

    /**
     * A timestamp the input gave, `read` frames having been read from it by `now` (System.nanoTime's clock, taken after
     * the read). True when it became an anchor.
     */
    fun observe(stamp: InputStamp, read: Long, now: Long): Boolean {
        val before = last
        val beforeRead = lastRead
        if (before != null && stamp.frame == before.frame && stamp.nanos == before.nanos) return false   // the same one
        last = stamp
        lastRead = read
        if (before == null || stamp.frame < 0 || before.frame < 0) return false
        val frames = stamp.frame - before.frame
        val nanos = stamp.nanos - before.nanos
        if (frames <= 0 || nanos < MIN_PROGRESS_NS) return false
        val expected = frames * CaptureClock.NANOS_PER_SAMPLE
        if (abs(nanos - expected) > JITTER_NS + expected / CaptureClock.DRIFT_PART) return false
        if (stamp.frame - read > MAX_UNREAD || before.frame - beforeRead > MAX_UNREAD) return false
        if (dated(stamp, read - 1) > now) return false   // it dates a frame already read after now: late
        anchors.addLast(stamp)
        while (anchors.size > KEPT) anchors.removeFirst()
        return true
    }

    /** The earliest frame `frame` can have been heard (System.nanoTime's clock), or null with no anchor at or before it. */
    fun heardAt(frame: Long): Long? = anchors.lastOrNull { it.frame <= frame }?.let { dated(it, frame) }

    /** The earliest [anchor] says `frame` can have been heard: its time less the allowance, and the drift's over the gap. */
    private fun dated(anchor: InputStamp, frame: Long): Long {
        val apart = frame - anchor.frame
        return anchor.nanos - CaptureClock.STAMP_LATE_NS - JITTER_NS + apart * CaptureClock.NANOS_PER_SAMPLE -
            apart * CaptureClock.NANOS_PER_SAMPLE / CaptureClock.DRIFT_PART
    }

    companion object {
        /** Two timestamps closer than this prove nothing of the frames between them. */
        const val MIN_PROGRESS_NS = 50_000_000L
        /** How far two good timestamps may disagree with the frames between them (and how much earlier one may be). */
        const val JITTER_NS = 10_000_000L
        /** Frames left unread at a timestamp that can still check it: well under the input's buffer (a second). */
        const val MAX_UNREAD = 6_400L
        private const val KEPT = 4
    }
}
