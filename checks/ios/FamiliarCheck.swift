import XCTest

/// The lead's UI checks for the Familiar app (target FamiliarChecks, sources `checks/ios/`; owned by the swarm lead).
///
/// The checks find elements only by the accessibility identifiers in PROTOCOL.md ("The iPhone app"), act, and report
/// what they saw as `CHECK <key> <json>` lines on stdout, each with `at`, the local time (ISO 8601 with milliseconds
/// and offset). The Python side (`checks/a*.py`, harness `checks/ios.py`) makes every verdict from those lines, the
/// server's session folder and the app's container. A check fails here only when it cannot go on (an element never
/// appeared), with a message that names the identifier.
///
/// Values arrive from the harness as `TEST_RUNNER_<KEY>` and reach this process as `<KEY>`: every `FAMILIAR_*` key is
/// copied into the app's launch environment (with FAMILIAR_STILL=1 always); `CHECK_*` keys steer the test. States are
/// read from accessibility values (`status.connection`, `input.live`, `record.toggle`), as PROTOCOL.md rules.
///
/// *(w13)* The 0.8 live screen (W12 Settings): End, the Transcript and Tech are in the Menu (`openMenu`, `endSession`,
/// `openTranscript`, `openTech`, `closeDrawer`); a line is typed on a card's page (`typeOnPage`, `closePage`); the feed
/// holds the day's cards, newest on top, and only the card in view (`feed`'s value) is sure to be on screen
/// (`toLatest`, `bringIntoView`); taps on a card that just came into view wait `guardWait` (rule 8).
@MainActor
class FamiliarCheck: XCTestCase {
    static let bundleID = "com.gregorovich.familiar"
    var app: XCUIApplication!
    /// (w13) Whether this test has looked for the software keyboard's first-use tip (`dismissKeyboardTip`).
    var keyboardTipChecked = false

    var environment: [String: String] { ProcessInfo.processInfo.environment }

    func param(_ key: String, _ fallback: String) -> String { environment["CHECK_" + key] ?? fallback }

    func number(_ key: String, _ fallback: Double) -> Double { Double(param(key, "")) ?? fallback }

    // MARK: reporting

    static func stamp(_ date: Date = Date()) -> String {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        f.timeZone = .current
        return f.string(from: date)
    }

    /// One `CHECK <key> {"at": ..., ...}` line for the Python side.
    func report(_ key: String, _ fields: [String: Any] = [:], at date: Date = Date()) {
        var row = fields
        if row["at"] == nil { row["at"] = Self.stamp(date) }
        let data = (try? JSONSerialization.data(withJSONObject: row, options: [.sortedKeys])) ?? Data("{}".utf8)
        let line = "CHECK \(key) " + String(decoding: data, as: UTF8.self) + "\n"
        FileHandle.standardOutput.write(Data(line.utf8))
    }

    // MARK: the app

