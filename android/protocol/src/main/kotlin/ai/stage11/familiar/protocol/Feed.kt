package ai.stage11.familiar.protocol

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject

data class WebLink(val kind: String, val url: String, val label: String?)

/** A person card's person (PROTOCOL.md `card` `person`), as the phone shows it. */
data class Person(
    val slug: String,
    val name: String,
    val oneLine: String,
    val lookFor: String,
    val heardAs: String?,
    val photoUrl: String?,
    val speaking: String?,
    val status: String?,
    val links: List<WebLink>,
)

enum class Speech { NONE, SPEAKING, SPOKEN, STOPPED }

/** What a proposal shows: its keys (OPEN), how his answer went, why it closed, or how its line was said. */
enum class Offer { OPEN, SENDING, SENT, NOT_SENT, NOT_SAID, CLOSED, EXPIRED, SAYING, SAID, STOPPED }

/** One entry of the feed: a card, a proposal (a line to say aloud), or his own typed line (`mine`). */
data class Item(
    val id: String,
    val kind: String,
    val text: String,
    val at: String? = null,
    val person: Person? = null,
    /** His typed line: its ref, and why no answer came when none will. */
    val ref: String? = null,
    val refused: String? = null,
    /**
     * His rating (a `react` verdict): a side alone may still wait for its reason; once sent it has its `ref`, and the
     * server's event with that ref (or its refusal) says how it went.
     */
    val verdict: String? = null,
    val ratingRef: String? = null,
    val ratingSent: Boolean = false,
    val ratingError: String? = null,
    /** A proposal: until when it may be said, his answer (true: Say it) with its ref and how that went, why it closed. */
    val expiresAt: String? = null,
    val answer: Boolean? = null,
    val answerRef: String? = null,
    val answerSent: Boolean = false,
    val answerError: String? = null,
    val closed: String? = null,
    val speech: Speech = Speech.NONE,
    /** MORE: asked (and when), and its answer (2 to 4 sentences) or why there is none. */
    val moreAsked: Boolean = false,
    val moreAskedAt: String? = null,
    val more: String? = null,
    val moreError: String? = null,
    /** *(w15)* A request for no AIs asked of him (the phone's own card, kind `no_ais_ask`): never rated or rendered. */
    val ask: NoAIsAsk? = null,
) {
    /** Only the agent's own words have more (PROTOCOL.md `more`). */
    val hasMore: Boolean get() = kind in MORE_KINDS

    /** MORE asked, not answered, and still within its wait: never WRITING for good (a lost answer, a relaunch). */
    fun morePending(nowMillis: Long): Boolean {
        if (!moreAsked || more != null || moreError != null) return false
        val at = LocalSession.millis(moreAskedAt) ?: return false
        return nowMillis - at < SessionEngine.MORE_WAIT_MS
    }

    /** Past its `expires_at`: the server takes no Say it, whether or not its `proposal_closed` reached the phone. */
    fun expired(nowMillis: Long): Boolean = LocalSession.millis(expiresAt)?.let { nowMillis > it } == true

    /** What a proposal offers now: SENT only once the server has taken the keep, and nothing past its expiry. */
    fun offer(nowMillis: Long): Offer = when {
        speech == Speech.SPEAKING -> Offer.SAYING
        speech == Speech.SPOKEN -> Offer.SAID
        speech == Speech.STOPPED -> Offer.STOPPED
        closed == "accepted" -> Offer.SENT
        closed != null -> Offer.CLOSED
        expired(nowMillis) -> Offer.EXPIRED
        answer == false -> Offer.NOT_SAID
        answer == true && answerError != null -> Offer.NOT_SENT
        answer == true -> if (answerSent) Offer.SENT else Offer.SENDING
        else -> Offer.OPEN
    }

    val isProposal: Boolean get() = kind == PROPOSAL
    val isMine: Boolean get() = kind == MINE

    companion object {
        const val PROPOSAL = "proposal"
        const val MINE = "mine"
        val MORE_KINDS = setOf("comment", "question", "fact", "remember", "help")
    }
}

/**
 * The session's feed, newest first, made from the server's messages and the phone's own (`mine`, `rated`,
 * `answered`, `speech`). The same messages, replayed from the session's `feed.jsonl`, make the same feed after a
 * relaunch. Pure: no I/O, one thread.
 */
class Feed {
    private val list = mutableListOf<Item>()
    /** Cards a later card took the place of (`replaces`): one sent again on a resume stays gone. */
    private val replaced = mutableSetOf<String>()
    val items: List<Item> get() = list.toList()

