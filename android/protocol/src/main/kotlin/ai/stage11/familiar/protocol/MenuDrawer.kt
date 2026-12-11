package ai.stage11.familiar.protocol

/**
 * *(w17, the Pixel's Menu; ios/Familiar/MenuView.swift's MenuSheet)* What the Menu's sheet shows ([shown]): null while
 * it is closed, else [MENU], or [TRANSCRIPT], [TECH] or [NEW_CARDS] in its place. Held for the process, as the
 * Schedule's view is, so a speaker's request for no AIs closes it whether the screen is in front or not. The screen
 * follows it through [onChange]. On the main thread.
 */
class MenuDrawer(private val clock: () -> Long = System::currentTimeMillis) {
    var shown: String? = null
        private set
    /** The screen's: called with what the sheet shows after each change. */
    var onChange: (String?) -> Unit = {}
    private var openedAt = Long.MIN_VALUE / 2
    private var closedAt = Long.MIN_VALUE / 2

    /** It covers the live screen: nothing under it is seen (`rendered`). */
    val covers: Boolean get() = shown != null

    /** The Menu key: opens the Menu, closes the sheet; nothing as a double tap's second just after a close. */
    fun key() {
        when {
            shown != null -> close()
            clock() - closedAt < CLOSE_GUARD_MS -> Unit
            else -> show(MENU)
        }
    }

    /** A row of the Menu opens its view in the Menu's place; `← MENU` brings the Menu back. */
    fun show(view: String) {
        if (view == MENU && shown != MENU) openedAt = clock()
        set(view)
    }

    /** ✕ CLOSE: no tap this soon after the Menu opened or came back (a double tap on the key). */
    fun closeKey() {
        if (clock() - openedAt >= CLOSE_GUARD_MS) close()
    }

    /** Closed by anything else: END SESSION, the Schedule, LEAVE? · CLOSE, Android's back from the Menu. */
    fun close() {
        if (shown == null) return
        closedAt = clock()
        set(null)
    }

    /**
     * *(the Merge Captain on f3b0327d, 2)* A speaker's request for no AIs arrived: the sheet goes at once, so its card
     * and LEAVE show while the AIs still hear the room (PROTOCOL.md: until he answers), never left under the Menu.
     */
    fun askArrived() = close()

    private fun set(view: String?) {
        if (view == shown) return
        shown = view
        onChange(view)
    }

    companion object {
        const val MENU = "menu"
        const val TRANSCRIPT = "transcript"
        const val TECH = "tech"
        const val NEW_CARDS = "newcards"
        const val CLOSE_GUARD_MS = 300L
    }
}
