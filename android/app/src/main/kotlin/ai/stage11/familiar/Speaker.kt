package ai.stage11.familiar

import ai.stage11.familiar.protocol.LocalSession
import android.content.Context
import android.media.AudioAttributes
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.speech.tts.Voice
import android.util.Log
import java.util.Locale

/**
 * Say it: the lines the server asks this phone to voice (`speak`), through the phone's own speech engine (GrapheneOS
 * Speech Services on the Pixel), in an English voice, on the media stream. The microphone keeps recording meanwhile.
 * Every report comes on the main thread: `done` with the times the line began and ended (ISO 8601 with the offset),
 * `stopped` when it was cut off, `failed` with why.
 */
object Speaker {
    interface Events {
        fun done(id: String, startedAt: String, endedAt: String)
        fun stopped(id: String)
        fun failed(id: String?, why: String)
    }

    private const val TAG = "Familiar"
    private val main = Handler(Looper.getMainLooper())
    private var tts: TextToSpeech? = null
    private var ready = false
    private var broken: String? = null
    private val waiting = ArrayDeque<Pair<String, String>>()
    private val began = mutableMapOf<String, String>()
    var events: Events? = null

    /** The id of the line being said, or null. */
    var speaking: String? = null
        private set

    fun init(context: Context) {
        if (tts != null) return
        tts = TextToSpeech(context.applicationContext) { status -> main.post { onReady(status) } }
    }

    fun speak(id: String, text: String) {
        broken?.let { events?.failed(id, it); return }
        if (!ready) {
            waiting.addLast(id to text)
            return
        }
        val result = tts?.speak(text, TextToSpeech.QUEUE_ADD, null, id)
        if (result != TextToSpeech.SUCCESS) events?.failed(id, "the speech engine refused the line")
    }

    /** Stops the line being said and drops those waiting. */
    fun stop() {
        waiting.clear()
        tts?.stop()
    }

    private fun onReady(status: Int) {
        val engine = tts ?: return
        if (status != TextToSpeech.SUCCESS) {
            broken = "no speech engine on this phone"
            Log.w(TAG, "tts: init failed $status")
            events?.failed(null, broken!!)
            return
        }
        engine.setAudioAttributes(
            AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                .build(),
        )
        val voice = runCatching { engine.voices }.getOrNull().orEmpty()
            .filter { it.locale.language == "en" && !it.isNetworkConnectionRequired }
            .sortedWith(compareByDescending<Voice> { it.locale.country == "US" }.thenByDescending { it.quality })
            .firstOrNull()
        if (voice != null) {
            engine.voice = voice
        } else if (engine.setLanguage(Locale.US) < TextToSpeech.LANG_AVAILABLE) {
            Log.w(TAG, "tts: no English voice")
        }
        Log.i(TAG, "tts: engine ${engine.defaultEngine} voice ${engine.voice?.name}")
        engine.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String) = main.post {
                began[id] = LocalSession.now()
                speaking = id
            }.let { }

            override fun onDone(id: String) = main.post {
                val start = began.remove(id) ?: LocalSession.now()
                if (speaking == id) speaking = null
                events?.done(id, start, LocalSession.now())
            }.let { }

            override fun onStop(id: String, interrupted: Boolean) = main.post {
                began.remove(id)
                if (speaking == id) speaking = null
                events?.stopped(id)
            }.let { }

            @Deprecated("Deprecated in Java")
            override fun onError(id: String) = main.post {
                began.remove(id)
                if (speaking == id) speaking = null
                events?.failed(id, "the speech engine failed on the line")
            }.let { }
        })
        ready = true
        while (waiting.isNotEmpty()) {
            val (id, text) = waiting.removeFirst()
            speak(id, text)
        }
    }
}
