import XCTest

/// W12 Card, "The full card Atin asked for while testing 0.6" (PROTOCOL.md w12, seat W12 Card).
final class W12Card: FamiliarCheck {
    /// A personal talk session whose transcript names CHECK_AWAY (a person whose card carries no `links`), then
    /// CHECK_PERSON (one with everything, `links` included). The app runs in the zone CHECK_APP_TZ, and its talk clock
    /// (FAMILIAR_CLOCK) reads, at launch, 1 h 25 min and CHECK_CLOCK_LEAD s before CHECK_TALK_START (unix seconds): the
    /// person's countdown reads `in 1 h 26 min` until CHECK_CLOCK_LEAD s after launch, then `in 1 h 25 min`. In order:
    /// 1. the away person opened in full (`full_away`), closed (w13: no REST; the next card comes into view over it);
    /// 2. the person in view in the feed (`stage_before`), opened in full once the dossier shows (`full_before`);
    ///    watched until its countdown changes (`full_after`), closed (`stage_after`: the same card in view);
    /// 3. opened again: a link in Lately (`web_text`), the talk's title (`web_talk`) and the first key (`web_key`), each
    ///    opened in Safari's view and closed with its DONE; a named work in Lately (`work`), its Search (`web_search`)
    ///    and its Ask (`asked`): (w13) the question goes as a message on this page, which stays open.
    /// (w13) Each page opens with the keyboard up (on the record); it is put away first, as he does to read the card.
    /// Each `web_*` row says whether Safari's view showed, whether the card was back after one tap on DONE, and the page
    /// the app gave it (`full.web`). Every full-card row holds every `full.*` and `person.*` element with its label,
    /// value, frame and the labels of the links inside it. Ends with `end`.
    func testTheFullCard() {
        let start = Date(timeIntervalSince1970: number("TALK_START", Date().timeIntervalSince1970 + 3 * 3600))
        let lead = number("CLOCK_LEAD", 90)
        var extra = ["FAMILIAR_CLOCK": Self.stamp(start.addingTimeInterval(-(85 * 60 + lead)))]
        let zone = param("APP_TZ", "")
        if !zone.isEmpty { extra["TZ"] = zone }
        launch(extra)
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")
        let away = param("AWAY", ""), slug = param("PERSON", "")

        // 1. A person with no `links`: the keys come from their handles, profile and talk. (w13 rule 8) The card came
        // into view by itself: taps on it do nothing for 0.8 s.
        need("person.\(away)", 40)
        pause(Self.guardWait)
        tapText("person.\(away)")
        need("full.card", 5)
        keyboardDown()
        report("full_away", ["parts": parts()])
        close()

        // 2. The person: the countdown in the feed, then in full until it ticks. (w13) Her card comes into view at the
        // top as it arrives (rule 6); one that came under a page waits behind LATEST.
        need("person.\(slug)", 60)
        toLatest()
        need("person.\(slug).countdown", 5)
        pause(Self.guardWait)
        report("stage_before", ["parts": parts(), "in_view": value("feed") ?? "<none>"])
        tapText("person.\(slug)")
        need("full.card", 5)
        keyboardDown()
        waitUntil(10) { self.value("full.dossier") == "shown" }
        let before = label("full.countdown") ?? ""
        report("full_before", ["parts": parts()])
        let ticked = waitUntil(lead + 40, every: 0.3) { (self.label("full.countdown") ?? before) != before }
        report("full_after", ["parts": parts(), "ticked": ticked])
        close()
        report("stage_after", ["parts": parts(), "in_view": value("feed") ?? "<none>"])

        // 3. Everything clickable: a link, the talk's page, a key, then a named work's Search and Ask.
        tapText("person.\(slug)")
        need("full.card", 5)
        keyboardDown()
        waitUntil(10) { self.value("full.dossier") == "shown" }
        openLink(in: "full.lately", named: param("LINK", ""), key: "web_text")
        reveal("full.talk.0.title")
        tap("full.talk.0.title", key: "tap_talk")
        throughSafari("web_talk")
        reveal("full.button.0")
        tap("full.button.0", key: "tap_key")
        throughSafari("web_key")
        let work = param("WORK", "")
        openLink(in: "full.lately", named: work, key: nil)
        need("full.work", 5)
        report("work", ["name": label("full.work.name") ?? "", "label": label("full.work") ?? ""])
        tap("full.work.search", key: "tap_search")
        throughSafari("web_search")
        openLink(in: "full.lately", named: work, key: nil)
        need("full.work", 5)
        tap("full.work.ask", key: "tap_ask")
        // (w13) The page stays: the question is a message in its conversation (`chat.message.0`, his own).
        let shown = waitUntil(5) { self.element("chat.message.0").exists }
        pause(2)
        let seen = look()
        report("asked", ["stayed": element("full.card").exists, "shown": shown,
                         "card": value("full.card", in: seen) ?? "",
                         "message": label("chat.message.0", in: seen) ?? "",
                         "role": value("chat.message.0", in: seen) ?? "<none>"])
        // endSession closes the page (it covers the Menu key), then ends from the Menu.
        endSession()
    }

    // MARK: helpers

