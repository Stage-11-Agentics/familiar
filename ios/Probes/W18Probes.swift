import AVFoundation
import SwiftUI
import UIKit
import XCTest

/// *(w18)* Atin's three phone changes of Dec 3, night (PROTOCOL.md, "The iPhone app", w18): the talk key in the hearing
/// band (`W18TalkKeyProbes`), a buzz for each new card (`W18BuzzProbes`), and NEW CARDS' How many sent as `prefs`
/// (`W18PrefsProbes`; *(w19)* with Deeper cards, `prefs` `deep`). Pictures go to `/tmp/familiar-shots/w18-*.png` (and
/// `w19-*.png`) on the machine running the simulator.
/// Run: `checks/on_atlas.sh ../ios/probe.py W18TalkKeyProbes W18BuzzProbes W18PrefsProbes`.

/// The talk key: START TALK sends `mode` `talk` with no `talk`, TALK MODE · END sends `casual`; each tap one time; its
/// guards; its place at the agent line's right end.
@MainActor
final class W18TalkKeyProbes: XCTestCase {
    nonisolated(unsafe) private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        room = try W18.setUp("w18-talk")
    }

    override func tearDown() {
        W18.tearDown(room)
        super.tearDown()
    }

    /// On the wire: START TALK is `mode` `talk` with no `talk` and its own `at`; a second tap inside a second does
    /// nothing; TALK MODE · END is `casual` with no `talk` and a later `at`. The key reads as the mode does.
    func testTheKeyStartsAndEndsATalkWithOneTimeEach() throws {
        try W18.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let m = AppModel(config: W18.config(room, server: server.url))
        m.startSession()
        XCTAssertTrue(W18.wait(10) { server.hellos.count == 1 && m.capturing }, "the session never started")
        let id = server.hellos[0]
        server.name(id, as: "w18-talk")
        server.status(id)
        XCTAssertEqual(m.mode, .casual, "the control failed: the session did not start in casual mode")
        XCTAssertTrue(m.talkKeyShown, "no talk key in a live session")

        let window = W18.host(LiveView(model: m))
        defer { window.isHidden = true }
        W18.settle(0.5)
        let key = try XCTUnwrap(W18.element("talk.toggle", in: window), "no talk key on the live screen")
        XCTAssertEqual(key.accessibilityValue, "casual")
        XCTAssertEqual(key.accessibilityLabel, "Start a talk")
        XCTAssertTrue(key.accessibilityActivate(), "START TALK did not activate")
        XCTAssertEqual(m.mode, .talk, "START TALK did not put the session in talk mode")
        XCTAssertNil(m.startedTalk, "START TALK named a talk")
        XCTAssertTrue(W18.wait(1) { W18.element("talk.toggle", in: window)?.accessibilityValue == "talk" },
                      "the key does not read TALK MODE in talk mode")
        XCTAssertEqual(W18.element("talk.toggle", in: window)?.accessibilityLabel, "Talk mode. End the talk")

        // The second tap of a double tap: nothing.
        XCTAssertTrue(W18.element("talk.toggle", in: window)?.accessibilityActivate() ?? false)
        XCTAssertEqual(m.mode, .talk, "a second tap inside a second ended the talk")

        XCTAssertTrue(W18.wait(5) { W18.modes(server, id).count == 1 }, "START TALK never reached the server")
        let start = try XCTUnwrap(W18.modes(server, id).first)
        XCTAssertEqual(start["mode"] as? String, "talk")
        XCTAssertNil(start["talk"], "START TALK sent a schedule id: \(start)")
        let startAt = try XCTUnwrap((start["at"] as? String).flatMap(Clock.parse), "START TALK carried no time")

        W18.settle(AppModel.talkGuard + 0.1)
        XCTAssertTrue(W18.element("talk.toggle", in: window)?.accessibilityActivate() ?? false, "END did not activate")
        XCTAssertEqual(m.mode, .casual, "TALK MODE · END did not end talk mode")
        XCTAssertTrue(W18.wait(1) { W18.element("talk.toggle", in: window)?.accessibilityValue == "casual" })
        XCTAssertTrue(W18.wait(5) { W18.modes(server, id).count == 2 }, "END never reached the server")
        W18.settle(0.5)
        let modes = W18.modes(server, id)
        XCTAssertEqual(modes.count, 2, "a tap went twice, or the guarded tap went: \(modes)")
        let end = try XCTUnwrap(modes.last)
        XCTAssertEqual(end["mode"] as? String, "casual")
        XCTAssertNil(end["talk"])
        let endAt = try XCTUnwrap((end["at"] as? String).flatMap(Clock.parse), "END carried no time")
        XCTAssertGreaterThan(endAt, startAt, "END's time is not after START's")
        XCTAssertNotEqual(start["at"] as? String, end["at"] as? String)
    }

    /// After a card's START the key reads END, and its END names that talk, as the card's END does. A page or the
    /// Menu that just closed over it holds a tap for the sheet's guard. No key with no session.
    func testEndNamesTheTalkACardStartedAndTheGuardsHold() throws {
        XCTAssertFalse(AppModel(config: W18.config(room)).talkKeyShown, "a talk key with no session")
        let server = try FakeServer()
        defer { server.close() }
        let m = AppModel(config: W18.config(room, server: server.url))
        m.startSession()
        XCTAssertTrue(W18.wait(10) { server.hellos.count == 1 && m.capturing }, "the session never started")
        let id = server.hellos[0]
        server.name(id, as: "w18-card")
        server.status(id)
        let ends = Clock.stamp(Date().addingTimeInterval(3600))
        let msg: [String: Any] = ["type": "card", "id": "sig", "kind": "fact", "text": "The Commons opens.",
                                  "emitted_at": Clock.stamp(), "signal": ["talk": "t-9", "title": "The Commons",
                                                                          "ends_at": ends]]
        m.received(try JSONSerialization.data(withJSONObject: msg))
        m.feedMovedAt = nil
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "sig" })
        m.signalTalk(try XCTUnwrap(entry.card.signal), key: entry.key, onPage: false, drawn: .start)
        XCTAssertEqual(m.mode, .talk)
        XCTAssertEqual(m.startedTalk, "t-9")

        let now = Date().addingTimeInterval(5)
        m.pageClosedAt = now.addingTimeInterval(-0.1)
        m.tapTalk(now: now)
        XCTAssertEqual(m.mode, .talk, "a tap 0.1 s after a page closed over the key took effect")
        m.pageClosedAt = .distantPast
        m.menuClosedAt = now.addingTimeInterval(-0.1)
        m.tapTalk(now: now)
        XCTAssertEqual(m.mode, .talk, "a tap 0.1 s after the Menu closed over the key took effect")
        m.menuClosedAt = .distantPast
        m.tapTalk(now: now)
        XCTAssertEqual(m.mode, .casual, "END after a card's START did not end the talk")
        XCTAssertNil(m.startedTalk)
        XCTAssertTrue(W18.wait(5) { W18.modes(server, id).count == 2 }, "the taps never reached the server")
        let modes = W18.modes(server, id)
        XCTAssertEqual(modes.first?["talk"] as? String, "t-9", "the card's START: \(modes)")
        XCTAssertEqual(modes.last?["mode"] as? String, "casual")
        XCTAssertEqual(modes.last?["talk"] as? String, "t-9", "END did not name the talk the card started: \(modes)")
    }

    /// The key's place: at the right end of the hearing band, level with the agent line, 132 wide, 16 pt from the
    /// edge; the agent line ends 8 pt before it; the words' touch is still there under it.
    func testTheKeySitsAtTheAgentLinesRightEnd() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        let window = W18.host(LiveView(model: m))
        defer { window.isHidden = true }
        W18.settle(0.5)
        let key = try XCTUnwrap(W18.element("talk.toggle", in: window), "no talk key")
        let agent = try XCTUnwrap(W18.element("rules.agent", in: window), "no agent line")
        let words = try XCTUnwrap(W18.element("hearing.open", in: window), "no words' touch")
        let k = key.accessibilityFrame, a = agent.accessibilityFrame, w = words.accessibilityFrame
        XCTAssertEqual(k.maxX, 402 - 16, accuracy: 1, "the key is not 16 pt from the right edge: \(k)")
        XCTAssertEqual(k.width, TalkKey.width, accuracy: 1, "the key is not \(TalkKey.width) wide: \(k)")
        XCTAssertLessThanOrEqual(a.maxX, k.minX - 8 + 1, "the agent line runs under the key: \(a) \(k)")
        XCTAssertLessThan(k.minY, a.midY, "the key is not level with the agent line: \(k) \(a)")
        XCTAssertGreaterThan(k.maxY, a.midY, "the key is not level with the agent line: \(k) \(a)")
        XCTAssertLessThanOrEqual(k.maxY, a.maxY + 5, "the key's touch runs into the first line's slot: \(k) \(a)")
        XCTAssertGreaterThan(w.height, 90, "the words' touch shrank: \(w)")
    }

    /// Pictures: the key in casual and talk mode, and NEW CARDS.
    func testW18Shots() throws {
        let m = W18.started(room)
        m.link = .live
        try W18.shoot("w18-1-start-talk", m)
        m.setMode(.talk)
        try W18.shoot("w18-2-talk-mode", m)
        m.drawer = .menu
        try W18.shoot("w18-3-menu", m)
        m.drawer = .newCards
        try W18.shoot("w18-4-new-cards", m)
    }
}

