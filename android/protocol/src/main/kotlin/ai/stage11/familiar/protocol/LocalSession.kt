package ai.stage11.familiar.protocol

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.UUID
import kotlin.math.abs

/** What a `start` names, as the iPhone sends it (ios/Familiar/SessionEngine.swift `connect`). */
data class StartParams(
    val realm: String = "personal",
    val agent: String = "gregorovich",
    val mode: String = "casual",
    val input: String = "builtin",
    val energy: Boolean = true,
)

/**
 * The phone's own copy of one session: `<root>/rec-<start_id>/audio.pcm` (s16le mono 16 kHz) beside `session.json`.
 * Local first: the recording begins at Start, before the server has named it; every chunk is on disk (fsync) before
 * any of it is sent. Used only on the engine's thread.
 */
class LocalSession private constructor(val dir: File, meta: Meta) {
    data class Meta(
        val startId: String,
        val server: String,
        val params: StartParams,
        val beganAt: String,
        val sessionId: String? = null,
        val samplesAcked: Long = 0,
        val endSample: Long? = null,
        val endedAt: String? = null,
        val stoppedAt: String? = null,
        /** Off the record: no audio is taken until back on (PROTOCOL.md: the session's stream holds none of it). */
        val offRecord: Boolean = false,
        /** *(w15)* Off the record because a speaker asked for no AIs (null on the record, or off by his own tap). */
        val noAis: NoAIsLeave? = null,
        /** Stopped by the server's own `stopped` (it holds the session whole), not by `unknown_session` or a refusal. */
        val serverStopped: Boolean = false,
        /**
         * *(w17)* The recording's wall clock, in sample order: each run's first sample and when it was recorded; the
         * samples after it, up to the next run, follow at the sample rate. A chunk off that pace by more than
         * [CLOCK_TOLERANCE_MS] starts a new run. Audio before the first run (an app before w17 kept none) has no clock.
         */
        val clock: List<ClockRun> = emptyList(),
        /** *(w17)* Spans leaving the file and not yet gone (see [remove]): nothing at or past the first goes out. */
        val removing: Removal? = null,
        /**
         * *(w17)* Removals finished so far, and the last one: `kept.json` counts the ones its barriers moved with, so a
         * kill between the two files (or one finished at an open) is caught up by the next engine, never twice.
         */
        val removals: Int = 0,
        val lastRemoval: Removal? = null,
        /**
         * *(w17, Astra on f6fc0bb8, 4)* An engine has run this recording: false only for a Start's own, until its
         * engine is made. A RESUME (a process killed after Start) is never its Start: a refusal there keeps the audio.
         * A file written before this field reads as true.
         */
        val begun: Boolean = true,
    )

    /**
     * *(w17)* Sample [sample] was recorded at [at] (ms since 1970). *(Astra on f6fc0bb8, 1)* [at] is when the input
     * handed the audio over, less its length: never early, but late by as long as the input's thread was held. Any of
     * the run's samples may have been heard up to [early] ms before the run's pace says (by [CaptureClock]'s time, which
     * is never late), in steps of [EARLY_STEP_MS]: a pause's end reaches that much further into the run ([samples]).
     */
    data class ClockRun(val sample: Long, val at: Long, val early: Long = 0)

    /** *(w17)* An off-the-record span in wall time, ms since 1970 ([to] null: still off). */
    data class WallSpan(val from: Long, val to: Long?)

    /** *(w17)* Samples `[from, to)` of the file. */
    data class Span(val from: Long, val to: Long)

    /**
     * *(w17)* Spans leaving the file, in order and apart. [staged]: the file may already be cut (the file without them
     * is written in full beside the old one, `audio.pcm.next`, and only the rename is left; or a cut at the end is being
     * truncated), and [size] is its length in samples once cut: an open after a kill tells which file it has by that.
     */
    data class Removal(val spans: List<Span>, val staged: Boolean = false, val size: Long? = null) {
        /** Where a sample index of the file before the removal falls after it. */
        fun moved(sample: Long): Long {
            var removed = 0L
            for (span in spans) {
                if (sample <= span.from) break
                if (sample < span.to) return span.from - removed
                removed += span.to - span.from
            }
            return sample - removed
        }
    }

