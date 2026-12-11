import XCTest

/// A2, "The phone's face".
final class A2PhoneFace: FamiliarCheck {
    /// A personal session: give the first card in view its feedback `like` then the reason `excellent` (w6: a side,
    /// then why; w7: sent once, with its reason), and the next card in view `dislike` then `miss`, each once it has been
    /// in view `guardWait` (w13 rule 8: taps on a card that just came into view do nothing); see the person card
    /// `person.<CHECK_PERSON_SLUG>`; go off the record at CHECK_OFF_AT for CHECK_OFF_SECONDS and back on (with
    /// `record.state` beside `record.toggle`); type to the agent (w13: on a card's page, CHAT on the listening page,
    /// which makes a card of his own; before w13 this came first); end after the clip; open the transcript (w13: from
    /// the Menu) and read its lines. The feed is kept at its newest end (`feed.latest` when it shows), so each card
    /// comes into view as it arrives. Reports `live`, `card_seen`, `feedback` (each tap, with `card` and `verdict`),
    /// `feedback_values`, `person`, `cards`, `off`, `off_value`, `on`, `on_value`, `typed`, `transcript`, `end`.
    func testPersonalSession() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        let live = Date()
        report("live", at: live)

        // Cards (the harness's viewer makes the fake listener card) and the person card (a scripted introduction).
        let slug = param("PERSON_SLUG", "")
        var cardsSeen: [String] = []
        var graded: String?      // the card given like, then excellent
        var missed: String?      // another card, given dislike, then miss
        var person = false
        var people: [String] = []
        var inViewSince: [String: Date] = [:]
        let cardsUntil = live.addingTimeInterval(number("OFF_AT", 26) - 1)
        while Date() < cardsUntil && (graded == nil || missed == nil || !person) {
            let seen = look()
            for id in ids("card", in: seen) where !cardsSeen.contains(id) {
                cardsSeen.append(id)
                report("card_seen", ["id": id])
            }
            for shown in ids("person", in: seen) where !people.contains(shown) {
                people.append(shown)
                report("person", ["slug": shown])
                if shown == slug { person = true }
            }
            // Moved back (a card came while a side waited for its reason): to the newest card again.
            if seen.contains(where: { $0.id == "feed.latest" }), toLatest() {
                pause(0.3)
                continue
            }
            // The card in view, once it has been there past the guard; a card of his own has no feedback keys.
            let current = value("feed", in: seen) ?? ""
            if !current.isEmpty, inViewSince[current] == nil { inViewSince[current] = Date() }
            let settled = inViewSince[current].map { Date().timeIntervalSince($0) >= Self.guardWait } ?? false
            let rateable = settled && ids("card", in: seen).contains(current)
            if rateable, graded == nil, seen.contains(where: { $0.id == "feedback.\(current).like" }) {
                if rate(current, "like", "excellent") { graded = current }
            } else if rateable, graded != nil, missed == nil, current != graded,
                      seen.contains(where: { $0.id == "feedback.\(current).dislike" }) {
                if rate(current, "dislike", "miss") { missed = current }
            }
            pause(0.3)
        }
        report("cards", ["seen": cardsSeen, "graded": graded ?? "", "missed": missed ?? "", "person": person])

        // Off the record, then back on: `record.toggle`'s value goes `on` -> `off` -> `on`.
        pause(until: live.addingTimeInterval(number("OFF_AT", 26)))
        let before = value("record.toggle") ?? "<none>"
        tap("record.toggle", key: "off", fields: ["value_before": before])
        var now = ""
        let flippedOff = waitUntil(2, every: 0.1) { now = self.value("record.toggle") ?? "<none>"; return now == "off" }
        report("off_value", ["value": now, "flipped": flippedOff, "state": value("record.state") ?? "<none>"])
        pause(max(0, number("OFF_SECONDS", 6) - 1))
        tap("record.toggle", key: "on")
        let flippedOn = waitUntil(2, every: 0.1) { now = self.value("record.toggle") ?? "<none>"; return now == "on" }
        report("on_value", ["value": now, "flipped": flippedOn, "state": value("record.state") ?? "<none>"])

