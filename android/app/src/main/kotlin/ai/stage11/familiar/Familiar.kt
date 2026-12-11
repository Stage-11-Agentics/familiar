package ai.stage11.familiar

import ai.stage11.familiar.protocol.Hearing
import ai.stage11.familiar.protocol.Item
import ai.stage11.familiar.protocol.LinkState
import ai.stage11.familiar.protocol.LocalSession
import ai.stage11.familiar.protocol.NoAIsAsk
import ai.stage11.familiar.protocol.OkHttpTransport
import ai.stage11.familiar.protocol.RulesText
import ai.stage11.familiar.protocol.Phase
import ai.stage11.familiar.protocol.Phone
import ai.stage11.familiar.protocol.Platform
import ai.stage11.familiar.protocol.SessionEngine
import ai.stage11.familiar.protocol.Sessions
import ai.stage11.familiar.protocol.StartParams
import ai.stage11.familiar.protocol.View
import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.VibrationEffect
import android.os.VibratorManager
import android.util.Log
import androidx.core.content.ContextCompat
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import okhttp3.OkHttpClient
import java.io.File
import java.util.UUID

/** The screen's state: the sessions as they stand, what the microphone hears, the server a Start goes to. */
data class UiState(
    val view: View = View(),
    val hearing: Hearing = Hearing.CLOSED,
    val hearingWhy: String? = null,
    val server: String = Familiar.DEFAULT_SERVER,
    /** In front with the screen on: only then is a card seen. */
    val visible: Boolean = false,
    /** *(w17, the Menu's NEW CARDS)* Vibrate (`on`, `off`), How many (`cards`) and Deeper cards (`deep`), kept here. */
    val buzz: String = Familiar.ON,
    val cards: String = Familiar.NORMAL,
    val deep: String = Familiar.NORMAL,
) {
    val phase: Phase get() = view.phase
    val link: LinkState get() = view.link
    /** *(w17)* The codec the live link's audio goes in (`opus` or `pcm`), once the server has answered. */
    val codec: String? get() = view.codec
    val offRecord: Boolean get() = view.offRecord
    val feed: List<Item> get() = view.feed
    val speaking: String? get() = view.speaking
    val refused: String? get() = view.refused
    val problem: String? get() = view.problem
    val lastLine: String? get() = view.lastLine
    val startedAtMillis: Long get() = LocalSession.millis(view.beganAt) ?: 0
}

/** The app's sessions ([Sessions], in `protocol/`) on Android: the recording service, the speech engine, the screen. */
object Familiar {
    const val DEFAULT_SERVER = "wss://atlas.example.ts.net:8795/ws"
    private const val PREFS = "familiar"
    private const val KEY_SERVER = "server"
    private const val KEY_PHONE = "phone_id"
    /** *(w15)* The local day the badges were last confirmed on, and whether notifications were ever asked about. */
    private const val KEY_BADGE_DAY = "badge_day"
    private const val KEY_NOTIFY_ASKED = "notify_asked"
    const val PHONE_NAME = "Pixel"
    private const val MIC_OPEN_MS = 1_500L
    /** *(w17, NEW CARDS)* The phone's keys for its three settings (the iPhone's `familiar.buzz`, `.volume`, `.deep`). */
    private const val KEY_BUZZ = "buzz"
    private const val KEY_CARDS = "cards"
    private const val KEY_DEEP = "deep"
    const val ON = "on"
    const val OFF = "off"
    const val NORMAL = "normal"
    /** At most one buzz this often, as the iPhone's CardBuzz. */
    const val BUZZ_EVERY_MS = 10_000L
    private val BUZZ = longArrayOf(0, 120)

    private lateinit var app: Context
    private val main = Handler(Looper.getMainLooper())
    private val http: OkHttpClient by lazy { OkHttpTransport.defaultClient() }
    private lateinit var sessions: Sessions
    private var working = false

    /** Whether the recording service is needed: a session records or sends. */
    val needsService: Boolean get() = working

    /** The microphone should be open (his Start or RESUME, until End): read by the recording service as it starts. */
    @Volatile var wantsInput = false
        private set

    /** The recording the microphone opens for ([Platform.openInput]): its buffers carry it, and only it takes them. */
    @Volatile var input = 0L
        private set

    private val mutable = MutableStateFlow(UiState())
    val state: StateFlow<UiState> = mutable

    fun init(context: Context) {
        app = context.applicationContext
        mutable.update { it.copy(server = server()) }
        Photos.init(app)
        Speaker.events = speech
        Speaker.init(app)
        sessions = Sessions(File(app.filesDir, "sessions"), platform) { store, listener ->
            SessionEngine(store, OkHttpTransport(http), listener, phone(), opus = MediaCodecOpus.create(),
                log = { Log.i("Familiar", it) })
        }
        // (w17, NEW CARDS) His settings as kept, and How many and Deeper cards to every session's server.
        val kept = prefs()
        mutable.update {
            it.copy(buzz = kept.getString(KEY_BUZZ, null) ?: ON, cards = kept.getString(KEY_CARDS, null) ?: NORMAL,
                    deep = kept.getString(KEY_DEEP, null) ?: NORMAL)
        }
        sessions.setPrefs(mutable.value.cards, mutable.value.deep)
        // Nothing here opens the microphone: a recording left open waits for RESUME or END.
        sessions.launch()
    }

