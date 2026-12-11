import SwiftUI
import UIKit
import XCTest

/// (d3; the Captain, Sun Dec 6, 1:26 AM) An ask to strike only offers: a `notice` carrying `strike` `{id, from, to}`.
/// The phone draws STRIKE under it (`strike.offer`), in the feed, on the card's page, and under the offer in the
/// conversation where he typed the ask; his tap sends `strike` `{id}` once, on the link that is up, and the row reads
/// STRIKING until the `strike` event struck the span, which takes the offer's card with it. With the server's switch
/// off (no `status.strike`) there is no key. A tap with no link takes nothing and keeps nothing for a later link; a tap
/// out on a link that dropped before the strike came is his to tap again. Every line here is made up.
///
/// The live session is a real Start against a `FakeServer`, which answers nothing until told.
final class D3StrikeKeyProbes: XCTestCase {
    private var room: URL!
    private let session = "d3-strike-key"
    private let offer = StrikeOffer(id: "k5e1f0a2c", from: 12.5, to: 75.25)

    override func setUpWithError() throws {
        try super.setUpWithError()
        room = try W18.setUp("d3-strike-key")
    }

    override func tearDown() {
        W18.tearDown(room)
        super.tearDown()
    }

    /// A model whose session the server named, live, with the switch as given.
    @MainActor private func live(_ server: FakeServer, strike: Bool) throws -> (AppModel, String) {
        try W18.enableAccessibility()
        let m = AppModel(config: W18.config(room, server: server.url))
        m.startSession()
        XCTAssertTrue(W18.wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        let start = try XCTUnwrap(server.hellos.first)
        server.name(start, as: session)
        status(server, start, strike: strike)
        XCTAssertTrue(W18.wait(10) { m.sessionID == self.session && m.link == .live && m.strikeOn == strike },
                      "the session was never named and live")
        return (m, start)
    }

    /// Starts a session on `m` (another after an End), names it `id` and lets it send, with the switch as given: its
    /// hello's key on the server.
    @MainActor private func start(_ m: AppModel, on server: FakeServer, as id: String, strike: Bool) throws -> String {
        let before = server.hellos.count
        m.startSession()
        XCTAssertTrue(W18.wait(10) { server.hellos.count > before }, "\(id) never reached the server")
        let start = try XCTUnwrap(server.hellos.last)
        server.name(start, as: id)
        status(server, start, strike: strike)
        XCTAssertTrue(W18.wait(10) { m.sessionID == id && m.link == .live && m.strikeOn == strike },
                      "\(id) was never named and live")
        return start
    }

    /// A kept card's id, as its message has it.
    private func id(_ stored: LocalSession.StoredCard) -> String? {
        ((try? JSONSerialization.jsonObject(with: Data(stored.msg.utf8))) as? [String: Any])?["id"] as? String
    }

    private func status(_ server: FakeServer, _ to: String, strike: Bool) {
        var status: [String: Any] = ["type": "status", "ai_out": false, "mode": "casual", "spend_usd": 0.0]
        if strike { status["strike"] = true }
        server.send(status, to: to)
    }

    @MainActor private func receive(_ m: AppModel, _ message: [String: Any]) {
        m.received(try! JSONSerialization.data(withJSONObject: message))
    }

    /// The offer's notice, as the server shows it ("Strike 2:14:05 to 2:15:08 PM?").
    private func offerCard(_ id: String, ref: String? = nil, offer: StrikeOffer? = nil) -> [String: Any] {
        let offer = offer ?? self.offer
        var card: [String: Any] = ["type": "card", "id": id, "kind": "notice", "text": "Strike 2:14:05 to 2:15:08 PM?",
                                   "emitted_at": Clock.stamp(Date()),
                                   "strike": ["id": offer.id, "from": offer.from, "to": offer.to]]
        if let ref { card["ref"] = ref }
        return card
    }

    /// Every `strike` the app sent, on every link (a link's messages are kept under its hello's id).
    private func strikes(_ server: FakeServer, _ ids: String...) -> [[String: Any]] {
        ids.flatMap { server.messages($0) }.filter { $0["type"] as? String == "strike" }
    }

    @MainActor private func value(_ id: String, in window: UIWindow) -> String? {
        W18.element(id, in: window)?.accessibilityValue
    }

    /// STRIKE in the feed sends `{"type": "strike", "id": <offer>}` once; the row reads STRIKING there and on the
    /// card's page, and a second tap sends nothing. The `strike` event over the offer's span takes the card.
    @MainActor func testTheKeySendsItsStrikeOnceAndTheOfferGoesWithTheSpan() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, start) = try live(server, strike: true)
        receive(m, ["type": "card", "id": "c3", "kind": "fact", "text": "Ferries ran hourly in the spring.",
                    "emitted_at": Clock.stamp(Date())])
        receive(m, offerCard("c4"))
        m.feedMovedAt = nil
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "c4" }, "the offer is not in the feed")
        XCTAssertEqual(entry.card.strike, offer)
        XCTAssertNil(m.feed.first { $0.card.id == "c3" }?.card.strike, "a card that offers nothing has an offer")

        let feed = W18.host(FeedCard(entry: entry, model: m))
        W18.settle(0.3)
        XCTAssertEqual(value("strike.offer", in: feed), "open", "no STRIKE on the offer in the feed")
        XCTAssertTrue(try XCTUnwrap(W18.element("strike.offer", in: feed)).accessibilityActivate())
        XCTAssertTrue(W18.wait(5) { self.strikes(server, start).count == 1 }, "STRIKE sent no strike")
        XCTAssertEqual(strikes(server, start).first as? [String: String], ["type": "strike", "id": offer.id])
        W18.settle(0.3)
        XCTAssertEqual(value("strike.offer", in: feed), "sent", "the row does not read STRIKING once sent")
        feed.isHidden = true

        let page = W18.host(CardBody(card: entry.card, model: m, key: entry.key))
        W18.settle(0.3)
        XCTAssertEqual(value("strike.offer", in: page), "sent", "the card's page offers STRIKE again")
        m.strike(offer, key: entry.key, emitted: entry.card.emittedAt, onPage: true, drawn: .open)   // a second tap
        W18.settle(0.5)
        XCTAssertEqual(strikes(server, start).count, 1, "a second tap sent a second strike")
        page.isHidden = true

        receive(m, ["type": "event", "id": "e8", "kind": "strike", "at": Clock.stamp(Date()), "from": offer.from,
                    "to": offer.to, "lines": [], "words": [], "cards": ["c4"], "refs": []])
        XCTAssertNil(m.cards.first { $0.id == "c4" }, "the offer stayed after its strike")
        XCTAssertNotNil(m.cards.first { $0.id == "c3" }, "a card outside the strike went")
        XCTAssertEqual(m.strikeState(offer, key: "c4", emitted: entry.card.emittedAt), .struck)
    }

    /// With the server's switch off, an offer (which such a server never sends) has no key, and a tap sends nothing.
    @MainActor func testWithTheSwitchOffAnOfferHasNoKey() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, start) = try live(server, strike: false)
        receive(m, offerCard("c4"))
        m.feedMovedAt = nil
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "c4" })
        XCTAssertNil(m.strikeState(offer, key: entry.key, emitted: entry.card.emittedAt))
        let feed = W18.host(FeedCard(entry: entry, model: m))
        W18.settle(0.3)
        XCTAssertNil(W18.element("strike.offer", in: feed), "STRIKE with the switch off")
        feed.isHidden = true
        let page = W18.host(CardBody(card: entry.card, model: m, key: entry.key))
        W18.settle(0.3)
        XCTAssertNil(W18.element("strike.offer", in: page), "STRIKE on the page with the switch off")
        page.isHidden = true
        m.strike(offer, key: entry.key, emitted: entry.card.emittedAt, onPage: false, drawn: .open)
        W18.settle(0.5)
        XCTAssertEqual(strikes(server, start).count, 0, "a strike went with the switch off")
    }

    /// With no link the row reads NO LINK and a tap sends nothing, then or on the next link; a tap out on a link that
    /// dropped before its strike came reads STRIKE again on the next link, and goes again on his tap. An offer older
    /// than the server keeps one reads OFFER LAPSED at his tap, and nothing goes.
    @MainActor func testATapWithNoLinkIsKeptForNoLaterLink() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, start) = try live(server, strike: true)
        receive(m, offerCard("c4"))
        m.feedMovedAt = nil
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "c4" })
        let at = entry.card.emittedAt

        m.strike(offer, key: entry.key, emitted: at, onPage: false, drawn: .open)
        XCTAssertTrue(W18.wait(5) { self.strikes(server, start).count == 1 }, "STRIKE sent no strike")
        server.drop(start)
        XCTAssertTrue(W18.wait(10) { m.link != .live }, "the link never dropped")
        XCTAssertEqual(m.strikeState(offer, key: entry.key, emitted: at), .offline,
                       "a tap out on a lost link still reads STRIKING")
        m.strike(offer, key: entry.key, emitted: at, onPage: false, drawn: .offline)
        m.strike(offer, key: entry.key, emitted: at, onPage: false, drawn: .open)   // drawn before the drop
        XCTAssertEqual(m.strikeState(offer, key: entry.key, emitted: at), .offline, "a tap with no link was taken")

        XCTAssertTrue(W18.wait(10) { server.greetings.count == 2 }, "the app never said hello again")
        server.send(#"{"type":"resumed","session_id":"\#(session)","next_sample":0}"#, to: session)
        status(server, session, strike: true)
        XCTAssertTrue(W18.wait(10) { m.link == .live }, "the next link never came up")
        W18.settle(1.0)
        XCTAssertEqual(strikes(server, start, session).count, 1, "a tap with no link went on the next one")
        XCTAssertEqual(m.strikeState(offer, key: entry.key, emitted: at), .open)
        m.strike(offer, key: entry.key, emitted: at, onPage: false, drawn: .open)
        XCTAssertTrue(W18.wait(5) { self.strikes(server, session).count == 1 }, "STRIKE again sent nothing")

        let old = StrikeOffer(id: "k0ld0ffer", from: 1, to: 61)
        let made = Date().addingTimeInterval(-StrikeOffer.life - 5)
        XCTAssertEqual(m.strikeState(old, key: entry.key, emitted: made), .lapsed)
        m.strike(old, key: entry.key, emitted: made, onPage: false, drawn: .open)
        W18.settle(0.5)
        XCTAssertEqual(strikes(server, start, session).count, 2, "a lapsed offer's tap sent a strike")
    }

    /// (5b) A typed line goes with its place, `sample`: the recording's length when he typed it, the audio before it
    /// sent first, so an ask to strike strikes the minute before he typed it however late it reaches the server.
    @MainActor func testATypedLineCarriesItsPlace() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, start) = try live(server, strike: true)
        XCTAssertTrue(W18.wait(10) { server.heard(start).contains { $0.type == "audio" } }, "no audio went")
        XCTAssertTrue(m.ask("delete that", on: nil), "the ask did not go")
        XCTAssertTrue(W18.wait(5) { server.messages(start).contains { $0["type"] as? String == "say" } },
                      "the typed line never reached the server")
        let say = try XCTUnwrap(server.messages(start).last { $0["type"] as? String == "say" })
        let sample = try XCTUnwrap((say["sample"] as? NSNumber)?.uint64Value, "the say carries no place")
        let heard = server.heard(start)
        let at = try XCTUnwrap(heard.firstIndex { $0.type == "say" })
        let before = heard[..<at].filter { $0.type == "audio" }.map { $0.sample + UInt64($0.count) }.max() ?? 0
        XCTAssertGreaterThan(sample, 0)
        XCTAssertEqual(before, sample, "the audio sent before the say does not end at its place")
    }

    /// A typed ask ("delete that") is answered in its conversation by the offer, with STRIKE under it (not "No
    /// answer"); the tap sends the strike, and the offer, a card of the span, leaves the conversation with it.
    @MainActor func testATypedAskIsOfferedInItsConversationWithTheKey() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, start) = try live(server, strike: true)
        XCTAssertTrue(m.ask("delete that", on: nil), "the ask did not go")
        XCTAssertTrue(W18.wait(5) { server.messages(start).contains { $0["type"] as? String == "say" } },
                      "the typed ask never reached the server")
        let say = try XCTUnwrap(server.messages(start).last { $0["type"] as? String == "say" })
        let ref = try XCTUnwrap(say["ref"] as? String)
        let key = try XCTUnwrap(m.page, "the ask opened no conversation")
        receive(m, offerCard("c9", ref: ref))
        XCTAssertNil(m.cards.first { $0.id == "c9" }, "the offer went to the feed, not its conversation")
        let message = try XCTUnwrap(m.threads[key]?.messages.last)
        XCTAssertEqual(message.strike, offer, "the offer in the conversation lost its strike")

        // The row as the page draws it, hosted alone (W21's way: a hostless bundle does not hand a scroll view's
        // content to the accessibility walk).
        let index = try XCTUnwrap(m.threads[key]?.messages.count) - 1
        XCTAssertEqual(index, 1, "the offer is not the reply to his ask")
        let window = W18.host(ThreadStrikeRow(message: message, offer: offer, index: index, model: m))
        W18.settle(AppModel.feedGuard)   // Rule 8's guard on a page, whatever moved it last
        XCTAssertEqual(value("strike.offer", in: window), "open", "no STRIKE under the offer in the conversation")
        let row = try XCTUnwrap(W18.element("chat.message.1", in: window))
        XCTAssertEqual(row.accessibilityLabel, "Strike 2:14:05 to 2:15:08 PM?", "the offer reads as no answer")
        XCTAssertTrue(try XCTUnwrap(W18.element("strike.offer", in: window)).accessibilityActivate())
        XCTAssertTrue(W18.wait(5) { self.strikes(server, start).count == 1 }, "STRIKE in the conversation sent nothing")
        receive(m, ["type": "event", "id": "e9", "kind": "strike", "at": Clock.stamp(Date()), "from": offer.from,
                    "to": offer.to, "lines": [], "words": [], "cards": ["c9"], "refs": []])
        W18.settle(0.3)
        XCTAssertEqual(m.strikeState(offer, key: message.id, emitted: message.at), .struck)
        XCTAssertFalse(m.threads[key]?.messages.contains { $0.id == message.id } ?? true,
                       "the offer stayed in its conversation after the strike")
        XCTAssertEqual(value("strike.offer", in: window), "struck", "the row does not read STRUCK after the strike")
        XCTAssertEqual(m.threads[key]?.messages.map(\.text), ["delete that"], "his ask, which strikes nothing, went")
        window.isHidden = true
    }

    /// (the verifier's item 5) CHAT's copies: a question he typed on the listening page in the span is a card of his
    /// own (`yN`), which goes whole with its conversation; an answer to a question on another card's page is a message
    /// `<session>/<card>`, which goes with its card; his question before the span stays. Off the screen and out of the
    /// feed the phone keeps.
    @MainActor func testAStrikeTakesCHATsCopies() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, start) = try live(server, strike: true)
        receive(m, ["type": "card", "id": "c2", "kind": "fact", "text": "Ferries ran hourly in the spring.",
                    "emitted_at": Clock.stamp(Date())])
        XCTAssertTrue(m.ask("Which pier did the ferry leave from?", on: "c2"))               // before the span
        XCTAssertTrue(m.ask("Should I tell her about the brass lamp?", on: nil))             // in it: a card of his own
        let own = try XCTUnwrap(m.page)
        m.closePage()
        XCTAssertTrue(m.ask("Was the lamp worth much?", on: "c2"))                           // in it, on a card's page
        XCTAssertTrue(W18.wait(5) {
            server.messages(start).filter { $0["type"] as? String == "say" }.count == 3 }, "the questions never went")
        let refs = server.messages(start).filter { $0["type"] as? String == "say" }.compactMap { $0["ref"] as? String }
        receive(m, ["type": "card", "id": "c5", "kind": "answer", "text": "From the north pier.", "ref": refs[0],
                    "emitted_at": Clock.stamp(Date())])
        receive(m, ["type": "card", "id": "c6", "kind": "answer", "text": "Tell her when you are alone.",
                    "ref": refs[1], "emitted_at": Clock.stamp(Date())])
        receive(m, ["type": "card", "id": "c7", "kind": "answer", "text": "Brass lamps fetch a lot.", "ref": refs[2],
                    "emitted_at": Clock.stamp(Date())])
        XCTAssertEqual(m.threads["c2"]?.messages.count, 4)
        XCTAssertEqual(m.threads[own]?.messages.count, 2)

        receive(m, ["type": "event", "id": "e9", "kind": "strike", "at": Clock.stamp(Date()), "from": 40.0,
                    "to": 100.0, "lines": [], "words": [], "cards": ["c6", "c7"], "refs": [refs[1], refs[2]]])
        XCTAssertNil(m.cards.first { $0.id == own }, "his own CHAT card of the span stayed")
        XCTAssertNil(m.threads[own], "its conversation stayed")
        XCTAssertEqual(m.threads["c2"]?.messages.map(\.text), ["Which pier did the ferry leave from?",
                                                               "From the north pier."])
        XCTAssertNotNil(m.cards.first { $0.id == "c2" })
        LocalSession.flushFeeds()   // the feed is written on its own queue: read it once the strike's write is done
        let kept = LocalSession.feed(of: session)
        let ids = kept.cards.compactMap {
            ((try? JSONSerialization.jsonObject(with: Data($0.msg.utf8))) as? [String: Any])?["id"] as? String
        }
        XCTAssertFalse(ids.contains(own), "the feed kept on the phone holds his CHAT card of the span")
        let words = kept.cards.flatMap { $0.thread?.messages.map(\.text) ?? [] }
        XCTAssertFalse(words.contains { $0.contains("lamp") }, "the feed kept on the phone holds the span's words")
    }

    /// (Astra's item 3) His questions on an earlier session's card are kept with that session's cards: a strike in this
    /// session that takes the answer there (`<session>/<card>`), a question of his in the span and the wait on it
    /// leaves none of them in that session's feed on the phone, which the next launch reads; his question before the
    /// span and its answer stay.
    @MainActor func testAStrikeTakesAnAnswerFromAnEarlierSessionsConversation() throws {
        let server = try FakeServer()
        defer { server.close() }
        server.acking = true
        let earlier = "d3-strike-earlier"
        let m = AppModel(config: W18.config(room, server: server.url))
        let a = try start(m, on: server, as: earlier, strike: true)
        receive(m, ["type": "card", "id": "c3", "kind": "fact", "text": "Ferries ran hourly in the spring.",
                    "emitted_at": Clock.stamp(Date())])
        m.endSession()
        XCTAssertTrue(W18.wait(5) { m.screen == .start }, "the earlier session never ended")
        let b = try start(m, on: server, as: session, strike: true)
        let key = AppModel.key(earlier, "c3")
        XCTAssertNotNil(m.card(for: key), "the earlier session's card is not in the day")

        XCTAssertTrue(m.ask("Which pier did the ferry leave from?", on: key))   // before the span
        XCTAssertTrue(m.ask("Was the lamp worth much?", on: key))               // in it, answered in it
        XCTAssertTrue(m.ask("Did my cousin sell the brass lamp?", on: key))     // in it, still waiting at the strike
        XCTAssertTrue(W18.wait(5) {
            server.messages(b).filter { $0["type"] as? String == "say" }.count == 3 }, "the questions never went")
        let refs = server.messages(b).filter { $0["type"] as? String == "say" }.compactMap { $0["ref"] as? String }
        receive(m, ["type": "card", "id": "c5", "kind": "answer", "text": "From the north pier.", "ref": refs[0],
                    "emitted_at": Clock.stamp(Date())])
        receive(m, ["type": "card", "id": "c7", "kind": "answer", "text": "Brass lamps fetch a lot.", "ref": refs[1],
                    "emitted_at": Clock.stamp(Date())])
        XCTAssertEqual(m.threads[key]?.messages.count, 5)
        XCTAssertEqual(m.threads[key]?.waiting, refs[2])
        LocalSession.flushFeeds()
        let before = LocalSession.feed(of: earlier).cards.first { id($0) == "c3" }?.thread
        XCTAssertEqual(before?.messages.count, 5, "the control failed: the conversation was not kept with its session")

        receive(m, ["type": "event", "id": "e9", "kind": "strike", "at": Clock.stamp(Date()), "from": 40.0,
                    "to": 100.0, "lines": [], "words": [], "cards": ["c7"], "refs": [refs[1], refs[2]]])
        let stays = ["Which pier did the ferry leave from?", "From the north pier."]
        XCTAssertEqual(m.threads[key]?.messages.map(\.text), stays)
        LocalSession.flushFeeds()
        let thread = try XCTUnwrap(LocalSession.feed(of: earlier).cards.first { id($0) == "c3" }?.thread,
                                   "the earlier session's card lost its conversation")
        XCTAssertEqual(thread.messages.map(\.text), stays,
                       "the earlier session's feed on the phone holds the struck answer or his questions of the span")
        XCTAssertFalse(thread.messages.contains { $0.text.contains("lamp") }, "the span's words stayed on the phone")
        XCTAssertNil(thread.waiting, "the earlier session's feed still waits on a question of the span")
        XCTAssertFalse((LocalSession.feed(of: session).asking ?? []).contains { refs.contains($0.ref) },
                       "this session's feed keeps a question of the span on its way")

        // As the next launch reads the day: a Start reads the earlier sessions from the phone's own files.
        m.endSession()
        XCTAssertTrue(W18.wait(5) { m.screen == .start }, "the session never ended")
        let c = try start(m, on: server, as: "d3-strike-next", strike: true)
        XCTAssertEqual(m.threads[key]?.messages.map(\.text), stays,
                       "the struck conversation came back when the day was read again")

        m.endSession()
        for startID in [a, b, c] { server.stop(startID) }
        XCTAssertTrue(W18.wait(10) { m.finishing.isEmpty }, "the sessions never finished")
    }

    // MARK: (d3; Astra on 9ea22921, item 5) a strike that comes after End

    /// The offer these probes tap: the recording's second second (audio seconds 1 to 2, samples 16,000 to 32,000).
    private let second = StrikeOffer(id: "k1s2e3c4d", from: 1.0, to: 2.0)
    /// His conversation on the card before the span, as it stands without the span.
    private let stays = ["Which pier did the ferry leave from?", "From the north pier."]

    /// What `tapped` left for the strike to take: the refs of his questions in the span, and his own CHAT card's id.
    private struct Room {
        let refs: [String]
        let own: String
    }

    /// A made-up room on `m`'s live session (its hello `start`): lines before, in and after the span; a card before it
    /// with his question and its answer; in it a card, the offer, his question on the first card's page with its
    /// answer, one on the listening page (a card of his own) with its answer, and one no answer came to. Then his tap
    /// on STRIKE, which reaches the server.
    @MainActor private func tapped(_ m: AppModel, _ server: FakeServer, _ start: String) throws -> Room {
        for (id, from, to, text) in [("t1", 0.1, 0.8, "The ferry timetable changed in the spring."),
                                     ("t2", 1.1, 1.5, "My cousin smuggled a brass lamp across the border."),
                                     ("t3", 1.6, 1.9, "Nobody at the crossing ever asked about it."),
                                     ("t4", 2.2, 2.8, "Anyway, the ferry left from the north pier.")] {
            receive(m, ["type": "transcript", "id": id, "text": text, "audio_start": from, "audio_end": to,
                        "final": true, "emitted_at": Clock.stamp(Date())])
        }
        receive(m, ["type": "card", "id": "c1", "kind": "fact", "text": "Ferries ran hourly in the spring.",
                    "emitted_at": Clock.stamp(Date())])
        XCTAssertTrue(m.ask("Which pier did the ferry leave from?", on: "c1"))       // before the span
        receive(m, ["type": "card", "id": "c2", "kind": "fact", "text": "Brass lamps fetch a lot at auction.",
                    "emitted_at": Clock.stamp(Date())])
        receive(m, offerCard("c4", offer: second))
        XCTAssertTrue(m.ask("Was the lamp worth much?", on: "c1"))                   // in it, on a card's page
        XCTAssertTrue(m.ask("Should I tell her about the brass lamp?", on: nil))     // in it: a card of his own
        let own = try XCTUnwrap(m.page)
        m.closePage()
        XCTAssertTrue(m.ask("Did my cousin sell the brass lamp?", on: "c1"))         // in it: no answer comes
        let said = { server.messages(start).filter { $0["type"] as? String == "say" } }
        XCTAssertTrue(W18.wait(5) { said().count == 4 }, "the questions never went")
        let refs = said().compactMap { $0["ref"] as? String }
        for (id, ref, text) in [("c5", refs[0], "From the north pier."), ("c7", refs[1], "Brass lamps fetch a lot."),
                                ("c6", refs[2], "Tell her when you are alone.")] {
            receive(m, ["type": "card", "id": id, "kind": "answer", "text": text, "ref": ref,
                        "emitted_at": Clock.stamp(Date())])
        }
        XCTAssertEqual(m.threads["c1"]?.messages.count, 5, "the control failed: the conversation on c1")
        XCTAssertEqual(m.threads[own]?.messages.count, 2, "the control failed: his own conversation")

        m.feedMovedAt = nil
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "c4" }, "the offer is not in the feed")
        m.strike(second, key: entry.key, emitted: entry.card.emittedAt, onPage: false, drawn: .open)
        XCTAssertTrue(W18.wait(5) { self.strikes(server, start).count == 1 }, "STRIKE sent no strike")
        return Room(refs: Array(refs[1...]), own: own)
    }

    /// The server's `strike` over `second`, as it tells the phone once its own files are struck.
    private func struck(_ room: Room) -> [String: Any] {
        ["type": "event", "id": "e9", "kind": "strike", "at": Clock.stamp(Date()), "from": second.from,
         "to": second.to, "lines": ["t2", "t3"], "words": [], "cards": ["c2", "c4", "c6", "c7"], "refs": room.refs]
    }

    private func folder(_ id: String) -> URL {
        LocalSession.sessionsRoot.appendingPathComponent(id, isDirectory: true)
    }

    /// Every word the phone keeps of a session's lines, cards and conversations: its transcript and its feed, whole.
    private func kept(_ id: String) -> String {
        LocalSession.flushFeeds()
        return ["transcript.jsonl", "feed.json"].map {
            (try? String(contentsOf: folder(id).appendingPathComponent($0), encoding: .utf8)) ?? ""
        }.joined(separator: "\n")
    }

    private func recording(_ id: String) throws -> Data {
        try Data(contentsOf: folder(id).appendingPathComponent("audio.pcm"))
    }

    /// The live session's engine, once it has recorded 3 s (the span ends at 2 s).
    @MainActor private func recorded(_ m: AppModel) throws {
        let engine = try XCTUnwrap(Recorders.shared.recording.first, "the control failed: no engine records")
        XCTAssertTrue(W18.wait(15) { engine.samplesWrittenForProbe > 3 * 16_000 }, "the control failed: no audio")
    }

    /// The ended session as the phone keeps it holds nothing of the span: not its lines, nor its cards, nor his
    /// questions in it, the answers to them or the phone's note that none came; everything outside it is as it was:
    /// the lines before and after, the card before it with his question and its answer. The recording is silent over
    /// the span, its length and its audio before and after as recorded (`audio`, read at End).
    @MainActor private func assertStruck(_ id: String, audio: Data, _ room: Room, file: StaticString = #filePath,
                                         line: UInt = #line) throws {
        XCTAssertEqual(LocalSession.lines(of: id).map(\.id), ["t1", "t4"], "the transcript the phone keeps",
                       file: file, line: line)
        LocalSession.flushFeeds()   // the feed is written on its own queue: read it once the strike's write is done
        let feed = LocalSession.feed(of: id)
        XCTAssertEqual(feed.cards.compactMap(self.id), ["c1"], "the cards the phone keeps", file: file, line: line)
        XCTAssertEqual(feed.cards.first?.thread?.messages.map(\.text), stays, "the conversation on the card before it",
                       file: file, line: line)
        let words = kept(id)
        for said in ["lamp", "cousin", "crossing", "Tell her", AppModel.sessionOver] + room.refs {
            XCTAssertFalse(words.contains(said), "the phone keeps '\(said)' of the span", file: file, line: line)
        }
        for said in ["The ferry timetable changed", "the north pier", "Ferries ran hourly"] {
            XCTAssertTrue(words.contains(said), "the phone lost '\(said)', outside the span", file: file, line: line)
        }
        let after = try recording(id)
        XCTAssertEqual(after.count, audio.count, "the recording's length changed", file: file, line: line)
        XCTAssertEqual(after[..<32_000], audio[..<32_000], "the audio before the span changed", file: file, line: line)
        XCTAssertEqual(after[32_000..<64_000], Data(count: 32_000), "the span's audio is not silent", file: file,
                       line: line)
        XCTAssertEqual(after[64_000...], audio[64_000...], "the audio after the span changed", file: file, line: line)
    }

    /// End as the strike was taken: what End kept still holds the span (the control), and the audio as recorded.
    @MainActor private func endBeforeTheStrike(_ m: AppModel) throws -> Data {
        m.endSession()
        XCTAssertTrue(W18.wait(5) { m.screen == .start }, "the session never ended")
        XCTAssertTrue(kept(session).contains("lamp"), "the control failed: End kept nothing of the span")
        let audio = try recording(session)
        XCTAssertGreaterThan(audio.count, 64_000, "the control failed: the recording ends before the span does")
        XCTAssertNotEqual(audio[32_000..<64_000], Data(count: 32_000), "the control failed: the span was silent")
        return audio
    }

    /// (Astra on 9ea22921, item 5) He taps STRIKE and ends the session before the strike comes: the `strike` that
    /// comes after End, on the ended session's link, strikes the phone's own copy all the same (its transcript, its
    /// cards, CHAT's conversations, his questions of the span), as at a strike before End; the next Start reads the day
    /// without it.
    @MainActor func testAStrikeThatComesAfterEndStrikesThePhonesCopy() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, start) = try live(server, strike: true)
        try recorded(m)
        let tap = try tapped(m, server, start)
        let audio = try endBeforeTheStrike(m)

        server.send(struck(tap), to: start)
        XCTAssertTrue(W18.wait(10) { LocalSession.lines(of: self.session).count == 2 },
                      "a strike after End left the span's lines on the phone")
        try assertStruck(session, audio: audio, tap)

        let next = try self.start(m, on: server, as: "d3-strike-after", strike: true)
        XCTAssertEqual(m.earlierCards[session]?.map(\.id), ["c1"], "the next Start read the struck cards back")
        XCTAssertEqual(m.threads[AppModel.key(session, "c1")]?.messages.map(\.text), stays)
        m.endSession()
        for id in [start, next] { server.stop(id) }
        XCTAssertTrue(W18.wait(10) { m.finishing.isEmpty }, "the sessions never finished")
    }

    /// (item 5) The strike comes once the next session is under way: the ended session's copy is struck among the day's
    /// earlier cards and in its files, and nothing of the session on screen goes, its card and line under the same ids
    /// as struck ones included.
    @MainActor func testAStrikeThatComesAfterTheNextStartStrikesTheEndedSessionsCopy() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, start) = try live(server, strike: true)
        try recorded(m)
        let tap = try tapped(m, server, start)
        let audio = try endBeforeTheStrike(m)
        let now = "d3-strike-now"
        let next = try self.start(m, on: server, as: now, strike: true)
        receive(m, ["type": "transcript", "id": "t2", "text": "The north pier reopened in May.", "audio_start": 1.2,
                    "audio_end": 1.8, "final": true, "emitted_at": Clock.stamp(Date())])
        receive(m, ["type": "card", "id": "c2", "kind": "fact", "text": "The pier was rebuilt in 1998.",
                    "emitted_at": Clock.stamp(Date())])
        XCTAssertNotNil(m.card(for: AppModel.key(session, tap.own)), "the control failed: the day lacks the session")

        server.send(struck(tap), to: start)
        XCTAssertTrue(W18.wait(10) { LocalSession.lines(of: self.session).count == 2 },
                      "a strike after the next Start left the span's lines on the phone")
        try assertStruck(session, audio: audio, tap)
        XCTAssertEqual(m.earlierCards[session]?.map(\.id), ["c1"], "the day on screen keeps a struck card")
        XCTAssertNil(m.threads[AppModel.key(session, tap.own)], "the day on screen keeps his own card's conversation")
        XCTAssertEqual(m.threads[AppModel.key(session, "c1")]?.messages.map(\.text), stays)
        XCTAssertEqual(m.cards.map(\.id), ["c2"], "the session on screen lost its own card")
        XCTAssertEqual(m.lines.map(\.id), ["t2"], "the session on screen lost its own line")
        XCTAssertEqual(LocalSession.lines(of: now).map(\.id), ["t2"], "the session on screen lost its kept line")
        LocalSession.flushFeeds()
        XCTAssertEqual(LocalSession.feed(of: now).cards.compactMap(id), ["c2"], "the session on screen lost its card")

        m.endSession()
        XCTAssertTrue(W18.wait(5) { m.screen == .start }, "the session never ended")
        let last = try self.start(m, on: server, as: "d3-strike-last", strike: true)
        XCTAssertEqual(m.earlierCards[session]?.map(\.id), ["c1"], "the day read again brought the struck cards back")
        m.endSession()
        for id in [start, next, last] { server.stop(id) }
        XCTAssertTrue(W18.wait(10) { m.finishing.isEmpty }, "the sessions never finished")
    }

    /// (d3; Astra on 1a756d96, item 5) He taps STRIKE and ends the session; its link drops before the strike comes, and
    /// the next session is live by then. The ended session, finishing, says hello again (`resume`), and the server,
    /// which holds it stopped, answers with `resumed`, the session's own `status` (its disk status, with `strike`),
    /// every `strike` event of the session, then `stopped`: the phone's copy of the ended session is struck over the
    /// span and kept around it (its transcript, its feed, its recording). That `status` is the ended session's: nothing
    /// of it reaches the live session's screen (its mode, off the record, its consent, its spend).
    @MainActor func testAStrikeSentToAnEndedSessionsResumeBeforeStoppedStrikesItsCopy() throws {
        let server = try FakeServer()
        defer { server.close() }
        let (m, start) = try live(server, strike: true)
        try recorded(m)
        let tap = try tapped(m, server, start)
        let audio = try endBeforeTheStrike(m)
        let now = "d3-strike-now"
        let next = try self.start(m, on: server, as: now, strike: true)
        XCTAssertEqual(m.screen, .live, "the control failed: the next session is not live")
        XCTAssertEqual(m.mode, .casual, "the control failed: the next session's mode")
        XCTAssertTrue(m.onRecord, "the control failed: the next session is off the record")

        let hellos = server.hellos.filter { $0 == session }.count
        server.drop(start)                                    // the link lost before the strike came
        XCTAssertTrue(W18.wait(15) { server.hellos.filter { $0 == self.session }.count > hellos },
                      "the ended session never said hello again")
        XCTAssertEqual(server.greetings.last { $0["session_id"] as? String == session }?["type"] as? String, "resume",
                       "the ended session's hello is not a resume")
        server.send(#"{"type":"resumed","session_id":"\#(session)","next_sample":0}"#, to: session)
        server.send(["type": "status", "session_id": session, "realm": "personal", "agent": "gregorovich",
                     "canon": "private", "mode": "talk", "talk": "talk-pier", "mode_at": Clock.stamp(Date()),
                     "ai_out": true, "ai_out_reason": NoAIsLeave.reason, "consent": true, "spend_usd": 4.25,
                     "samples": 48_000, "say_cards": false, "speaker": false, "strike": true], to: session)
        server.send(struck(tap), to: session)
        server.stop(session)
        XCTAssertTrue(W18.wait(10) { LocalSession.lines(of: self.session).count == 2 },
                      "a strike sent on the ended session's resume left the span's lines on the phone")
        try assertStruck(session, audio: audio, tap)
        XCTAssertEqual(m.earlierCards[session]?.map(\.id), ["c1"], "the day on screen keeps a struck card")

        W18.settle(0.5)
        XCTAssertEqual(m.sessionID, now, "the live session changed")
        XCTAssertEqual(m.screen, .live, "the ended session's status moved the live screen")
        XCTAssertEqual(m.mode, .casual, "the ended session's status changed the live session's mode")
        XCTAssertTrue(m.onRecord, "the ended session's status took the live session off the record")
        XCTAssertNil(m.noAIs, "the ended session's status gave the live session a reason to be off")
        XCTAssertEqual(m.spend, 0, "the ended session's status changed the live session's spend")
        XCTAssertTrue(m.strikeOn, "the live session's strike switch changed")

        m.endSession()
        server.stop(next)
        XCTAssertTrue(W18.wait(10) { m.finishing.isEmpty }, "the sessions never finished")
    }

    /// (item 5) The app is killed after End, before the strike came, with the next session recording: at the relaunch
    /// the ended session finishes on an engine of its own, the server sends the strike again on its resume
    /// (`Live.catch_up`), and the phone's copy is struck, with no session on screen. The session left open is not
    /// touched: its question on its way stays to go again at RESUME, with no "the session ended" under it.
    @MainActor func testAStrikeSentAgainAfterARelaunchStrikesTheEndedSessionsCopy() throws {
        let server = try FakeServer()
        defer { server.close() }
        var first: AppModel? = try live(server, strike: true).0
        let start = try XCTUnwrap(server.hellos.first)
        try recorded(first!)
        let tap = try tapped(first!, server, start)
        let audio = try endBeforeTheStrike(first!)
        let open = "d3-strike-open"
        let other = try self.start(first!, on: server, as: open, strike: true)
        receive(first!, ["type": "card", "id": "c9", "kind": "fact", "text": "The north pier reopened in May.",
                         "emitted_at": Clock.stamp(Date())])
        XCTAssertTrue(first!.ask("Who rebuilt the north pier?", on: "c9"))
        XCTAssertTrue(W18.wait(5) { server.messages(other).contains { $0["type"] as? String == "say" } },
                      "the question never went")
        LocalSession.flushFeeds()
        XCTAssertEqual(LocalSession.feed(of: open).asking?.count, 1, "the control failed: no question on its way")
        weak var gone = first
        first = nil
        XCTAssertTrue(W18.wait(5) { gone == nil }, "the killed model stayed in memory")

        let next = AppModel(config: W18.config(self.room, server: server.url))
        next.launched()
        XCTAssertEqual(next.screen, .leftOpen, "the relaunch did not show the session left open")
        XCTAssertTrue(W18.wait(10) { server.hellos.contains(self.session) },
                      "the ended session did not finish after the relaunch")
        server.send(#"{"type":"resumed","session_id":"\#(session)","next_sample":0}"#, to: session)
        status(server, session, strike: true)
        server.send(struck(tap), to: session)
        XCTAssertTrue(W18.wait(10) { LocalSession.lines(of: self.session).count == 2 },
                      "a strike sent again after a relaunch left the span's lines on the phone")
        try assertStruck(session, audio: audio, tap)
        let left = LocalSession.feed(of: open)
        XCTAssertEqual(left.asking?.count, 1, "the strike took the left-open session's question on its way")
        XCTAssertEqual(left.cards.first?.thread?.messages.map(\.text), ["Who rebuilt the north pier?"],
                       "the left-open session's question was ended by the strike")

        let said = server.hellos.filter { $0 == open }.count
        next.endLeftOpen()
        XCTAssertTrue(W18.wait(10) { server.hellos.filter { $0 == open }.count > said },
                      "the session left open never finished")
        for id in [session, open] { server.stop(id) }
        XCTAssertTrue(W18.wait(10) { next.finishing.isEmpty }, "the ended sessions never finished")
    }
}
