import SwiftUI
import UIKit
import XCTest

/// *(w22 D3)* The FEEDBACK keys (PROTOCOL.md, "Day 2 (w22)", D3): FEEDBACK is the Menu's first link row (live, and on
/// the start screen's Menu) and opens a box with SEND; a card's page has FEEDBACK in its box's row, which sends the
/// line with that card, off the record too; CHAT's page has it as a switch, with no card. Each goes as `feedback`
/// {ref, text, at, about?, session_id?} on a link of its own and is confirmed by the server's `feedback` card; offline
/// or to a server without the message it is kept on the phone and goes later. Every line here is made up. Pictures go
/// to `/tmp/familiar-shots/w22-feedback-*.png` on the machine running the simulator.
/// Run: `checks/on_atlas.sh ../ios/probe.py W22FeedbackProbes`.
@MainActor
final class W22FeedbackProbes: XCTestCase {
    nonisolated(unsafe) private var room: URL!
    nonisolated(unsafe) private var file: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        room = try W18.setUp("w22-feedback")
        file = FileManager.default.temporaryDirectory.appendingPathComponent("w22-feedback-\(UUID().uuidString).json")
        FeedbackStore.file = file
        FeedbackStore.sending = false
        FeedbackStore.answerWait = 2
        FeedbackStore.retryGap = 1
    }

    override func tearDown() {
        W18.tearDown(room)
        if let file { try? FileManager.default.removeItem(at: file) }
        FeedbackStore.file = nil
        FeedbackStore.sending = false
        FeedbackStore.answerWait = 10
        FeedbackStore.retryGap = 30
        FeedbackStore.failNextWrite = false
        super.tearDown()
    }

    // MARK: the Menu

    /// The Menu's first link row is FEEDBACK, with END SESSION and the last line still on the screen; it opens the box
    /// and SEND in the Menu's place. The start screen's Menu has the row too.
    func testFeedbackIsTheMenusFirstRowAndOpensTheBox() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        m.drawer = .menu
        let window = W18.host(LiveView(model: m, drawer: .menu))
        defer { window.isHidden = true }
        W18.settle(0.6)
        let row = try XCTUnwrap(W18.element("feedback.open", in: window), "no FEEDBACK row in the Menu")
        // (Dec 6) Schedule is a tile in the Menu's first row; the link row under FEEDBACK is New card settings.
        let cards = try XCTUnwrap(W18.element("newcards.open", in: window)).accessibilityFrame
        XCTAssertEqual(row.accessibilityFrame.maxY, cards.minY, accuracy: 1.5, "FEEDBACK is not just over NEW CARD SETTINGS")
        let end = try XCTUnwrap(W18.element("session.end", in: window)).accessibilityFrame
        let version = try XCTUnwrap(W18.element("menu.version", in: window)).accessibilityFrame
        XCTAssertLessThanOrEqual(end.maxY, version.minY, "END SESSION runs into the Menu's last line")
        XCTAssertLessThanOrEqual(version.maxY, window.bounds.height, "the Menu's last line is off the screen")
        try W18.shoot("w22-feedback-menu", m)

        XCTAssertTrue(row.accessibilityActivate())
        XCTAssertEqual(m.drawer, .feedback)
        W18.settle(0.6)
        XCTAssertNotNil(find("feedback.view", window), "FEEDBACK did not open in the Menu's place")
        XCTAssertNotNil(find("feedback.send", window), "no SEND")
        // The box (a hostless bundle's walk hands out no text field): it holds the keyboard.
        XCTAssertTrue(W18.wait(2) { Self.typing(window) }, "the box did not take the keyboard")
        try Self.render(window, "w22-feedback-sheet")

        let start = W18.host(MenuSheet(model: AppModel(config: W18.config(room)), open: .menu, start: true,
                                       close: {}, rest: .constant(true)))
        defer { start.isHidden = true }
        W18.settle(0.6)
        XCTAssertNotNil(find("feedback.open", start), "no FEEDBACK row on the start screen's Menu")
    }

    /// SEND on the sheet with no session: `feedback` {ref, text, at} on a link of its own; the server's card with that
    /// ref notes it, the row says so, and nothing is left on disk.
    func testSendFromTheSheetReachesTheServerAndIsConfirmed() throws {
        try W18.enableAccessibility()
        FeedbackStore.sending = true
        let server = try FakeServer()
        defer { server.close() }
        let m = AppModel(config: W18.config(room, server: server.url))
        m.drafts[FeedbackSheet.draftKey] = "  The start screen is too dim.  "
        let window = W18.host(FeedbackSheet(model: m))
        defer { window.isHidden = true }
        W18.settle(0.5)
        let send = try XCTUnwrap(find("feedback.send", window))
        XCTAssertTrue(send.accessibilityActivate(), "SEND did not activate")
        XCTAssertTrue(W18.wait(5) { self.sent(server).count == 1 }, "no `feedback` reached the server")
        let message = try XCTUnwrap(sent(server).first)
        XCTAssertEqual(Set(message.keys), ["type", "ref", "text", "at"], "fields beyond the names: \(message.keys)")
        XCTAssertEqual(message["text"] as? String, "The start screen is too dim.")
        let ref = try XCTUnwrap(message["ref"] as? String)
        XCTAssertNotNil(ref.range(of: "^[A-Za-z0-9_-]{1,64}$", options: .regularExpression), "a bad ref: \(ref)")
        XCTAssertNotNil((message["at"] as? String).flatMap(Clock.parse))
        XCTAssertNil(server.greetings.first { $0["type"] as? String == "start" }, "feedback started a session")
        XCTAssertNil(m.drafts[FeedbackSheet.draftKey], "the box kept the words after SEND")
        W18.settle(0.3)
        XCTAssertEqual(find("feedback.item.0", window)?.accessibilityValue, "waiting")

        server.send(Self.confirmation(ref, "The start screen is too dim."), to: "")
        XCTAssertTrue(W18.wait(5) { m.captainBox.item(ref)?.state == .noted }, "the server's card did not note it")
        W18.settle(0.3)
        XCTAssertEqual(find("feedback.item.0", window)?.accessibilityValue, "noted")
        XCTAssertTrue(FeedbackStore.read(file).isEmpty, "the file still holds a noted item")
        XCTAssertTrue(m.cards.isEmpty, "a card went into a feed with no session")
    }

    // MARK: a card's page

    /// FEEDBACK in a card page's box, off the record: the box comes on, SEND sends the line with the card and nothing
    /// to the agent; the key goes off and the box's line says what became of it. The server's card goes into the live
    /// feed, with no buzz and never reported rendered.
    func testACardPagesFeedbackCarriesTheCardAndWorksOffTheRecord() throws {
        try W18.enableAccessibility()
        FeedbackStore.sending = true
        let server = try FakeServer()
        defer { server.close() }
        let m = AppModel(config: W18.config(room, server: server.url))
        m.startSession()
        XCTAssertTrue(W18.wait(5) { !server.hellos.isEmpty }, "the session said no hello")
        let session = server.hellos[0]
        server.name(session, as: "w22-feedback")
        server.status(session)
        XCTAssertTrue(W18.wait(5) { m.sessionID == "w22-feedback" })
        receive(m, ["type": "card", "id": "c1", "kind": "fact", "text": "The tide tables were drawn by hand.",
                    "emitted_at": Clock.stamp()])
        m.toggleRecord()
        XCTAssertFalse(m.onRecord)
        m.drafts["c1"] = "This card should say which harbour."
        let window = W18.host(CardPage(key: "c1", model: m, close: {}))
        defer { window.isHidden = true }
        W18.settle(0.6)
        let key = try XCTUnwrap(find("chat.feedback", window), "no FEEDBACK key on the card's page")
        XCTAssertEqual(key.accessibilityValue, "off")
        XCTAssertTrue(key.accessibilityActivate(), "FEEDBACK did not activate off the record")
        W18.settle(0.5)
        XCTAssertEqual(find("chat.feedback", window)?.accessibilityValue, "on")
        XCTAssertEqual(find("chat.to", window)?.accessibilityLabel, "To the Captain")
        XCTAssertTrue(try XCTUnwrap(find("chat.send", window)).accessibilityActivate(), "SEND is off with FEEDBACK on")
        XCTAssertTrue(W18.wait(5) { self.sent(server).count == 1 }, "no `feedback` reached the server")
        let message = try XCTUnwrap(sent(server).first)
        XCTAssertEqual(message["text"] as? String, "This card should say which harbour.")
        XCTAssertEqual(message["about"] as? [String: String],
                       ["id": "c1", "kind": "fact", "text": "The tide tables were drawn by hand."])
        XCTAssertEqual(message["session_id"] as? String, "w22-feedback")
        XCTAssertTrue(server.messages(session).allSatisfy { $0["type"] as? String != "say" }, "it went to the agent too")
        W18.settle(0.5)
        XCTAssertEqual(find("chat.feedback", window)?.accessibilityValue, "off", "the key stayed on after SEND")
        XCTAssertEqual(find("chat.to", window)?.accessibilityLabel, "Saved · sending")

        let ref = try XCTUnwrap(message["ref"] as? String)
        let buzzes = m.cardBuzzes
        // (The fake server files a link under its first message's `session_id`.)
        server.send(Self.confirmation(ref, "This card should say which harbour."), to: "w22-feedback")
        XCTAssertTrue(W18.wait(5) { m.cards.contains { $0.id == "fb-\(ref)" } }, "no confirmation card in the feed")
        let card = try XCTUnwrap(m.cards.first { $0.id == "fb-\(ref)" })
        XCTAssertEqual(card.kind, "feedback")
        XCTAssertEqual(card.text, "Noted for the Captain: This card should say which harbour.")
        XCTAssertEqual(m.cardBuzzes, buzzes, "his own confirmation buzzed")
        W18.settle(0.3)
        XCTAssertEqual(find("chat.to", window)?.accessibilityLabel, "Noted")
        m.toggleRecord()
        m.openPage("fb-\(ref)")
        W18.settle(0.5)
        XCTAssertTrue(server.messages(session).allSatisfy {
            $0["type"] as? String != "rendered" || $0["id"] as? String != "fb-\(ref)"
        }, "the confirmation was reported rendered")
    }

    /// CHAT's page (no card): the switch sends the line with no card, and makes no card of his own.
    func testCHATsSwitchSendsWithNoCard() throws {
        try W18.enableAccessibility()
        FeedbackStore.sending = true
        let server = try FakeServer()
        defer { server.close() }
        let m = AppModel(config: W18.config(room, server: server.url))
        m.startSession()
        XCTAssertTrue(W18.wait(5) { !server.hellos.isEmpty })
        m.drafts[AppModel.newChat] = "The countdown is wrong for tomorrow."
        let window = W18.host(CardPage(key: nil, model: m, close: {}))
        defer { window.isHidden = true }
        W18.settle(0.6)
        XCTAssertTrue(try XCTUnwrap(find("chat.feedback", window), "no switch on CHAT").accessibilityActivate())
        W18.settle(0.5)
        try Self.render(window, "w22-feedback-chat")
        XCTAssertTrue(try XCTUnwrap(find("chat.send", window)).accessibilityActivate())
        XCTAssertTrue(W18.wait(5) { self.sent(server).count == 1 }, "no `feedback` reached the server")
        let message = try XCTUnwrap(sent(server).first)
        XCTAssertNil(message["about"], "CHAT's line carried a card")
        XCTAssertTrue(m.cards.isEmpty, "CHAT made a card of his own for a line to the Captain")
        XCTAssertNil(m.drafts[AppModel.newChat])
    }

    // MARK: the keyboard

    /// The band's CHAT key opens a card's page to type, the keyboard up; a tap on the card opens it to be read, the
    /// keyboard down (checks/w13_feed.py step 7).
    func testTheCHATKeyOpensACardsPageToType() throws {
        let m = W18.started(room)
        receive(m, ["type": "card", "id": "c1", "kind": "fact", "text": "The tide tables were drawn by hand.",
                    "emitted_at": Clock.stamp()])
        m.openChat()
        XCTAssertEqual(m.page, "c1")
        let typed = W18.host(CardPage(key: "c1", model: m, close: {}))
        XCTAssertTrue(W18.wait(2) { Self.typing(typed) }, "CHAT opened the card's page with the keyboard down")
        typed.isHidden = true
        m.closePage()

        m.openPage("c1")
        let read = W18.host(CardPage(key: "c1", model: m, close: {}))
        defer { read.isHidden = true }
        W18.settle(0.8)
        XCTAssertFalse(Self.typing(read), "a card tapped open put the keyboard up by itself")
    }

    /// A draft keeps where it is going: FEEDBACK on, words written, the page closed and opened again, SEND still sends
    /// them to the Captain and not the agent. A key left on with nothing written is off at the next opening.
    func testAFeedbackDraftKeepsItsDestination() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        receive(m, ["type": "card", "id": "c1", "kind": "fact", "text": "The tide tables were drawn by hand.",
                    "emitted_at": Clock.stamp()])
        func page() -> UIWindow {
            let window = W18.host(CardPage(key: "c1", model: m, close: {}))
            W18.settle(0.5)
            return window
        }
        let empty = page()
        XCTAssertTrue(try XCTUnwrap(find("chat.feedback", empty)).accessibilityActivate())
        W18.settle(0.3)
        empty.isHidden = true
        let again = page()
        XCTAssertEqual(find("chat.feedback", again)?.accessibilityValue, "off", "a key with no words stayed on")
        again.isHidden = true

        m.drafts["c1"] = "This card should say which harbour."
        let written = page()
        XCTAssertTrue(try XCTUnwrap(find("chat.feedback", written)).accessibilityActivate())
        W18.settle(0.3)
        written.isHidden = true
        let reopened = page()
        defer { reopened.isHidden = true }
        XCTAssertEqual(find("chat.feedback", reopened)?.accessibilityValue, "on", "the draft lost where it was going")
        XCTAssertTrue(try XCTUnwrap(find("chat.send", reopened)).accessibilityActivate())
        W18.settle(0.3)
        XCTAssertEqual(m.captainBox.items.map(\.text), ["This card should say which harbour."])
        XCTAssertNil(m.threads["c1"], "the words went to the agent")
        XCTAssertNil(m.drafts["c1"])
        XCTAssertFalse(m.draftsForCaptain.contains("c1"))
    }

    /// The writer's card replaces the quick card while he writes feedback on its page (W13 Card Replace): the page, the
    /// draft and where it is going all become the new card's.
    func testAFeedbackDraftFollowsAReplacedCard() throws {
        let m = W18.started(room)
        receive(m, ["type": "card", "id": "q3", "kind": "fact", "text": "The tables are old, I think.",
                    "emitted_at": Clock.stamp()])
        m.feedMovedAt = nil
        m.openPage("q3")
        m.drafts["q3"] = "This one has the wrong harbour."
        m.draftsForCaptain.insert("q3")
        receive(m, ["type": "card", "id": "w3", "kind": "fact", "text": "The tables were printed from an old survey.",
                    "emitted_at": Clock.stamp(), "replaces": "q3"])
        XCTAssertEqual(m.page, "w3", "the page is not the new card's")
        XCTAssertEqual(m.drafts["w3"], "This one has the wrong harbour.")
        XCTAssertTrue(m.draftsForCaptain.contains("w3"), "FEEDBACK went off under his words")
        XCTAssertFalse(m.draftsForCaptain.contains("q3"))
    }

    /// SEND before the sheet's keyboard has come up (a draft held from before) leaves it down.
    func testSendBeforeTheKeyboardComesLeavesItDown() throws {
        try W18.enableAccessibility()
        let m = AppModel(config: W18.config(room))
        let untouched = W18.host(FeedbackSheet(model: m).environment(\.still, false))
        XCTAssertTrue(W18.wait(2) { Self.typing(untouched) }, "the control failed: no keyboard on the sheet")
        untouched.isHidden = true

        m.drafts[FeedbackSheet.draftKey] = "Say which harbour."
        let window = W18.host(FeedbackSheet(model: m).environment(\.still, false))
        defer { window.isHidden = true }
        W18.settle(0.05)
        XCTAssertTrue(try XCTUnwrap(find("feedback.send", window)).accessibilityActivate())
        W18.settle(0.8)
        XCTAssertEqual(m.captainBox.items.count, 1)
        XCTAssertFalse(Self.typing(window), "the keyboard came up after SEND")
    }

    // MARK: no link, an older server, a full disk

    /// Offline the item waits on disk; a server without the message leaves it there; a relaunch keeps it, and the next
    /// front sends it under the same ref until it is noted. An `error` with its ref refuses it for good.
    func testAnItemWaitsThroughARelaunchAndAnOlderServer() throws {
        FeedbackStore.sending = true
        let offline = AppModel(config: W18.config(room))           // nothing listens there
        let ref = try XCTUnwrap(offline.sendFeedback("Say which harbour."))
        XCTAssertTrue(W18.wait(5) { !offline.captainBox.linking && offline.captainBox.last.hasPrefix("failed") },
                      "the failed link was not noted: \(offline.captainBox.last)")
        XCTAssertEqual(offline.captainBox.item(ref)?.state, .waiting)
        XCTAssertEqual(FeedbackStore.read(file).map(\.ref), [ref])
        FeedbackStore.sending = false                              // its retries stop with the "relaunch"
        offline.captainBox.forget()
        try Self.keep(ref, "Say which harbour.", at: file)

        FeedbackStore.sending = true
        let server = try FakeServer()
        defer { server.close() }
        let m = AppModel(config: W18.config(room, server: server.url))
        XCTAssertEqual(m.captainBox.waiting.map(\.ref), [ref], "the relaunch lost the item")
        m.foregrounded()
        XCTAssertTrue(W18.wait(5) { self.sent(server).count == 1 }, "the front did not send it")
        server.send(["type": "error", "code": "bad_message", "message": "unknown message type 'feedback'"], to: "")
        XCTAssertTrue(W18.wait(5) { m.captainBox.item(ref)?.state == .oldServer })
        W18.settle(2.5)
        XCTAssertEqual(sent(server).count, 1, "it went again by itself to a server that takes none")
        m.foregrounded()
        XCTAssertTrue(W18.wait(5) { self.sent(server).count == 2 }, "the front did not send it again")
        XCTAssertEqual(sent(server).last?["ref"] as? String, ref)
        server.send(["type": "error", "code": "bad_message", "message": "text is missing", "ref": ref], to: "")
        XCTAssertTrue(W18.wait(5) { m.captainBox.item(ref)?.state == .refused })
        m.foregrounded()
        W18.settle(1)
        XCTAssertEqual(sent(server).count, 2, "a refused item went again")
    }

    /// A phone that cannot write keeps nothing and sends nothing; empty words likewise.
    func testAFullDiskKeepsNothing() {
        let m = AppModel(config: W18.config(room))
        FeedbackStore.failNextWrite = true
        XCTAssertNil(m.sendFeedback("Say which harbour."))
        XCTAssertTrue(m.captainBox.writeFailed)
        XCTAssertTrue(m.captainBox.items.isEmpty)
        XCTAssertNil(m.sendFeedback("   "))
        XCTAssertNotNil(m.sendFeedback("Say which harbour."))
        XCTAssertFalse(m.captainBox.writeFailed)
    }

    // MARK: helpers

    private static func confirmation(_ ref: String, _ words: String) -> [String: Any] {
        ["type": "card", "id": "fb-\(ref)", "kind": "feedback", "text": "Noted for the Captain: \(words)",
         "emitted_at": Clock.stamp(), "ref": ref]
    }

    /// The outbox as a phone that was closed with one item waiting would have it.
    private static func keep(_ ref: String, _ words: String, at path: URL) throws {
        let item: [String: Any] = ["ref": ref, "text": words, "at": Clock.stamp(), "state": "waiting", "why": ""]
        try JSONSerialization.data(withJSONObject: ["version": 1, "items": [item]]).write(to: path)
    }

    /// Every `feedback` the fake server heard (a link's first message is its hello), in order.
    private func sent(_ server: FakeServer) -> [[String: Any]] {
        (server.greetings + server.messages("")).filter { $0["type"] as? String == "feedback" }
    }

    private func receive(_ m: AppModel, _ msg: [String: Any]) {
        m.received(try! JSONSerialization.data(withJSONObject: msg))
        m.feedMovedAt = nil
    }

    private func find(_ id: String, _ root: NSObject) -> NSObject? {
        W21NotesProbes.find(id, in: root)
    }

    /// Something in the window holds the keyboard's focus.
    private static func typing(_ view: UIView) -> Bool {
        view.isFirstResponder || view.subviews.contains(where: typing)
    }

    private static func render(_ window: UIWindow, _ name: String) throws {
        window.rootViewController?.view.layoutIfNeeded()
        let format = UIGraphicsImageRendererFormat()
        format.scale = 3
        let image = UIGraphicsImageRenderer(bounds: window.bounds, format: format).image { context in
            UIColor(Theme.surface).setFill()
            context.fill(window.bounds)
            window.rootViewController?.view.layer.render(in: context.cgContext)
        }
        let out = URL(fileURLWithPath: "/tmp/familiar-shots")
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        try XCTUnwrap(image.pngData()).write(to: out.appendingPathComponent("\(name).png"))
    }
}
