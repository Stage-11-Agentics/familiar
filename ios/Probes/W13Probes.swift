import XCTest

/// (w13) The feed's rules and a card's conversation on the app's model alone: no server and no engine, so only the
/// messages a probe hands the model come in.
@MainActor
final class W13Probes: XCTestCase {
    private func model() -> AppModel {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let model = AppModel(config: config)
        model.link = .live
        return model
    }

    private func receive(_ model: AppModel, _ message: [String: Any]) throws {
        model.received(try JSONSerialization.data(withJSONObject: message))
    }

    private func card(_ model: AppModel, _ id: String, kind: String = "fact", ref: String? = nil) throws {
        var message: [String: Any] = ["type": "card", "id": id, "kind": kind, "text": "The first cut is at noon.",
                                      "emitted_at": Clock.stamp()]
        if let ref { message["ref"] = ref }
        try receive(model, message)
    }

    /// Rules 6 and 7: at the newest end a card comes into view; moved back, nothing moves and LATEST counts it.
    func testACardComesIntoViewAtTheNewestEndAndIsCountedWhenHeHasMovedBack() throws {
        let m = model()
        XCTAssertNil(m.surfaced, "the listening page")
        try card(m, "c1")
        XCTAssertEqual(m.surfaced, "c1")
        XCTAssertTrue(m.feedGuarded, "the feed moved a card into view by itself")
        try card(m, "c2")
        XCTAssertEqual(m.surfaced, "c2")
        XCTAssertTrue(m.cards[0].read, "the card he left is read")
        m.feedRested("c1")
        try card(m, "c3")
        XCTAssertEqual(m.surfaced, "c1")
        XCTAssertEqual(m.missed, 1)
        XCTAssertEqual(m.feed.map(\.key), ["c3", "c2", "c1"], "the newest first")
        m.jumpToLatest()
        XCTAssertEqual(m.surfaced, "c3")
        XCTAssertEqual(m.missed, 0)
    }

    /// Rule 11: ✕ takes the card out, the next earlier one takes its place, UNDO puts it back in view; nothing is sent.
    func testCloseAndUndo() throws {
        let m = model()
        for id in ["c1", "c2", "c3"] { try card(m, id) }
        m.feedMovedAt = nil
        m.close("c3")
        XCTAssertEqual(m.surfaced, "c2")
        XCTAssertEqual(m.undo, "c3")
        XCTAssertEqual(m.feed.map(\.key), ["c2", "c1"])
        XCTAssertNil(m.feedMovedAt, "no guard after his own close")
        m.close("c1")
        XCTAssertEqual(m.surfaced, "c2", "closing another card leaves the card in view")
        m.close("c2")
        XCTAssertNil(m.surfaced, "the listening page")
        m.undoClose()
        XCTAssertEqual(m.surfaced, "c2")
        XCTAssertEqual(m.feed.map(\.key), ["c2"])
        XCTAssertFalse(m.hasReported("c1"), "a close sends nothing")
    }

    /// Rule 8: for 0.8 s after the feed moved a card into view, a tap on the stage's cards does nothing.
    func testTheGuardHoldsTapsAfterTheFeedMoves() throws {
        let m = model()
        try card(m, "c1")
        m.tapCard("c1")
        XCTAssertNil(m.page, "inside the guard")
        m.close("c1")
        XCTAssertEqual(m.feed.count, 1, "inside the guard")
        m.give(.excellent, on: "c1")
        XCTAssertNil(m.feedback["c1"], "no rating inside the guard")
        m.feedMovedAt = Date().addingTimeInterval(-1)
        m.tapCard("c1")
        XCTAssertEqual(m.page, "c1")
        m.give(.excellent, on: "c1")
        XCTAssertEqual(m.feedback["c1"], .excellent, "after it, the rating counts")
    }

    /// A question on a card's page is answered in its conversation, never in the feed; a notice settles it with why.
    func testAnAnswerWithTheQuestionsRefGoesInTheCardsConversation() throws {
        let m = model()
        try card(m, "c1")
        // No engine: `ask` refuses, as it does with no session. The thread is built as `ask` builds it.
        XCTAssertFalse(m.ask("Why noon?", on: "c1"))
        var thread = ChatThread()
        thread.messages = [ChatMessage(id: "q1", role: .you, text: "Why noon?", at: Date())]
        thread.waiting = "q1"
        thread.since = Date()
        m.threads["c1"] = thread
        m.asked["q1"] = "c1"
        try card(m, "c2", kind: "answer", ref: "q1")
        XCTAssertEqual(m.feed.map(\.key), ["c1"], "the answer is not a card in the feed")
        XCTAssertEqual(m.threads["c1"]?.messages.last?.text, "The first cut is at noon.")
        XCTAssertNil(m.threads["c1"]?.waiting)
        XCTAssertEqual(m.threads["c1"]?.fresh, true, "its page is closed: the card's line is in the accent")
        XCTAssertEqual(FeedCard.threadWords(m.threads["c1"]!, agent: .gregorovich).lead, "GregorOvich · 1 reply")
    }

    /// MORE comes back by the card's id and is kept with it.
    func testMoreArrivesByCardID() throws {
        let m = model()
        try card(m, "c1")
        m.mores["c1"] = .coming(ref: "c1", since: Date())
        try receive(m, ["type": "more", "id": "c1", "text": "Two to four sentences.", "emitted_at": Clock.stamp()])
        XCTAssertEqual(m.mores["c1"], .here("Two to four sentences."))
        try receive(m, ["type": "more", "id": "c9", "error": "unknown_id"])
        XCTAssertNil(m.mores["c9"])
    }

    /// The line between two sessions.
    func testTheSessionLine() {
        let ended = Clock.parse("2026-12-04T14:31:00-08:00")
        let next = Clock.parse("2026-12-04T14:35:00-08:00")
        let line = AppModel.mark(ended: ended, next: next)
        XCTAssertTrue(line.hasPrefix("SESSION ENDED "), line)
        XCTAssertTrue(line.contains(" · NEW SESSION "), line)
        XCTAssertFalse(AppModel.mark(ended: nil, next: next).contains("ENDED"))
    }
}