/// A new card buzzes once; not again inside 10 s; never for a card sent again, a catch-up, off the record, with
/// Vibrate off, a spoken line, a replaced card; the card that takes a waiting card's place does. The input allows
/// haptics while it records.
@MainActor
final class W18BuzzProbes: XCTestCase {
    nonisolated(unsafe) private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        room = try W18.setUp("w18-buzz")
    }

    override func tearDown() {
        W18.tearDown(room)
        super.tearDown()
    }

    func testANewCardBuzzesAsTheRulesSay() throws {
        let m = W18.started(room)
        var calls = 0
        m.vibrate = { calls += 1 }
        m.setBuzz(.on)
        func card(_ id: String, _ extra: [String: Any] = [:]) {
            var msg: [String: Any] = ["type": "card", "id": id, "kind": "fact", "text": "Fact \(id).",
                                      "emitted_at": Clock.stamp()]
            msg.merge(extra) { $1 }
            m.received(try! JSONSerialization.data(withJSONObject: msg))
        }
        func send(_ msg: [String: Any]) { m.received(try! JSONSerialization.data(withJSONObject: msg)) }
        func spaced() {                                   // the last buzz 11 s ago on the uptime clock
            var buzz = CardBuzz()
            _ = buzz.take(at: ProcessInfo.processInfo.systemUptime - CardBuzz.every - 1)
            m.cardBuzz = buzz
        }

        card("c1")
        XCTAssertEqual(m.cardBuzzes, 1, "a new card did not buzz")
        XCTAssertEqual(calls, 1, "the vibrate was not called")
        card("c2")
        XCTAssertEqual(m.cardBuzzes, 1, "a second card inside 10 s buzzed")
        XCTAssertTrue(m.cards.contains { $0.id == "c2" }, "the card inside 10 s was not shown")
        spaced()
        card("c1")
        XCTAssertEqual(m.cardBuzzes, 1, "a card sent again buzzed")
        card("c3")
        XCTAssertEqual(m.cardBuzzes, 2, "a new card 11 s after the last buzz did not buzz")

        // Off the record: nothing.
        spaced()
        m.toggleRecord()
        XCTAssertFalse(m.onRecord, "the control failed: still on the record")
        card("c4")
        XCTAssertEqual(m.cardBuzzes, 2, "a card off the record buzzed")
        m.toggleRecord()
        XCTAssertTrue(m.onRecord)

        // Vibrate off: nothing; on again: a buzz.
        m.setBuzz(.off)
        card("c5")
        XCTAssertEqual(m.cardBuzzes, 2, "a card with Vibrate off buzzed")
        m.setBuzz(.on)

        // A reattach's catch-up: nothing until its status; then a new card buzzes.
        send(["type": "resumed", "session_id": "w18-buzz", "next_sample": 0, "paused_spans": []])
        card("c6")
        XCTAssertEqual(m.cardBuzzes, 2, "a card in a resume's catch-up buzzed")
        send(["type": "started", "session_id": "w18-buzz", "next_sample": 0])
        card("c6b")
        XCTAssertEqual(m.cardBuzzes, 2, "a card in a repeated start's catch-up buzzed")
        send(["type": "status", "ai_out": false, "mode": "casual"])
        card("c7")
        XCTAssertEqual(m.cardBuzzes, 3, "a card after the catch-up's status did not buzz")
        XCTAssertTrue(m.cards.contains { $0.id == "c6" }, "a card of the catch-up was not shown")

        // A card that takes a shown card's place: nothing. One that takes a waiting card's place: a buzz.
        spaced()
        card("c8", ["replaces": "c7"])
        XCTAssertEqual(m.cardBuzzes, 3, "a card that took a shown card's place buzzed")
        send(["type": "listener", "id": "r5", "state": "thinking", "trigger": "gate", "at": Clock.stamp(),
              "jev": ["moment": ["nothing": 0.1, "unsure_fact": 0.2, "open_question": 0.6, "invites_question": 0.04,
                                 "worth_keeping": 0.04, "asked_assistant": 0.02], "worth_a_glance": 0.8]])
        XCTAssertTrue(m.cards.contains { $0.id == "r5" && $0.isPending }, "the control failed: no waiting card")
        XCTAssertEqual(m.cardBuzzes, 3, "Jev's waiting card buzzed")
        card("c9", ["replaces": "r5"])
        XCTAssertEqual(m.cardBuzzes, 4, "the card that took the waiting card's place did not buzz")

        // A spoken line: nothing.
        spaced()
        send(["type": "speak", "id": "p1", "agent": "gregorovich", "text": "Ask about the bees.",
              "emitted_at": Clock.stamp()])
        XCTAssertTrue(W18.wait(1) { m.cards.contains { $0.id == "p1" } }, "the control failed: the line was not shown")
        XCTAssertEqual(m.cardBuzzes, 4, "a spoken line buzzed")
        card("c10")
        XCTAssertEqual(m.cardBuzzes, 5, "the control failed: the next card did not buzz")
        XCTAssertEqual(calls, 5)
    }

    /// The input asks its audio session for haptics while it records: false before (the control), true once it runs.
    func testTheInputAllowsHapticsWhileItRecords() throws {
        let session = AVAudioSession.sharedInstance()
        try? session.setAllowHapticsAndSystemSoundsDuringRecording(false)
        XCTAssertFalse(session.allowHapticsAndSystemSoundsDuringRecording, "the control failed: allowed already")
        let m = W18.started(room)
        XCTAssertTrue(W18.wait(10) { m.capturing }, "the input never ran")
        XCTAssertTrue(session.allowHapticsAndSystemSoundsDuringRecording,
                      "the input's audio session does not allow haptics while it records")
    }
}

