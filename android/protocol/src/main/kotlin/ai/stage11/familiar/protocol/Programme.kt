package ai.stage11.familiar.protocol

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.longOrNull
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.Locale
import kotlin.math.ceil

/**
 * *(w17)* The conference's programme as the phone keeps it (`GET /schedule`, PROTOCOL.md "The programme"), read as
 * `ios/Familiar/Programme.swift` reads it: an unknown key is ignored, a value of the wrong type reads as empty, and a
 * session or speaker that cannot be read costs itself only, never the programme.
 */
data class Programme(
    /** 16 hex characters naming the content; the server's `ETag` is `"<version>"`. */
    val version: String,
    val event: String,
    /** The conference's clock: a session's `date` is its day there. */
    val zone: String,
    /** When the schedule was read from the conference's site, as the file writes it (`2026-12-02 22:55 PST`). */
    val read: String,
    val days: List<ProgrammeDay>,
    val speakers: List<ProgrammeSpeaker>,
) {
    val sessions: List<ProgrammeSession> get() = days.flatMap { it.sessions }
    val isEmpty: Boolean get() = days.all { it.sessions.isEmpty() }
    val zoneId: ZoneId get() = runCatching { ZoneId.of(zone) }.getOrDefault(ZoneId.of(CONFERENCE_ZONE))

    fun speaker(slug: String): ProgrammeSpeaker? = speakers.firstOrNull { it.slug == slug }

    companion object {
        const val CONFERENCE_ZONE = "America/Los_Angeles"

        /** The programme as the server sent it, read; null when it is not JSON or holds no programme at all. */
        fun parse(text: String): Programme? {
            val o = runCatching { Json.parseToJsonElement(text) }.getOrNull() as? JsonObject ?: return null
            val programme = Programme(
                version = o.str("version").orEmpty(),
                event = o.str("event").orEmpty(),
                zone = o.str("zone")?.takeIf { it.isNotEmpty() } ?: CONFERENCE_ZONE,
                read = o.str("read").orEmpty(),
                days = o.objects("days").mapNotNull(ProgrammeDay::of),
                speakers = o.objects("speakers").mapNotNull(ProgrammeSpeaker::of),
            )
            return programme.takeUnless { it.isEmpty }
        }
    }
}

/** One day: `2026-12-04`, `Friday December 4`, its sessions in order of start. */
data class ProgrammeDay(val date: String, val name: String, val sessions: List<ProgrammeSession>) {
    companion object {
        fun of(o: JsonObject): ProgrammeDay? {
            val sessions = o.objects("sessions").mapNotNull(ProgrammeSession::of)
            // A day with no date of its own is its first session's.
            val date = o.str("date")?.takeIf { it.isNotEmpty() } ?: sessions.firstOrNull()?.date ?: return null
            if (date.isEmpty()) return null
            return ProgrammeDay(date, o.str("name").orEmpty(), sessions)
        }
    }
}

/** A name on a session: `slug` is their entry in the people file, null for someone it does not have. */
data class ProgrammeName(val name: String, val slug: String?) {
    companion object {
        fun of(o: JsonObject): ProgrammeName? {
            val slug = o.str("slug")?.takeIf { it.isNotEmpty() }
            val name = o.str("name").orEmpty()
            if (name.isEmpty() && slug == null) return null
            return ProgrammeName(name.ifEmpty { slug!! }, slug)
        }
    }
}

/**
 * One row of the programme (`tba` rows included; `parallel` umbrellas never come). A session with no end runs 30
 * minutes.
 */
