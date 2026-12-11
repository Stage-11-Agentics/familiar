import AppIntents
import XCTest

/// *(w22)* HIGHLIGHT from the locked phone (day 2, ticket H3): `HighlightIntent`, which the Action button and Siri
/// perform, sends exactly what the key sends, `via` `shortcut`, and says when nothing records. The real button press
/// needs the phone and a person.
/// Run: `checks/on_atlas.sh ../ios/probe.py W22ShortcutProbes`.
@MainActor
final class W22ShortcutProbes: XCTestCase {
    nonisolated(unsafe) private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        room = try W18.setUp("w22-shortcut")
    }

    override func tearDown() {
        MainActor.assumeIsolated { HighlightIntent.model = nil }
        W18.tearDown(room)
        super.tearDown()
    }

    /// In the background, as with the phone locked in a pocket, `perform()` sends one `highlight`: the key's fields, an
    /// id of the key's shape, the press's time and sample, that audio ahead of it, and `via` `shortcut`.
    func testPerformSendsWhatTheKeySends() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-intent")
        XCTAssertTrue(W18.wait(10) { self.audioSent(server.heard(id)[...]) > 8_000 }, "no audio went before the press")
        XCTAssertTrue(m.highlight(), "the key's own press was refused")
        XCTAssertTrue(W18.wait(5) { self.presses(server, id).count == 1 })
        let key = try XCTUnwrap(presses(server, id).first)
        W18.settle(Highlight.keptFor + 0.5)

        m.backgrounded()
        HighlightIntent.model = m
        let pressed = Date()
        try perform()
        XCTAssertTrue(W18.wait(5) { self.presses(server, id).count == 2 }, "the intent's press never reached the server")
        let sent = try XCTUnwrap(presses(server, id).last)

        XCTAssertEqual(Set(sent.keys), Set(key.keys), "the intent sends other fields than the key")
        XCTAssertEqual(key["via"] as? String, "phone")
        XCTAssertEqual(sent["via"] as? String, "shortcut")
        let press = try XCTUnwrap(sent["id"] as? String)
        XCTAssertNotNil(press.range(of: "^h[0-9a-f]{16}$", options: .regularExpression), press)
        XCTAssertNotEqual(press, key["id"] as? String)
        let at = try XCTUnwrap((sent["at"] as? String).flatMap(Clock.parse), "no time on the press: \(sent)")
        XCTAssertEqual(at.timeIntervalSince(pressed), 0, accuracy: 0.5)
        let sample = try XCTUnwrap(sent["sample"] as? NSNumber, "no sample on the press: \(sent)").intValue
        XCTAssertGreaterThan(sample, (key["sample"] as? NSNumber)?.intValue ?? .max)
        let heard = server.heard(id)
        let place = try XCTUnwrap(heard.lastIndex { $0.type == "highlight" })
        XCTAssertGreaterThanOrEqual(audioSent(heard[..<place]), sample, "the press went ahead of its audio")
        m.endSession()
    }

    /// What it answers: the key's time for a press, and the same for a second one while the key reads KEPT, which sends
    /// nothing more.
    func testItAnswersWithTheKeysTimeAndKeepsADoubleTapAsOnePress() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-intent-twice")
        let pressed = Date()
        XCTAssertEqual(HighlightIntent.press(m, now: pressed), Highlight.kept(at: pressed))
        XCTAssertEqual(HighlightIntent.press(m, now: pressed.addingTimeInterval(1)), Highlight.kept(at: pressed))
        XCTAssertTrue(W18.wait(5) { self.presses(server, id).count == 1 }, "the press never went")
        W18.settle(1.0)
        XCTAssertEqual(presses(server, id).count, 1, "a double tap went as two presses")
        m.endSession()
    }

    /// No model, no session, off the record (a press just kept included), and after End: "Familiar isn't recording",
    /// and nothing goes.
    func testWithNothingRecordingItSaysSoAndSendsNothing() throws {
        let words = "Familiar isn't recording"
        XCTAssertEqual(HighlightIntent.press(nil), words)
        try perform()                                           // no model: it answers, it does not fail

        let server = try FakeServer()
        defer { server.close() }
        let idle = AppModel(config: W18.config(room, server: server.url))
        XCTAssertEqual(HighlightIntent.press(idle), words)
        XCTAssertEqual(idle.screen, .start, "a press started something")
        XCTAssertFalse(idle.capturing, "a press opened the input")

        let (m, id) = try live(server, "w22-intent-off")
        XCTAssertNotEqual(HighlightIntent.press(m), words)
        XCTAssertTrue(W18.wait(5) { self.presses(server, id).count == 1 })
        m.toggleRecord()
        XCTAssertFalse(m.onRecord)
        XCTAssertEqual(HighlightIntent.press(m), words, "off the record, right after a press")
        W18.settle(Highlight.keptFor + 0.5)
        XCTAssertEqual(HighlightIntent.press(m), words, "off the record")
        m.toggleRecord()
        m.endSession()
        XCTAssertEqual(HighlightIntent.press(m), words, "after End")
        W18.settle(1.0)
        XCTAssertEqual(presses(server, id).count, 1, "a press with nothing recording reached the server")
    }

    /// It never brings the app forward, runs on a locked phone, and is offered as an App Shortcut.
    func testItRunsLockedWithoutOpeningTheApp() {
        XCTAssertEqual(HighlightIntent.supportedModes, .background)
        XCTAssertEqual(HighlightIntent.authenticationPolicy, .alwaysAllowed)
        XCTAssertEqual(FamiliarShortcuts.appShortcuts.count, 1)
    }

    // MARK: helpers

    /// Performs the intent as the system does, from a synchronous test: an `async` one would hold the main queue the
    /// session needs while `W18.wait` runs the loop.
    private func perform() throws {
        nonisolated(unsafe) var outcome: Result<Void, Error>?
        Task { @MainActor in
            do {
                _ = try await HighlightIntent().perform()
                outcome = .success(())
            } catch {
                outcome = .failure(error)
            }
        }
        XCTAssertTrue(W18.wait(5) { outcome != nil }, "the intent never finished")
        try outcome?.get()
    }

    private func live(_ server: FakeServer, _ name: String) throws -> (AppModel, String) {
        let links = server.hellos.count
        let m = AppModel(config: W18.config(room, server: server.url))
        m.startSession()
        XCTAssertTrue(W18.wait(10) { server.hellos.count == links + 1 && m.capturing }, "the session never started")
        let id = server.hellos[links]
        server.acking = true
        server.name(id, as: name)
        server.status(id)
        XCTAssertTrue(W18.wait(5) { m.link == .live }, "the link never came up")
        return (m, id)
    }

    private func presses(_ server: FakeServer, _ id: String) -> [[String: Any]] {
        server.messages(id).filter { $0["type"] as? String == "highlight" }
    }

    private func audioSent(_ heard: ArraySlice<FakeServer.Heard>) -> Int {
        Int(heard.filter { $0.type == "audio" }.map { $0.sample + UInt64($0.count) }.max() ?? 0)
    }
}