/// NEW CARDS' How many and *(w19)* Deeper cards: `prefs` `{cards, deep}` first on each link once its status came, again
/// at once on a change of either, never twice for the same values; NEW CARDS in the Menu; Deeper cards' four cells fit
/// at 375 pt and a tap moves nothing; the settings kept and FAMILIAR_RESET clears them.
@MainActor
final class W18PrefsProbes: XCTestCase {
    nonisolated(unsafe) private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        room = try W18.setUp("w18-prefs")
    }

    override func tearDown() {
        W18.tearDown(room)
        super.tearDown()
    }

    func testPrefsGoOnEachLinkAndOnEachChange() throws {
        let server = try FakeServer()
        defer { server.close() }
        let m = AppModel(config: W18.config(room, server: server.url))
        m.setVolume(.normal)
        m.startSession()
        XCTAssertTrue(W18.wait(10) { server.hellos.count == 1 && m.capturing }, "the session never started")
        let first = server.hellos[0], named = "w18-prefs"
        XCTAssertNil(server.greetings.first?["cards"], "the hello carried the prefs")
        W18.settle(1.0)
        server.name(first, as: named)
        W18.settle(0.5)
        XCTAssertTrue(W18.prefs(server, first).isEmpty, "prefs went before the link's first status")
        server.status(first)
        XCTAssertTrue(W18.wait(5) { W18.prefs(server, first).count == 1 }, "no prefs once the link's status came")
        XCTAssertEqual(W18.prefs(server, first).first?["cards"] as? String, "normal")
        XCTAssertEqual(W18.prefs(server, first).first?["deep"] as? String, "normal", "(w19) no deep in the prefs")
        XCTAssertEqual(server.heard(first).first?.type, "prefs",
                       "prefs were not the first thing sent: \(server.heard(first).prefix(3).map(\.type))")

        m.setVolume(.more)
        XCTAssertTrue(W18.wait(5) { W18.prefs(server, first).count == 2 }, "a change did not go at once")
        XCTAssertEqual(W18.pairs(server, first).last, ["more", "normal"])
        m.setVolume(.more)
        W18.settle(1.0)
        XCTAssertEqual(W18.prefs(server, first).count, 2, "the same value went again")

        // (w19) Deeper cards: a change goes at once with `cards` as it stands; the same value again sends nothing.
        m.setDeep(.fewer)
        XCTAssertTrue(W18.wait(5) { W18.prefs(server, first).count == 3 }, "a change of Deeper cards did not go")
        XCTAssertEqual(W18.pairs(server, first).last, ["more", "fewer"])
        m.setDeep(.fewer)
        W18.settle(1.0)
        XCTAssertEqual(W18.prefs(server, first).count, 3, "the same Deeper cards went again")

        // A new link: the newest values once, after its status.
        server.drop(first)
        XCTAssertTrue(W18.wait(10) { server.hellos.count >= 2 }, "the app never came back")
        server.send(#"{"type":"resumed","session_id":"\#(named)","next_sample":0,"paused_spans":[]}"#, to: named)
        server.status(named)
        XCTAssertTrue(W18.wait(5) { W18.prefs(server, named).count == 1 }, "no prefs on the new link")
        W18.settle(1.0)
        XCTAssertEqual(W18.pairs(server, named), [["more", "fewer"]])

        // A server before w18 refuses it (no ref): the session goes on.
        server.send(#"{"type":"error","code":"bad_message","message":"unknown message type 'prefs'"}"#, to: named)
        m.setVolume(.fewer)
        XCTAssertTrue(W18.wait(5) { W18.prefs(server, named).count == 2 }, "after a refusal, a change did not go")
        XCTAssertEqual(W18.pairs(server, named).last, ["fewer", "fewer"])
        XCTAssertEqual(m.screen, .live, "a refused prefs ended the session")
        XCTAssertTrue(m.capturing, "a refused prefs stopped the input")
    }

    /// *(w19)* Deeper cards, tapped in NEW CARDS in a live session: the cell takes the value, `prefs` goes at once with
    /// the new `deep` and `cards` as it was, and the value is kept on the phone.
    func testATapOnDeeperCardsSendsPrefs() throws {
        try W18.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let m = AppModel(config: W18.config(room, server: server.url))
        m.startSession()
        XCTAssertTrue(W18.wait(10) { server.hellos.count == 1 && m.capturing }, "the session never started")
        let id = server.hellos[0]
        server.name(id, as: "w19-deep")
        server.status(id)
        XCTAssertTrue(W18.wait(5) { W18.prefs(server, id).count == 1 }, "no prefs once the link's status came")
        XCTAssertEqual(W18.pairs(server, id), [["normal", "normal"]], "the defaults did not go")

        m.drawer = .newCards
        let window = W18.host(LiveView(model: m, drawer: .newCards))
        defer { window.isHidden = true }
        W18.settle(0.6)
        let more = try XCTUnwrap(W18.element("setting.deep.more", in: window), "no MORE in Deeper cards")
        XCTAssertEqual(more.accessibilityValue, "off")
        XCTAssertTrue(more.accessibilityActivate())
        XCTAssertTrue(W18.wait(5) { W18.prefs(server, id).count == 2 }, "a tap on Deeper cards sent no prefs")
        XCTAssertEqual(W18.pairs(server, id).last, ["normal", "more"])
        XCTAssertEqual(m.liveLevers.deep, .more)
        XCTAssertEqual(m.liveLevers.cards, .normal, "a tap on Deeper cards changed How many")
        XCTAssertEqual(UserDefaults.standard.string(forKey: Settings.keys.deep), "more")
        W18.settle(0.3)
        XCTAssertEqual(W18.element("setting.deep.more", in: window)?.accessibilityValue, "on")
        XCTAssertEqual(W18.element("setting.deep.normal", in: window)?.accessibilityValue, "off")
    }

    /// *(w19)* Deeper cards at the narrowest phone iOS 26 runs on (375 pt, iPhone SE) and on Hoplite 17 (402 pt): its
    /// four cells sit under its name and line, in equal shares of the row, inside the screen, and How many keeps its
    /// cells of 72; a tap moves nothing. Pictures at
    /// 402 go to `/tmp/familiar-shots/w19-deep-dial-new-cards.png` and `w19-deep-dial-menu.png`.
    func testDeeperCardsFitsAndNothingMoves() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        m.setBuzz(.on)
        m.setVolume(.normal)
        m.drawer = .newCards
        for (width, height) in [(CGFloat(375), CGFloat(667)), (402, 874)] {
            m.setDeep(.normal)
            let window = W18.host(LiveView(model: m, drawer: .newCards), width: width, height: height)
            defer { window.isHidden = true }
            W18.settle(0.6)
            let ids = Settings.Deep.allCases.map { "setting.deep.\($0.rawValue)" }
            let frames = { ids.map { W18.element($0, in: window)?.accessibilityFrame ?? .null } }
            let cells = frames()
            XCTAssertFalse(cells.contains { $0.isNull }, "at \(width): Deeper cards lacks a cell: \(cells)")
            XCTAssertEqual(W18.element("setting.deep.normal", in: window)?.accessibilityValue, "on",
                           "at \(width): Deeper cards is not NORMAL by default")
            for cell in cells {
                XCTAssertGreaterThanOrEqual(cell.minX, 0, "at \(width): a cell starts off the screen: \(cells)")
                XCTAssertLessThanOrEqual(cell.maxX, width, "at \(width): a cell ends off the screen: \(cells)")
                XCTAssertEqual(cell.width, cells[0].width, accuracy: 1, "at \(width): the cells differ: \(cells)")
                XCTAssertEqual(cell.height, 44, accuracy: 1, "at \(width): a cell is not 44 high: \(cells)")
                XCTAssertEqual(cell.minY, cells[0].minY, accuracy: 0.5, "at \(width): the cells are not one row")
            }
            XCTAssertGreaterThanOrEqual(cells[0].width, 72, "at \(width): a cell is narrower than How many's")
            for (a, b) in zip(cells, cells.dropFirst()) {
                XCTAssertEqual(b.minX, a.maxX, accuracy: 1, "at \(width): the cells are not side by side: \(cells)")
            }
            let help = try XCTUnwrap(W18.element("setting.deep.help", in: window)).accessibilityFrame
            XCTAssertLessThanOrEqual(help.maxY, cells[0].minY, "at \(width): the cells are not under the line")
            for value in Settings.Volume.allCases {
                let cell = W18.element("setting.volume.\(value.rawValue)", in: window)?.accessibilityFrame ?? .null
                XCTAssertEqual(cell.width, 72, accuracy: 0.5, "at \(width): How many's cells changed")
            }
            let note = try XCTUnwrap(W18.element("newcards.note", in: window)).accessibilityFrame
            XCTAssertGreaterThan(note.minY, cells[0].maxY, "at \(width): the note is not under Deeper cards")
            XCTAssertLessThanOrEqual(note.maxY, height, "at \(width): the note runs off the screen")

            // A tap on each cell in turn moves nothing on the screen (the line under the name keeps its place; its
            // width is its words').
            let before = frames() + [note]
            for id in ids {
                XCTAssertTrue(try XCTUnwrap(W18.element(id, in: window)).accessibilityActivate())
                W18.settle(0.2)
                XCTAssertEqual(W18.element(id, in: window)?.accessibilityValue, "on", "at \(width): \(id) did not take")
                let line = W18.element("setting.deep.help", in: window)?.accessibilityFrame ?? .null
                XCTAssertEqual(line.minY, help.minY, accuracy: 0.5, "at \(width): \(id) moved the line")
                XCTAssertEqual(line.height, help.height, accuracy: 0.5, "at \(width): \(id) moved the line")
                let note = W18.element("newcards.note", in: window)?.accessibilityFrame ?? .null
                XCTAssertEqual(frames() + [note], before, "at \(width): \(id) moved the screen")
            }
            if width == 402 {
                m.setDeep(.normal)
                try W18.shoot("w19-deep-dial-new-cards", m, width: width, height: height)
                m.drawer = .menu
                try W18.shoot("w19-deep-dial-menu", m, width: width, height: height)
                m.drawer = .newCards
            }
        }
        // (Dec 6) The Menu's layout on Hoplite 17's screen and at 375 x 812, for Atin's look.
        m.drawer = .menu
        try W18.shoot("menu-layout-402x874", m, width: 402, height: 874)
        try W18.shoot("menu-layout-375x812", m, width: 375, height: 812)
    }

    /// NEW CARDS in the Menu: its link row with the settings' summary, its sheet with both settings; a tap keeps the
    /// value and changes the row.
    func testNewCardsOpensFromTheMenu() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        m.setBuzz(.on)
        m.setVolume(.normal)
        m.drawer = .menu
        let window = W18.host(LiveView(model: m, drawer: .menu))
        defer { window.isHidden = true }
        W18.settle(0.6)
        let row = try XCTUnwrap(W18.element("newcards.open", in: window), "no NEW CARDS row in the Menu")
        // (Dec 6) The row reads `New card settings` and shows no value; the summary is its accessibility value still.
        XCTAssertEqual(row.accessibilityLabel, "New card settings")
        XCTAssertEqual(row.accessibilityValue, "Vibrate · normal · deep normal")
        // (Dec 6, Atin's second round) Schedule, People, Transcript and Tech are four square tiles in one row at the
        // top, left to right, as wide as each other; under the settings the link rows, one under the other.
        let tiles = ["schedule.open", "people.open", "transcript.open", "tech.open"].map {
            W18.element($0, in: window)?.accessibilityFrame ?? .null
        }
        XCTAssertFalse(tiles.contains { $0.isNull }, "the Menu lacks a tile: \(tiles)")
        for tile in tiles {
            XCTAssertEqual(tile.minY, tiles[0].minY, accuracy: 1, "the tiles are not one row: \(tiles)")
            XCTAssertEqual(tile.width, tiles[0].width, accuracy: 1, "the tiles differ: \(tiles)")
            XCTAssertEqual(tile.height, tile.width, accuracy: 1, "a tile is not square: \(tiles)")
        }
        for (a, b) in zip(tiles, tiles.dropFirst()) {
            XCTAssertEqual(b.minX, a.maxX + MenuView.tileGap, accuracy: 1, "the tiles are not side by side: \(tiles)")
        }
        XCTAssertGreaterThanOrEqual(tiles[0].width * 4 + MenuView.tileGap * 3, window.bounds.width - 26,
                                    "the tiles are not a quarter of the row each")
        let frames = ["feedback.open", "newcards.open", "mixer.open"].map {
            W18.element($0, in: window)?.accessibilityFrame ?? .null
        }
        XCTAssertGreaterThan(frames[0].minY, tiles[0].maxY, "the link rows are not under the tiles")
        for (a, b) in zip(frames, frames.dropFirst()) {
            XCTAssertEqual(b.minY, a.maxY, accuracy: 1.5, "the link rows are not one under the other: \(frames)")
        }
        // Cards and Words as you speak are not Menu settings any more; Cards is New card settings' first row.
        XCTAssertNil(W18.element("setting.cards.vertical", in: window), "Cards is still in the Menu")
        XCTAssertNil(W18.element("setting.words.on", in: window), "Words as you speak is still in the Menu")
        let end = try XCTUnwrap(W18.element("session.end", in: window)).accessibilityFrame
        // (Dec 6) END SESSION is low, in the right half, with room between it and the last row (the compact Tech row).
        XCTAssertGreaterThanOrEqual(end.minY, frames[frames.count - 1].maxY + 8, "END SESSION runs into the last row")
        XCTAssertGreaterThanOrEqual(end.minX, window.bounds.width / 2, "END SESSION is not in the right half")
        XCTAssertEqual(end.height, MenuView.keyHeight, accuracy: 1, "END SESSION is not 64 pt")

        XCTAssertTrue(row.accessibilityActivate())
        XCTAssertEqual(m.drawer, .newCards)
        W18.settle(0.5)
        XCTAssertNotNil(W18.element("newcards.view", in: window), "NEW CARDS did not open")
        XCTAssertEqual(W18.element("setting.cards.vertical", in: window)?.accessibilityValue, "on",
                       "Cards is not in New card settings")
        XCTAssertEqual(W18.element("setting.buzz.on", in: window)?.accessibilityValue, "on")
        XCTAssertEqual(W18.element("setting.volume.normal", in: window)?.accessibilityValue, "on")
        // (w19) Deeper cards' four cells, NORMAL chosen.
        XCTAssertEqual(Settings.Deep.allCases.map { W18.element("setting.deep.\($0.rawValue)", in: window)?
                                                        .accessibilityValue ?? "none" },
                       ["off", "off", "on", "off"], "Deeper cards is not four cells with NORMAL on")
        let more = try XCTUnwrap(W18.element("setting.volume.more", in: window))
        XCTAssertTrue(more.accessibilityActivate())
        let silent = try XCTUnwrap(W18.element("setting.buzz.off", in: window))
        XCTAssertTrue(silent.accessibilityActivate())
        XCTAssertEqual(m.liveLevers.cards, .more)
        XCTAssertEqual(m.settings.buzz, .off)
        XCTAssertEqual(UserDefaults.standard.string(forKey: Settings.keys.volume), "more")
        XCTAssertEqual(UserDefaults.standard.string(forKey: Settings.keys.buzz), "off")
        XCTAssertEqual(NewCardsView.summary(m), "Silent · more · deep normal")
        m.setDeep(.off)
        XCTAssertEqual(NewCardsView.summary(m), "Silent · more · deep off")
    }

    /// Kept across launches; an unknown value is the default; FAMILIAR_RESET clears them. *(w20)* How many and Deeper
    /// cards are the conversation set's (`Settings.levers(.casual)`), kept whole with the set, and the keys from
    /// before w20 still seed a phone that has no set kept.
    func testTheSettingsAreKeptAndResetClearsThem() throws {
        let suite = "w18-settings-\(UUID().uuidString)"
        let store = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { store.removePersistentDomain(forName: suite) }
        var config = LaunchConfig()
        var settings = Settings(config: config, store: store)
        XCTAssertEqual(settings.buzz, .on, "Vibrate is not on by default")
        XCTAssertEqual(settings.levers(.casual).cards, .normal, "How many is not normal by default")
        XCTAssertEqual(settings.levers(.casual).deep, .normal, "(w19) Deeper cards is not normal by default")
        settings.buzz = .off
        settings.edit(.casual) { $0.cards = .fewer; $0.deep = .off }
        settings = Settings(config: config, store: store)
        XCTAssertEqual(settings.buzz, .off, "Vibrate was not kept")
        XCTAssertEqual(settings.levers(.casual).cards, .fewer, "How many was not kept")
        XCTAssertEqual(settings.levers(.casual).deep, .off, "Deeper cards was not kept")
        // A phone from before w20: its keys seed both sets, which are kept at that launch; an unknown value is the
        // default.
        func before() -> Settings {
            store.removeObject(forKey: Settings.keys.conversation)
            store.removeObject(forKey: Settings.keys.talk)
            return Settings(config: config, store: store)
        }
        store.set("loud", forKey: Settings.keys.volume)
        XCTAssertEqual(before().levers(.casual).cards, .normal, "an unknown value is not the default")
        store.set("deepest", forKey: Settings.keys.deep)
        XCTAssertEqual(before().levers(.talk).deep, .normal, "an unknown Deeper cards is not normal")
        store.set("more", forKey: Settings.keys.deep)
        XCTAssertEqual(before().levers(.talk).deep, .more, "the old key did not seed talk")
        XCTAssertNotNil(store.string(forKey: Settings.keys.talk), "the seeded talk set was not kept at launch")
        store.set("off", forKey: Settings.keys.deep)
        XCTAssertEqual(Settings(config: config, store: store).levers(.talk).deep, .more,
                       "a kept talk set was seeded again from the old key")
        config.reset = true
        settings = Settings(config: config, store: store)
        XCTAssertEqual(settings.buzz, .on, "FAMILIAR_RESET did not clear Vibrate")
        XCTAssertEqual(settings.levers(.casual).cards, .normal, "FAMILIAR_RESET did not clear How many")
        XCTAssertEqual(settings.levers(.casual).deep, .normal, "FAMILIAR_RESET did not clear Deeper cards")
    }
}