data class ProgrammeSession(
    val id: String,
    val date: String,
    val start: String,
    val startsAt: Instant,
    val endsAt: Instant?,
    val stage: String,
    val kind: String,
    val title: String,
    val topic: String,
    val speakers: List<ProgrammeName>,
) {
    /** When it is over: its end, or 30 minutes after its start when it has none (or an end before its start). */
    val until: Instant get() = endsAt?.takeIf { it > startsAt } ?: startsAt.plusSeconds(DEFAULT_LENGTH_S)

    fun isOn(now: Instant): Boolean = startsAt <= now && now < until
    fun isOver(now: Instant): Boolean = until <= now

    /** A row's second line: the topic when there is one, else the title. */
    val headline: String get() = topic.ifEmpty { title }

    /** A row's third line: every speaker, unless the title is only the one speaker's name (not written twice). */
    val named: List<ProgrammeName>
        get() {
            if (speakers.size == 1 && topic.isEmpty()) {
                val t = words(title)
                if (t.isNotEmpty() && words(speakers[0].name).containsAll(t)) return emptyList()
            }
            return speakers
        }

    /** The stage as a row says it: `STAGE 2`, `MAIN HALL`, `ALL STAGES` for three stages or more. */
    val stageWords: String
        get() {
            val parts = stage.split(',', '&', '+', '/', ';').flatMap { it.split(" and ") }
                .map { it.trim() }.filter { it.isNotEmpty() }
            return if (parts.size >= 3) "ALL STAGES" else stage.uppercase(Locale.US)
        }

    companion object {
        const val DEFAULT_LENGTH_S = 30L * 60

        fun of(o: JsonObject): ProgrammeSession? {
            val day = o.str("date").orEmpty()
            val from = o.str("start").orEmpty()
            val to = o.str("end")?.takeIf { it.isNotEmpty() }
            // The instant as written, else the day and the 24-hour start on the conference's clock: a session with
            // neither is the one thing that cannot be shown, and costs only itself.
            val begins = Clock.parse(o.str("starts_at")) ?: wall(day, from) ?: return null
            val ends = Clock.parse(o.str("ends_at")) ?: to?.let { wall(day, it) }
            val date = day.ifEmpty { Clock.format(begins, "yyyy-MM-dd", ZoneId.of(Programme.CONFERENCE_ZONE)) }
            val stage = o.str("stage").orEmpty()
            val id = o.str("id")?.takeIf { it.isNotEmpty() }
                ?: (o["id"] as? JsonPrimitive)?.takeIf { !it.isString }?.longOrNull?.toString()
                ?: "${date}T$from/$stage"
            return ProgrammeSession(
                id = id, date = date, start = from, startsAt = begins, endsAt = ends, stage = stage,
                kind = o.str("kind")?.takeIf { it.isNotEmpty() } ?: "talk", title = o.str("title").orEmpty(),
                topic = o.str("topic").orEmpty(), speakers = o.objects("speakers").mapNotNull(ProgrammeName::of),
            )
        }

        private fun words(text: String): Set<String> =
            text.lowercase(Locale.US).split(Regex("[^\\p{L}\\p{N}]+")).filter { it.isNotEmpty() }.toSet()

        private fun wall(date: String, hhmm: String): Instant? {
            if (date.isEmpty() || hhmm.isEmpty()) return null
            return runCatching {
                LocalDateTime.parse("$date $hhmm", DateTimeFormatter.ofPattern("yyyy-MM-dd H:mm", Locale.US))
                    .atZone(ZoneId.of(Programme.CONFERENCE_ZONE)).toInstant()
            }.getOrNull()
        }
    }
}

/**
 * A speaker the people file knows: one line on who they are, their sessions, and their person exactly as a `person`
 * card carries it, so their page opens from the programme alone, with no network.
 */
data class ProgrammeSpeaker(
    val slug: String,
    val name: String,
    val line: String,
    val status: String?,
    val sessions: List<String>,
    val person: Person,
) {
    companion object {
        fun of(o: JsonObject): ProgrammeSpeaker? {
            val slug = o.str("slug")?.takeIf { it.isNotEmpty() } ?: return null
            val name = o.str("name")?.takeIf { it.isNotEmpty() } ?: slug
            val line = o.str("line").orEmpty()
            val status = o.str("status")?.takeIf { it.isNotEmpty() }
            val photo = o.str("photo_url")?.takeIf { it.isNotEmpty() }
            val p = o.obj("person")
            val person = Person(
                slug = slug,
                name = p?.str("name")?.takeIf { it.isNotEmpty() } ?: name,
                oneLine = p?.str("one_line")?.takeIf { it.isNotEmpty() } ?: line,
                lookFor = p?.str("look_for").orEmpty(),
                heardAs = null,
                photoUrl = photo,
                speaking = p?.str("speaking"),
                status = p?.str("status") ?: status,
                links = p?.objects("links").orEmpty().mapNotNull { l ->
                    val url = l.str("url") ?: return@mapNotNull null
                    WebLink(l.str("kind") ?: "other", url, l.str("label"))
                },
            )
            val sessions = (o["sessions"] as? JsonArray).orEmpty().mapNotNull {
                (it as? JsonPrimitive)?.let { v -> if (v.isString) v.content else v.longOrNull?.toString() }
            }
            return ProgrammeSpeaker(slug, name, line, status, sessions, person)
        }
    }
}

