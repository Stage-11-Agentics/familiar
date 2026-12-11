import XCTest

/// V1, "Two voices": the agent picked on the start screen puts the line it would say on the phone as a card. (Atin,
/// Dec 5: Familiar never speaks through the phone, so no accept and no voice is driven here.)
final class V1PhoneVoices: FamiliarCheck {
    /// Launched without autostart (the start screen). Reports `start_screen` with every `agent.` identifier shown;
    /// taps `agent.<CHECK_AGENT>` unless CHECK_AGENT is empty (the default agent: no tap), then `session.start` (casual
    /// is the default mode; there is no mode choice). Once live, waits for the card whose text starts with
    /// CHECK_LINE_PREFIX, watches CHECK_TAIL, and ends the session. Reports `start_screen`, `agent`, `start`, `live`,
    /// `line`, `watched`, `end`.
    func testAgentsLineIsACard() {
        launch()
        _ = element("session.start").waitForExistence(timeout: number("SCREEN_TIMEOUT", 20))
        let screen = look()
        let agents = screen.map { $0.id }.filter { $0.hasPrefix("agent.") }
        report("start_screen", ["agents": agents])
        let agent = param("AGENT", "")
        if !agent.isEmpty {
            tap("agent.\(agent)", key: "agent", fields: ["agent": agent])
        }
        tap("session.start", key: "start")
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")

        let prefix = param("LINE_PREFIX", "fake proposal ")
        var proposals: [String] = []
        var found = ""
        var text = ""
        waitUntil(number("LINE_TIMEOUT", 45)) { () -> Bool in
            self.toLatest()
            let seen = self.look()
            for id in self.ids("proposal", in: seen) where !proposals.contains(id) { proposals.append(id) }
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
        pause(number("TAIL", 4))
        for id in ids("proposal", in: look()) where !proposals.contains(id) { proposals.append(id) }
        report("watched", ["proposals": proposals])
        endSession()
    }
}
