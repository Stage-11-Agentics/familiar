import UIKit
import XCTest

/// *(w22 T2)* A mode the room set (FAMILIAR_ROOM_TALK `on`; PROTOCOL.md, "The iPhone app", the talk key): the key
/// follows `status.mode` with no tap and no `mode` sent, its END undoes the switch, and a tap that lands as the room
/// changes the mode does nothing. Pictures go to `/tmp/familiar-shots/w22-room-*.png` on the machine running the
/// simulator.
/// Run: `checks/on_atlas.sh ../ios/probe.py W22RoomModeProbes`.
@MainActor
final class W22RoomModeProbes: XCTestCase {
    nonisolated(unsafe) private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        room = try W18.setUp("w22-room")
    }

    override func tearDown() {
        W18.tearDown(room)
        super.tearDown()
    }

    /// A `status` with `mode` `talk`, `mode_by` `room`: TALK MODE · END on the key and END on the room's card, with no
    /// tap and nothing sent; then END sends `casual` naming the room's talk, once.
    func testAModeTheRoomSetSetsTheKeyAndEndUndoesIt() throws {
        try W18.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let m = AppModel(config: W18.config(room, server: server.url))
        m.startSession()
        XCTAssertTrue(W18.wait(10) { server.hellos.count == 1 && m.capturing }, "the session never started")
        let id = server.hellos[0]
        server.name(id, as: "w22-room")
        server.status(id)

        let window = W18.host(LiveView(model: m))
        defer { window.isHidden = true }
        W18.settle(0.5)
        XCTAssertEqual(W18.element("talk.toggle", in: window)?.accessibilityValue, "casual",
                       "the control failed: the key does not read START TALK before the room speaks")

        server.send(["type": "card", "id": "c-room", "kind": "notice",
                     "text": "A talk has started: Soil and Signal. Talk mode is on; END undoes it.",
                     "emitted_at": Clock.stamp(),
                     "signal": ["talk": "room-1", "title": "Soil and Signal", "by": "room",
                                "ends_at": Clock.stamp(Date().addingTimeInterval(7200))]], to: id)
        server.send(Self.status("talk", talk: "room-1", by: "room"), to: id)
        XCTAssertTrue(W18.wait(5) { m.mode == .talk && m.startedTalk == "room-1" },
                      "the room's status did not put the screen in talk mode: \(m.mode), \(m.startedTalk ?? "-")")
        XCTAssertTrue(W18.wait(2) { W18.element("talk.toggle", in: window)?.accessibilityValue == "talk" },
                      "the key does not read TALK MODE · END")
        XCTAssertEqual(W18.element("talk.toggle", in: window)?.accessibilityLabel, "Talk mode. End the talk")
        // The room's card, hosted by itself (as `TalkSignalProbes` reads a card's row).
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "c-room" }, "the room's card is not in the feed")
        let card = W18.host(FeedCard(entry: entry, model: m))
        XCTAssertTrue(W18.wait(2) { W18.element("talk.signal", in: card)?.accessibilityValue == "end" },
                      "the room's card does not read END")
        card.isHidden = true
        W18.settle(1)
        XCTAssertEqual(W18.modes(server, id).count, 0, "a mode the room set was sent back: \(W18.modes(server, id))")
        try W18.shoot("w22-room-talk", m)

        window.makeKeyAndVisible()
        W18.settle(AppModel.feedGuard)
        XCTAssertTrue(W18.element("talk.toggle", in: window)?.accessibilityActivate() ?? false, "END did not activate")
        XCTAssertEqual(m.mode, .casual, "END did not undo the room's switch")
        XCTAssertNil(m.startedTalk)
        XCTAssertTrue(W18.wait(5) { W18.modes(server, id).count == 1 }, "END never reached the server")
        W18.settle(0.5)
        let modes = W18.modes(server, id)
        XCTAssertEqual(modes.count, 1, "END went twice: \(modes)")
        XCTAssertEqual(modes.first?["mode"] as? String, "casual")
        XCTAssertEqual(modes.first?["talk"] as? String, "room-1", "END did not name the room's talk")
    }

    /// Rule 8: a tap as the room switches talk mode on, or off, does nothing, whether the `mode` event or the `status`
    /// brings the change; after `feedGuard` the key works. A report that changes nothing holds nothing, nor does a
    /// change that is not the room's.
    func testATapAsTheRoomChangesTheModeDoesNothing() throws {
        let m = W18.started(room)
        Self.deliver(m, ["type": "status", "mode": "casual"])

        // On, by the event that comes before its status.
        Self.deliver(m, ["type": "event", "kind": "mode", "mode": "talk", "talk": "room-1", "by": "room"])
        XCTAssertEqual(m.mode, .talk, "the room's `mode` event did not put the screen in talk mode")
        m.tapTalk()
        XCTAssertEqual(m.mode, .talk, "a tap aimed at START TALK ended the talk the room had just started")
        Self.deliver(m, Self.status("talk", talk: "room-1", by: "room"))
        XCTAssertEqual(m.startedTalk, "room-1")

        // A later status that changes nothing holds nothing.
        W18.settle(AppModel.feedGuard + 0.1)
        Self.deliver(m, Self.status("talk", talk: "room-1", by: "room"))

        // Off, by a status alone.
        Self.deliver(m, Self.status("casual", talk: nil, by: "room"))
        XCTAssertEqual(m.mode, .casual, "the room's status did not end talk mode")
        XCTAssertNil(m.startedTalk)
        m.tapTalk()
        XCTAssertEqual(m.mode, .casual, "a tap aimed at END started talk mode again")
        W18.settle(AppModel.feedGuard + 0.1)
        Self.deliver(m, Self.status("casual", talk: nil, by: "room"))
        m.tapTalk()
        XCTAssertEqual(m.mode, .talk, "the key stayed held after the guard")

        // His START is confirmed (by its mode: no `mode_at`); a change that is not the room's holds nothing.
        Self.deliver(m, ["type": "status", "mode": "talk", "mode_by": "tap"])
        W18.settle(AppModel.talkGuard + 0.1)
        Self.deliver(m, ["type": "status", "mode": "casual", "mode_by": "tap"])
        XCTAssertEqual(m.mode, .casual, "the control failed: another's change was not followed")
        m.tapTalk()
        XCTAssertEqual(m.mode, .talk, "a change that was not the room's held the key")
    }

    /// One END (T1): with `mode_by` in the status, END after START TALK and then a card's START shows casual at once,
    /// before any answer, and is kept so for a relaunch; never back to the unnamed talk mode.
    func testOneEndShowsCasualBeforeAnyAnswer() throws {
        let server = try FakeServer()
        defer { server.close() }
        let m = AppModel(config: W18.config(room, server: server.url))
        m.startSession()
        XCTAssertTrue(W18.wait(10) { server.hellos.count == 1 && m.capturing }, "the session never started")
        let id = server.hellos[0]
        server.name(id, as: "w22-one-end")
        server.send(Self.status("casual", talk: nil, by: "tap"), to: id)
        W18.settle(0.5)

        m.tapTalk()
        XCTAssertTrue(W18.wait(5) { W18.modes(server, id).count == 1 }, "START TALK never reached the server")
        server.send(Self.status("talk", talk: nil, by: "tap", at: W18.modes(server, id).last?["at"]), to: id)
        server.send(["type": "card", "id": "c-offer", "kind": "notice", "text": "Now in Soil and Signal?",
                     "emitted_at": Clock.stamp(),
                     "signal": ["talk": "room-2", "title": "Soil and Signal", "by": "room",
                                "ends_at": Clock.stamp(Date().addingTimeInterval(7200))]], to: id)
        XCTAssertTrue(W18.wait(5) { m.feed.contains { $0.card.id == "c-offer" } }, "the offer's card never came")
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "c-offer" })
        let signal = try XCTUnwrap(entry.card.signal)
        m.feedMovedAt = nil
        m.signalTalk(signal, key: entry.key, onPage: false, drawn: .start)
        XCTAssertEqual(m.startedTalk, "room-2", "the control failed: START on the offer")
        XCTAssertTrue(W18.wait(5) { W18.modes(server, id).count == 2 }, "the card's START never reached the server")
        server.send(Self.status("talk", talk: "room-2", by: "tap", at: W18.modes(server, id).last?["at"]), to: id)
        W18.settle(AppModel.talkGuard + 0.1)

        m.tapTalk()
        XCTAssertEqual(m.mode, .casual, "END went back to the unnamed talk mode")
        XCTAssertTrue(W18.wait(5) { Self.keptModeNow() == "casual" }, "kept for a relaunch: \(Self.keptModeNow() ?? "-")")
    }

    /// `mode_now` as the one session on the phone keeps it.
    private static func keptModeNow() -> String? {
        let dirs = (try? FileManager.default.contentsOfDirectory(at: LocalSession.sessionsRoot,
                                                                 includingPropertiesForKeys: nil)) ?? []
        return dirs.compactMap { dir -> String? in
            guard let data = try? Data(contentsOf: dir.appendingPathComponent("session.json")),
                  let meta = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return nil }
            return meta["mode_now"] as? String
        }.first
    }

    /// A `status` as the server with FAMILIAR_ROOM_TALK sends it; `at`: the newest tap of his it took (nil: none).
    private static func status(_ mode: String, talk: String?, by: String, at: Any? = nil) -> [String: Any] {
        ["type": "status", "ai_out": false, "mode": mode, "talk": talk.map { $0 as Any } ?? NSNull(),
         "mode_at": at ?? NSNull(), "mode_by": by]
    }

    private static func deliver(_ model: AppModel, _ message: [String: Any]) {
        model.received(try! JSONSerialization.data(withJSONObject: message))
    }
}
