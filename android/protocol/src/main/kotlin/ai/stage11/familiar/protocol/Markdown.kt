package ai.stage11.familiar.protocol

/** A run of text, a link when `url` is set. */
data class Span(val text: String, val url: String? = null)

/**
 * The server's inline Markdown links (`[name](https://...)`, PROTOCOL.md `card`): shown as their name and tappable,
 * never the brackets or the address. Anything else is plain text, as written.
 */
object Markdown {
    private val link = Regex("""\[([^\[\]]+)]\((https?://[^\s()]+(?:\([^\s()]*\)[^\s()]*)*)\)""")

    fun spans(text: String): List<Span> {
        val out = mutableListOf<Span>()
        var at = 0
        for (m in link.findAll(text)) {
            if (m.range.first > at) out += Span(text.substring(at, m.range.first))
            out += Span(m.groupValues[1], m.groupValues[2])
            at = m.range.last + 1
        }
        if (at < text.length) out += Span(text.substring(at))
        return out
    }

    /** The words alone: each link as its name. */
    fun plain(text: String): String = spans(text).joinToString("") { it.text }
}
