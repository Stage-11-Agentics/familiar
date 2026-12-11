package ai.stage11.familiar.protocol

import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.atomic.AtomicReference
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/**
 * An input as a phone's: its frame `k` was heard at [openedAt] less [history] (what its hardware held from before it was
 * asked to start) plus `k` samples. A read hands over 0.2 s and moves the clock to when the last of it was heard (at
 * once when that is past). Android's stamp names the newest frame heard and a time [lag] after it was (the driver
 * reads its position after the frame is captured), as `getTimestamp` does, from read [stampsFrom] on (none before).
 * Each sample says whether it was heard before [boundary] (0x55) or not (0x11). From read [failAfter] on, it fails as
 * a dead input does.
 */
internal class ScriptedInput(
    private val clock: AtomicLong,
    override val openedAt: Long,
    private val history: Long,
    private val boundary: Long,
    private val stampsFrom: Int = 1,
    private val lag: Long = 10_000_000L,
    private val failAfter: Int = Int.MAX_VALUE,
) : AudioInput {
    private val first = openedAt - history
    private var given = 0L
    private var reads = 0
    var closed = false
    override val silenced = false

    override fun read(buffer: ByteArray): Int {
        if (reads++ >= failAfter) return -6   // AudioRecord's ERROR_DEAD_OBJECT
        val count = buffer.size / Frame.BYTES_PER_SAMPLE
        for (i in 0 until count) {
            val heard = first + (given + i) * CaptureClock.NANOS_PER_SAMPLE
            val v = (if (heard < boundary) 0x55 else 0x11).toByte()
            buffer[2 * i] = v
            buffer[2 * i + 1] = v
        }
        given += count
        clock.updateAndGet { maxOf(it, first + given * CaptureClock.NANOS_PER_SAMPLE) }
        return buffer.size
    }

    override fun stamp(): InputStamp? {
        if (reads < stampsFrom) return null
        val heard = (clock.get() - first) / CaptureClock.NANOS_PER_SAMPLE
        return InputStamp(heard, first + heard * CaptureClock.NANOS_PER_SAMPLE + lag)
    }

    override fun close() { closed = true }
}

/** The microphone's loop ([Capture]) against scripted inputs: opening, failing, hearing again. */
class CaptureTest {
    private val ms = 1_000_000L

    @Test
    fun `an input that will not open says NOT HEARING and is tried again, then HEARING when it opens, and after it fails`() {
        val clock = AtomicLong(1_000 * ms)
        val reports = CopyOnWriteArrayList<Pair<Hearing, String?>>()
        val pauses = CopyOnWriteArrayList<Long>()
        val buffers = CopyOnWriteArrayList<Int>()
        var running = true
        var opens = 0
        val inputs = mutableListOf<ScriptedInput>()
        Capture(
            open = {
                opens += 1
                if (opens <= 2) null    // a call has the microphone, twice
                else ScriptedInput(clock, clock.get(), 0, 0, failAfter = if (opens == 3) 2 else Int.MAX_VALUE)
                    .also { inputs += it }
            },
            sink = { pcm, _, _ -> buffers += pcm.size / 2; if (buffers.size == 5) running = false },
            report = { hearing, why -> reports += hearing to why },
            running = { running },
            pause = { pauses += it; pauses.size < 10 },   // a loop that never hears ends the test, never hangs it
            nanoClock = clock::get,
        ).run()
        val notOpen = Hearing.NOT_HEARING to "the microphone would not open"
        val hearing = Hearing.HEARING to null
        assertEquals(
            listOf(notOpen, notOpen, hearing, Hearing.NOT_HEARING to "the microphone stopped (error -6); reopening",
                   hearing, Hearing.CLOSED to null),
            reports.toList(),
        )
        assertEquals(listOf(1_000L, 2_000L, 500L), pauses.toList(), "tried again after 1 s, 2 s; 0.5 s after it failed")
        assertEquals(listOf(3200, 3200, 3200, 3200, 3200), buffers.toList(), "what it heard once open went on")
        assertTrue(inputs.all { it.closed })
    }