private fun JsonObject.objects(key: String): List<JsonObject> = array(key).orEmpty().mapNotNull { it as? JsonObject }

/** Instants as the server writes them, and as the phone shows them (always `Locale.US`, the iPhone's en_US_POSIX). */
object Clock {
    /** ISO 8601 with an offset, or an instant in `Z`; null for anything else. */
    fun parse(text: String?): Instant? {
        val t = text?.trim().orEmpty()
        if (t.isEmpty()) return null
        return runCatching { OffsetDateTime.parse(t).toInstant() }.getOrNull()
            ?: runCatching { Instant.parse(t) }.getOrNull()
    }

    fun format(at: Instant, pattern: String, zone: ZoneId): String =
        DateTimeFormatter.ofPattern(pattern, Locale.US).withZone(zone).format(at)

    /** A recording's length as recorders show it: `MM:SS` under an hour, then `H:MM:SS`. */
    fun duration(seconds: Long): String {
        val s = seconds.coerceAtLeast(0)
        return if (s < 3_600) "%02d:%02d".format(s / 60, s % 60) else "%d:%02d:%02d".format(s / 3_600, s / 60 % 60, s % 60)
    }

    /** When a session began: `11:33 PM` the same day, else `THU 11:33 PM`. */
    fun beganAt(began: Instant, now: Instant, zone: ZoneId): String {
        val clock = format(began, "h:mm a", zone)
        val same = began.atZone(zone).toLocalDate() == now.atZone(zone).toLocalDate()
        return (if (same) clock else "${format(began, "EEE", zone)} $clock").uppercase(Locale.US)
    }
}

/**
 * A talk's time as the phone shows it (`ios/Familiar/Talks.swift` `TalkTime`): how long until it starts, on the
 * phone's clock.
 */
object TalkTime {
    /**
     * `in 2 d` from 48 hours, `in 21 h` from 2 hours, `in 1 h 25 min` from 1 hour, `in 25 min` under that (whole
     * minutes, rounded up, so never `in 0 min`); `now` while it runs and `ended` after.
     */
    fun countdown(startsAt: Instant, over: Instant, now: Instant): String {
        if (over <= now) return "ended"
        if (startsAt <= now) return "now"
        val minutes = ceil(ChronoUnit.MILLIS.between(now, startsAt) / 60_000.0).toLong()
        return when {
            minutes < 60 -> "in $minutes min"
            minutes < 120 -> if (minutes == 60L) "in 1 h" else "in 1 h ${minutes - 60} min"
            minutes < 48 * 60 -> "in ${minutes / 60} h"
            else -> "in ${minutes / (24 * 60)} d"
        }
    }

    fun countdown(session: ProgrammeSession, now: Instant): String = countdown(session.startsAt, session.until, now)

    /** `5:00 PM`. */
    fun clock(at: Instant, zone: ZoneId): String = Clock.format(at, "h:mm a", zone)

    /** `Today`, `Tomorrow`, `Yesterday`, `Sat`, or `Sat Dec 12` beyond six days either way. */
    fun day(at: Instant, now: Instant, zone: ZoneId): String {
        val days = ChronoUnit.DAYS.between(now.atZone(zone).toLocalDate(), at.atZone(zone).toLocalDate())
        return when (days) {
            0L -> "Today"
            1L -> "Tomorrow"
            -1L -> "Yesterday"
            else -> Clock.format(at, if (kotlin.math.abs(days) <= 6) "EEE" else "EEE MMM d", zone)
        }
    }

    /**
     * The next moment anything shown of `sessions` can change after `now`: a countdown's next whole minute, a start,
     * an end, or midnight on `zone`'s clock. Null when there is none.
     */
    fun nextChange(sessions: List<ProgrammeSession>, now: Instant, zone: ZoneId): Instant? {
        if (sessions.isEmpty()) return null
        val next = mutableListOf<Instant>()
        for (s in sessions) {
            if (now < s.startsAt) {
                val left = ChronoUnit.MILLIS.between(now, s.startsAt) / 1000.0
                val steps = ceil(left / 60) - 1        // the countdown changes as `left` reaches 60 x steps
                next += s.startsAt.minusMillis((60_000 * maxOf(0.0, steps)).toLong())
            } else if (now < s.until) {
                next += s.until
            }
        }
        next += ScheduleBoard.midnight(now, zone)
        return next.filter { it > now }.minOrNull()
    }
}

