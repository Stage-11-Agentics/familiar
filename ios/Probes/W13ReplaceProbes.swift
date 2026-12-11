import AVFoundation
import SwiftUI
import UIKit
import XCTest

/// (w13) Card Replace: with Jev the quick card shows first and the writer's card follows with `replaces` = the quick
/// card's id (PROTOCOL.md, `card`). The new card takes the old one's place in place: the same place in the feed, no
/// second card, the feed still (measured on the real feed view), the old card's page showing the new card, his rating,
/// conversation and draft carried over, a rating on either id answered; only the new card kept on the phone, and the
/// old one the server sends again dropped, after a relaunch too. A `replaces` naming an unknown id adds the card as any
/// card comes.
@MainActor
final class W13ReplaceProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w13-replace-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 30)
    }

    override func tearDown() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    // MARK: the model

    /// The quick card in view, then its replacement: one card, at the same index, the new text, still in view; nothing
    /// counted on LATEST, and for 0.8 s a tap aimed at the old card lands on nothing. Moved back, a replacement above
    /// the card in view leaves the card in view and LATEST's count as they were, and its new words are unread. The
    /// server's repeats of either card add nothing.
    func testTheWritersCardTakesTheQuickCardsPlaceInPlace() throws {
        let m = model()
        receive(m, quick("c1", "The tide tables were wrong all summer."))
        receive(m, quick("q2"))
        XCTAssertEqual(m.feed.map(\.key), ["q2", "c1"])
        XCTAssertEqual(m.surfaced, "q2")
        let index = try XCTUnwrap(m.feed.firstIndex { $0.key == "q2" })
        m.feedMovedAt = nil

        receive(m, writer("w2", replaces: "q2"))
        XCTAssertEqual(m.cards.count, 2, "a second card")
        XCTAssertEqual(m.feed.map(\.key), ["w2", "c1"])
        XCTAssertEqual(m.feed.firstIndex { $0.key == "w2" }, index, "not in the quick card's place")
        XCTAssertEqual(m.card(for: "w2")?.text, Self.written)
        XCTAssertEqual(m.card(for: "w2")?.replaces, "q2")
        XCTAssertNil(m.card(for: "q2"))
        XCTAssertEqual(m.surfaced, "w2", "the card in view is not the new card")
        XCTAssertEqual(m.missed, 0, "a replacement counted as a new card")
        XCTAssertTrue(m.feedGuarded, "a tap aimed at the quick card may land on the writer's")

        // The server sends again what the phone has not reported drawn: neither card comes twice.
        receive(m, quick("q2"))
        receive(m, writer("w2", replaces: "q2"))
        XCTAssertEqual(m.feed.map(\.key), ["w2", "c1"], "a repeat added a card")

        // Moved back to c1, a quick card comes above it (LATEST counts it) and is replaced: nothing moves, the count
        // stays, and the new words are unread.
        m.feedRested("c1")
        receive(m, quick("q3"))
        XCTAssertEqual(m.missed, 1)
        m.markRead("q3")
        receive(m, writer("w3", replaces: "q3"))
        XCTAssertEqual(m.feed.map(\.key), ["w3", "w2", "c1"])
        XCTAssertEqual(m.surfaced, "c1", "the feed moved")
        XCTAssertEqual(m.missed, 1, "LATEST counted the replacement")
        XCTAssertEqual(m.card(for: "w3")?.read, false, "the new words show as read")
    }

    /// A `replaces` naming an id the session never showed adds the card as any card comes: at the newest end, in
    /// view; moved back, counted on LATEST.
    func testAReplacementNamingAnUnknownCardComesAsAnyCard() throws {
        let m = model()
        receive(m, quick("c1"))
        receive(m, writer("w9", replaces: "c404"))
        XCTAssertEqual(m.feed.map(\.key), ["w9", "c1"])
        XCTAssertEqual(m.surfaced, "w9")
        XCTAssertEqual(m.card(for: "w9")?.text, Self.written)
        XCTAssertNotNil(m.card(for: "c1"), "a card it does not name was taken out")
        m.feedRested("c1")
        receive(m, writer("w10", replaces: "c405"))
        XCTAssertEqual(m.feed.map(\.key), ["w10", "w9", "c1"])
        XCTAssertEqual(m.missed, 1)
        XCTAssertEqual(m.surfaced, "c1")
    }

    /// What he did to the quick card stays with the new one: a side waiting for its reason holds the new card back
    /// until his choice settles, then goes with the quick card's id (it was given to its words) and shows on the new
    /// card; a card he closed stays closed and UNDO brings back the new one; its page, conversation and draft are the
    /// new card's.
    func testWhatHeDidToTheQuickCardStaysWithTheNewOne() throws {
        let m = model()
        receive(m, quick("q1"))
        m.feedMovedAt = nil
        m.give(.like, on: "q1")
        XCTAssertEqual(m.sends["q1"]?.state, .choosing)
        receive(m, writer("w1", replaces: "q1"))
        XCTAssertEqual(m.sends["q1"]?.state, .choosing, "the new card cut off the side waiting for its reason")
        XCTAssertEqual(m.feed.map(\.key), ["q1"], "the new card showed while he chose")
        XCTAssertNil(m.sends["w1"])
        m.give(.excellent, on: "q1")
        XCTAssertEqual(m.feed.map(\.key), ["w1"], "the new card did not come once his choice settled")
        XCTAssertEqual(m.sends["w1"]?.state, .sending, "his reason did not go")
        XCTAssertEqual(m.sends["w1"]?.verdict, .excellent)
        XCTAssertEqual(m.sends["w1"]?.target, "q1", "the rating does not keep the id it went with")
        XCTAssertEqual(m.feedback["w1"], .excellent)
        XCTAssertNil(m.sends["q1"])
        XCTAssertTrue(m.feedbackLocked("w1"))

        receive(m, quick("q2"))
        m.feedMovedAt = nil
        m.close("q2")
        XCTAssertEqual(m.undo, "q2")
        receive(m, writer("w2", replaces: "q2"))
        XCTAssertFalse(m.feed.contains { $0.key == "w2" }, "the card he closed came back")
        XCTAssertEqual(m.undo, "w2")
        m.undoClose()
        XCTAssertEqual(m.feed.first?.key, "w2")
        XCTAssertEqual(m.surfaced, "w2")

        receive(m, quick("q3"))
        m.feedMovedAt = nil
        m.openPage("q3")
        m.drafts["q3"] = "Who wrote the"
        m.threads["q3"] = ChatThread(messages: [ChatMessage(id: "ref1", role: .you, text: "Where is it from?", at: Date())])
        m.asked["ref1"] = "q3"
        receive(m, writer("w3", replaces: "q3"))
        XCTAssertEqual(m.page, "w3", "the page is not the new card's")
        XCTAssertEqual(m.pageCard?.text, Self.written)
        XCTAssertEqual(m.drafts["w3"], "Who wrote the")
        XCTAssertEqual(m.threads["w3"]?.messages.map(\.text), ["Where is it from?"])
        XCTAssertEqual(m.asked["ref1"], "w3")
        XCTAssertEqual(m.card(for: "w3")?.read, true, "read on its open page")
        XCTAssertNil(m.threads["q3"])
        XCTAssertEqual(m.cards.count, 3)
    }

    /// Rule 8 after a replacement: for 0.8 s a tap rates nothing, whichever card was replaced: the card in view, one
    /// lower in the feed (the cards below it moved), or the card whose page is open (its words changed). After it, a
    /// tap rates.
    func testATapJustAfterAReplacementRatesNothing() throws {
        let m = model()
        for id in ["c1", "q2", "q3"] { receive(m, quick(id)) }
        XCTAssertEqual(m.surfaced, "q3")
        m.feedMovedAt = nil
        receive(m, writer("w3", replaces: "q3"))
        m.give(.like, on: "w3")
        XCTAssertNil(m.sends["w3"], "a tap just after the card in view was replaced rated it")

        settle(AppModel.feedGuard + 0.1)
        receive(m, writer("w2", replaces: "q2"))
        XCTAssertEqual(m.surfaced, "w3")
        m.give(.like, on: "c1")
        XCTAssertNil(m.sends["c1"], "a tap just after a card above it was replaced rated it")
        settle(AppModel.feedGuard + 0.1)
        m.give(.like, on: "c1")
        XCTAssertEqual(m.sends["c1"]?.state, .choosing, "a tap after the guard rated nothing")

        receive(m, quick("q4"))
        settle(AppModel.feedGuard + 0.1)
        m.openPage("q4")
        receive(m, writer("w4", replaces: "q4"))
        XCTAssertEqual(m.page, "w4")
        m.give(.like, on: "w4")
        XCTAssertNil(m.sends["w4"], "a tap on the page just after its card was replaced rated it")
        settle(AppModel.feedGuard + 0.1)
        m.give(.like, on: "w4")
        XCTAssertEqual(m.sends["w4"]?.state, .choosing, "a tap on the page after the guard rated nothing")
    }

    /// (0.8 (5)) A card replaced lower in the feed while he chooses a reason for the card in view: his reason still goes
    /// (that card did not move; rule 8 holds the others).
    func testAReasonForTheCardInViewGoesWhenACardLowerIsReplaced() throws {
        let m = model()
        receive(m, quick("qA"))
        receive(m, quick("qB"))
        XCTAssertEqual(m.surfaced, "qB")
        m.feedMovedAt = nil
        m.give(.like, on: "qB")
        receive(m, writer("wA", replaces: "qA"))
        XCTAssertEqual(m.feed.map(\.key), ["qB", "wA"])
        XCTAssertTrue(m.feedGuarded, "the control failed: the replacement lower set no guard")
        m.give(.excellent, on: "qB")
        XCTAssertEqual(m.sends["qB"]?.state, .sending, "his reason for the card in view was dropped")
        XCTAssertEqual(m.sends["qB"]?.verdict, .excellent)
        m.give(.like, on: "wA")
        XCTAssertNil(m.sends["wA"], "rule 8 no longer guards the other cards")
    }

    /// (0.8 (5), RF1 from the Merge Captain's review of 1a17b86, Astra and Fable) Rule 8 guards every key of a card the
    /// feed just moved, a reason for its waiting side included: under a card replaced by one of another height, a
    /// card replaced over the card in view (the feed may hold the card in view and move the others), a card arriving
    /// at the top, a spoken line. A card the move left where it was takes every key: the card in view, over a card
    /// replaced lower, takes the other side too (Fable 2).
    func testAReasonInsideTheGuardRatesNothingWhenItsCardMoved() throws {
        // Under a card replaced: LIKE on c1, his tap for the next card lands on c1's reasons.
        let m = model()
        receive(m, quick("c1"))
        receive(m, quick("q2"))
        m.feedMovedAt = nil
        m.give(.like, on: "c1")
        receive(m, writer("w2", replaces: "q2"))
        XCTAssertTrue(m.feedGuarded)
        m.give(.excellent, on: "c1")
        XCTAssertEqual(m.sends["c1"]?.state, .choosing, "a reason rated a card the replacement over it just moved")
        XCTAssertEqual(m.feedback["c1"], .like)
        m.give(.dislike, on: "c1")
        XCTAssertEqual(m.feedback["c1"], .like, "a side rated a card the replacement over it just moved")

        // Moved back to c1, the card over it replaced.
        let back = model()
        receive(back, quick("c1"))
        receive(back, quick("q2"))
        back.feedRested("c1")
        back.feedMovedAt = nil
        back.give(.like, on: "c1")
        receive(back, writer("w2", replaces: "q2"))
        XCTAssertTrue(back.feedGuarded, "the control failed: the replacement set no guard")
        back.give(.excellent, on: "c1")
        XCTAssertEqual(back.sends["c1"]?.state, .choosing, "a reason rated the card in view under a replaced card")

        // A card arriving while the card waiting for its reason is not the one in view.
        let n = model()
        receive(n, quick("c1"))
        receive(n, quick("c2"))
        n.feedMovedAt = nil
        n.give(.like, on: "c1")
        receive(n, quick("c3"))
        XCTAssertEqual(n.surfaced, "c3")
        n.give(.excellent, on: "c1")
        XCTAssertEqual(n.sends["c1"]?.state, .choosing, "a reason rated a card the arrival just moved")

        // The card in view, over a card replaced lower: it did not move, so he may change his side.
        let still = model()
        receive(still, quick("qA"))
        receive(still, quick("qB"))
        still.feedMovedAt = nil
        still.give(.like, on: "qB")
        receive(still, writer("wA", replaces: "qA"))
        XCTAssertTrue(still.feedGuarded, "the control failed: the replacement lower set no guard")
        still.give(.dislike, on: "qB")
        XCTAssertEqual(still.feedback["qB"], .dislike, "his other side for the card in view was dropped")
        XCTAssertEqual(still.sends["qB"]?.state, .choosing)
    }

    /// (0.8 (5), RF2 from the Merge Captain's verification of 189f6df) A second move inside the guard never frees a
    /// card the first one moved: the guard keeps only the cards both moves left where they were.
    func testASecondMoveInsideTheGuardFreesNoCardTheFirstMoved() throws {
        // A: a card arrives (every card moved), then a card under it is replaced 0.3 s later.
        let a = model()
        receive(a, quick("c6"))
        receive(a, quick("q7"))
        a.feedMovedAt = nil
        receive(a, quick("c8"))
        settle(0.3)
        receive(a, writer("w7", replaces: "q7"))
        a.give(.like, on: "c8")
        XCTAssertNil(a.sends["c8"], "the card that had just arrived took a tap after a replacement under it")
        settle(AppModel.feedGuard + 0.1)
        a.give(.like, on: "c8")
        XCTAssertEqual(a.sends["c8"]?.state, .choosing, "the control failed: a tap after the guard rated nothing")

        // B: moved back to c7, the card over it replaced (every card moved), then a card under it replaced 0.3 s later.
        let b = model()
        for id in ["q6", "c7", "c8", "q9"] { receive(b, quick(id)) }
        b.feedRested("c7")
        b.feedMovedAt = nil
        receive(b, writer("w9", replaces: "q9"))
        settle(0.3)
        receive(b, writer("w6", replaces: "q6"))
        for id in ["c7", "c8", "w9"] {
            b.give(.like, on: id)
            XCTAssertNil(b.sends[id], "\(id), which the first replacement moved, took a tap after the second")
        }

        // Both moves left the card in view where it was: it takes his other side.
        let still = model()
        for id in ["qA", "qB", "qC"] { receive(still, quick(id)) }
        still.feedMovedAt = nil
        still.give(.like, on: "qC")
        receive(still, writer("wB", replaces: "qB"))
        settle(0.3)
        receive(still, writer("wA", replaces: "qA"))
        still.give(.dislike, on: "qC")
        XCTAssertEqual(still.feedback["qC"], .dislike, "two replacements under the card in view guarded it")
    }

    /// (RF1, Astra) A spoken line always comes into view, even over a card waiting for its reason: every card moved, so
    /// his reason tap inside the guard rates nothing.
    func testAReasonInsideTheGuardRatesNothingWhenASpokenLineMovedItsCard() throws {
        let server = try FakeServer()
        defer { server.close() }
        server.acking = true
        let m = AppModel(config: config(server))
        let startID = try start(m, on: server, as: "r-spoken")
        receive(m, quick("c1"))
        m.feedMovedAt = nil
        m.give(.like, on: "c1")
        receive(m, ["type": "speak", "id": "s1", "text": "The tables are from 1998."])
        XCTAssertEqual(m.surfaced, "s1", "the control failed: the spoken line did not come into view")
        XCTAssertTrue(m.feedGuarded)
        m.give(.excellent, on: "c1")
        XCTAssertEqual(m.sends["c1"]?.state, .choosing, "a reason rated a card the spoken line just moved")
        m.endSession()
        server.stop(startID)
        XCTAssertTrue(wait(10) { m.finishing.isEmpty }, "the session never finished")
    }

    /// (0.8 (5)) A tap that names a card another has taken the place of (drawn a frame late) rates nothing, in the feed
    /// and on its page. A second card naming the card held while he chooses takes its place in the end, and the one it
    /// passed over never shows, nor does a repeat of it.
    func testATapOnAReplacedCardRatesNothingAndTheNewestReplacementStands() throws {
        let m = model()
        receive(m, quick("q1"))
        receive(m, writer("w1", replaces: "q1"))
        settle(AppModel.feedGuard + 0.1)
        m.give(.excellent, on: "q1")
        XCTAssertNil(m.feedback["q1"], "a tap on the replaced card rated it")
        XCTAssertNil(m.sends["q1"])
        XCTAssertNil(m.sends["w1"], "a tap on the replaced card rated the new one")

        receive(m, quick("q2"))
        settle(AppModel.feedGuard + 0.1)
        m.openPage("q2")
        receive(m, writer("w2", replaces: "q2"))
        settle(AppModel.feedGuard + 0.1)
        m.give(.excellent, on: "q2")
        XCTAssertNil(m.feedback["q2"], "a tap on the page's replaced card rated it")
        XCTAssertNil(m.sends["w2"])
        m.closePage()

        receive(m, quick("q3"))
        m.feedMovedAt = nil
        m.give(.like, on: "q3")
        receive(m, writer("w3", replaces: "q3"))
        var second = writer("x3", replaces: "q3")
        second["text"] = "A second writer's words for the same moment."
        receive(m, second)
        receive(m, writer("w3", replaces: "q3"))
        XCTAssertEqual(m.feed.first?.key, "q3", "a card showed while he chose")
        m.give(.excellent, on: "q3")
        XCTAssertEqual(m.feed.map(\.key), ["x3", "w2", "w1"], "the newest card naming it did not take its place, once")
        XCTAssertEqual(m.sends["x3"]?.verdict, .excellent)
        receive(m, writer("w3", replaces: "q3"))
        XCTAssertEqual(m.feed.map(\.key), ["x3", "w2", "w1"], "a repeat of the card passed over showed")
    }

    // MARK: on a session's link, and on the phone's disk

    /// A side waiting for its reason holds the writer's card back: nothing is sent and the quick card stays, a repeat
    /// of the writer's card too. When his choice settles (a reason, a second tap on the side, the side's own wait, End)
    /// the one rating goes with the quick card's id and the writer's card takes its place, once.
    func testARatingWaitingForItsReasonHoldsTheReplacementUntilItSettles() throws {
        let server = try FakeServer()
        defer { server.close() }
        server.acking = true
        var config = config(server)
        config.sendPause = 1
        let m = AppModel(config: config)
        let startID = try start(m, on: server, as: "r-hold")
        func reacts(_ id: String) -> [FakeServer.Heard] {
            server.heard(startID).filter { $0.type == "react" && $0.id == id }
        }

        receive(m, quick("c1"))
        receive(m, quick("q1"))
        m.feedMovedAt = nil
        m.give(.like, on: "q1")
        receive(m, writer("w1", replaces: "q1"))
        receive(m, writer("w1", replaces: "q1"))
        XCTAssertEqual(m.sends["q1"]?.state, .choosing, "the writer's card cut off the side waiting for its reason")
        XCTAssertEqual(m.feed.map(\.key), ["q1", "c1"], "the writer's card showed while he chose")
        settle(0.5)
        XCTAssertTrue(server.heard(startID).filter { $0.type == "react" }.isEmpty, "a rating went before his reason")
        m.give(.excellent, on: "q1")
        XCTAssertTrue(wait(10) { !reacts("q1").isEmpty }, "his reason never went with the quick card's id")
        XCTAssertEqual(Set(reacts("q1").map(\.verdict)), ["excellent"])
        XCTAssertEqual(Set(reacts("q1").map(\.ref)).count, 1, "more than one rating went")
        XCTAssertTrue(reacts("w1").isEmpty, "a rating went with the writer's card's id")
        XCTAssertEqual(m.feed.map(\.key), ["w1", "c1"], "the writer's card is not in the quick card's place, once")
        XCTAssertEqual(m.sends["w1"]?.verdict, .excellent)

        receive(m, quick("q2"))
        m.feedMovedAt = nil
        m.give(.dislike, on: "q2")
        receive(m, writer("w2", replaces: "q2"))
        XCTAssertEqual(m.feed.first?.key, "q2", "the writer's card showed while he chose")
        m.give(.dislike, on: "q2")
        XCTAssertEqual(m.feed.map(\.key), ["w2", "w1", "c1"], "a second tap on the side did not bring the writer's card")
        XCTAssertTrue(wait(10) { reacts("q2").map(\.verdict) == ["dislike"] }, "the side did not go with the quick id")

        receive(m, quick("q3"))
        m.feedMovedAt = nil
        m.give(.like, on: "q3")
        receive(m, writer("w3", replaces: "q3"))
        XCTAssertEqual(m.feed.first?.key, "q3", "the writer's card showed while he chose")
        XCTAssertTrue(wait(5) { m.feed.first?.key == "w3" }, "the side's own wait did not bring the writer's card")
        XCTAssertTrue(wait(10) { reacts("q3").map(\.verdict) == ["like"] }, "the side did not go with the quick id")

        receive(m, quick("q4"))
        m.feedMovedAt = nil
        m.give(.like, on: "q4")
        receive(m, writer("w4", replaces: "q4"))
        m.endSession()
        XCTAssertTrue(wait(10) { reacts("q4").map(\.verdict) == ["like"] }, "at End the side did not go with the quick id")
        LocalSession.flushFeeds()
        XCTAssertEqual(LocalSession.feed(of: "r-hold").cards.compactMap { Self.field($0.msg, "id") },
                       ["c1", "w1", "w2", "w3", "w4"], "the session's cards were not kept with each writer's card once")
        server.stop(startID)
        XCTAssertTrue(wait(10) { m.finishing.isEmpty }, "the session never finished")
    }

    /// A rating on its way when the writer's card took the quick card's place goes again after a relaunch with the
    /// quick card's id, its ref and its verdict: on RESUME, and from the ended session's own finish on END.
    func testARatingOnItsWayGoesAgainWithTheQuickCardsIdAfterARelaunch() throws {
        for resuming in [true, false] {
            let way = resuming ? "RESUME" : "END"
            let server = try FakeServer()
            defer { server.close() }
            server.acking = true
            let session = resuming ? "r-again-resume" : "r-again-end"
            var first: AppModel? = AppModel(config: config(server))
            let startID = try start(first!, on: server, as: session)
            receive(first!, quick("q1"))
            first!.feedMovedAt = nil
            first!.give(.miss, on: "q1")
            let ref = try XCTUnwrap(first!.sends["q1"]?.ref)
            XCTAssertTrue(wait(10) { server.heard(startID).contains { $0.type == "react" && $0.ref == ref } },
                          "the rating never went")
            receive(first!, writer("w1", replaces: "q1"))
            XCTAssertEqual(first!.sends["w1"]?.state, .sending)
            LocalSession.flushFeeds()
            try kill(&first)

            let next = AppModel(config: config(server))
            next.launched()
            XCTAssertEqual(next.screen, .leftOpen, "the relaunch did not show the session left open")
            let before = server.hellos.count
            if resuming { next.resumeLeftOpen() } else { next.endLeftOpen() }
            XCTAssertTrue(wait(10) { server.hellos.count > before }, "\(way) never said hello")
            let hello = try XCTUnwrap(server.hellos.last)
            server.send(#"{"type":"resumed","session_id":"\#(session)","next_sample":0}"#, to: hello)
            server.status(hello)
            XCTAssertTrue(wait(10) { server.heard(hello).contains { $0.type == "react" } }, "\(way): it never went again")
            let again = server.heard(hello).filter { $0.type == "react" }
            XCTAssertEqual(Set(again.map(\.id)), ["q1"], "\(way): it went again with another card's id")
            XCTAssertEqual(Set(again.map(\.ref)), [ref], "\(way): it went again with another ref")
            XCTAssertEqual(Set(again.map(\.verdict)), ["miss"], "\(way): it went again with another verdict")
            if resuming {
                XCTAssertEqual(next.sends["w1"]?.target, "q1")
                next.endSession()
            }
            server.stop(hello)
            XCTAssertTrue(wait(10) { next.finishing.isEmpty }, "\(way): the session never finished")
        }
    }

    /// On a live link: a rating sent with the quick card's id is answered by an event naming that id, and shows sent
    /// on the new card; a question asked on the quick card's page is answered in the new card's conversation; the page
    /// asks MORE for the new card and reports it drawn; a rating given after goes with the new card's id.
    func testRatingsQuestionsAndMoreFollowTheNewCard() throws {
        let server = try FakeServer()
        defer { server.close() }
        server.acking = true
        let m = AppModel(config: config(server))
        let startID = try start(m, on: server, as: "r-live")

        receive(m, quick("q1"))
        m.feedMovedAt = nil
        m.give(.excellent, on: "q1")
        let ref = try XCTUnwrap(m.sends["q1"]?.ref)
        XCTAssertTrue(wait(10) { server.heard(startID).contains { $0.type == "react" && $0.id == "q1" } },
                      "the rating never went with the quick card's id")
        receive(m, writer("w1", replaces: "q1"))
        XCTAssertEqual(m.sends["w1"]?.ref, ref)
        server.send(#"{"type":"event","id":"e1","kind":"react","at":"\#(Clock.stamp())","target_id":"q1","verdict":"excellent","via":"phone","ref":"\#(ref)"}"#,
                    to: startID)
        XCTAssertTrue(wait(5) { m.sends["w1"]?.state == .sent }, "the answer naming the quick card never showed")

        receive(m, quick("q2"))
        m.feedMovedAt = nil
        m.openPage("q2")
        XCTAssertTrue(wait(10) { server.heard(startID).contains { $0.type == "more" && $0.id == "q2" } },
                      "the quick card's page asked no MORE")
        XCTAssertTrue(m.ask("Where is the tide table from", on: "q2"))
        let asked = try XCTUnwrap(m.threads["q2"]?.waiting)
        receive(m, writer("w2", replaces: "q2"))
        XCTAssertEqual(m.page, "w2")
        XCTAssertEqual(m.threads["w2"]?.waiting, asked, "the question on its way did not follow the card")
        XCTAssertTrue(wait(10) { server.heard(startID).contains { $0.type == "more" && $0.id == "w2" } },
                      "the new card's page asked no MORE")
        XCTAssertTrue(wait(10) { server.heard(startID).contains { $0.type == "rendered" && $0.id == "w2" } },
                      "the new card on its page was not reported drawn")
        receive(m, ["type": "card", "id": "a1", "kind": "answer", "text": "From the harbour office.", "ref": asked,
                    "emitted_at": Clock.stamp()])
        XCTAssertEqual(m.threads["w2"]?.messages.map(\.text), ["Where is the tide table from", "From the harbour office."])
        XCTAssertNil(m.threads["w2"]?.waiting)
        receive(m, ["type": "more", "id": "q2", "text": "fake more: the quick card's words"])
        if case .here? = m.mores["w2"] { XCTFail("the quick card's MORE showed on the new card") }
        m.closePage()

        receive(m, quick("q3"))
        receive(m, writer("w3", replaces: "q3"))
        m.feedMovedAt = nil
        m.give(.useful, on: "w3")
        XCTAssertTrue(wait(10) { server.heard(startID).contains { $0.type == "react" && $0.id == "w3" } },
                      "a rating on the new card did not go with its id")
        XCTAssertEqual(m.cards.map(\.id), ["w1", "w2", "w3"])

        m.endSession()
        server.stop(startID)
        XCTAssertTrue(wait(10) { m.finishing.isEmpty }, "the session never finished")
    }

    /// Only the new card is kept on the phone, with what he did to it; a relaunch shows it once, and the server's
    /// repeats of the quick card and of the new one (held until reported drawn) add nothing.
    func testOnlyTheNewCardIsKeptAndARelaunchShowsItOnce() throws {
        let server = try FakeServer()
        defer { server.close() }
        server.acking = true
        var first: AppModel? = AppModel(config: config(server))
        try start(first!, on: server, as: "r-disk")
        receive(first!, quick("c1", "The tide tables were wrong all summer."))
        receive(first!, quick("q2"))
        first!.feedMovedAt = nil
        first!.give(.excellent, on: "q2")
        receive(first!, writer("w2", replaces: "q2"))
        XCTAssertEqual(first!.cards.map(\.id), ["c1", "w2"])
        LocalSession.flushFeeds()
        let kept = LocalSession.feed(of: "r-disk").cards
        XCTAssertEqual(kept.compactMap { Self.field($0.msg, "id") }, ["c1", "w2"], "the quick card was kept")
        XCTAssertEqual(kept.last.flatMap { Self.field($0.msg, "replaces") }, "q2")
        XCTAssertEqual(kept.last?.verdict, "excellent", "his rating was not kept with the new card")
        try kill(&first)

        let next = AppModel(config: config(server))
        next.launched()
        XCTAssertEqual(next.screen, .leftOpen, "the relaunch did not show the session left open")
        let before = server.hellos.count
        next.resumeLeftOpen()
        XCTAssertEqual(next.feed.map(\.key), ["w2", "c1"], "RESUME did not show the new card in its place")
        XCTAssertEqual(next.card(for: "w2")?.text, Self.written)
        XCTAssertEqual(next.feedback["w2"], .excellent)
        XCTAssertTrue(wait(10) { server.hellos.count > before }, "RESUME never said hello")
        let hello = try XCTUnwrap(server.hellos.last)
        server.send(#"{"type":"resumed","session_id":"r-disk","next_sample":0}"#, to: hello)
        server.status(hello)
        XCTAssertTrue(wait(10) { next.link == .live }, "the session never went live again")
        for message in [quick("q2"), writer("w2", replaces: "q2")] {
            let data = try JSONSerialization.data(withJSONObject: message)
            server.send(String(decoding: data, as: UTF8.self), to: hello)
        }
        settle(1)
        XCTAssertEqual(next.feed.map(\.key), ["w2", "c1"], "a repeat added a card after the relaunch")

        next.endSession()
        server.stop(hello)
        XCTAssertTrue(wait(10) { next.finishing.isEmpty }, "the session never finished")
    }

    // MARK: the feed on screen

    /// The real feed view, vertical: the card in view replaced by a longer one stays where it was (the scroll offset,
    /// sampled every few milliseconds for a second, does not move, and the new card's top is the old one's), at the
    /// newest end and moved back by hand to an older card.
    func testTheFeedDoesNotMoveWhenTheCardInViewIsReplaced() throws {
        let m = model(still: false, cards: .vertical)
        let (window, frames) = host(m)
        defer { window.isHidden = true }
        let scroll = try XCTUnwrap(scrollViews(in: window).first, "no scroll view")
        for id in ["c1", "c2", "q3"] {
            receive(m, quick(id))
            settle(0.8)
        }
        XCTAssertEqual(m.surfaced, "q3")
        let rest = try XCTUnwrap(frames.cards["q3"]).minY
        let offset = scroll.contentOffset.y

        receive(m, writer("w3", replaces: "q3"))
        let moved = watch(1) { scroll.contentOffset.y }
        XCTAssertEqual(moved.min, offset, accuracy: 0.5, "the feed moved (offset \(moved))")
        XCTAssertEqual(moved.max, offset, accuracy: 0.5, "the feed moved (offset \(moved))")
        XCTAssertEqual(try XCTUnwrap(frames.cards["w3"], "the new card was not drawn").minY, rest, accuracy: 0.5)
        XCTAssertGreaterThan(try XCTUnwrap(frames.cards["w3"]).height, try XCTUnwrap(frames.cards["c2"]).height,
                             "the control failed: the new card is no longer than the old one")

        // Moved back by hand to c2, which is then replaced.
        try scrollByHand(m, scroll, frames, to: "c2", rest: rest)
        XCTAssertEqual(m.surfaced, "c2")
        XCTAssertEqual(try XCTUnwrap(frames.cards["c2"]).minY, rest, accuracy: 0.5, "the move by hand did not rest on c2")
        let back = scroll.contentOffset.y
        receive(m, writer("w2", replaces: "c2"))
        let still = watch(1) { scroll.contentOffset.y }
        XCTAssertEqual(still.min, back, accuracy: 0.5, "the feed moved (offset \(still))")
        XCTAssertEqual(still.max, back, accuracy: 0.5, "the feed moved (offset \(still))")
        XCTAssertEqual(try XCTUnwrap(frames.cards["w2"], "the new card was not drawn").minY, rest, accuracy: 0.5)
        XCTAssertEqual(m.surfaced, "w2")
        XCTAssertEqual(m.feed.map(\.key), ["w3", "w2", "c1"])
    }

    /// (w13) Feed Anchor: moved back by hand, the card in view stays exactly at its rest (its top sampled every few
    /// milliseconds for a second after each change, 0 pt shift) while above it a card is added, replaced by a longer
    /// one, a long one added and replaced by a shorter one. Before the fix the first moved it down a whole card
    /// (+186 pt) and the second by the difference (+144 pt). LATEST counts the two added.
    func testACardAddedOrReplacedAboveTheCardInViewLeavesItWhereItIs() throws {
        let m = model(still: false, cards: .vertical)
        let (window, frames) = host(m)
        defer { window.isHidden = true }
        let scroll = try XCTUnwrap(scrollViews(in: window).first, "no scroll view")
        for id in ["c1", "c2", "c3"] {
            receive(m, quick(id))
            settle(0.8)
        }
        let rest = try XCTUnwrap(frames.cards["c3"]).minY
        try scrollByHand(m, scroll, frames, to: "c2", rest: rest)
        XCTAssertEqual(m.surfaced, "c2")
        XCTAssertEqual(try XCTUnwrap(frames.cards["c2"]).minY, rest, accuracy: 0.5, "the move by hand did not rest on c2")
        let short = "The tables are old."
        let steps: [(String, [String: Any])] = [
            ("a card added above", quick("q4")),
            ("a longer card in its place", writer("w4", replaces: "q4")),
            ("a long card added above", quick("q5", Self.written)),
            ("a shorter card in its place", writer("w5", replaces: "q5", short)),
        ]
        for (what, message) in steps {
            let before = scroll.contentOffset.y
            receive(m, message)
            let top = watch(1) { frames.cards["c2"]?.minY ?? -1 }
            XCTAssertEqual(top.min, rest, accuracy: 0.5, "\(what) moved the card in view (top \(top))")
            XCTAssertEqual(top.max, rest, accuracy: 0.5, "\(what) moved the card in view (top \(top))")
            // The control: the content above did change, and the feed moved by as much under the card.
            XCTAssertNotEqual(scroll.contentOffset.y, before, accuracy: 0.5, "\(what): the content above did not change")
        }
        XCTAssertEqual(m.feed.map(\.key), ["w5", "w4", "c3", "c2", "c1"])
        XCTAssertEqual(m.surfaced, "c2")
        XCTAssertEqual(m.missed, 2)
        XCTAssertLessThan(try XCTUnwrap(frames.cards["w5"]).height, try XCTUnwrap(frames.cards["w4"]).height,
                          "the control failed: the shorter card is not shorter")
    }

    /// (FA1 from the Merge Captain's review of 243743c, Fable and Astra) The anchor is only ever the card in view's:
    /// on c2, up to the listening page, CHAT, a card comes under its page, CLOSE unsent, back onto c2 by hand: c2 rests
    /// where he put it and is the card in view. At 243743c the anchor kept from his first time on c2 moved the feed by
    /// the new card (c2's top -178.7, c1 at the top while the model named c2).
    func testBackOnACardAfterTheListeningPageItRestsWhereHeLeftIt() throws {
        let m = model(still: false, cards: .vertical)
        let (window, frames) = host(m)
        defer { window.isHidden = true }
        let scroll = try XCTUnwrap(scrollViews(in: window).first, "no scroll view")
        for id in ["c1", "c2", "c3"] {
            receive(m, quick(id))
            settle(0.8)
        }
        let rest = try XCTUnwrap(frames.cards["c3"]).minY
        try scrollByHand(m, scroll, frames, to: "c2", rest: rest)
        XCTAssertEqual(try XCTUnwrap(frames.cards["c2"]).minY, rest, accuracy: 0.5, "the control failed: not on c2")
        scroll.setContentOffset(CGPoint(x: 0, y: -scroll.adjustedContentInset.top), animated: false)
        settle(0.3)
        m.feedRested(nil)
        settle(0.5)
        m.openPage(nil)
        settle(0.3)
        receive(m, quick("c4"))
        settle(0.5)
        m.closePage()
        settle(0.5)
        XCTAssertNil(m.surfaced, "the control failed: not on the listening page")
        XCTAssertEqual(m.missed, 1)
        try scrollByHand(m, scroll, frames, to: "c2", rest: rest)
        let top = watch(1) { frames.cards["c2"]?.minY ?? -1 }
        XCTAssertEqual(top.min, rest, accuracy: 0.5, "back on c2, the feed moved (top \(top))")
        XCTAssertEqual(top.max, rest, accuracy: 0.5, "back on c2, the feed moved (top \(top))")
        XCTAssertEqual(m.surfaced, "c2")
    }

    /// (FA1, Astra) Vertical, sideways (the Menu over the feed, a card coming meanwhile) and vertical again with the
    /// same card in view: back in the column it rests at the top of the stage, the card the model names.
    func testSidewaysAndBackTheCardInViewRestsAtTheTop() throws {
        let m = model(still: false, cards: .vertical)
        let (window, frames) = host(m)
        defer {
            m.settings.cards = .vertical
            window.isHidden = true
        }
        let scroll = try XCTUnwrap(scrollViews(in: window).first, "no scroll view")
        for id in ["c1", "c2", "c3"] {
            receive(m, quick(id))
            settle(0.8)
        }
        let rest = try XCTUnwrap(frames.cards["c3"]).minY
        try scrollByHand(m, scroll, frames, to: "c2", rest: rest)
        XCTAssertEqual(try XCTUnwrap(frames.cards["c2"]).minY, rest, accuracy: 0.5, "the control failed: not on c2")
        m.drawer = .menu
        m.settings.cards = .sideways
        settle(0.8)
        receive(m, quick("c4"))
        settle(0.5)
        m.settings.cards = .vertical
        settle(0.5)
        m.closeMenu()
        let top = watch(1) { frames.cards["c2"]?.minY ?? -1 }
        XCTAssertEqual(m.surfaced, "c2")
        XCTAssertEqual(top.min, rest, accuracy: 0.5, "back from sideways, c2 is not at its rest (top \(top))")
        XCTAssertEqual(top.max, rest, accuracy: 0.5, "back from sideways, c2 is not at its rest (top \(top))")
    }

    /// (w13) Feed Anchor, sideways: moved back by hand to an older page, a card added before it and replaced leaves the
    /// page in view where it is.
    func testACardAddedOrReplacedBeforeThePageInViewLeavesItWhereItIs() throws {
        let m = model(still: false, cards: .sideways)
        let (window, frames) = host(m)
        defer { window.isHidden = true }
        let scroll = try XCTUnwrap(scrollViews(in: window).first, "no scroll view")
        for id in ["c1", "c2"] {
            receive(m, quick(id))
            settle(0.8)
        }
        let rest = try XCTUnwrap(frames.cards["c2"]).minX
        try scrollByHand(m, scroll, frames, to: "c1", rest: rest, sideways: true)
        XCTAssertEqual(m.surfaced, "c1")
        XCTAssertEqual(try XCTUnwrap(frames.cards["c1"]).minX, rest, accuracy: 0.5, "the move by hand did not rest on c1")
        for (what, message) in [("a card added before it", quick("q3")), ("a card in its place", writer("w3", replaces: "q3"))] {
            receive(m, message)
            let left = watch(1) { frames.cards["c1"]?.minX ?? -1 }
            XCTAssertEqual(left.min, rest, accuracy: 0.5, "\(what) moved the page in view (left \(left))")
            XCTAssertEqual(left.max, rest, accuracy: 0.5, "\(what) moved the page in view (left \(left))")
        }
        XCTAssertEqual(m.surfaced, "c1")
    }

    /// Sideways, one card to a page: the page in view replaced stays the page in view.
    func testTheFeedDoesNotMoveSidewaysWhenACardIsReplaced() throws {
        let m = model(still: false, cards: .sideways)
        let (window, frames) = host(m)
        defer { window.isHidden = true }
        let scroll = try XCTUnwrap(scrollViews(in: window).first, "no scroll view")
        for id in ["c1", "q2"] {
            receive(m, quick(id))
            settle(0.8)
        }
        XCTAssertEqual(m.surfaced, "q2")
        let left = try XCTUnwrap(frames.cards["q2"]).minX
        let offset = scroll.contentOffset.x
        receive(m, writer("w2", replaces: "q2"))
        let moved = watch(1) { scroll.contentOffset.x }
        XCTAssertEqual(moved.min, offset, accuracy: 0.5, "the feed moved (offset \(moved))")
        XCTAssertEqual(moved.max, offset, accuracy: 0.5, "the feed moved (offset \(moved))")
        XCTAssertEqual(try XCTUnwrap(frames.cards["w2"], "the new card was not drawn").minX, left, accuracy: 0.5)
    }

    // MARK: helpers

    private static let written = "The tide tables were printed from the 1998 survey, which the harbour office "
        + "replaced in March; the summer's errors came from the old datum, about a foot at the spring tides."

    private func quick(_ id: String, _ text: String = "The tables are old, I think.") -> [String: Any] {
        ["type": "card", "id": id, "kind": "fact", "text": text, "emitted_at": Clock.stamp()]
    }

    private func writer(_ id: String, replaces: String, _ text: String = W13ReplaceProbes.written) -> [String: Any] {
        ["type": "card", "id": id, "kind": "fact", "text": text, "emitted_at": Clock.stamp(), "replaces": replaces]
    }

    private func model(still: Bool = true, cards: Settings.Cards = .vertical) -> AppModel {
        var config = LaunchConfig()
        config.still = still
        config.silentSpeech = true
        config.words = .off
        config.cards = cards.rawValue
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

    /// Starts a session on `m`, names it `id` and lets it send: its hello's key on the server.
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

    /// A move by hand to `key`: the scroll view put with that card's top (sideways: its leading edge) where a card in
    /// view rests (`rest`), then the rest the feed reports to the model at the end of a drag.
    private func scrollByHand(_ m: AppModel, _ scroll: UIScrollView, _ frames: FeedFrames, to key: String,
                              rest: CGFloat, sideways: Bool = false) throws {
        let frame = try XCTUnwrap(frames.cards[key])
        var to = scroll.contentOffset
        if sideways { to.x += frame.minX - rest } else { to.y += frame.minY - rest }
        scroll.setContentOffset(to, animated: false)
        settle(0.3)
        m.feedRested(key)
        settle(0.5)
    }

    private func scrollViews(in view: UIView) -> [UIScrollView] {
        (view as? UIScrollView).map { [$0] } ?? view.subviews.flatMap(scrollViews)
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

    /// The app is killed: nothing in its memory survives (its engines go with it).
    private func kill(_ model: inout AppModel?) throws {
        weak var gone = model
        model = nil
        XCTAssertTrue(wait(5) { gone == nil }, "the killed model stayed in memory")
    }

    /// Runs the main loop (the engines report there) until `condition` holds, at most `seconds`.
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

    /// A 440 Hz tone, 16 kHz mono, as a WAV file (as W10Probes writes it).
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