    /** *(w17)* What [remove] did. */
    sealed class Outcome {
        /** Nothing to remove. */
        object None : Outcome()
        /** Removed: every sample index past a span moved as [removal] says. */
        class Removed(val removal: Removal) : Outcome()
        /** Kept on disk and not yet done (a write failed): the old file is whole; [retryRemoval] finishes it. */
        object Pending : Outcome()
    }

    var meta: Meta = meta
        private set

    private val audio = File(dir, AUDIO)
    private var out: FileOutputStream
    private var reader: RandomAccessFile
    private var dirty = false
    /** *(w17)* A finished removal's metadata could not be saved: saved before anything more is appended. */
    private var unsaved = false

    var samplesWritten: Long
        private set

    init {
        RandomAccessFile(audio, "rw").use { raf ->
            // A process killed mid-write may leave half a sample: whole samples only.
            if (raf.length() % Frame.BYTES_PER_SAMPLE != 0L) raf.setLength(raf.length() - raf.length() % 2)
        }
        out = FileOutputStream(audio, true)
        reader = RandomAccessFile(audio, "r")
        samplesWritten = audio.length() / Frame.BYTES_PER_SAMPLE
        if (meta.samplesAcked > samplesWritten) this.meta = meta.copy(samplesAcked = samplesWritten)
        // (w17) A removal a kill interrupted once its file may have changed: a staged file is renamed into place (or
        // already was), before anything is appended. One not staged is the engine's to write again (never here, on the
        // main thread): the old file stays whole, and nothing past it goes out until it is done.
        if (this.meta.removing?.staged == true) finishRemoval()
    }

    /** *(w17)* An engine has taken this recording up ([Meta.begun]): from now on it is never a fresh Start. */
    fun markBegun() {
        if (meta.begun) return
        meta = meta.copy(begun = true)
        save()
    }

    /** True until the server's `started` names the session. */
    val pending: Boolean get() = meta.sessionId == null
    val ending: Boolean get() = meta.endSample != null
    val stopped: Boolean get() = meta.stoppedAt != null

    /**
     * Appends samples whose first was recorded at `at` (ms since 1970; by default, now less their length) and flushes
     * them to disk before anything is sent. *(w17)* The chunk's time is kept first: a kill between the two leaves a run
     * with no samples (the next chunk replaces it), never samples dated by the run before them. `earliest`: the
     * earliest its first sample can have been heard (never later than `at`; by default `at`).
     */
    fun append(pcm: ByteArray, offset: Int = 0, length: Int = pcm.size, at: Long? = null, earliest: Long? = null) {
        val whole = length - length % Frame.BYTES_PER_SAMPLE
        if (whole <= 0) return
        val samples = (whole / Frame.BYTES_PER_SAMPLE).toLong()
        if (unsaved) save()   // throws, and nothing is appended, while the file and its metadata could disagree
        val time = at ?: (System.currentTimeMillis() - samples * 1_000 / Frame.SAMPLE_RATE)
        keepTime(samplesWritten, time, minOf(earliest ?: time, time))
        out.write(pcm, offset, whole)
        out.fd.sync()
        samplesWritten += samples
    }

    /**
     * *(w17)* Notes the chunk starting at `sample` as recorded at `at`, and heard no earlier than `earliest`: a new run
     * unless the last one's pace has it. A run's [ClockRun.early] grows to cover each chunk it takes (saved a step at a
     * time).
     */
    private fun keepTime(sample: Long, at: Long, earliest: Long) {
        val last = meta.clock.lastOrNull()
        if (last != null && last.sample <= sample && abs(timeOf(last, sample) - at) <= CLOCK_TOLERANCE_MS) {
            val early = stepped(timeOf(last, sample) - earliest)
            if (early <= last.early) return
            meta = meta.copy(clock = meta.clock.dropLast(1) + last.copy(early = early))
            save()
            return
        }
        meta = meta.copy(clock = meta.clock.filter { it.sample < sample } + ClockRun(sample, at, stepped(at - earliest)))
        save()
    }