    /** *(w17, NEW CARDS)* Vibrate ON or OFF: kept on the phone. */
    fun setBuzz(value: String) {
        prefs().edit().putString(KEY_BUZZ, value).apply()
        mutable.update { it.copy(buzz = value) }
    }

    /** *(w17, NEW CARDS)* How many and Deeper cards: kept, and sent to the live session's server at once. */
    fun setCards(cards: String = mutable.value.cards, deep: String = mutable.value.deep) {
        prefs().edit().putString(KEY_CARDS, cards).putString(KEY_DEEP, deep).apply()
        mutable.update { it.copy(cards = cards, deep = deep) }
        sessions.setPrefs(cards, deep)
    }

    /** *(w17, the talk key)* START TALK, or TALK MODE · END. */
    fun tapTalk() = sessions.tapTalk()

    /** The live session's cards already in the feed: only one it did not have buzzes. */
    private var buzzSession: String? = null
    private val buzzSeen = mutableSetOf<String>()
    private var buzzedAt = 0L

    /**
     * *(w17, NEW CARDS' Vibrate; the iPhone's CardBuzz)* A card the feed did not have buzzes the phone once, in front,
     * behind or locked (the recording service keeps the process running): with Vibrate on, the session live and on the
     * record, at most one every [BUZZ_EVERY_MS]. Not his own lines, nor an ask for no AIs (its own buzz). What the feed
     * held as a session came to screen never buzzes.
     */
    private fun buzzFor(view: View) {
        val ids = view.feed.filter { !it.isMine && it.ask == null }.map { it.id }
        if (view.sessionId != buzzSession || view.phase != Phase.RECORDING) {
            buzzSession = view.sessionId
            buzzSeen.clear()
            buzzSeen += ids
            return
        }
        val fresh = ids.filter { buzzSeen.add(it) }
        if (fresh.isEmpty() || view.offRecord || mutable.value.buzz != ON) return
        val now = System.currentTimeMillis()
        if (now - buzzedAt < BUZZ_EVERY_MS) return
        buzzedAt = now
        runCatching {
            app.getSystemService(VibratorManager::class.java)?.defaultVibrator
                ?.vibrate(VibrationEffect.createWaveform(BUZZ, -1))
        }
    }

    private val platform = object : Platform {
        override fun openInput(input: Long) {
            // Start, RESUME and Back On (Sessions.reopen: the input closed for the pause) each open it afresh.
            this@Familiar.input = input
            wantsInput = true
            RecordingService.openMic()
            // What the microphone hears is said afresh for this opening, never carried over from the last one's.
            mutable.update { it.copy(hearing = Hearing.CLOSED, hearingWhy = null) }
            // A microphone that has not opened is said, never shown as RECORDING (a Start Android kept from it).
            main.postDelayed({
                if (wantsInput && mutable.value.hearing == Hearing.CLOSED) {
                    mutable.update { it.copy(hearing = Hearing.NOT_HEARING, hearingWhy = "the microphone did not open: open Familiar") }
                    RecordingService.refresh()
                }
            }, MIC_OPEN_MS)
        }

        override fun closeInput() {
            wantsInput = false
            RecordingService.closeMic()
        }

        override fun speak(id: String, text: String) = Speaker.speak(id, text)
        override fun silence() = Speaker.stop()

        override fun working(on: Boolean) {
            working = on
            serviceChanged()
        }

        override fun changed(view: View) {
            buzzFor(view)
            mutable.update { it.copy(view = view) }
            RecordingService.refresh()
        }

        override fun post(delayMs: Long, body: () -> Unit) {
            main.postDelayed({ body() }, delayMs)
        }

        // (w15) the conference's rules
        override fun askArrived(ask: NoAIsAsk, key: String, scope: String) {
            // The ask comes into the feed: an open Schedule closes so it shows with its LEAVE, never only a buzz under
            // the Schedule (Astra's verify of 45f6017a, item 4).
            scheduleView.close()
            // *(the Merge Captain on f3b0327d, 2)* The Menu's sheet too: never a speaker's request under it.
            menuDrawer.askArrived()
            AskAlerts.arrived(app, ask, key, scope, inFront = mutable.value.visible)
        }
        override fun askGone(keys: List<String>, scope: String) = AskAlerts.remove(app, keys, scope)
        override fun asksCleared() = AskAlerts.clear(app)
        override fun badgeDue(): Boolean = prefs().getString(KEY_BADGE_DAY, null) != RulesText.day(now())
        override fun badgeConfirmed() = prefs().edit().putString(KEY_BADGE_DAY, RulesText.day(now())).apply()
        override fun notifyUndetermined(): Boolean =
            Build.VERSION.SDK_INT >= 33 && !prefs().getBoolean(KEY_NOTIFY_ASKED, false) &&
                ContextCompat.checkSelfPermission(app, Manifest.permission.POST_NOTIFICATIONS) !=
                PackageManager.PERMISSION_GRANTED
    }

