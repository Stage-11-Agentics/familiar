package ai.stage11.familiar.protocol

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** *(w17, the Pixel's Menu)* The sheet's state: what it shows, its guards, and a speaker's request closing it. */
class MenuDrawerTest {
    private var now = 1_000_000L
    private val seen = mutableListOf<String?>()
    private val drawer = MenuDrawer { now }.also { d -> d.onChange = { seen += it } }

    /** *(the Merge Captain on f3b0327d, 2)* Reading the Transcript in a talk, a request for no AIs never stays under it. */
    @Test
    fun `a request for no AIs closes the sheet from any view it shows, and it covers nothing after`() {
        for (view in listOf(MenuDrawer.MENU, MenuDrawer.TRANSCRIPT, MenuDrawer.TECH, MenuDrawer.NEW_CARDS)) {
            drawer.show(view)
            assertTrue(drawer.covers, "$view covers the feed: nothing under it is seen")
            drawer.askArrived()
            assertNull(drawer.shown, "the ask's card and LEAVE show at once, not under $view")
            assertFalse(drawer.covers)
            now += 1_000
        }
        drawer.askArrived()   // closed already: nothing changes
        assertEquals(listOf(MenuDrawer.MENU, null, MenuDrawer.TRANSCRIPT, null, MenuDrawer.TECH, null,
                            MenuDrawer.NEW_CARDS, null), seen)
    }

    @Test
    fun `the key opens and closes, and neither it nor CLOSE takes a double tap's second`() {
        drawer.key()
        assertEquals(MenuDrawer.MENU, drawer.shown)
        now += 100
        drawer.closeKey()   // the second tap of a double tap on the key lands on CLOSE in its place
        assertEquals(MenuDrawer.MENU, drawer.shown, "CLOSE is deaf for 0.3 s after the Menu opens")
        now += MenuDrawer.CLOSE_GUARD_MS
        drawer.closeKey()
        assertNull(drawer.shown)
        now += 100
        drawer.key()        // a double tap's second on the key, just after CLOSE
        assertNull(drawer.shown, "the key opens nothing for 0.3 s after a close")
        now += MenuDrawer.CLOSE_GUARD_MS
        drawer.key()
        drawer.show(MenuDrawer.TRANSCRIPT)
        now += 1_000
        drawer.show(MenuDrawer.MENU)   // ← MENU
        drawer.closeKey()
        assertEquals(MenuDrawer.MENU, drawer.shown, "nor just after the Menu comes back")
        drawer.key()        // the key closes the sheet whatever it shows
        assertNull(drawer.shown)
    }
}
