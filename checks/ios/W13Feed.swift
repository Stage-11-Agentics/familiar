import XCTest

/// W13 Feed (Familiar 0.8, W12 Settings' spec): the top line's recording key and time, a card's page with its
/// conversation and MORE, the feed's close, UNDO and LATEST, the Menu (Tech from it, the Cards switch, End from it),
/// and the day's cards of two sessions with the line between them. The server runs the fake listener with
/// FAMILIAR_FAKE_ANSWER=1: every typed line is answered at once with the line's `ref`, every third also makes a
/// `comment` card, and MORE answers "fake more: ...". The Python side (`checks/w13_feed.py`) makes the verdict.
final class W13Feed: FamiliarCheck {
    private func frame(_ id: String) -> [Double] {
        let e = element(id)
        guard e.exists else { return [] }
        let f = e.frame
        return [f.minX, f.minY, f.width, f.height].map { Double($0) }
    }

    private func need(_ id: String, _ timeout: Double = 10) -> XCUIElement {
        let e = element(id)
        if !e.waitForExistence(timeout: timeout) {
            report("missing", ["id": id])
            XCTFail("`\(id)` did not appear within \(Int(timeout)) s")
        }
        return e
    }

    private func waitValue(_ id: String, _ want: String, _ timeout: Double = 10) -> Bool {
        let ok = waitUntil(timeout) { self.value(id) == want }
        if !ok { report("wrong_value", ["id": id, "want": want, "got": value(id) ?? "<none>"]) }
        return ok
    }

    /// Types a question on the open page and sends it; waits for its answer, the `n`th message (0-based).
    private func ask(_ text: String, answerAt n: Int, key: String) {
        let field = need("chat.field")
        dismissKeyboardTip()
        // The box is ready when the page opens: the cursor in it (a simulator with a hardware keyboard shows none).
        let keyboard = app.keyboards.firstMatch.exists || (field.value(forKey: "hasKeyboardFocus") as? Bool ?? false)
        // SEND puts the keyboard down so the answer has room: the next question taps the box first, as he would.
        if !(field.value(forKey: "hasKeyboardFocus") as? Bool ?? false) { field.tap() }
        field.typeText(text)
        tap("chat.send", key: key + "_send")
        let answered = waitUntil(10) { self.value("chat.message.\(n)") == "listener" }
        report(key, ["keyboard_up": keyboard, "answered": answered, "you": value("chat.message.\(n - 1)") ?? "",
                     "answer": label("chat.message.\(n)") ?? "", "page": value("full.card") ?? ""])
    }

    /// A picture of the screen for the Python side (`--shots`), taken while the test holds still.
    private func shot(_ name: String) {
        report("shot", ["name": name])
        pause(number("SHOT_PAUSE", 0))
    }

    /// The page's CLOSE as drawn (or the Menu's, `drawer.close`): its frame and the mean luminance of a strip inside its
    /// left edge (white, about 255, when it shows; the page's dark ground when something hides it, which no
    /// accessibility frame would tell).
    private func closeKey(_ id: String = "full.close") -> [String: Any] {
        let key = element(id)
        guard key.exists, let cg = XCUIScreen.main.screenshot().image.cgImage else { return ["frame": []] }
        let f = key.frame
        let scale = CGFloat(cg.width) / max(1, app.frame.width)
        let strip = CGRect(x: f.minX + 2, y: f.minY + 6, width: 6, height: max(1, f.height - 12))
        return ["frame": [f.minX, f.minY, f.width, f.height].map { Double($0) },
                "luminance": brightness(cg, strip, scale: scale) ?? -1]
    }

    /// The mean luminance of a strip 5 pt wide at the screen's left edge, halfway down: the striped frame off the record
    /// (light and black stripes, well over 60), the sheet's or the screen's dark ground without it.
    private func leftEdge() -> Double {
        guard let cg = XCUIScreen.main.screenshot().image.cgImage else { return -1 }
        let scale = CGFloat(cg.width) / max(1, app.frame.width)
        let mid = app.frame.height / 2
        return brightness(cg, CGRect(x: 0, y: mid - 60, width: 5, height: 120), scale: scale) ?? -1
    }

