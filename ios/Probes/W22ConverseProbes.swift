import SwiftUI
import UIKit
import XCTest

/// *(w22)* Conversation mode on the phone (day 2, ticket C2): the Menu's last row opens the guest screen and sends
/// `converse` on; turns wait for the server to open it; the guest's words from a stand-in recognizer (results given to
/// the screen as the engine gives them, `AppModel.wordsReported`) go as one `say` with `converse` after a 1.5 s pause,
/// never twice for the same speech; SEND sends what was typed; the answer card shows on the guest screen and never in
/// the feed; END sends `converse` off and the screen goes, with the recording going on throughout; the server's close
/// reads ENDED and goes by itself; off the record and a server that does not know `converse` end it. Pictures go to
/// `/tmp/familiar-shots/w22-converse-*.png` on the machine running the simulator.
/// Run: `checks/on_atlas.sh ../ios/probe.py W22ConverseProbes`.
@MainActor
final class W22ConverseProbes: XCTestCase {
    nonisolated(unsafe) private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        room = try W18.setUp("w22-converse")
    }

    override func tearDown() {
        W18.tearDown(room)
        super.tearDown()
    }

    /// The Menu's last row, under END SESSION's line and away from it, opens the guest screen: the Menu goes, one
    /// `converse` goes with on, the agent and the time, and the screen opens with its one-line notice. END SESSION
    /// stays 8 pt under the last link row.
    func testTheMenuRowOpensTheGuestScreen() throws {
        try W18.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-menu")
        m.drawer = .menu
        let window = W18.host(LiveView(model: m, drawer: .menu).modifier(ConverseOverlay(model: m)))
        defer { window.isHidden = true }
        W18.settle(0.6)
        let row = try XCTUnwrap(W18.element("menu.converse", in: window), "no TALK WITH row in the Menu")
        XCTAssertEqual(row.accessibilityLabel, "Talk with GregorOvich")
        XCTAssertEqual(row.value(forKey: "accessibilityValue") as? String, "For a guest")
        let tech = try XCTUnwrap(W18.element("tech.open", in: window)).accessibilityFrame
        let end = try XCTUnwrap(W18.element("session.end", in: window)).accessibilityFrame
        let last = try XCTUnwrap(W18.element("menu.version", in: window)).accessibilityFrame
        let frame = row.accessibilityFrame
        // The last line's band, from its words (centred in it).
        let lastTop = last.midY - LastLine.height / 2
        print("W22 menu frames: tech \(tech) end \(end) row \(frame) last line \(last) room \(lastTop - frame.maxY)")
        // (Dec 6, Atin's Menu layout) One row of two 64-pt keys just over the last line, under the link rows: TALK WITH
        // on the left half, END SESSION on the right, as wide as each other, and everything fits a 402 x 874 phone
        // with no scroll.
        XCTAssertEqual(frame.height, MenuView.keyHeight, accuracy: 1, "TALK WITH is not 64 pt")
        XCTAssertEqual(end.height, MenuView.keyHeight, accuracy: 1, "END SESSION is not 64 pt")
        XCTAssertEqual(frame.minY, end.minY, accuracy: 1, "TALK WITH is not beside END SESSION")
        XCTAssertLessThan(frame.maxX, end.minX, "TALK WITH is not left of END SESSION")
        XCTAssertEqual(frame.width, end.width, accuracy: 1.5, "the two keys are not half the row each")
        XCTAssertEqual(end.maxX, window.bounds.width - 12, accuracy: 1.5, "END SESSION is not at the right edge")
        XCTAssertGreaterThanOrEqual(end.minY, tech.maxY + 8, "END SESSION runs into the Tech row")
        XCTAssertEqual(lastTop - end.maxY, MenuView.underHeight, accuracy: 1.5,
                       "END SESSION is not just over its line and the last line")
        // (Dec 6, second round) Tech is a square tile in the Menu's first row, over the settings and FEEDBACK.
        XCTAssertEqual(tech.height, tech.width, accuracy: 1, "the Tech tile is not square")
        if let feedback = W18.element("feedback.open", in: window)?.accessibilityFrame {
            XCTAssertLessThan(tech.maxY, feedback.minY, "the tiles are not above FEEDBACK")
        }
        try shoot("w22-converse-menu", window)

        XCTAssertTrue(row.accessibilityActivate(), "the row did not activate")
        XCTAssertTrue(W18.wait(1) { m.drawer == nil }, "the Menu stayed")
        XCTAssertEqual(m.converse.phase, .opening)
        XCTAssertTrue(W18.wait(5) { self.converses(server, id).count == 1 }, "`converse` on never reached the server")
        let on = try XCTUnwrap(converses(server, id).first)
        XCTAssertEqual(on["on"] as? Bool, true)
        XCTAssertEqual(on["agent"] as? String, "gregorovich")
        XCTAssertEqual(on["id"] as? String, m.converse.id)
        XCTAssertNotNil((m.converse.id ?? "").range(of: "^v[0-9a-f]{16}$", options: .regularExpression))
        XCTAssertNotNil((on["at"] as? String).flatMap(Clock.parse), "no time on `converse`: \(on)")
        W18.settle(0.4)
        XCTAssertNotNil(W18.element("converse.view", in: window), "no guest screen")
        XCTAssertEqual(W18.element("converse.notice", in: window)?.accessibilityLabel,
                       "You're talking with GregorOvich, an AI, through Atin's phone. This is recorded.")
        XCTAssertEqual(value("converse.state", window), "opening")
        try shoot("w22-converse-opening", window)
        m.converse.end()
        m.endSession()
    }

    /// Off the record or with no session the row opens nothing and says why.
    func testTheRowSaysWhyItCannotOpen() throws {
        let m = W18.started(room)
        XCTAssertNil(m.converseBlocked)
        m.toggleRecord()
        XCTAssertEqual(m.converseBlocked, "Off the record")
        XCTAssertFalse(m.openConverse(), "the guest screen opened off the record")
        XCTAssertEqual(m.converse.phase, .closed)
        m.toggleRecord()
        m.endSession()
        XCTAssertTrue(W18.wait(2) { m.screen == .start })
        XCTAssertEqual(m.converseBlocked, "No session")
        XCTAssertFalse(m.openConverse())
    }

    /// The guest's words after a 1.5 s pause go as one `say` with the conversation's id, `heard` true and its own ref;
    /// nothing goes before the pause, nor before the server opens it (the words wait and go when it does); the final
    /// result for the same speech is not a second turn; words said before the screen opened are not the guest's.
    func testAPauseSendsOneTurnWithConverse() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-pause")
        m.wordsStarted(1)
        // His words before the screen: never in the guest's turn.
        m.wordsReported(.result(result(["Here,", "talk", "to", "it."], at: 10, final: true)), run: 1)
        XCTAssertTrue(m.openConverse())
        let conversation = try XCTUnwrap(m.converse.id)
        m.wordsReported(.result(result(["What", "do"], at: 14, final: false)), run: 1)
        m.wordsReported(.result(result(["What", "do", "you", "make", "of", "it?"], at: 14, final: false)), run: 1)
        XCTAssertEqual(m.converse.heard.volatile, " What do you make of it?")
        W18.settle(2.0)
        XCTAssertEqual(says(server, id).count, 0, "a turn went before the server opened the conversation")

        server.send(["type": "converse", "id": conversation, "state": "open"], to: id)
        XCTAssertTrue(W18.wait(5) { self.says(server, id).count == 1 }, "the words heard did not go once it opened")
        let first = try XCTUnwrap(says(server, id).first)
        XCTAssertEqual(first["text"] as? String, "What do you make of it?")
        XCTAssertEqual(first["converse"] as? String, conversation)
        XCTAssertEqual(first["heard"] as? Bool, true)
        let ref = try XCTUnwrap(first["ref"] as? String)
        XCTAssertTrue(ref.hasPrefix("q"))
        XCTAssertNotNil((first["at"] as? String).flatMap(Clock.parse))
        XCTAssertTrue(m.converse.thinking)
        XCTAssertEqual(m.saysWaiting, [ref], "the turn is not kept to go again on a new link")
        // The final result for the same speech, its times a little earlier than the estimate's: no second turn.
        m.wordsReported(.result(result(["What", "do", "you", "make", "of", "it?"], at: 13.8, final: true)), run: 1)
        W18.settle(2.2)
        XCTAssertEqual(says(server, id).count, 1, "the same speech went twice")
        XCTAssertEqual(m.converse.heard.settled, "")

        // The next speech: nothing until 1.5 s with no new word, then one turn.
        m.wordsReported(.result(result(["And", "the"], at: 30, final: false)), run: 1)
        W18.settle(1.0)
        m.wordsReported(.result(result(["And", "the", "second", "half?"], at: 30, final: true)), run: 1)
        W18.settle(1.0)
        XCTAssertEqual(says(server, id).count, 1, "a turn went before 1.5 s with no new word")
        XCTAssertTrue(W18.wait(2) { self.says(server, id).count == 2 }, "the pause sent nothing")
        W18.settle(0.5)
        XCTAssertEqual(says(server, id).count, 2, "one pause sent two turns")
        XCTAssertEqual(says(server, id).last?["text"] as? String, "And the second half?")
        // A volatile re-estimate after that turn, its range widened into the pause: the same words, no third turn.
        m.wordsReported(.result(result(["second", "half?"], at: 31.6, final: false)), run: 1)
        W18.settle(2.0)
        XCTAssertEqual(says(server, id).count, 2, "a re-estimate of a turn's words went again")
        XCTAssertEqual(m.converse.lines.map(\.who), [.guest, .guest])
        m.converse.end()
        m.endSession()
    }

    /// The app leaving the front ends a conversation (`converse` off): the room's speech near a pocketed phone never
    /// becomes turns. And a later session's words, whose times start again at 0, are heard after a long first one.
    func testLeavingTheFrontEndsItAndTheNextSessionIsHeard() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-away")
        m.wordsStarted(1)
        m.wordsReported(.result(result(["Late", "in", "a", "long", "morning."], at: 9000, final: true)), run: 1)
        let conversation = try open(m, server, id)
        m.backgrounded()
        XCTAssertEqual(m.converse.phase, .closed, "the guest screen stayed up in the background")
        XCTAssertTrue(W18.wait(5) {
            self.converses(server, id).last.map { $0["id"] as? String == conversation && $0["on"] as? Bool == false }
                ?? false
        }, "no `converse` off when the app left the front")
        m.foregrounded()
        m.wordsReported(.result(result(["Nearby", "talk"], at: 9010, final: true)), run: 1)
        W18.settle(2.0)
        XCTAssertEqual(says(server, id).count, 0, "the room's speech went as a turn")

        m.endSession()
        XCTAssertTrue(W18.wait(10) { m.screen == .start }, "the start screen never came")
        W18.settle(AppModel.startGuard + 0.3)
        m.startSession()
        XCTAssertTrue(W18.wait(10) { server.hellos.count == 2 && m.capturing }, "the second session never started")
        let second = server.hellos[1]
        server.name(second, as: "w22-away-2")
        server.status(second)
        XCTAssertTrue(W18.wait(5) { m.link == .live }, "the second link never came up")
        _ = try open(m, server, second)
        m.wordsStarted(1)
        m.wordsReported(.result(result(["Where", "are", "you", "from?"], at: 5, final: true)), run: 1)
        XCTAssertEqual(m.converse.heard.settled, " Where are you from?", "the second session's words were dropped")
        XCTAssertTrue(W18.wait(4) { self.says(server, second).count == 1 }, "the pause sent nothing")
        XCTAssertEqual(says(server, second).first?["text"] as? String, "Where are you from?")
        m.converse.end()
        m.endSession()
    }

    /// SEND sends what was typed (`heard` false) and clears the box; the words heard meanwhile do not follow it.
    /// While the guest types, a pause sends nothing. With nothing typed, SEND sends the words heard now.
    func testSendSendsWhatWasTyped() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-typed")
        let conversation = try open(m, server, id)
        m.wordsStarted(1)
        m.converse.typing = true
        m.converse.draft = "Which talk should I see next?"
        m.wordsReported(.result(result(["Which", "talk"], at: 5, final: true)), run: 1)
        W18.settle(2.0)
        XCTAssertEqual(says(server, id).count, 0, "a pause sent words while the guest typed")
        XCTAssertTrue(m.converse.send())
        XCTAssertEqual(m.converse.draft, "")
        XCTAssertTrue(W18.wait(5) { self.says(server, id).count == 1 })
        let typed = try XCTUnwrap(says(server, id).first)
        XCTAssertEqual(typed["text"] as? String, "Which talk should I see next?")
        XCTAssertEqual(typed["heard"] as? Bool, false)
        XCTAssertEqual(typed["converse"] as? String, conversation)
        m.converse.typing = false
        W18.settle(2.0)
        XCTAssertEqual(says(server, id).count, 1, "the words heard while typing went after the typed line")

        m.converse.typing = true
        m.wordsReported(.result(result(["Thanks"], at: 20, final: false)), run: 1)
        XCTAssertTrue(m.converse.send(), "SEND with words heard and nothing typed sent nothing")
        XCTAssertTrue(W18.wait(5) { self.says(server, id).count == 2 })
        XCTAssertEqual(says(server, id).last?["text"] as? String, "Thanks")
        XCTAssertEqual(says(server, id).last?["heard"] as? Bool, true)
        XCTAssertFalse(m.converse.send(), "SEND with nothing typed or heard sent something")
        m.converse.end()
        m.endSession()
    }

    /// The answer card shows on the guest screen in large type and never in the feed; the turn it answers is settled
    /// (never sent again). A card of an earlier conversation is dropped. The room's own cards still come to the feed.
    func testAnAnswerShowsOnTheGuestScreenNotInTheFeed() throws {
        try W18.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-answer")
        let conversation = try open(m, server, id)
        m.wordsStarted(1)
        m.wordsReported(.result(result(["Who", "is", "speaking", "next?"], at: 8, final: true)), run: 1)
        XCTAssertTrue(W18.wait(4) { self.says(server, id).count == 1 })
        let ref = try XCTUnwrap(says(server, id).first?["ref"] as? String)
        let before = m.feed.count
        let text = "Wren Ito, at two, on the tides of the bay: she measured them for ten years by hand."
        server.send(["type": "card", "id": "c41", "kind": "answer", "text": text, "converse": conversation,
                     "who": "gregorovich", "agent": "gregorovich", "ref": ref, "emitted_at": Clock.stamp()], to: id)
        XCTAssertTrue(W18.wait(5) { m.converse.answer?.text == text }, "the answer never reached the guest screen")
        XCTAssertFalse(m.cards.contains { $0.id == "c41" }, "the answer went to the feed")
        XCTAssertEqual(m.feed.count, before)
        XCTAssertFalse(m.converse.thinking)
        XCTAssertTrue(W18.wait(2) { m.saysWaiting.isEmpty }, "the answered turn is still kept to go again")

        server.send(["type": "card", "id": "c42", "kind": "answer", "text": "Late.", "converse": "v0000000000000000",
                     "who": "gregorovich", "emitted_at": Clock.stamp()], to: id)
        server.send(["type": "card", "id": "c43", "kind": "fact", "text": "The hall opens at nine.",
                     "emitted_at": Clock.stamp()], to: id)
        XCTAssertTrue(W18.wait(5) { m.cards.contains { $0.id == "c43" } }, "the room's card never came")
        XCTAssertFalse(m.cards.contains { $0.id == "c42" }, "an earlier conversation's card went to the feed")
        XCTAssertFalse(m.converse.lines.contains { $0.id == "c42" }, "an earlier conversation's card was shown")
        // Both conversation cards are `rendered`, so the server holds them no longer (C1: held until then).
        XCTAssertTrue(W18.wait(5) { Set(self.rendered(server, id)).isSuperset(of: ["c41", "c42"]) },
                      "a conversation's card was not rendered: \(rendered(server, id))")

        // Two turns taken while one answer was written: one card settles both (`ref` the newest, `refs` both).
        m.converse.draft = "And after that?"
        XCTAssertTrue(m.converse.send())
        m.converse.draft = "Is there a break?"
        XCTAssertTrue(m.converse.send())
        XCTAssertTrue(W18.wait(5) { self.says(server, id).count == 3 })
        let refs = says(server, id).suffix(2).compactMap { $0["ref"] as? String }
        XCTAssertEqual(m.converse.waiting, Set(refs))
        server.send(["type": "card", "id": "c44", "kind": "answer", "text": "A talk on salt marshes.\n\nThen tea at four.",
                     "converse": conversation, "who": "gregorovich", "ref": refs[1], "refs": refs,
                     "emitted_at": Clock.stamp()], to: id)
        XCTAssertTrue(W18.wait(5) { m.converse.answer?.id == "c44" })
        XCTAssertFalse(m.converse.thinking, "a turn the answer's `refs` named still waits")
        XCTAssertTrue(W18.wait(2) { m.saysWaiting.isEmpty }, "a turn the answer's `refs` named is kept to go again")
        // A notice (no answer this time) shows as a line of its own; the conversation stays open.
        server.send(["type": "card", "id": "c45", "kind": "notice", "text": "No answer this time: too slow. Please say it again.",
                     "converse": conversation, "ref": refs[1], "emitted_at": Clock.stamp()], to: id)
        XCTAssertTrue(W18.wait(5) { m.converse.lines.last?.who == .notice })
        XCTAssertEqual(m.converse.answer?.id, "c44", "a notice took the answer's place")
        XCTAssertEqual(m.converse.phase, .open)

        let window = W18.host(LiveView(model: m).modifier(ConverseOverlay(model: m)))
        defer { window.isHidden = true }
        W18.settle(0.6)
        XCTAssertEqual(value("converse.state", window), "open")
        try shoot("w22-converse-answer", window)
        // The lines inside the scroll, hosted alone (a hostless probe sees no scroll view's children).
        let lines = W18.host(ConverseLines(converse: m.converse))
        defer { lines.isHidden = true }
        W18.settle(0.3)
        let answer = try XCTUnwrap(W18.element("converse.answer", in: lines), "no answer on the guest screen")
        XCTAssertTrue(answer.accessibilityLabel?.contains("salt marshes") == true, "\(answer.accessibilityLabel ?? "")")
        XCTAssertNotNil(W18.element("converse.earlier", in: lines), "the earlier answer is not drawn")
        XCTAssertNotNil(W18.element("converse.notice.line", in: lines), "the notice is not drawn")
        XCTAssertNotNil(W18.element("converse.guest", in: lines), "the guest's turns are not drawn")
        m.converse.end()
        m.endSession()
    }

    /// END sends `converse` off with the conversation's id and the screen goes at once; the recording never stops:
    /// capture goes on, audio keeps going to the server, and the session stays on the record.
    func testEndSendsOffAndRecordingNeverStops() throws {
        try W18.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-end")
        XCTAssertTrue(W18.wait(10) { self.audioSent(server, id) > 8_000 }, "no audio before the conversation")
        let conversation = try open(m, server, id)
        let window = W18.host(LiveView(model: m).modifier(ConverseOverlay(model: m)))
        defer { window.isHidden = true }
        W18.settle(0.5)
        XCTAssertTrue(m.capturing, "capture stopped when the guest screen opened")
        let during = audioSent(server, id)
        let end = try XCTUnwrap(W18.element("converse.end", in: window), "no END on the guest screen")
        XCTAssertTrue(end.accessibilityActivate(), "END did not activate")
        XCTAssertEqual(m.converse.phase, .closed, "the guest screen stayed after END")
        XCTAssertTrue(W18.wait(5) { self.converses(server, id).count == 2 }, "`converse` off never reached the server")
        let off = try XCTUnwrap(converses(server, id).last)
        XCTAssertEqual(off["on"] as? Bool, false)
        XCTAssertEqual(off["id"] as? String, conversation)
        W18.settle(0.4)
        XCTAssertNil(W18.element("converse.view", in: window), "the guest screen is still drawn")
        XCTAssertTrue(m.capturing, "capture stopped at END")
        XCTAssertTrue(m.onRecord)
        XCTAssertEqual(m.screen, .live)
        XCTAssertTrue(W18.wait(10) { self.audioSent(server, id) > during + 8_000 }, "the audio stopped going")
        // A late answer after END goes nowhere: not the feed, not a closed screen.
        server.send(["type": "card", "id": "c51", "kind": "answer", "text": "Late.", "converse": conversation,
                     "emitted_at": Clock.stamp()], to: id)
        W18.settle(0.8)
        XCTAssertFalse(m.cards.contains { $0.id == "c51" }, "a closed conversation's answer went to the feed")
        XCTAssertEqual(m.converse.phase, .closed)
        m.endSession()
    }

    /// The server's close (a goodbye) after its answer: the answer stays, the screen reads ENDED with CLOSE, nothing
    /// more goes, and it goes by itself after `endedFor`. No `converse` off is sent for a close the server made.
    func testTheServersCloseReadsEndedThenGoes() throws {
        try W18.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-goodbye")
        let conversation = try open(m, server, id)
        m.converse.endedFor = 3.0
        m.converse.draft = "Thanks, goodbye."
        XCTAssertTrue(m.converse.send())
        XCTAssertTrue(W18.wait(4) { self.says(server, id).count == 1 })
        let ref = try XCTUnwrap(says(server, id).first?["ref"] as? String)
        server.send(["type": "card", "id": "c61", "kind": "answer", "text": "Goodbye, and enjoy the evening.",
                     "converse": conversation, "who": "gregorovich", "ref": ref, "emitted_at": Clock.stamp()], to: id)
        server.send(["type": "converse", "id": conversation, "state": "closed", "reason": "goodbye"], to: id)
        XCTAssertTrue(W18.wait(5) { m.converse.isEnded }, "the server's close did not end it")
        XCTAssertEqual(m.converse.phase, .ended("Goodbye."))
        XCTAssertEqual(m.converse.answer?.text, "Goodbye, and enjoy the evening.")
        let window = W18.host(LiveView(model: m).modifier(ConverseOverlay(model: m)))
        defer { window.isHidden = true }
        W18.settle(0.3)
        XCTAssertEqual(value("converse.state", window), "ended")
        XCTAssertEqual(W18.element("converse.end", in: window)?.accessibilityLabel, "Close")
        try shoot("w22-converse-ended", window)
        m.converse.draft = "One more thing"
        XCTAssertFalse(m.converse.send(), "a turn went after the server closed it")
        XCTAssertTrue(W18.wait(5) { m.converse.phase == .closed }, "ENDED did not go by itself")
        XCTAssertEqual(converses(server, id).count, 1, "`converse` off went for a close the server made")
        m.endSession()
    }

    /// Off the record ends it (the screen says so); nothing of it goes after. A refused turn reads NOT SENT.
    func testOffTheRecordEndsItAndARefusedTurnReadsNotSent() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-off")
        _ = try open(m, server, id)
        m.converse.draft = "Is this recorded?"
        XCTAssertTrue(m.converse.send())
        XCTAssertTrue(W18.wait(4) { self.says(server, id).count == 1 })
        let ref = try XCTUnwrap(says(server, id).first?["ref"] as? String)
        server.send(["type": "error", "code": "converse_closed", "message": "no conversation is open", "ref": ref],
                    to: id)
        XCTAssertTrue(W18.wait(5) { m.converse.notSent.contains(ref) }, "the refused turn does not read NOT SENT")
        XCTAssertTrue(m.converse.isEnded, "a turn refused as closed did not end it")
        m.converse.dismiss()

        _ = try open(m, server, id)
        m.toggleRecord()
        XCTAssertFalse(m.onRecord)
        XCTAssertEqual(m.converse.phase, .ended("Off the record. Nothing more is sent."))
        m.converse.draft = "Hello?"
        XCTAssertFalse(m.converse.send())
        W18.settle(1.0)
        XCTAssertEqual(says(server, id).count, 1, "a turn went off the record")
        m.toggleRecord()
        m.endSession()
    }

    /// A server that does not know `converse` (before C1, or with it off) answers `error` with no ref: the opening
    /// ends and says so. A server that never answers: it ends after `openWait`. The session's end takes the screen.
    func testAServerWithoutConverseEndsTheOpening() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-old")
        XCTAssertTrue(m.openConverse())
        XCTAssertTrue(W18.wait(5) { self.converses(server, id).count == 1 })
        server.send(["type": "error", "code": "bad_message", "message": "unknown message type 'converse'"], to: id)
        XCTAssertTrue(W18.wait(5) { m.converse.isEnded })
        XCTAssertEqual(m.converse.phase, .ended(Converse.words(reason: "off")))
        m.converse.dismiss()

        m.converse.openWait = 1.0
        XCTAssertTrue(m.openConverse())
        XCTAssertTrue(W18.wait(3) { m.converse.isEnded }, "an opening the server never answered did not end")
        m.converse.dismiss()

        _ = try open(m, server, id)
        m.endSession()
        XCTAssertEqual(m.converse.phase, .closed, "the guest screen outlived the session")
    }

    /// With no turn, answer or word for `idleAfter`, the phone ends it itself and says why; a word heard keeps it.
    func testItEndsItselfWhenIdle() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, id) = try live(server, "w22-idle")
        m.converse.idleAfter = 1.5
        _ = try open(m, server, id)
        m.wordsStarted(1)
        W18.settle(1.0)
        m.wordsReported(.result(result(["So"], at: 40, final: false)), run: 1)
        W18.settle(1.0)
        XCTAssertTrue(m.converse.isOn, "a word heard did not keep it")
        XCTAssertTrue(W18.wait(4) { m.converse.isEnded }, "it never ended itself")
        XCTAssertEqual(m.converse.phase, .ended(Converse.words(reason: "idle")))
        // The off goes through the link's outbox: wait for it to arrive, not for the screen.
        XCTAssertTrue(W18.wait(5) { self.converses(server, id).last?["on"] as? Bool == false },
                      "no `converse` off for the phone's own close")
        m.converse.idleAfter = 100
        m.converse.dismiss()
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

    /// Opens a conversation and has the server open it: its id.
    private func open(_ m: AppModel, _ server: FakeServer, _ id: String) throws -> String {
        XCTAssertTrue(m.openConverse(), "the guest screen did not open")
        let conversation = try XCTUnwrap(m.converse.id)
        XCTAssertTrue(W18.wait(5) { self.converses(server, id).contains { $0["id"] as? String == conversation } })
        server.send(["type": "converse", "id": conversation, "state": "open"], to: id)
        XCTAssertTrue(W18.wait(5) { m.converse.phase == .open }, "the server's open never came")
        return conversation
    }

    /// One result of words, a third of a second each from `at`.
    private func result(_ words: [String], at start: Double, final: Bool) -> WordsResult {
        let heard = words.enumerated().map { i, word in
            HeardWord(text: " " + word, start: start + Double(i) / 3, end: start + Double(i + 1) / 3)
        }
        return WordsResult(words: heard, final: final, start: start, end: start + Double(words.count) / 3)
    }

    private func says(_ server: FakeServer, _ id: String) -> [[String: Any]] {
        server.messages(id).filter { $0["type"] as? String == "say" }
    }

    private func rendered(_ server: FakeServer, _ id: String) -> [String] {
        server.messages(id).filter { $0["type"] as? String == "rendered" }.compactMap { $0["id"] as? String }
    }

    private func converses(_ server: FakeServer, _ id: String) -> [[String: Any]] {
        server.messages(id).filter { $0["type"] as? String == "converse" }
    }

    private func audioSent(_ server: FakeServer, _ id: String) -> Int {
        Int(server.heard(id).filter { $0.type == "audio" }.map { $0.sample + UInt64($0.count) }.max() ?? 0)
    }

    private func value(_ id: String, _ window: UIWindow) -> String {
        W18.element(id, in: window)?.value(forKey: "accessibilityValue") as? String ?? ""
    }

    /// The window as drawn, to `/tmp/familiar-shots/<name>.png`.
    private func shoot(_ name: String, _ window: UIWindow) throws {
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