/// The helpers the three share.
@MainActor
enum W18 {
    /// `Settings.keys.buzz`, `.volume` and *(w19)* `.deep`, which are main-actor; setUp and tearDown are not.
    /// *(w20)* And the two lever sets, which hold How many and Deeper cards now.
    nonisolated static let keys = ["familiar.buzz", "familiar.volume", "familiar.deep", "familiar.levers.conversation",
                                   "familiar.levers.talk", "familiar.spoken"]

    nonisolated static func setUp(_ name: String) throws -> URL {
        endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        for key in keys { UserDefaults.standard.removeObject(forKey: key) }
        let room = FileManager.default.temporaryDirectory.appendingPathComponent("\(name)-\(UUID().uuidString).wav")
        try writeTone(room, seconds: 30)
        return room
    }

    nonisolated static func tearDown(_ room: URL?) {
        endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        for key in keys { UserDefaults.standard.removeObject(forKey: key) }
        if let room { try? FileManager.default.removeItem(at: room) }
    }

    /// Never the live server: a port nothing listens on, unless a FakeServer is given. Casual mode at Start, whatever
    /// another probe left in Spoken lines.
    static func config(_ room: URL, server: URL = URL(string: "ws://127.0.0.1:9/ws")!) -> LaunchConfig {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
        config.server = server
        config.input = .file(room)
        config.mode = .casual
        config.badge = false
        config.notify = false
        return config
    }

