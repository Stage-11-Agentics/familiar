import XCTest

/// A3, "No voice on the phone: a line to say arrives as a card" (Atin, Dec 5: Familiar never speaks through the phone,
/// so the accept and the spoken line are no longer driven here).
final class A3PhoneVoice: FamiliarCheck {
    /// What the screen showed that it never should: `proposal.` elements, SAY OUT LOUD on the line's card, STOP lit.
    var proposals: [String] = []
    var sayKey = false
    var speaking = false

    /// A casual session (the default mode): waits for the card whose text starts with CHECK_LINE_PREFIX, gives it the
    /// feedback `like` then its reason `useful` (w6), watches for CHECK_WATCH_SECONDS, ends. Reports `live`, `line`,
    /// `feedback`, `feedback_reason`, `feedback_sent`, `watched`, `end`.
    func testCasualLineIsACard() {
        let id = awaitLine()
        // (w13 rule 8) Not within the guard after the card came into view.
        pause(Self.guardWait)
        tap("feedback.\(id).like", key: "feedback", fields: ["card": id, "verdict": "like"])
        if element("feedback.\(id).useful").waitForExistence(timeout: 5) {
            tap("feedback.\(id).useful", key: "feedback_reason", fields: ["card": id, "verdict": "useful"])
        }
        let sent: Bool = waitUntil(5) { () -> Bool in (self.value("feedback.\(id).state") ?? "") == "sent" }
        report("feedback_sent", ["sent": sent])
        watch(id)
        endSession()
    }

    /// A talk session (FAMILIAR_MODE=talk): the same line is a card there too, and no `proposal.` element ever shows.
    /// Reports `live`, `line`, `watched`, `end`.
    func testTalkNeverProposes() {
        let id = awaitLine()
        watch(id)
        endSession()
    }

    // MARK: helpers

    /// Launches, and waits for the line to say as a card in view; reports `line` and returns the card's id.
    func awaitLine() -> String {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")
        let prefix = param("LINE_PREFIX", "fake proposal ")
        var found = ""
        var text = ""
        waitUntil(number("LINE_TIMEOUT", 60)) { () -> Bool in
            self.toLatest()
            let seen = self.look()
            self.note(seen)
            for item in seen where item.id.hasPrefix("card.") && item.id.hasSuffix(".text")
                    && item.label.hasPrefix(prefix) {
                found = String(item.id.dropFirst("card.".count).dropLast(".text".count))
                text = item.label
                return true
            }
            return false
        }
        XCTAssertFalse(found.isEmpty, "no card whose text starts with `\(prefix)` showed")
        report("line", ["id": found, "text": text])
        bringIntoView("card.\(found)", key: found)
        return found
    }

    /// Watches the screen with the line's card on it for CHECK_WATCH_SECONDS; reports `watched`.
    func watch(_ id: String) {
        let end = Date().addingTimeInterval(number("WATCH_SECONDS", 10))
        var seen = look()
        note(seen)
        while Date() < end {
            pause(0.25)
            seen = look()
            note(seen)
        }
        var there = false
        for item in seen where item.id == "card.\(id).text" { there = true }
        report("watched", ["card": there, "proposals": proposals, "say": sayKey, "speaking": speaking])
    }

    func note(_ seen: Seen) {
        for id in ids("proposal", in: seen) where !proposals.contains(id) { proposals.append(id) }
        for item in seen {
            if item.id.hasPrefix("card.") && item.id.hasSuffix(".say") { sayKey = true }
            if item.id == "speech.stop" && item.value == "speaking" { speaking = true }
        }
    }
}