    private fun prefs() = app.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /**
     * The foreground service keeps the process recording and sending with the screen locked. Android refuses one of
     * type microphone started from the background (or without the microphone allowed), so it is started only from the
     * front: at Start, RESUME, END, or when the app comes to the front with a session still sending.
     */
    private fun serviceChanged() {
        if (needsService) keepWorking() else RecordingService.stop(app)
    }

    private fun keepWorking() {
        if (!needsService || !mutable.value.visible) return
        val allowed = ContextCompat.checkSelfPermission(app, Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED
        if (allowed) RecordingService.start(app)
    }

    /** *(w17)* This install's id for the server's one-phone rule: random, made once, kept. */
    private fun phone(): Phone {
        val prefs = app.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val id = prefs.getString(KEY_PHONE, null) ?: UUID.randomUUID().toString().replace("-", "").also {
            prefs.edit().putString(KEY_PHONE, it).apply()
        }
        return Phone(id, PHONE_NAME)
    }

    fun server(): String =
        app.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY_SERVER, null) ?: DEFAULT_SERVER

    fun setServer(url: String) {
        val clean = url.trim().ifEmpty { DEFAULT_SERVER }
        app.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(KEY_SERVER, clean).apply()
        mutable.update { it.copy(server = clean) }
    }

    /** `wss://host:port/ws` → `https://host:port`. */
    fun httpBase(ws: String): String = ws.replaceFirst(Regex("^ws"), "http").replaceFirst(Regex("/ws$"), "")

    fun start() {
        sessions.start(server(), StartParams(input = Microphone.inputName()))
        serviceChanged()
    }

    fun resume() = sessions.resume()
    fun endLeftOpen() = sessions.endLeftOpen()
    fun end() = sessions.end()
    fun offRecord(out: Boolean) = sessions.offRecord(out)
    fun rate(id: String, verdict: String) = sessions.rate(id, verdict)
    fun more(id: String) = sessions.more(id)
    fun answer(id: String, accept: Boolean) = sessions.answer(id, accept)
    fun say(text: String): Boolean = sessions.say(text)
    fun stopSpeech() = sessions.stopSpeech(Speaker.speaking)

    // (w15) the conference's rules: the ask card, coming back, the day's badges, the notifications' one line of why
    fun leaveForAsk(key: String) = sessions.leaveForAsk(key)
    fun stayForAsk(key: String) = sessions.stayForAsk(key)
    fun askAlertAnswered(leave: Boolean, key: String, scope: String) = sessions.askAlertAnswered(leave, key, scope)
    fun backOnRecord() = sessions.backOnRecord()
    fun stayOff() = sessions.stayOff()
    fun confirmBadges(shown: Boolean) = sessions.confirmBadges(shown)

    /** CONTINUE: notifications count as asked about from now on (the screen brings the system's question once). */
    fun notifyContinue() {
        prefs().edit().putBoolean(KEY_NOTIFY_ASKED, true).apply()
        sessions.notifyContinue()
    }

    /** Debug builds (`--ez reset_rules true`): the day's badges and the notifications' line are asked again. */
    fun resetRules() = prefs().edit().remove(KEY_BADGE_DAY).remove(KEY_NOTIFY_ASKED).apply()

    /** From the activity: in front with the screen on, or not. */
    fun visible(on: Boolean) {
        mutable.update { it.copy(visible = on) }
        sessions.visible(on)   // asks for the service again when a session still works (keepWorking)
    }

    /** The feed's cards whole on screen now (the screen reports each change). */
    fun seen(ids: Collection<String>) = sessions.seen(ids)

    private val speech = object : Speaker.Events {
        override fun done(id: String, startedAt: String, endedAt: String) = sessions.spoken(id, startedAt, endedAt)
        override fun stopped(id: String) = sessions.speechStopped(id)
        override fun failed(id: String?, why: String) = sessions.speechFailed(id, why)
    }

    /**
     * From the microphone's thread, opened for recording `input`: the buffer's first sample was heard no earlier than
     * `capturedAt` (System.nanoTime), and `earliest` for a pause learned of later ([StampAnchors]). A recording that is
     * not `input` never takes it.
     */
    fun audio(input: Long, pcm: ByteArray, capturedAt: Long, earliest: Long) {
        sessions.audio(input, pcm, capturedAt, earliest)
    }

    /** From the microphone opened for recording `input`: said only while the input is still that recording's. */
    fun heard(input: Long, hearing: Hearing, why: String?) {
        main.post { if (input == this.input) show(hearing, why) }
    }

    /** From the recording service. */
    fun hearing(hearing: Hearing, why: String?) {
        main.post { show(hearing, why) }
    }

    private fun show(hearing: Hearing, why: String?) {
        mutable.update { it.copy(hearing = hearing, hearingWhy = why) }
        RecordingService.refresh()
    }
}
