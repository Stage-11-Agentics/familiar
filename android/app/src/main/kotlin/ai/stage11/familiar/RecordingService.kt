package ai.stage11.familiar

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.IBinder
import android.os.PowerManager
import android.util.Log
import ai.stage11.familiar.protocol.Hearing
import ai.stage11.familiar.protocol.LinkState
import ai.stage11.familiar.protocol.Phase

/**
 * A foreground service of type microphone: it keeps the room recording with the screen locked, and keeps the process
 * up while ended sessions send their rest. The microphone opens only while a session he started or resumed records
 * ([Familiar.wantsInput]). The notification says RECORDING, NOT HEARING or SENDING, and the link.
 */
class RecordingService : Service() {
    private var microphone: Microphone? = null
    /** The recording [microphone] was opened for: its buffers go to that recording only. */
    private var microphoneFor = 0L
    private var wakeLock: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        starting = false
        instance = this
        try {
            startForeground(NOTE_ID, notification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        } catch (e: Exception) {
            // Refused (not in front, or the microphone not allowed). Familiar starts the service only from the front
            // with the microphone allowed, so this is a last resort: the recordings stay on the phone and go up while
            // the app runs, and the screen says why.
            Log.w("Familiar", "foreground service refused: $e")
            Familiar.hearing(Hearing.NOT_HEARING, "Android would not let the recording start: open Familiar")
            stopSelf()
            return START_NOT_STICKY
        }
        if (!Familiar.needsService) {
            // Asked to stop while this start was on its way: in the foreground first (Android requires it), then gone.
            instance = null
            stopSelf()
            return START_NOT_STICKY
        }
        openMicrophone()
        holdWake()
        return START_NOT_STICKY
    }

    /**
     * The CPU stays awake while the room records, never for an upload alone: one whose server never answers (a
     * mistyped address, a stopped test server) would otherwise hold it for the life of the process. Its audio is on
     * disk and goes up when the phone wakes.
     */
    private fun holdWake() {
        val recording = Familiar.state.value.phase == Phase.RECORDING
        if (recording && wakeLock == null) {
            wakeLock = getSystemService(PowerManager::class.java)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "familiar:recording")
                .apply { setReferenceCounted(false); acquire() }
        } else if (!recording) {
            wakeLock?.release()
            wakeLock = null
        }
    }

    override fun onDestroy() {
        microphone?.stop()
        microphone = null
        wakeLock?.release()
        wakeLock = null
        if (instance === this) instance = null
        super.onDestroy()
    }

    private fun openMicrophone() {
        if (!Familiar.wantsInput) return
        val input = Familiar.input
        if (microphone != null && microphoneFor == input) return
        microphone?.stop()   // one still open for an earlier recording: never this one's
        microphoneFor = input
        microphone = Microphone(
            this,
            { pcm, at, earliest -> Familiar.audio(input, pcm, at, earliest) },
            { hearing, why -> Familiar.heard(input, hearing, why) },
        ).also { it.start() }
        update()
    }

    private fun closeMicrophone() {
        microphone?.stop()
        microphone = null
        update()
    }

    private fun update() {
        holdWake()
        getSystemService(NotificationManager::class.java).notify(NOTE_ID, notification())
    }

    private fun notification(): Notification {
        val manager = getSystemService(NotificationManager::class.java)
        if (manager.getNotificationChannel(CHANNEL) == null) {
            manager.createNotificationChannel(
                NotificationChannel(CHANNEL, "Recording", NotificationManager.IMPORTANCE_LOW).apply {
                    description = "Shown while Familiar records the room or sends what it recorded"
                },
            )
        }
        val s = Familiar.state.value
        val recording = s.phase == Phase.RECORDING
        val title = when {
            !recording -> "SENDING · ended sessions"
            s.offRecord && s.view.noAIs != null -> "OFF THE RECORD · NO AIS"   // (w15) a speaker asked
            s.offRecord -> "OFF THE RECORD"
            s.hearing == Hearing.NOT_HEARING -> "NOT HEARING"
            else -> "RECORDING"
        }
        val link = when {
            !recording -> "${s.view.finishing} still sending to Atlas"
            s.link == LinkState.LIVE -> "Atlas: live"
            s.link == LinkState.CONNECTING -> "Atlas: connecting"
            else -> "Atlas: offline, kept on the phone"
        }
        val text = if (recording && s.hearing == Hearing.NOT_HEARING && s.hearingWhy != null) "${s.hearingWhy} · $link" else link
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE,
        )
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_familiar)
            .setContentTitle(title)
            .setContentText(text)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setShowWhen(true)
            .setWhen(s.startedAtMillis.takeIf { recording && it > 0 } ?: System.currentTimeMillis())
            .setUsesChronometer(recording)
            .setContentIntent(open)
            .setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE)
            .build()
    }

    companion object {
        private const val NOTE_ID = 1
        private const val CHANNEL = "recording"

        @Volatile private var instance: RecordingService? = null
        /**
         * A start asked of Android whose onStartCommand has not run yet. Stopping the service then would crash the
         * app (it still owes startForeground), so onStartCommand stops it instead once in the foreground. Main thread.
         */
        private var starting = false

        /** Only from the front (Familiar.keepWorking); a refusal from Android is logged, never thrown at the caller. */
        fun start(context: Context) {
            if (instance != null || starting) return
            try {
                context.startForegroundService(Intent(context, RecordingService::class.java))
                starting = true
            } catch (e: Exception) {
                Log.w("Familiar", "foreground service not started: $e")
            }
        }

        fun stop(context: Context) {
            if (starting) return
            instance = null   // going: a start from now on asks Android afresh
            context.stopService(Intent(context, RecordingService::class.java))
        }

        /** The service opens the microphone now if it runs; one starting opens it in onStartCommand. */
        fun openMic() {
            instance?.openMicrophone()
        }

        fun closeMic() {
            instance?.closeMicrophone()
        }

        fun refresh() {
            instance?.update()
        }
    }
}
