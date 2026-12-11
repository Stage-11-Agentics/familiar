package ai.stage11.familiar.protocol

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.abs

// (w15, W17 Pixel Rules) The conference's rules on the phone (PROTOCOL.md, "The conference's rules on the phone";
// ios/Familiar/Rules.swift is the model). The organisers asked that an agent show a badge while it listens, so people
// know they may be recorded, and that AI agents leave a session when a speaker asks. Atin, Dec 3, 9:16 AM: Familiar
// never leaves on its own: a card asks, and his tap leaves. Everything before the leave stays a normal recording; coming back is his tap only.
//
// Where an ask comes from on the Pixel: the server's `no_ais_ask` event only (`by` `server`, heard in the transcript,
// or `schedule`, a talk the programme marks without AIs), which reaches the phone whenever its link is up and is held
// by the server until answered. The iPhone also reads its own on-device words (`by` `phone`, offline); the Pixel has
// no speech recognizer (GrapheneOS ships none), so that source is not built here (the Familiar Captain's ruling, Dec 3).
// An ask with `by` `phone` is still read and shown as any, should one ever come.

/** The talk a request is about, as the server names it (`talk` on `no_ais_ask` and `ai_out`). */
data class RulesTalk(
    val title: String? = null,
    val stage: String? = null,
    val startsAt: String? = null,
    val endsAt: String? = null,
    /** Its scheduled end, or 30 minutes after its start: BACK ON THE RECORD asks first before it. */
    val until: String? = null,
) {
    fun toJson(): JsonObject = buildJsonObject {
        opt("title", title); opt("stage", stage); opt("starts_at", startsAt); opt("ends_at", endsAt); opt("until", until)
    }

    companion object {
        fun from(o: JsonObject?): RulesTalk? = o?.let {
            RulesTalk(it.str("title"), it.str("stage"), it.str("starts_at"), it.str("ends_at"), it.str("until"))
        }
    }
}

enum class AskAnswer(val value: String) { LEFT("left"), STAYED("stayed") }

/**
 * A request for no AIs, asked of him on a card of the phone's own (kind `no_ais_ask`, ids `ask1`, `ask2`...): LEAVE
 * goes off the record with the reason, STAY sends `no_ais_stay`. Kept with the card in the session's feed file (`ask`
 * in its JSON), so a relaunch shows it as he left it. Never one of the server's cards: never rated, never `rendered`.
 */
