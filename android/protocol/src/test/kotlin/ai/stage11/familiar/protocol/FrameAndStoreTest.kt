package ai.stage11.familiar.protocol

import java.io.File
import java.io.RandomAccessFile
import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

class FrameAndStoreTest {
    @Test
    fun `a frame is the sample index big-endian, then the PCM`() {
        val pcm = byteArrayOf(1, 2, 3, 4)
        val frame = Frame.encode(0x0102030405L, pcm)
        assertContentEquals(byteArrayOf(0, 0, 0, 1, 2, 3, 4, 5, 1, 2, 3, 4), frame)
        assertEquals(0x0102030405L, Frame.firstSample(frame))
        assertEquals(Long.MAX_VALUE, Frame.firstSample(Frame.encode(Long.MAX_VALUE, ByteArray(0))))
    }

    @Test
    fun `a recording killed mid-write reopens with whole samples, its acks and its End`() {
        val root = Files.createTempDirectory("familiar-store").toFile()
        val first = LocalSession.create(root, "ws://127.0.0.1:9/ws", StartParams())
        first.append(ByteArray(6400) { it.toByte() })
        first.adopt("s-1")
        first.acked(1000)
        first.save()
        first.close()
        // The process dies halfway through a sample.
        RandomAccessFile(File(first.dir, LocalSession.AUDIO), "rw").use { it.seek(it.length()); it.write(7) }

        val again = LocalSession.unfinished(root).single()
        assertEquals(3200, again.samplesWritten)
        assertEquals("s-1", again.meta.sessionId)
        assertEquals(1000, again.meta.samplesAcked)
        assertNull(again.meta.endSample)
        assertContentEquals(ByteArray(4) { (it + 10).toByte() }, again.read(5, 2))
        again.append(ByteArray(10))
        again.markEnd()
        assertEquals(3205, again.meta.endSample)
        again.markStopped()
        again.close()
        assertTrue(LocalSession.unfinished(root).isEmpty())
    }
}