    /// Which of the live screen's own elements can be touched now (each `id` that exists and is hittable). Under the
    /// Menu's sheet: none, the top line, what it hears, the feed and CHAT all covered.
    private func touchable(_ ids: [String]) -> [String] {
        ids.filter { hittable(element($0)) }
    }

    static let liveIDs = ["menu.open", "record.state", "record.time", "hearing.line", "hearing.hint", "chat.open",
                          "leave.open", "feed", "feed.latest", "session.start"]

    /// The Menu's link rows (a row that opens a view in the Menu's place; its identifier ends in `.open`), each once,
    /// as its identifier and frame, from one snapshot. The live screen's own keys of that name are under the sheet.
    private func linkRows() -> [[String: Any]] {
        guard let root = try? app.snapshot() else { return [] }
        var rows: [[String: Any]] = []
        var seen: Set<String> = []
        func walk(_ node: any XCUIElementSnapshot) {
            let id = node.identifier
            if id.hasSuffix(".open"), !Self.liveIDs.contains(id), !seen.contains(id) {
                seen.insert(id)
                let f = node.frame
                rows.append(["id": id, "frame": [f.minX, f.minY, f.width, f.height].map { Double($0) }])
            }
            for child in node.children { walk(child) }
        }
        walk(root)
        return rows
    }

    /// A quick drag up of `dy` points from (`x`, `y`), screen points, as a thumb sends the sheet away.
    private func flickUp(x: CGFloat, y: CGFloat, by dy: CGFloat, key: String) {
        let origin = app.coordinate(withNormalizedOffset: .zero)
        let from = origin.withOffset(CGVector(dx: x, dy: y))
        report(key, ["x": Double(x), "y": Double(y), "dy": Double(dy)])
        from.press(forDuration: 0.05, thenDragTo: origin.withOffset(CGVector(dx: x, dy: max(1, y - dy))),
                   withVelocity: .fast, thenHoldForDuration: 0)
    }

    /// Flicks the open Menu up from its empty room between the line under END SESSION (or the settings, on the start
    /// screen) and its last line, or from the middle of the row `row`; reports `key` with whether it went. The sheet is
    /// closed by its CLOSE after, if not.
    private func flickMenu(_ key: String, from row: String? = nil) {
        if let row {
            let f = element(row).frame
            flickUp(x: f.midX, y: f.midY, by: min(320, f.midY - 20), key: key + "_flick")
        } else {
            let version = element("menu.version").frame
            flickUp(x: app.frame.width / 2, y: version.minY - 40, by: 320, key: key + "_flick")
        }
        let gone = waitUntil(3) { !self.element("menu.view").exists }
        report(key, ["closed": gone, "menu": value("menu.open") ?? "", "row": row ?? ""])
        if !gone { closeDrawer(key: key + "_close") }
    }

    /// The top line's recording key, word and time, on and off the record.
    private func topLine(_ key: String) {
        let seen = look()
        report(key, ["toggle": value("record.toggle", in: seen) ?? "", "toggle_label": label("record.toggle", in: seen) ?? "",
                     "toggle_frame": frame("record.toggle"), "screen": [Double(app.frame.width), Double(app.frame.height)],
                     "state": value("record.state", in: seen) ?? "", "state_label": label("record.state", in: seen) ?? "",
                     "time": value("record.time", in: seen) ?? "", "menu": value("menu.open", in: seen) ?? "",
                     "chat_enabled": element("chat.open").isEnabled])
    }

