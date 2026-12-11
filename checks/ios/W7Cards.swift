import XCTest

/// W7 Cards, "The card he can open, and feedback sent once" (PROTOCOL.md w7, seat W7 Cards).
///
/// (w13) On the 0.8 feed (W12 Settings, "The feed", "A card's page"): the strip, its tiles, REST and the swipe are
/// gone. A card leads with its head (`<card>.head`, `Person · 14:02`, a person's status beside it), ✕ closes it
/// (`<card>.close`) and UNDO (`feed.undo`) brings it back in view; a tap on a card opens its page, which covers the whole
/// screen under the status bar; an earlier card is reached by moving the feed.
final class W7Cards: FamiliarCheck {
    /// A personal talk session that names CHECK_AWAY (not coming), then CHECK_PERSON, then, when the harness is told
    /// (`want_card`), makes two cards. In order:
    /// 1. the away person in view in the feed (`away`: head, status, name), closed with ✕ (`closed_away`) and brought
    ///    back by UNDO (`undone`), opened from the feed (`full_away`) and closed;
    /// 2. the person, come into view: the screen before (`before`), the card tapped, its page once the dossier shows
    ///    (`full_person`), closed, the screen after (`after`); like then excellent on the feed card (`tap`, `sent`),
    ///    then dislike and useful (`locked`), and the page's own line (`full_sent`);
    /// 3. the first card: opened (`full_card`), closed, liked with no reason (`choosing`, `side_sent`), closed with ✕
    ///    (`closed`);
    /// 4. the second card: once the harness has frozen the server (`want_freeze`), dislike then too_basic, which go out
    ///    on a link that looks live (`unanswered`); once it has killed it (`want_outage`) and the link is down, the same
    ///    card (`unsent`), and the away person's page (the feed moved back to it), like then useful (`unsent_full`);
    ///    once it has started it again (`want_server`), both (`resent`, `resent_full`).
    /// `shot` {name} asks the harness for a picture of the screen, which holds still while it is taken. Ends with `end`.
    func testTheCardHeCanOpen() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")
        let away = param("AWAY", ""), slug = param("PERSON", "")

        // 1. Someone not coming: in view, closed with ✕ and back with UNDO, then opened from the feed.
        need("person.\(away)", 30)
        pause(Self.guardWait)                                     // rule 8: it came into view by itself
        let awayID = value("feed") ?? ""
        let awaySeen = look()
        report("away", ["in_view": awayID, "name": label("person.\(away)", in: awaySeen) ?? "",
                        "head": label("person.\(away).head", in: awaySeen) ?? "",
                        "status": label("person.\(away).status", in: awaySeen) ?? "<none>",
                        "time": label("person.\(away).time", in: awaySeen) ?? "<none>",
                        "close": awaySeen.contains { $0.id == "person.\(away).close" }])
        tap("person.\(away).close", key: "x", fields: ["card": awayID])
        let gone = waitUntil(5) { !self.element("person.\(away)").exists }
        let undo = element("feed.undo").waitForExistence(timeout: 2)
        report("closed_away", ["gone": gone, "undo": undo, "in_view": value("feed") ?? "<none>"])
        tap("feed.undo", key: "undo")
        let back = waitUntil(5) { self.element("person.\(away)").exists && self.value("feed") == awayID }
        report("undone", ["back": back, "in_view": value("feed") ?? "<none>"])
        openCard("person.\(away)", card: awayID)
        waitUntil(10) { !self.element("full.dossier").exists }     // none on the server: the section goes
        reportFull("full_away")
        close()

