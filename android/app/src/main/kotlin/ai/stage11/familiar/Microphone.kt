package ai.stage11.familiar

import ai.stage11.familiar.protocol.AudioInput
import ai.stage11.familiar.protocol.Capture
import ai.stage11.familiar.protocol.Frame
import ai.stage11.familiar.protocol.Hearing
import ai.stage11.familiar.protocol.InputStamp
import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioRecordingConfiguration
import android.media.AudioTimestamp
import android.media.MediaRecorder
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.util.Log

/**
 * The room, read by [Capture] (in `protocol/`, where its loop is tested with scripted inputs) on a thread of its own
 * from Android's `AudioRecord`: PCM s16le mono 16 kHz in 0.2 s chunks, each with a time its first sample was not heard
 * before, so the session keeps nothing said before Back On. The buffer read as [stop] lands reaches the recording
 * before [stop] returns (within its bound), nothing read after it, and every buffer is bound to the recording the input
 * was opened for (its `sink`), so one handed over late never reaches a recording started since. When Android takes the
 * microphone away (a call, another app, the privacy switch, a dead input), it says NOT HEARING with why, and reopens
 * the input until it hears again.
 */
class Microphone(
    context: Context,
    private val sink: (ByteArray, Long, Long) -> Unit,
    private val report: (Hearing, String?) -> Unit,
) {
    private val audioManager = context.getSystemService(AudioManager::class.java)
    private val callbacks = Handler(Looper.getMainLooper())

    @Volatile private var running = false
    @Volatile private var silenced = false
    @Volatile private var sessionId = 0
    private var thread: Thread? = null

    private val recordingCallback = object : AudioManager.AudioRecordingCallback() {
        override fun onRecordingConfigChanged(configs: MutableList<AudioRecordingConfiguration>) {
            val mine = configs.firstOrNull { it.clientAudioSessionId == sessionId } ?: return
            silenced = mine.isClientSilenced
        }
    }

    fun start() {
        if (running) return
        running = true
        audioManager.registerAudioRecordingCallback(recordingCallback, callbacks)
        thread = Thread(::run, "familiar-microphone").also { it.start() }
    }

    /**
     * Bounded: the input's read never blocks in Android ([Capture.fill]), and its wait between tries ends at this
     * interrupt, so the loop leaves within one read that never blocks and stops and releases the input on its own
     * thread, never while a read runs. (A blocking read waits until audio comes: a stop while the input stalled held
     * it, unreleased, for as long as none came; Astra's verify of 45f6017a, item 5.) *(w17)* It waits at most
     * [Capture.STOP_WAIT_MS] for the loop to leave, so the buffer read before the stop (a read End or Off cut short)
     * has reached the recording when it returns, ahead of the tap (Astra on ce91b927).
     */
    fun stop() {
        running = false
        val loop = thread
        thread = null
        runCatching { audioManager.unregisterAudioRecordingCallback(recordingCallback) }
        loop?.let(Capture::stop)
    }

    private fun run() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
        Capture(::open, sink, report, running = { running }, pause = ::pause, log = { Log.i("Familiar", it) }).run()
    }

    /** One opened `AudioRecord`, as [Capture] reads it. */
    private inner class Input(private val record: AudioRecord, override val openedAt: Long) : AudioInput {
        private val stamp = AudioTimestamp()

        init {
            // Cleared before the callback can match this input, then read as Android has it now: a silencing the
            // callback says between the two is never overwritten, and one said before is not missed.
            this@Microphone.silenced = false
            sessionId = record.audioSessionId
            this@Microphone.silenced = runCatching {
                audioManager.activeRecordingConfigurations.any {
                    it.clientAudioSessionId == record.audioSessionId && it.isClientSilenced
                }
            }.getOrDefault(false) || this@Microphone.silenced
        }

        override val silenced: Boolean get() = this@Microphone.silenced

        /** A whole buffer, from reads that never block, waiting between them as [pause] does (see [stop]). */
        override fun read(buffer: ByteArray): Int =
            Capture.fill(buffer, { b, offset, size -> record.read(b, offset, size, AudioRecord.READ_NON_BLOCKING) },
                         this@Microphone::pause)

        override fun stamp(): InputStamp? =
            if (record.getTimestamp(stamp, AudioTimestamp.TIMEBASE_MONOTONIC) == AudioRecord.SUCCESS) {
                InputStamp(stamp.framePosition, stamp.nanoTime)
            } else {
                null
            }

        override fun close() {
            runCatching { record.stop() }
            record.release()
        }
    }

    @SuppressLint("MissingPermission")   // asked before Start; a refusal lands in the catch
    private fun open(): AudioInput? = try {
        val format = AudioFormat.Builder()
            .setSampleRate(Frame.SAMPLE_RATE)
            .setChannelMask(AudioFormat.CHANNEL_IN_MONO)
            .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
            .build()
        val minimum = AudioRecord.getMinBufferSize(
            Frame.SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
        )
        val record = AudioRecord.Builder()
            .setAudioSource(MediaRecorder.AudioSource.VOICE_RECOGNITION)
            .setAudioFormat(format)
            .setBufferSizeInBytes(maxOf(minimum * 4, Frame.SAMPLE_RATE * Frame.BYTES_PER_SAMPLE))
            .build()
        if (record.state != AudioRecord.STATE_INITIALIZED) {
            record.release()
            null
        } else {
            val openedAt = System.nanoTime()   // before it starts: no frame it gives was heard before this
            record.startRecording()
            if (record.recordingState != AudioRecord.RECORDSTATE_RECORDING) {
                record.release()
                null
            } else {
                Input(record, openedAt)
            }
        }
    } catch (e: Exception) {
        Log.w("Familiar", "microphone: $e")
        null
    }

    private fun pause(ms: Long): Boolean = try {
        Thread.sleep(ms)
        running
    } catch (_: InterruptedException) {
        false
    }

    companion object {
        /** The input the `start` names, as the iPhone names its built-in microphone. */
        fun inputName(): String = "builtin"
    }
}