    /**
     * *(w17)* The samples recorded inside `span`, widened by [SPAN_MARGIN_MS] at both ends, by the recording's clock, in
     * order (not yet clamped to what the server holds: [remove] does that). Audio with no clock (written before its
     * first run, by an app before w17's) is dated by two bounds: no earlier than the recording began plus its own place
     * in the file, no later than the first run's time (or the file's last write) less what follows it. Whatever could
     * fall inside the span by those bounds goes: a little too much private audio removed, none sent.
     */
    fun samples(during: WallSpan): List<Span> {
        val from = during.from.let { if (it == Long.MIN_VALUE) it else it - SPAN_MARGIN_MS }
        val to = during.to?.plus(SPAN_MARGIN_MS)
        val found = mutableListOf<Span>()
        val runs = meta.clock.filter { it.sample < samplesWritten }
        val clocked = runs.firstOrNull()?.sample ?: samplesWritten
        if (clocked > 0) {
            val began = millis(meta.beganAt)
            val latest = runs.firstOrNull()?.at ?: audio.lastModified().takeIf { it > 0 }
            val lo = if (latest == null || from == Long.MIN_VALUE) 0 else clocked - (latest - from) * SAMPLES_PER_MS
            val hi = if (to == null || began == null) clocked else (to - began) * SAMPLES_PER_MS + 1
            val span = Span(lo.coerceIn(0, clocked), hi.coerceIn(0, clocked))
            if (span.from < span.to) found += span
        }
        for ((i, run) in runs.withIndex()) {
            val end = runs.getOrNull(i + 1)?.sample ?: samplesWritten
            val lo = if (from == Long.MIN_VALUE) run.sample else run.sample + (from - run.at) * SAMPLES_PER_MS
            // (Astra on f6fc0bb8, 1) A sample handed over late is dated late: it may have been heard up to the run's
            // `early` before, so a pause's end reaches that much further. Too much removed, never a sample said in it.
            val hi = if (to == null) end else run.sample + (to + run.early - run.at) * SAMPLES_PER_MS + 1
            val span = Span(lo.coerceIn(run.sample, end), hi.coerceIn(run.sample, end))
            if (span.from < span.to) found += span
        }
        return found
    }

    /** *(w17)* Samples of the file with no clock: written before its first run. */
    val unclocked: Long get() = meta.clock.firstOrNull()?.sample?.coerceAtMost(samplesWritten) ?: samplesWritten

    /** *(w17)* The first sample of a removal still pending: nothing at or past it goes out until it is done. */
    val pendingRemovalFrom: Long? get() = meta.removing?.spans?.firstOrNull()?.from

    /**
     * *(w17)* Off-the-record spans leave the file at once, and what follows each moves up, End with it; never a sample
     * the server acked. The removal is saved first, then the file is written aside and renamed over the old one, so it
     * is always whole: the old recording or the new. A write that fails leaves the old file and the removal pending on
     * disk; [retryRemoval] (or the next open) finishes it, and nothing past it may be sent meanwhile.
     */
    fun remove(spans: List<Span>): Outcome {
        // A staged one left by an exception (its file may be cut already): finished first, alone. `spans` were read
        // against the file before it, so they move with it and wait, pending, for the next try; nothing past them goes.
        if (meta.removing?.staged == true) {
            val first = retryRemoval()
            if (first is Outcome.Removed) {
                pend(spans.map { Span(first.removal.moved(it.from), first.removal.moved(it.to)) })
            } else if (meta.removing?.staged == false) {
                pend(spans)
            }
            return first
        }
        if (!pend(spans)) return Outcome.None
        return retryRemoval()
    }

    /** Notes `spans` (never below what the server acked) with any removal pending, on disk first; false if none. */
    private fun pend(spans: List<Span>): Boolean {
        val floor = meta.samplesAcked
        val asked = spans.mapNotNull { span ->
            val from = maxOf(span.from, floor)
            val to = minOf(span.to, samplesWritten)
            if (from < to) Span(from, to) else null
        }
        val list = merged(asked + meta.removing?.spans.orEmpty())
        if (list.isEmpty()) return false
        if (list != meta.removing?.spans) {
            meta = meta.copy(removing = Removal(list))
            runCatching { save() }   // not even the note of it could be kept: it stays in memory, and the retry saves it
        }
        return true
    }

    /** *(w17)* Tries a pending removal again. */
    fun retryRemoval(): Outcome {
        val removal = meta.removing ?: return Outcome.None
        return if (finishRemoval()) Outcome.Removed(removal) else Outcome.Pending
    }