    /** Applies one message; true when the feed changed (and the message belongs in the feed's file). */
    fun apply(msg: JsonObject): Boolean {
        return when (msg.str("type")) {
            "card" -> card(msg)
            "proposal" -> {
                val id = msg.str("id") ?: return false
                if (list.any { it.id == id }) return false
                list.add(0, Item(id, Item.PROPOSAL, Markdown.plain(msg.str("text").orEmpty()), msg.str("emitted_at"),
                                 expiresAt = msg.str("expires_at")))
                true
            }
            "event" -> when (msg.str("kind")) {
                "proposal_closed" -> {
                    val id = msg.str("proposal_id") ?: return false
                    val reason = msg.str("reason") ?: "closed"
                    update(id) { it.copy(closed = reason, answer = if (reason == "accepted") true else it.answer) }
                }
                // The server took a rating or an answer of his: its event carries the ref it was sent with.
                "react" -> {
                    val ref = msg.str("ref") ?: return false
                    update(list.firstOrNull { it.ratingRef == ref || it.answerRef == ref }?.id) {
                        if (it.ratingRef == ref) it.copy(ratingSent = true) else it.copy(answerSent = true)
                    }
                }
                else -> false
            }
            "mine" -> {
                val id = msg.str("id") ?: return false
                if (list.any { it.id == id }) return false
                list.add(0, Item(id, Item.MINE, msg.str("text").orEmpty(), msg.str("at"), ref = msg.str("ref")))
                true
            }
            "rated" -> update(msg.str("id")) { it.copy(verdict = msg.str("verdict"), ratingRef = msg.str("ref")) }
            "more_asked" -> update(msg.str("id")) {
                it.copy(moreAsked = true, moreAskedAt = msg.str("at"), moreError = null)
            }
            "more" -> update(msg.str("id")) {
                val text = msg.str("text")
                if (text != null) it.copy(more = text, moreError = null)
                else it.copy(moreError = msg.str("error")?.replace('_', ' ') ?: "no answer")
            }
            "answered" -> update(msg.str("id")) { it.copy(answer = msg.bool("accept"), answerRef = msg.str("ref")) }
            "speech" -> {
                val state = runCatching { Speech.valueOf(msg.str("state").orEmpty()) }.getOrNull() ?: return false
                update(msg.str("id")) { it.copy(speech = state) }
            }
            "error" -> {
                val ref = msg.str("ref") ?: return false
                val why = msg.str("message")?.takeIf { it.isNotBlank() }
                    ?: msg.str("code")?.replace('_', ' ') ?: "the server refused it"
                val at = list.indexOfFirst { (it.isMine && it.ref == ref) || it.ratingRef == ref || it.answerRef == ref }
                if (at < 0) return false
                val item = list[at]
                list[at] = when {
                    item.isMine -> item.copy(refused = why)
                    item.ratingRef == ref -> item.copy(ratingError = why)
                    else -> item.copy(answerError = why)
                }
                true
            }
            else -> false
        }
    }

    /** After a relaunch: a line that was being spoken is not any more. */
    fun settleSpeech() {
        for (i in list.indices) if (list[i].speech == Speech.SPEAKING) list[i] = list[i].copy(speech = Speech.STOPPED)
    }

    /**
     * A card, new or sent again. Ids stay unique (the feed's list keys on them): a card sent again is updated in place,
     * a card that replaces another takes its place (his rating carried over), and one already replaced stays gone,
     * whatever order a resume sends them in.
     */
    private fun card(msg: JsonObject): Boolean {
        val id = msg.str("id") ?: return false
        if (id in replaced) return false
        val person = msg.obj("person")?.let { p -> person(p, msg) }
        val text = msg.str("text").orEmpty()
        val kind = msg.str("kind") ?: "card"
        // (w15) The phone's own no-AIs card carries its ask (and, written again with the same id, its answer).
        val ask = if (kind == NoAIsAsk.KIND) NoAIsAsk.stored(msg.obj("ask")) else null
        val item = Item(id, kind, text, msg.str("emitted_at"), person = person, ask = ask)
        val replaces = msg.str("replaces")?.takeIf { it != id }
        if (replaces != null) replaced += replaces
        val at = list.indexOfFirst { it.id == id }
        if (at >= 0) {
            val gone = replaces != null && list.removeAll { it.id == replaces }
            val i = list.indexOfFirst { it.id == id }
            val next = list[i].copy(kind = item.kind, text = item.text, at = item.at, person = item.person, ask = item.ask)
            if (next == list[i]) return gone
            list[i] = next
            return true
        }
        val old = if (replaces == null) -1 else list.indexOfFirst { it.id == replaces }
        if (old >= 0) {
            val o = list[old]
            list[old] = item.copy(verdict = o.verdict, ratingRef = o.ratingRef, ratingSent = o.ratingSent,
                                  ratingError = o.ratingError)
        } else {
            list.add(0, item)
        }
        return true
    }

    private fun person(p: JsonObject, card: JsonObject): Person = Person(
        slug = p.str("slug").orEmpty(),
        name = p.str("name").orEmpty(),
        oneLine = p.str("one_line").orEmpty(),
        lookFor = p.str("look_for").orEmpty(),
        heardAs = card.str("heard_as"),
        photoUrl = card.str("photo_url"),
        speaking = p.str("speaking"),
        status = p.str("status"),
        links = (p["links"] as? JsonArray).orEmpty().mapNotNull { e ->
            val o = e as? JsonObject ?: return@mapNotNull null
            val url = o.str("url") ?: return@mapNotNull null
            WebLink(o.str("kind") ?: "other", url, o.str("label"))
        },
    )

    private fun update(id: String?, change: (Item) -> Item): Boolean {
        val at = list.indexOfFirst { it.id == id }
        if (id == null || at < 0) return false
        val next = change(list[at])
        if (next == list[at]) return false
        list[at] = next
        return true
    }

    companion object {
        const val FILE = "feed.jsonl"

        /** The kinds of message the feed keeps in its file. */
        val KEPT = setOf("card", "proposal", "event", "mine", "rated", "answered", "speech", "error", "more_asked", "more")
    }
}