    func testTheFeedTheMenuAndAPage() {
        launch()
        guard waitLive(60) else { return XCTFail("the link never came up") }
        report("feed_start", ["feed": value("feed") ?? ""])

        // 1. The recording key and the day's time: it counts on the record and stands still off it.
        topLine("rec_on_1")
        pause(2.5)
        topLine("rec_on_2")
        tap("record.toggle", key: "pause_tap")
        _ = waitValue("record.toggle", "off")
        topLine("rec_off_1")
        pause(2.5)
        topLine("rec_off_2")
        tap("record.toggle", key: "resume_tap")
        _ = waitValue("record.toggle", "on")
        topLine("rec_back")

        // 2. CHAT on the listening page: a page of its own; what he sends becomes his card, the answer its reply.
        tap("chat.open", key: "chat_new")
        _ = need("full.card")
        pause(0.8)
        report("page_new", ["page": value("full.card") ?? "", "menu_in_tree": element("menu.open").exists,
                            "toggle_frame": frame("record.toggle"), "close": closeKey()])
        ask("Where is the tide table from", answerAt: 1, key: "ask_1")
        report("page_answered", ["close": closeKey()])
        shot("1-page-chat")
        // Two more on the same page: the third makes the fake's comment card, which arrives under the page.
        ask("Who wrote the tables", answerAt: 3, key: "ask_2")
        ask("When were they wrong", answerAt: 5, key: "ask_3")
        // One tap goes off the record from the page: the keyboard down, the box off, the page open; back on, the box
        // works and the keyboard stays down.
        element("chat.field").tap()
        let up = app.keyboards.firstMatch.waitForExistence(timeout: 3)
        tap("record.toggle", key: "page_pause")
        _ = waitValue("record.toggle", "off")
        pause(0.6)
        report("page_paused", ["keyboard_before": up, "keyboard": app.keyboards.firstMatch.exists,
                               "page": value("full.card") ?? "", "kind": label("full.kind") ?? "",
                               "field_enabled": element("chat.field").isEnabled, "toggle_frame": frame("record.toggle")])
        tap("record.toggle", key: "page_resume")
        _ = waitValue("record.toggle", "on")
        pause(0.6)
        report("page_resumed", ["keyboard": app.keyboards.firstMatch.exists, "page": value("full.card") ?? "",
                                "field_enabled": element("chat.field").isEnabled])
        tap("full.close", key: "close_page")
        _ = need("feed")
        let afterPage = look()
        report("after_page", ["feed": value("feed", in: afterPage) ?? "",
                              "latest": value("feed.latest", in: afterPage) ?? "<none>",
                              "latest_label": label("feed.latest", in: afterPage) ?? "",
                              "own_head": label("card.y1.head", in: afterPage) ?? "",
                              "own_thread": label("card.y1.thread", in: afterPage) ?? "",
                              "cards": ids("card", in: afterPage)])

        // 3. LATEST takes the feed to the newest card; its page asks for MORE.
        tap("feed.latest", key: "latest_tap")
        let newest = waitUntil(5) { (self.value("feed") ?? "").hasPrefix("c") } ? value("feed") ?? "" : ""
        report("newest", ["feed": newest, "head": label("card.\(newest).head") ?? "",
                          "text": label("card.\(newest).text") ?? "", "latest_gone": !element("feed.latest").exists])
        shot("2-feed")
        pause(1)
        // On its words: the card's middle is its feedback keys.
        tap("card.\(newest).text", key: "open_comment")
        _ = need("full.card")
        let more = waitUntil(10) { self.value("full.more") == "here" }
        report("more", ["here": more, "more": label("full.more") ?? "", "page": value("full.card") ?? "",
                        "text": label("full.text") ?? "", "kind": label("full.kind") ?? ""])
        shot("3-page-more")
        tap("full.close", key: "close_more")

        // 4. Close and UNDO.
        _ = need("card.\(newest).close")
        report("before_close", ["feed": value("feed") ?? ""])
        tap("card.\(newest).close", key: "close_card")
        // Every value the feed shows for a second after ✕, then where it rests.
        var shown: [String] = []
        for _ in 0..<8 {
            let now = value("feed") ?? "<none>"
            if shown.last != now { shown.append(now) }
            pause(0.12)
        }
        let closed = look()
        report("closed", ["feed": value("feed", in: closed) ?? "", "undo": element("feed.undo").exists,
                          "cards": ids("card", in: closed), "shown": shown])
        tap("feed.undo", key: "undo_tap")
        _ = waitValue("feed", newest)
        report("undone", ["feed": value("feed") ?? "", "cards": ids("card", in: look())])

        // 5. The Menu (Atin, Dec 3, 8:35 AM: "The menu should be full screen ... it shouldn't have the text showing up
        // on top"; spec 731fcb0): a sheet over the whole screen, the top line, what it hears, the feed and CHAT under
        // it. A double tap on the menu key leaves it open (its ✕ CLOSE, in the key's place, is deaf for 0.3 s).
        let live = look()
        // The menu key, which the sheet's ✕ CLOSE covers: a double tap on ✕ CLOSE where they overlap is below.
        let menuKey = element("menu.open").frame
        report("menu_before", ["menu_frame": frame("menu.open"), "chat_frame": frame("chat.open"),
                               "leave_frame": frame("leave.open"),
                               "lines": live.filter { $0.id == "hearing.line" }.count,
                               "touchable": touchable(Self.liveIDs)])
        element("menu.open").doubleTap()
        _ = element("menu.view").waitForExistence(timeout: 5)
        pause(0.6)
        report("menu_double", ["open": element("menu.view").exists])
        if !element("menu.view").exists { tap("menu.open", key: "menu_tap") }
        _ = need("menu.view")
        let menu = look()
        report("menu", ["menu": value("menu.open", in: menu) ?? "", "version": label("menu.version", in: menu) ?? "",
                        "server": label("menu.server", in: menu) ?? "",
                        "screen_auto": value("setting.screen.auto", in: menu) ?? "",
                        "end": element("session.end").exists, "transcript": value("transcript.open", in: menu) ?? "",
                        "tech": value("tech.open", in: menu) ?? "", "frame": frame("menu.view"),
                        "close": closeKey("drawer.close"), "toggle_frame": frame("record.toggle"),
                        "toggle": value("record.toggle", in: menu) ?? "", "since": label("menu.since", in: menu) ?? "",
                        "end_frame": frame("session.end"), "converse_frame": frame("menu.converse"),
                        "lines": menu.filter { $0.id == "hearing.line" }.count,
                        "links": linkRows(), "touchable": touchable(Self.liveIDs),
                        "screen": [Double(app.frame.width), Double(app.frame.height)]])
        shot("4-menu")
        // One tap off the record from inside it, and back: the sheet stays, framed in stripes while off.
        tap("record.toggle", key: "menu_pause")
        _ = waitValue("record.toggle", "off")
        pause(0.4)
        let paused = look()
        report("menu_paused", ["menu": element("menu.view").exists, "toggle": value("record.toggle", in: paused) ?? "",
                               "state": label("full.kind", in: paused) ?? "", "edge": leftEdge(),
                               "toggle_frame": frame("record.toggle")])
        tap("record.toggle", key: "menu_resume")
        _ = waitValue("record.toggle", "on")
        report("menu_resumed", ["menu": element("menu.view").exists, "toggle": value("record.toggle") ?? "",
                                "since": label("menu.since") ?? ""])
        // A flick up anywhere on it closes it, one that starts on a setting row too, and the row takes no tap.
        flickMenu("menu_flicked", from: "setting.screen.on")

        // Tech in the same sheet: ← MENU where ✕ CLOSE was, the recording key in the centre, TECH · $ at the right;
        // a flick up on its bar closes the sheet, one that starts on ← MENU too, and the Menu does not come back.
        tap("menu.open", key: "menu_tap_tech")
        tap("tech.open", key: "tech_tap")
        _ = need("tech.view")
        let techSeen = look()
        report("tech", ["back": element("menu.back").exists, "close": element("drawer.close").exists,
                        "menu_value": value("menu.open", in: techSeen) ?? "", "cards_row": label("tech.cards", in: techSeen) ?? "",
                        "frame": frame("tech.view"), "back_frame": frame("menu.back"),
                        "toggle_frame": frame("record.toggle"), "label": label("tech.spend", in: techSeen) ?? "",
                        "touchable": touchable(Self.liveIDs)])
        let back = element("menu.back").frame
        flickUp(x: back.midX, y: back.midY, by: back.midY - 2, key: "tech_flick")
        let techGone = waitUntil(3) { !self.element("tech.view").exists }
        pause(0.4)
        report("tech_flicked", ["closed": techGone, "menu": value("menu.open") ?? "",
                                "menu_view": element("menu.view").exists])
        if !techGone || element("menu.view").exists { closeDrawer(key: "tech_close") }

        // ← MENU from Tech, the Cards switch, and ✕ CLOSE.
        tap("menu.open", key: "menu_tap_back")
        tap("tech.open", key: "tech_tap_2")
        _ = need("tech.view")
        tap("menu.back", key: "back_tap")
        _ = need("menu.view")
        // The STAYS ON cell the flick began on took no tap: still off.
        report("back", ["close_frame": frame("drawer.close"), "tech": element("tech.view").exists,
                        "stays_on": value("setting.screen.on") ?? ""])
        // (Atin, Dec 6) Cards is in New card settings, in the Menu's place; ← MENU comes back.
        tap("newcards.open", key: "newcards_tap")
        _ = need("newcards.view")
        tap("setting.cards.sideways", key: "sideways_tap")
        _ = waitValue("setting.cards.sideways", "on")
        report("sideways_set", ["help": label("setting.cards.help") ?? ""])
        tap("menu.back", key: "newcards_back")
        _ = need("menu.view")
        pause(0.5)
        // A double tap on ✕ CLOSE closes it and leaves it closed: the menu key that comes in its place takes no tap
        // for 0.3 s. It lands where ✕ CLOSE and the menu key overlap, as a thumb at the corner does: ✕ CLOSE's centre
        // is right of the key. XCUITest sends both taps before the screen under ✕ CLOSE is drawn again, so here the
        // second reaches ✕ CLOSE, not the key, guard or none (green without the guard at 56ea5af); the key's guard
        // itself is proven by W13MenuProbes.testTheMenuKeyTakesNoTapJustAfterAClose.
        let spot = element("drawer.close").frame.intersection(menuKey)
        app.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: spot.midX, dy: spot.midY)).doubleTap()
        _ = waitUntil(5) { !self.element("menu.view").exists }
        pause(0.6)
        report("close_double", ["menu_view": element("menu.view").exists,
                                "spot": [spot.minX, spot.minY, spot.width, spot.height].map { Double($0) }])
        if element("menu.view").exists { _ = closeDrawer(key: "close_double_close") }
        _ = waitUntil(5) { !self.element("menu.view").exists }
        pause(0.5)
        report("sideways", ["feed": value("feed") ?? "", "frame": frame("card.\(newest)"),
                            "menu": value("menu.open") ?? "", "screen": [Double(app.frame.width)]])
        shot("5-sideways")
        element("feed").swipeLeft()
        _ = waitUntil(5) { self.value("feed") == "y1" }
        report("sideways_swipe", ["feed": value("feed") ?? "", "frame": frame("card.y1")])
        tap("menu.open", key: "menu_tap_2")
        tap("newcards.open", key: "newcards_tap_2")
        _ = need("newcards.view")
        tap("setting.cards.vertical", key: "vertical_tap")
        _ = waitValue("setting.cards.vertical", "on")
        tap("menu.back", key: "newcards_back_2")
        _ = need("menu.view")
        pause(0.5)

        // 6. End from the Menu.
        let ended = tap("session.end", key: "end_tap")
        let start = element("session.start").waitForExistence(timeout: 20)
        _ = waitUntil(20) { self.value("session.finishing") == "0" }
        report("ended", ["start": start, "tapped": ended != nil])
        // The start screen's menu key opens the same sheet: the settings and the last line, over START.
        tap("menu.open", key: "start_menu_tap")
        _ = need("menu.view")
        pause(0.4)
        let startMenu = look()
        report("start_menu", ["frame": frame("menu.view"), "toggle": element("record.toggle").exists,
                              "end": element("session.end").exists,
                              "links": element("transcript.open").exists || element("tech.open").exists,
                              "screen": value("setting.screen.auto", in: startMenu) ?? "",
                              "version": label("menu.version", in: startMenu) ?? "",
                              "close": closeKey("drawer.close"), "touchable": touchable(Self.liveIDs)])
        flickMenu("start_menu_flicked")

        // 7. A second session: the day's cards are still there, the newest in view under the line between sessions.
        tap("session.start", key: "start_2")
        guard waitLive(60) else { return XCTFail("the second session's link never came up") }
        pause(1)
        let day = look()
        let first = value("feed", in: day) ?? ""
        report("day", ["feed": first, "mark": label("session.mark", in: day) ?? "",
                       "earlier": day.map(\.id).filter { $0.hasPrefix("earlier.") && $0.split(separator: ".").count == 3 },
                       "mark_frame": frame("session.mark")])
        // A question about the earlier card goes to this session; the third makes this session's own card.
        tap("chat.open", key: "chat_earlier")
        _ = need("full.card")
        report("page_earlier", ["page": value("full.card") ?? "", "more": value("full.more") ?? "<none>"])
        ask("What was the first card about", answerAt: 1, key: "ask_4")
        ask("And the second", answerAt: 3, key: "ask_5")
        ask("And the third one", answerAt: 5, key: "ask_6")
        pause(1)
        tap("full.close", key: "close_page_2")
        tap("feed.latest", key: "latest_tap_2")
        let fresh = waitUntil(5) { !(self.value("feed") ?? "").contains("/") } ? value("feed") ?? "" : ""
        pause(0.5)
        let both = look()
        let earlierCards = both.map(\.id).filter { $0.hasPrefix("earlier.") && $0.split(separator: ".").count == 3 }
        report("two_sessions", ["feed": fresh, "new_frame": frame("card.\(fresh)"), "mark_frame": frame("session.mark"),
                                "earlier": earlierCards, "earlier_frames": earlierCards.map { frame($0) },
                                "order": both.map(\.id).filter { $0 == "card.\(fresh)" || $0 == "session.mark"
                                    || earlierCards.contains($0) },
                                "thread": label(first.isEmpty ? "" : "earlier.\(first.replacingOccurrences(of: "/", with: ".")).thread", in: both) ?? ""])
        shot("6-day")
        tap("record.toggle", key: "pause_tap_2")
        _ = waitValue("record.toggle", "off")
        shot("7-paused")
        tap("record.toggle", key: "resume_tap_2")
        _ = waitValue("record.toggle", "on")

        // End from the Menu again, so the session finishes.
        tap("menu.open", key: "menu_tap_3")
        tap("session.end", key: "end_tap_2")
        _ = element("session.start").waitForExistence(timeout: 20)
        _ = waitUntil(20) { self.value("session.finishing") == "0" }
        report("done", ["finished": value("session.finishing") ?? ""])
    }
}