/**
 * The list as the Schedule draws it for one day at one moment (`ios/Familiar/Programme.swift` `ScheduleBoard`).
 * Today: `EARLIER` (what has ended), `A · NOW` (the latest to start first), `B · NEXT` (every session at the earliest
 * start to come, by stage), `C · LATER` (by start, then stage); it rests with NOW at the top (NEXT when nothing is on).
 * Another day, or today once all has ended: one zone, `A · SATURDAY · 31`, from the top. A zone with nothing in it is
 * left out. Made on open, on a day tap, at the front and on `↑ UPDATED`; never in between, so nothing moves.
 */
data class ScheduleBoard(
    val version: String,
    val day: String,
    /** Whether the day shown was today when it was drawn, and the moment it was drawn. */
    val today: Boolean,
    val at: Instant,
    val zones: List<Zone>,
) {
    enum class Kind(val word: String) { EARLIER("earlier"), NOW("now"), NEXT("next"), LATER("later"), DAY("day") }

    data class Zone(val kind: Kind, val rows: List<ProgrammeSession>) {
        /** `A`, `B`, `C`; none for EARLIER. */
        val letter: String?
            get() = when (kind) {
                Kind.EARLIER -> null
                Kind.NOW, Kind.DAY -> "A"
                Kind.NEXT -> "B"
                Kind.LATER -> "C"
            }

        /** What a row in it is: `ended`, `now`, `next`, `later`. */
        val state: String
            get() = when (kind) {
                Kind.EARLIER -> "ended"
                Kind.NOW -> "now"
                Kind.NEXT -> "next"
                Kind.LATER, Kind.DAY -> "later"
            }
    }

    val rows: List<ProgrammeSession> get() = zones.flatMap { it.rows }

    /** The zone the list rests with at its top; null for the top of the list. */
    val rest: Kind?
        get() = when {
            zones.any { it.kind == Kind.NOW } -> Kind.NOW
            zones.any { it.kind == Kind.NEXT } -> Kind.NEXT
            else -> null
        }

    /** What a row was when the list was drawn: its zone's; in a day's one zone, its own. */
    fun state(session: ProgrammeSession, zone: Zone): String {
        if (zone.kind != Kind.DAY) return zone.state
        return if (session.isOver(at)) "ended" else if (session.isOn(at)) "now" else "later"
    }

    /** The zone's caption: `EARLIER · 5`, `NOW · 2`, `NEXT · IN 12 MIN`, `LATER · 9`, `SATURDAY · 31`. */
    fun caption(zone: Zone, now: Instant): String = when (zone.kind) {
        Kind.EARLIER -> "EARLIER · ${zone.rows.size}"
        Kind.NOW -> "NOW · ${zone.rows.size}"
        Kind.NEXT -> "NEXT · " + (zone.rows.firstOrNull()?.let { TalkTime.countdown(it, now) } ?: "").uppercase(Locale.US)
        Kind.LATER -> "LATER · ${zone.rows.size}"
        Kind.DAY -> "${dayWords(day, "EEEE")} · ${zone.rows.size}"
    }

    companion object {
        private val byStart = compareBy<ProgrammeSession>({ it.startsAt }, { it.stage }, { it.id })

        fun make(programme: Programme, day: String, now: Instant): ScheduleBoard {
            val sessions = programme.days.firstOrNull { it.date == day }?.sessions.orEmpty()
            val isToday = day == dateOf(now, programme.zoneId)
            val ordered = sessions.sortedWith(byStart)
            if (!isToday || sessions.none { !it.isOver(now) }) {
                return ScheduleBoard(programme.version, day, isToday, now,
                                     if (ordered.isEmpty()) emptyList() else listOf(Zone(Kind.DAY, ordered)))
            }
            val earlier = ordered.filter { it.isOver(now) }
            val on = ordered.filter { it.isOn(now) }
                .sortedWith(compareByDescending<ProgrammeSession> { it.startsAt }.thenBy { it.stage }.thenBy { it.id })
            val ahead = ordered.filter { it.startsAt > now }
            val first = ahead.firstOrNull()?.startsAt
            val next = ahead.filter { it.startsAt == first }.sortedWith(compareBy({ it.stage }, { it.id }))
            val later = ahead.filter { it.startsAt != first }
            val zones = listOf(Zone(Kind.EARLIER, earlier), Zone(Kind.NOW, on), Zone(Kind.NEXT, next),
                               Zone(Kind.LATER, later)).filter { it.rows.isNotEmpty() }
            return ScheduleBoard(programme.version, day, true, now, zones)
        }

        /** The day the Schedule opens on: today, else the first day to come, else the last. */
        fun openingDay(programme: Programme, now: Instant): String? {
            val dates = programme.days.map { it.date }.filter { it.isNotEmpty() }
            val today = dateOf(now, programme.zoneId)
            return dates.firstOrNull { it >= today } ?: dates.lastOrNull()
        }

        /** The date of `now` on `zone`'s clock: `2026-12-05`. */
        fun dateOf(now: Instant, zone: ZoneId): String = Clock.format(now, "yyyy-MM-dd", zone)

        /** A day's weekday and number, `FRI 4` (`EEE d`); its weekday alone, `FRI`, `FRIDAY`. */
        fun dayWords(date: String, pattern: String): String =
            runCatching { LocalDate.parse(date).format(DateTimeFormatter.ofPattern(pattern, Locale.US)) }
                .getOrDefault(date).uppercase(Locale.US)

        /** When a session runs: `3:30–4:00 PM`, `11:30 AM–12:30 PM`; its start alone with no end. */
        fun span(session: ProgrammeSession, zone: ZoneId): String {
            val a = TalkTime.clock(session.startsAt, zone)
            val end = session.endsAt?.takeIf { it > session.startsAt } ?: return a
            val b = TalkTime.clock(end, zone)
            return if (a.takeLast(2) == b.takeLast(2)) "${a.dropLast(3)}–$b" else "$a–$b"
        }

        /**
         * The Schedule row's value, never blank: `2 ON NOW`; nothing on, `NEXT 4:00 PM` today or `NEXT FRI 2:45 PM`;
         * after the last session `ENDED`; with no programme `NOT ON THIS PHONE`.
         */
        fun door(programme: Programme?, now: Instant): String {
            if (programme == null || programme.isEmpty) return "NOT ON THIS PHONE"
            val zone = programme.zoneId
            val sessions = programme.sessions
            val on = sessions.count { it.isOn(now) }
            if (on > 0) return "$on ON NOW"
            val next = sessions.filter { it.startsAt > now }.minByOrNull { it.startsAt } ?: return "ENDED"
            val clock = TalkTime.clock(next.startsAt, zone)
            if (TalkTime.day(next.startsAt, now, zone) == "Today") return "NEXT $clock"
            return "NEXT ${Clock.format(next.startsAt, "EEE", zone).uppercase(Locale.US)} $clock"
        }

        /**
         * The next moment after `now` the Schedule row's value can change: a session's start or end, or midnight on
         * the conference's clock. Null with no programme, and after the last end.
         */
        fun doorChange(programme: Programme?, now: Instant): Instant? {
            programme ?: return null
            val first = programme.sessions.flatMap { listOf(it.startsAt, it.until) }.filter { it > now }.minOrNull()
                ?: return null
            return minOf(midnight(now, programme.zoneId), first)
        }

        /** The next midnight after `now` on `zone`'s clock: when today's square moves to the next day's cell. */
        fun midnight(now: Instant, zone: ZoneId): Instant =
            now.atZone(zone).toLocalDate().plusDays(1).atStartOfDay(zone).toInstant()

        /**
         * The list's last line: `AS OF WED 10:57 PM · 57 SESSIONS`, when the programme was read (the server's `read`;
         * when it does not say, when this phone stored it), on the conference's clock.
         */
        fun asOf(programme: Programme, storedAt: Instant?): String {
            val count = programme.sessions.size
            val sessions = if (count == 1) "1 SESSION" else "$count SESSIONS"
            val zone = programme.zoneId
            val at = readAt(programme.read, zone) ?: storedAt ?: return sessions
            return "AS OF ${Clock.format(at, "EEE h:mm a", zone).uppercase(Locale.US)} · $sessions"
        }

        /** `2026-12-02 22:55 PST` (or ISO 8601) as an instant, the wall time read on the conference's clock. */
        fun readAt(read: String, zone: ZoneId): Instant? {
            Clock.parse(read)?.let { return it }
            val m = Regex("""^\s*(\d{4}-\d{2}-\d{2})[ T](\d{1,2}):(\d{2})""").find(read) ?: return null
            val (date, h, mm) = m.destructured
            return runCatching {
                LocalDateTime.parse("$date $h:$mm", DateTimeFormatter.ofPattern("yyyy-MM-dd H:mm", Locale.US))
                    .atZone(zone).toInstant()
            }.getOrNull()
        }
    }
}
