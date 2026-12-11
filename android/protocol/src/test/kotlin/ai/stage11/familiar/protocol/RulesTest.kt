package ai.stage11.familiar.protocol

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import java.io.File
import java.nio.file.Files
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

/**
 * *(w15)* The organisers' two rules on the Pixel (PROTOCOL.md, "The conference's rules on the phone"; W15's contract for
 * the Pixel): the day's badges, the no-AIs ask card with LEAVE and STAY, coming back, and what survives a lost link or
 * a relaunch. Against a scripted server and a counting platform.
 */
class RulesTest {
    private val root: File = Files.createTempDirectory("familiar-rules").toFile()
    private val made = CopyOnWriteArrayList<Sessions>()

    private class Rig(val sessions: Sessions, val platform: FakePlatform, val server: FakeServer) {
        fun settle() {
            repeat(4) {
                sessions.sync()
                platform.drain()
            }
        }

        val view: View get() = platform.view
        fun item(id: String): Item = view.feed.first { it.id == id }
        val asks: List<Item> get() = view.feed.filter { it.ask != null }
    }

    private fun rig(now: Long = T0): Rig {
        val platform = FakePlatform(now)
        val server = FakeServer()
        val sessions = Sessions(root, platform) { store, listener ->
            SessionEngine(store, server, listener, Phone("test-pixel", "Pixel"), clock = { platform.now })
        }
        made += sessions
        return Rig(sessions, platform, server)
    }

    @AfterTest
    fun closeAll() = made.forEach { it.close() }

    private fun Rig.startLive(sessionId: String = "s-1") {
        sessions.start("ws://test/ws", StartParams())
        settle()
        server.say("""{"type":"started","session_id":"$sessionId","next_sample":0}""")
        server.say("""{"type":"status","ai_out":false}""")
        settle()
    }

    private fun Rig.reconnect(sessionId: String = "s-1", status: String = """{"type":"status","ai_out":false}""",
                              next: Long = 0, spans: String = "[]") {
        server.drop()
        settle()
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        settle()
        server.say("""{"type":"resumed","session_id":"$sessionId","next_sample":$next,"paused_spans":$spans}""")
        server.say(status)
        settle()
    }

    private fun Rig.second(seconds: Int = 1) {
        sessions.audio(platform.input, ByteArray(seconds * Frame.SAMPLE_RATE * 2), System.nanoTime())
        settle()
    }

    private fun at(millis: Long) = LocalSession.at(millis)

