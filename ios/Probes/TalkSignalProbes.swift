import AVFoundation
import SwiftUI
import UIKit
import XCTest

/// (w16, talk signal) A card of this session that carries a talk's `signal` always draws one row under its text
/// (`talk.signal`), in the feed's card and on the card's page, in the same frame whatever it reads: END in talk mode on
/// the talk started (`startedTalk`, however late), else START until 5 minutes past the talk's end on the talk clock,
/// else TALK OVER (no tap). No row on a card without one, with no live session, or on an earlier session's card. Its
/// tap names the card's talk in the `mode` message (kept with the tap on disk, sent again on the next link) and keeps
/// Rule 8's guards; START in talk mode moves the talk started and keeps the mode; a change from the Menu names none, and
/// NEVER leaves no talk started. `startedTalk` follows `status.talk` while no tap of his waits, and is kept with the
/// session for a relaunch.
///
/// The live session is a real Start against a server that never answers (`ws://127.0.0.1:9/ws`): the engine exists
/// and the screen is live, as on the phone before the link comes up; the wire is a `FakeServer`.
final class TalkSignalProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("talk-signal-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 10)
        TalkClock.set(nil)
    }

    override func tearDown() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        TalkClock.set(nil)
        super.tearDown()
    }

    /// START on a signal card, in the feed and on the page; it puts the session in talk mode with that talk started and
    /// reads END; END puts it back in casual and reads START.
    @MainActor func testASignalCardStartsAndEndsTheTalk() throws {
        try Self.enableAccessibility()
        let m = started()
        card(m, "sig", signal: ["talk": "t-42", "title": "The Commons", "ends_at": Clock.stamp(Date().addingTimeInterval(3600))])
        m.feedMovedAt = nil   // its arrival moved the feed: Rule 8's guard is `testTheKeyKeepsRuleEight`'s
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "sig" }, "the signal card is not in the feed")
        XCTAssertEqual(entry.card.signal?.talk, "t-42")
        XCTAssertNotNil(entry.card.signal?.endsAt, "ends_at did not parse")

        let feed = Self.host(FeedCard(entry: entry, model: m))
        settle(0.3)
        let start = try XCTUnwrap(Self.element("talk.signal", in: feed), "no talk.signal on the feed's card")
        XCTAssertEqual(start.accessibilityValue, "start")
        XCTAssertEqual(start.accessibilityLabel, "Start the talk")
        XCTAssertTrue(start.accessibilityActivate(), "START did not activate")
        XCTAssertTrue(wait(1) { m.mode == .talk }, "START did not put the session in talk mode")
        XCTAssertEqual(m.startedTalk, "t-42", "START did not start its talk")
        XCTAssertTrue(wait(1) { Self.element("talk.signal", in: feed)?.accessibilityValue == "end" },
                      "the feed's row does not read END on the talk started")
        XCTAssertEqual(Self.element("talk.signal", in: feed)?.accessibilityLabel, "End the talk")
        feed.isHidden = true

        let page = Self.host(CardBody(card: entry.card, model: m, key: entry.key))
        settle(0.3)
        let end = try XCTUnwrap(Self.element("talk.signal", in: page), "no talk.signal on the card's page")
        XCTAssertEqual(end.accessibilityValue, "end")
        XCTAssertTrue(end.accessibilityActivate(), "END did not activate")
        XCTAssertTrue(wait(1) { m.mode == .casual }, "END did not put the session back in casual mode")
        XCTAssertNil(m.startedTalk, "END left a talk started")
        XCTAssertTrue(wait(1) { Self.element("talk.signal", in: page)?.accessibilityValue == "start" },
                      "the page's row does not read START again in casual mode")
        page.isHidden = true
    }

    /// No row on a card without `signal`; TALK OVER (no tap) on one whose talk ended more than 5 minutes ago on the talk
    /// clock, START 4 minutes after, START when the end does not parse. In talk mode END only on the talk started, however
    /// late; another signal card reads START, and its START keeps talk mode and moves the talk started (its kept intent:
    /// `mode` `talk` with that id). No row with no live session.
    @MainActor func testTheRowReadsStartEndOrOver() throws {
        try Self.enableAccessibility()
        let now = Date(timeIntervalSince1970: 1_796_400_000)
        let m = started()
        // After the model is made: its init sets the talk clock from the launch's (none here: the phone's own).
        TalkClock.set(now)
        defer { TalkClock.set(nil) }
        card(m, "plain", signal: nil, text: "The Commons opens with a reading from the field notes.")
        card(m, "past", signal: ["talk": "t-1", "title": "Earlier", "ends_at": Clock.stamp(now.addingTimeInterval(-301 - 60))])
        card(m, "recent", signal: ["talk": "t-2", "title": "Just Now", "ends_at": Clock.stamp(now.addingTimeInterval(-240))])
        card(m, "garbled", signal: ["talk": "t-3", "title": "Unknown End", "ends_at": "not a time"])
        m.feedMovedAt = nil
        let entries = Dictionary(m.feed.filter { $0.session == nil }.map { ($0.card.id, $0) }) { first, _ in first }

        // A card without signal: the card is drawn (the control) and has no row, in the feed and on its page.
        let plain = try XCTUnwrap(entries["plain"])
        XCTAssertNil(plain.card.signal)
        var window = Self.host(FeedCard(entry: plain, model: m))
        settle(0.3)
        XCTAssertNotNil(Self.element("card.plain.text", in: window), "the control failed: the plain card is not drawn")
        XCTAssertNil(Self.element("talk.signal", in: window), "a card without signal shows the row in the feed")
        window.isHidden = true
        window = Self.host(CardBody(card: plain.card, model: m, key: plain.key))
        settle(0.3)
        XCTAssertNotNil(Self.element("full.text", in: window), "the control failed: the plain page is not drawn")
        XCTAssertNil(Self.element("talk.signal", in: window), "a card without signal shows the row on its page")
        window.isHidden = true

        // Over more than 5 minutes ago: TALK OVER, in the feed and on the page, which takes no tap.
        let past = try XCTUnwrap(entries["past"])
        let pastSignal = try XCTUnwrap(past.card.signal)
        XCTAssertEqual(m.mode, .casual)
        for (name, view) in [("feed", AnyView(FeedCard(entry: past, model: m))),
                             ("page", AnyView(CardBody(card: past.card, model: m, key: past.key)))] {
            window = Self.host(view)
            settle(0.3)
            let over = try XCTUnwrap(Self.element("talk.signal", in: window), "a talk over 6 minutes ago shows no row (\(name))")
            XCTAssertEqual(over.accessibilityValue, "over", "a talk over 6 minutes ago does not read OVER (\(name))")
            XCTAssertEqual(over.accessibilityLabel, "Talk over")
            XCTAssertFalse(over.accessibilityTraits.contains(.button), "TALK OVER is a key (\(name))")
            window.isHidden = true
        }
        m.signalTalk(pastSignal, key: past.key, onPage: false, drawn: .over)
        m.signalTalk(pastSignal, key: past.key, onPage: false, drawn: .start)
        XCTAssertEqual(m.mode, .casual, "a tap on TALK OVER started the talk")

        // Over 4 minutes ago: START still shows (the grace); an end that does not parse reads START.
        let recent = try XCTUnwrap(entries["recent"])
        let recentSignal = try XCTUnwrap(recent.card.signal)
        window = Self.host(FeedCard(entry: recent, model: m))
        settle(0.3)
        XCTAssertEqual(Self.element("talk.signal", in: window)?.accessibilityValue, "start",
                       "a talk over 4 minutes ago shows no START")
        window.isHidden = true
        let garbled = try XCTUnwrap(entries["garbled"])
        let garbledSignal = try XCTUnwrap(garbled.card.signal)
        XCTAssertNil(garbledSignal.endsAt)
        XCTAssertEqual(m.signalState(garbledSignal, key: garbled.key), .start, "an unparsed ends_at does not read START")

        // START on the recent talk: END on it alone; the long-over talk reads OVER and the other START, in talk mode.
        m.signalTalk(recentSignal, key: recent.key, onPage: false, drawn: .start)
        XCTAssertEqual(m.mode, .talk)
        XCTAssertEqual(m.startedTalk, "t-2")
        XCTAssertEqual(m.signalState(recentSignal, key: recent.key), .end)
        XCTAssertEqual(m.signalState(pastSignal, key: past.key), .over, "END (or START) on a talk long over in talk mode")
        XCTAssertEqual(m.signalState(garbledSignal, key: garbled.key), .start, "another talk's card does not read START")

        // However late: ten minutes on, the talk started still reads END.
        TalkClock.set(now.addingTimeInterval(600))
        window = Self.host(FeedCard(entry: recent, model: m))
        settle(0.3)
        XCTAssertEqual(Self.element("talk.signal", in: window)?.accessibilityValue, "end",
                       "the talk started does not read END once it is long over")
        window.isHidden = true

        // START on another card in talk mode: the mode stays, the talk started moves, and the tap is kept as a mode tap.
        window = Self.host(FeedCard(entry: garbled, model: m))
        settle(0.3)
        let second = try XCTUnwrap(Self.element("talk.signal", in: window), "no row on the second signal card")
        XCTAssertEqual(second.accessibilityValue, "start")
        XCTAssertTrue(second.accessibilityActivate())
        XCTAssertTrue(wait(1) { m.startedTalk == "t-3" }, "START in talk mode did not move the talk started")
        XCTAssertEqual(m.mode, .talk, "START in talk mode left talk mode")
        XCTAssertTrue(wait(1) { Self.element("talk.signal", in: window)?.accessibilityValue == "end" })
        XCTAssertEqual(m.signalState(recentSignal, key: recent.key), .over, "the talk left still reads END")
        window.isHidden = true
        XCTAssertTrue(wait(3) { (try? Self.keptModes().last?.talk) == "t-3" }, "the second START was not kept")
        XCTAssertEqual(try Self.keptModes().last.map { Self.bare($0.message) }, ["type": "mode", "mode": "talk", "talk": "t-3"])

        // No live session: no row, whatever the card says.
        let idle = AppModel(config: config())
        XCTAssertNil(idle.signalState(recentSignal, key: recent.key), "the row shows with no live session")
    }

    /// `startedTalk` follows `status.talk` as the mode follows `status.mode`: a talk sets the END card, null clears it,
    /// a status without the key leaves it, casual clears it; none of it while a tap of his waits (the status that
    /// confirms it included). A row drawn START that a status has turned to END takes no tap.
    @MainActor func testTheRowFollowsTheStatusTalk() throws {
        let m = started()
        status(m, ["mode": "casual"])   // answers a tap `started` may have made
        card(m, "sig", signal: ["talk": "t-42", "title": "The Commons", "ends_at": Clock.stamp(Date().addingTimeInterval(3600))])
        m.feedMovedAt = nil
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "sig" })
        let signal = try XCTUnwrap(entry.card.signal)
        func reads() -> AppModel.SignalState? { m.signalState(signal, key: entry.key) }
        XCTAssertEqual(reads(), .start)

        status(m, ["mode": "talk", "talk": "t-42"])
        XCTAssertEqual(m.mode, .talk)
        XCTAssertEqual(m.startedTalk, "t-42")
        XCTAssertEqual(reads(), .end, "a status's talk did not set its card's END")
        status(m, ["mode": "talk"])
        XCTAssertEqual(m.startedTalk, "t-42", "a status without the key changed the talk started")
        status(m, ["mode": "talk", "talk": NSNull()])
        XCTAssertNil(m.startedTalk, "a status's null did not clear the talk started")
        XCTAssertEqual(reads(), .start)
        status(m, ["mode": "talk", "talk": "t-42"])
        XCTAssertEqual(reads(), .end)
        status(m, ["mode": "casual"])
        XCTAssertNil(m.startedTalk, "casual left a talk started")
        XCTAssertEqual(reads(), .start)

        // His START waits: a status from before it reached the server changes nothing, nor does the one that confirms it.
        m.signalTalk(signal, key: entry.key, onPage: false, drawn: .start)
        XCTAssertEqual(reads(), .end)
        status(m, ["mode": "casual", "talk": NSNull()])
        XCTAssertEqual(m.mode, .talk, "a status overrode his START that still waits")
        XCTAssertEqual(reads(), .end, "a status's talk overrode his START that still waits")
        status(m, ["mode": "talk", "talk": NSNull()])   // confirms the tap
        XCTAssertEqual(reads(), .end, "the status that confirmed his START cleared its talk")
        status(m, ["mode": "talk", "talk": NSNull()])   // nothing waits now
        XCTAssertEqual(reads(), .start)

        // Drawn START, turned END by a status before his tap lands: nothing.
        status(m, ["mode": "talk", "talk": "t-42"])
        m.signalTalk(signal, key: entry.key, onPage: false, drawn: .start)
        XCTAssertEqual(m.mode, .talk, "a tap on a row drawn START ended the talk")
        XCTAssertEqual(m.startedTalk, "t-42")
    }

    /// The row keeps one frame, and its card one height, whether it reads START, END or OVER.
    @MainActor func testTheRowKeepsItsFrame() throws {
        try Self.enableAccessibility()
        let m = started()
        let now = Date()
        card(m, "sig", signal: ["talk": "t-11", "title": "The Commons", "ends_at": Clock.stamp(now)])
        m.feedMovedAt = nil
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "sig" })
        let signal = try XCTUnwrap(entry.card.signal)
        defer { TalkClock.set(nil) }

        func measure(_ value: String) throws -> (CGRect, CGFloat) {
            let window = Self.host(FeedCard(entry: entry, model: m))
            settle(0.3)
            defer { window.isHidden = true }
            let row = try XCTUnwrap(Self.element("talk.signal", in: window), "no row reading \(value)")
            XCTAssertEqual(row.accessibilityValue, value)
            let fit = UIHostingController(rootView: FeedCard(entry: entry, model: m).foregroundStyle(Theme.text))
                .sizeThatFits(in: CGSize(width: 402, height: CGFloat.greatestFiniteMagnitude))
            return (row.accessibilityFrame, fit.height)
        }
        let start = try measure("start")
        m.signalTalk(signal, key: entry.key, onPage: false, drawn: .start)
        let end = try measure("end")
        m.signalTalk(signal, key: entry.key, onPage: false, drawn: .end)
        XCTAssertEqual(m.mode, .casual)
        TalkClock.set(now.addingTimeInterval(TalkSignal.grace + 60))
        let over = try measure("over")
        XCTAssertGreaterThan(start.0.height, 0, "the control failed: the row has no height")
        XCTAssertEqual(end.0, start.0, "the row moved or changed size from START to END")
        XCTAssertEqual(over.0, start.0, "the row moved or changed size from START to OVER")
        XCTAssertEqual(end.1, start.1, "the card changed height from START to END")
        XCTAssertEqual(over.1, start.1, "the card changed height from START to OVER")
    }

    /// NEVER from the Menu during a talk: talk mode with no talk started, so every card reads START or OVER and none
    /// END, and its mode tap names no talk. A START there keeps talk mode and starts that talk; ASK FIRST clears it.
    /// *(w20)* The Menu's Spoken lines no longer switches the mode; the same taps on the wire (`mode` `talk` with no
    /// talk, then `casual`) come from `setMode`, as the talk key sends them.
    @MainActor func testNeverFromTheMenuLeavesNoTalkStarted() throws {
        let m = started()
        let spoken = m.settings.spoken
        defer { m.settings.spoken = spoken }
        let hour = Clock.stamp(Date().addingTimeInterval(3600))
        card(m, "a", signal: ["talk": "t-21", "title": "The Commons", "ends_at": hour])
        card(m, "b", signal: ["talk": "t-22", "title": "Soil and Signal", "ends_at": hour])
        card(m, "c", signal: ["talk": "t-20", "title": "Morning Plenary",
                              "ends_at": Clock.stamp(Date().addingTimeInterval(-3600))])
        m.feedMovedAt = nil
        let rows = try ["a", "b", "c"].map { id -> (TalkSignal, String) in
            let entry = try XCTUnwrap(m.feed.first { $0.card.id == id })
            return (try XCTUnwrap(entry.card.signal), entry.key)
        }
        func reads() -> [AppModel.SignalState?] { rows.map { m.signalState($0.0, key: $0.1) } }

        m.signalTalk(rows[0].0, key: rows[0].1, onPage: false, drawn: .start)
        XCTAssertEqual(reads(), [.end, .start, .over], "the control failed: START on the first card")
        XCTAssertTrue(wait(3) { (try? Self.keptModes().last?.talk) == "t-21" }, "the control failed: START was not kept")
        let base = try Self.keptModes().count

        m.setMode(.talk)
        XCTAssertEqual(m.mode, .talk)
        XCTAssertNil(m.startedTalk, "NEVER left a talk started")
        XCTAssertEqual(reads(), [.start, .start, .over], "a card reads END under NEVER")
        XCTAssertTrue(wait(3) { (try? Self.keptModes().count) == base + 1 }, "NEVER during a talk sent no mode tap")
        XCTAssertEqual(try Self.keptModes().last.map { Self.bare($0.message) }, ["type": "mode", "mode": "talk"],
                       "NEVER named a talk")

        m.signalTalk(rows[1].0, key: rows[1].1, onPage: false, drawn: .start)
        XCTAssertEqual(m.mode, .talk, "START under NEVER left talk mode")
        XCTAssertEqual(m.startedTalk, "t-22")
        XCTAssertEqual(reads(), [.start, .end, .over])

        m.setMode(.casual)
        XCTAssertEqual(m.mode, .casual)
        XCTAssertNil(m.startedTalk, "ASK FIRST left a talk started")
        XCTAssertEqual(reads(), [.start, .start, .over])
    }

    /// The talk started is kept with the session beside its mode: his START names it, a report follows it while no tap
    /// waits (a talk, null, or no key), casual clears it. A relaunch offline shows END on it.
    @MainActor func testARelaunchOfflineKnowsTheTalkStarted() throws {
        let kept = try LocalSession.begin(startID: UUID().uuidString, server: URL(string: "ws://127.0.0.1:9/ws")!,
                                          realm: .personal, mode: .casual, agent: "gregorovich", consented: true,
                                          offRecord: false)
        let start = kept.addIntent(type: "mode", mode: .talk, talk: "t-5")
        XCTAssertEqual(kept.startedTalk, "t-5")
        kept.modeReported(.talk, talk: .some(nil))
        XCTAssertEqual(kept.startedTalk, "t-5", "a report changed the talk started while his tap waited")
        kept.confirm(start.seq)
        kept.modeReported(.talk)
        XCTAssertEqual(kept.startedTalk, "t-5", "a report without the key changed the talk started")
        kept.modeReported(.talk, talk: .some("t-6"))
        XCTAssertEqual(kept.startedTalk, "t-6")
        kept.modeReported(.talk, talk: .some(nil))
        XCTAssertNil(kept.startedTalk)
        kept.modeReported(.talk, talk: .some("t-6"))
        kept.modeReported(.casual)
        XCTAssertNil(kept.startedTalk, "casual left a talk started")
        _ = kept.addIntent(type: "mode", mode: .talk, talk: "t-7")
        XCTAssertEqual(try XCTUnwrap(LocalSession.unfinished()).startedTalk, "t-7", "the talk started was not kept on disk")

        let m = AppModel(config: config())
        m.launched()
        XCTAssertEqual(m.screen, .leftOpen, "the session was not left open")
        m.resumeLeftOpen()
        XCTAssertEqual(m.mode, .talk)
        XCTAssertEqual(m.startedTalk, "t-7", "the relaunch lost the talk started")
        let signal = try XCTUnwrap(TalkSignal(["talk": "t-7", "title": "The Commons",
                                               "ends_at": Clock.stamp(Date().addingTimeInterval(3600))]))
        XCTAssertEqual(m.signalState(signal, key: "sig"), .end, "after the relaunch the talk started does not read END")
    }

    /// The tap says which talk: START sends `{"type":"mode","mode":"talk","talk":<id>}`, END the same with `casual`, the
    /// id that of the card whose key he tapped; a change from the Menu (`setMode`) names none. Each is kept on disk with
    /// its `talk` (the session's `intents`, and the talk started beside `mode_now`) and goes again, `talk` and all, on
    /// the next link after a lost one. A tap kept by an older build (no `talk`) still reads.
    @MainActor func testTheKeySaysWhichTalk() throws {
        try Self.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        var launch = config()
        launch.server = server.url
        let m = AppModel(config: launch)
        m.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        let start = try XCTUnwrap(server.hellos.first)
        server.name(start, as: "w16-talk")
        server.status(start)
        XCTAssertTrue(wait(10) { m.sessionID == "w16-talk" && m.link == .live }, "the session was never named and live")
        if m.mode == .talk {
            m.setMode(.casual)
            XCTAssertTrue(wait(5) { !self.modes(server, start).isEmpty }, "the control failed: casual never went")
        }
        XCTAssertEqual(m.mode, .casual)
        let before = modes(server, start).count

        card(m, "sig", signal: ["talk": "t-42", "title": "The Commons", "ends_at": Clock.stamp(Date().addingTimeInterval(3600))])
        m.feedMovedAt = nil
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "sig" }, "the signal card is not in the feed")
        let feed = Self.host(FeedCard(entry: entry, model: m))
        settle(0.3)
        XCTAssertTrue(try XCTUnwrap(Self.element("talk.signal", in: feed), "no START in the feed").accessibilityActivate())
        XCTAssertTrue(wait(5) { self.modes(server, start).count == before + 1 }, "START sent no mode")
        XCTAssertEqual(modes(server, start).last, ["type": "mode", "mode": "talk", "talk": "t-42"])
        XCTAssertEqual(try Self.meta("w16-talk")["started_talk"] as? String, "t-42", "the talk started was not kept")
        feed.isHidden = true

        let page = Self.host(CardBody(card: entry.card, model: m, key: entry.key))
        settle(0.3)
        XCTAssertEqual(Self.element("talk.signal", in: page)?.accessibilityValue, "end")
        XCTAssertTrue(try XCTUnwrap(Self.element("talk.signal", in: page), "no END on the page").accessibilityActivate())
        XCTAssertTrue(wait(5) { self.modes(server, start).count == before + 2 }, "END sent no mode")
        XCTAssertEqual(modes(server, start).last, ["type": "mode", "mode": "casual", "talk": "t-42"])
        XCTAssertNil(try Self.meta("w16-talk")["started_talk"] as? String, "END left a talk started on disk")
        page.isHidden = true

        m.setMode(.talk)   // the Menu's Spoken lines NEVER
        XCTAssertTrue(wait(5) { self.modes(server, start).count == before + 3 }, "the Menu's change sent no mode")
        XCTAssertEqual(modes(server, start).last, ["type": "mode", "mode": "talk"], "the Menu's change named a talk")

        // Kept on disk with its talk, as a relaunch reads it (no answer came, so all three still wait).
        let kept = try Self.keptModes().suffix(3)
        XCTAssertEqual(kept.map(\.talk), ["t-42", "t-42", nil], "the kept mode taps lost their talk")
        XCTAssertEqual(kept.map { Self.bare($0.message) }, [["type": "mode", "mode": "talk", "talk": "t-42"],
                                                            ["type": "mode", "mode": "casual", "talk": "t-42"],
                                                            ["type": "mode", "mode": "talk"]])
        // (Astra 3) Each went with its own time, the tap's as kept (`at` == `tapped_at`).
        XCTAssertEqual(Array(modeTimes(server, start).suffix(3)), kept.map(\.tapped_at),
                       "a mode message's `at` is not its tap's time")

        // A lost link: the next one sends the three again, in order, each with its talk.
        server.drop(start)
        XCTAssertTrue(wait(10) { server.greetings.count == 2 }, "the app never said hello again after a lost link")
        let again = try XCTUnwrap(server.hellos.last)
        XCTAssertEqual(again, "w16-talk", "the next link's hello is not the session's resume")   // its own log
        server.send(#"{"type":"resumed","session_id":"w16-talk","next_sample":0}"#, to: again)
        server.status(again)
        XCTAssertTrue(wait(10) { self.modes(server, again).count >= 3 },
                      "the mode taps did not go again on the next link: \(modes(server, again))")
        XCTAssertEqual(Array(modes(server, again).suffix(3)), [["type": "mode", "mode": "talk", "talk": "t-42"],
                                                               ["type": "mode", "mode": "casual", "talk": "t-42"],
                                                               ["type": "mode", "mode": "talk"]])
        XCTAssertEqual(Array(modeTimes(server, again).suffix(3)), kept.map(\.tapped_at),
                       "a mode tap sent again lost its own time")

        // A tap an older build kept, with no `talk`, reads and sends as before, with its time.
        let tapped = Clock.stamp()
        let old = Data(#"{"seq":1,"type":"mode","mode":"casual","sample":0,"tapped_at":"\#(tapped)"}"#.utf8)
        let read = try JSONDecoder().decode(LocalSession.Intent.self, from: old)
        XCTAssertNil(read.talk)
        XCTAssertEqual(read.message, ["type": "mode", "mode": "casual", "at": tapped])

        m.endSession()
        server.stop(again)
        XCTAssertTrue(wait(10) { m.finishing.isEmpty }, "the session never finished")
    }

    /// Rule 8, as the rating keys keep it: right after the feed moved a card into view by itself, START in the feed does
    /// nothing; once the guard has run out it works. On a page, for the guard after a card took the page's place, END
    /// does nothing; then it works.
    @MainActor func testTheKeyKeepsRuleEight() throws {
        try Self.enableAccessibility()
        let m = started()
        card(m, "sig", signal: ["talk": "t-7", "title": "Soil and Signal", "ends_at": Clock.stamp(Date().addingTimeInterval(3600))])
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "sig" }, "the signal card is not in the feed")
        let feed = Self.host(FeedCard(entry: entry, model: m))
        settle(0.3)
        XCTAssertNotNil(Self.element("talk.signal", in: feed), "no START in the feed")

        // A card arrives and moves the feed (the real path), and his tap lands at once.
        card(m, "next", signal: nil, text: "The Commons opens with a reading from the field notes.")
        XCTAssertTrue(m.feedGuarded, "the control failed: the arrival did not move the feed")
        XCTAssertTrue(try XCTUnwrap(Self.element("talk.signal", in: feed)).accessibilityActivate())
        settle(0.3)
        XCTAssertEqual(m.mode, .casual, "START took a tap inside Rule 8's guard after the feed moved")
        XCTAssertEqual(Self.element("talk.signal", in: feed)?.accessibilityValue, "start")

        XCTAssertTrue(wait(AppModel.feedGuard + 1) { !m.feedGuarded }, "the feed's guard never ran out")
        XCTAssertTrue(try XCTUnwrap(Self.element("talk.signal", in: feed)).accessibilityActivate())
        XCTAssertTrue(wait(1) { m.mode == .talk }, "START did nothing once the guard had run out")
        feed.isHidden = true

        // On the page: a card has just taken the page's place (the time the replacement keeps).
        let page = Self.host(CardBody(card: entry.card, model: m, key: entry.key))
        settle(0.3)
        m.pageChangedAt = Date()
        XCTAssertTrue(m.pageGuarded)
        XCTAssertTrue(try XCTUnwrap(Self.element("talk.signal", in: page), "no END on the page").accessibilityActivate())
        settle(0.3)
        XCTAssertEqual(m.mode, .talk, "END took a tap inside the page's guard")
        XCTAssertTrue(wait(AppModel.feedGuard + 1) { !m.pageGuarded }, "the page's guard never ran out")
        XCTAssertTrue(try XCTUnwrap(Self.element("talk.signal", in: page)).accessibilityActivate())
        XCTAssertTrue(wait(1) { m.mode == .casual }, "END did nothing once the page's guard had run out")
        page.isHidden = true
    }

    /// A card of an earlier session of the day never draws the row, in the feed or on its page, in casual or talk mode,
    /// though it carries a signal (this session's card on the same talk, the control, shows it); a tap aimed at it
    /// changes nothing.
    @MainActor func testNoKeyOnAnEarlierSessionsCard() throws {
        try Self.enableAccessibility()
        let signal: [String: Any] = ["talk": "t-9", "title": "Morning Plenary",
                                     "ends_at": Clock.stamp(Date().addingTimeInterval(3600))]
        // An earlier session of the day, ended, its feed holding a signal card as the phone keeps it.
        let earlier = try LocalSession.begin(startID: UUID().uuidString, server: URL(string: "ws://127.0.0.1:9/ws")!,
                                             realm: .personal, mode: .casual, agent: "gregorovich", consented: true,
                                             offRecord: false)
        try earlier.adopt("s-earlier")
        let msg: [String: Any] = ["type": "card", "id": "old", "kind": "fact", "text": Self.talkText("Morning Plenary"),
                                  "emitted_at": Clock.stamp(), "signal": signal]
        let stored = String(decoding: try JSONSerialization.data(withJSONObject: msg), as: UTF8.self)
        LocalSession.keepFeed(LocalSession.FeedFile(cards: [LocalSession.StoredCard(msg: stored)]), in: "s-earlier")
        LocalSession.flushFeeds()
        earlier.markStopped()

        let m = started()
        card(m, "new", signal: signal)
        m.feedMovedAt = nil
        let old = try XCTUnwrap(m.feed.first { $0.session == "s-earlier" }, "the earlier session's card is not in the feed")
        XCTAssertEqual(old.key, AppModel.key("s-earlier", "old"))
        let oldSignal = try XCTUnwrap(old.card.signal, "the earlier card lost its signal")
        let new = try XCTUnwrap(m.feed.first { $0.session == nil && $0.card.id == "new" })

        var window = Self.host(FeedCard(entry: new, model: m))
        settle(0.3)
        XCTAssertNotNil(Self.element("talk.signal", in: window), "the control failed: this session's card shows no row")
        window.isHidden = true

        for mode in [Mode.casual, .talk] {
            if m.mode != mode { m.setMode(mode) }
            XCTAssertEqual(m.mode, mode)
            XCTAssertNil(m.signalState(oldSignal, key: old.key), "an earlier session's card has a row (\(mode))")
            window = Self.host(FeedCard(entry: old, model: m))
            settle(0.3)
            XCTAssertNotNil(Self.element("earlier.s-earlier.old.text", in: window),
                            "the control failed: the earlier card is not drawn")
            XCTAssertNil(Self.element("talk.signal", in: window), "an earlier session's card shows the row in the feed (\(mode))")
            window.isHidden = true
            window = Self.host(CardBody(card: old.card, model: m, key: old.key))
            settle(0.3)
            XCTAssertNotNil(Self.element("full.text", in: window), "the control failed: the earlier page is not drawn")
            XCTAssertNil(Self.element("talk.signal", in: window), "an earlier session's card shows the row on its page (\(mode))")
            window.isHidden = true
        }

        // A tap aimed at it (drawn a frame late) changes nothing, in the feed or on its page.
        let mode = m.mode
        for drawn in [AppModel.SignalState.start, .end] {
            m.signalTalk(oldSignal, key: old.key, onPage: false, drawn: drawn)
            m.signalTalk(oldSignal, key: old.key, onPage: true, drawn: drawn)
        }
        XCTAssertEqual(m.mode, mode, "a tap on an earlier session's card changed the mode")
    }

    /// (Astra 3) A `mode` message built from a kept tap carries the tap's own time (`at` == `tapped_at`), the time the
    /// screen took when it gives one; an `ai_out` for a speaker's request keeps its own `at` (the request's), and a
    /// plain one has none.
    func testTheModeMessageCarriesTheTapsTime() throws {
        let kept = try LocalSession.begin(startID: UUID().uuidString, server: URL(string: "ws://127.0.0.1:9/ws")!,
                                          realm: .personal, mode: .casual, agent: "gregorovich", consented: true,
                                          offRecord: false)
        let at = Clock.stamp(Date().addingTimeInterval(-90))
        let start = kept.addIntent(type: "mode", mode: .talk, talk: "t-1", tappedAt: at)
        XCTAssertEqual(start.tapped_at, at)
        XCTAssertEqual(start.message, ["type": "mode", "mode": "talk", "talk": "t-1", "at": at])
        let end = kept.addIntent(type: "mode", mode: .casual)
        XCTAssertEqual(end.message["at"], end.tapped_at, "a mode tap with no time given went without its own")
        let asked = Clock.stamp(Date().addingTimeInterval(-30))
        let leave = kept.addIntent(type: "ai_out", leave: NoAIsLeave(left_at: Clock.stamp(), heard: "no AIs here please",
                                                                     by: "phone", asked_at: asked))
        XCTAssertEqual(leave.message["at"], asked, "an ai_out's `at` is no longer its request's time")
        XCTAssertNil(kept.addIntent(type: "ai_out").message["at"], "a plain ai_out carries an `at`")
        XCTAssertEqual(try XCTUnwrap(LocalSession.unfinished()).intents.first?.message["at"], at,
                       "the tap's time was not kept on disk")
    }

    /// A mode tap's time is its name on the wire (`at`: the server answers with it as `mode_at` and takes no time
    /// twice; a report confirms the first waiting tap of that time), so no two of a session's mode taps carry the same
    /// one, however fast they come: two given the very same time, and forty made back to back, each get a time after
    /// the one before. A tap that is not a mode tap keeps the time it was given.
    func testNoTwoModeTapsShareATime() throws {
        let kept = try LocalSession.begin(startID: UUID().uuidString, server: URL(string: "ws://127.0.0.1:9/ws")!,
                                          realm: .personal, mode: .casual, agent: "gregorovich", consented: true,
                                          offRecord: false)
        let one = Clock.stamp(Date().addingTimeInterval(-90))
        var taps = [kept.addIntent(type: "mode", mode: .talk, talk: "t-1", tappedAt: one),
                    kept.addIntent(type: "mode", mode: .talk, tappedAt: one)]      // START, then NEVER, in one millisecond
        XCTAssertEqual(taps[0].tapped_at, one, "the first tap lost the time it was given")
        for k in 0..<40 {
            taps.append(kept.addIntent(type: "mode", mode: k % 2 == 0 ? .casual : .talk, talk: "t-1"))
        }
        let times = taps.map(\.tapped_at)
        XCTAssertEqual(Set(times).count, times.count, "two mode taps share a time: \(times)")
        let dates = times.compactMap(Clock.parse)
        XCTAssertEqual(dates.count, times.count, "a mode tap's time does not read as a time: \(times)")
        XCTAssertTrue(zip(dates, dates.dropFirst()).allSatisfy { $0 < $1 }, "a mode tap is not after the one before: \(times)")
        XCTAssertEqual(taps.compactMap { $0.message["at"] }, times, "a mode message does not carry its tap's time")
        // each is confirmed by its own time alone: the report that names the second confirms two, never one
        let waiting = taps.map { SessionEngine.ModeTap(mode: $0.mode ?? "", at: $0.tapped_at) }
        XCTAssertEqual(SessionEngine.confirmed(waiting, reported: "talk", modeAt: .some(times[1])), 2)
        XCTAssertEqual(kept.addIntent(type: "ai_out").tapped_at.isEmpty, false)
        XCTAssertEqual(try XCTUnwrap(LocalSession.unfinished()).intents.filter { $0.type == "mode" }.map(\.tapped_at), times,
                       "the taps' times were not kept on disk")
    }

    /// (the verifier of f2b92d12, item 25) A mode tap has one time, born on the screen (`AppModel.setMode`): the time
    /// the screen waits by is the time the tap is kept and sent with, however fast the taps come (thirty back to back,
    /// many to a millisecond). So the `status` naming the last tap's time as the server got it confirms them all, and
    /// a later report of another mode (the clock ending his START, a viewer) moves the screen.
    @MainActor func testTheScreenWaitsByTheTimeTheWireCarries() throws {
        let m = started()
        settle(0.3)   // a tap of `started` is kept by now
        let base = try Self.keptModes().count
        for k in 0..<30 { m.setMode(k % 2 == 0 ? .talk : .casual) }
        XCTAssertEqual(m.mode, .casual, "the control failed: the thirty taps end in casual")
        XCTAssertTrue(wait(5) { (try? Self.keptModes().count) == base + 30 }, "the thirty taps were not kept")
        let kept = try Self.keptModes().suffix(30).map(\.tapped_at)
        XCTAssertEqual(Set(kept).count, 30, "two of the taps share a time: \(kept)")
        let last = try XCTUnwrap(kept.last)
        // The server took them all: its status names the newest, and the mode of that tap.
        status(m, ["mode": "casual", "talk": NSNull(), "mode_at": last])
        XCTAssertEqual(m.mode, .casual)
        // Then the mode changes on the server's side, with no tap of his: the screen follows.
        status(m, ["mode": "talk", "talk": NSNull(), "mode_at": last])
        XCTAssertEqual(m.mode, .talk, "the screen waits by a time the wire never carried: a later report did not move it")
    }

    /// (Astra 2) Which of the waiting mode taps a report confirms (`SessionEngine.confirmed`, the one rule the engine
    /// and the screen keep): with `mode_at`, the tap of that time and every one before it, and nothing by mode, for a
    /// null or for a time no waiting tap has; without the key, the oldest when its mode matches, as before.
    func testAReportConfirmsModeTapsByTheirTime() {
        let taps: [SessionEngine.ModeTap] = [.init(mode: "talk", at: "2026-12-04T10:00:01.000-08:00"),
                                             .init(mode: "talk", at: "2026-12-04T10:00:02.000-08:00"),
                                             .init(mode: "casual", at: "2026-12-04T10:00:03.000-08:00")]
        let noKey: String?? = nil
        let null: String?? = .some(nil)
        func named(_ at: String) -> String?? { .some(at) }
        XCTAssertEqual(SessionEngine.confirmed(taps, reported: "talk", modeAt: null), 0, "a null mode_at confirmed a tap")
        XCTAssertEqual(SessionEngine.confirmed(taps, reported: "talk", modeAt: named("2026-12-04T09:59:00.000-08:00")), 0,
                       "an older tap's time confirmed a waiting one by its mode")
        XCTAssertEqual(SessionEngine.confirmed(taps, reported: "talk", modeAt: named(taps[0].at)), 1)
        XCTAssertEqual(SessionEngine.confirmed(taps, reported: "talk", modeAt: named(taps[1].at)), 2,
                       "a time did not confirm its tap and the one before it")
        XCTAssertEqual(SessionEngine.confirmed(taps, reported: "talk", modeAt: named(taps[2].at)), 3,
                       "a time confirms by mode: the last tap's mode is casual")
        XCTAssertEqual(SessionEngine.confirmed(taps, reported: "talk", modeAt: noKey), 1, "no key: the oldest by its mode")
        XCTAssertEqual(SessionEngine.confirmed(taps, reported: "casual", modeAt: noKey), 0,
                       "no key: a report from before the oldest tap confirmed it")
        XCTAssertEqual(SessionEngine.confirmed([], reported: "talk", modeAt: named(taps[0].at)), 0)
    }

    /// (Astra 2) Relaunched into talk A, he taps START on B and then the Menu's NEVER before the first `status`. A
    /// stale `status` (talk mode, talk A, `mode_at` an older tap's time) confirms neither, nor does a `mode` event after
    /// it: both stay kept and both go when that status settles the gate, in order, each with its own time. A `status`
    /// whose `mode_at` is NEVER's time confirms it and START B before it, and its talk (none) is kept.
    @MainActor func testAStaleStatusLeavesHisTapsToGo() throws {
        let server = try FakeServer()
        defer { server.close() }
        // The session as the app left it: named, in talk mode with A started, that tap long confirmed.
        let left = try LocalSession.begin(startID: UUID().uuidString, server: server.url, realm: .personal, mode: .casual,
                                          agent: "gregorovich", consented: true, offRecord: false)
        try left.adopt("w16-stale")
        let first = left.addIntent(type: "mode", mode: .talk, talk: "t-a")
        left.confirm(first.seq)
        XCTAssertEqual(left.startedTalk, "t-a", "the control failed: talk A is not the talk started")

        var launch = config()
        launch.server = server.url
        let m = AppModel(config: launch)
        let spoken = m.settings.spoken
        defer { m.settings.spoken = spoken }
        m.launched()
        XCTAssertEqual(m.screen, .leftOpen, "the session was not left open")
        m.resumeLeftOpen()
        XCTAssertEqual(m.mode, .talk)
        XCTAssertEqual(m.startedTalk, "t-a")
        XCTAssertTrue(wait(10) { server.hellos.contains("w16-stale") }, "the session never said hello again")
        server.send(#"{"type":"resumed","session_id":"w16-stale","next_sample":0}"#, to: "w16-stale")

        // Before any status: START on B, then NEVER.
        card(m, "b", signal: ["talk": "t-b", "title": "Soil and Signal", "ends_at": Clock.stamp(Date().addingTimeInterval(3600))])
        m.feedMovedAt = nil
        let b = try XCTUnwrap(m.feed.first { $0.card.id == "b" })
        m.signalTalk(try XCTUnwrap(b.card.signal), key: b.key, onPage: false, drawn: .start)
        XCTAssertEqual(m.startedTalk, "t-b", "the control failed: START on B")
        m.setMode(.talk)   // (w20) talk mode with no talk, as the Menu's NEVER sent it before w20
        XCTAssertNil(m.startedTalk, "the control failed: NEVER")
        XCTAssertTrue(wait(3) { (try? Self.keptModes().count) == 2 }, "the two taps were not kept")
        let taps = try Self.keptModes()
        XCTAssertEqual(taps.map(\.talk), ["t-b", nil])
        XCTAssertTrue(modes(server, "w16-stale").isEmpty, "a tap went before the gate settled")

        // The stale status: it confirms nothing, and settles the gate, so both go.
        server.send(["type": "status", "session_id": "w16-stale", "ai_out": false, "mode": "talk", "talk": "t-a",
                     "mode_at": first.tapped_at], to: "w16-stale")
        XCTAssertTrue(wait(10) { self.modes(server, "w16-stale").count >= 2 },
                      "his taps did not go when the gate settled: \(modes(server, "w16-stale"))")
        XCTAssertEqual(modes(server, "w16-stale"), [["type": "mode", "mode": "talk", "talk": "t-b"],
                                                    ["type": "mode", "mode": "talk"]])
        XCTAssertEqual(modeTimes(server, "w16-stale"), taps.map(\.tapped_at))
        XCTAssertEqual(try Self.keptModes().count, 2, "the stale status confirmed a tap")
        XCTAssertEqual(m.mode, .talk)
        XCTAssertNil(m.startedTalk, "the stale status put talk A back on the screen")

        // A mode event, once the server names taps by their time, confirms nothing either.
        server.send(["type": "event", "kind": "mode", "mode": "talk"], to: "w16-stale")
        settle(0.5)
        XCTAssertEqual(try Self.keptModes().count, 2, "a mode event confirmed a tap")

        // The status naming NEVER's time confirms it and START B before it; its talk, none, is kept.
        server.send(["type": "status", "session_id": "w16-stale", "ai_out": false, "mode": "talk", "talk": NSNull(),
                     "mode_at": taps[1].tapped_at], to: "w16-stale")
        XCTAssertTrue(wait(5) { (try? Self.keptModes().count) == 0 }, "the status naming NEVER's time did not confirm both")
        XCTAssertNil(try Self.meta("w16-stale")["started_talk"] as? String, "a talk is still kept as started")
        XCTAssertEqual(try Self.meta("w16-stale")["mode_now"] as? String, "talk")
        XCTAssertEqual(m.mode, .talk)
        XCTAssertNil(m.startedTalk)

        m.endSession()
        server.stop("w16-stale")
        XCTAssertTrue(wait(10) { m.finishing.isEmpty }, "the session never finished")
    }

    /// (The Opus verifier's 10) NEVER survives a START. Under NEVER (talk mode, no talk started) he STARTs X (the server
    /// answers talk X), then ENDs it: the message still says casual with X, but the screen and the session on disk go
    /// back to NEVER at once (talk mode, no talk started, X's row reads START). The server's answer, a `status` in talk
    /// mode with no talk whose `mode_at` is END's time, confirms that tap though its mode is not the tap's, and is kept.
    @MainActor func testAnEndUnderNeverGoesBackToNever() throws {
        let server = try FakeServer()
        defer { server.close() }
        var launch = config()
        launch.server = server.url
        let m = AppModel(config: launch)
        let spoken = m.settings.spoken
        defer { m.settings.spoken = spoken }
        m.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        let start = try XCTUnwrap(server.hellos.first)
        server.name(start, as: "w16-never")
        func report(_ mode: String, talk: String?, at: String?) {
            server.send(["type": "status", "ai_out": false, "mode": mode, "talk": talk.map { $0 as Any } ?? NSNull(),
                         "mode_at": at.map { $0 as Any } ?? NSNull()], to: start)
        }
        report(m.mode.rawValue, talk: nil, at: nil)
        XCTAssertTrue(wait(10) { m.sessionID == "w16-never" && m.link == .live }, "the session was never named and live")
        /// The server takes his last tap: a status naming its time.
        func answered(_ mode: String, talk: String?) throws {
            XCTAssertTrue(wait(3) { (try? Self.keptModes().isEmpty) == false }, "the tap was not kept")
            report(mode, talk: talk, at: try XCTUnwrap(Self.keptModes().last).tapped_at)
            XCTAssertTrue(wait(5) { (try? Self.keptModes().isEmpty) == true }, "the server's answer did not confirm the tap")
        }

        let wasTalk = m.mode == .talk
        m.setMode(.talk)   // (w20) START TALK's `mode` `talk` with no talk, the Menu's NEVER before w20
        if !wasTalk { try answered("talk", talk: nil) }
        XCTAssertEqual(m.mode, .talk)
        XCTAssertNil(m.startedTalk)

        card(m, "x", signal: ["talk": "t-x", "title": "Soil and Signal", "ends_at": Clock.stamp(Date().addingTimeInterval(3600))])
        m.feedMovedAt = nil
        let x = try XCTUnwrap(m.feed.first { $0.card.id == "x" })
        let signal = try XCTUnwrap(x.card.signal)
        m.signalTalk(signal, key: x.key, onPage: false, drawn: .start)
        XCTAssertEqual(m.mode, .talk, "START under NEVER left talk mode")
        XCTAssertEqual(m.startedTalk, "t-x")
        try answered("talk", talk: "t-x")
        XCTAssertEqual(m.signalState(signal, key: x.key), .end)

        // END: casual with X on the wire; NEVER again on the screen and on disk at once.
        m.signalTalk(signal, key: x.key, onPage: false, drawn: .end)
        XCTAssertEqual(m.mode, .talk, "END under NEVER showed casual")
        XCTAssertNil(m.startedTalk, "END left a talk started")
        XCTAssertEqual(m.signalState(signal, key: x.key), .start)
        XCTAssertTrue(wait(5) { self.modes(server, start).last == ["type": "mode", "mode": "casual", "talk": "t-x"] },
                      "END did not go as casual with its talk: \(modes(server, start))")
        let meta = try Self.meta("w16-never")
        XCTAssertEqual(meta["mode_now"] as? String, "talk", "END under NEVER kept casual on disk")
        XCTAssertNil(meta["started_talk"] as? String)
        XCTAssertNil(meta["started_from"] as? String)

        // The server's answer: talk mode, no talk, END's time. It confirms END and is kept.
        try answered("talk", talk: nil)
        XCTAssertEqual(m.mode, .talk)
        XCTAssertNil(m.startedTalk)
        XCTAssertEqual(m.signalState(signal, key: x.key), .start)
        XCTAssertEqual(try Self.meta("w16-never")["mode_now"] as? String, "talk")

        m.endSession()
        server.stop(start)
        XCTAssertTrue(wait(10) { m.finishing.isEmpty }, "the session never finished")
    }

    /// (Astra 8) A talk the phone's copy of the programme holds ends when the programme says: one it extended still
    /// reads START past its card's end, and OVER once past the programme's end and the grace. A talk it does not hold
    /// ends when its card says.
    @MainActor func testTheProgrammesEndWinsOverTheCards() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("talk-programme-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer {
            ScheduleStore.file = nil
            try? FileManager.default.removeItem(at: folder)
        }
        let file = folder.appendingPathComponent("schedule.json")
        ScheduleStore.file = file
        let now = Date()
        let zone = try XCTUnwrap(TimeZone(identifier: Programme.conferenceZone))
        let extended = ProgrammeSession(id: "t-ext", startsAt: now.addingTimeInterval(-3600),
                                        endsAt: now.addingTimeInterval(1200), stage: "Stage 1", title: "Tidal Ledgers",
                                        zone: zone)
        let programme = Programme(version: "0123456789abcdef",
                                  days: [ProgrammeDay(date: extended.date, name: "Friday", sessions: [extended])])
        try JSONEncoder().encode(programme).write(to: file)

        let m = started()
        m.schedule.load()
        XCTAssertEqual(m.schedule.programme?.sessions.first?.id, "t-ext", "the control failed: the programme was not read")
        let cardEnd = Clock.stamp(now.addingTimeInterval(-600))   // both cards say the talk ended 10 minutes ago
        card(m, "ext", signal: ["talk": "t-ext", "title": "Tidal Ledgers", "ends_at": cardEnd])
        card(m, "gone", signal: ["talk": "t-gone", "title": "Morning Plenary", "ends_at": cardEnd])
        let ext = try XCTUnwrap(m.feed.first { $0.card.id == "ext" })
        let gone = try XCTUnwrap(m.feed.first { $0.card.id == "gone" })
        let extSignal = try XCTUnwrap(ext.card.signal)
        XCTAssertEqual(m.signalState(extSignal, key: ext.key), .start, "a talk the programme extended reads OVER")
        XCTAssertEqual(m.signalState(try XCTUnwrap(gone.card.signal), key: gone.key), .over,
                       "a talk the programme does not hold does not end when its card says")
        TalkClock.set(now.addingTimeInterval(1200 + TalkSignal.grace + 60))
        defer { TalkClock.set(nil) }
        XCTAssertEqual(m.signalState(extSignal, key: ext.key), .over, "past the programme's end and the grace it reads START")
    }

    // MARK: helpers

    private func config() -> LaunchConfig {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
        config.server = URL(string: "ws://127.0.0.1:9/ws")!
        config.input = .file(room)
        return config
    }

    /// A model with a live session (engine and live screen) in casual mode.
    @MainActor private func started() -> AppModel {
        let m = AppModel(config: config())
        m.startSession()
        XCTAssertEqual(m.screen, .live, "the session's screen is not live")
        if m.mode == .talk { m.setMode(.casual) }
        XCTAssertEqual(m.mode, .casual)
        return m
    }

    /// A talk card's words as the server writes them (synthetic: no real talk or person).
    private static func talkText(_ title: String) -> String {
        "Scheduled now · 6:30 PM · Stage 1 · \(title) · Mara Quell"
    }

    @MainActor private func card(_ model: AppModel, _ id: String, signal: [String: Any]?, text: String? = nil) {
        var msg: [String: Any] = ["type": "card", "id": id, "kind": "fact",
                                  "text": text ?? Self.talkText(signal?["title"] as? String ?? "The Commons"),
                                  "emitted_at": Clock.stamp()]
        if let signal { msg["signal"] = signal }
        model.received(try! JSONSerialization.data(withJSONObject: msg))
    }

    @MainActor private func status(_ model: AppModel, _ fields: [String: Any]) {
        var msg: [String: Any] = ["type": "status"]
        msg.merge(fields) { $1 }
        model.received(try! JSONSerialization.data(withJSONObject: msg))
    }

    /// The `mode` messages the session whose hello carried `startID` sent on that link, in order, as strings, each
    /// without its time (`modeTimes`).
    private func modes(_ server: FakeServer, _ startID: String) -> [[String: String]] {
        server.messages(startID).filter { $0["type"] as? String == "mode" }
            .map { Self.bare($0.compactMapValues { $0 as? String }) }
    }

    /// The times (`at`) of those `mode` messages, in order.
    private func modeTimes(_ server: FakeServer, _ startID: String) -> [String] {
        server.messages(startID).filter { $0["type"] as? String == "mode" }.compactMap { $0["at"] as? String }
    }

    /// A message without its `at`.
    private static func bare(_ message: [String: String]) -> [String: String] {
        message.filter { $0.key != "at" }
    }

    /// The stored metadata (`session.json`) of every session on the phone.
    private static func metas() -> [[String: Any]] {
        let dirs = (try? FileManager.default.contentsOfDirectory(at: LocalSession.sessionsRoot,
                                                                 includingPropertiesForKeys: nil)) ?? []
        return dirs.compactMap { dir in
            (try? Data(contentsOf: dir.appendingPathComponent("session.json")))
                .flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
        }
    }

    private static func meta(_ id: String) throws -> [String: Any] {
        try XCTUnwrap(metas().first { $0["session_id"] as? String == id }, "no session \(id) on the phone")
    }

    /// The mode taps the sessions on the phone keep (`intents`), read as a relaunch reads them.
    private static func keptModes() throws -> [LocalSession.Intent] {
        let intents = metas().flatMap { $0["intents"] as? [[String: Any]] ?? [] }
        return try JSONDecoder().decode([LocalSession.Intent].self, from: JSONSerialization.data(withJSONObject: intents))
            .filter { $0.type == "mode" }
    }

    @MainActor private static func host(_ view: some View) -> UIWindow {
        let root = ZStack { Theme.surface.ignoresSafeArea(); view }
            .foregroundStyle(Theme.text)
            .monospacedDigit()
        let controller = UIHostingController(rootView: root)
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 402, height: 874))
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        controller.view.layoutIfNeeded()
        return window
    }

    /// SwiftUI builds its accessibility tree in a hostless bundle only with automation accessibility on.
    private static func enableAccessibility() throws {
        guard let lib = dlopen("/usr/lib/libAccessibility.dylib", RTLD_NOW),
              let set = dlsym(lib, "_AXSSetAutomationEnabled") else { throw XCTSkip("no libAccessibility") }
        typealias Setter = @convention(c) (Int32) -> Void
        unsafeBitCast(set, to: Setter.self)(1)
    }

    @MainActor private static func element(_ id: String, in root: NSObject) -> NSObject? {
        if root.responds(to: Selector(("accessibilityIdentifier"))),
           root.value(forKey: "accessibilityIdentifier") as? String == id { return root }
        var kids = (root.accessibilityElements as? [NSObject]) ?? []
        if let view = root as? UIView { kids += view.subviews }
        for kid in kids { if let found = element(id, in: kid) { return found } }
        return nil
    }

    @MainActor private func wait(_ seconds: Double, _ condition: () -> Bool) -> Bool {
        let end = Date().addingTimeInterval(seconds)
        while Date() < end {
            if condition() { return true }
            RunLoop.current.run(until: Date().addingTimeInterval(0.05))
        }
        return condition()
    }

    @MainActor private func settle(_ seconds: Double) {
        RunLoop.current.run(until: Date().addingTimeInterval(seconds))
    }

    private static func writeTone(_ url: URL, seconds: Double) throws {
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
        for i in 0..<Int(frames) { samples[i] = 0.2 * sinf(2 * .pi * 440 * Float(i) / 16_000) }
        try file.write(from: buffer)
    }
}
