package ai.stage11.familiar.protocol

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.LinkedBlockingQueue

/** One link as the scripted server sees it: what the phone sent on it, in order. */
class FakeLink : Link {
    val texts = CopyOnWriteArrayList<JsonObject>()
    val frames = CopyOnWriteArrayList<Pair<Long, Int>>()   // (first sample, samples)
    /** *(w17)* Each audio frame's bytes after its header, in the order sent (PCM on a PCM link). */
    val payloads = CopyOnWriteArrayList<ByteArray>()
    val order = CopyOnWriteArrayList<String>()
    @Volatile var closed = false
    override fun send(text: String): Boolean {
        val msg = Json.parseToJsonElement(text) as JsonObject
        texts += msg
        order += msg.str("type")!!
        return true
    }
    override fun send(bytes: ByteArray): Boolean {
        frames += Frame.firstSample(bytes) to (bytes.size - Frame.HEADER_BYTES) / 2
        payloads += bytes.copyOfRange(Frame.HEADER_BYTES, bytes.size)
        order += "audio"
        return true
    }
    override val queuedBytes = 0L
    override fun close() { closed = true }

    val hello: JsonObject get() = texts.first()
    fun sent(type: String): List<JsonObject> = texts.filter { it.str("type") == type }
}

/** A scripted server: every link the phone opens, and a way to answer on it. */
class FakeServer : Transport {
    class Opened(val link: FakeLink, val events: LinkEvents) {
        fun say(json: String) = events.text(json)
        fun drop() = events.closed("dropped")
    }

    val opened = CopyOnWriteArrayList<Opened>()
    /** The next opens that throw, as OkHttp does for a URL it cannot parse. */
    @Volatile var throwing = 0

    override fun open(url: String, events: LinkEvents): Link {
        if (throwing > 0) {
            throwing -= 1
            throw IllegalArgumentException("Expected URL scheme 'http' or 'https' but no scheme was found for $url")
        }
        return FakeLink().also { opened += Opened(it, events) }
    }

    val links: List<FakeLink> get() = opened.map { it.link }
    val link: FakeLink get() = opened.last().link
    fun say(json: String) = opened.last().say(json)
    fun drop() = opened.last().drop()
}

/** The platform for the sessions in tests: counts what it was asked, runs what was posted when told to. */
class FakePlatform(@Volatile var now: Long = 1_764_806_400_000L) : Platform {
    @Volatile var opens = 0
    @Volatile var inputOpen = false
    /** The input each open was for, in order; the last is the one open now. */
    val inputs = CopyOnWriteArrayList<Long>()
    val input: Long get() = inputs.last()
    val said = CopyOnWriteArrayList<String>()
    @Volatile var silenced = 0
    @Volatile var working = false
    @Volatile var view = View()
    private val queue = LinkedBlockingQueue<() -> Unit>()
    private val timers = mutableListOf<Pair<Long, () -> Unit>>()
    /** What closing the input does besides (a test's microphone stops its loop here, as `app/Microphone.kt` does). */
    @Volatile var closing: () -> Unit = {}

    override fun openInput(input: Long) { opens += 1; inputOpen = true; inputs += input }
    override fun closeInput() { inputOpen = false; closing() }
    override fun speak(id: String, text: String) { said += id }
    override fun silence() { silenced += 1 }
    override fun working(on: Boolean) { working = on }
    override fun changed(view: View) { this.view = view }
    override fun post(delayMs: Long, body: () -> Unit) {
        if (delayMs <= 0) queue.add(body) else synchronized(timers) { timers += (now + delayMs) to body }
    }
    override fun now(): Long = now

    // (w15) the rules' alerts and gates
    val alerts = CopyOnWriteArrayList<String>()
    val gone = CopyOnWriteArrayList<String>()
    @Volatile var scope: String? = null
    @Volatile var cleared = 0
    @Volatile var badgeDue = false
    @Volatile var badgeConfirmed = 0
    @Volatile var notifyUndetermined = false
    override fun askArrived(ask: NoAIsAsk, key: String, scope: String) { alerts += key; this.scope = scope }
    override fun askGone(keys: List<String>, scope: String) { gone += keys }
    override fun asksCleared() { cleared += 1 }
    override fun badgeDue(): Boolean = badgeDue
    override fun badgeConfirmed() { badgeConfirmed += 1; badgeDue = false }
    override fun notifyUndetermined(): Boolean = notifyUndetermined

    /** Runs everything posted so far, on the test's thread (the app's main thread). */
    fun drain() {
        while (true) (queue.poll() ?: return)()
    }

    /** The clock moves on: timers that fall due run. */
    fun advance(ms: Long) {
        now += ms
        val due = synchronized(timers) { timers.filter { it.first <= now }.also { timers.removeAll(it) } }
        due.forEach { it.second() }
    }
}
