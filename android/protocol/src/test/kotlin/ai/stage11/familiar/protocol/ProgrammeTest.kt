package ai.stage11.familiar.protocol

import java.time.Instant
import java.time.OffsetDateTime
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull

/** The Schedule's model, read and drawn as the iPhone's (`ios/Familiar/Programme.swift`, `ScheduleProbes`). */
class ProgrammeTest {
    private fun at(text: String): Instant = OffsetDateTime.parse(text).toInstant()

    private fun session(id: Any, date: String, start: String, end: String?, stage: String, title: String,
                        topic: String = "", speakers: String = "[]"): String {
        val idJson = if (id is String) "\"$id\"" else id.toString()
        val endJson = if (end == null) "null" else "\"$end\""
        val endsAt = if (end == null) "null" else "\"${date}T$end:00-08:00\""
        return """{"id": $idJson, "date": "$date", "start": "$start", "end": $endJson,
            "starts_at": "${date}T$start:00-08:00", "ends_at": $endsAt, "stage": "$stage", "kind": "talk",
            "title": "$title", "label": "$title", "topic": "$topic", "speakers": $speakers}"""
    }

    private val one = """[{"name": "Ines Okafor", "slug": "ines-okafor"}]"""
    private val three = """[{"name": "Ines Okafor", "slug": "ines-okafor"}, {"name": "Bram Solheim", "slug": null},
        {"name": "Osric Adeyemi", "slug": "osric-adeyemi"}]"""

    private val text = """{
      "version": "acb2eded8b1bbcfe", "event": "Synthetic Gathering", "zone": "America/Los_Angeles",
      "read": "2026-12-02 22:57 PST", "source": "x", "unknown": [1, 2],
      "days": [
        {"date": "2026-12-04", "name": "Friday December 4", "sessions": [
          ${session("101", "2026-12-04", "14:00", "16:00", "Main hall", "Arrival and badges")},
          ${session(102, "2026-12-04", "16:00", "16:45", "Stage 1", "Ines Okafor", speakers = one)},
          ${session("103", "2026-12-04", "16:30", "17:00", "Stage 2", "Tidal Clocks", speakers = three)},
          ${session("104", "2026-12-04", "17:00", "17:20", "Stage 2", "Paper Batteries")},
          ${session("105", "2026-12-04", "17:00", "17:20", "Stage 1", "Shared Memory")},
          ${session("106", "2026-12-04", "18:00", null, "Stage 1, Stage 2 and Stage 3", "Dinner")},
          {"id": "broken", "title": "No start at all"}
        ]},
        {"date": "2026-12-05", "name": "Saturday December 5", "sessions": [
          ${session("201", "2026-12-05", "11:30", "12:30", "Stage 2", "Morning Talk", "Rivers")}
        ]},
        {"name": "no date and no sessions", "sessions": []}
      ],
      "speakers": [
        {"slug": "ines-okafor", "name": "Ines Okafor", "line": "Runs a tide lab.", "status": null, "photo": true,
         "sessions": ["102"], "photo_url": "/people/ines-okafor/photo",
         "person": {"slug": "ines-okafor", "name": "Ines Okafor", "one_line": "Runs a tide lab, on the coast.",
                    "links": [{"kind": "profile", "url": "https://example.org/ines", "label": "Profile"}]}},
        {"slug": "osric-adeyemi", "name": "Osric Adeyemi", "line": "Builds paper batteries.", "sessions": [103]},
        {"name": "No slug"}
      ]
    }"""

    private val programme = Programme.parse(text)!!