        // 2. The person: in view at the top as it comes, opened, closed to the same screen, and their feedback sent once.
        need("person.\(slug)", 45)
        toLatest()                                               // (only when it came under the page)
        need("person.\(slug).photo", 8)
        pause(Self.guardWait)
        let card = value("feed") ?? ""
        screen("before", slug)
        shot("1-feed")
        openCard("person.\(slug)", card: card, keyboardShot: "2a-full-keyboard")
        waitUntil(10) { self.value("full.dossier") == "shown" }
        waitUntil(5) { self.element("full.photo").exists }
        reportFull("full_person")
        shot("2-full")
        app.swipeUp()
        pause(0.8)
        shot("3-full-lower")
        close()
        pause(0.3)
        screen("after", slug)
        tap("feedback.\(card).like", key: "tap", fields: ["card": card, "verdict": "like"])
        tap("feedback.\(card).excellent", key: "tap", fields: ["card": card, "verdict": "excellent"])
        waitUntil(5, every: 0.1) { self.value("feedback.\(card).state") == "sent" }
        reportFeedback("sent", card)
        shot("4-sent")
        tap("feedback.\(card).dislike", key: "late", fields: ["card": card])
        tap("feedback.\(card).useful", key: "late", fields: ["card": card])
        pause(1)
        reportFeedback("locked", card)
        openCard("person.\(slug)", card: card)
        reportFeedback("full_sent", card)
        shot("5-full-sent")
        close()

        // 3. Another card, come into view over hers: what was said before it; a like alone goes after the pause; ✕
        // closes it.
        report("want_card", ["n": 1])
        let first = needCard(not: [])
        openCard("card.\(first)", card: first)
        reportFull("full_card")
        close()
        tap("feedback.\(first).like", key: "tap", fields: ["card": first, "verdict": "like"])
        reportFeedback("choosing", first)
        waitUntil(number("SEND_PAUSE", 4) + 6, every: 0.1) { self.value("feedback.\(first).state") == "sent" }
        reportFeedback("side_sent", first)
        tap("card.\(first).close", key: "x", fields: ["card": first])
        let closed = waitUntil(5) { !self.element("card.\(first)").exists }
        report("closed", ["card": first, "gone": closed, "opened": element("full.card").exists,
                          "undo": element("feed.undo").exists, "in_view": value("feed") ?? "<none>"])

