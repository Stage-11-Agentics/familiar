import SwiftUI
import UIKit
import XCTest

/// *(w22)* HIGHLIGHT on the phone (day 2, ticket H2): the key in the band under the feed sends `highlight` with the
/// press's time and its sample, after the audio before it; it reads KEPT for 3 s in a band that never moves; off the
/// record it does nothing; a press with no link goes on the next one with its own time, again until a card names it,
/// after a relaunch too; the `mark` card is quiet and the card about the press goes under it. Pictures go to
/// `/tmp/familiar-shots/w22-highlight-*.png` on the machine running the simulator.
/// Run: `checks/on_atlas.sh ../ios/probe.py W22HighlightProbes`.
@MainActor
final class W22HighlightProbes: XCTestCase {
    nonisolated(unsafe) private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        room = try W18.setUp("w22-highlight")
    }

    override func tearDown() {
        W18.tearDown(room)
        super.tearDown()
    }

    /// The key sends one `highlight`: an id of its own, `at` the press's time, `sample` the recording's length then,
    /// `via` `phone`, with that audio ahead of it. It reads KEPT and the time, taps once, takes no second press while
    /// it does, and reads HIGHLIGHT again after. The three keys and the band keep their frames throughout.
    func testTheKeySendsOneHighlightAndReadsKeptWhereItStands() throws {
        try W18.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-key")
        var taps = 0
        m.highlightHaptic = { taps += 1 }
        XCTAssertTrue(W18.wait(10) { self.audioSent(server, id) > 8_000 }, "no audio went before the press")
        let window = W18.host(LiveView(model: m))
        defer { window.isHidden = true }
        W18.settle(0.5)
        try W18.shoot("w22-highlight-ready", m)
        XCTAssertEqual(value("highlight.keep", window), "ready")
        XCTAssertEqual(label("highlight.keep", window), "Highlight")
        let before = frames(window)

        let pressed = Date()
        let key = try XCTUnwrap(W18.element("highlight.keep", in: window), "no HIGHLIGHT key")
        XCTAssertTrue(key.accessibilityActivate(), "HIGHLIGHT did not activate")
        XCTAssertTrue(W18.wait(1) { self.value("highlight.keep", window) == "kept" }, "the key does not read KEPT")
        XCTAssertEqual(label("highlight.keep", window), Highlight.kept(at: pressed))
        XCTAssertEqual(frames(window), before, "the band moved when the key read KEPT")
        try W18.shoot("w22-highlight-kept", m)
        XCTAssertFalse(m.highlight(), "a second press while the key reads KEPT was taken")
        XCTAssertEqual(taps, 1, "the press did not tap once")

        XCTAssertTrue(W18.wait(5) { self.presses(server, id).count == 1 }, "HIGHLIGHT never reached the server")
        let sent = try XCTUnwrap(presses(server, id).first)
        let press = try XCTUnwrap(sent["id"] as? String)
        XCTAssertNotNil(press.range(of: "^h[0-9a-f]{16}$", options: .regularExpression), press)
        XCTAssertEqual(sent["via"] as? String, "phone")
        let at = try XCTUnwrap((sent["at"] as? String).flatMap(Clock.parse), "no time on the press: \(sent)")
        XCTAssertEqual(at.timeIntervalSince(pressed), 0, accuracy: 0.5)
        let sample = try XCTUnwrap(sent["sample"] as? NSNumber, "no sample on the press: \(sent)").intValue
        XCTAssertGreaterThan(sample, 8_000)
        let heard = server.heard(id)
        let place = try XCTUnwrap(heard.firstIndex { $0.type == "highlight" })
        XCTAssertGreaterThanOrEqual(audioSent(heard[..<place]), sample, "the press went ahead of its audio")

        XCTAssertTrue(W18.wait(Highlight.keptFor + 2) { self.value("highlight.keep", window) == "ready" },
                      "the key did not read HIGHLIGHT again")
        XCTAssertEqual(label("highlight.keep", window), "Highlight")
        XCTAssertEqual(frames(window), before, "the band moved")
        XCTAssertEqual(presses(server, id).count, 1, "the press went twice on one link")
        XCTAssertTrue(m.highlight(), "a press after KEPT was refused")
        XCTAssertTrue(W18.wait(5) { self.presses(server, id).count == 2 })
        XCTAssertNotEqual(presses(server, id).last?["id"] as? String, press, "two presses, one id")
    }

    /// The three keys, in order, in one row of the 62-pt band, MY CARD 112 wide at the right end and the other two
    /// sharing the rest.
    func testTheBandIsChatHighlightMyCard() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        let window = W18.host(LiveView(model: m))
        defer { window.isHidden = true }
        W18.settle(0.5)
        let f = frames(window)
        let (chat, keep, card) = (f[0], f[1], f[2])
        XCTAssertEqual(chat.minX, 12, accuracy: 1)
        XCTAssertEqual(keep.minX, chat.maxX + 8, accuracy: 1)
        XCTAssertEqual(card.minX, keep.maxX + 8, accuracy: 1)
        XCTAssertEqual(card.maxX, 402 - 12, accuracy: 1)
        XCTAssertEqual(card.width, LiveView.contactWidth, accuracy: 1)
        XCTAssertEqual(chat.width, keep.width, accuracy: 1)
        for frame in f {
            XCTAssertEqual(frame.height, 42, accuracy: 1)
            XCTAssertEqual(frame.minY, chat.minY, accuracy: 1)
        }
        // The widest words the key holds fit it at full size.
        let words = W18.width("KEPT 12:58", .monospacedSystemFont(ofSize: 12, weight: .semibold), kern: 0.72)
        XCTAssertLessThanOrEqual(words + 20, keep.width, "KEPT and a two-digit hour does not fit")
        m.endSession()
    }

    func testTheKeysTimeIsOnATwelveHourClock() {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "America/Los_Angeles")!
        func words(_ hour: Int, _ minute: Int) -> String {
            let date = calendar.date(from: DateComponents(year: 2026, month: 12, day: 5, hour: hour, minute: minute))!
            return Highlight.kept(at: date, calendar: calendar)
        }
        XCTAssertEqual(words(14, 14), "Kept 2:14")
        XCTAssertEqual(words(0, 5), "Kept 12:05")
        XCTAssertEqual(words(12, 0), "Kept 12:00")
        XCTAssertEqual(words(9, 7), "Kept 9:07")
    }

    /// Off the record the key is dim and does nothing: no message, no tap, no KEPT. Back on the record it works.
    func testOffTheRecordItDoesNothing() throws {
        try W18.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-off")
        var taps = 0
        m.highlightHaptic = { taps += 1 }
        m.toggleRecord()
        XCTAssertFalse(m.onRecord)
        let window = W18.host(LiveView(model: m))
        defer { window.isHidden = true }
        W18.settle(0.5)
        XCTAssertEqual(value("highlight.keep", window), "off")
        try W18.shoot("w22-highlight-off", m)
        _ = W18.element("highlight.keep", in: window)?.accessibilityActivate()
        XCTAssertFalse(m.highlight(), "a press off the record was taken")
        W18.settle(1.0)
        XCTAssertEqual(presses(server, id).count, 0, "a press off the record went to the server")
        XCTAssertEqual(taps, 0)
        XCTAssertNil(m.keptHighlight())

        m.toggleRecord()
        XCTAssertTrue(W18.wait(2) { self.value("highlight.keep", window) == "ready" }, "back on, the key is not ready")
        XCTAssertTrue(m.highlight())
        XCTAssertTrue(W18.wait(5) { self.presses(server, id).count == 1 }, "back on, the press never went")
    }

    /// A press while the link is down goes on the next link with its own time and sample; unanswered, it goes again
    /// on the link after; once a card names it, never again.
    func testAPressWithNoLinkGoesOnTheNextOneUntilACardNamesIt() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, start) = try live(server, "w22-offline")
        XCTAssertTrue(W18.wait(10) { self.audioSent(server, start) > 8_000 })
        server.drop(start)
        XCTAssertTrue(W18.wait(10) { server.hellos.contains("w22-offline") }, "the app never came back")
        let pressed = Date()
        XCTAssertTrue(m.highlight(), "a press with no link was refused")
        W18.settle(1.5)
        XCTAssertEqual(presses(server, "w22-offline").count, 0, "it went before the link was up")

        resume(server, "w22-offline")
        XCTAssertTrue(W18.wait(5) { self.presses(server, "w22-offline").count == 1 }, "the press never went")
        let first = try XCTUnwrap(presses(server, "w22-offline").first)
        let at = try XCTUnwrap((first["at"] as? String).flatMap(Clock.parse))
        XCTAssertEqual(at.timeIntervalSince(pressed), 0, accuracy: 0.5, "it did not keep the press's own time")

        let links = server.hellos.count
        server.drop("w22-offline")
        XCTAssertTrue(W18.wait(10) { server.hellos.count > links })
        resume(server, "w22-offline")
        XCTAssertTrue(W18.wait(5) { self.presses(server, "w22-offline").count == 2 }, "unanswered, it did not go again")
        let again = try XCTUnwrap(presses(server, "w22-offline").last)
        for field in ["id", "at", "via"] { XCTAssertEqual(again[field] as? String, first[field] as? String, field) }
        XCTAssertEqual(again["sample"] as? NSNumber, first["sample"] as? NSNumber)

        let press = try XCTUnwrap(first["id"] as? String)
        server.send(mark("c1", press), to: "w22-offline")
        XCTAssertTrue(W18.wait(5) { m.cards.contains { $0.id == "c1" } })
        let before = server.hellos.count
        server.drop("w22-offline")
        XCTAssertTrue(W18.wait(10) { server.hellos.count > before })
        resume(server, "w22-offline")
        W18.settle(1.5)
        XCTAssertEqual(presses(server, "w22-offline").count, 2, "a press a card had named went again")
    }

    /// The press is on disk before anything: after a kill with no link, the relaunch sends it with its own time.
    func testAPressSurvivesARelaunch() throws {
        let server = try FakeServer()
        defer { server.close() }
        var first: AppModel? = try live(server, "w22-relaunch").0
        let start = server.hellos[0]
        XCTAssertTrue(W18.wait(10) { self.audioSent(server, start) > 8_000 })
        server.drop(start)
        XCTAssertTrue(W18.wait(10) { server.hellos.contains("w22-relaunch") })
        let pressed = Date()
        XCTAssertTrue(first!.highlight())
        XCTAssertTrue(W18.wait(5) { LocalSession.unfinished()?.intents.contains { $0.isHighlight } == true },
                      "the press is not on disk")
        let links = server.hellos.count
        try kill(&first)

        let next = AppModel(config: W18.config(room, server: server.url))
        next.launched()
        XCTAssertEqual(next.screen, .leftOpen)
        next.resumeLeftOpen()
        XCTAssertTrue(W18.wait(10) { server.hellos.count > links }, "the relaunch never reached the server")
        resume(server, "w22-relaunch")
        XCTAssertTrue(W18.wait(10) { self.presses(server, "w22-relaunch").count >= 1 },
                      "the relaunch never sent the press")
        let sent = try XCTUnwrap(presses(server, "w22-relaunch").last)
        let at = try XCTUnwrap((sent["at"] as? String).flatMap(Clock.parse))
        XCTAssertEqual(at.timeIntervalSince(pressed), 0, accuracy: 0.5)
        XCTAssertGreaterThan((sent["sample"] as? NSNumber)?.intValue ?? 0, 8_000)
        next.endSession()
    }

    /// The `mark` card comes without a buzz; the card about the press buzzes as any card, sits right under the `mark`
    /// card with `↳` in its head, and the `mark` card stays in view.
    func testTheCardAboutAPressGoesUnderItsMarkCard() throws {
        let m = W18.started(room)
        var buzzes = 0
        m.vibrate = { buzzes += 1 }
        try card(m, ["id": "old", "kind": "fact", "text": "The hall opens at nine."])
        m.cardBuzz = CardBuzz()
        buzzes = 0
        try receive(m, mark("c1", "haaaa"))
        XCTAssertEqual(buzzes, 0, "the confirmation buzzed")
        XCTAssertEqual(m.surfaced, "c1")
        try card(m, ["id": "c2", "kind": "fact", "text": "Dana Reyes measured it twice.", "highlight": "haaaa",
                     "deep": true])
        XCTAssertEqual(m.feed.map(\.key), ["c1", "c2", "old"])
        XCTAssertEqual(m.surfaced, "c1", "the card in view moved")
        XCTAssertEqual(m.missed, 0)
        XCTAssertEqual(buzzes, 1)
        XCTAssertEqual(m.card(for: "c2")?.heading, "↳ Fact")
        XCTAssertEqual(m.card(for: "c1")?.heading, "Marked")
        // A second card about the press goes after the first.
        try card(m, ["id": "c3", "kind": "question", "text": "Measured against what?", "highlight": "haaaa"])
        XCTAssertEqual(m.feed.map(\.key), ["c1", "c2", "c3", "old"])
        try W18.shoot("w22-highlight-thread", m)
        // The same card again, as a reattach sends it: once.
        try card(m, ["id": "c3", "kind": "question", "text": "Measured against what?", "highlight": "haaaa"])
        XCTAssertEqual(m.feed.count, 4)
        m.endSession()
    }

    /// A card that came between the press and its card: the card about the press still goes under its `mark` card and
    /// the newest card stays in view; moved back under the thread, LATEST counts it; from the listening page the
    /// `mark` card comes into view with it; with the `mark` card closed, it comes as any card does.
    func testWhereTheThreadLeavesTheView() throws {
        let m = W18.started(room)
        try card(m, ["id": "old", "kind": "fact", "text": "The hall opens at nine."])
        try receive(m, mark("c1", "hbbbb"))
        try card(m, ["id": "new", "kind": "fact", "text": "Lunch is on the roof."])
        XCTAssertEqual(m.surfaced, "new")
        try card(m, ["id": "c2", "kind": "fact", "text": "Wren Ito wrote the tables.", "highlight": "hbbbb"])
        XCTAssertEqual(m.feed.map(\.key), ["new", "c1", "c2", "old"])
        XCTAssertEqual(m.surfaced, "new")
        XCTAssertEqual(m.missed, 0, "a card under the one in view was counted on LATEST")

        m.feedRested("old")
        try card(m, ["id": "c3", "kind": "fact", "text": "The tables are public.", "highlight": "hbbbb"])
        XCTAssertEqual(m.feed.map(\.key), ["new", "c1", "c2", "c3", "old"])
        XCTAssertEqual(m.surfaced, "old", "the feed moved under him")
        XCTAssertEqual(m.missed, 1, "LATEST did not count a card over the one in view")

        m.feedRested(nil)
        try card(m, ["id": "c4", "kind": "fact", "text": "A second edition came out.", "highlight": "hbbbb"])
        XCTAssertEqual(m.surfaced, "c1", "from the listening page the thread did not come into view")

        m.feedMovedAt = nil
        m.close("c1")
        try card(m, ["id": "c5", "kind": "fact", "text": "It was reprinted.", "highlight": "hbbbb"])
        XCTAssertEqual(m.feed.first?.key, "c5", "with its mark card closed, it did not come at the newest end")
        m.endSession()
    }

    // MARK: helpers

    private func live(_ server: FakeServer, _ name: String) throws -> (AppModel, String) {
        let m = AppModel(config: W18.config(room, server: server.url))
        m.startSession()
        XCTAssertTrue(W18.wait(10) { server.hellos.count == 1 && m.capturing }, "the session never started")
        let id = server.hellos[0]
        server.acking = true
        server.name(id, as: name)
        server.status(id)
        XCTAssertTrue(W18.wait(5) { m.link == .live }, "the link never came up")
        return (m, id)
    }

    private func resume(_ server: FakeServer, _ id: String) {
        server.send(#"{"type":"resumed","session_id":"\#(id)","next_sample":0,"paused_spans":[]}"#, to: id)
        server.status(id)
    }

    private func presses(_ server: FakeServer, _ id: String) -> [[String: Any]] {
        server.messages(id).filter { $0["type"] as? String == "highlight" }
    }

    private func audioSent(_ server: FakeServer, _ id: String) -> Int {
        audioSent(server.heard(id)[...])
    }

    private func audioSent(_ heard: ArraySlice<FakeServer.Heard>) -> Int {
        Int(heard.filter { $0.type == "audio" }.map { $0.sample + UInt64($0.count) }.max() ?? 0)
    }

    private func mark(_ id: String, _ press: String) -> [String: Any] {
        ["type": "card", "id": id, "kind": "mark", "text": "Highlighted 2:14 PM · the last minute",
         "highlight": press, "span": ["from": Clock.stamp(Date().addingTimeInterval(-60)), "to": Clock.stamp()],
         "emitted_at": Clock.stamp()]
    }

    private func receive(_ m: AppModel, _ message: [String: Any]) throws {
        m.received(try JSONSerialization.data(withJSONObject: message))
    }

    private func card(_ m: AppModel, _ fields: [String: Any]) throws {
        try receive(m, fields.merging(["type": "card", "emitted_at": Clock.stamp()]) { a, _ in a })
    }

    private func value(_ id: String, _ window: UIWindow) -> String {
        W18.element(id, in: window)?.value(forKey: "accessibilityValue") as? String ?? ""
    }

    private func label(_ id: String, _ window: UIWindow) -> String {
        W18.element(id, in: window)?.accessibilityLabel ?? ""
    }

    /// CHAT, HIGHLIGHT and MY CARD, as drawn.
    private func frames(_ window: UIWindow) -> [CGRect] {
        ["chat.open", "highlight.keep", "leave.open"].map { W18.element($0, in: window)?.accessibilityFrame ?? .null }
    }

    private func kill(_ model: inout AppModel?) throws {
        weak var gone = model
        model = nil
        XCTAssertTrue(W18.wait(5) { gone == nil }, "the killed model stayed in memory")
    }
}