    /// A live session against a server that never answers: the engine exists and the screen is live.
    static func started(_ room: URL) -> AppModel {
        let m = AppModel(config: config(room))
        m.startSession()
        XCTAssertEqual(m.screen, .live, "the session's screen is not live")
        XCTAssertEqual(m.mode, .casual)
        return m
    }

    /// The `mode` messages the session whose hello carried `id` sent, in order.
    static func modes(_ server: FakeServer, _ id: String) -> [[String: Any]] {
        server.messages(id).filter { $0["type"] as? String == "mode" }
    }

    static func prefs(_ server: FakeServer, _ id: String) -> [[String: Any]] {
        server.messages(id).filter { $0["type"] as? String == "prefs" }
    }

    /// *(w19)* Each `prefs` as `[cards, deep]`, `-` for one missing.
    static func pairs(_ server: FakeServer, _ id: String) -> [[String]] {
        prefs(server, id).map { [$0["cards"] as? String ?? "-", $0["deep"] as? String ?? "-"] }
    }

    /// *(w19)* A line's width in UIKit's measure of the same system font.
    static func width(_ text: String, _ font: UIFont, kern: CGFloat) -> CGFloat {
        ceil((text as NSString).size(withAttributes: [.font: font, .kern: kern]).width)
    }

    static func host(_ view: some View, width: CGFloat = 402, height: CGFloat = 874) -> UIWindow {
        let root = ZStack { Theme.surface.ignoresSafeArea(); view }
            .foregroundStyle(Theme.text)
            .monospacedDigit()
            .environment(\.still, true)
            .preferredColorScheme(.dark)
        let controller = UIHostingController(rootView: root)
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: width, height: height))
        window.overrideUserInterfaceStyle = .dark
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        controller.view.layoutIfNeeded()
        return window
    }

    static func shoot(_ name: String, _ model: AppModel, width: CGFloat = 402, height: CGFloat = 874) throws {
        let window = host(LiveView(model: model), width: width, height: height)
        RunLoop.current.run(until: Date().addingTimeInterval(0.6))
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
        window.isHidden = true
    }

    /// SwiftUI builds its accessibility tree in a hostless bundle only with automation accessibility on.
    static func enableAccessibility() throws {
        guard let lib = dlopen("/usr/lib/libAccessibility.dylib", RTLD_NOW),
              let set = dlsym(lib, "_AXSSetAutomationEnabled") else { throw XCTSkip("no libAccessibility") }
        typealias Setter = @convention(c) (Int32) -> Void
        unsafeBitCast(set, to: Setter.self)(1)
    }

    static func element(_ id: String, in root: NSObject) -> NSObject? {
        if root.responds(to: Selector(("accessibilityIdentifier"))),
           root.value(forKey: "accessibilityIdentifier") as? String == id { return root }
        var kids = (root.accessibilityElements as? [NSObject]) ?? []
        if let view = root as? UIView { kids += view.subviews }
        for kid in kids { if let found = element(id, in: kid) { return found } }
        return nil
    }

    static func wait(_ seconds: Double, _ condition: () -> Bool) -> Bool {
        let end = Date().addingTimeInterval(seconds)
        while Date() < end {
            if condition() { return true }
            RunLoop.current.run(until: Date().addingTimeInterval(0.05))
        }
        return condition()
    }

    static func settle(_ seconds: Double) {
        RunLoop.current.run(until: Date().addingTimeInterval(seconds))
    }

    nonisolated static func endEveryRecorder() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
    }

    nonisolated static func writeTone(_ url: URL, seconds: Double) throws {
        let format = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 16_000, channels: 1, interleaved: false)!
        let file = try AVAudioFile(forWriting: url, settings: [AVFormatIDKey: kAudioFormatLinearPCM,
                                                               AVSampleRateKey: 16_000, AVNumberOfChannelsKey: 1,
                                                               AVLinearPCMBitDepthKey: 16,
                                                               AVLinearPCMIsFloatKey: false],
                                   commonFormat: .pcmFormatFloat32, interleaved: false)
        let frames = AVAudioFrameCount(seconds * 16_000)
        let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: frames)!
        buffer.frameLength = frames
        let samples = buffer.floatChannelData![0]
        for i in 0..<Int(frames) { samples[i] = 0.3 * sinf(2 * .pi * 440 * Float(i) / 16_000) }
        try file.write(from: buffer)
    }
}
