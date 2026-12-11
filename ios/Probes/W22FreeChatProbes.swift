import SwiftUI
import UIKit
import XCTest

/// *(w22 CH)* The free chat (PROTOCOL.md, "Free chat"): CHAT shares the FEEDBACK row in the Menu (live, and on the start
/// screen's Menu), the Menu still fits a 402 x 874 phone, and CHAT opens the conversation in the Menu's place with the
/// box and SEND. A kept conversation draws after a relaunch, long answers whole; a turn that gets no answer says why and
/// offers TRY AGAIN. Every line here is made up. Pictures go to `/tmp/familiar-shots/w22-freechat-*.png`.
/// Run: `checks/on_atlas.sh ../ios/probe.py W22FreeChatProbes`.
@MainActor
final class W22FreeChatProbes: XCTestCase {
    nonisolated(unsafe) private var room: URL!
    nonisolated(unsafe) private var file: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        room = try W18.setUp("w22-freechat")
        file = FileManager.default.temporaryDirectory.appendingPathComponent("w22-freechat-\(UUID().uuidString).json")
        ChatStore.file = file
        FeedbackStore.sending = false
    }

    override func tearDown() {
        W18.tearDown(room)
        if let file { try? FileManager.default.removeItem(at: file) }
        ChatStore.file = nil
        super.tearDown()
    }

    func testChatSharesTheFeedbackRowAndOpensInTheMenusPlace() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        m.drawer = .menu
        let window = W18.host(LiveView(model: m, drawer: .menu))
        defer { window.isHidden = true }
        W18.settle(0.6)
        let feedback = try XCTUnwrap(W18.element("feedback.open", in: window), "no FEEDBACK").accessibilityFrame
        let door = try XCTUnwrap(W18.element("chat.free.open", in: window), "no CHAT in the Menu")
        XCTAssertEqual(door.accessibilityFrame.minY, feedback.minY, accuracy: 1, "CHAT is not on FEEDBACK's row")
        XCTAssertGreaterThan(door.accessibilityFrame.minX, feedback.maxX - 1, "CHAT is not right of FEEDBACK")
        XCTAssertEqual(door.accessibilityLabel, "Chat with GregorOvich")
        let version = try XCTUnwrap(W18.element("menu.version", in: window)).accessibilityFrame
        XCTAssertLessThanOrEqual(version.maxY, window.bounds.height, "the Menu's last line is off the screen")
        try W18.shoot("w22-freechat-menu", m)

        XCTAssertTrue(door.accessibilityActivate())
        XCTAssertEqual(m.drawer, .chat)
        W18.settle(0.6)
        XCTAssertNotNil(W18.element("chat.view", in: window), "CHAT did not open in the Menu's place")
        XCTAssertNotNil(W18.element("chat.free.send", in: window), "no SEND")
        try W18.shoot("w22-freechat-empty", m)

        let start = W18.host(MenuSheet(model: AppModel(config: W18.config(room)), open: .menu, start: true,
                                       close: {}, rest: .constant(true)))
        defer { start.isHidden = true }
        W18.settle(0.6)
        XCTAssertNotNil(W18.element("chat.free.open", in: start), "no CHAT on the start screen's Menu")
    }

    /// CHAT on the start screen's Menu opens the chat in the sheet, with no session.
    func testChatOpensFromTheStartScreen() throws {
        try W18.enableAccessibility()
        let m = AppModel(config: W18.config(room))
        let window = W18.host(StartView(model: m, menu: true))
        defer { window.isHidden = true }
        W18.settle(0.6)
        let door = try XCTUnwrap(W18.element("chat.free.open", in: window), "no CHAT on the start screen")
        XCTAssertTrue(door.accessibilityActivate())
        XCTAssertEqual(m.drawer, .chat)
        XCTAssertTrue(W18.wait(2) { W18.element("chat.view", in: window) != nil },
                      "CHAT did not open from the start screen")
        XCTAssertNotNil(W18.element("chat.free.send", in: window), "no SEND on the start screen's chat")
    }

    func testAKeptConversationDrawsAndAFailedTurnOffersTryAgain() throws {
        try W18.enableAccessibility()
        let long = (1...6).map { "Paragraph \($0): " + String(repeating: "a long considered thought, ", count: 12) }
            .joined(separator: "\n\n")
        let kept: [String: Any] = ["id": "c0123456789abcdef", "messages": [
            ["id": "1", "role": "user", "text": "What would you want to understand better about yourself?",
             "at": Date().timeIntervalSinceReferenceDate - 120],
            ["id": "2", "role": "assistant", "text": long, "at": Date().timeIntervalSinceReferenceDate - 100],
        ]]
        try JSONSerialization.data(withJSONObject: kept).write(to: file)
        let m = W18.started(room)
        XCTAssertEqual(m.chat.messages.count, 2, "the kept conversation was not read")
        XCTAssertEqual(m.chat.messages[1].text, long, "the long answer was not kept whole")
        m.drawer = .chat
        let window = W18.host(LiveView(model: m, drawer: .chat))
        defer { window.isHidden = true }
        W18.settle(0.8)
        XCTAssertNotNil(W18.element("chat.free.new", in: window), "no NEW CHAT in the bar")
        try W18.shoot("w22-freechat-conversation", m)

        // The probes' server is 127.0.0.1:9: nothing listens, so the turn fails at once and says so.
        XCTAssertTrue(m.sendChat("And the second paragraph?"))
        XCTAssertFalse(m.sendChat("not while waiting"), "a second turn went while one was awaited")
        XCTAssertTrue(W18.wait(10) { m.chat.failure != nil }, "a failed turn said nothing")
        XCTAssertEqual(m.chat.messages.last?.role, "user", "the unanswered turn was not kept")
        W18.settle(0.4)
        // TRY AGAIN is drawn under the failure (the picture below); a hostless bundle's walk does not reach into the
        // scroll view's content, so the probe checks what the key does instead.
        m.retryChat()
        XCTAssertTrue(m.chat.waiting || m.chat.failure != nil, "TRY AGAIN sent nothing")
        XCTAssertTrue(W18.wait(10) { m.chat.failure != nil }, "the retried turn said nothing")
        try W18.shoot("w22-freechat-failed", m)
        // Words typed after a failure join the unanswered turn, so turns still alternate.
        XCTAssertTrue(m.sendChat("Also this."))
        XCTAssertEqual(m.chat.messages.count, 3)
        XCTAssertEqual(m.chat.messages.last?.text, "And the second paragraph?\n\nAlso this.")
        XCTAssertTrue(W18.wait(10) { m.chat.failure != nil })

        m.chat.startOver()
        XCTAssertTrue(m.chat.messages.isEmpty)
        let reread = ChatStore(path: file)
        XCTAssertTrue(reread.messages.isEmpty, "NEW CHAT left the old conversation on disk")
    }

    /// Closed while an answer was awaited: after the relaunch the turn says so and TRY AGAIN is there.
    func testARelaunchMidAnswerOffersTryAgain() throws {
        let kept: [String: Any] = ["id": "c0123456789abcdef", "messages": [
            ["id": "1", "role": "user", "text": "A question left in flight.", "at": Date().timeIntervalSinceReferenceDate],
        ]]
        try JSONSerialization.data(withJSONObject: kept).write(to: file)
        let m = W18.started(room)
        XCTAssertEqual(m.chat.messages.count, 1)
        XCTAssertNotNil(m.chat.failure, "a turn left in flight offers no TRY AGAIN after a relaunch")
        XCTAssertFalse(m.chat.waiting)
    }
}