    @Test
    fun readsLenientlyAndABadEntryCostsOnlyItself() {
        assertEquals("acb2eded8b1bbcfe", programme.version)
        assertEquals(listOf("2026-12-04", "2026-12-05"), programme.days.map { it.date })
        assertEquals(6, programme.days[0].sessions.size)                   // the session with no start is left out
        assertEquals("102", programme.days[0].sessions[1].id)              // a number as its digits
        assertEquals(listOf("ines-okafor", "osric-adeyemi"), programme.speakers.map { it.slug })
        val ines = programme.speaker("ines-okafor")!!
        assertEquals("Runs a tide lab, on the coast.", ines.person.oneLine)
        assertEquals("/people/ines-okafor/photo", ines.person.photoUrl)
        assertEquals(1, ines.person.links.size)
        assertEquals("Builds paper batteries.", programme.speaker("osric-adeyemi")!!.person.oneLine)
        assertEquals(listOf("103"), programme.speaker("osric-adeyemi")!!.sessions)
        assertNull(Programme.parse("not json"))
        assertNull(Programme.parse("""{"version": "x", "days": []}"""))
    }

    @Test
    fun rowsSayWhoWhereAndWhenAsTheIphoneDoes() {
        val (badges, ines, tidal, _, _, dinner) = programme.days[0].sessions
        val zone = programme.zoneId
        assertEquals(emptyList(), ines.named)                              // the title is only the one name
        assertEquals(3, tidal.named.size)
        assertEquals("MAIN HALL", badges.stageWords)
        assertEquals("ALL STAGES", dinner.stageWords)
        assertEquals("2:00–4:00 PM", ScheduleBoard.span(badges, zone))
        assertEquals("6:00 PM", ScheduleBoard.span(dinner, zone))          // no end: its start alone
        assertEquals(at("2026-12-04T18:30:00-08:00"), dinner.until)        // and it runs 30 minutes
        val morning = programme.days[1].sessions[0]
        assertEquals("11:30 AM–12:30 PM", ScheduleBoard.span(morning, zone))
        assertEquals("Rivers", morning.headline)
        assertEquals("FRI 4", ScheduleBoard.dayWords("2026-12-04", "EEE d"))
        assertEquals("SATURDAY", ScheduleBoard.dayWords("2026-12-05", "EEEE"))
    }

    @Test
    fun countdownsReadAsTheCardsDo() {
        val s = at("2026-12-04T16:00:00-08:00")
        val e = at("2026-12-04T17:00:00-08:00")
        fun c(now: String) = TalkTime.countdown(s, e, at(now))
        assertEquals("in 1 min", c("2026-12-04T15:59:59-08:00"))
        assertEquals("in 25 min", c("2026-12-04T15:35:00-08:00"))
        assertEquals("in 1 h", c("2026-12-04T15:00:00-08:00"))
        assertEquals("in 1 h 25 min", c("2026-12-04T14:35:00-08:00"))
        assertEquals("in 21 h", c("2026-12-03T19:00:00-08:00"))
        assertEquals("in 2 d", c("2026-12-02T16:00:00-08:00"))
        assertEquals("now", c("2026-12-04T16:00:00-08:00"))
        assertEquals("ended", c("2026-12-04T17:00:00-08:00"))
        // The next change is the next whole minute of the countdown.
        val next = TalkTime.nextChange(listOf(programme.days[0].sessions[1]), at("2026-12-04T15:57:55-08:00"),
                                       programme.zoneId)
        assertEquals(at("2026-12-04T15:58:00-08:00"), next)
    }