    /// Launches the app with every FAMILIAR_* key the harness passed (PROTOCOL.md, Launch environment), its `TZ` from
    /// CHECK_APP_TZ when given, and always FAMILIAR_STILL=1 (no endless animation, so XCTest's idle wait never stalls). Reports `launching` just before
    /// (no input can have played earlier) and `launched` once XCTest has the app idle.
    func launch(_ extra: [String: String] = [:], dropping: Set<String> = []) {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: Self.bundleID)
        var given: [String: String] = ["FAMILIAR_STILL": "1"]
        for (key, value) in environment where key.hasPrefix("FAMILIAR_") && !dropping.contains(key) {
            given[key] = value
        }
        // (w12) The app's time zone, when the check names one (talk times read the phone's own zone).
        if let zone = environment["CHECK_APP_TZ"], !zone.isEmpty { given["TZ"] = zone }
        for (key, value) in extra { given[key] = value }
        // Never the standing server by default: a check that names none gets one where nothing listens (the same
        // address as LaunchConfig.unroutableServer, which this target cannot see).
        if given["FAMILIAR_SERVER"] == nil { given["FAMILIAR_SERVER"] = "ws://127.0.0.1:9/ws" }
        app.launchEnvironment = given
        report("launching")
        app.launch()
        self.app = app
        report("launched", ["env": given.keys.sorted().joined(separator: ",")])
    }

    /// Kills the app (as iOS does; nothing in its memory survives) and reports `killed`.
    func kill() {
        app.terminate()
        report("killed")
    }

    /// Taps a system permission alert away if one is showing (none is expected with FAMILIAR_INPUT_FILE).
    func allowSystemAlerts() {
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        let alert = springboard.alerts.firstMatch
        guard alert.exists else { return }
        for label in ["Allow", "Allow While Using App", "OK"] where alert.buttons[label].exists {
            alert.buttons[label].tap()
            report("system_alert", ["button": label])
            return
        }
    }

    // MARK: elements (by PROTOCOL.md identifiers only)

    func element(_ id: String) -> XCUIElement {
        app.descendants(matching: .any).matching(identifier: id).firstMatch
    }

    typealias Seen = [(id: String, label: String, value: String)]

    /// Every element with an identifier, as (identifier, label, accessibility value), from one snapshot of the
    /// app's tree. A snapshot that fails three times running is a failure of the check, never an empty screen; call
    /// it only while the app is in front.
    func look() -> Seen {
        var root: (any XCUIElementSnapshot)?
        var problem = ""
        for attempt in 0..<3 {
            do {
                root = try app.snapshot()
                break
            } catch {
                problem = "\(error)"
                if attempt < 2 { pause(0.2) }
            }
        }
        guard let root else {
            report("snapshot_failed", ["error": problem])
            XCTFail("could not read the app's screen (snapshot failed 3 times: \(problem))")
            return []
        }
        var out: Seen = []
        func walk(_ node: any XCUIElementSnapshot) {
            if !node.identifier.isEmpty {
                let value = node.value.map { "\($0)" } ?? ""
                out.append((node.identifier, node.label, value))
            }
            for child in node.children { walk(child) }
        }
        walk(root)
        return out
    }

    func label(_ id: String, in seen: Seen? = nil) -> String? {
        (seen ?? look()).first { $0.id == id }?.label
    }

    /// The accessibility value of the element `id` (PROTOCOL.md's state seams), or nil when it is not there.
    func value(_ id: String, in seen: Seen? = nil) -> String? {
        (seen ?? look()).first { $0.id == id }?.value
    }

    /// The `<id>` of every `<kind>.<id>` element (no further dot), in tree order: cards, proposals, person cards.
    func ids(_ kind: String, in seen: Seen) -> [String] {
        var out: [String] = []
        for item in seen where item.id.hasPrefix(kind + ".") {
            let rest = String(item.id.dropFirst(kind.count + 1))
            if !rest.isEmpty, !rest.contains("."), !out.contains(rest) { out.append(rest) }
        }
        return out
    }

    // MARK: waiting and acting

    @discardableResult
    func waitUntil(_ timeout: Double, every: Double = 0.25, _ condition: () -> Bool) -> Bool {
        let end = Date().addingTimeInterval(timeout)
        while Date() < end {
            if condition() { return true }
            Thread.sleep(forTimeInterval: every)
        }
        return condition()
    }

    func pause(_ seconds: Double) {
        if seconds > 0 { Thread.sleep(forTimeInterval: seconds) }
    }

    /// Whether a tap would reach `e` now. `isHittable` asked of an element that is coming or going (a card arriving
    /// under a sheet) raises "Failed to determine hittability ... Activation point invalid" instead of answering, and
    /// that failed W16 Words Tap once (Diarize, Dec 3, 2:00 PM). An element with no settled frame on the screen is
    /// not touchable; the one that is settled is asked, and that XCTest issue, should it still come, is expected and
    /// read as not hittable.
    func hittable(_ e: XCUIElement) -> Bool {
        guard e.exists else { return false }
        let first = e.frame
        guard !first.isNull, !first.isEmpty, first.origin.x.isFinite, first.origin.y.isFinite,
              app.frame.intersects(first) else { return false }
        Thread.sleep(forTimeInterval: 0.05)
        guard e.exists, e.frame == first else { return false }        // moving: not settled, not touchable yet
        let options = XCTExpectedFailure.Options()
        options.isStrict = false
        options.issueMatcher = { $0.compactDescription.contains("hittability") }
        var hit = false
        XCTExpectFailure("hittability undetermined while the element moved", options: options) {
            hit = e.isHittable
        }
        return hit
    }

    func pause(until date: Date) {
        pause(date.timeIntervalSinceNow)
    }

    /// Waits for `status.connection`'s value to be `live`, reporting each value it shows on the way.
    @discardableResult
    func waitLive(_ timeout: Double) -> Bool {
        var last = ""
        return waitUntil(timeout, every: 0.25) {
            self.allowSystemAlerts()
            let now = self.value("status.connection") ?? "<none>"
            if now != last {
                last = now
                self.report("connection", ["value": now])
            }
            return now == "live"
        }
    }

    /// Taps the element with identifier `id`, reporting `key` with the moments just before and just after the tap
    /// (`start`, `end`; XCTest waits for the app to idle around the synthesized touch, so the touch lands between).
    /// Returns `start`, a moment the element was confirmed on screen, or nil when it never appeared.
    @discardableResult
    func tap(_ id: String, key: String, timeout: Double = 10, fields: [String: Any] = [:]) -> Date? {
        let target = element(id)
        // `exists` answers at once; `waitForExistence` polls about once a second, long enough for a card the app
        // legitimately replaces to leave between the test's look and its tap.
        guard target.exists || target.waitForExistence(timeout: timeout) else {
            report("missing", ["id": id])
            XCTFail("`\(id)` did not appear within \(Int(timeout)) s (PROTOCOL.md names it)")
            return nil
        }
        let start = Date()
        target.tap()
        let end = Date()
        var row = fields
        row["id"] = id
        row["start"] = Self.stamp(start)
        row["end"] = Self.stamp(end)
        report(key, row, at: start)
        return start
    }

    /// Taps `id` only if it is on screen right now, reporting as `tap` does; nil (and no failure) when it is not,
    /// for elements the app may replace at any moment (one card slot: a newer card takes it).
    @discardableResult
    func tapIfPresent(_ id: String, key: String, fields: [String: Any] = [:]) -> Date? {
        guard element(id).exists else { return nil }
        return tap(id, key: key, timeout: 0, fields: fields)
    }

    /// Sends the app home, then locks the simulator (the private `pressLockButton`, as the lead's Pathfind proved).
    func lockDevice() {
        let selector = NSSelectorFromString("pressLockButton")
        guard XCUIDevice.shared.responds(to: selector) else {
            XCTFail("this simulator cannot lock (no pressLockButton)")
            return
        }
        _ = XCUIDevice.shared.perform(selector)
    }

    // MARK: (w13) the 0.8 live screen: the Menu and its drawers, a card's page, the feed

    /// Rule 8's guard (W12 Settings, "The feed"): for 0.8 s after the feed moved a card into view by itself (a card or
    /// a spoken line arriving), taps on the stage's cards (✕, feedback keys, opening) do nothing. A check that taps a
    /// card as it arrives waits this long after it appeared.
    static let guardWait: Double = 1.0

    /// Opens the Menu (`menu.view`) from anywhere on the live screen: a card's page is closed first (it covers the top
    /// line, so `menu.open` is not there), the Transcript or Tech goes back to it with `menu.back`, else the Menu key
    /// (`menu.open`) opens it. Fails when the Menu never shows. *(w13)* Since Dec 3, 8:35 AM the Menu is a sheet over
    /// the whole screen: the top line, `menu.open` with it, is under it until it closes (`closeDrawer`).
    func openMenu() {
        if element("menu.view").exists { return }
        if element("full.card").exists { closePage() }
        if element("menu.back").exists {
            tap("menu.back", key: "menu_back")
        } else {
            tap("menu.open", key: "menu_open")
        }
        XCTAssertTrue(element("menu.view").waitForExistence(timeout: 5),
                      "`menu.view` did not show after `menu.open` (the Menu holds End, Transcript and Tech)")
    }

    /// Opens the Transcript from the Menu (`transcript.open`); true once `transcript.view` shows.
    @discardableResult
    func openTranscript(key: String = "transcript_open") -> Bool {
        if element("transcript.view").exists { return true }
        openMenu()
        tap("transcript.open", key: key)
        return element("transcript.view").waitForExistence(timeout: 5)
    }

    /// Opens the technical view from the Menu (`tech.open`); true once `tech.view` shows.
    @discardableResult
    func openTech(key: String = "tech_open") -> Bool {
        if element("tech.view").exists { return true }
        openMenu()
        tap("tech.open", key: key)
        return element("tech.view").waitForExistence(timeout: 5)
    }

    /// *(w13)* How long the Menu's ✕ CLOSE takes no tap after the sheet opens, or after `← MENU` brings the Menu back
    /// in its place (a double tap on the menu key must not open and close it); 0.3 s in the app.
    static let closeGuard: Double = 0.35

    /// Closes the Menu's sheet, whichever view it shows: from the Transcript or Tech `← MENU` (`menu.back`) first, then
    /// the Menu's ✕ CLOSE (`drawer.close`), after its guard. True once no sheet shows.
    @discardableResult
    func closeDrawer(key: String = "drawer_close") -> Bool {
        if element("menu.back").exists {
            tap("menu.back", key: key + "_back")
            _ = element("menu.view").waitForExistence(timeout: 5)
        }
        guard element("drawer.close").exists else { return true }
        pause(Self.closeGuard)
        tap("drawer.close", key: key)
        return waitUntil(5) { !self.element("drawer.close").exists && !self.element("menu.view").exists }
    }

    /// Types a line as he does in 0.8: CHAT (`chat.open`) opens the page of the card in view (on the listening page, a
    /// page of his own; a page already open is used as it is), the text goes into its box (`chat.field`) and SEND
    /// (`chat.send`, reported as `key` with the text) sends it. The page stays open. Returns the moment the send was
    /// confirmed on screen (the tap's start), nil when the page or its box never showed.
    @discardableResult
    func typeOnPage(_ text: String, key: String) -> Date? {
        // (w13) The Menu's sheet covers CHAT: closed first, as he would.
        if !element("full.card").exists, element("drawer.close").exists || element("menu.back").exists {
            closeDrawer(key: "sheet_close")
        }
        if !element("full.card").exists {
            tap("chat.open", key: "chat_open")
            guard element("full.card").waitForExistence(timeout: 5) else {
                report("missing", ["id": "full.card"])
                XCTFail("CHAT (`chat.open`) did not open a page (`full.card`)")
                return nil
            }
        }
        guard tap("chat.field", key: "chat_field") != nil else { return nil }
        dismissKeyboardTip()
        element("chat.field").typeText(text)
        return tap("chat.send", key: key, fields: ["text": text])
    }

    /// The first time a simulator shows the software keyboard, a tip covers its keys ("Speed up your typing by sliding
    /// your finger ... Continue") and swallows `typeText`; a page focuses `chat.field` as it opens, so the software
    /// keyboard shows. Once per test, with the keyboard up (waited for up to 3 s), taps the tip's CONTINUE where it
    /// shows (the app, then SpringBoard). Reports `keyboard_tip` {dismissed, keyboard}.
    func dismissKeyboardTip() {
        guard !keyboardTipChecked else { return }
        keyboardTipChecked = true
        guard app.keyboards.firstMatch.waitForExistence(timeout: 3) else {
            report("keyboard_tip", ["dismissed": false, "keyboard": false])
            return
        }
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        for owner in [app!, springboard] {
            let button = owner.buttons["Continue"]
            if button.waitForExistence(timeout: 1.5) {
                button.tap()
                report("keyboard_tip", ["dismissed": true, "keyboard": true])
                return
            }
        }
        report("keyboard_tip", ["dismissed": false, "keyboard": true])
    }

    /// CLOSE on a card's page (`full.close`), reported as `key`; true once the page has gone.
    @discardableResult
    func closePage(key: String = "page_close") -> Bool {
        guard element("full.close").exists else { return !element("full.card").exists }
        tap("full.close", key: key)
        return waitUntil(5) { !self.element("full.card").exists }
    }

    /// Puts a page's keyboard away as he does: a tap on the page's body, in its left margin just under the bar, where
    /// there is no control ("a tap on it puts the keyboard away"). The keyboard comes up with a page opened on the
    /// record; a check that reads or taps the lower part of a page puts it away first. Nothing when no keyboard shows
    /// (a simulator with a hardware keyboard shows none).
    func keyboardDown() {
        let close = element("full.close")
        guard close.exists, app.keyboards.firstMatch.waitForExistence(timeout: 1.5) else { return }
        let bar = close.frame
        app.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: 6, dy: bar.maxY + 20)).tap()
        let down = waitUntil(3) { !self.app.keyboards.firstMatch.exists }
        report("keyboard_down", ["down": down])
    }

    /// Scrolls a card's page until `id` lies whole between its bar and its box, dragging the body slowly so nothing
    /// flings (a drag also puts the keyboard away).
    func revealOnPage(_ id: String) {
        let target = element(id)
        guard target.waitForExistence(timeout: 5) else { return }
        for _ in 0..<6 {
            let top = element("full.close").frame.maxY + 16
            let field = element("chat.field")
            let bottom = (field.exists ? field.frame.minY : app.frame.height * 0.75) - 16
            let f = target.frame
            if f.minY >= top, f.maxY <= bottom { return }
            let middle = (top + bottom) / 2
            let dy = max(-300, min(300, middle - f.midY))
            let from = app.coordinate(withNormalizedOffset: .zero)
                .withOffset(CGVector(dx: app.frame.width / 2, dy: middle))
            from.press(forDuration: 0.05, thenDragTo: from.withOffset(CGVector(dx: 0, dy: dy)), withVelocity: .slow,
                       thenHoldForDuration: 0.15)
            pause(0.5)
        }
    }

    /// `↑ LATEST` (`feed.latest`, rule 9) when it shows: back to the newest card, so the cards that come next come
    /// into view at the top (rule 6). True when it was tapped.
    @discardableResult
    func toLatest(key: String = "latest") -> Bool {
        tapIfPresent("feed.latest", key: key) != nil
    }

    /// Brings the card with identifier `id` (`person.<slug>`, `card.<id>`) into view by moving the feed with slow
    /// drags, as he does (only the card in view is sure to be on screen; earlier ones lie below it). It is in view once
    /// `feed` reads `key`, its card id. True once it is; reports `brought` when it gives up after `tries` drags.
    @discardableResult
    func bringIntoView(_ id: String, key: String, tries: Int = 8) -> Bool {
        for _ in 0..<tries {
            if value("feed") == key { return true }
            let feed = element("feed")
            guard feed.exists else { break }
            let stage = feed.frame
            let reach = stage.height * 0.75
            // The newest card is on top: an earlier card lies below, and the feed is dragged up to reach it.
            var dy: CGFloat = -reach
            let target = element(id)
            if target.exists {
                dy = max(-reach, min(reach, stage.minY + 8 - target.frame.minY))
                // At its place but not named in view: a small drag it comes back from, so the feed rests on it.
                if abs(dy) < 4 { dy = 30 }
            }
            let y = dy < 0 ? stage.maxY - 24 : stage.minY + 24
            let from = app.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: stage.midX, dy: y))
            from.press(forDuration: 0.05, thenDragTo: from.withOffset(CGVector(dx: 0, dy: dy)), withVelocity: .slow,
                       thenHoldForDuration: 0.2)
            pause(0.8)
        }
        let reached = value("feed") == key
        if !reached { report("brought", ["id": id, "key": key, "in_view": value("feed") ?? "<none>"]) }
        return reached
    }

    /// Ends the session as he does in 0.8: the Menu (`menu.open`), then END SESSION (`session.end`, present only while
    /// the Menu shows), and waits until its end is confirmed: the start screen shows at once
    /// (`session.start`), and `session.finishing` reads 0 once the server's `stopped` has come (the last sample acked,
    /// then `stop`). *(w10)* It used to wait a fixed 3 s: a session still ending was then killed with the test, and
    /// the server never heard its `stop` (A3 at 2d14def: the next test's launch resumed it). Fails after
    /// CHECK_END_TIMEOUT (default 20 s), in the test whose End it was. Reports `done` with `ended` (the start screen
    /// showed), `finished` (nothing left finishing) and `seconds` from the tap.
    func endSession() {
        openMenu()
        guard let tapped = tap("session.end", key: "end") else { return }
        let deadline = tapped.addingTimeInterval(number("END_TIMEOUT", 20))
        let ended = element("session.start").waitForExistence(timeout: max(0, deadline.timeIntervalSinceNow))
        let finished = ended && waitUntil(max(0, deadline.timeIntervalSinceNow), every: 0.2) {
            self.value("session.finishing") == "0"
        }
        report("done", ["ended": ended, "finished": finished,
                        "seconds": (Date().timeIntervalSince(tapped) * 1000).rounded() / 1000])
        XCTAssertTrue(ended, "after `session.end` the start screen never showed `session.start`")
        XCTAssertTrue(finished, "after `session.end` the ended session was still finishing (`session.finishing` "
                      + "\(value("session.finishing") ?? "<none>")) after \(Int(number("END_TIMEOUT", 20))) s: its "
                      + "server never confirmed the end")
    }
}
