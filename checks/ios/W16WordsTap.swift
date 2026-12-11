import XCTest

/// W16 Words Tap: a tap on what it hears opens the Transcript in the Menu's sheet (Atin, Thu Dec 3, 10:09 AM: "Tap
/// the words at the top that are appearing to have it slide down and show me a transcript"; W12 Settings, "The words
/// open the Transcript"). The server's script makes a line every 1.5 s and a viewer the Python side runs makes the
/// cards. The test reports what the screen shows at each step; `checks/w16_words_tap.py` makes the verdict.
final class W16WordsTap: FamiliarCheck {
    /// What the sheet covers: none of it may be touchable while it is open.
    static let under = ["menu.open", "record.state", "record.time", "hearing.open", "hearing.line", "hearing.hint",
                        "chat.open", "leave.open", "feed", "feed.latest"]

    private func frame(_ id: String) -> [Double] {
        let e = element(id)
        guard e.exists else { return [] }
        let f = e.frame
        return [f.minX, f.minY, f.width, f.height].map { Double($0) }
    }

    private func shot(_ name: String) {
        report("shot", ["name": name])
        pause(number("SHOT_PAUSE", 0))
    }

    /// The live screen: the card in view and its frame, the frames that must not move, the recording.
    private func live(_ key: String) {
        let seen = look()
        let inView = value("feed", in: seen) ?? ""
        let cards = ids("card", in: seen)
        report(key, ["feed": inView, "index": cards.firstIndex(of: inView) ?? -1, "count": cards.count,
                     "card": inView.isEmpty || inView == "listening" ? [] : frame("card.\(inView)"),
                     "open": frame("hearing.open"), "menu_key": frame("menu.open"),
                     "toggle_frame": frame("record.toggle"), "chat": frame("chat.open"), "stage": frame("feed"),
                     "toggle": value("record.toggle", in: seen) ?? "",
                     "open_label": label("hearing.open", in: seen) ?? "",
                     "lines": seen.filter { $0.id == "hearing.line" }.count,
                     "sheet": seen.contains { $0.id == "transcript.view" },
                     "screen": [Double(app.frame.width), Double(app.frame.height)]])
    }

    /// The sheet a tap on the words brought down: its keys, its label, its lines, and what it covers.
    private func sheet(_ key: String) {
        let seen = look()
        let ids = Set(seen.map(\.id))
        report(key, ["shown": ids.contains("transcript.view"), "frame": frame("transcript.view"),
                     "close": frame("drawer.close"), "back": ids.contains("menu.back"),
                     "title": label("drawer.title", in: seen) ?? "", "kind": label("full.kind", in: seen) ?? "",
                     "lines": seen.filter { $0.id == "transcript.line" }.count,
                     "toggle": value("record.toggle", in: seen) ?? "",
                     "touchable": Self.under.filter { hittable(element($0)) }])
    }

