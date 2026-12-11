import XCTest

/// A0, "The app builds and starts a session", by the ordinary path: launched without FAMILIAR_AUTOSTART (with
/// FAMILIAR_RESET=1 and a file input), the app opens on its start screen, which offers no realm or mode choice (Atin,
/// Nov 30) and shows "Knows you" as text, not a control; the test taps Start, and the app goes live and names its
/// input. Reports `opened` (status.connection before any tap), `start_screen` (every identifier shown, and whether
/// `canon.knows` is a text or a button), `start` (the tap, with `start` and `end`), `connection` (each value shown),
/// `input`, `live`.
final class A0AppStarts: FamiliarCheck {
    func testOrdinaryStartGoesLive() {
        launch()
        report("opened", ["connection": value("status.connection") ?? "<none>"])
        _ = element("session.start").waitForExistence(timeout: number("SCREEN_TIMEOUT", 20))
        let shown: [String] = look().map { $0.id }
        report("start_screen", ["ids": shown, "knows_text": app.staticTexts["canon.knows"].exists,
                                "knows_button": app.buttons["canon.knows"].exists])
        tap("session.start", key: "start")
        let live = waitLive(number("LIVE_TIMEOUT", 45))
        let seen = look()
        report("input", ["value": value("input.live", in: seen) ?? "<none>"])
        XCTAssertTrue(live, "status.connection never read `live` within the timeout after Start")
        report("live")
        pause(number("HOLD", 4))
        // (w13) End is in the Menu: `session.end` shows only once it is open, so the check always ends through it, and
        // fails if End cannot be reached rather than leaving the session open.
        endSession()
    }
}