    /**
     * Brings the file and the metadata to the far side of [Meta.removing]: the file is rewritten (or a staged rewrite
     * renamed into place), then every sample index moves. On failure the removal stays pending, the old file whole.
     */
    private fun finishRemoval(): Boolean {
        val cut = meta.removing ?: return false
        val next = File(dir, NEXT)
        val size = audio.length() / Frame.BYTES_PER_SAMPLE
        try {
            if (cut.staged) {
                // The file may be cut already: written in full before a kill and renamed now, or renamed (or truncated)
                // before it, as its length says. Anything else is the old file, whole: written again.
                val renamed = next.isFile && next.length() / Frame.BYTES_PER_SAMPLE == cut.size && next.renameTo(audio)
                if (!renamed && (next.exists() || cut.size == null || size != cut.size)) {
                    meta = meta.copy(removing = cut.copy(staged = false, size = null))
                    save()
                    next.delete()
                    return false
                }
                reopen()
            } else if (cut.spans.size == 1 && cut.spans[0].to >= size) {
                truncateTail(cut)
            } else {
                rewrite(cut, next)
            }
        } catch (_: Exception) {
            return false
        }
        samplesWritten = audio.length() / Frame.BYTES_PER_SAMPLE
        val done = cut.copy(staged = false, size = null)
        meta = meta.copy(
            removing = null,
            samplesAcked = minOf(cut.moved(meta.samplesAcked), samplesWritten),
            endSample = meta.endSample?.let(cut::moved),
            clock = movedClock(meta.clock, cut),
            removals = meta.removals + 1,
            lastRemoval = done,
        )
        // Until this is on disk, an open would read the file against the staged length: tried again before any append.
        unsaved = runCatching { save() }.isFailure
        return true
    }

    /**
     * *(w17)* A cut that reaches the end of the file (a pause still open, a live `ai_out`): the file is truncated where
     * it begins, no copy. Staged first with that length, so an open after a kill knows whether it happened.
     */
    private fun truncateTail(cut: Removal) {
        val from = cut.spans[0].from
        // A copy left beside it by an earlier try is never taken for this cut.
        File(dir, NEXT).let { next -> if (next.exists() && !next.delete()) throw java.io.IOException("could not delete $next") }
        meta = meta.copy(removing = cut.copy(staged = true, size = from))
        save()
        out.flush()
        out.channel.truncate(from * Frame.BYTES_PER_SAMPLE)
        out.fd.sync()
    }

    /** The file without `cut`, written beside it, staged on disk, then renamed over it. Throws with the old one whole. */
    private fun rewrite(cut: Removal, next: File) {
        out.flush()
        val size = audio.length() / Frame.BYTES_PER_SAMPLE
        next.delete()   // a part left by a kill (a folder there stays, and the write below fails)
        try {
            var kept = 0L
            RandomAccessFile(audio, "r").use { source ->
                FileOutputStream(next).use { target ->
                    var at = 0L
                    for (span in cut.spans) {
                        if (span.from >= size) break
                        kept += copy(source, at, span.from, target)
                        at = minOf(span.to, size)
                    }
                    kept += copy(source, at, size, target)
                    target.fd.sync()
                }
            }
            meta = meta.copy(removing = cut.copy(staged = true, size = kept))
            save()
        } catch (e: Exception) {
            if (next.isFile) next.delete()
            meta = meta.copy(removing = cut.copy(staged = false, size = null))
            throw e
        }
        if (!next.renameTo(audio)) {
            // Unstaged on disk before the file beside it goes: an open never takes the old file for the cut one.
            meta = meta.copy(removing = cut.copy(staged = false, size = null))
            runCatching { save() }
            next.delete()
            throw java.io.IOException("could not rename $next")
        }
        reopen()
    }

    /** The file was replaced: its writer and reader open the new one. */
    private fun reopen() {
        runCatching { out.close() }
        runCatching { reader.close() }
        out = FileOutputStream(audio, true)
        reader = RandomAccessFile(audio, "r")
    }

    /**
     * The clock after a removal: runs inside a span leave, and the audio after each span carries on from the time of its
     * own first sample (rounded up to the ms, so the same span named again finds nothing more).
     */
    private fun movedClock(runs: List<ClockRun>, cut: Removal): List<ClockRun> {
        val out = runs.filter { run -> cut.spans.none { run.sample >= it.from && run.sample < it.to } }.toMutableList()
        for (span in cut.spans) {
            if (out.any { it.sample == span.to }) continue
            val run = runs.lastOrNull { it.sample <= span.to } ?: continue   // no clock there: none made up
            out += ClockRun(span.to, run.at + ceilDiv(span.to - run.sample, SAMPLES_PER_MS), run.early)
        }
        val moved = out.sortedBy { it.sample }.map { it.copy(sample = cut.moved(it.sample)) }
        // A run left with no samples (the next moved onto it) goes.
        return moved.filterIndexed { i, run -> i + 1 == moved.size || moved[i + 1].sample != run.sample }
    }