/// The mean luminance (0 to 255, Rec. 709 weights) of the screenshot's pixels inside `rect`, in points of `scale`
/// pixels each; nil when the rectangle holds no pixel (as T4P's).
private func brightness(_ cg: CGImage, _ rect: CGRect, scale: CGFloat) -> Double? {
    let pixels = CGRect(x: rect.minX * scale, y: rect.minY * scale, width: rect.width * scale,
                        height: rect.height * scale).integral
        .intersection(CGRect(x: 0, y: 0, width: cg.width, height: cg.height))
    guard !pixels.isNull, pixels.width >= 1, pixels.height >= 1, let crop = cg.cropping(to: pixels) else { return nil }
    let w = Int(pixels.width), h = Int(pixels.height)
    var bytes = [UInt8](repeating: 0, count: w * h * 4)
    let drew = bytes.withUnsafeMutableBytes { buffer -> Bool in
        guard let ctx = CGContext(data: buffer.baseAddress, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                                  space: CGColorSpaceCreateDeviceRGB(),
                                  bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return false }
        ctx.draw(crop, in: CGRect(x: 0, y: 0, width: w, height: h))
        return true
    }
    guard drew else { return nil }
    var sum = 0.0
    for i in stride(from: 0, to: bytes.count, by: 4) {
        sum += 0.2126 * Double(bytes[i]) + 0.7152 * Double(bytes[i + 1]) + 0.0722 * Double(bytes[i + 2])
    }
    return sum / Double(w * h)
}