        // 4. The server stops answering, then the link is gone: it says so each time, and what was tapped (one on the
        // link that died, one with no link) goes once, when the link is back.
        report("want_card", ["n": 2])
        let second = needCard(not: [first])
        report("want_freeze", ["card": second])
        pause(3)
        tap("feedback.\(second).dislike", key: "tap", fields: ["card": second, "verdict": "dislike"])
        tap("feedback.\(second).too_basic", key: "tap", fields: ["card": second, "verdict": "too_basic"])
        waitUntil(12) { (self.label("feedback.\(second).state") ?? "").hasPrefix("Not sent yet") }
        reportFeedback("unanswered", second)
        report("want_outage")
        waitUntil(20) { self.value("status.connection") != "live" }
        report("down", ["connection": value("status.connection") ?? "<none>"])
        waitUntil(5) { (self.label("feedback.\(second).state") ?? "").contains("no link") }
        reportFeedback("unsent", second)
        shot("6-not-sent")
        openAway(away, awayID)
        revealOnPage("feedback.\(awayID).like")
        tap("feedback.\(awayID).like", key: "tap", fields: ["card": awayID, "verdict": "like"])
        tap("feedback.\(awayID).useful", key: "tap", fields: ["card": awayID, "verdict": "useful"])
        pause(1)
        reportFeedback("unsent_full", awayID)
        close()
        report("want_server")
        toLatest()
        waitUntil(40) { self.value("feedback.\(second).state") == "sent" }
        reportFeedback("resent", second)
        openAway(away, awayID)
        waitUntil(10) { self.value("feedback.\(awayID).state") == "sent" }
        reportFeedback("resent_full", awayID)
        close()
        endSession()
    }

    // MARK: helpers

    func need(_ id: String, _ timeout: Double) {
        XCTAssertTrue(waitUntil(timeout) { self.element(id).exists }, "`\(id)` did not appear within \(Int(timeout)) s")
    }

    /// The first `card.<id>` in the feed not in `known`, once it is the card in view and past rule 8's guard (it came
    /// into view by itself).
    func needCard(not known: [String]) -> String {
        var found = ""
        let shown: Bool = waitUntil(25) { () -> Bool in
            found = self.ids("card", in: self.look()).first { !known.contains($0) } ?? ""
            return !found.isEmpty
        }
        XCTAssertTrue(shown, "no new card showed (known: \(known))")
        waitUntil(3) { self.value("feed") == found }
        pause(Self.guardWait)
        return found
    }

    /// Taps card `id` (`card.<cid>`, `person.<slug>`) under its head, where its words or its name are: not ✕ (the
    /// head's left corner) and not the feedback keys (a short card's middle). Its page opens (`full.card`), and the
    /// keyboard it brings up is put away, as he does to read the card. Reports `open` with `card`.
    /// Opens card `id` by its words; `keyboardShot` names a picture of the page as it opens, the keyboard up.
    func openCard(_ id: String, card: String, keyboardShot: String? = nil) {
        report("open", ["card": card, "id": id])
        element(id).coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0)).withOffset(CGVector(dx: 0, dy: 56)).tap()
        need("full.card", 5)
        if let keyboardShot {
            dismissKeyboardTip()
            _ = app.keyboards.firstMatch.waitForExistence(timeout: 3)
            pause(0.4)
            shot(keyboardShot)
        }
        keyboardDown()
    }

    /// The away person's page, as he reaches it now: the feed moved back to their card (it lies under the newer ones),
    /// then a tap on it.
    func openAway(_ slug: String, _ card: String) {
        XCTAssertTrue(bringIntoView("person.\(slug)", key: card), "the feed never rested on `person.\(slug)`")
        openCard("person.\(slug)", card: card)
    }

    func close() {
        tap("full.close", key: "close")
        XCTAssertTrue(waitUntil(5) { !self.element("full.card").exists }, "`full.close` did not close the page")
    }

    /// Every `full.*` element; where the page, its photo and the name beside it are, and the screen; whether the top
    /// line's state shows; and what of the live screen under it is still in the tree (w13: nothing, the top line too).
    func reportFull(_ key: String) {
        let seen = look()
        let parts = seen.filter { $0.id.hasPrefix("full.") }.map { ["id": $0.id, "label": $0.label, "value": $0.value] }
        let screen = app.frame
        report(key, ["parts": parts, "card_frame": box("full.card"), "photo_frame": box("full.photo"),
                     "name_frame": box("full.name"), "screen": [Double(screen.width), Double(screen.height)],
                     "state_frame": box("record.state"), "under": seen.map(\.id).filter { (id: String) -> Bool in
                         id.hasPrefix("person.") || id.hasPrefix("card.") || id.hasPrefix("said.") || id == "feed"
                             // (w13, Dec 3) the recording key is the page's own, in its bar; the rest of the top
                             // line stays out of the tree
                             || id.hasPrefix("feed.") || (id.hasPrefix("record.") && id != "record.toggle")
                             || id.hasPrefix("hearing.")
                             || id == "menu.open" || id == "chat.open" }])
    }

    /// The card in view, the person's card (its frame, head and status) and what the feed holds, as they stand.
    func screen(_ key: String, _ slug: String) {
        let seen = look()
        report(key, ["in_view": value("feed", in: seen) ?? "<none>", "people": ids("person", in: seen),
                     "cards": ids("card", in: seen), "card_frame": box("person.\(slug)"),
                     "name": label("person.\(slug)", in: seen) ?? "",
                     "head": label("person.\(slug).head", in: seen) ?? "",
                     "status": label("person.\(slug).status", in: seen) ?? "<none>",
                     "latest": value("feed.latest", in: seen) ?? "<none>", "full": element("full.card").exists])
    }

    func reportFeedback(_ key: String, _ card: String) {
        let seen = look()
        var values: [String: String] = [:]
        for verdict in W6Controls.verdicts { values[verdict] = value("feedback.\(card).\(verdict)", in: seen) ?? "<none>" }
        report(key, ["card": card, "values": values, "state": value("feedback.\(card).state", in: seen) ?? "<none>",
                     "line": label("feedback.\(card).state", in: seen) ?? "",
                     "copies": seen.filter { $0.id == "feedback.\(card).state" }.count])
    }

    func shot(_ name: String) {
        report("shot", ["name": name])
        pause(number("SHOT_PAUSE", 0))
    }

    func box(_ id: String) -> [Double] {
        let e = element(id)
        guard e.exists else { return [] }
        let f = e.frame
        return [f.minX, f.minY, f.width, f.height].map { (v: CGFloat) -> Double in (Double(v) * 10).rounded() / 10 }
    }
}