    private fun askEvent(id: String, by: String = "server", heard: String? = "no ais in this session please",
                         requestedAt: Long? = T0 + 5_000, talk: String = "null"): String {
        val words = heard?.let { ""","heard":"$it"""" } ?: ""
        val time = requestedAt?.let { ""","requested_at":"${at(it)}"""" } ?: ""
        return """{"type":"event","kind":"no_ais_ask","id":"$id","at":"${at(T0 + 6_000)}","by":"$by"$words$time,""" +
            """"talk":$talk}"""
    }

    private fun talkJson(until: Long, stage: String = "Main Stage") =
        """{"title":"The Commons","stage":"$stage","starts_at":"${at(until - 3_600_000)}",""" +
            """"ends_at":"${at(until)}","until":"${at(until)}"}"""

    // the words ------------------------------------------------------------------------------------------------------

    @Test
    fun `one request is one card, by its id or a speech ask within a minute, and a schedule's new id is a new ask`() {
        val first = NoAIsAsk("server", "no ais please", at(T0), eventId = "e1")
        assertTrue(first.copy(at = at(T0 + 120_000)).isSameRequest(first), "the same id is that ask")
        assertTrue(NoAIsAsk("server", "x", at(T0 + 59_000), eventId = "e2").isSameRequest(first))
        assertFalse(NoAIsAsk("server", "x", at(T0 + 61_000), eventId = "e2").isSameRequest(first))
        assertTrue(NoAIsAsk("phone", "no ais please", "not a time").isSameRequest(first), "an unreadable time: the words")
        val talk = RulesTalk("The Commons", "Main Stage", at(T0), null, at(T0 + 1_800_000))
        val sched = NoAIsAsk("schedule", null, at(T0), talk, eventId = "e3")
        assertFalse(sched.copy(eventId = "e4").isSameRequest(sched), "a schedule ask with a new id is new")
        assertTrue(sched.copy(eventId = null).isSameRequest(sched.copy(eventId = null)), "no ids: the same talk")
        assertFalse(sched.isSameRequest(first))
    }

    @Test
    fun `the card reads as the iPhone's, with quoted words, one mono line, the head and the answer`() {
        val ask = NoAIsAsk("server", "no ais in this session ai", at(T0), RulesTalk(stage = "Stage 1, Stage 2, Stage 3",
            until = at(T0 + 1_800_000)))
        assertEquals("“no AIs in this session AI”", ask.text)
        val hm = RulesText.hm(T0 + 1_800_000)
        assertEquals("HEARD IN THE TRANSCRIPT · ALL STAGES · UNTIL $hm", ask.line)
        assertEquals("NO AIS · LEAVE? · ${RulesText.hm(T0)}", ask.head(at(T0)))
        val left = ask.copy(answer = AskAnswer.LEFT, answeredAt = at(T0))
        assertEquals("LEFT · ${RulesText.hm(T0)} · OFF THE RECORD", left.answerLine)
        assertEquals("NO AIS · ${RulesText.hm(T0)}", left.head(at(T0)))
        assertEquals("STAYED · ${RulesText.hm(T0)}", ask.copy(answer = AskAnswer.STAYED, answeredAt = at(T0)).answerLine)
        assertEquals("NO AIS ON THE SCHEDULE", NoAIsAsk("schedule").line)
        assertEquals(RulesText.TALK_NO_AIS, NoAIsAsk("schedule").text)
        assertEquals(RulesText.ASKED_NO_AIS, NoAIsAsk("server").text)
        assertEquals(ask, NoAIsAsk.stored(ask.toJson()))
    }

    @Test
    fun `BACK asks first while the talk is on or the leave is unknown, and an echo matches its own leave`() {
        val leave = NoAIsLeave(at(T0), at(T0 + 60_000), "no ais", "server", at(T0 - 5_000))
        assertTrue(leave.asksFirst(T0 + 59_000))
        assertFalse(leave.asksFirst(T0 + 61_000))
        assertFalse(leave.copy(until = null).asksFirst(T0), "no talk known: one tap")
        assertTrue(NoAIsLeave(by = "server").asksFirst(T0), "a leave not yet known asks")
        fun echo(fields: String) = Json.parseToJsonElement("""{"kind":"ai_out","reason":"no_ais"$fields}""") as JsonObject
        assertTrue(leave.matches(echo(""","requested_at":"${at(T0 - 4_500)}"""")))
        assertFalse(leave.matches(echo(""","requested_at":"${at(T0 - 3_000)}"""")))
        assertTrue(leave.matches(echo(""","by":"server","heard":"no ais"""")))
        assertFalse(leave.matches(echo(""","by":"server","heard":"other"""")))
        assertTrue(NoAIsLeave(by = "server").matches(echo("")), "a leave not yet known takes any echo")
    }

    // the ask card ---------------------------------------------------------------------------------------------------

    @Test
    fun `a server's ask raises one card and one alert, and its replay or the same request within a minute none`() {
        val r = rig()
        r.startLive()
        r.server.say(askEvent("e1"))
        r.settle()
        assertEquals(listOf("ask1"), r.asks.map { it.id })
        val ask = r.item("ask1").ask!!
        assertEquals("server", ask.by)
        assertEquals(at(T0 + 5_000), ask.at)
        assertTrue(ask.open)
        assertEquals(listOf("ask1"), r.platform.alerts)
        r.server.say(askEvent("e1"))                                         // the replay to a phone that resumes
        r.server.say(askEvent("e2", requestedAt = T0 + 40_000))              // the same request, read again
        r.settle()
        assertEquals(1, r.asks.size)
        assertEquals(1, r.platform.alerts.size)
        r.server.say(askEvent("e3", requestedAt = T0 + 70_000))              // a new request, a minute on
        r.settle()
        assertEquals(listOf("ask2", "ask1"), r.asks.map { it.id })
        // Never reported rendered: the phone's own card.
        r.sessions.visible(true)
        r.sessions.seen(listOf("ask1", "ask2"))
        r.settle()
        assertTrue(r.server.link.sent("rendered").isEmpty())
    }

    @Test
    fun `LEAVE goes off the record with the reason, the echo brings the talk's end, BACK asks first, YES goes back`() {
        val r = rig()
        r.startLive()
        r.server.say(askEvent("e1"))
        r.settle()
        r.platform.now = T0 + 10_000
        r.sessions.leaveForAsk("ask1")
        r.settle()
        val out = r.server.link.sent("ai_out").single()
        assertEquals("no_ais", out.str("reason"))
        assertEquals("server", out.str("by"))
        assertEquals("no ais in this session please", out.str("heard"))
        assertEquals(at(T0 + 5_000), out.str("at"), "the ai_out's at is when the request was made")
        assertTrue(r.view.offRecord)
        assertEquals(at(T0 + 10_000), r.view.noAIs?.leftAt)
        assertEquals(AskAnswer.LEFT, r.item("ask1").ask?.answer)
        assertEquals(listOf("ask1"), r.platform.gone)
        // The echo of his LEAVE brings the talk: its end is when BACK stops asking first.
        r.server.say("""{"type":"event","kind":"ai_out","at":"${at(T0 + 10_200)}","reason":"no_ais","by":"server",""" +
            """"heard":"no ais in this session please","requested_at":"${at(T0 + 5_000)}","samples":0,""" +
            """"talk":${talkJson(T0 + 600_000)}}""")
        r.settle()
        assertEquals(at(T0 + 600_000), r.view.noAIs?.until)
        assertEquals(at(T0 + 10_000), r.view.noAIs?.leftAt, "when he left stays his tap")
        r.sessions.offRecord(false)                                          // the record key: BACK's tap
        r.settle()
        assertTrue(r.view.askingBack)
        assertTrue(r.server.link.sent("ai_in").isEmpty())
        r.sessions.stayOff()
        r.settle()
        assertFalse(r.view.askingBack)
        assertTrue(r.view.offRecord)
        r.sessions.backTapped()
        r.sessions.backOnRecord()                                            // YES
        r.settle()
        assertEquals(1, r.server.link.sent("ai_in").size)
        assertFalse(r.view.offRecord)
        assertNull(r.view.noAIs)
    }

    @Test
    fun `after the talk, or with none known, BACK goes back at one tap`() {
        val r = rig()
        r.startLive()
        r.server.say(askEvent("e1"))
        r.settle()
        r.sessions.leaveForAsk("ask1")
        r.settle()
        r.sessions.offRecord(false)
        r.settle()
        assertFalse(r.view.askingBack, "no talk known: no question")
        assertEquals(1, r.server.link.sent("ai_in").size)
    }

    @Test
    fun `STAY goes at once ahead of the unsent audio, kept until the server has it, its samples lowered by a cut`() {
        val r = rig()
        r.startLive()
        r.server.say(askEvent("e1"))
        r.settle()
        r.server.drop()                                                      // offline: the audio waits on the phone
        r.settle()
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)                      // a new link opens, not yet answered
        r.settle()
        r.second(2)
        r.sessions.stayForAsk("ask1")
        r.settle()
        assertEquals(AskAnswer.STAYED, r.item("ask1").ask?.answer)
        assertFalse(r.view.offRecord)
        r.server.say("""{"type":"resumed","session_id":"s-1","next_sample":0}""")
        r.server.say("""{"type":"status","ai_out":false}""")
        r.settle()
        val link = r.server.link
        val stay = link.sent("no_ais_stay").single()
        assertEquals(32_000L, stay.long("samples"))
        assertEquals("server", stay.str("by"))
        assertEquals(at(T0 + 5_000), stay.str("at"))
        assertEquals(listOf("resume", "no_ais_stay"), link.order.take(2), "ahead of the audio not yet sent")
        assertTrue(link.frames.isNotEmpty())
        // Not yet confirmed: a new link sends it again; a viewer's open pause cuts the file back, and lowers it. (w17)
        // The 2 s were handed over at T0; the pause began 0.75 s before, so from 1 s in (widened 0.25 s) it leaves.
        r.reconnect(spans = """[{"from":"${at(T0 - 750)}","to":null}]""", next = 16_000,
                    status = """{"type":"status","ai_out":true}""")
        assertEquals(16_000L, r.server.link.sent("no_ais_stay").single().long("samples"))
        r.server.say("""{"type":"event","kind":"no_ais_stay","by":"server","samples":16000}""")
        r.settle()
        r.reconnect(status = """{"type":"status","ai_out":true}""", next = 16_000)
        assertTrue(r.server.link.sent("no_ais_stay").isEmpty(), "the server has it: never sent again")
    }

    @Test
    fun `an ask he has not answered closes, nothing sent, at his own pause or End, and none comes off the record`() {
        val r = rig()
        r.startLive()
        r.server.say(askEvent("e1"))
        r.settle()
        r.sessions.offRecord(true)
        r.settle()
        assertTrue(r.item("ask1").ask!!.closed)
        assertEquals(listOf("ask1"), r.platform.gone)
        val out = r.server.link.sent("ai_out").single()
        assertNull(out.str("reason"), "his own pause carries no reason")
        assertNull(r.view.noAIs)
        r.server.say(askEvent("e2", requestedAt = T0 + 120_000))
        r.settle()
        assertEquals(1, r.asks.size, "no ask while off the record")
        r.sessions.offRecord(false)
        r.settle()
        r.server.say(askEvent("e3", requestedAt = T0 + 240_000))
        r.settle()
        assertTrue(r.item("ask2").ask!!.open)
        r.sessions.end()
        r.settle()
        assertTrue(r.item("ask2").ask!!.closed)
        assertTrue(r.server.link.sent("no_ais_stay").isEmpty())
        assertEquals(1, r.server.link.sent("ai_out").size)
    }

    @Test
    fun `a reconnect that finds the session out for no AIs shows the reason with no time, and asks before coming back`() {
        val r = rig()
        r.startLive()
        r.reconnect(status = """{"type":"status","ai_out":true,"ai_out_reason":"no_ais"}""")
        assertTrue(r.view.offRecord)
        val leave = assertNotNull(r.view.noAIs)
        assertNull(leave.leftAt)
        assertEquals("Left —", RulesText.leftAt(leave))
        r.sessions.offRecord(false)
        r.settle()
        assertTrue(r.view.askingBack)
        // The leave's own ai_out comes: its time, and with no talk, no question any more.
        r.server.say("""{"type":"event","kind":"ai_out","at":"${at(T0 + 3_000)}","reason":"no_ais","by":"server","samples":0}""")
        r.settle()
        assertEquals(at(T0 + 3_000), r.view.noAIs?.leftAt)
        // A plain pause from a later status, no tap of his waiting, has no reason.
        r.reconnect(status = """{"type":"status","ai_out":true,"ai_out_reason":null}""")
        assertNull(r.view.noAIs)
    }

    @Test
    fun `a relaunch keeps the leave, and RESUME says why and sends the ai_out with its reason again`() {
        val r = rig()
        r.startLive()
        r.server.say(askEvent("e1"))
        r.settle()
        r.server.drop()
        r.settle()
        r.sessions.leaveForAsk("ask1")
        r.settle()
        r.sessions.close()
        made.remove(r.sessions)

        val again = rig()
        again.sessions.launch()
        again.settle()
        assertEquals(Phase.LEFT_OPEN, again.view.phase)
        again.sessions.resume()
        again.settle()
        assertTrue(again.view.offRecord)
        assertEquals("server", again.view.noAIs?.by)
        assertEquals(AskAnswer.LEFT, again.item("ask1").ask?.answer)
        again.server.say("""{"type":"resumed","session_id":"s-1","next_sample":0}""")
        again.server.say("""{"type":"status","ai_out":false}""")
        again.settle()
        val out = again.server.link.sent("ai_out").single()
        assertEquals("no_ais", out.str("reason"))
        assertEquals(at(T0 + 5_000), out.str("at"))
        assertEquals(2, again.platform.cleared, "the launch, then the resume, begin with no ask notification")
    }

    @Test
    fun `the notification's LEAVE works for this session only, and a tap on it brings the card into view`() {
        val r = rig()
        r.startLive()
        r.server.say(askEvent("e1"))
        r.settle()
        val scope = r.platform.scope!!
        r.sessions.askAlertAnswered(leave = true, key = "ask1", scope = "an-earlier-session")
        r.settle()
        assertFalse(r.view.offRecord)
        r.sessions.askAlertAnswered(leave = false, key = "ask1", scope = scope)
        assertEquals("ask1", r.view.surface?.id)
        r.sessions.askAlertAnswered(leave = true, key = "ask1", scope = scope)
        r.settle()
        assertEquals("no_ais", r.server.link.sent("ai_out").single().str("reason"))
        assertTrue(r.view.offRecord)
    }

    // the badges ------------------------------------------------------------------------------------------------------

    @Test
    fun `the day's first Start shows the badges' gate, then the notifications' line, and its tap sends badge offline too`() {
        val r = rig()
        r.platform.badgeDue = true
        r.platform.notifyUndetermined = true
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        assertTrue(r.view.badgeGate)
        assertTrue(r.view.notifyGate)
        assertEquals(1, r.platform.opens, "recording began at Start: the gate does not hold it")
        r.sessions.confirmBadges(shown = true)                               // before the server named the session
        r.settle()
        assertFalse(r.view.badgeGate)
        assertEquals(1, r.platform.badgeConfirmed)
        r.sessions.notifyContinue()
        assertFalse(r.view.notifyGate)
        r.server.say("""{"type":"started","session_id":"s-1","next_sample":0}""")
        r.server.say("""{"type":"status","ai_out":false}""")
        r.settle()
        val badge = r.server.link.sent("badge").single()
        assertEquals(true, badge.bool("shown"))
        assertEquals(listOf("gregorovich", "phosphor"), badge.array("agents")!!.map { (it as kotlinx.serialization.json.JsonPrimitive).content })
        r.reconnect()
        assertEquals(1, r.server.link.sent("badge").size, "kept until the server's event")
        r.server.say("""{"type":"event","kind":"badge","agents":["gregorovich","phosphor"],"shown":true}""")
        r.settle()
        r.reconnect()
        assertTrue(r.server.link.sent("badge").isEmpty())
        // Confirmed for the day: the next Start asks nothing.
        r.sessions.end()
        r.settle()
        r.sessions.start("ws://test/ws", StartParams())
        r.settle()
        assertFalse(r.view.badgeGate)
    }

    @Test
    fun `requests every 42 s, the first answered STAY, raise a card for every second one, as the iPhone's cards do`() {
        // W17's Pixel session, Thu Dec 3 (the test server's events.jsonl): e3 15:48:32.686, his STAY, e5 15:49:14.680,
        // e6 15:49:56.679, e7 15:50:38.683, e8 15:51:20.685. Compared with the cards shown (AppModel.swift), as the
        // iPhone does: e5 is e3's request; e6, 84 s after the card, is a new one; e7 is e6's.
        val r = rig()
        r.startLive()
        val made = listOf("e3" to 0L, "e5" to 41_994L, "e6" to 83_993L, "e7" to 125_997L, "e8" to 167_999L)
        val cards = mutableListOf<Pair<String, String>>()
        for ((id, ms) in made) {
            r.platform.now = T0 + ms
            r.server.say(askEvent(id, heard = "reminder no ais in this session", requestedAt = T0 + ms))
            r.settle()
            r.asks.firstOrNull { it.ask!!.eventId == id }?.let { cards += it.id to id }
            if (id == "e3") {
                r.platform.now = T0 + 14_000
                r.sessions.stayForAsk("ask1")
                r.settle()
            }
        }
        assertEquals(listOf("ask1" to "e3", "ask2" to "e6", "ask3" to "e8"), cards)
        assertEquals(listOf("ask1", "ask2", "ask3"), r.platform.alerts)
    }

    @Test
    fun `back on by another client ends the reason, so a later pause from elsewhere is a plain pause`() {
        // W15's review, finding 1.
        val r = rig()
        r.startLive()
        r.server.say(askEvent("e1"))
        r.settle()
        r.sessions.leaveForAsk("ask1")
        r.server.say("""{"type":"status","ai_out":true,"ai_out_reason":"no_ais"}""")
        r.settle()
        assertNotNull(r.view.noAIs)
        r.server.say("""{"type":"event","kind":"ai_in"}""")                // a viewer brings it back
        r.settle()
        assertFalse(r.view.offRecord)
        assertEquals(null, r.view.noAIs)
        r.server.say("""{"type":"event","kind":"ai_out","samples":0}""")     // a viewer's plain pause
        r.settle()
        assertTrue(r.view.offRecord)
        assertEquals(null, r.view.noAIs, "no old notice, and BACK asks nothing")
    }

    @Test
    fun `a STAY never overtakes a tap of his still kept, on a new link too`() {
        // W15's review, finding 2: his pause and Back On made offline wait behind the audio; a STAY made after them
        // goes after them.
        val r = rig()
        r.startLive()
        r.second()
        r.server.drop()
        r.settle()
        r.second(2)                                                         // recorded offline
        r.sessions.offRecord(true)
        r.sessions.offRecord(false)
        r.settle()
        // A new link: until the server's status nothing goes, so his taps wait in the queue when he taps STAY.
        r.server.drop()
        r.settle()
        Thread.sleep(SessionEngine.BASE_RETRY_MS + 150)
        r.settle()
        r.server.say("""{"type":"resumed","session_id":"s-1","next_sample":0,"paused_spans":[]}""")
        r.server.say(askEvent("e9"))
        r.settle()
        r.sessions.stayForAsk("ask1")
        r.settle()
        r.server.say("""{"type":"status","ai_out":false}""")              // the server has not yet taken either
        r.settle()
        val mine = setOf("ai_out", "ai_in", "no_ais_stay")
        assertEquals(listOf("ai_out", "ai_in", "no_ais_stay"), r.server.link.order.filter { it in mine }, "this link")
        r.reconnect(status = """{"type":"status","ai_out":false}""")
        val order = r.server.link.order.filter { it in mine }
        assertEquals(listOf("ai_out", "ai_in", "no_ais_stay"), order, "the next link")
        assertEquals(3L * Frame.SAMPLE_RATE, r.server.link.sent("no_ais_stay").single().long("samples"))
    }

    @Test
    fun `LEAVE on the notification of a process that died is kept for the recording left open, and RESUME stays off`() {
        // W15's review, note (b): the launch clears the notification, so its LEAVE must not be lost.
        val r = rig()
        r.startLive()
        r.server.say(askEvent("e1"))
        r.settle()
        val scope = r.platform.scope!!
        r.sessions.close()                                                  // the process dies, the card open
        made.remove(r.sessions)

        val again = rig()
        again.sessions.launch()
        again.settle()
        assertEquals(Phase.LEFT_OPEN, again.view.phase)
        again.sessions.askAlertAnswered(leave = true, key = "ask1", scope = "another-recording.1")
        again.settle()
        assertTrue(again.item("ask1").ask!!.open, "another recording's notification does nothing")
        again.sessions.askAlertAnswered(leave = true, key = "ask1", scope = scope)
        again.settle()
        assertEquals(AskAnswer.LEFT, again.item("ask1").ask?.answer)
        assertEquals(0, again.platform.opens, "the microphone stays shut until RESUME")
        again.sessions.resume()
        again.settle()
        assertTrue(again.view.offRecord)
        assertEquals("server", again.view.noAIs?.by)
        again.server.say("""{"type":"resumed","session_id":"s-1","next_sample":0}""")
        again.server.say("""{"type":"status","ai_out":false}""")
        again.settle()
        val out = again.server.link.sent("ai_out").single()
        assertEquals("no_ais", out.str("reason"))
        assertTrue(again.view.offRecord, "the server's old state does not bring it back on")
    }

    @Test
    fun `a launch clears the ask notifications of a process that died`() {
        // W15's review, finding 3: their LEAVE would answer nothing (its scope died with the process).
        val r = rig()
        r.sessions.launch()
        r.settle()
        assertEquals(1, r.platform.cleared)
    }

    @Test
    fun `a server before W15 Rules refuses badge and STAY, and the phone shows nothing and sends neither again`() {
        val r = rig()
        r.startLive()
        r.server.say(askEvent("e1"))
        r.settle()
        r.sessions.confirmBadges(shown = true)
        r.sessions.stayForAsk("ask1")
        r.settle()
        assertEquals(1, r.server.link.sent("badge").size)
        assertEquals(1, r.server.link.sent("no_ais_stay").size)
        // main's server, word for word (familiar/server.py: `error(BAD_MESSAGE, f"unknown message type {kind!r}")`)
        r.server.say("""{"type":"error","code":"bad_message","message":"unknown message type 'badge'"}""")
        r.server.say("""{"type":"error","code":"bad_message","message":"unknown message type 'no_ais_stay'"}""")
        r.settle()
        assertEquals(null, r.view.problem, "nothing on the screen")
        assertEquals("stayed", r.item("ask1").ask!!.state, "his answer stands")
        r.reconnect()
        assertTrue(r.server.link.sent("badge").isEmpty())
        assertTrue(r.server.link.sent("no_ais_stay").isEmpty())
        // Any other bad message is still shown, as before.
        r.server.say("""{"type":"error","code":"bad_message","message":"unknown message type 'zap'"}""")
        r.settle()
        assertEquals("unknown message type 'zap'", r.view.problem)
    }

    companion object {
        /** Thu Dec 4, 2025, 00:00 UTC: a fixed clock. */
        const val T0 = 1_764_806_400_000L
    }
}