    /// A tap at a point of the screen, reported as `key`.
    private func tapAt(_ x: CGFloat, _ y: CGFloat, key: String, double: Bool = false) {
        report(key, ["x": Double(x), "y": Double(y), "double": double])
        let point = app.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: x, dy: y))
        if double { point.doubleTap() } else { point.tap() }
    }

    /// A tap on the words at `fy` of the touch's height (0 its top, 1 its foot) and `fx` of its width; true once the
    /// Transcript shows.
    @discardableResult
    private func tapWords(_ key: String, fx: CGFloat = 0.5, fy: CGFloat = 0.5, double: Bool = false) -> Bool {
        let touch = element("hearing.open")
        guard touch.waitForExistence(timeout: 10) else {
            report("missing", ["id": "hearing.open"])
            XCTFail("`hearing.open` (the words' touch) is not on the live screen")
            return false
        }
        let f = touch.frame
        tapAt(f.minX + f.width * fx, f.minY + f.height * fy, key: key, double: double)
        return element("transcript.view").waitForExistence(timeout: 5)
    }

    /// The sheet's ✕ CLOSE, after its guard; true once the sheet is gone.
    @discardableResult
    private func close(_ key: String) -> Bool {
        pause(Self.closeGuard)
        tap("drawer.close", key: key)
        return waitUntil(5) { !self.element("transcript.view").exists }
    }

    /// A quick drag up on the sheet's bar, from its right end (the label), as a thumb sends it away.
    private func flickBar(_ key: String) -> Bool {
        let bar = element("drawer.close").frame
        let x = app.frame.width - 60
        report(key, ["x": Double(x), "y": Double(bar.midY)])
        let origin = app.coordinate(withNormalizedOffset: .zero)
        origin.withOffset(CGVector(dx: x, dy: bar.midY))
            .press(forDuration: 0.05, thenDragTo: origin.withOffset(CGVector(dx: x, dy: max(1, bar.midY - 300))),
                   withVelocity: .fast, thenHoldForDuration: 0)
        return waitUntil(5) { !self.element("transcript.view").exists }
    }

    /// The Transcript's lines as drawn: label and frame, in the list's order, from one snapshot.
    private func rows() -> [(label: String, frame: CGRect)] {
        guard let root = try? app.snapshot() else { return [] }
        var out: [(label: String, frame: CGRect)] = []
        func walk(_ node: any XCUIElementSnapshot) {
            if node.identifier == "transcript.line" { out.append((label: node.label, frame: node.frame)) }
            node.children.forEach(walk)
        }
        walk(root)
        return out
    }

    /// The list held back: dragged toward earlier lines, a line in view stays where it is while lines arrive; flicked
    /// back to its end, it follows the newest line again.
    private func holdBack() {
        let want = Int(number("LINES", 16))
        let filled = waitUntil(60, every: 0.5) { self.rows().count >= want }
        let sheetFrame = element("transcript.view").frame
        let top = element("drawer.close").frame.maxY + 8
        let bottom = min(sheetFrame.maxY, app.frame.height)
        let atEnd = rows()
        report("hold_start", ["filled": filled, "count": atEnd.count, "top": Double(top), "bottom": Double(bottom),
                              "last": atEnd.last.map { [Double($0.frame.minY), Double($0.frame.maxY)] } ?? []])
        // Back toward earlier lines: a slow drag down in the list, held still before it lifts.
        let origin = app.coordinate(withNormalizedOffset: .zero)
        let from = origin.withOffset(CGVector(dx: app.frame.width / 2, dy: top + (bottom - top) * 0.3))
        from.press(forDuration: 0.05, thenDragTo: from.withOffset(CGVector(dx: 0, dy: 260)),
                   withVelocity: XCUIGestureVelocity(rawValue: 400), thenHoldForDuration: 0.4)
        pause(1.5)
        let back = rows()
        let watched = back.first { $0.frame.minY > top + 60 && $0.frame.maxY < bottom - 60 }
        let arrived = waitUntil(15, every: 0.5) { self.rows().count >= back.count + 2 }
        pause(0.5)
        let later = rows()
        let still = watched.flatMap { w in later.first { $0.label == w.label } }
        report("held", ["arrived": arrived, "before": back.count, "after": later.count, "watched": watched?.label ?? "",
                        "y_before": watched.map { Double($0.frame.minY) } ?? -1,
                        "y_after": still.map { Double($0.frame.minY) } ?? -1,
                        "last_before": back.last.map { [Double($0.frame.minY), Double($0.frame.maxY)] } ?? [],
                        "last_after": later.last.map { [Double($0.frame.minY), Double($0.frame.maxY)] } ?? []])
        // Back to the end: a flick up in the list; the newest line follows once it arrives.
        let up = origin.withOffset(CGVector(dx: app.frame.width / 2, dy: top + (bottom - top) * 0.8))
        up.press(forDuration: 0.05, thenDragTo: up.withOffset(CGVector(dx: 0, dy: -500)), withVelocity: .fast,
                 thenHoldForDuration: 0)
        pause(1.5)
        let resting = rows().count
        let more = waitUntil(15, every: 0.5) { self.rows().count >= resting + 1 }
        pause(0.8)
        let end = rows()
        report("follows", ["arrived": more, "count": end.count, "top": Double(top), "bottom": Double(bottom),
                           "last": end.last.map { [Double($0.frame.minY), Double($0.frame.maxY)] } ?? []])
    }

    /// At the list's end, a finger that rests on it, drifting 30 pt up as a thumb does, for 2.5 s while a line arrives
    /// under it, then lifts: the list still follows (the newest line in view with its room under it), and follows the
    /// next line too (Merge Captain's review, Dec 3: a touch that never moved it back stopped it following). A press
    /// that does not move at all starts no scroll phase on the simulator, so it proves nothing.
    private func stillTouch(_ key: String) {
        let sheet = element("transcript.view").frame
        let top = sheet.minY + 56
        let bottom = min(sheet.maxY, app.frame.height)
        let before = rows().count
        let at = app.coordinate(withNormalizedOffset: .zero)
            .withOffset(CGVector(dx: app.frame.width / 2, dy: top + (bottom - top) * 0.5))
        at.press(forDuration: 0.3, thenDragTo: at.withOffset(CGVector(dx: 0, dy: -30)),
                 withVelocity: XCUIGestureVelocity(rawValue: 60), thenHoldForDuration: 2.5)
        let under = rows().count
        pause(0.8)
        let released = rows()
        let more = waitUntil(10, every: 0.5) { self.rows().count >= released.count + 1 }
        pause(0.8)
        let next = rows()
        report(key, ["before": before, "under": under, "top": Double(top), "bottom": Double(bottom),
                     "released": released.last.map { [Double($0.frame.minY), Double($0.frame.maxY)] } ?? [],
                     "next_arrived": more,
                     "next": next.last.map { [Double($0.frame.minY), Double($0.frame.maxY)] } ?? []])
    }

    func testTheWordsOpenTheTranscript() {
        launch(["FAMILIAR_CARDS": "vertical"])
        guard waitLive(60) else { return XCTFail("the link never came up") }
        let want = Int(number("CARDS", 3))
        let ready = waitUntil(90, every: 0.5) {
            let seen = self.look()
            return self.ids("card", in: seen).count >= want && seen.filter { $0.id == "hearing.line" }.count >= 2
        }
        report("ready", ["ok": ready])
        guard ready else { return XCTFail("the feed never held \(want) cards with lines in the band") }
        pause(1.5)

        // 1. The feed moved back by hand to an earlier card, so its place is worth keeping.
        let stage = element("feed").frame
        let from = app.coordinate(withNormalizedOffset: .zero)
            .withOffset(CGVector(dx: stage.midX + stage.width * 0.2, dy: stage.minY + stage.height * 0.75))
        from.press(forDuration: 0.05, thenDragTo: from.withOffset(CGVector(dx: 0, dy: -stage.height * 0.45)),
                   withVelocity: XCUIGestureVelocity(rawValue: 900), thenHoldForDuration: 0)
        pause(2)
        live("before")
        shot("a-live")

        // 2. The band's top 16 pt take nothing: the sheet's bar ends there.
        let touch = element("hearing.open").frame
        tapAt(touch.midX, touch.minY - 8, key: "deaf_tap")
        pause(1)
        live("deaf")
        if element("transcript.view").exists { close("deaf_close") }

        // 3. A tap in the middle of the words; ✕ CLOSE puts him back where he was.
        tapWords("words_tap")
        pause(0.6)
        sheet("open")
        shot("b-open")
        close("close_tap")
        pause(1)
        live("closed")
        shot("d-after")

        // 4. Near the touch's top at its left, then a drag up on the bar closes it.
        tapWords("words_tap_top", fx: 0.08, fy: 0.05)
        pause(0.6)
        sheet("open_top")
        report("flick", ["closed": flickBar("bar_flick")])
        pause(1)
        live("flicked")

        // 5. Near its foot at its right.
        tapWords("words_tap_foot", fx: 0.92, fy: 0.95)
        pause(0.6)
        sheet("open_foot")
        close("close_foot")
        pause(1)
        live("closed_foot")

        // 6. A double tap: the sheet opens and stays, the recording untouched; the list holds back and follows.
        tapWords("words_double", double: true)
        pause(0.8)
        sheet("double")
        holdBack()
        stillTouch("still_words")
        close("close_double")
        pause(1)
        live("closed_double")

        // 7. Off the record: the same tap, the same sheet, PAUSED at its right; still off once it closes.
        tap("record.toggle", key: "pause_tap")
        _ = waitUntil(5) { self.value("record.toggle") == "off" }
        pause(0.6)
        live("paused_live")
        tapWords("words_paused")
        pause(0.6)
        sheet("paused_open")
        shot("c-paused-open")
        close("close_paused")
        pause(1)
        live("paused_closed")
        tap("record.toggle", key: "resume_tap")
        _ = waitUntil(5) { self.value("record.toggle") == "on" }

        // 8. From the Menu's row the Transcript keeps ← MENU, as built.
        openMenu()
        tap("transcript.open", key: "menu_transcript_tap")
        _ = element("transcript.view").waitForExistence(timeout: 5)
        report("menu_transcript", ["shown": element("transcript.view").exists, "back": element("menu.back").exists,
                                   "close": element("drawer.close").exists])
        _ = waitUntil(30, every: 0.5) { self.rows().count >= Int(self.number("LINES", 16)) }
        pause(1)
        stillTouch("still_menu")
        closeDrawer(key: "menu_close")
        pause(1)
        live("end")
    }
}
