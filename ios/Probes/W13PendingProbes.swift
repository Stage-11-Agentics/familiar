import AVFoundation
import SwiftUI
import UIKit
import XCTest

/// (w13, F60) The card that waits when Jev's gate opens (Atin, Thu Dec 3, 10:03 AM: "when jev flags, we need to
/// clearly visually indicate that ... maybe we show the jev question and probabilities while we wait for it to
/// resolve?"; the keeper's spec, `docs/research/w12-settings.md`, *A card that waits: when Jev flags*). A gate
/// request's `listener` `thinking` carries `jev`; the phone shows a pending card under that request's id at once, as
/// any card comes; the quick card (`replaces` naming the request) takes its place in place, then the writer's the quick
/// card's. A request that ends with no card (its `done`), or the phone's own limit, takes it away and leaves nothing.
/// It is never rated, closed, opened, kept, reported drawn or counted. And (F2) a quick card's MORE waits for the
/// writer's card.
@MainActor
final class W13PendingProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w13-pending-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 30)
    }

    override func tearDown() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    // MARK: the model

    /// A gate's `thinking` puts the pending card at the newest end, in view, with Jev's three likeliest choices; it
    /// takes no rating, ✕ or page and counts as no card. The quick card takes its place, then the writer's the quick
    /// card's: one card, at the same index. A late `done` and a repeated `thinking` change nothing.
    func testAGateShowsAPendingCardAndTheQuickCardTakesItsPlace() throws {
        let m = model()
        receive(m, card("c1"))
        receive(m, thinking("r5"))
        XCTAssertEqual(m.feed.map(\.key), ["r5", "c1"], "no pending card at the newest end")
        XCTAssertEqual(m.surfaced, "r5")
        let pending = try XCTUnwrap(m.card(for: "r5"))
        XCTAssertTrue(pending.isPending)
        XCTAssertEqual(pending.jev?.likeliest.map(\.name), ["open_question", "unsure_fact", "nothing"])
        XCTAssertEqual(PendingCard.label(try XCTUnwrap(pending.jev)),
                       "Jev flagged a moment. A question nobody answered, 62 percent.")
        XCTAssertEqual(m.cardCount, 1, "the pending card was counted")

        m.feedMovedAt = nil
        m.give(.like, on: "r5")
        m.close("r5")
        m.tapCard("r5")
        XCTAssertNil(m.sends["r5"], "the pending card took a rating")
        XCTAssertTrue(m.closed.isEmpty, "the pending card was closed")
        XCTAssertNil(m.page, "a tap on the pending card opened a page")
        m.openPage("r5")
        XCTAssertEqual(m.page, AppModel.newChat, "CHAT over the pending card opened no page of its own")
        m.closePage()

        receive(m, card("q5", replaces: "r5", quick: true))
        XCTAssertEqual(m.feed.map(\.key), ["q5", "c1"], "the quick card is not in the pending card's place, once")
        XCTAssertEqual(m.surfaced, "q5")
        XCTAssertEqual(m.cardCount, 2)
        receive(m, done("r5"))
        receive(m, thinking("r5"))
        XCTAssertEqual(m.feed.map(\.key), ["q5", "c1"], "a late done or a repeated thinking changed the feed")
        receive(m, card("w5", replaces: "q5", text: Self.written))
        XCTAssertEqual(m.feed.map(\.key), ["w5", "c1"])
        XCTAssertEqual(m.missed, 0)
    }

    /// A gate that comes to nothing leaves nothing: in view, the card that was there is back in view (rule 8's guard
    /// after it); moved back, LATEST counts it and then not. The phone's own limit takes it away too. Only a `thinking`
    /// with `jev` makes one.
    func testAGateThatComesToNothingLeavesNothing() throws {
        let m = model()
        receive(m, card("c1"))
        receive(m, card("c2"))
        receive(m, thinking("r6"))
        XCTAssertEqual(m.surfaced, "r6")
        m.feedMovedAt = nil
        receive(m, done("r6", outcome: "pass"))
        XCTAssertEqual(m.feed.map(\.key), ["c2", "c1"], "the pending card stayed after its request ended")
        XCTAssertEqual(m.surfaced, "c2")
        XCTAssertTrue(m.feedGuarded, "no guard after the card in view went")
        XCTAssertNil(m.undo, "the pending card left an UNDO")

        m.feedRested("c1")
        receive(m, thinking("r7"))
        XCTAssertEqual(m.feed.map(\.key), ["r7", "c2", "c1"])
        XCTAssertEqual(m.surfaced, "c1", "the feed moved while moved back")
        XCTAssertEqual(m.missed, 1, "LATEST did not count the pending card")
        receive(m, done("r7", outcome: "error"))
        XCTAssertEqual(m.feed.map(\.key), ["c2", "c1"])
        XCTAssertEqual(m.missed, 0, "LATEST still counts the pending card that went")
        XCTAssertEqual(m.surfaced, "c1")

        m.pendingFor = 0.3
        receive(m, thinking("r8"))
        XCTAssertNotNil(m.card(for: "r8"))
        settle(0.6)
        XCTAssertNil(m.card(for: "r8"), "the pending card outlived its limit")

        var pause = thinking("r9")
        pause["trigger"] = "pause"
        pause["jev"] = nil
        receive(m, pause)
        var quiet = thinking("r10")
        quiet["jev"] = nil
        receive(m, quiet)
        XCTAssertEqual(m.feed.map(\.key), ["c2", "c1"], "a thinking with no jev made a pending card")

        m.onRecord = false
        receive(m, thinking("r12"))
        XCTAssertEqual(m.feed.map(\.key), ["c2", "c1"], "a gate off the record made a pending card")
        m.onRecord = true
        m.mode = .talk
        receive(m, thinking("r11"))
        XCTAssertEqual(m.feed.map(\.key), ["r11", "c2", "c1"], "a gate in talk mode (Spoken lines NEVER) made none")
    }

    // MARK: on a session's link, and on the phone's disk

    /// The pending card is never reported drawn and never kept: a relaunch shows the card that took its place, and no
    /// pending card for a request still waiting, nor for one the server tells of again.
    func testThePendingCardIsNeitherReportedNorKept() throws {
        let server = try FakeServer()
        defer { server.close() }
        server.acking = true
        var first: AppModel? = AppModel(config: config(server))
        let startID = try start(first!, on: server, as: "p-disk")
        send(server, startID, thinking("r10"))
        XCTAssertTrue(wait(5) { first!.card(for: "r10") != nil }, "no pending card from the server's thinking")
        first!.seen("r10")
        send(server, startID, card("q10", replaces: "r10", quick: true))
        XCTAssertTrue(wait(5) { first!.card(for: "q10") != nil })
        send(server, startID, thinking("r11"))
        XCTAssertTrue(wait(5) { first!.card(for: "r11") != nil })
        first!.seen("r11")
        settle(1)
        XCTAssertFalse(server.heard(startID).contains { $0.type == "rendered" && $0.id.hasPrefix("r") },
                       "a pending card was reported drawn")
        LocalSession.flushFeeds()
        let kept = LocalSession.feed(of: "p-disk").cards.compactMap { Self.field($0.msg, "id") }
        XCTAssertEqual(kept, ["q10"], "the pending card was kept on the phone")
        try kill(&first)

        let next = AppModel(config: config(server))
        next.launched()
        XCTAssertEqual(next.screen, .leftOpen)
        let before = server.hellos.count
        next.resumeLeftOpen()
        XCTAssertEqual(next.feed.map(\.key), ["q10"], "a pending card came back after the relaunch")
        XCTAssertTrue(wait(10) { server.hellos.count > before }, "RESUME never said hello")
        let hello = try XCTUnwrap(server.hellos.last)
        server.send(#"{"type":"resumed","session_id":"p-disk","next_sample":0}"#, to: hello)
        server.status(hello)
        XCTAssertTrue(wait(10) { next.link == .live })
        send(server, hello, thinking("r10"))
        settle(1)
        XCTAssertEqual(next.feed.map(\.key), ["q10"], "the server's thinking again showed a pending card already replaced")
        next.endSession()
        server.stop(hello)
        XCTAssertTrue(wait(10) { next.finishing.isEmpty }, "the session never finished")
    }

    /// (F2) A quick card's page asks no MORE while a writer's card may still take its place: the writer's card's page
    /// asks for its own, and the quick card's never goes. With no writer's card, the quick card's goes once its time is
    /// up.
    func testMoreOnAQuickCardWaitsForTheWritersCard() throws {
        let server = try FakeServer()
        defer { server.close() }
        server.acking = true
        let m = AppModel(config: config(server))
        let startID = try start(m, on: server, as: "p-more")
        func mores(_ id: String) -> Int { server.heard(startID).filter { $0.type == "more" && $0.id == id }.count }

        // (J4) A writer that looks things up runs to the research deadline, 20 s, and a 3 s stall.
        XCTAssertGreaterThanOrEqual(m.writerWithin, 23, "MORE waits less than a researching writer may take")
        receive(m, card("q1", quick: true))
        m.openPage("q1")
        settle(1)
        XCTAssertEqual(mores("q1"), 0, "the quick card's MORE went while the writer's card may come")
        if case .coming? = m.mores["q1"] {} else { XCTFail("MORE does not show as coming meanwhile") }
        receive(m, card("w1", replaces: "q1", text: Self.written))
        XCTAssertEqual(m.page, "w1")
        XCTAssertTrue(wait(10) { mores("w1") > 0 }, "the writer's card's page asked no MORE")
        XCTAssertEqual(mores("q1"), 0, "the quick card's MORE went after all")
        m.closePage()

        m.writerWithin = 1
        receive(m, card("q2", quick: true))
        m.openPage("q2")
        settle(0.5)
        XCTAssertEqual(mores("q2"), 0)
        XCTAssertTrue(wait(5) { mores("q2") > 0 }, "the quick card's MORE never went once the writer's time was up")
        m.closePage()

        receive(m, card("c3"))
        m.openPage("c3")
        XCTAssertTrue(wait(5) { mores("c3") > 0 }, "a card that is not quick waited for MORE")
        m.closePage()
        m.endSession()
        server.stop(startID)
        XCTAssertTrue(wait(10) { m.finishing.isEmpty }, "the session never finished")
    }

    // MARK: the review of a28a3f6: the first card that leaves the feed without his touch

    /// (J1) A new chat begun over a pending card goes in where the newest card was when its page opened, though the
    /// pending card went meanwhile: under a card that came later, which LATEST counts. Both ways it may go: its `done`,
    /// and the phone's own limit.
    func testANewChatOverAPendingCardGoesUnderACardThatCameLater() throws {
        let server = try FakeServer()
        defer { server.close() }
        server.acking = true
        let m = AppModel(config: config(server))
        let startID = try start(m, on: server, as: "p-chat")

        receive(m, card("c1"))
        receive(m, thinking("r5"))
        m.openPage("r5")
        XCTAssertEqual(m.page, AppModel.newChat)
        receive(m, done("r5", outcome: "pass"))
        receive(m, card("c2"))
        XCTAssertTrue(m.ask("Who wrote the tables?", on: nil))
        let y1 = try XCTUnwrap(m.page)
        XCTAssertEqual(m.feed.map(\.key), ["c2", y1, "c1"], "his chat went above a card that came later (its done)")
        XCTAssertEqual(m.missed, 1, "LATEST does not count the card above his chat")
        m.closePage()

        m.jumpToLatest()
        m.pendingFor = 0.3
        receive(m, thinking("r6"))
        m.openPage("r6")
        settle(0.6)
        XCTAssertNil(m.card(for: "r6"), "the pending card outlived its limit")
        receive(m, card("c3"))
        XCTAssertTrue(m.ask("And the datum?", on: nil))
        let y2 = try XCTUnwrap(m.page)
        XCTAssertEqual(m.feed.map(\.key), ["c3", y2, "c2", y1, "c1"],
                       "his chat went above a card that came later (the phone's limit)")
        XCTAssertEqual(m.missed, 1)
        m.closePage()

        // (J6) The quick card that takes the pending card's place came after the page opened: it stays above his
        // chat, and LATEST counts it.
        m.jumpToLatest()
        m.pendingFor = 30
        receive(m, thinking("r7"))
        m.openPage("r7")
        receive(m, card("q7", replaces: "r7", quick: true))
        XCTAssertTrue(m.ask("Who measured it?", on: nil))
        let y3 = try XCTUnwrap(m.page)
        XCTAssertEqual(Array(m.feed.map(\.key).prefix(3)), ["q7", y3, "c3"],
                       "his chat went above the card in the pending card's place")
        XCTAssertEqual(m.missed, 1, "LATEST does not count the card in the pending card's place")
        m.closePage()
        m.endSession()
        server.stop(startID)
        XCTAssertTrue(wait(10) { m.finishing.isEmpty }, "the session never finished")
    }

    /// (J2) A pending card that leaves by itself takes no drag or fling from him: while he drags or the feed still
    /// moves from his fling, the feed leaves his scroll alone (and his touch, still by hand, names the card on screen at
    /// its rest). At rest it is put on the card the model chose, as for a card he closed, which never counts as gone by
    /// itself.
    func testAPendingCardThatLeavesByItselfLeavesHisScrollAlone() throws {
        let m = model()
        receive(m, card("c1"))
        receive(m, card("c2"))
        receive(m, thinking("r5"))
        receive(m, done("r5", outcome: "pass"))
        XCTAssertTrue(m.leftByItself("r5"))
        for phase in [ScrollPhase.interacting, .decelerating] {
            XCTAssertTrue(FeedView.keepsHisScroll(gone: ["r5"], phase: phase, byItself: m.leftByItself),
                          "the pending card that went took the feed from him, \(phase)")
        }
        // a finger resting (`tracking`) is no move of his: the feed re-aims at once, or nothing would put the card in
        // view back when he lifts it (Merge, reverting J7)
        for phase in [ScrollPhase.idle, .animating, .tracking] {
            XCTAssertFalse(FeedView.keepsHisScroll(gone: ["r5"], phase: phase, byItself: m.leftByItself),
                           "the feed was left without its anchor, \(phase)")
        }
        m.feedMovedAt = nil
        m.close("c2")
        XCTAssertFalse(m.leftByItself("c2"), "a card he closed counts as gone by itself")
        XCTAssertFalse(FeedView.keepsHisScroll(gone: ["c2"], phase: .interacting, byItself: m.leftByItself),
                       "the feed stayed off the card the model chose after his ✕")
    }

    /// (J5) A pending card takes off LATEST only what it added to it. One that came into view was never counted: when
    /// its gate comes to nothing, a card that came while he was moved back is still counted. One that came while he
    /// was back is counted and takes itself off. One counted and then seen at LATEST adds nothing to take off.
    func testAPendingCardThatGoesTakesOffLatestOnlyWhatItAddedToIt() throws {
        let m = model()
        receive(m, card("c1"))
        receive(m, card("c2"))
        receive(m, thinking("r5"))
        XCTAssertEqual(m.surfaced, "r5")
        XCTAssertEqual(m.missed, 0)
        m.feedMovedAt = nil
        m.feedRested("c1")
        receive(m, card("c4"))
        XCTAssertEqual(m.missed, 1)
        receive(m, done("r5", outcome: "pass"))
        XCTAssertEqual(m.feed.map(\.key), ["c4", "c2", "c1"])
        XCTAssertEqual(m.missed, 1, "the pending card that came into view took c4 off LATEST")

        receive(m, thinking("r6"))
        XCTAssertEqual(m.missed, 2, "a pending card that came while he was back was not counted")
        receive(m, done("r6", outcome: "pass"))
        XCTAssertEqual(m.missed, 1, "a counted pending card that went stayed on LATEST")

        receive(m, thinking("r7"))
        m.jumpToLatest()
        XCTAssertEqual(m.surfaced, "r7")
        XCTAssertEqual(m.missed, 0)
        m.feedMovedAt = nil
        m.feedRested("c4")
        receive(m, card("c5"))
        XCTAssertEqual(m.missed, 1)
        receive(m, done("r7", outcome: "pass"))
        XCTAssertEqual(m.missed, 1, "a pending card seen at LATEST took c5 off it when it went")
    }

    /// (J3) Off the record, no card waits: going off the record, by his key or by the gate, takes every pending card
    /// away at once, with no word from the server.
    func testOffTheRecordEveryPendingCardGoesAtOnce() throws {
        let m = model()
        receive(m, card("c1"))
        receive(m, thinking("r5"))
        XCTAssertEqual(m.feed.map(\.key), ["r5", "c1"])
        m.toggleRecord()
        XCTAssertFalse(m.onRecord)
        XCTAssertEqual(m.feed.map(\.key), ["c1"], "off the record by his key, the pending card stayed")
        XCTAssertEqual(m.surfaced, "c1")
        m.toggleRecord()
        receive(m, thinking("r6"))
        XCTAssertEqual(m.feed.map(\.key), ["r6", "c1"])
        m.gateChanged(on: false)
        XCTAssertEqual(m.feed.map(\.key), ["c1"], "off the record by the gate, the pending card stayed")
    }

    // MARK: the feed on screen

    /// The real feed view: the pending card is a one-line card's height, so the one-line quick card in its place moves
    /// nothing under it (sampled every few milliseconds for a second); a three-line writer's card grows downward, its
    /// top where the pending card's was.
    func testThePendingCardIsAOneLineCardsHeightAndNothingMoves() throws {
        let m = model(still: false)
        let (window, frames) = host(m)
        defer { window.isHidden = true }
        receive(m, card("c1", text: "The tables are old."))
        settle(0.8)
        receive(m, thinking("r1"))
        settle(0.8)
        let pending = try XCTUnwrap(frames.cards["r1"], "the pending card was not drawn")
        let under = try XCTUnwrap(frames.cards["c1"]).minY

        receive(m, card("q1", replaces: "r1", text: "The tables are old.", quick: true))
        let moved = watch(1) { frames.cards["c1"]?.minY ?? -1 }
        XCTAssertEqual(moved.min, under, accuracy: 0.5, "the quick card moved the card under it (\(moved))")
        XCTAssertEqual(moved.max, under, accuracy: 0.5, "the quick card moved the card under it (\(moved))")
        let quick = try XCTUnwrap(frames.cards["q1"], "the quick card was not drawn")
        XCTAssertEqual(quick.height, pending.height, accuracy: 0.5, "the pending card is not a one-line card's height")
        XCTAssertEqual(quick.minY, pending.minY, accuracy: 0.5)

        receive(m, card("w1", replaces: "q1", text: Self.written))
        settle(0.8)
        let writer = try XCTUnwrap(frames.cards["w1"], "the writer's card was not drawn")
        XCTAssertEqual(writer.minY, pending.minY, accuracy: 0.5, "the writer's card did not grow downward")
        XCTAssertGreaterThan(writer.height, pending.height + 40, "the control failed: the writer's card is not taller")
    }

    /// The keeper's five screens, whole (1206 x 2622), with made-up data, to `/tmp/familiar-shots/pending-*.png` on the
    /// machine running the simulator. Each scene is played on the live screen after it is drawn, as a session plays it,
    /// so the feed follows the card in view (a position set before it is drawn is not honoured in a hostless render).
    /// Stills cannot show the mark moving or the replace: the probes above assert those.
    func testThePendingCardScreens() throws {
        func day(_ m: AppModel) {
            receive(m, ["type": "card", "id": "c1", "kind": "fact", "emitted_at": Clock.stamp(Date().addingTimeInterval(-900)),
                        "text": "The harbour office reprinted the tide tables in March, after the 1998 survey was retired."])
            receive(m, ["type": "card", "id": "c2", "kind": "question", "emitted_at": Clock.stamp(Date().addingTimeInterval(-420)),
                        "text": "Who checked the summer's readings against the new datum?"])
        }
        let quick = card("q3", replaces: "r3", text: "The tables are old.", quick: true)
        var shots: [Data] = []
        shots.append(try shoot("pending-a-waiting") { m in day(m); receive(m, thinking("r3")) })
        shots.append(try shoot("pending-b-quick-one-line") { m in day(m); receive(m, thinking("r3")); receive(m, quick) })
        shots.append(try shoot("pending-c-writer-three-lines") { m in
            day(m); receive(m, thinking("r3")); receive(m, quick)
            receive(m, card("w3", replaces: "q3", text: "The tables came from the 1998 survey; the office replaced it in March."))
        })
        shots.append(try shoot("pending-d-came-to-nothing") { m in
            day(m); receive(m, thinking("r3")); receive(m, done("r3", outcome: "pass"))
        })
        shots.append(try shoot("pending-e-moved-back") { m in
            day(m); m.feedRested("c1"); receive(m, thinking("r3"))
            XCTAssertEqual(m.missed, 1)
        })
        XCTAssertEqual(Set(shots).count, shots.count, "two of the screens came out the same")
    }

    // MARK: helpers

    private static let written = "The tide tables were printed from the 1998 survey, which the harbour office "
        + "replaced in March; the summer's errors came from the old datum, about a foot at the spring tides."

    private func card(_ id: String, replaces: String? = nil, text: String = "The tables are old, I think.",
                      quick: Bool = false) -> [String: Any] {
        var msg: [String: Any] = ["type": "card", "id": id, "kind": "fact", "text": text, "emitted_at": Clock.stamp()]
        if let replaces { msg["replaces"] = replaces }
        if quick { msg["quick"] = true }
        return msg
    }

    /// A gate request's `thinking`: Jev thought a question went unanswered.
    private func thinking(_ id: String) -> [String: Any] {
        ["type": "listener", "id": id, "state": "thinking", "trigger": "gate", "at": Clock.stamp(),
         "jev": ["moment": ["nothing": 0.08, "unsure_fact": 0.21, "open_question": 0.62, "invites_question": 0.02,
                            "worth_keeping": 0.05, "asked_assistant": 0.02],
                 "worth_a_glance": 0.81]]
    }

    private func done(_ id: String, outcome: String = "card") -> [String: Any] {
        ["type": "listener", "id": id, "state": "done", "at": Clock.stamp(), "outcome": outcome, "held": NSNull(),
         "reason": NSNull(), "card_id": NSNull(), "proposal_id": NSNull(), "calls": [], "spend_usd": 0.01]
    }

    private func model(still: Bool = true) -> AppModel {
        var config = LaunchConfig()
        config.still = still
        config.silentSpeech = true
        config.words = .off
        config.cards = Settings.Cards.vertical.rawValue
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let model = AppModel(config: config)
        model.link = .live
        return model
    }

    private func config(_ server: FakeServer) -> LaunchConfig {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
        config.cards = Settings.Cards.vertical.rawValue
        config.server = server.url
        config.input = .file(room)
        return config
    }

    @discardableResult
    private func start(_ m: AppModel, on server: FakeServer, as id: String) throws -> String {
        let before = server.hellos.count
        m.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count > before }, "\(id) never reached the server")
        let startID = try XCTUnwrap(server.hellos.last)
        server.name(startID, as: id)
        server.status(startID)
        XCTAssertTrue(wait(10) { m.sessionID == id && m.link == .live }, "\(id) was never named and live")
        return startID
    }

    private func send(_ server: FakeServer, _ startID: String, _ message: [String: Any]) {
        let data = try! JSONSerialization.data(withJSONObject: message)
        server.send(String(decoding: data, as: UTF8.self), to: startID)
    }

    private func receive(_ model: AppModel, _ message: [String: Any]) {
        model.received(try! JSONSerialization.data(withJSONObject: message))
    }

    private static func field(_ json: String, _ key: String) -> String? {
        ((try? JSONSerialization.jsonObject(with: Data(json.utf8))) as? [String: Any])?[key] as? String
    }

    /// The feed view alone, as the live screen's stage holds it, in a window of an iPhone 17 Pro's stage size.
    private func host(_ m: AppModel) -> (UIWindow, FeedFrames) {
        let frames = FeedFrames()
        let feed = FeedView(model: m, frames: frames).coordinateSpace(.named(FeedFrames.space))
        let controller = UIHostingController(rootView: AnyView(feed.preferredColorScheme(.dark)))
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 402, height: 620))
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        controller.view.layoutIfNeeded()
        settle(0.5)
        return (window, frames)
    }

    /// A live session's model as ScreenProbes makes one, with made-up data and no cards yet.
    private func live() -> AppModel {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
        config.cards = Settings.Cards.vertical.rawValue
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let model = AppModel(config: config)
        model.screen = .live
        model.link = .live
        model.capturing = true
        model.startedAt = Date().addingTimeInterval(-1200)
        model.sessionID = "2026-12-03T14-02-11"
        model.spend = 0.0123
        return model
    }

    /// The whole screen of an iPhone 17 Pro, 402 x 874 pt at 3x: the app as FamiliarApp.swift draws it on the live
    /// screen, inside its safe area (62 pt over it, 34 under), with `scene` played once it is drawn. The PNG's bytes.
    @discardableResult
    private func shoot(_ name: String, _ scene: (AppModel) -> Void) throws -> Data {
        let model = live()
        let size = CGSize(width: 402, height: 874)
        let root = ZStack {
            Theme.surface.ignoresSafeArea()
            LiveView(model: model)
        }
        .foregroundStyle(Theme.text)
        .monospacedDigit()
        .environment(\.still, true)
        .padding(.top, 62)
        .padding(.bottom, 34)
        .background(Theme.surface)
        let controller = UIHostingController(rootView: AnyView(root.preferredColorScheme(.dark)))
        controller.safeAreaRegions = []
        let window = UIWindow(frame: CGRect(origin: .zero, size: size))
        window.overrideUserInterfaceStyle = .dark
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        settle(0.6)
        scene(model)
        settle(0.8)
        controller.view.layoutIfNeeded()
        let format = UIGraphicsImageRendererFormat()
        format.scale = 3
        let image = UIGraphicsImageRenderer(bounds: window.bounds, format: format).image { context in
            UIColor(Theme.surface).setFill()
            context.fill(window.bounds)
            controller.view.layer.render(in: context.cgContext)
        }
        window.isHidden = true
        let data = try XCTUnwrap(image.pngData())
        XCTAssertEqual(image.size.width * image.scale, 1206)
        let out = URL(fileURLWithPath: "/tmp/familiar-shots")
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        try data.write(to: out.appendingPathComponent("\(name).png"))
        return data
    }

    /// The least and most of `sample` over `seconds`, taken every few milliseconds while the main loop runs.
    private func watch(_ seconds: Double, _ sample: () -> CGFloat) -> (min: CGFloat, max: CGFloat) {
        var low = CGFloat.infinity, high = -CGFloat.infinity
        let end = Date().addingTimeInterval(seconds)
        repeat {
            let value = sample()
            low = min(low, value)
            high = max(high, value)
            RunLoop.current.run(until: Date().addingTimeInterval(0.005))
        } while Date() < end
        return (low, high)
    }

    private func kill(_ model: inout AppModel?) throws {
        weak var gone = model
        model = nil
        XCTAssertTrue(wait(5) { gone == nil }, "the killed model stayed in memory")
    }

    private func wait(_ seconds: Double, _ condition: () -> Bool) -> Bool {
        let end = Date().addingTimeInterval(seconds)
        while Date() < end {
            if condition() { return true }
            RunLoop.current.run(until: Date().addingTimeInterval(0.05))
        }
        return condition()
    }

    private func settle(_ seconds: Double) {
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
