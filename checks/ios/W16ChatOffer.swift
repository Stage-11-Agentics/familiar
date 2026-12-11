import XCTest

/// (w16) A line the agent would say in answer to one he typed on a page shows on that page (Atin, Dec 3, 10:07 AM:
/// "when you say say it, I don't see tap say it"; the line had waited on the stage under the page, unseen). Since Dec 5
/// (Atin: Familiar never speaks through the phone) it is a plain answer there: SAY IT, its STOP, the offer's expiry and
/// SAY OUT LOUD on a card are no longer driven here.
final class W16ChatOffer: FamiliarCheck {
    /// CHAT, then CHECK_BEFORE ordinary lines, each waited for its answer (a conversation longer than the page), then
    /// CHECK_LINE ("Say out loud: ..."). Waits for its answer, `chat.message.<2 BEFORE + 1>`, and reports `line_seen`
    /// (its label and value, whether the page is up, the bar's `full.asks`, any offer, proposal or say key) and
    /// `line_place` (hittable, its frame, the bar's foot and the box's top, in points), then the same with the keyboard
    /// up (`line_place_typing`, with the keyboard's top). Screens are asked of the harness (`shot`). Holds until
    /// CHECK_HOLD s after it showed, reports `held`. Then asks the harness for a line to say that answers no line of
    /// his (`room_line`): reports the page's bar (`room_bar`), closes the page, finds the card whose text is
    /// CHECK_ROOM_WORDS in the feed (`room_feed`), opens its page (`room_page`) and ends the session.
    func testLineToSayShowsOnThePage() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")
        let before = Int(number("BEFORE", 5))
        for n in 0..<before {
            guard typeOnPage("Where is the tide table from, part \(n + 1)?", key: "before") != nil else { return }
            let answer = "chat.message.\(2 * n + 1)"
            guard element(answer).waitForExistence(timeout: number("ANSWER_TIMEOUT", 20)) else {
                report("missing", ["id": answer])
                return XCTFail("the answer `\(answer)` never showed on the page")
            }
        }
        guard typeOnPage(param("LINE", "Say out loud: the tide table is wrong"), key: "send") != nil else { return }
        keyboardDown()
        let slot = "chat.message.\(2 * before + 1)"
        guard element(slot).waitForExistence(timeout: number("ANSWER_TIMEOUT", 20)) else {
            report("missing", ["id": slot])
            return XCTFail("the line to say `\(slot)` never showed on the page")
        }
        let shown = Date()
        pause(0.8)
        let seen = look()
        report("line_seen", ["slot": slot, "label": label(slot, in: seen) ?? "", "value": value(slot, in: seen) ?? "",
                             "page": value("full.card", in: seen) ?? "",
                             "asks": seen.contains { $0.id == "full.asks" },
                             "offers": seen.filter { $0.id.hasPrefix("chat.offer.") }.map(\.id),
                             "proposals": ids("proposal", in: seen), "say": sayKeys(seen)], at: shown)
        reportPlace(slot, key: "line_place")
        shot("w16-1-line")

        // The keyboard up, as when the line comes while he is still typing: the page keeps it above the box.
        tap("chat.field", key: "field")
        let up = app.keyboards.firstMatch.waitForExistence(timeout: 3)
        pause(0.8)
        reportPlace(slot, key: "line_place_typing", keyboard: up ? app.keyboards.firstMatch.frame.minY : -1)
        shot("w16-2-typing")
        keyboardDown()

        pause(until: shown.addingTimeInterval(number("HOLD", 22)))
        let held = element(slot)
        report("held", ["exists": held.exists, "hittable": held.exists && held.isHittable])

        // A line to say of the room's (it answers no line on this page): a card in the feed, nothing in the bar.
        report("room_line")
        pause(number("ROOM_WAIT", 5))
        let bar = look()
        report("room_bar", ["asks": bar.contains { $0.id == "full.asks" }, "proposals": ids("proposal", in: bar)])
        closePage()
        let words = param("ROOM_WORDS", "")
        var card = ""
        var feed: Seen = []
        let found = waitUntil(number("ROOM_TIMEOUT", 20)) {
            self.toLatest()
            feed = self.look()
            guard let text = feed.first(where: {
                $0.id.hasPrefix("card.") && $0.id.hasSuffix(".text") && $0.label == words
            }) else { return false }
            card = String(text.id.dropFirst("card.".count).dropLast(".text".count))
            return true
        }
        guard found else {
            report("missing", ["id": "card.<id>.text"])
            return XCTFail("the room's line to say never showed as a card in the feed")
        }
        report("room_feed", ["card": card, "label": label("card.\(card).text", in: feed) ?? "",
                             "proposals": ids("proposal", in: feed), "say": sayKeys(feed)])
        shot("w16-3-feed")
        bringIntoView("card.\(card)", key: card)
        pause(Self.guardWait)
        guard tap("card.\(card).text", key: "open_card") != nil else { return }
        guard element("full.text").waitForExistence(timeout: 5) else {
            report("missing", ["id": "full.text"])
            return XCTFail("the card's page never showed")
        }
        pause(0.8)
        let page = look()
        report("room_page", ["label": label("full.text", in: page) ?? "", "say": sayKeys(page),
                             "asks": page.contains { $0.id == "full.asks" }])
        shot("w16-4-page")
        closePage()
        endSession()
    }

    /// Every SAY OUT LOUD on screen: a card's (`card.<id>.say`), a CHAT answer's (`reply.<id>.say`) or a page's.
    private func sayKeys(_ seen: Seen) -> [String] {
        seen.map(\.id).filter {
            $0 == "full.say" || (($0.hasPrefix("card.") || $0.hasPrefix("reply.")) && $0.hasSuffix(".say"))
        }
    }

    /// The line's place on the page as he sees it: hittable, its frame, and the room it has between the page's bar
    /// (`full.close`'s foot) and its box (`chat.field`'s top); with the keyboard up, the keyboard's top too.
    private func reportPlace(_ id: String, key: String, keyboard: CGFloat? = nil) {
        let element = element(id)
        let f = element.frame
        let field = self.element("chat.field")
        var row: [String: Any] = ["hittable": element.exists && element.isHittable, "x": f.minX, "y": f.minY,
                                  "w": f.width, "h": f.height, "bar": barFoot(),
                                  "box": field.exists ? field.frame.minY : -1]
        if let keyboard { row["keyboard"] = keyboard }
        report(key, row)
    }

    /// A card's page bar is 56 pt, with ✕ CLOSE (40 pt) centred in it: its foot is CLOSE's middle and half the bar.
    static let barHeight: CGFloat = 56

    private func barFoot() -> CGFloat { element("full.close").frame.midY + Self.barHeight / 2 }

    /// Asks the harness for a screenshot named `name` and gives it time to take one.
    private func shot(_ name: String) {
        report("shot", ["name": name])
        pause(number("SHOT_PAUSE", 1.5))
    }
}