data class NoAIsAsk(
    /** `phone`, `server` or `schedule`. */
    val by: String,
    val heard: String? = null,
    /** When the request was made (`requested_at`), else the event's `at`. */
    val at: String? = null,
    val talk: RulesTalk? = null,
    val answer: AskAnswer? = null,
    val answeredAt: String? = null,
    /** The server's id for this ask: the same in its replay to a phone that resumes. */
    val eventId: String? = null,
    /** Closed unanswered, nothing sent: the session went off another way, ended, or resumed off the record. */
    val closed: Boolean = false,
) {
    /** Heard in the room (the transcript, or a phone's words), not read from the schedule. */
    val bySpeech: Boolean get() = by != "schedule"

    /** Waiting for his answer: LEAVE and STAY are live. */
    val open: Boolean get() = answer == null && !closed

    /**
     * The same request as `shown`, an ask this session already raised (open, answered or closed), whenever this one
     * arrives: the same `id`; a speech ask made within [SAME_REQUEST_MS] of a speech ask (by their `at`s; with one
     * unreadable, the same words); a schedule ask with a new id is a new ask; with no ids, one for the same talk.
     */
    fun isSameRequest(shown: NoAIsAsk): Boolean {
        if (eventId != null && shown.eventId != null) {
            if (eventId == shown.eventId) return true
            if (!bySpeech) return false
        }
        if (bySpeech != shown.bySpeech) return false
        if (!bySpeech) return talk?.title == shown.talk?.title && talk?.startsAt == shown.talk?.startsAt
        val made = LocalSession.millis(at)
        val before = LocalSession.millis(shown.at)
        if (made != null && before != null) return abs(made - before) < SAME_REQUEST_MS
        return heard == shown.heard
    }

    /** What LEAVE goes off the record with: when he left, the request's time, the talk's end when known. */
    val leave: NoAIsLeave get() = NoAIsLeave(answeredAt ?: at, talk?.until, heard, by, at)

    /** What LEAVE's `ai_out` and STAY's `no_ais_stay` carry besides their type: `by`, `heard`, `at`. */
    fun fields(): JsonObject = buildJsonObject { put("by", by); opt("heard", heard); opt("at", at) }

    /** The card's words: what was heard, in quotes, or the talk's title. */
    val text: String
        get() = if (bySpeech) {
            heard?.takeIf { it.isNotEmpty() }?.let { "“${RulesText.spoken(it)}”" } ?: RulesText.ASKED_NO_AIS
        } else {
            talk?.title?.takeIf { it.isNotEmpty() } ?: RulesText.TALK_NO_AIS
        }

    /** The mono line under the words: who heard it, or the schedule; then the stage and `UNTIL HH:MM` when known. */
    val line: String
        get() {
            val parts = mutableListOf(
                when (by) {
                    "phone" -> "Heard by the phone"
                    "server" -> "Heard in the transcript"
                    else -> "No AIs on the schedule"
                },
            )
            talk?.stage?.takeIf { it.isNotEmpty() }?.let { parts += if (it.split(",").size >= 3) "All stages" else it }
            LocalSession.millis(talk?.until)?.let { parts += "until ${RulesText.hm(it)}" }
            return parts.joinToString(" · ").uppercase(Locale.ROOT)
        }

    /** The head: `NO AIS · LEAVE? · 14:33` until answered, then `NO AIS · 14:33` (when the card came). */
    fun head(emittedAt: String?): String {
        val time = LocalSession.millis(emittedAt)?.let(RulesText::hm) ?: "—"
        return if (answer == null) "NO AIS · LEAVE? · $time" else "NO AIS · $time"
    }

    /** In the keys' place once answered: `LEFT · 14:33 · OFF THE RECORD` or `STAYED · 14:33`. */
    val answerLine: String
        get() {
            val time = LocalSession.millis(answeredAt)?.let(RulesText::hm) ?: "—"
            return when (answer) {
                AskAnswer.LEFT -> "LEFT · $time · OFF THE RECORD"
                AskAnswer.STAYED -> "STAYED · $time"
                null -> ""
            }
        }

    /** The value of its seam `rules.card.<id>`: `open`, `left`, `stayed` (or `closed`). */
    val state: String get() = answer?.value ?: if (closed) "closed" else "open"

    fun toJson(): JsonObject = buildJsonObject {
        put("by", by); opt("heard", heard); opt("at", at)
        talk?.let { put("talk", it.toJson()) }
        answer?.let { put("answer", it.value) }
        opt("answered_at", answeredAt); opt("event_id", eventId)
        if (closed) put("closed", true)
    }

    /** The card as the feed keeps it (the phone's own JSON, never sent). */
    fun message(id: String, emittedAt: String?): JsonObject = buildJsonObject {
        put("type", "card"); put("id", id); put("kind", KIND); put("text", text); opt("emitted_at", emittedAt)
        put("ask", toJson())
    }

    companion object {
        const val KIND = "no_ais_ask"
        const val ID_PREFIX = "ask"
        /** A speech ask made this close to one already raised is the same request: not shown again. */
        const val SAME_REQUEST_MS = 60_000L

        /** From a `no_ais_ask` event; null for any other message. `now` stands in for a time it lacks. */
        fun from(event: JsonObject, now: String): NoAIsAsk? {
            if (event.str("kind") != KIND) return null
            val by = event.str("by") ?: return null
            return NoAIsAsk(
                by = by,
                heard = event.str("heard")?.takeIf { it.isNotEmpty() },
                at = event.str("requested_at") ?: event.str("at") ?: now,
                talk = RulesTalk.from(event.obj("talk")),
                eventId = event.str("id"),
            )
        }

        /** Back from the feed's JSON (`ask`). */
        fun stored(o: JsonObject?): NoAIsAsk? {
            o ?: return null
            return NoAIsAsk(
                by = o.str("by") ?: return null,
                heard = o.str("heard"),
                at = o.str("at"),
                talk = RulesTalk.from(o.obj("talk")),
                answer = AskAnswer.entries.firstOrNull { it.value == o.str("answer") },
                answeredAt = o.str("answered_at"),
                eventId = o.str("event_id"),
                closed = o.bool("closed") == true,
            )
        }
    }
}

/**
 * Off the record because a speaker asked for no AIs: when he left, the talk's scheduled end, and the request (kept in
 * the local session as `no_ais`, so a relaunch shows it). Nothing is sealed or struck: everything before it stays a
 * normal recording, and coming back is his tap only.
 */
