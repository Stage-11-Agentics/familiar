import Foundation
import XCTest

/// Wave 8 (seat W8 Answers): what the server now sends reaches the app as it is, with no app change. A typed line's
/// `answer` card and a `notice` card (no answer, and why) land like any card, named by their kind; a `listener` done
/// whose outcome is `dropped` shows that outcome and its `reason` in the technical view.
@MainActor
final class W8Probes: XCTestCase {
    private func send(_ model: AppModel, _ message: [String: Any]) throws {
        model.received(try JSONSerialization.data(withJSONObject: message))
    }

    func testAnswerAndNoticeCardsLandAsCards() throws {
        let model = AppModel(config: LaunchConfig())
        let notice = "No answer to \"Poem reactions?\": it took too long. Type it again to ask again."
        try send(model, ["type": "card", "id": "c1", "kind": "answer", "text": "It turns on us.",
                         "emitted_at": "2026-12-01T02:30:00.000-05:00"])
        try send(model, ["type": "card", "id": "c2", "kind": "notice", "text": notice,
                         "emitted_at": "2026-12-01T02:31:00.000-05:00"])
        XCTAssertEqual(model.cards.map(\.id), ["c1", "c2"])
        XCTAssertEqual(model.cards.map(\.kind), ["answer", "notice"])
        XCTAssertEqual(model.cards.map(\.text), ["It turns on us.", notice])
        // (w13) The card's head names the kind before its time, in its own words.
        XCTAssertEqual(model.cards.map(\.heading), ["Answer", "Notice"])
        XCTAssertTrue(model.cards.allSatisfy { $0.person == nil && $0.speech == nil })
    }

    func testDroppedOutcomeShowsItsReason() throws {
        let model = AppModel(config: LaunchConfig())
        try send(model, ["type": "listener", "id": "r1", "state": "thinking", "trigger": "pause",
                         "at": "2026-12-01T02:30:00.000-05:00"])
        try send(model, ["type": "listener", "id": "r1", "state": "done", "outcome": "dropped", "held": NSNull(),
                         "reason": "too_long", "card_id": NSNull(), "proposal_id": NSNull(),
                         "calls": [["model": "claude-haiku-5-5", "usd": 0.0001, "latency_s": 1.2, "tools": []]],
                         "spend_usd": 0.0001, "at": "2026-12-01T02:30:02.000-05:00"])
        try send(model, ["type": "listener", "id": "r2", "state": "thinking", "trigger": "say"])
        try send(model, ["type": "listener", "id": "r2", "state": "done", "outcome": "pass", "held": NSNull(),
                         "reason": "nothing", "card_id": "c3", "proposal_id": NSNull(), "calls": []])
        let r1 = try XCTUnwrap(model.requests.first { $0.id == "r1" })
        XCTAssertEqual(r1.outcome, "dropped")
        XCTAssertEqual(r1.reason, "too_long")
        XCTAssertTrue(r1.summary.contains("dropped too_long"), r1.summary)
        let r2 = try XCTUnwrap(model.requests.first { $0.id == "r2" })
        XCTAssertEqual(r2.outcome, "pass")
        XCTAssertEqual(r2.reason, "nothing")
        XCTAssertEqual(r2.made, "c3")
    }
}