    /** Up to `count` samples from sample index `from`. */
    fun read(from: Long, count: Int): ByteArray {
        val available = (samplesWritten - from).coerceAtLeast(0).coerceAtMost(count.toLong()).toInt()
        if (available == 0) return ByteArray(0)
        val bytes = ByteArray(available * Frame.BYTES_PER_SAMPLE)
        reader.seek(from * Frame.BYTES_PER_SAMPLE)
        reader.readFully(bytes)
        return bytes
    }

    fun adopt(sessionId: String) {
        if (meta.sessionId == sessionId) return
        meta = meta.copy(sessionId = sessionId)
        save()
    }

    fun acked(samples: Long) {
        val n = minOf(samples, samplesWritten)
        if (n <= meta.samplesAcked) return
        meta = meta.copy(samplesAcked = n)
        dirty = true
    }

    /** End: the last sample of the session is the last one written now; nothing is appended after it. */
    fun markEnd() {
        if (ending) return
        meta = meta.copy(endSample = samplesWritten, endedAt = now())
        save()
    }

    /** *(w15)* `noAis`: why it is off (his LEAVE on a no-AIs card), kept with the gate; on, there is none. */
    fun setOffRecord(out: Boolean, noAis: NoAIsLeave? = meta.noAis.takeIf { out }) {
        if (meta.offRecord == out && meta.noAis == noAis) return
        meta = meta.copy(offRecord = out, noAis = if (out) noAis else null)
        save()
    }

    /** *(w15)* Why the session is off the record, as the server says (null: back on, or off by a tap). */
    fun setNoAis(leave: NoAIsLeave?) {
        if (meta.noAis == leave) return
        meta = meta.copy(noAis = leave)
        save()
    }

    /**
     * Cuts the recording back to `samples` (never below what the server has acked): audio said off the record by
     * another client (a viewer's `ai_out`), which the server discarded and must never receive after its `ai_in`.
     * Returns the samples kept.
     */
    fun truncate(samples: Long): Long {
        val keep = samples.coerceAtLeast(meta.samplesAcked).coerceAtMost(samplesWritten)
        if (keep == samplesWritten) return keep
        out.flush()
        out.channel.truncate(keep * Frame.BYTES_PER_SAMPLE)
        out.fd.sync()
        samplesWritten = keep
        if (meta.endSample != null && meta.endSample!! > keep) meta = meta.copy(endSample = keep)
        // (w17) The clock past the cut goes, and so does any part of a pending removal (nothing is left there).
        val spans = meta.removing?.spans.orEmpty().mapNotNull { if (it.from < keep) Span(it.from, minOf(it.to, keep)) else null }
        meta = meta.copy(clock = meta.clock.filter { it.sample < keep },
            removing = meta.removing?.let { if (spans.isEmpty()) null else Removal(spans) })
        save()
        return keep
    }

    /** Nothing more is sent. `byServer`: the server's own `stopped` said so, the only stop that lets the audio go. */
    fun markStopped(byServer: Boolean = false) {
        if (stopped) return
        meta = meta.copy(stoppedAt = now(), serverStopped = byServer)
        save()
    }

    fun saveIfDirty() {
        if (dirty || unsaved) save()
    }

    fun save() {
        dirty = false
        val tmp = File(dir, "$META.tmp")
        FileOutputStream(tmp).use { stream ->
            stream.write(encode(meta).toString().toByteArray())
            stream.fd.sync()
        }
        check(tmp.renameTo(File(dir, META))) { "could not write ${File(dir, META)}" }
        unsaved = false
    }

    fun close() {
        saveIfDirty()
        runCatching { out.close() }
        runCatching { reader.close() }
    }

