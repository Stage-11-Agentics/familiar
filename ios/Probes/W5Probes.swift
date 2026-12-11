import Foundation
import XCTest

/// Wave 5 model seams that no UI check reaches: `heard_as` on a loosely matched person card, and a `listener` id
/// reused by a restarted server.
@MainActor
final class W5Probes: XCTestCase {
    private func send(_ model: AppModel, _ message: [String: Any]) throws {
        model.received(try JSONSerialization.data(withJSONObject: message))
    }

    func testLooseMatchKeepsWhatWasHeard() throws {
        let model = AppModel(config: LaunchConfig())
        let person: [String: Any] = ["slug": "marlow-prentice", "name": "Marlow Prentice", "one_line": "Ocean sensors."]
        try send(model, ["type": "card", "id": "c1", "kind": "person", "text": "", "person": person,
                         "heard": "mentioned", "heard_as": "Marlow Brentice"])
        try send(model, ["type": "card", "id": "c2", "kind": "person", "text": "", "person": person,
                         "heard": "introduced", "heard_as": NSNull()])
        XCTAssertEqual(model.cards.map(\.heardAs), ["Marlow Brentice", nil])
    }

    func testReusedListenerIdStartsItsRowAfreshOnTop() throws {
        let model = AppModel(config: LaunchConfig())
        try send(model, ["type": "listener", "id": "r1", "state": "thinking", "trigger": "pause"])
        try send(model, ["type": "listener", "id": "r1", "state": "done", "outcome": "pass", "calls": []])
        try send(model, ["type": "listener", "id": "r2", "state": "thinking", "trigger": "pause"])
        try send(model, ["type": "listener", "id": "r1", "state": "thinking", "trigger": "say"])
        XCTAssertEqual(model.requests.map(\.id), ["r1", "r2"])
        XCTAssertTrue(model.requests[0].thinking, "the reused r1 must read thinking, not its old outcome")
        XCTAssertEqual(model.requests[0].trigger, "say")
    }
}