    /**
     * Astra's verify of 45f6017a (item 5): Android's blocking read waits until audio comes, so a stop while it stalls
     * left the input held and unreleased for as long as none came. The Pixel's read ([Capture.fill], over a read that
     * never blocks) waits between tries in a sleep its stop interrupts, as `app/Microphone.kt`'s: stopped, the loop is
     * left at once, and the input released on the loop's own thread once its read has returned.
     */
    @Test
    fun `a read that stalls is left once recording stops, and its input released on its own thread after`() {
        val running = AtomicBoolean(true)
        val closedOn = AtomicReference<Thread?>()
        val inRead = CountDownLatch(1)
        val tries = AtomicInteger()
        val reports = CopyOnWriteArrayList<Hearing>()
        val sunk = CopyOnWriteArrayList<Int>()
        // app/Microphone.kt's pause, but each wait 10 s whatever is asked: only the stop's interrupt ends it in time.
        fun pause(@Suppress("UNUSED_PARAMETER") wait: Long): Boolean = try {
            Thread.sleep(10_000)
            running.get()
        } catch (_: InterruptedException) {
            false
        }
        val stalled = object : AudioInput {
            override val openedAt = System.nanoTime()
            override val silenced = false
            override fun read(buffer: ByteArray): Int {
                inRead.countDown()
                // The first try gives a tenth of a second, then nothing ever again: the input stalls.
                val stalls = { _: ByteArray, _: Int, len: Int ->
                    if (tries.incrementAndGet() == 1) minOf(len, 3_200) else 0
                }
                return Capture.fill(buffer, stalls, ::pause)
            }
            override fun stamp(): InputStamp? = InputStamp(0, openedAt)
            override fun close() = closedOn.set(Thread.currentThread())
        }
        var opened = false
        val loop = Thread {
            Capture(
                open = { if (opened) null else stalled.also { opened = true } },
                sink = { pcm, _, _ -> sunk += pcm.size },
                report = { hearing, _ -> reports += hearing },
                running = running::get,
                pause = ::pause,
            ).run()
        }
        loop.isDaemon = true   // a loop that never leaves fails the test, never holds the JVM
        loop.start()
        assertTrue(inRead.await(5, TimeUnit.SECONDS), "the loop reads")
        Thread.sleep(300)   // stalled in its read
        val stoppedAt = System.nanoTime()
        running.set(false)   // Microphone.stop: running off, the thread interrupted
        Capture.stop(loop)
        loop.join(2_000)
        val took = (System.nanoTime() - stoppedAt) / 1_000_000
        assertFalse(loop.isAlive, "the loop is still in its read ${took} ms after the stop")
        assertTrue(took < 500, "left in $took ms")
        assertEquals(loop, closedOn.get(), "stopped and released on the loop's thread, after its read returned")
        // (Astra on ce91b927) The 0.1 s the read had when the stop cut it short was said before it: handed over.
        assertEquals(listOf(3_200), sunk.toList(), "the part read before the stop, once")
        assertEquals(1, tries.get(), "nothing is read after the stop")
        assertEquals(Hearing.CLOSED, reports.last())
    }

    /** The Pixel's read fills the whole buffer from an input giving audio in pieces, waiting about what is missing. */
    @Test
    fun `a read without blocking fills the whole buffer from pieces, waiting about the time still missing`() {
        val waits = mutableListOf<Long>()
        val buffer = ByteArray(6_400)
        var given = 0
        val n = Capture.fill(buffer, { b, off, len ->
            val piece = minOf(len, 2_000)   // 62.5 ms a try, as a phone's period might give
            for (i in 0 until piece) b[off + i] = (given + i).toByte()
            given += piece
            piece
        }, { waits += it; true })
        assertEquals(6_400, n)
        assertTrue(buffer.withIndex().all { (i, v) -> v == i.toByte() }, "the pieces in order")
        assertEquals(listOf(138L, 75L, 13L), waits, "the time still missing after each piece, in ms")
    }
}