        // Typing to the agent, on the record: (w13) on the listening page's CHAT a page opens; what he sends becomes
        // his own card, the newest, in view. Typed once the cards are graded (the viewer has stopped), so no card of
        // the server's arrives under the page before the line is sent and lies below it unseen; one that arrives
        // after waits behind `↑ 1 NEW` (rule 6: under a page nothing moves), and LATEST brings it into view.
        pause(1)
        let text = param("SAY_TEXT", "Check typed on the phone 4821")
        typeOnPage(text, key: "typed")
        pause(1)
        closePage()
        toLatest()

        // The transcript, read off the screen: (w13) opened from the Menu (`menu.open`, then `transcript.open`).
        pause(until: live.addingTimeInterval(number("CLIP_SECONDS", 40) + number("TAIL", 5)))
        XCTAssertTrue(openTranscript(), "`transcript.open` in the Menu did not show `transcript.view`")
        pause(1)
        let final = look()
        let lines = final.filter { $0.id == "transcript.line" }.map(\.label)
        report("transcript", ["lines": lines, "people": ids("person", in: final)])
        XCTAssertNotNil(graded, "no card in view showed `feedback.<id>.like` before going off the record")
        XCTAssertNotNil(missed, "no second card in view showed `feedback.<id>.dislike` before going off the record")
        // From the Transcript, `menu.back` returns to the Menu and its END SESSION.
        endSession()
    }

    /// The side, then its reason, on card `id` (w6); reports each tap as `feedback` and, after both, the value of
    /// every feedback key of the card as `feedback_values`. True once the side was tapped.
    func rate(_ id: String, _ side: String, _ reason: String) -> Bool {
        guard tapIfPresent("feedback.\(id).\(side)", key: "feedback", fields: ["card": id, "verdict": side]) != nil else {
            return false
        }
        if waitUntil(3, every: 0.1, { self.element("feedback.\(id).\(reason)").exists }) {
            tapIfPresent("feedback.\(id).\(reason)", key: "feedback", fields: ["card": id, "verdict": reason])
        }
        // w7: `sent` only once the server has recorded it.
        waitUntil(3, every: 0.1) { () -> Bool in self.value("feedback.\(id).state") == "sent" }
        let after = look()
        var values: [String: Any] = ["card": id, "state": value("feedback.\(id).state", in: after) ?? "<none>",
                                     "line": label("feedback.\(id).state", in: after) ?? ""]
        for verdict in ["like", "dislike", "excellent", "right_time", "new_to_me", "right_level", "useful",
                        "not_great", "wrong_time", "too_basic", "too_technical", "miss"] {
            values[verdict] = value("feedback.\(id).\(verdict)", in: after) ?? "<none>"
        }
        report("feedback_values", values)
        return true
    }

    /// A company session (FAMILIAR_REALM=company): the consent screen shows; after CHECK_CONSENT_AFTER seconds the
    /// test taps `consent.confirm`, records CHECK_RECORD_SECONDS, and ends. Reports `consent_shown`, `consent`,
    /// `live`, `end`.
    func testCompanyConsent() {
        launch()
        allowSystemAlerts()
        let confirm = element("consent.confirm")
        XCTAssertTrue(confirm.waitForExistence(timeout: number("LIVE_TIMEOUT", 45)),
                      "`consent.confirm` never appeared in a company session")
        report("consent_shown", ["connection": value("status.connection") ?? "<none>"])
        pause(number("CONSENT_AFTER", 6))
        tap("consent.confirm", key: "consent")
        XCTAssertTrue(waitLive(20), "status.connection never read `live` after consent")
        report("live")
        pause(number("RECORD_SECONDS", 8))
        endSession()
    }
}