    @Test
    fun todayIsDrawnInZonesAndRestsOnNow() {
        val now = at("2026-12-04T16:40:00-08:00")
        val board = ScheduleBoard.make(programme, "2026-12-04", now)
        assertEquals(listOf(ScheduleBoard.Kind.EARLIER, ScheduleBoard.Kind.NOW, ScheduleBoard.Kind.NEXT,
                            ScheduleBoard.Kind.LATER), board.zones.map { it.kind })
        assertEquals(listOf("101"), board.zones[0].rows.map { it.id })
        assertEquals(listOf("103", "102"), board.zones[1].rows.map { it.id })   // the latest to start first
        assertEquals(listOf("105", "104"), board.zones[2].rows.map { it.id })   // by stage
        assertEquals(listOf("106"), board.zones[3].rows.map { it.id })
        assertEquals(ScheduleBoard.Kind.NOW, board.rest)
        assertEquals(listOf(null, "A", "B", "C"), board.zones.map { it.letter })
        assertEquals("NEXT · IN 20 MIN", board.caption(board.zones[2], now))
        assertEquals("EARLIER · 1", board.caption(board.zones[0], now))
        // Nothing on: it rests on NEXT.
        val gap = ScheduleBoard.make(programme, "2026-12-04", at("2026-12-04T17:45:00-08:00"))
        assertEquals(ScheduleBoard.Kind.NEXT, gap.rest)
    }

    @Test
    fun anotherDayIsOneZoneFromTheTop() {
        val board = ScheduleBoard.make(programme, "2026-12-05", at("2026-12-04T16:40:00-08:00"))
        assertEquals(listOf(ScheduleBoard.Kind.DAY), board.zones.map { it.kind })
        assertNull(board.rest)
        assertEquals("SATURDAY · 1", board.caption(board.zones[0], board.at))
        // Today once all has ended: one zone too.
        val late = ScheduleBoard.make(programme, "2026-12-04", at("2026-12-04T23:00:00-08:00"))
        assertEquals(listOf(ScheduleBoard.Kind.DAY), late.zones.map { it.kind })
        assertEquals("ended", late.state(late.rows[0], late.zones[0]))
    }

    @Test
    fun opensOnTodayElseTheNearestDay() {
        assertEquals("2026-12-04", ScheduleBoard.openingDay(programme, at("2026-12-01T09:00:00-08:00")))
        assertEquals("2026-12-05", ScheduleBoard.openingDay(programme, at("2026-12-05T09:00:00-08:00")))
        assertEquals("2026-12-05", ScheduleBoard.openingDay(programme, at("2026-12-09T09:00:00-08:00")))
    }

    @Test
    fun theDoorAndTheLastLineSayWhatTheIphoneSays() {
        assertEquals("NOT ON THIS PHONE", ScheduleBoard.door(null, at("2026-12-04T16:40:00-08:00")))
        assertEquals("2 ON NOW", ScheduleBoard.door(programme, at("2026-12-04T16:40:00-08:00")))
        assertEquals("NEXT 6:00 PM", ScheduleBoard.door(programme, at("2026-12-04T17:45:00-08:00")))
        assertEquals("NEXT FRI 2:00 PM", ScheduleBoard.door(programme, at("2026-12-03T22:00:00-08:00")))
        assertEquals("ENDED", ScheduleBoard.door(programme, at("2026-12-06T09:00:00-08:00")))
        assertEquals("AS OF WED 10:57 PM · 7 SESSIONS", ScheduleBoard.asOf(programme, null))
        val noRead = programme.copy(read = "")
        assertEquals("7 SESSIONS", ScheduleBoard.asOf(noRead, null))
        assertNotNull(ScheduleBoard.doorChange(programme, at("2026-12-04T16:40:00-08:00")))
        assertNull(ScheduleBoard.doorChange(programme, at("2026-12-06T09:00:00-08:00")))
    }

    @Test
    fun theLeftOpenScreenSaysWhenAndHowLong() {
        val zone = programme.zoneId
        assertEquals("11:33 PM", Clock.beganAt(at("2026-12-03T23:33:00-08:00"), at("2026-12-03T23:50:00-08:00"), zone))
        assertEquals("THU 11:33 PM", Clock.beganAt(at("2026-12-03T23:33:00-08:00"), at("2026-12-04T08:00:00-08:00"), zone))
        assertEquals("04:05", Clock.duration(245))
        assertEquals("1:00:05", Clock.duration(3_605))
    }

    private operator fun <T> List<T>.component6(): T = this[5]
}
