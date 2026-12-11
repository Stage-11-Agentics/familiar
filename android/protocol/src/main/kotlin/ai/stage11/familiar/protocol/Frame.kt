package ai.stage11.familiar.protocol

/** PROTOCOL.md, WebSocket `/ws`: an audio frame is an 8-byte big-endian sample index, then PCM s16le mono 16 kHz. */
object Frame {
    const val SAMPLE_RATE = 16_000
    const val BYTES_PER_SAMPLE = 2
    const val HEADER_BYTES = 8

    /** 0.2 s per frame, as the iPhone sends. */
    const val SAMPLES_PER_FRAME = 3_200

    fun encode(firstSample: Long, pcm: ByteArray, offset: Int = 0, length: Int = pcm.size): ByteArray {
        require(firstSample >= 0) { "sample index must not be negative" }
        require(length % BYTES_PER_SAMPLE == 0) { "PCM must hold whole samples" }
        val frame = ByteArray(HEADER_BYTES + length)
        for (i in 0 until HEADER_BYTES) {
            frame[i] = (firstSample ushr (8 * (HEADER_BYTES - 1 - i))).toByte()
        }
        System.arraycopy(pcm, offset, frame, HEADER_BYTES, length)
        return frame
    }

    fun firstSample(frame: ByteArray): Long {
        require(frame.size >= HEADER_BYTES) { "a frame has an 8-byte header" }
        var value = 0L
        for (i in 0 until HEADER_BYTES) value = (value shl 8) or (frame[i].toLong() and 0xFF)
        return value
    }
}