    companion object {
        const val AUDIO = "audio.pcm"
        const val META = "session.json"
        /** *(w17)* The file without a removal's spans, written in full before it is renamed over [AUDIO]. */
        const val NEXT = "audio.pcm.next"
        /** *(w17)* How far a pause reaches past its two ends when it is mapped onto the recording (PROTOCOL.md). */
        const val SPAN_MARGIN_MS = 250L
        /** *(w17)* A chunk whose time is this far off its run's pace starts a new run (the iPhone's `ClockRun`). */
        const val CLOCK_TOLERANCE_MS = 100L
        /** *(w17)* [ClockRun.early] is kept rounded up to this: a run's metadata is saved once a step, not every chunk. */
        const val EARLY_STEP_MS = 100L

        private fun stepped(ms: Long): Long = if (ms <= 0) 0 else ceilDiv(ms, EARLY_STEP_MS) * EARLY_STEP_MS
        private const val SAMPLES_PER_MS = Frame.SAMPLE_RATE / 1_000L
        private val json = Json { ignoreUnknownKeys = true }

        /** When `sample` was recorded by `run`'s pace (ms since 1970). */
        private fun timeOf(run: ClockRun, sample: Long): Long = run.at + (sample - run.sample) / SAMPLES_PER_MS

        private fun ceilDiv(a: Long, b: Long): Long = -Math.floorDiv(-a, b)

        /** Spans in order, overlapping or touching ones joined. */
        private fun merged(spans: List<Span>): List<Span> {
            val out = mutableListOf<Span>()
            for (span in spans.sortedBy { it.from }) {
                val last = out.lastOrNull()
                if (last != null && span.from <= last.to) out[out.size - 1] = Span(last.from, maxOf(last.to, span.to))
                else out += span
            }
            return out
        }

        /** Samples `[from, to)` of `source` onto the end of `target`; how many. */
        private fun copy(source: RandomAccessFile, from: Long, to: Long, target: FileOutputStream): Long {
            if (to <= from) return 0
            source.seek(from * Frame.BYTES_PER_SAMPLE)
            val buffer = ByteArray(1 shl 16)
            var left = (to - from) * Frame.BYTES_PER_SAMPLE
            while (left > 0) {
                val n = source.read(buffer, 0, minOf(left, buffer.size.toLong()).toInt())
                if (n <= 0) throw java.io.EOFException("the recording ended early")
                target.write(buffer, 0, n)
                left -= n
            }
            return to - from
        }

        fun now(): String =
            OffsetDateTime.now().truncatedTo(ChronoUnit.MILLIS).format(DateTimeFormatter.ISO_OFFSET_DATE_TIME)

        /** `millis` since the epoch as the phone writes times: ISO 8601 with its offset. */
        fun at(millis: Long): String = OffsetDateTime.ofInstant(Instant.ofEpochMilli(millis), ZoneId.systemDefault())
            .truncatedTo(ChronoUnit.MILLIS).format(DateTimeFormatter.ISO_OFFSET_DATE_TIME)

        /** An ISO 8601 time with its offset as millis since the epoch; null when absent or unreadable. */
        fun millis(at: String?): Long? =
            at?.let { runCatching { OffsetDateTime.parse(it).toInstant().toEpochMilli() }.getOrNull() }

        fun newStartId(): String = UUID.randomUUID().toString().replace("-", "")

        fun create(root: File, server: String, params: StartParams, startId: String = newStartId()): LocalSession {
            val dir = File(root, "rec-$startId")
            check(dir.mkdirs() || dir.isDirectory) { "could not make $dir" }
            val session = LocalSession(dir, Meta(startId = startId, server = server, params = params, beganAt = now(),
                begun = false))
            session.save()
            return session
        }

        fun open(dir: File): LocalSession? {
            val file = File(dir, META)
            if (!file.isFile) return null
            val meta = runCatching { decode(json.parseToJsonElement(file.readText()) as JsonObject) }.getOrNull()
                ?: return null
            return LocalSession(dir, meta)
        }

        /**
         * Recordings the server has not yet confirmed stopped, oldest first, leaving out the folders in `held` (an
         * engine of this process has them): each is finished or resumed, never dropped.
         */
        fun unfinished(root: File, held: Set<File> = emptySet()): List<LocalSession> =
            (root.listFiles { f -> f.isDirectory && f.name.startsWith("rec-") && f !in held } ?: emptyArray())
                .mapNotNull { dir -> readMeta(dir)?.takeIf { it.stoppedAt == null }?.let { dir } }
                .mapNotNull(::open)
                .sortedBy { it.meta.beganAt }

        /**
         * Forgets the audio of every recording the server holds in full: stopped by the server's own `stopped` (never
         * by `unknown_session`: a server that lost a session holds none of it), and every sample on disk acked (the
         * iPhone's `forgetAcked`). Only `audio.pcm` goes (32,000 bytes a second, about 115 MB an hour); the folder
         * keeps its metadata and feed for the READY screen. A recording not stopped, or with any sample unacked, keeps
         * all of it. Reads metadata and file sizes only; returns the folders whose audio went.
         */
        fun forgetAcked(root: File): List<File> =
            (root.listFiles { f -> f.isDirectory && f.name.startsWith("rec-") } ?: emptyArray()).filter { dir ->
                val audio = File(dir, AUDIO)
                val meta = readMeta(dir)
                audio.isFile && meta?.stoppedAt != null && meta.serverStopped &&
                    meta.samplesAcked >= audio.length() / Frame.BYTES_PER_SAMPLE && audio.delete()
            }

        /** A folder's metadata as written, without opening its audio (tests, and `forgetAcked`). */
        internal fun readMeta(dir: File): Meta? = runCatching {
            decode(json.parseToJsonElement(File(dir, META).readText()) as JsonObject)
        }.getOrNull()

        internal fun encode(meta: Meta): JsonObject = buildJsonObject {
            put("start_id", meta.startId)
            put("server", meta.server)
            put("realm", meta.params.realm)
            put("agent", meta.params.agent)
            put("mode", meta.params.mode)
            put("input", meta.params.input)
            put("energy", meta.params.energy)
            put("began_at", meta.beganAt)
            put("session_id", meta.sessionId)
            put("samples_acked", meta.samplesAcked)
            put("end_sample", meta.endSample)
            put("ended_at", meta.endedAt)
            put("stopped_at", meta.stoppedAt)
            put("off_record", meta.offRecord)
            meta.noAis?.let { put("no_ais", it.toJson()) }
            put("server_stopped", meta.serverStopped)
            if (meta.clock.isNotEmpty()) put("clock", buildJsonArray {
                meta.clock.forEach { run ->
                    add(buildJsonObject {
                        put("sample", run.sample)
                        put("at", run.at)
                        if (run.early > 0) put("early", run.early)
                    })
                }
            })
            meta.removing?.let { put("removing", encode(it)) }
            if (meta.removals > 0) put("removals", meta.removals)
            meta.lastRemoval?.let { put("last_removal", encode(it)) }
            if (!meta.begun) put("begun", false)
        }

        internal fun decode(o: JsonObject): Meta = Meta(
            startId = o.str("start_id")!!,
            server = o.str("server")!!,
            params = StartParams(
                realm = o.str("realm") ?: "personal",
                agent = o.str("agent") ?: "gregorovich",
                mode = o.str("mode") ?: "casual",
                input = o.str("input") ?: "builtin",
                energy = o.bool("energy") ?: true,
            ),
            beganAt = o.str("began_at")!!,
            sessionId = o.str("session_id"),
            samplesAcked = o.long("samples_acked") ?: 0,
            endSample = o.long("end_sample"),
            endedAt = o.str("ended_at"),
            stoppedAt = o.str("stopped_at"),
            offRecord = o.bool("off_record") ?: false,
            noAis = NoAIsLeave.stored(o.obj("no_ais")),
            serverStopped = o.bool("server_stopped") ?: false,
            clock = o.array("clock").orEmpty().mapNotNull { item ->
                val run = item as? JsonObject ?: return@mapNotNull null
                ClockRun(run.long("sample") ?: return@mapNotNull null, run.long("at") ?: return@mapNotNull null,
                    run.long("early")?.coerceAtLeast(0) ?: 0)
            },
            removing = o.obj("removing")?.let(::removal),
            removals = o.long("removals")?.toInt() ?: 0,
            lastRemoval = o.obj("last_removal")?.let(::removal),
            begun = o.bool("begun") ?: true,
        )

        private fun encode(cut: Removal): JsonObject = buildJsonObject {
            put("spans", buildJsonArray {
                cut.spans.forEach { span -> add(buildJsonObject { put("from", span.from); put("to", span.to) }) }
            })
            put("staged", cut.staged)
            cut.size?.let { put("size", it) }
        }

        private fun removal(o: JsonObject): Removal? = Removal(o.array("spans").orEmpty().mapNotNull { item ->
            val span = item as? JsonObject ?: return@mapNotNull null
            Span(span.long("from") ?: return@mapNotNull null, span.long("to") ?: return@mapNotNull null)
        }, staged = o.bool("staged") ?: false, size = o.long("size")).takeIf { it.spans.isNotEmpty() }
    }
}
