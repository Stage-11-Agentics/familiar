package ai.stage11.familiar.protocol

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/**
 * *(w17, the Pixel's Menu)* What the Menu's Tech shows of the session, as the iPhone's TechView says it (PROTOCOL.md
 * `listener`): one line per finished listener request, and the server and link as the Menu's last line names them.
 */
object Tech {
    private val clock = DateTimeFormatter.ofPattern("h:mm:ss a", Locale.US)

    /** A `listener` `done`: `9:22:31 AM · CARD · 1 CALL · 1.4 S · $0.0012`, with why when it held or dropped. */
    fun request(msg: JsonObject): String {
        val calls = (msg["calls"] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        val usd = calls.sumOf { it.double("usd") ?: 0.0 }
        val seconds = calls.sumOf { it.double("latency_s") ?: 0.0 }
        val at = LocalSession.millis(msg.str("at"))?.let { clock.format(Instant.ofEpochMilli(it).atZone(ZoneId.systemDefault())) }
        val outcome = listOfNotNull(msg.str("outcome"), msg.str("held") ?: msg.str("reason")).joinToString(" · ")
        return listOfNotNull(
            at, outcome.ifEmpty { "done" }.replace('_', ' '),
            if (calls.size == 1) "1 call" else "${calls.size} calls",
            String.format(Locale.US, "%.1f s", seconds),
            String.format(Locale.US, "$%.4f", usd),
        ).joinToString(" · ").uppercase()
    }

    /** The server as the Menu's last line names it: `wss://atlas.example.ts.net:8795/ws` → `ATLAS :8795`. */
    fun serverShort(url: String): String {
        val rest = url.substringAfter("://").substringBefore("/")
        val host = rest.substringBefore(":").substringBefore(".")
        val port = rest.substringAfter(":", "").takeIf { it.isNotEmpty() }?.let { " :$it" } ?: ""
        return (host + port).uppercase()
    }

    /** The link as the iPhone's Menu words it. */
    fun linkWords(link: LinkState): String = when (link) {
        LinkState.LIVE -> "Link live"
        LinkState.CONNECTING -> "Link holding"
        LinkState.OFFLINE -> "Link down"
    }
}
