package ai.stage11.familiar

import ai.stage11.familiar.protocol.NoAIsAsk
import ai.stage11.familiar.protocol.RulesText
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.graphics.drawable.Icon
import android.os.VibrationEffect
import android.os.VibratorManager
import android.util.Log

/**
 * *(w15)* An ask card's alert (the iPhone's `AskNotifications`): in front, a strong haptic; and one notification per
 * ask, title "No AIs · leave?", the card's words as its body, the default sound, heads-up, shown in full on the lock
 * screen. Its one action, LEAVE, runs without opening the app or unlocking the phone ([AskReceiver]); there is no
 * dismiss action (ignoring it is staying). A tap on it opens the app with the card in view. In front, the card and its
 * haptic are the alert: the notification makes no sound, buzz or heads-up, but it is on the same channel, so it is on
 * the lock screen with its LEAVE once he pockets the phone (W17 on the Pixel, Dec 3: a low-importance channel is hidden
 * there). Removed when the card is answered or closed, and at every Start or resume. Denied notifications leave the card
 * alone to alert him.
 */
object AskAlerts {
    const val ACTION_LEAVE = "ai.stage11.familiar.NO_AIS_LEAVE"
    const val ACTION_OPEN = "ai.stage11.familiar.NO_AIS_OPEN"
    const val EXTRA_KEY = "key"
    const val EXTRA_SCOPE = "scope"
    private const val CHANNEL = "no_ais"
    /** A low-importance channel of an earlier build: deleted, as Android hides such notifications on the lock screen. */
    private const val CHANNEL_QUIET = "no_ais_quiet"
    /** In front: a group of its own whose alerts go only to a summary, never posted, so the notification is silent. */
    private const val SILENT_GROUP = "familiar.no_ais_ask.silent"
    private const val TAG = "familiar.no_ais_ask."
    private const val NOTE_ID = 2
    /** The warning pattern: two short pulses, then a long one. */
    private val WARNING = longArrayOf(0, 90, 70, 90, 70, 260)

    fun arrived(context: Context, ask: NoAIsAsk, key: String, scope: String, inFront: Boolean) {
        if (inFront) buzz(context)
        runCatching { post(context, ask, key, scope, quiet = inFront) }
            .onFailure { Log.w("Familiar", "ask notification not posted: $it") }
    }

    fun remove(context: Context, keys: List<String>, scope: String) {
        val manager = context.getSystemService(NotificationManager::class.java)
        keys.forEach { manager.cancel(tag(key = it, scope = scope), NOTE_ID) }
    }

    fun clear(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java)
        runCatching {
            manager.activeNotifications.filter { it.tag?.startsWith(TAG) == true }.forEach { manager.cancel(it.tag, it.id) }
        }
    }

    private fun tag(key: String, scope: String) = "$TAG$scope.$key"

    private fun post(context: Context, ask: NoAIsAsk, key: String, scope: String, quiet: Boolean) {
        val manager = context.getSystemService(NotificationManager::class.java)
        if (!manager.areNotificationsEnabled()) return
        channels(manager)
        val tag = tag(key, scope)
        val code = tag.hashCode()
        val leave = PendingIntent.getBroadcast(
            context, code,
            Intent(context, AskReceiver::class.java).setAction(ACTION_LEAVE)
                .putExtra(EXTRA_KEY, key).putExtra(EXTRA_SCOPE, scope),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val open = PendingIntent.getActivity(
            context, code,
            Intent(context, MainActivity::class.java).setAction(ACTION_OPEN)
                .putExtra(EXTRA_KEY, key).putExtra(EXTRA_SCOPE, scope)
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        // LEAVE from the lock screen, without unlocking: his tap, the card's own LEAVE.
        val action = Notification.Action.Builder(Icon.createWithResource(context, R.drawable.ic_stat_familiar), "Leave", leave)
            .setAuthenticationRequired(false)
            .build()
        val note = Notification.Builder(context, CHANNEL)
            .apply { if (quiet) setGroup(SILENT_GROUP).setGroupAlertBehavior(Notification.GROUP_ALERT_SUMMARY) }
            .setSmallIcon(R.drawable.ic_stat_familiar)
            .setContentTitle(RulesText.ALERT_TITLE)
            .setContentText(ask.text)
            .setStyle(Notification.BigTextStyle().bigText(ask.text))
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setCategory(Notification.CATEGORY_REMINDER)
            .setShowWhen(true)
            .setContentIntent(open)
            .setAutoCancel(true)
            .addAction(action)
            .build()
        manager.notify(tag, NOTE_ID, note)
    }

    private fun channels(manager: NotificationManager) {
        if (manager.getNotificationChannel(CHANNEL) == null) {
            manager.createNotificationChannel(
                NotificationChannel(CHANNEL, "A speaker asks for no AIs", NotificationManager.IMPORTANCE_HIGH).apply {
                    description = "Asks whether to leave when a speaker asks for a session without AIs: LEAVE works " +
                        "from the lock screen"
                    lockscreenVisibility = Notification.VISIBILITY_PUBLIC
                    enableVibration(true)
                    vibrationPattern = WARNING
                },
            )
        }
        if (manager.getNotificationChannel(CHANNEL_QUIET) != null) manager.deleteNotificationChannel(CHANNEL_QUIET)
    }

    /** The ask's strong haptic, in front only. */
    private fun buzz(context: Context) {
        runCatching {
            context.getSystemService(VibratorManager::class.java)?.defaultVibrator
                ?.vibrate(VibrationEffect.createWaveform(WARNING, -1))
        }
    }
}

/** LEAVE on an ask's notification: the card's LEAVE, run without opening the app (the lock screen included). */
class AskReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != AskAlerts.ACTION_LEAVE) return
        val key = intent.getStringExtra(AskAlerts.EXTRA_KEY) ?: return
        val scope = intent.getStringExtra(AskAlerts.EXTRA_SCOPE) ?: return
        Familiar.askAlertAnswered(leave = true, key = key, scope = scope)
    }
}
