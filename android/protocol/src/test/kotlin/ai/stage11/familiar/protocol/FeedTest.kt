package ai.stage11.familiar.protocol

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class FeedTest {
    private fun j(s: String) = Json.parseToJsonElement(s) as JsonObject

    @Test
    fun `markdown links show as their names, with their addresses kept for the tap`() {
        assertEquals(
            listOf(Span("Works on "), Span("Orchards (book)", "https://example.org/a_(b)"), Span(" and bees.")),
            Markdown.spans("Works on [Orchards (book)](https://example.org/a_(b)) and bees."),
        )
        assertEquals("[not a link](ftp://x) stays", Markdown.plain("[not a link](ftp://x) stays"))
        assertEquals("a b", Markdown.plain("[a](https://x.org) [b](http://y.org/z?q=1)"))
    }

    @Test
    fun `a replacing card takes the old one's place and rating, and a replay makes the same feed`() {
        val messages = listOf(
            j("""{"type":"card","id":"c1","kind":"comment","text":"quick"}"""),
            j("""{"type":"mine","id":"y-q1","text":"who is that?","ref":"q1"}"""),
            j("""{"type":"rated","id":"c1","verdict":"like"}"""),
            j("""{"type":"card","id":"c2","kind":"comment","text":"written","replaces":"c1"}"""),
            j("""{"type":"error","code":"bad_message","message":"","ref":"q1"}"""),
            j("""{"type":"proposal","id":"p1","text":"Say [this](https://x.org)"}"""),
            j("""{"type":"speech","id":"p1","state":"SPEAKING"}"""),
        )
        val feed = Feed()
        val kept = messages.filter { feed.apply(it) }
        assertEquals(listOf("p1", "y-q1", "c2"), feed.items.map { it.id })
        assertEquals("like", feed.items.last().verdict)
        assertEquals("bad message", feed.items[1].refused)
        assertEquals("Say this", feed.items[0].text)

        val again = Feed()
        kept.forEach { again.apply(it) }
        again.settleSpeech()
        assertEquals(feed.items.map { it.copy(speech = Speech.NONE) }, again.items.map { it.copy(speech = Speech.NONE) })
        assertEquals(Speech.STOPPED, again.items[0].speech)
    }

    // review of 7b38e6f ---------------------------------------------------------------------------------------------

    @Test
    fun `a replaced card sent again with its replacement leaves one card`() {
        val feed = Feed()
        listOf(
            j("""{"type":"card","id":"c1","kind":"comment","text":"quick"}"""),
            j("""{"type":"card","id":"c2","kind":"comment","text":"written","replaces":"c1"}"""),
            j("""{"type":"card","id":"c1","kind":"comment","text":"quick"}"""),
            j("""{"type":"card","id":"c2","kind":"comment","text":"written","replaces":"c1"}"""),
        ).forEach { feed.apply(it) }
        assertEquals(listOf("c2"), feed.items.map { it.id })
    }

    private val t0 = java.time.OffsetDateTime.parse("2026-12-03T10:00:00.000-08:00").toInstant().toEpochMilli()

    @Test
    fun `a proposal past its expires_at takes no answer, after a relaunch too, and a keep reads SENT only once taken`() {
        val messages = listOf(
            j("""{"type":"proposal","id":"p1","text":"Ask her","emitted_at":"2026-12-03T10:00:00.000-08:00","expires_at":"2026-12-03T10:00:30.000-08:00"}"""),
            j("""{"type":"proposal","id":"p2","text":"Ask him","emitted_at":"2026-12-03T10:00:00.000-08:00","expires_at":"2026-12-03T10:01:00.000-08:00"}"""),
            j("""{"type":"answered","id":"p2","accept":true,"ref":"k2"}"""),
            j("""{"type":"proposal","id":"p3","text":"Ask them","emitted_at":"2026-12-03T10:00:00.000-08:00","expires_at":"2026-12-03T10:00:30.000-08:00"}"""),
            j("""{"type":"answered","id":"p3","accept":true,"ref":"k3"}"""),
        )
        val feed = Feed()
        val kept = messages.filter { feed.apply(it) }
        fun offer(f: Feed, id: String, at: Long) = f.items.first { it.id == id }.offer(at)

        assertEquals(Offer.OPEN, offer(feed, "p1", t0 + 10_000))
        assertEquals(Offer.EXPIRED, offer(feed, "p1", t0 + 31_000), "closed while away: no SAY IT, no NO")
        assertEquals(Offer.SENDING, offer(feed, "p2", t0 + 10_000), "a keep the server has not taken")
        assertEquals(Offer.EXPIRED, offer(feed, "p3", t0 + 31_000), "a keep never taken in time is never SENT")

        val again = Feed()
        kept.forEach { again.apply(it) }
        assertEquals(Offer.EXPIRED, offer(again, "p1", t0 + 31_000))

        assertTrue(feed.apply(j("""{"type":"event","kind":"react","target_id":"p2","verdict":"keep","ref":"k2"}""")))
        assertEquals(Offer.SENT, offer(feed, "p2", t0 + 10_000))
        feed.apply(j("""{"type":"event","kind":"proposal_closed","proposal_id":"p2","reason":"expired"}"""))
        assertEquals(Offer.CLOSED, offer(feed, "p2", t0 + 10_000), "taken too late: closed, not said")
    }
}
