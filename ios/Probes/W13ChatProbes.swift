import AVFoundation
import Network
import XCTest

/// (w13) A question on a card's page, end to end on the phone (the merge review of 05deec8, items 1, 3, 4 and 5): a
/// question is kept by its ref until something settles it, goes again with the same ref on every new link and after a
/// relaunch (a session never named included), and never reads THINKING for ever: past `chatWait` on a live link, or
/// refused by an `error` with its ref, it ends in a notice with ASK AGAIN. One answer to questions on two pages goes in
/// both. MORE never says it is coming when nothing was asked, and asks again when the record comes back with its page
/// open. A saved message keeps the agent who wrote it. After 0.8 (the Merge Captain's follow-ups): a question sent
/// again on a new link goes after the audio before it, and MORE still waiting goes again on a new link.
///
/// The engine talks to `ChatServer`, a WebSocket server on 127.0.0.1 of the probes' own: it names a session at once
/// (or, `naming` off, never), answers `resume`, and keeps every text message the app sends, by link.
final class W13ChatProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        // (w12) Recorders are one list for the whole process: one left by another probe would be taken up by this
        // probe's Start (ended, and counted among `finishing` against a server long closed).
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w13-chat-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 30)
    }

    override func tearDown() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    private func config(_ server: ChatServer) -> LaunchConfig { config(url: server.url) }

    private func config(url: URL) -> LaunchConfig {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
        config.server = url
        config.input = .file(room)
        return config
    }

    /// A model with a live session on `server`: named at once unless the server names nothing (then it stays a
    /// session the server has not named, its link `offline`, and nothing goes out). (N8, the Merge Captain's verifier on
    /// 3cf38ad9) Named, it returns once the server's hello `status` has landed too (its spend is `helloSpend`): one
    /// landing later, on a loaded machine, would take back what a probe's own `status` (`sayCards`) just set.
    @MainActor private func started(_ server: ChatServer) -> AppModel {
        let m = AppModel(config: config(server))
        m.startSession()
        if server.naming {
            XCTAssertTrue(wait(10) { m.link == .live && m.spend == ChatServer.helloSpend },
                          "the session never went live with the server's status")
        }
        return m
    }

    @MainActor private func receive(_ model: AppModel, _ message: [String: Any]) {
        model.received(try! JSONSerialization.data(withJSONObject: message))
    }

    @MainActor private func card(_ model: AppModel, _ id: String, kind: String = "fact", extra: [String: Any] = [:]) {
        receive(model, ["type": "card", "id": id, "kind": kind, "text": "The first cut is at noon.",
                        "emitted_at": Clock.stamp()].merging(extra) { $1 })
        model.feedMovedAt = nil
    }

    // MARK: item 1: a question is answered, or he is told; never THINKING for ever

    /// Fable's repair 3: a question unanswered past the deadline ends in a notice with ASK AGAIN. Its time runs only
    /// while it is out on a live link and on the record: no link, a link that drops, or off the record stop it, and it
    /// starts again when the question goes out again (or he is back on the record).
    @MainActor func testAQuestionUnansweredPastTheDeadlineEndsInANoticeWithAskAgain() throws {
        let server = try ChatServer(naming: false)
        defer { server.close() }
        let m = started(server)
        m.chatWait = 0.6
        XCTAssertTrue(m.ask("Why noon?", on: nil))
        let key = try XCTUnwrap(m.page)
        let ref = try XCTUnwrap(m.threads[key]?.waiting, "the question waits for its answer")
        XCTAssertEqual(m.saysWaiting, [ref], "the engine keeps it until it is answered")
        XCTAssertEqual(m.waitWord, "waiting for the link")
        XCTAssertEqual(FeedCard.threadWords(m.threads[key]!, agent: m.agent, link: false).lead,
                       "GregorOvich · waiting for the link")
        settle(1.2)
        XCTAssertEqual(m.threads[key]?.waiting, ref, "no link: its time does not run")

        m.linkChanged(.live)
        XCTAssertEqual(m.waitWord, "sending", "live, before it has gone out")
        m.sayWent(ref)
        XCTAssertNotNil(m.threads[key]?.since, "out on a live link: its time runs")
        XCTAssertEqual(m.waitWord, "thinking")
        m.linkChanged(.reconnecting)
        XCTAssertNil(m.threads[key]?.since, "the link dropped: its time stops until it goes again")
        settle(1.2)
        XCTAssertEqual(m.threads[key]?.waiting, ref)

        m.linkChanged(.live)
        m.sayWent(ref)
        m.toggleRecord()
        XCTAssertEqual(m.waitWord, "paused")
        settle(1.2)
        XCTAssertEqual(m.threads[key]?.waiting, ref, "off the record: its time does not run")
        m.toggleRecord()
        XCTAssertNotNil(m.threads[key]?.since, "back on the record its time runs again")
        XCTAssertTrue(wait(3) { m.threads[key]?.waiting == nil }, "past the deadline it still waited")

        let thread = try XCTUnwrap(m.threads[key])
        let notice = try XCTUnwrap(thread.messages.last)
        XCTAssertEqual(notice.role, .notice)
        XCTAssertEqual(notice.replyTo, ref)
        XCTAssertFalse(notice.text.isEmpty)
        XCTAssertEqual(FeedCard.threadWords(thread, agent: m.agent).lead, "GregorOvich · no answer")
        XCTAssertEqual(m.saysWaiting, [], "given up: it is never sent again")

        m.askAgain(key)
        let again = try XCTUnwrap(m.threads[key]?.waiting)
        XCTAssertNotEqual(again, ref, "ASK AGAIN asks with a new ref")
        XCTAssertEqual(m.threads[key]?.messages.last?.text, "Why noon?")
        XCTAssertEqual(m.saysWaiting, [again])
    }

    /// Fable's repair 3: an `error` carrying a question's ref settles it as a notice that says why, with ASK AGAIN.
    @MainActor func testAnErrorWithTheQuestionsRefSettlesItAsANotice() throws {
        let server = try ChatServer(naming: false)
        defer { server.close() }
        let m = started(server)
        card(m, "c1")
        XCTAssertTrue(m.ask("Why noon?", on: "c1"))
        let ref = try XCTUnwrap(m.threads["c1"]?.waiting)
        receive(m, ["type": "error", "code": "bad_message", "message": "the line was refused", "ref": "other"])
        XCTAssertEqual(m.threads["c1"]?.waiting, ref, "another ref's error is not this question's")
        receive(m, ["type": "error", "code": "bad_message", "message": "the line was refused", "ref": ref])
        let thread = try XCTUnwrap(m.threads["c1"])
        XCTAssertNil(thread.waiting)
        XCTAssertEqual(thread.messages.map(\.role), [.you, .notice])
        XCTAssertEqual(thread.messages.last?.text, "the line was refused")
        XCTAssertEqual(thread.messages.last?.replyTo, ref)
        XCTAssertTrue(wait(2) { m.saysWaiting.isEmpty }, "the engine still keeps a refused question")
        XCTAssertEqual(m.feed.map(\.key), ["c1"], "the notice is in the conversation, never in the feed")
    }

    /// The engine keeps a question until it is answered: when the link drops before the answer, the same `say` (same
    /// ref, same words, same subject) goes again on the next link, once; once its answer has come it never goes again.
    @MainActor func testAQuestionGoesAgainWithItsRefOnANewLinkUntilItIsAnswered() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        server.send(#"{"type":"card","id":"c1","kind":"fact","text":"The first cut is at noon.","emitted_at":"\#(Clock.stamp())"}"#)
        XCTAssertTrue(wait(5) { m.cards.contains { $0.id == "c1" } })
        m.feedMovedAt = nil
        XCTAssertTrue(m.ask("Why noon?", on: "c1"))
        let ref = try XCTUnwrap(m.threads["c1"]?.waiting)
        XCTAssertTrue(wait(5) { server.says(ref).count == 1 }, "the question never went out")
        let first = try XCTUnwrap(server.says(ref).first)
        XCTAssertTrue(wait(3) { m.threads["c1"]?.since != nil }, "out on a live link, its time did not run")

        server.drop()
        XCTAssertTrue(wait(10) { server.says(ref).count == 2 }, "the question did not go again on the next link")
        let again = server.says(ref)[1]
        XCTAssertNotEqual(again.link, first.link, "it went again on the same link")
        XCTAssertEqual(again.message["text"] as? String, "Why noon?")
        XCTAssertEqual((again.message["about"] as? [String: Any])?["id"] as? String, "c1")
        XCTAssertEqual(m.threads["c1"]?.waiting, ref, "the link dropped: the question still waits")
        settle(1)
        XCTAssertEqual(server.says(ref).count, 2, "it went twice on one link")

        server.send(#"{"type":"card","id":"c2","kind":"answer","text":"Because of the tide.","ref":"\#(ref)","emitted_at":"\#(Clock.stamp())"}"#)
        XCTAssertTrue(wait(5) { m.threads["c1"]?.waiting == nil }, "the answer never settled it")
        XCTAssertEqual(m.threads["c1"]?.messages.last?.text, "Because of the tide.")
        XCTAssertEqual(m.saysWaiting, [])
        server.drop()
        XCTAssertTrue(wait(10) { server.links >= 3 && m.link == .live }, "the third link never came up")
        settle(1)
        XCTAssertEqual(server.says(ref).count, 2, "an answered question went again")
    }

    /// Astra's repair check 1 on the model, a named session: a question out and unanswered when the app is killed
    /// (nothing in its memory survives) is there after the relaunch, still waiting, and goes again with its ref on
    /// the relaunch's first link; its answer settles it.
    @MainActor func testANamedSessionsQuestionSurvivesARelaunchAndGoesAgain() throws {
        let server = try ChatServer()
        defer { server.close() }
        var first: AppModel? = started(server)
        XCTAssertTrue(first!.ask("Who wrote the tables?", on: nil))
        let key = try XCTUnwrap(first!.page)
        let ref = try XCTUnwrap(first!.threads[key]?.waiting)
        XCTAssertTrue(wait(5) { server.says(ref).count == 1 }, "the question never went out")
        let links = server.links
        try kill(&first)

        let next = AppModel(config: config(server))
        next.launched()
        // (w12) A relaunch shows the session left open and hears nothing until RESUME.
        XCTAssertEqual(next.screen, .leftOpen, "the relaunch did not show the session left open")
        next.resumeLeftOpen()
        XCTAssertEqual(next.screen, .live, "RESUME did not resume the session")
        XCTAssertEqual(next.threads[key]?.messages.first?.text, "Who wrote the tables?")
        XCTAssertEqual(next.threads[key]?.waiting, ref, "after the relaunch the question no longer waits")
        XCTAssertTrue(wait(10) { server.says(ref).contains { $0.link > links } },
                      "the relaunch never sent the question again")
        XCTAssertEqual(server.says(ref).filter { $0.link > links }.count, 1)
        server.send(#"{"type":"card","id":"c1","kind":"answer","text":"Nobody knows.","ref":"\#(ref)","emitted_at":"\#(Clock.stamp())"}"#)
        XCTAssertTrue(wait(5) { next.threads[key]?.waiting == nil })
        XCTAssertEqual(next.threads[key]?.messages.map(\.role), [.you, .agent])
    }

    /// Astra's second instance: a session the server never named. His own card and its question are kept on the
    /// phone at once; after a kill the relaunch shows them, still waiting, and once the server names the session the
    /// question goes with its ref.
    @MainActor func testANeverConnectedSessionsChatIsKeptAndGoesOnceTheServerNamesIt() throws {
        let server = try ChatServer(naming: false)
        defer { server.close() }
        var first: AppModel? = started(server)
        XCTAssertTrue(first!.ask("When were they wrong?", on: nil))
        let key = try XCTUnwrap(first!.page)
        let ref = try XCTUnwrap(first!.threads[key]?.waiting)
        LocalSession.flushFeeds()
        let dirs = try FileManager.default.contentsOfDirectory(at: LocalSession.sessionsRoot,
                                                               includingPropertiesForKeys: nil)
        let pending = try XCTUnwrap(dirs.first { $0.lastPathComponent.hasPrefix(LocalSession.pendingPrefix) })
        let kept = LocalSession.feed(of: pending.lastPathComponent)
        XCTAssertEqual(kept.cards.count, 1, "his card was not kept before the first connection")
        XCTAssertEqual(kept.cards.first?.thread?.messages.first?.id, ref)
        XCTAssertEqual(kept.asking?.map(\.ref), [ref], "the question on its way was not kept")
        settle(0.5)
        XCTAssertEqual(server.says(ref).count, 0, "nothing goes before the session is named")
        try kill(&first)

        let next = AppModel(config: config(server))
        next.launched()
        // (w12) A relaunch shows the session left open and hears nothing until RESUME.
        XCTAssertEqual(next.screen, .leftOpen, "the relaunch did not show the session left open")
        next.resumeLeftOpen()
        XCTAssertEqual(next.cards.map(\.id), [key], "after the relaunch his card is gone")
        XCTAssertEqual(next.threads[key]?.waiting, ref)
        XCTAssertEqual(next.saysWaiting, [ref])
        XCTAssertTrue(wait(10) { server.starts.count >= 2 }, "the relaunch never said hello")
        server.nameAll(as: "s-never")
        XCTAssertTrue(wait(10) { server.says(ref).count == 1 }, "the question never went once the session was named")
        server.send(#"{"type":"card","id":"c1","kind":"answer","text":"All summer.","ref":"\#(ref)","emitted_at":"\#(Clock.stamp())"}"#)
        XCTAssertTrue(wait(5) { next.threads[key]?.waiting == nil })
        LocalSession.flushFeeds()
        XCTAssertEqual(LocalSession.feed(of: "s-never").cards.first?.thread?.messages.count, 2,
                       "once named, the session's feed was not kept under its name")
    }

    /// A question asked before End and never answered: at the next Start its card says the session ended before an
    /// answer came, with ASK AGAIN; never THINKING, never sent.
    @MainActor func testAQuestionOfASessionThatEndedIsSettledAtTheNextStart() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        XCTAssertTrue(m.ask("Where is the tide table from?", on: nil))
        let key = try XCTUnwrap(m.page)
        let sid = try XCTUnwrap(m.sessionID)
        m.endSession()
        XCTAssertTrue(wait(2) { m.screen == .start })
        m.startSession()
        let earlier = AppModel.key(sid, key)
        let thread = try XCTUnwrap(m.threads[earlier], "the earlier session's conversation is not in the day")
        XCTAssertNil(thread.waiting)
        XCTAssertEqual(thread.messages.last?.role, .notice)
        XCTAssertEqual(FeedCard.threadWords(thread, agent: m.agent).lead, "GregorOvich · no answer")
    }

    // MARK: item 3: one answer to questions on two pages

    /// Astra's repair check 3 on the phone: an answer, a notice and a proposal carrying the refs of questions asked on
    /// two pages each go in both conversations, once (sent twice, as a held card is on resume, too), and settle both;
    /// two refs of one page file it once there.
    @MainActor func testOneAnswerWithSeveralRefsGoesInEveryConversationItSettles() throws {
        let server = try ChatServer(naming: false)
        defer { server.close() }
        let m = started(server)
        card(m, "c1")
        card(m, "c2")
        func ask(_ key: String) -> String {
            XCTAssertTrue(m.ask("And then?", on: key))
            return m.threads[key]!.waiting!
        }
        for (n, kind) in [("a1", "answer"), ("n1", "notice"), ("p1", "proposal")] {
            let one = ask("c1"), two = ask("c2")
            var message: [String: Any] = ["id": n, "text": "Both at once.", "ref": two, "refs": [one, two],
                                          "emitted_at": Clock.stamp()]
            if kind == "proposal" {
                message["type"] = "proposal"
                message["agent"] = "gregorovich"
                message["expires_at"] = Clock.stamp(Date().addingTimeInterval(60))
            } else {
                message["type"] = "card"
                message["kind"] = kind
            }
            receive(m, message)
            // A card not reported rendered comes again on resume (W14's held cards): filed once all the same.
            receive(m, message)
            for key in ["c1", "c2"] {
                let thread = try XCTUnwrap(m.threads[key])
                XCTAssertNil(thread.waiting, "\(kind): \(key) still waits")
                XCTAssertEqual(thread.messages.filter { $0.id.hasSuffix("/" + n) }.count, 1,
                               "\(kind): filed \(thread.messages.filter { $0.id.hasSuffix("/" + n) }.count) times in \(key)")
            }
            XCTAssertEqual(m.saysWaiting, [], "\(kind): a question it settled is still sent again")
        }
        XCTAssertEqual(m.feed.map(\.key), ["c2", "c1"], "an answer went in the feed")
        XCTAssertEqual(m.proposals.map(\.id), ["p1"], "the proposal is offered as ever")

        let one = ask("c1"), two = ask("c1")
        receive(m, ["type": "card", "id": "a2", "kind": "answer", "text": "Both.", "ref": two, "refs": [one, two],
                    "emitted_at": Clock.stamp()])
        XCTAssertEqual(m.threads["c1"]?.messages.filter { $0.id.hasSuffix("/a2") }.count, 1)
        XCTAssertNil(m.threads["c1"]?.waiting)
    }

    /// (w16) A line offered in answer to a question on a page is kept in its conversation with its proposal's id
    /// (`offer`): it waits with SAY OUT LOUD while open, (F61) reads `saying` (STOP) from the press, and `over` once
    /// closed unsaid; a message saved before `offer` existed loads with none.
    @MainActor func testAnOfferOnAPageWaitsAndThenSaysWhatBecameOfIt() throws {
        let server = try ChatServer(naming: false)
        defer { server.close() }
        let m = started(server)
        card(m, "c1")
        XCTAssertTrue(m.ask("Say out loud: the tide table is wrong", on: "c1"))
        let ref = try XCTUnwrap(m.threads["c1"]?.waiting)
        receive(m, ["type": "proposal", "id": "p1", "agent": "gregorovich", "text": "the tide table is wrong",
                    "ref": ref, "emitted_at": Clock.stamp(), "expires_at": Clock.stamp(Date().addingTimeInterval(120))])
        let offer = try XCTUnwrap(m.threads["c1"]?.messages.last)
        XCTAssertEqual(offer.offer, "p1")
        XCTAssertNil(m.threads["c1"]?.waiting, "the offer settles his line")
        guard case .waiting(let open)? = m.offerState(offer) else { return XCTFail("an open offer does not wait") }
        XCTAssertNil(open.answer)
        m.answer("p1", accept: true)
        XCTAssertEqual(m.offerState(offer), .saying, "pressed: STOP at once, before the server answers")
        receive(m, ["type": "event", "kind": "proposal_closed", "proposal_id": "p1", "reason": "expired"])
        XCTAssertEqual(m.offerState(offer), .over)
        XCTAssertNil(m.offerState(m.threads["c1"]!.messages[0]), "his own line offers nothing")

        let saved = try JSONDecoder().decode(ChatMessage.self, from: JSONEncoder().encode(offer))
        XCTAssertEqual(saved.offer, "p1")
        let old = try JSONDecoder().decode(ChatMessage.self, from: Data(#"{"id":"s/a1","role":"agent","text":"Hi","at":0}"#.utf8))
        XCTAssertNil(old.offer)
    }

    /// (F61) Speech starts only on the press (Atin, Dec 3: "Only whenever that's pressed does that happen"): a typed
    /// "say out loud" brings an offer and nothing is voiced; SAY OUT LOUD turns to STOP at the press, before any
    /// sound, and sends the keep; the `speak` voices it, and the stage keeps the offer (`sayingOffers`) through its
    /// `proposal_closed` while the line is said; STOP in the key stops it (`react` stop) and the stage lets it go.
    @MainActor func testSpeechStartsOnlyOnThePressAndTheKeyIsStopUntilTheLineEnds() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        card(m, "c1")
        XCTAssertTrue(m.ask("Say out loud: the tide table is wrong at the harbour today", on: "c1"))
        let ref = try XCTUnwrap(m.threads["c1"]?.waiting)
        receive(m, ["type": "proposal", "id": "p1", "agent": "gregorovich", "text": "the tide table is wrong",
                    "ref": ref, "emitted_at": Clock.stamp(), "expires_at": Clock.stamp(Date().addingTimeInterval(120))])
        let offer = try XCTUnwrap(m.threads["c1"]?.messages.last)
        settle(0.5)
        XCTAssertFalse(m.speechOn, "an offer alone was voiced")
        XCTAssertNil(m.cards.first { $0.id == "p1" }, "an offer alone became a spoken line")
        XCTAssertFalse(m.offerSaying("p1"))
        XCTAssertEqual(server.reacts("p1"), [], "something was sent for an offer nobody pressed")

        m.answer("p1", accept: true)
        XCTAssertTrue(m.offerSaying("p1"), "the key is not STOP at the press")
        XCTAssertEqual(m.offerState(offer), .saying)
        XCTAssertFalse(m.speechOn, "voiced before its speak came")
        XCTAssertTrue(wait(5) { server.reacts("p1") == ["keep"] }, "the press sent \(server.reacts("p1"))")

        receive(m, ["type": "speak", "id": "p1", "text": "the tide table is wrong at the harbour today",
                    "agent": "gregorovich"])
        receive(m, ["type": "event", "kind": "proposal_closed", "proposal_id": "p1", "reason": "accepted"])
        XCTAssertTrue(m.speechOn)
        XCTAssertFalse(m.proposals.contains { $0.id == "p1" }, "a said offer is still an open ask")
        XCTAssertEqual(m.sayingOffers.map(\.id), ["p1"], "the stage let the offer go while its line is said")
        XCTAssertTrue(m.offerSaying("p1"))
        XCTAssertEqual(m.offerState(offer), .saying)

        settle(AppModel.stopGuard)   // (SA1) STOP in the key's place takes no tap that quick after the press
        m.stopOffer("p1")
        XCTAssertEqual(m.cards.first { $0.id == "p1" }?.speech, .stopped)
        XCTAssertEqual(m.sayingOffers.map(\.id), [], "the stage kept a stopped offer")
        XCTAssertFalse(m.offerSaying("p1"))
        XCTAssertEqual(m.offerState(offer), .stopped)
        XCTAssertTrue(wait(5) { server.reacts("p1") == ["keep", "stop"] }, "STOP sent \(server.reacts("p1"))")
    }

    // MARK: (F61, the second step) SAY OUT LOUD on any card

    @MainActor private func sayCards(_ model: AppModel, _ on: Bool = true, mode: String = "casual") {
        receive(model, ["type": "status", "say_cards": on, "mode": mode, "energy": "unavailable", "spend_usd": 0])
    }

    /// (F61, the second step) A card's own text is said aloud only on his press of its key, which reads STOP from the
    /// press until the line ends, and no second card comes: the card is the line. A `speak` for a card nobody pressed,
    /// or for another press, is never said.
    @MainActor func testACardIsSaidAloudOnlyOnItsKeyAndTheKeyIsStopUntilItsLineEnds() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        sayCards(m)
        card(m, "c1")
        XCTAssertTrue(m.aloud(try XCTUnwrap(m.cards.first { $0.id == "c1" })), "a fact card has no SAY OUT LOUD")
        receive(m, ["type": "speak", "id": "a1", "card": "c1", "ref": "aloud-forged", "text": "The first cut is at noon.",
                    "agent": "gregorovich"])
        settle(0.3)
        XCTAssertFalse(m.speechOn, "a card's line was said with no press")
        XCTAssertFalse(m.cardSaying("c1"))
        XCTAssertEqual(server.aloud("c1").count, 0, "something was sent for a card nobody pressed")

        m.sayCard("c1")
        XCTAssertTrue(m.cardSaying("c1"), "the key is not STOP at the press")
        XCTAssertTrue(wait(5) { server.aloud("c1").count == 1 }, "the press sent no say_aloud")
        let ref = try XCTUnwrap(server.aloud("c1").first?["ref"] as? String)
        receive(m, ["type": "speak", "id": "a2", "card": "c1", "ref": ref, "text": "The first cut is at noon.",
                    "agent": "gregorovich"])
        XCTAssertTrue(m.speechOn, "the card's line was not said on its press")
        XCTAssertTrue(m.cardSaying("c1"))
        XCTAssertNil(m.cards.first { $0.id == "a2" }, "a card's line became a second card")
        XCTAssertTrue(wait(20) { !m.cardSaying("c1") }, "the key stayed STOP after the line ended")
        XCTAssertTrue(wait(5) { server.spoken("a2") }, "no receipt for the card's line")
        XCTAssertFalse(server.spoken("a1"), "the line nobody pressed for was reported said")
    }

    /// (F61, the second step) STOP on a card's key before its line comes keeps the line from starting; the key takes a
    /// press again, and a press the server refuses reads SAY OUT LOUD again.
    @MainActor func testStopOnACardBeforeItsLineCameKeepsItFromStartingAndARefusalFreesTheKey() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        sayCards(m)
        card(m, "c1")
        m.sayCard("c1")
        XCTAssertTrue(wait(5) { server.aloud("c1").count == 1 }, "the press sent no say_aloud")
        let ref = try XCTUnwrap(server.aloud("c1").first?["ref"] as? String)
        settle(AppModel.stopGuard)   // (SA1) past the guard on the key's second tap
        m.stopCard("c1")
        XCTAssertFalse(m.cardSaying("c1"), "STOP before the sound left the key at STOP")
        receive(m, ["type": "speak", "id": "a1", "card": "c1", "ref": ref, "text": "The first cut is at noon.",
                    "agent": "gregorovich"])
        settle(AppModel.stopGuard)
        XCTAssertFalse(m.speechOn, "a card's line stopped before its sound was said")

        m.sayCard("c1")
        XCTAssertTrue(m.cardSaying("c1"), "after STOP the key took no press")
        XCTAssertTrue(wait(5) { server.aloud("c1").count == 2 }, "the second press sent no say_aloud")
        let again = try XCTUnwrap(server.aloud("c1").last?["ref"] as? String)
        XCTAssertNotEqual(again, ref)
        receive(m, ["type": "say_aloud", "id": "c1", "ref": again, "error": "off_record"])
        XCTAssertFalse(m.cardSaying("c1"), "a refused press left the key at STOP")

        // (SA7) Refused by `error` (a session the server no longer holds): the key reads SAY OUT LOUD again too.
        m.sayCard("c1")
        XCTAssertTrue(wait(5) { server.aloud("c1").count == 3 }, "the third press sent no say_aloud")
        let third = try XCTUnwrap(server.aloud("c1").last?["ref"] as? String)
        receive(m, ["type": "error", "code": "unknown_session", "message": "no such session", "ref": third])
        XCTAssertFalse(m.cardSaying("c1"), "a press refused by an error left the key at STOP")
    }

    /// (F61, the second step) Only a sentence for the room has the key (fact, question, comment, remember, answer; not a
    /// notice or a person), with a server that says cards, whatever Spoken lines is (F63: a press is an ask).
    @MainActor func testOnlyASentenceForTheRoomHasTheKeyWithAServerThatSaysCardsWhateverSpokenLinesIs() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        card(m, "c1")
        card(m, "c2", kind: "answer")
        card(m, "c3", kind: "notice")
        func has(_ id: String) -> Bool { m.cards.first { $0.id == id }.map(m.aloud) ?? false }
        XCTAssertFalse(has("c1"), "a key with a server that does not say cards")
        sayCards(m)
        XCTAssertTrue(has("c1") && has("c2"), "a fact or an answer has no key")
        XCTAssertFalse(has("c3"), "a notice has the key")
        sayCards(m, mode: "talk")
        XCTAssertTrue(has("c1"), "no key with Spoken lines at NEVER (F63)")
        settle(AppModel.feedGuard)   // (SA3) the keys' arrival above moved the cards: Rule 8's guard runs out first
        m.sayCard("c1")
        XCTAssertTrue(wait(5) { server.aloud("c1").count == 1 }, "a press in talk mode sent no say_aloud")
        let ref = try XCTUnwrap(server.aloud("c1").first?["ref"] as? String)
        receive(m, ["type": "speak", "id": "a1", "card": "c1", "ref": ref, "text": "The first cut is at noon.",
                    "agent": "gregorovich"])
        XCTAssertTrue(m.speechOn, "a card's line pressed in talk mode was not said")
    }

    @MainActor private func offer(_ model: AppModel, _ id: String, ago: TimeInterval = 0, ref: String? = nil) {
        receive(model, ["type": "proposal", "id": id, "agent": "gregorovich", "text": "the tide table is wrong",
                        "emitted_at": Clock.stamp(Date().addingTimeInterval(-ago)),
                        "expires_at": Clock.stamp(Date().addingTimeInterval(120))].merging(ref.map { ["ref": $0] } ?? [:]) { $1 })
    }

    /// (F61; A3 failed at efc47d15 and 488807b5, its relay holding `speak` 3 s) A pressed offer whose `proposal_closed`
    /// comes before its `speak` (held on the way, or owed on a resume) stays on the stage, and on its page, with STOP in
    /// its key until its line comes and ends; one whose line never comes leaves at the press's bound.
    @MainActor func testAPressedOfferWhoseCloseOutrunsItsLineStaysUntilTheLineEnds() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        card(m, "c1")
        XCTAssertTrue(m.ask("Say out loud: the tide table is wrong at the harbour today", on: "c1"))
        offer(m, "p1", ref: try XCTUnwrap(m.threads["c1"]?.waiting))
        let page = try XCTUnwrap(m.threads["c1"]?.messages.last)
        m.answer("p1", accept: true)
        XCTAssertTrue(wait(5) { server.reacts("p1") == ["keep"] }, "the press sent \(server.reacts("p1"))")
        receive(m, ["type": "event", "kind": "proposal_closed", "proposal_id": "p1", "reason": "accepted"])
        XCTAssertFalse(m.proposals.contains { $0.id == "p1" }, "a closed offer is still an open ask")
        XCTAssertEqual(m.stageOffers.map(\.id), ["p1"], "the stage let a pressed offer go at its close, before its line")
        XCTAssertTrue(m.offerSaying("p1"), "the stage's key left STOP at the close")
        XCTAssertEqual(m.offerState(page), .saying, "the page's key left STOP at the close")
        receive(m, ["type": "speak", "id": "p1", "text": "the tide table is wrong", "agent": "gregorovich"])
        XCTAssertTrue(m.speechOn, "the line that came after its close was not said")
        XCTAssertEqual(m.stageOffers.map(\.id), ["p1"])
        XCTAssertTrue(wait(20) { m.stageOffers.isEmpty }, "the stage kept the offer after its line ended")
        XCTAssertEqual(m.offerState(page), .said)

        offer(m, "p2")
        m.answer("p2", accept: true)
        XCTAssertTrue(wait(5) { server.reacts("p2") == ["keep"] }, "the press sent \(server.reacts("p2"))")
        (m.keepWait, m.keepSlack) = (0.5, 0.5)
        receive(m, ["type": "event", "kind": "proposal_closed", "proposal_id": "p2", "reason": "accepted"])
        XCTAssertEqual(m.stageOffers.map(\.id), ["p2"])
        XCTAssertTrue(wait(5) { m.stageOffers.isEmpty }, "a pressed offer whose line never came stayed on the stage")
        XCTAssertFalse(m.offerSaying("p2"))
    }

    /// (SA1, the Merge Captain's review of 42381db2) A key that turns into its opposite under the finger takes no second
    /// tap of a double tap: STOP in the key's place does nothing for `pressGuard` (0.3 s, the keeper's call) after the
    /// press, and SAY OUT LOUD nothing for `stopGuard` after a stop (the state line's STOP stays live); past each it
    /// does what it does. An
    /// offer whose line comes keeps its slot on the stage, so another ask's key never moves under the finger.
    @MainActor func testASecondQuickTapNeitherTakesThePressBackNorStartsTheLineAgain() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        offer(m, "p1")
        m.answer("p1", accept: true)
        m.stopOffer("p1")
        XCTAssertTrue(m.offerSaying("p1"), "a quick second tap on an offer took its press back")
        XCTAssertTrue(wait(5) { server.reacts("p1") == ["keep"] }, "the press sent \(server.reacts("p1"))")
        receive(m, ["type": "speak", "id": "p1", "text": "the tide table is wrong", "agent": "gregorovich"])
        XCTAssertTrue(m.speechOn, "a quick second tap kept the offer's line from starting")
        settle(AppModel.pressGuard + 0.1)
        XCTAssertEqual(server.reacts("p1"), ["keep"], "a stop went for the second tap")
        m.stopOffer("p1")
        XCTAssertFalse(m.speechOn, "STOP just past its 0.3 s guard did not stop the line")

        sayCards(m)
        card(m, "c1")
        settle(AppModel.stopGuard)
        m.sayCard("c1")
        m.stopCard("c1")
        XCTAssertTrue(m.cardSaying("c1"), "a quick second tap on a card took its press back")
        XCTAssertTrue(wait(5) { server.aloud("c1").count == 1 }, "the press sent no say_aloud")
        let ref = try XCTUnwrap(server.aloud("c1").first?["ref"] as? String)
        receive(m, ["type": "speak", "id": "a1", "card": "c1", "ref": ref, "text": "The first cut is at noon.",
                    "agent": "gregorovich"])
        XCTAssertTrue(m.speechOn, "a quick second tap kept the card's line from starting")
        settle(AppModel.pressGuard + 0.1)
        m.stopCard("c1")
        XCTAssertFalse(m.cardSaying("c1"), "STOP just past its 0.3 s guard did not stop the card's line")
        m.sayCard("c1")
        XCTAssertFalse(m.cardSaying("c1"), "a quick second tap on STOP pressed SAY OUT LOUD")
        settle(0.3)
        XCTAssertEqual(server.aloud("c1").count, 1, "a quick second tap on STOP sent the card again")
        settle(AppModel.stopGuard)
        m.sayCard("c1")
        XCTAssertTrue(wait(5) { server.aloud("c1").count == 2 }, "a press past the guard sent nothing")

        offer(m, "p2", ago: 2)
        offer(m, "p3", ago: 1)
        XCTAssertEqual(m.stageOffers.map(\.id), ["p2", "p3"])
        m.answer("p3", accept: true)
        XCTAssertTrue(wait(5) { server.reacts("p3") == ["keep"] }, "the press sent \(server.reacts("p3"))")
        receive(m, ["type": "speak", "id": "p3", "text": "the tide table is wrong", "agent": "gregorovich"])
        XCTAssertEqual(m.stageOffers.map(\.id), ["p2", "p3"], "the offer said moved on the stage under the finger")

        // (SA1, Astra's check of d8e8ed5e) STOP on the newest offer takes it off the stage and the older one drops into
        // its place: a tap there at once is the second tap of his STOP, and accepts nothing; past the guard it does.
        settle(AppModel.pressGuard + 0.1)
        m.stopOffer("p3")
        XCTAssertFalse(m.speechOn, "STOP on the newest offer did not stop its line")
        m.answer("p2", accept: true)
        XCTAssertNil(m.proposals.first { $0.id == "p2" }?.answer,
                     "a tap at once where the stopped offer was accepted the older one that dropped into its place")
        settle(AppModel.stopGuard)
        XCTAssertEqual(server.reacts("p2"), [], "a keep went for the tap right after STOP")
        m.answer("p2", accept: true)
        XCTAssertTrue(wait(5) { server.reacts("p2") == ["keep"] }, "SAY OUT LOUD past the guard sent \(server.reacts("p2"))")
        receive(m, ["type": "event", "kind": "proposal_closed", "proposal_id": "p2", "reason": "expired"])
        XCTAssertTrue(wait(5) { m.stageOffers.isEmpty }, "the stage kept \(m.stageOffers.map(\.id))")

        // (N1, the Merge Captain's verifiers on d8e8ed5e) The same when the newest offer's line ends on its own just as
        // he reaches for its STOP: the older one has dropped into its place, and the tap accepts nothing.
        offer(m, "p4", ago: 2)
        offer(m, "p5", ago: 1)
        m.answer("p5", accept: true)
        XCTAssertTrue(wait(5) { server.reacts("p5") == ["keep"] }, "the press sent \(server.reacts("p5"))")
        receive(m, ["type": "speak", "id": "p5", "text": "the tide table is wrong", "agent": "gregorovich"])
        XCTAssertTrue(wait(20) { m.stageOffers.map(\.id) == ["p4"] }, "the said offer never left the stage")
        m.answer("p4", accept: true)
        XCTAssertNil(m.proposals.first { $0.id == "p4" }?.answer,
                     "a tap at once where the said offer was accepted the older one that dropped into its place")
        settle(AppModel.feedGuard)
        m.answer("p4", accept: true)
        XCTAssertTrue(wait(5) { server.reacts("p4") == ["keep"] }, "SAY OUT LOUD past the guard sent \(server.reacts("p4"))")

        // (Astra on 49bf0977) Only the offers above one that left move: when the older p7 runs out, p8 below it keeps its
        // key where it was, and takes his press at once.
        offer(m, "p7", ago: 0.5)
        offer(m, "p8")
        receive(m, ["type": "event", "kind": "proposal_closed", "proposal_id": "p7", "reason": "expired"])
        m.answer("p8", accept: true)
        XCTAssertEqual(m.proposals.first { $0.id == "p8" }?.answer, true,
                       "a press on an offer whose key did not move was dropped after an older one left")
    }

    /// (SA3, Rule 8) SAY OUT LOUD on a card the feed just moved, or on a page whose card another just took the place
    /// of, does nothing for the guard, as every other key of a moved card; the key's arrival or going with a `status`
    /// moves the cards, so it starts the guard.
    @MainActor func testSayOutLoudOnACardTheFeedJustMovedDoesNothing() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        sayCards(m)
        card(m, "c1")
        receive(m, ["type": "card", "id": "c2", "kind": "fact", "text": "The second cut is at two.",
                    "emitted_at": Clock.stamp()])
        XCTAssertTrue(m.feedGuarded)
        m.sayCard("c2")
        m.sayCard("c1")
        XCTAssertFalse(m.cardSaying("c2") || m.cardSaying("c1"), "a key the feed just moved took a press")
        settle(0.3)
        XCTAssertEqual(server.aloud("c1").count + server.aloud("c2").count, 0, "a press the feed moved under went out")
        settle(AppModel.feedGuard)
        m.sayCard("c2")
        XCTAssertTrue(wait(5) { server.aloud("c2").count == 1 }, "a press past the guard sent nothing")

        m.openPage("c1")
        receive(m, ["type": "card", "id": "w1", "kind": "fact", "text": "The first cut is at noon sharp.",
                    "emitted_at": Clock.stamp(), "replaces": "c1"])
        XCTAssertEqual(m.page, "w1")
        m.sayCard("w1")
        settle(0.3)
        XCTAssertEqual(server.aloud("w1").count, 0, "the page's key took a press as its words changed under it")
        m.openPage(nil)

        settle(AppModel.feedGuard)
        sayCards(m, false)
        XCTAssertTrue(m.feedGuarded, "the keys left the cards with no guard")
        settle(AppModel.feedGuard)
        sayCards(m)
        XCTAssertTrue(m.feedGuarded, "the keys came onto the cards with no guard")
        settle(AppModel.feedGuard)
        sayCards(m)
        XCTAssertFalse(m.feedGuarded, "a status that changes nothing moved the cards")
    }

    /// (SA2) A tap on a card whose line is pressed, waits or is said stops it, as a tap on a spoken line does, and opens
    /// no page; its ✕ stops it and closes the card. Nothing is said later and no receipt goes.
    @MainActor func testATapOrCloseOnACardBeingSaidStopsItsLine() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        sayCards(m)
        card(m, "c1")
        card(m, "c2")
        m.sayCard("c1")
        XCTAssertTrue(wait(5) { server.aloud("c1").count == 1 }, "the press sent no say_aloud")
        let first = try XCTUnwrap(server.aloud("c1").first?["ref"] as? String)
        m.tapCard("c1")
        XCTAssertFalse(m.cardSaying("c1"), "a tap on a card waiting for its line left its key at STOP")
        XCTAssertNil(m.page, "a tap that stopped a card's line opened its page")
        receive(m, ["type": "speak", "id": "a1", "card": "c1", "ref": first, "text": "The first cut is at noon.",
                    "agent": "gregorovich"])
        XCTAssertFalse(m.speechOn, "a line a tap stopped before it came was said")

        settle(AppModel.stopGuard)
        m.sayCard("c2")
        XCTAssertTrue(wait(5) { server.aloud("c2").count == 1 }, "the press sent no say_aloud")
        let second = try XCTUnwrap(server.aloud("c2").first?["ref"] as? String)
        receive(m, ["type": "speak", "id": "a2", "card": "c2", "ref": second, "text": "The first cut is at noon.",
                    "agent": "gregorovich"])
        XCTAssertTrue(m.speechOn)
        m.close("c2")
        XCTAssertFalse(m.speechOn, "✕ left the card's line being said")
        XCTAssertFalse(m.cardSaying("c2"))
        XCTAssertFalse(m.feed.contains { $0.key == "c2" }, "✕ on a card being said did not close it")

        settle(AppModel.stopGuard)
        m.sayCard("c1")
        XCTAssertTrue(wait(5) { server.aloud("c1").count == 2 }, "the press sent no say_aloud")
        let third = try XCTUnwrap(server.aloud("c1").last?["ref"] as? String)
        receive(m, ["type": "speak", "id": "a3", "card": "c1", "ref": third, "text": "The first cut is at noon.",
                    "agent": "gregorovich"])
        XCTAssertTrue(m.speechOn)
        m.tapCard("c1")
        XCTAssertFalse(m.speechOn, "a tap on a card being said left it speaking")
        XCTAssertFalse(m.cardSaying("c1"))
        XCTAssertNil(m.page, "a tap that stopped a card's line opened its page")
        settle(3)
        XCTAssertFalse(server.spoken("a1") || server.spoken("a2") || server.spoken("a3"),
                       "a line stopped by a tap or ✕ was reported said")
    }

    /// (SA5) A card replaced while its press waits for its line, or while the line is said, keeps STOP under its new
    /// words until the line ends; the line pressed for the old words is said.
    @MainActor func testACardReplacedWhileItsLineIsPressedOrSaidKeepsItsStop() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        sayCards(m)
        card(m, "q1")
        m.sayCard("q1")
        XCTAssertTrue(wait(5) { server.aloud("q1").count == 1 }, "the press sent no say_aloud")
        let ref = try XCTUnwrap(server.aloud("q1").first?["ref"] as? String)
        receive(m, ["type": "card", "id": "w1", "kind": "fact", "text": "The first cut is at noon sharp.",
                    "emitted_at": Clock.stamp(), "replaces": "q1"])
        XCTAssertTrue(m.cardSaying("w1"), "STOP left the card when its words changed before its line came")
        receive(m, ["type": "speak", "id": "a1", "card": "q1", "ref": ref, "text": "The first cut is at noon.",
                    "agent": "gregorovich"])
        XCTAssertTrue(m.speechOn, "the line pressed before the words changed was not said")
        XCTAssertTrue(m.cardSaying("w1"))
        XCTAssertTrue(wait(20) { !m.cardSaying("w1") }, "STOP stayed after the line ended")
        XCTAssertTrue(wait(5) { server.spoken("a1") }, "no receipt for the line")

        settle(AppModel.stopGuard)
        card(m, "q2")
        m.sayCard("q2")
        XCTAssertTrue(wait(5) { server.aloud("q2").count == 1 }, "the press sent no say_aloud")
        let next = try XCTUnwrap(server.aloud("q2").first?["ref"] as? String)
        receive(m, ["type": "speak", "id": "a2", "card": "q2", "ref": next, "text": "The first cut is at noon.",
                    "agent": "gregorovich"])
        receive(m, ["type": "card", "id": "w2", "kind": "fact", "text": "The first cut is at noon sharp.",
                    "emitted_at": Clock.stamp(), "replaces": "q2"])
        XCTAssertTrue(m.cardSaying("w2"), "STOP left the card when its words changed while its line was said")
        XCTAssertTrue(wait(20) { !m.cardSaying("w2") }, "STOP stayed after the line ended")
        XCTAssertTrue(wait(5) { server.spoken("a2") }, "no receipt for the line")

        // (SA5, Astra's check of d8e8ed5e) A card replaced while its press waits, whose line never comes: the press's
        // bound frees the key under the new words, as it would have under the old ones.
        settle(AppModel.stopGuard)
        (m.keepWait, m.keepSlack) = (0.5, 0.5)
        card(m, "q3")
        m.sayCard("q3")
        XCTAssertTrue(wait(5) { server.aloud("q3").count == 1 }, "the press sent no say_aloud")
        receive(m, ["type": "card", "id": "w3", "kind": "fact", "text": "The first cut is at noon sharp.",
                    "emitted_at": Clock.stamp(), "replaces": "q3"])
        XCTAssertTrue(m.cardSaying("w3"), "STOP left the card when its words changed before its line came")
        XCTAssertTrue(wait(5) { !m.cardSaying("w3") },
                      "a card replaced while its press waited kept STOP for good once its line never came")

        // (Astra on 49bf0977) An offer whose line's card is replaced while it is said is not stranded on the stage.
        settle(AppModel.stopGuard)
        (m.keepWait, m.keepSlack) = (AppModel.keepWaitDefault, AppModel.keepSlackDefault)
        offer(m, "p6")
        m.answer("p6", accept: true)
        XCTAssertTrue(wait(5) { server.reacts("p6") == ["keep"] }, "the press sent \(server.reacts("p6"))")
        receive(m, ["type": "speak", "id": "p6", "text": "the tide table is wrong", "agent": "gregorovich"])
        XCTAssertEqual(m.stageOffers.map(\.id), ["p6"])
        receive(m, ["type": "card", "id": "w6", "kind": "fact", "text": "The tide table is wrong today.",
                    "emitted_at": Clock.stamp(), "replaces": "p6"])
        XCTAssertTrue(wait(20) { m.stageOffers.isEmpty }, "an offer whose line's card was replaced while said stayed on the stage")
    }

    /// (SA4; the Captain, Dec 3, 2:28 PM: part of F63) An answer to his CHAT, on a card's page or his own, that is a
    /// sentence for the room has SAY OUT LOUD under it in the conversation: the press sends that reply's card id and its
    /// line is said, STOP until it ends; a notice that no answer came has none.
    @MainActor func testAnAnswerToHisChatHasTheKeyAndIsSaid() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        sayCards(m)
        card(m, "c1")
        m.openPage("c1")
        XCTAssertTrue(m.ask("When is the first cut?", on: "c1"))
        let ref = try XCTUnwrap(m.threads["c1"]?.waiting)
        receive(m, ["type": "card", "id": "c2", "kind": "answer", "text": "At noon, by the north pier.",
                    "emitted_at": Clock.stamp(), "ref": ref])
        let reply = try XCTUnwrap(m.threads["c1"]?.messages.last)
        XCTAssertNil(m.cards.first { $0.id == "c2" }, "the answer went into the feed")
        XCTAssertEqual(m.aloudReply(reply), "c2", "an answer on a card's page has no SAY OUT LOUD")
        settle(AppModel.feedGuard)
        m.sayCard("c2")
        XCTAssertTrue(m.cardSaying("c2"), "the answer's key is not STOP at the press")
        XCTAssertTrue(wait(5) { server.aloud("c2").count == 1 }, "the press sent no say_aloud for the answer")
        let first = try XCTUnwrap(server.aloud("c2").first?["ref"] as? String)
        receive(m, ["type": "speak", "id": "a1", "card": "c2", "ref": first, "text": "At noon, by the north pier.",
                    "agent": "gregorovich"])
        XCTAssertTrue(m.speechOn, "the answer's line was not said")
        XCTAssertTrue(wait(20) { !m.cardSaying("c2") }, "the answer's key stayed STOP after its line ended")
        XCTAssertTrue(wait(5) { server.spoken("a1") }, "no receipt for the answer's line")
        m.openPage(nil)

        XCTAssertTrue(m.ask("Where does the ferry leave from?", on: nil))
        let own = try XCTUnwrap(m.page, "his own CHAT opened no conversation")
        let ownRef = try XCTUnwrap(m.threads[own]?.waiting)
        receive(m, ["type": "card", "id": "c3", "kind": "fact", "text": "From the north pier.",
                    "emitted_at": Clock.stamp(), "ref": ownRef])
        XCTAssertEqual(m.aloudReply(try XCTUnwrap(m.threads[own]?.messages.last)), "c3",
                       "an answer to his own CHAT has no SAY OUT LOUD")
        settle(AppModel.feedGuard)
        m.sayCard("c3")
        XCTAssertTrue(wait(5) { server.aloud("c3").count == 1 }, "the press sent no say_aloud for his own CHAT's answer")
        let second = try XCTUnwrap(server.aloud("c3").first?["ref"] as? String)
        receive(m, ["type": "speak", "id": "a2", "card": "c3", "ref": second, "text": "From the north pier.",
                    "agent": "gregorovich"])
        XCTAssertTrue(m.speechOn, "his own CHAT's answer was not said")
        XCTAssertTrue(wait(20) { !m.cardSaying("c3") })

        XCTAssertTrue(m.ask("And the bus?", on: own))
        let late = try XCTUnwrap(m.threads[own]?.waiting)
        receive(m, ["type": "card", "id": "c4", "kind": "notice", "text": "No answer came in time.",
                    "emitted_at": Clock.stamp(), "ref": late])
        XCTAssertNil(m.aloudReply(try XCTUnwrap(m.threads[own]?.messages.last)), "a notice has SAY OUT LOUD")
        m.sayCard("c4")
        settle(0.3)
        XCTAssertEqual(server.aloud("c4").count, 0, "a notice was sent to be said")
    }

    /// (F61) STOP pressed after SAY OUT LOUD and before the `speak` comes keeps the line from starting: when it comes
    /// it is never voiced (it shows stopped, and stays so past the time a silent voice would take to say it), the
    /// server hears the stop, and the stage holds nothing.
    @MainActor func testStopBeforeTheSoundKeepsTheLineFromStarting() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        receive(m, ["type": "proposal", "id": "p2", "agent": "gregorovich", "text": "the room line",
                    "emitted_at": Clock.stamp(), "expires_at": Clock.stamp(Date().addingTimeInterval(20))])
        m.answer("p2", accept: true)
        XCTAssertTrue(m.offerSaying("p2"))
        settle(AppModel.stopGuard)   // (SA1) past the guard on the key's second tap
        m.stopOffer("p2")
        XCTAssertFalse(m.offerSaying("p2"), "STOP before the sound left the key reading STOP")
        receive(m, ["type": "speak", "id": "p2", "text": "the room line", "agent": "gregorovich"])
        XCTAssertEqual(m.cards.first { $0.id == "p2" }?.speech, .stopped)
        XCTAssertFalse(m.speechOn)
        XCTAssertEqual(m.sayingOffers.map(\.id), [])
        settle(2.5)
        XCTAssertEqual(m.cards.first { $0.id == "p2" }?.speech, .stopped, "the line was voiced after all")
        XCTAssertTrue(wait(5) { server.reacts("p2") == ["keep", "stop"] }, "sent \(server.reacts("p2"))")
    }

    /// (w16, CO1) SAY OUT LOUD pressed with the link down: its keep waits unsent, and after `keepWait` the engine takes
    /// it back and the key reads SAY OUT LOUD again, so the line is never voiced long after the press; nothing reached
    /// the server. (F61) A STOP before the sound goes with the keep taken back: the next press is a press again.
    @MainActor func testSayItTappedWithTheLinkDownIsTakenBackAndTakesATapAgain() throws {
        let server = try ChatServer(naming: false)
        defer { server.close() }
        let m = started(server)
        m.keepWait = 1
        receive(m, ["type": "proposal", "id": "p1", "agent": "gregorovich", "text": "the tide table is wrong",
                    "emitted_at": Clock.stamp(), "expires_at": Clock.stamp(Date().addingTimeInterval(120))])
        m.answer("p1", accept: true)
        XCTAssertEqual(m.proposals.first { $0.id == "p1" }?.answer, true)
        XCTAssertTrue(m.offerSaying("p1"))
        XCTAssertTrue(wait(5) { m.proposals.first { $0.id == "p1" }?.answer == nil },
                      "SAY OUT LOUD's unsent keep was not taken back")
        XCTAssertFalse(m.offerSaying("p1"), "the key still read STOP after its keep was taken back")
        XCTAssertEqual(server.reacts("p1"), [], "a keep reached the server")

        m.answer("p1", accept: true)
        settle(AppModel.stopGuard)   // (SA1) past the guard on the key's second tap
        m.stopOffer("p1")
        XCTAssertTrue(wait(5) { m.proposals.first { $0.id == "p1" }?.answer == nil }, "the second keep stayed")
        settle(AppModel.stopGuard)   // (SA1) a new press, not the second tap of his STOP
        m.answer("p1", accept: true)
        XCTAssertTrue(m.offerSaying("p1"), "a stop before the sound outlived its keep taken back")
        XCTAssertEqual(server.reacts("p1"), [], "a keep reached the server")
    }

    /// (w16, CO4) The phone's hello says it takes back a keep it could not send (`keep_wait`, in seconds): only to such
    /// a phone does the server offer a typed line for 2 minutes.
    @MainActor func testTheHelloSaysThePhoneTakesBackAKeepItCouldNotSend() throws {
        let server = try ChatServer()
        defer { server.close() }
        _ = started(server)
        XCTAssertEqual(server.starts.first?["keep_wait"] as? Double, SessionEngine.keepWait)
        XCTAssertEqual(AppModel.keepWaitDefault, SessionEngine.keepWait, "the hello says one wait and the app keeps another")
    }

    /// (w16, CO5) A line whose SAY IT was pressed longer ago than `keepWait` and `keepSlack` more is never said when its
    /// `speak` comes at last (a keep sent late on a reconnect and then owed on, or one already in a socket that
    /// stalled): it reads NOT SAID, and the same `speak` again is not said either. A line in time is said.
    @MainActor func testALineWhoseSayItWasPressedLongAgoIsNeverSaid() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        m.keepWait = 0.2
        m.keepSlack = 0.3
        card(m, "c1")
        XCTAssertTrue(m.ask("Say out loud: the tide table is wrong", on: "c1"))
        let ref = try XCTUnwrap(m.threads["c1"]?.waiting)
        receive(m, ["type": "proposal", "id": "p1", "agent": "gregorovich", "text": "the tide table is wrong",
                    "ref": ref, "emitted_at": Clock.stamp(), "expires_at": Clock.stamp(Date().addingTimeInterval(120))])
        let offer = try XCTUnwrap(m.threads["c1"]?.messages.last)
        m.answer("p1", accept: true)
        settle(1.0)
        let late: [String: Any] = ["type": "speak", "id": "p1", "text": "the tide table is wrong", "agent": "gregorovich"]
        receive(m, late)
        receive(m, ["type": "event", "kind": "proposal_closed", "proposal_id": "p1", "reason": "accepted"])
        XCTAssertFalse(m.speechOn, "a line was said a second after its press's bound")
        XCTAssertNil(m.cards.first { $0.id == "p1" }, "a line too late became a spoken line")
        XCTAssertEqual(m.offerState(offer), .over, "a line too late does not read NOT SAID")
        receive(m, late)
        XCTAssertFalse(m.speechOn, "the same speak again was said")

        receive(m, ["type": "proposal", "id": "p2", "agent": "gregorovich", "text": "the room line",
                    "emitted_at": Clock.stamp(), "expires_at": Clock.stamp(Date().addingTimeInterval(20))])
        m.answer("p2", accept: true)
        receive(m, ["type": "speak", "id": "p2", "text": "the room line", "agent": "gregorovich"])
        XCTAssertTrue(m.speechOn, "a line in time was not said")
    }

    /// (w16, CO5; the Merge Captain's follow-up 2) The press time is kept with the feed, so the bound outlives a kill:
    /// after the relaunch (nothing in the app's memory survives), a `speak` for a line whose SAY IT was pressed longer
    /// ago than `keepWait` and `keepSlack` more is never said; a line pressed after the relaunch, in time, is.
    @MainActor func testThePressTimeOutlivesARelaunch() throws {
        let server = try ChatServer()
        defer { server.close() }
        var first: AppModel? = started(server)
        receive(first!, ["type": "proposal", "id": "p1", "agent": "gregorovich", "text": "the tide table is wrong",
                         "emitted_at": Clock.stamp(), "expires_at": Clock.stamp(Date().addingTimeInterval(120))])
        first!.answer("p1", accept: true)
        XCTAssertTrue(wait(5) { server.reacts("p1") == ["keep"] }, "the press sent \(server.reacts("p1"))")
        try kill(&first)

        let next = AppModel(config: config(server))
        next.launched()
        next.resumeLeftOpen()
        next.keepWait = 0.2
        next.keepSlack = 0.3
        settle(0.8)
        receive(next, ["type": "speak", "id": "p1", "text": "the tide table is wrong", "agent": "gregorovich"])
        XCTAssertFalse(next.speechOn, "after a relaunch a line was said past its press's bound")
        XCTAssertNil(next.cards.first { $0.id == "p1" }, "after a relaunch a line too late became a spoken line")

        receive(next, ["type": "proposal", "id": "p2", "agent": "gregorovich", "text": "the room line",
                       "emitted_at": Clock.stamp(), "expires_at": Clock.stamp(Date().addingTimeInterval(20))])
        next.answer("p2", accept: true)
        receive(next, ["type": "speak", "id": "p2", "text": "the room line", "agent": "gregorovich"])
        XCTAssertTrue(next.speechOn, "after a relaunch a line in time was not said")
    }

    /// (w16, CO5; the Merge Captain's follow-up) A press saved before a relaunch whose keep never reached the server:
    /// the server offers the line again, and the phone forgets the press, so an accept on the glasses long after it is
    /// said, not NOT SAID.
    @MainActor func testAnOfferMadeAgainAfterARelaunchForgetsTheSavedPress() throws {
        let server = try ChatServer()
        defer { server.close() }
        var first: AppModel? = started(server)
        let offer: [String: Any] = ["type": "proposal", "id": "p1", "agent": "gregorovich", "text": "the tide table is wrong",
                                    "emitted_at": Clock.stamp(), "expires_at": Clock.stamp(Date().addingTimeInterval(120))]
        receive(first!, offer)
        first!.answer("p1", accept: true)
        try kill(&first)

        let next = AppModel(config: config(server))
        next.launched()
        next.resumeLeftOpen()
        next.keepWait = 0.2
        next.keepSlack = 0.3
        receive(next, offer)                                      // the server never had the keep: offered again
        settle(0.8)
        receive(next, ["type": "speak", "id": "p1", "text": "the tide table is wrong", "agent": "gregorovich"])
        XCTAssertTrue(next.speechOn, "a line offered again after a relaunch and accepted elsewhere was not said")
    }

    /// (w16, CO2; Astra's cases) Proposal ids start again at p1 in every session: an earlier session's p1 on a page,
    /// expired or said, never hides this session's p1 waiting elsewhere (the bar shows `ASK WAITING · CLOSE`), and this
    /// session's p1 drawn in the page's conversation does hide it.
    @MainActor func testAnEarlierSessionsOfferNeverHidesANewOfferWithTheSameNumber() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        let sid = try XCTUnwrap(m.sessionID)
        let earlier = "20261203-090000-aaaaaa"
        func message(_ session: String) throws -> ChatMessage {
            try JSONDecoder().decode(ChatMessage.self, from: Data(
                #"{"id":"\#(session)/p1","role":"agent","text":"the tide table is wrong","at":0,"offer":"p1"}"#.utf8))
        }
        receive(m, ["type": "proposal", "id": "p1", "agent": "gregorovich", "text": "the room line",
                    "emitted_at": Clock.stamp(), "expires_at": Clock.stamp(Date().addingTimeInterval(20))])
        let old = try message(earlier)
        XCTAssertEqual(m.offerState(old), .over)
        XCTAssertTrue(m.asksElsewhere([old]), "an earlier session's expired p1 hid this session's p1")
        m.earlierCards[earlier] = [Card(id: "p1", kind: "said", text: "the tide table is wrong", emittedAt: Date(),
                                        person: nil, photoURL: nil, agent: .gregorovich, speech: .said)]
        XCTAssertEqual(m.offerState(old), .said)
        XCTAssertTrue(m.asksElsewhere([old]), "an earlier session's said p1 hid this session's p1")
        let mine = try message(sid)
        guard case .waiting? = m.offerState(mine) else { return XCTFail("this session's p1 on the page is not open") }
        XCTAssertFalse(m.asksElsewhere([old, mine]), "this session's p1 drawn on the page still showed the tag")
        XCTAssertEqual(m.openOffers([old, mine]), ["p1"])
    }

    // MARK: item 4: MORE

    /// F4: off the record nothing is asked, and MORE's place says so; back on the record with the page open it is
    /// asked; it never says it is coming when nothing was asked. After a failure, the record coming back with the
    /// page open asks again; with the page closed, nothing is asked.
    @MainActor func testMoreIsAskedWhenTheRecordComesBackAndNeverSaysComingUnasked() throws {
        let server = try ChatServer(naming: false)
        defer { server.close() }
        let m = started(server)
        card(m, "c1")
        XCTAssertNotEqual(CardBody.moreWaiting(nil, onRecord: true, agent: .gregorovich).value, "coming",
                          "nothing asked, and it says more is coming")
        XCTAssertEqual(CardBody.moreWaiting(nil, onRecord: false, agent: .gregorovich).value, "off")
        m.toggleRecord()
        m.openPage("c1")
        XCTAssertNil(m.mores["c1"], "off the record MORE was asked")
        m.toggleRecord()
        guard case .coming? = m.mores["c1"] else { return XCTFail("back on the record with the page open, MORE was not asked: \(String(describing: m.mores["c1"]))") }
        XCTAssertEqual(CardBody.moreWaiting(m.mores["c1"], onRecord: true, agent: .gregorovich).value, "coming")

        receive(m, ["type": "more", "id": "c1", "error": "late"])
        XCTAssertEqual(m.mores["c1"], .failed("it took too long"))
        m.toggleRecord()
        m.toggleRecord()
        guard case .coming? = m.mores["c1"] else { return XCTFail("after a failure the record came back and MORE was not asked again") }

        receive(m, ["type": "more", "id": "c1", "error": "late"])
        m.closePage()
        m.toggleRecord()
        m.toggleRecord()
        XCTAssertEqual(m.mores["c1"], .failed("it took too long"), "with the page closed MORE was asked")
    }

    // MARK: item 5: the author of a saved message

    /// A5: each message keeps the agent it was asked of or answered by, kept with the conversation; the page's heads
    /// and the feed's line name that agent, whatever agent the screen has now.
    @MainActor func testASavedMessageKeepsItsAuthor() throws {
        let server = try ChatServer(naming: false)
        defer { server.close() }
        let m = started(server)
        card(m, "c1")
        XCTAssertTrue(m.ask("Why noon?", on: "c1"))
        let ref = try XCTUnwrap(m.threads["c1"]?.waiting)
        card(m, "c2", kind: "answer", extra: ["ref": ref])
        let thread = try XCTUnwrap(m.threads["c1"])
        XCTAssertEqual(thread.messages.map(\.agent), ["gregorovich", "gregorovich"])

        let saved = try JSONDecoder().decode(ChatThread.self, from: JSONEncoder().encode(thread))
        XCTAssertEqual(saved.messages.map { $0.author }, [.gregorovich, .gregorovich], "the author was not kept")
        XCTAssertEqual(FeedCard.threadWords(saved, agent: .phosphor).lead, "GregorOvich · 1 reply")
        XCTAssertTrue(CardPage.head(saved.messages[0], fallback: .phosphor).hasPrefix("You → GregorOvich · "))
        XCTAssertTrue(CardPage.head(saved.messages[1], fallback: .phosphor).hasPrefix("GregorOvich · "))

        // A message saved before authors were kept names the agent on screen, as before.
        let old = try JSONDecoder().decode(ChatMessage.self, from: Data(
            #"{"id":"q0","role":"agent","text":"Old.","at":0}"#.utf8))
        XCTAssertNil(old.author)
        XCTAssertTrue(CardPage.head(old, fallback: .phosphor).hasPrefix("Phosphor · "))
    }

    // MARK: after 0.8: the link (the Merge Captain's follow-ups)

    /// A question sent again on a new link goes after the audio recorded before it, at the barrier it was first queued
    /// at, never at 0: a new link may resume from an earlier sample (`resumed`'s `next_sample`), and then that audio
    /// reaches the server again before the question. When the server already has that audio, it goes at once.
    @MainActor func testAQuestionSentAgainOnANewLinkGoesAfterTheAudioBeforeIt() throws {
        let server = try FakeServer()
        defer { server.close() }
        let m = AppModel(config: config(url: server.url))
        m.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && m.capturing }, "the session never started")
        let start = server.hellos[0]
        server.name(start, as: "w13-barrier")
        server.status(start)
        XCTAssertTrue(wait(10) { m.link == .live }, "the session never went live")
        settle(1.5)
        XCTAssertTrue(m.ask("Who is speaking now?", on: nil))
        XCTAssertTrue(wait(10) { server.heard(start).contains { $0.type == "say" } }, "the question never went")
        let first = server.heard(start)
        let barrier = Self.reached(first[..<first.firstIndex { $0.type == "say" }!])
        XCTAssertGreaterThanOrEqual(barrier, 16_000, "the control failed: the question went after \(barrier) samples")

        // A new link resumed from sample 0: the question goes again only once the audio up to its barrier has.
        server.drop(start)
        XCTAssertTrue(wait(10) { server.greetings.count == 2 }, "the app never said hello again after a lost link")
        XCTAssertEqual(server.greetings[1]["type"] as? String, "resume")
        server.send(#"{"type":"resumed","session_id":"w13-barrier","next_sample":0,"paused_spans":[]}"#,
                    to: "w13-barrier")
        server.status("w13-barrier")
        XCTAssertTrue(wait(10) { server.heard("w13-barrier").contains { $0.type == "say" } },
                      "the question did not go again on the new link")
        let second = server.heard("w13-barrier")
        let at = try XCTUnwrap(second.firstIndex { $0.type == "say" })
        XCTAssertEqual(second.first { $0.type == "audio" }?.sample, 0, "the control failed: the link did not resend from 0")
        let before = Self.reached(second[..<at])
        XCTAssertGreaterThanOrEqual(before, barrier, "on a link resumed from 0 the question went again after \(before) "
                                    + "samples, ahead of the \(barrier) recorded before it")

        // A new link whose server has that audio: the question goes at once, ahead of any audio.
        server.drop("w13-barrier")
        XCTAssertTrue(wait(10) { server.greetings.count == 3 }, "the app never said hello a third time")
        let mark = server.heard("w13-barrier").count
        server.send(#"{"type":"resumed","session_id":"w13-barrier","next_sample":\#(barrier),"paused_spans":[]}"#,
                    to: "w13-barrier")
        server.status("w13-barrier")
        XCTAssertTrue(wait(10) { server.heard("w13-barrier").dropFirst(mark).contains { $0.type == "say" } },
                      "the question did not go again on the third link")
        // (w18) `prefs` goes first on every link (*(w20)* then the gate's `decide`); they carry no audio and no
        // question, so the order is read without them.
        let third = Array(server.heard("w13-barrier").dropFirst(mark))
            .filter { $0.type != "prefs" && $0.type != "decide" }
        XCTAssertEqual(third.first?.type, "say", "with the audio before it on the server, the question waited: "
                       + "\(third.prefix(3).map(\.type))")
        XCTAssertEqual(third.first { $0.type == "audio" }?.sample, UInt64(barrier),
                       "the control failed: the third link did not resend from the question's barrier")
    }

    /// MORE still waiting when the link drops goes again on the next link, once, and its answer lands on the card's
    /// page once. Answered, failed (an `error` in its `more`) or given up (its wait ran out), it never goes again.
    @MainActor func testAMoreStillWaitingGoesAgainOnANewLinkUntilItIsAnswered() throws {
        let server = try ChatServer()
        defer { server.close() }
        let m = started(server)
        for id in ["c1", "c2", "c3"] {
            server.send(#"{"type":"card","id":"\#(id)","kind":"fact","text":"The first cut is at noon.","emitted_at":"\#(Clock.stamp())"}"#)
        }
        XCTAssertTrue(wait(5) { ["c1", "c2", "c3"].allSatisfy { id in m.cards.contains { $0.id == id } } })
        m.feedMovedAt = nil
        m.openPage("c1")
        guard case .coming? = m.mores["c1"] else { return XCTFail("MORE was not asked when its page opened") }
        XCTAssertTrue(wait(5) { server.mores("c1").count == 1 }, "MORE never went out")
        let first = server.mores("c1")[0]

        server.drop()
        XCTAssertTrue(wait(10) { server.mores("c1").count == 2 }, "MORE did not go again on the new link")
        XCTAssertNotEqual(server.mores("c1")[1].link, first.link, "it went again on the same link")
        settle(1)
        XCTAssertEqual(server.mores("c1").count, 2, "MORE went twice on one link")
        guard case .coming? = m.mores["c1"] else { return XCTFail("the link dropped and MORE no longer waits") }

        let text = "The cut moved to noon for the tide."
        server.send(#"{"type":"more","id":"c1","text":"\#(text)","emitted_at":"\#(Clock.stamp())"}"#)
        XCTAssertTrue(wait(5) { m.mores["c1"] == .here(text) }, "the answer never landed on the card's page")

        m.openPage("c2")
        XCTAssertTrue(wait(5) { server.mores("c2").count == 1 }, "MORE on the second card never went out")
        server.send(#"{"type":"more","id":"c2","error":"late"}"#)
        XCTAssertTrue(wait(5) { m.mores["c2"] == .failed("it took too long") }, "MORE's failure never reached the page")

        m.moreWait = 0.6
        m.openPage("c3")
        XCTAssertTrue(wait(5) { server.mores("c3").count == 1 }, "MORE on the third card never went out")
        XCTAssertTrue(wait(3) { m.mores["c3"] == .failed("no answer from the server") }, "MORE was never given up")

        let links = server.links
        server.drop()
        XCTAssertTrue(wait(10) { server.links > links && m.link == .live }, "the next link never came up")
        settle(1)
        XCTAssertEqual(server.mores("c1").count, 2, "an answered MORE went again")
        XCTAssertEqual(server.mores("c2").count, 1, "a failed MORE went again")
        XCTAssertEqual(server.mores("c3").count, 1, "a MORE given up went again")
        XCTAssertEqual(m.mores["c1"], .here(text), "the answer left the card's page")
        LocalSession.flushFeeds()
        let kept = LocalSession.feed(of: try XCTUnwrap(m.sessionID)).cards
        XCTAssertEqual(kept.filter { $0.more == text }.count, 1, "the answer is not kept once, with its card")
    }

    // MARK: helpers

    /// The furthest sample the audio frames among `heard` reached.
    private static func reached(_ heard: ArraySlice<FakeServer.Heard>) -> Int {
        Int(heard.filter { $0.type == "audio" }.map { $0.sample + UInt64($0.count) }.max() ?? 0)
    }

    /// The app is killed: nothing in its memory survives (its engine goes with it; its open link stays open and says
    /// nothing more).
    @MainActor private func kill(_ model: inout AppModel?) throws {
        weak var gone = model
        model = nil
        XCTAssertTrue(wait(5) { gone == nil }, "the killed model stayed in memory")
    }

    /// Runs the main loop (the engines report there) until `condition` holds, at most `seconds`.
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

    /// A 440 Hz tone, 16 kHz mono, as a WAV file (W10Probes' room).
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

/// A WebSocket server on 127.0.0.1 playing as much of the server's side as a question needs: a `start` is named at
/// once (`started` and `status`; `naming` off: never, until `nameAll`), a `resume` answered (`resumed`, `status`);
/// every text message the app sends is kept with its link's number (1, 2, ... in the order the links came). Audio is
/// taken and never acknowledged. `send` goes on the newest link; `drop` cuts every link.
final class ChatServer: @unchecked Sendable {
    struct Failed: Error {}
    struct Sent {
        let link: Int
        let message: [String: Any]
    }

    let naming: Bool
    private let queue = DispatchQueue(label: "com.gregorovich.familiar.probes.chat-server")
    private let listener: NWListener
    private let lock = NSLock()
    private var connections: [(link: Int, connection: NWConnection)] = []
    private var received: [Sent] = []
    private var started: [String: String] = [:]
    private var count = 0
    private(set) var port: UInt16 = 0

    init(naming: Bool = true) throws {
        self.naming = naming
        let parameters = NWParameters.tcp
        let websocket = NWProtocolWebSocket.Options()
        websocket.autoReplyPing = true
        parameters.defaultProtocolStack.applicationProtocols.insert(websocket, at: 0)
        parameters.requiredLocalEndpoint = .hostPort(host: .ipv4(.loopback), port: .any)
        let listener = try NWListener(using: parameters)
        let ready = DispatchSemaphore(value: 0)
        listener.stateUpdateHandler = { state in
            switch state {
            case .ready, .failed, .cancelled: ready.signal()
            default: break
            }
        }
        self.listener = listener
        listener.newConnectionHandler = { [weak self] connection in self?.accept(connection) }
        listener.start(queue: queue)
        guard ready.wait(timeout: .now() + 5) == .success, let port = listener.port?.rawValue, port != 0 else {
            listener.cancel()
            throw Failed()
        }
        self.port = port
    }

    deinit { close() }

    var url: URL { URL(string: "ws://127.0.0.1:\(port)/ws")! }

    /// How many links have come.
    var links: Int { lock.withLock { count } }

    /// Every `start` hello, in order.
    var starts: [[String: Any]] { lock.withLock { received.filter { $0.message["type"] as? String == "start" }.map(\.message) } }

    /// Every `say` the app sent with this ref, in order, with its link.
    func says(_ ref: String) -> [Sent] {
        lock.withLock { received.filter { $0.message["type"] as? String == "say" && $0.message["ref"] as? String == ref } }
    }

    /// (w16, F61) The verdicts of every `react` the app sent on `id`, in order.
    func reacts(_ id: String) -> [String] {
        lock.withLock {
            received.filter { $0.message["type"] as? String == "react" && $0.message["id"] as? String == id }
                .compactMap { $0.message["verdict"] as? String }
        }
    }

    /// (F61, the second step) Every `say_aloud` the app sent for card `id`, in order.
    func aloud(_ id: String) -> [[String: Any]] {
        lock.withLock {
            received.filter { $0.message["type"] as? String == "say_aloud" && $0.message["id"] as? String == id }
                .map(\.message)
        }
    }

    /// (F61, the second step) Whether the app sent a `spoken` receipt for line `id`.
    func spoken(_ id: String) -> Bool {
        lock.withLock { received.contains { $0.message["type"] as? String == "spoken" && $0.message["id"] as? String == id } }
    }

    /// Every `more` the app sent for this card, in order, with its link.
    func mores(_ id: String) -> [Sent] {
        lock.withLock { received.filter { $0.message["type"] as? String == "more" && $0.message["id"] as? String == id } }
    }

    /// Sends `text` on the newest link: the newest connection the app has spoken on. *(train 40)* The app also fetches
    /// his card over plain HTTP from this host when the link comes up (W13 My Card's `refreshCard`); that request is a
    /// connection here too, and must never be taken for the session's link.
    func send(_ text: String) {
        guard let newest = lock.withLock({ () -> NWConnection? in
            let spoke = Set(received.map(\.link))
            return connections.last(where: { spoke.contains($0.link) })?.connection
        }) else { return }
        write(text, on: newest)
    }

    /// Names every session that said hello with a `start` so far: `started` with `id`, then `status`, on every link.
    func nameAll(as id: String) {
        let all = lock.withLock { connections.map(\.connection) }
        for connection in all {
            write(#"{"type":"started","session_id":"\#(id)","next_sample":0}"#, on: connection)
            write(Self.status(id), on: connection)
        }
    }

    /// Cuts every link: the app finds itself offline and comes back.
    func drop() {
        let all = lock.withLock { () -> [NWConnection] in
            defer { connections = [] }
            return connections.map(\.connection)
        }
        all.forEach { $0.cancel() }
    }

    func close() {
        listener.cancel()
        let all = lock.withLock { connections.map(\.connection) }
        all.forEach { $0.cancel() }
    }

    /// (N8) The spend its `status` carries: a mark that the model has taken it in.
    static let helloSpend = 0.0001

    private static func status(_ id: String) -> String {
        #"{"type":"status","session_id":"\#(id)","mode":"casual","ai_out":false,"spend_usd":\#(helloSpend)}"#
    }

    private func accept(_ connection: NWConnection) {
        let link = lock.withLock { () -> Int in
            count += 1
            connections.append((count, connection))
            return count
        }
        connection.start(queue: queue)
        receive(connection, link: link)
    }

    private func receive(_ connection: NWConnection, link: Int) {
        connection.receiveMessage { [weak self] data, context, _, error in
            guard let self, error == nil else { return }
            let metadata = context?.protocolMetadata(definition: NWProtocolWebSocket.definition)
                as? NWProtocolWebSocket.Metadata
            if metadata?.opcode == .text, let data,
               let message = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] {
                self.lock.withLock { self.received.append(Sent(link: link, message: message)) }
                self.answer(message, on: connection)
            }
            self.receive(connection, link: link)
        }
    }

    private func answer(_ message: [String: Any], on connection: NWConnection) {
        switch message["type"] as? String {
        case "start":
            guard naming else { return }
            let startID = message["start_id"] as? String ?? ""
            let id = lock.withLock { () -> String in
                if let id = started[startID] { return id }
                let id = "s-chat-\(started.count + 1)"
                started[startID] = id
                return id
            }
            write(#"{"type":"started","session_id":"\#(id)","next_sample":0}"#, on: connection)
            write(Self.status(id), on: connection)
        case "resume":
            let id = message["session_id"] as? String ?? ""
            write(#"{"type":"resumed","session_id":"\#(id)","next_sample":0,"paused_spans":[]}"#, on: connection)
            write(Self.status(id), on: connection)
        default:
            break
        }
    }

    private func write(_ text: String, on connection: NWConnection) {
        let metadata = NWProtocolWebSocket.Metadata(opcode: .text)
        let context = NWConnection.ContentContext(identifier: "message", metadata: [metadata])
        connection.send(content: Data(text.utf8), contentContext: context, isComplete: true,
                        completion: .contentProcessed { _ in })
    }
}