    func need(_ id: String, _ timeout: Double) {
        XCTAssertTrue(waitUntil(timeout) { self.element(id).exists }, "`\(id)` did not appear within \(Int(timeout)) s")
    }

    /// Taps a card in the feed on its name, under its head (w13: ✕ is at the head's left corner): the middle of a
    /// short card is its feedback keys.
    func tapText(_ id: String) {
        need(id, 10)
        element(id).coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0)).withOffset(CGVector(dx: 0, dy: 56)).tap()
        report("open", ["id": id])
    }

    func close() {
        tap("full.close", key: "close")
        XCTAssertTrue(waitUntil(5) { !self.element("full.card").exists }, "`full.close` did not close the full card")
    }

    /// Scrolls the full card until `id` sits in the open part of the screen (w13: below the page's bar, above its box
    /// to type in, the keyboard put away), dragging slowly so nothing flings.
    func reveal(_ id: String) {
        let target = element(id)
        let height = app.frame.height
        // A part scrolled far out of view may not be drawn at all: scroll back toward the top until it is.
        for _ in 0..<4 where !target.exists {
            let middle = app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.4))
            middle.press(forDuration: 0.05, thenDragTo: middle.withOffset(CGVector(dx: 0, dy: 320)),
                         withVelocity: .slow, thenHoldForDuration: 0.15)
            pause(0.5)
        }
        guard target.waitForExistence(timeout: 5) else { return }
        for _ in 0..<10 {
            let f = target.frame
            if f.minY > 150, f.maxY < height - 190 { return }
            let middle = app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.45))
            let dy: CGFloat = f.minY > height / 2 ? -min(320, f.minY - height * 0.35) : min(320, height * 0.35 - f.minY)
            middle.press(forDuration: 0.05, thenDragTo: middle.withOffset(CGVector(dx: 0, dy: dy)),
                         withVelocity: .slow, thenHoldForDuration: 0.15)
            pause(0.5)
        }
    }

    /// Taps the link `name` inside the text `id` (a link, or a named work, which `.link` elements also are). Reports
    /// what the text holds when the link cannot be found. With a `key`, goes on through Safari's view.
    func openLink(in id: String, named name: String, key: String?) {
        reveal(id)
        let inside = element(id).links.matching(NSPredicate(format: "label == %@", name)).firstMatch
        let anywhere = app.links.matching(NSPredicate(format: "label == %@", name)).firstMatch
        let link = inside.exists ? inside : anywhere
        guard link.waitForExistence(timeout: 5) else {
            report("link_missing", ["id": id, "name": name, "tree": String(element(id).debugDescription.prefix(3000))])
            XCTFail("no link `\(name)` in `\(id)`")
            return
        }
        report("tap_link", ["id": id, "name": name, "frame": box(link.frame)])
        link.tap()
        if let key { throughSafari(key) }
    }

    /// Safari's own view shows over the app: one tap on its DONE takes it away (`gone`) and the card is there to touch
    /// again (`back`: it never closed), reported with the page the app gave Safari (`full.web`).
    func throughSafari(_ key: String) {
        let service = XCUIApplication(bundleIdentifier: "com.apple.SafariViewService")
        // (w13) Not the app's own "Close": in the app it is only ever the page's CLOSE (`full.close`), while Safari's
        // key reads Done (its identifier is `Close`, which `app.buttons["Close"]` matched beside ours).
        let keys = [app.buttons["Done"], service.buttons["Done"], service.buttons["Close"]]
        var done: XCUIElement?
        let shown = waitUntil(20) {
            done = keys.first { $0.exists }
            return done != nil
        }
        if !shown {
            report("safari_missing", ["key": key, "tree": String(app.debugDescription.prefix(4000))])
        }
        XCTAssertTrue(shown, "\(key): Safari's view never showed its DONE")
        let at = Date()
        done?.tap()
        let gone = waitUntil(8) { !(done?.exists ?? false) }
        let back = waitUntil(8) { self.element("full.card").exists }
        let seen = look()
        report(key, ["safari": shown, "gone": gone, "back": back, "web": value("full.web", in: seen) ?? "",
                     "card": value("full.card", in: seen) ?? "", "done_at": Self.stamp(at)])
    }

    /// Every `full.*` and `person.*` element of one snapshot: identifier, label, value, frame, and the labels of the
    /// links inside it.
    func parts() -> [[String: Any]] {
        guard let root = try? app.snapshot() else { return [] }
        var out: [[String: Any]] = []
        func links(_ node: any XCUIElementSnapshot) -> [String] {
            node.children.flatMap { ($0.elementType == .link ? [$0.label] : []) + links($0) }
        }
        func walk(_ node: any XCUIElementSnapshot) {
            let id = node.identifier
            if id.hasPrefix("full.") || id.hasPrefix("person.") {
                out.append(["id": id, "label": node.label, "value": node.value.map { "\($0)" } ?? "",
                            "frame": box(node.frame), "links": links(node)])
            }
            for child in node.children { walk(child) }
        }
        walk(root)
        return out
    }

    func box(_ f: CGRect) -> [Double] {
        [f.minX, f.minY, f.width, f.height].map { (v: CGFloat) -> Double in (Double(v) * 10).rounded() / 10 }
    }
}