data class NoAIsLeave(
    /** When he left (his LEAVE, or the echo's `at`); null while not known (a reconnect found it out, no leave yet). */
    val leftAt: String? = null,
    val until: String? = null,
    val heard: String? = null,
    /** `phone`, `server`, `schedule` or `tap`. */
    val by: String = "tap",
    /** When the request was made: the `ai_out`'s `at`. */
    val askedAt: String? = null,
) {
    /**
     * BACK ON THE RECORD asks first: before the talk's scheduled end (known and still ahead), or while the leave itself
     * is not yet known. With no talk known, or after its end, one tap brings him back.
     */
    fun asksFirst(nowMillis: Long): Boolean {
        if (leftAt == null) return true
        return LocalSession.millis(until)?.let { nowMillis < it } ?: false
    }

    /**
     * Whether an `ai_out` event with reason `no_ais` is the echo of this leave: its `requested_at` is this leave's
     * `at` to the second (the server writes it in its own offset); with none, the same `by` and words. A leave not yet
     * known takes any echo.
     */
    fun matches(event: JsonObject): Boolean {
        if (event.str("reason") != REASON) return false
        val made = LocalSession.millis(askedAt ?: leftAt) ?: return true
        LocalSession.millis(event.str("requested_at"))?.let { return abs(made - it) < 1_000 }
        return (event.str("by") ?: "tap") == by && event.str("heard") == heard
    }

    /** The fields an `ai_out` carries for a speaker's request. */
    fun fields(into: JsonObjectBuilder) {
        into.put("reason", REASON)
        into.put("by", by)
        into.opt("at", askedAt ?: leftAt)
        into.opt("heard", heard)
    }

    fun toJson(): JsonObject = buildJsonObject {
        opt("left_at", leftAt); opt("until", until); opt("heard", heard); put("by", by); opt("asked_at", askedAt)
    }

    companion object {
        const val REASON = "no_ais"

        fun stored(o: JsonObject?): NoAIsLeave? = o?.let {
            NoAIsLeave(it.str("left_at"), it.str("until"), it.str("heard"), it.str("by") ?: "tap", it.str("asked_at"))
        }

        /** From an `ai_out` event with reason `no_ais` (the echo of his LEAVE), keeping what `known` knew. */
        fun from(event: JsonObject, known: NoAIsLeave?): NoAIsLeave? {
            if (event.str("reason") != REASON) return null
            return NoAIsLeave(
                leftAt = known?.leftAt ?: event.str("at"),
                until = event.obj("talk")?.str("until") ?: known?.until,
                heard = event.str("heard") ?: known?.heard,
                by = event.str("by") ?: known?.by ?: "tap",
                askedAt = known?.askedAt ?: event.str("requested_at"),
            )
        }
    }
}

/** The rules' words, as the iPhone has them (ios/Familiar/Rules.swift `RulesText`). */
object RulesText {
    const val NOTICE = "Off the record: a speaker asked for no AIs"
    const val ASK_BACK = "A speaker asked for no AIs. Back on the record?"
    const val BACK = "BACK ON THE RECORD"
    const val GATE = "Are GregorOvich's and Phosphor's badges showing?"
    const val GATE_NOTE = "The conference asks that an agent's badge show whenever it listens, so the people you talk " +
        "to know they may be recorded."
    const val ASKED_NO_AIS = "A speaker asked for no AIs"
    const val TALK_NO_AIS = "A talk without AIs"
    const val ASK_ABOVE = "↑ LEAVE?"
    /** *(w17, the Pixel's Menu; the iPhone's AskWaiting)* The sheet's bar while an ask waits under it: a tap closes it. */
    const val WAITING = "LEAVE? · CLOSE"
    const val ALERT_TITLE = "No AIs · leave?"
    /** The iPhone's line names the lock screen and his watch; the Pixel has the lock screen. */
    const val NOTIFY_WHY = "When a speaker asks for no AIs, Familiar can ask you on the lock screen, so you can leave " +
        "without opening the app."

    /** The badges confirmed at the day's first Start. */
    val BADGE_AGENTS = listOf("gregorovich", "phosphor")

    /** The words heard as the card quotes them: the list's lower case, with AI and AIs as they are written. */
    fun spoken(heard: String): String = heard.split(" ").joinToString(" ") {
        when (it) {
            "ai" -> "AI"
            "ais" -> "AIs"
            else -> it
        }
    }

    /** `14:33`: 24-hour, on the phone's clock, as every card's head. */
    fun hm(millis: Long, zone: ZoneId = ZoneId.systemDefault()): String =
        DateTimeFormatter.ofPattern("HH:mm").format(Instant.ofEpochMilli(millis).atZone(zone))

    /** `10:42 AM`, on the phone's clock: when he left. */
    fun clock(millis: Long, zone: ZoneId = ZoneId.systemDefault()): String =
        DateTimeFormatter.ofPattern("h:mm a", Locale.US).format(Instant.ofEpochMilli(millis).atZone(zone))

    /** `Left 10:42 AM`, or `Left —` while the leave is not known. */
    fun leftAt(leave: NoAIsLeave): String = LocalSession.millis(leave.leftAt)?.let { "Left ${clock(it)}" } ?: "Left —"

    /** The phone's local day, `yyyy-MM-dd`: the badges are confirmed once a day. */
    fun day(millis: Long, zone: ZoneId = ZoneId.systemDefault()): String =
        Instant.ofEpochMilli(millis).atZone(zone).toLocalDate().toString()

    /** The agent's name in words a neighbour can read. */
    fun agentName(agent: String?): String = if (agent == "phosphor") "Phosphor" else "GregorOvich"

    /** The day's first Start's message: `badge` `{agents, shown}`. */
    fun badge(shown: Boolean): JsonObject = buildJsonObject {
        put("type", "badge")
        put("agents", buildJsonArray { BADGE_AGENTS.forEach { add(kotlinx.serialization.json.JsonPrimitive(it)) } })
        put("shown", shown)
    }
}

/** Puts `value` only when there is one. */
internal fun JsonObjectBuilder.opt(key: String, value: String?) {
    if (value != null) put(key, value)
}
