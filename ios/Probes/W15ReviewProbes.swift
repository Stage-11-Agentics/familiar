import AVFoundation
import Network
import SwiftUI
import UIKit
import XCTest

/// (w15, the review of a20681e; slimmed to the Familiar Captain's ruling, Dec 3, 8:29 AM, relaying Atin: "keep it as a
/// normal recording for everything prior to that"; *Atin, Dec 3, 9:16 AM: "I'd rather those sorts of state change
/// actions require user interface on a card"*) The phone's half of the conference's rules: the request is heard with
/// the recording, not with the screen (locked and offline included), and only final words act; what it does is put one
/// card in the feed, still on the record and still recording; a server's `no_ais_ask` (the transcript's, a marked
/// talk's) does the same; one card per request (a speech ask made within a minute of one shown is the same; *(review
/// of 49b7993)* by when it was made, never when it arrived), none while off; LEAVE is his one tap off with the reason,
/// STAY (and ✕) sends `no_ais_stay`; an unanswered card closes, nothing sent, when he goes off another way; the card
/// has no page. Then as built: the leave keeps everything said before it, a late echo changes no toggle he set, a
/// reconnect never invents a leave, and the one key back, BACK ON THE RECORD, asks first before the talk's scheduled
/// end (STAY OFF keeps him out, YES is a plain `ai_in`) and brings him back at one tap with no talk known or after its
/// end. Run: `ios/probe.py W15ReviewProbes` on Atlas.
@MainActor
final class W15ReviewProbes: XCTestCase {
    private var room: URL!
    private static let request = "Before we start, no AIs in this session please."
    /// Sixteen words of ordinary talk: the watch's tail (12 words) then holds none of the request.
    private static let filler = "Thank you all for coming today and welcome to the afternoon session on collective "
        + "intelligence everyone."
    private static let rate = 16_000.0

    override func setUpWithError() throws {
        try super.setUpWithError()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w15r-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 60)
    }

    override func tearDown() {
        // Engines still running (a dead server never confirms an end) take their words up again.
        NotificationCenter.default.post(name: UIApplication.willEnterForegroundNotification, object: nil)
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    /// Silent, the tone as the room, a server nothing listens on unless one is given, words as given.
    private func config(server: URL = URL(string: "ws://127.0.0.1:9/ws")!, words: WordsSetting = .off) -> LaunchConfig {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.badge = false
        config.words = words
        config.server = server
        config.input = .file(room)
        return config
    }

    /// The session's ask cards, oldest first.
    private func asks(_ model: AppModel) -> [Card] {
        model.cards.filter { $0.ask != nil }
    }

    /// A minute on: every request the session's asks were raised for was made `NoAIsAsk.sameRequest` and a second
    /// earlier, so a request made now is a new one (one card per request, by when it was made).
    private func aMinuteOn(_ model: AppModel) {
        for i in model.cards.indices where model.cards[i].ask != nil {
            let made = model.cards[i].ask?.at.flatMap(Clock.parse) ?? Date()
            model.cards[i].ask?.at = Clock.stamp(made.addingTimeInterval(-(NoAIsAsk.sameRequest + 1)))
        }
    }

    // MARK: heard with the recording, locked and offline included: a card, nothing else

    /// Offline, the app in the background (the screen locked): the words run goes on with the recording and the request
    /// is heard; one card asks (by phone, a strong haptic asked for), and nothing else: still on the record, still
    /// recording, no leave kept. His LEAVE is the one-tap off with the reason: nothing more is recorded, the `ai_out`
    /// kept on disk with the ask's `by`, `heard` and `at` for the next link and a relaunch, the band's reason shown, the
    /// card answered LEFT, and W14 Leave's line from the room closed as at his pause. Offline no talk is known, so BACK
    /// ON THE RECORD brings him back at one tap, its `ai_in` kept in order behind the leave.
    func testHearsTheRequestLockedOfflineAndAsks() throws {
        let relay = try NoAIsRelay()
        defer { relay.close() }
        let model = AppModel(config: config(words: .relay(relay.address)))
        model.startSession()
        defer { model.endSession() }
        XCTAssertTrue(wait(10) { relay.chunks > 5 }, "the words run was never fed (the control)")
        NotificationCenter.default.post(name: UIApplication.didEnterBackgroundNotification, object: nil)
        settle(0.6)
        let before = relay.chunks
        XCTAssertTrue(wait(4) { relay.chunks > before + 3 } && relay.open,
                      "in the background the words run stopped (fed \(before) then \(relay.chunks) chunks, run open "
                      + "\(relay.open)): no one sees the words, but the request must still be heard")
        XCTAssertTrue(relay.say(Self.request, final: true), "no words run open in the background to hear the request")
        XCTAssertTrue(wait(5) { model.askWaiting }, "locked and offline, the request put no card in the feed")
        let card = try XCTUnwrap(asks(model).first)
        let ask = try XCTUnwrap(card.ask)
        XCTAssertEqual(ask.by, "phone")
        XCTAssertNotNil(ask.heard, "the words heard are not on the card")
        XCTAssertNotNil(ask.at)
        XCTAssertEqual(model.askBuzzes, 1, "no haptic was asked for")
        XCTAssertTrue(model.onRecord, "the request alone took the session off the record: only his LEAVE may")
        XCTAssertNil(model.noAIs)
        let size = Self.audioSize()
        XCTAssertTrue(wait(3) { Self.audioSize() > size + 16_000 }, "it stopped recording when the card came")
        XCTAssertEqual((Self.stored().first?["intents"] as? [[String: Any]] ?? []).count, 0,
                       "the request alone kept a tap: \(Self.stored().first?["intents"] ?? "none")")

        model.leave.open()   // My Card's sheet keeps no room state of its own (W13 My Card replaced the old Leave sheet)
        model.feedMovedAt = nil
        model.leaveForAsk(card.id)
        XCTAssertFalse(model.onRecord, "LEAVE did not go off the record")
        XCTAssertEqual(asks(model).first?.ask?.answer, .left)
        XCTAssertEqual(model.noAIs, asks(model).first?.ask?.leave, "the band does not show the ask's reason")
        XCTAssertEqual(model.noAIs?.asked_at, ask.at)
        XCTAssertEqual(model.noAIs?.left_at, asks(model).first?.ask?.answered_at, "the band's time is not his LEAVE's")
        XCTAssertFalse(model.askWaiting)
        model.leave.close()
        XCTAssertTrue(wait(3) { (Self.stored().first?["intents"] as? [[String: Any]] ?? []).count == 1 })
        let meta = try XCTUnwrap(Self.stored().first)
        let out = (meta["intents"] as? [[String: Any]] ?? []).last { $0["type"] as? String == "ai_out" }
        XCTAssertEqual(out?["reason"] as? String, "no_ais", "the leave kept for the next link: \(meta["intents"] ?? "")")
        XCTAssertEqual(out?["by"] as? String, "phone")
        XCTAssertEqual(out?["heard"] as? String, ask.heard)
        XCTAssertEqual(out?["at"] as? String, ask.at, "the leave's `at` is not the ask's")
        XCTAssertEqual((meta["no_ais"] as? [String: Any])?["by"] as? String, "phone", "the reason is not kept for a relaunch")
        XCTAssertEqual(meta["off_record"] as? Bool, true)
        settle(0.5)
        let left = Self.audioSize()
        let fed = relay.chunks
        settle(1.5)
        XCTAssertEqual(Self.audioSize(), left, "samples kept growing after LEAVE")
        XCTAssertEqual(relay.chunks, fed, "the words run was fed after LEAVE")

        // No talk known offline: one tap back, no question; kept in order behind the leave, for the next link.
        model.backTapped()
        XCTAssertFalse(model.askingBack, "BACK ON THE RECORD asked with no talk known")
        XCTAssertTrue(model.onRecord, "BACK ON THE RECORD did not bring it back")
        XCTAssertNil(model.noAIs)
        XCTAssertTrue(wait(3) {
            let kept = Self.stored().first
            let types = (kept?["intents"] as? [[String: Any]] ?? []).map { $0["type"] as? String ?? "" }
            return types == ["ai_out", "ai_in"] && kept?["no_ais"] == nil
        }, "the tap back was not kept behind the leave: \(Self.stored().first?["intents"] ?? "none")")
    }

    // MARK: final words only; one card per request

    /// A volatile result that holds the request changes nothing; the final one puts a card up. The same request heard
    /// again within a minute of it shows no second card (whatever his answer); a minute on, it is a new request.
    func testActsOnFinalWordsOnlyAndOncePerRequest() throws {
        let relay = try NoAIsRelay()
        defer { relay.close() }
        let model = AppModel(config: config(words: .relay(relay.address)))
        model.startSession()
        defer { model.endSession() }
        XCTAssertTrue(wait(10) { relay.chunks > 5 }, "the words run was never fed (the control)")
        XCTAssertTrue(relay.say(Self.request, final: false))
        settle(1.5)
        XCTAssertTrue(asks(model).isEmpty, "a volatile result put a card up: only final words act")
        XCTAssertTrue(relay.say(Self.request, final: true))
        XCTAssertTrue(wait(5) { self.asks(model).count == 1 }, "the final result put no card up")
        XCTAssertTrue(model.onRecord)

        relay.say(Self.filler, final: true)
        relay.say(Self.request, final: true)
        settle(1.5)
        XCTAssertEqual(asks(model).count, 1, "the same request within a minute showed a second card")
        XCTAssertEqual(model.askBuzzes, 1)

        aMinuteOn(model)
        relay.say(Self.filler, final: true)
        relay.say(Self.request, final: true)
        XCTAssertTrue(wait(5) { self.asks(model).count == 2 }, "a request a minute after the last card showed none")
        XCTAssertEqual(asks(model).map(\.id), ["ask1", "ask2"])
        XCTAssertEqual(model.askBuzzes, 2)
        XCTAssertTrue(model.onRecord)
    }

    // MARK: the server's asks; STAY; none while off

    /// A session on the fake server, its link ready (named, a first status).
    private func linked(_ server: FakeServer, _ model: AppModel, _ id: String) -> String {
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        let start = server.hellos[0]
        server.name(start, as: id)
        server.send(["type": "status", "session_id": id, "ai_out": false, "mode": "casual"], to: start)
        XCTAssertTrue(wait(5) { model.link == .live }, "the link never came up")
        return start
    }

    private func sent(_ server: FakeServer, _ start: String, _ type: String) -> [[String: Any]] {
        server.messages(from: start).filter { $0["type"] as? String == type }
    }

    private func talk(until: Date) -> [String: Any] {
        ["title": "Tidal memory", "stage": "Stage 2", "starts_at": Clock.stamp(until.addingTimeInterval(-1800)),
         "ends_at": Clock.stamp(until), "until": Clock.stamp(until)]
    }

    /// The server's `no_ais_ask`: by the transcript (its words and the request's time) or by the schedule (its talk).
    /// A server's `no_ais_ask`, with an `id` of its own (*(R6)* the same in its replay).
    private func askEvent(by: String, requested: Date = Date(), talk: [String: Any]? = nil,
                          id: String = "e\(UUID().uuidString.prefix(8))") -> [String: Any] {
        var event: [String: Any] = ["type": "event", "id": id, "kind": "no_ais_ask", "at": Clock.stamp(), "by": by,
                                    "talk": talk.map { $0 as Any } ?? NSNull()]
        if by == "server" {
            event["heard"] = "no ais in this session please"
            event["requested_at"] = Clock.stamp(requested)
        }
        return event
    }

    /// The transcript's ask shows a card (a haptic asked for); STAY answers it and sends `no_ais_stay` with its `by`,
    /// `heard` and `at` (the request's time), still on the record. The same request from the server three seconds on
    /// shows nothing; a talk the schedule marks shows a card of its own, and its ✕ is STAY (the card stays, answered). A
    /// minute on, a new request shows; his own tap off closes it with nothing sent but a plain `ai_out`; and no card
    /// comes while off.
    func testStayAndOneCardPerRequest() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        let start = linked(server, model, "w15r-stay")
        let asked = Date().addingTimeInterval(-1)
        server.send(askEvent(by: "server", requested: asked), to: start)
        XCTAssertTrue(wait(5) { model.askWaiting }, "the server's ask showed no card")
        XCTAssertEqual(model.askBuzzes, 1)
        let first = try XCTUnwrap(asks(model).first)
        XCTAssertEqual(first.ask?.by, "server")
        XCTAssertEqual(model.surfaced, first.id, "the card did not come into view as a card does")
        model.feedMovedAt = nil
        model.stayForAsk(first.id)
        XCTAssertTrue(model.onRecord, "STAY took it off the record")
        XCTAssertEqual(asks(model).first?.ask?.answer, .stayed)
        XCTAssertFalse(model.askWaiting)
        XCTAssertTrue(wait(5) { self.sent(server, start, "no_ais_stay").count == 1 }, "STAY sent no `no_ais_stay`")
        let stay = sent(server, start, "no_ais_stay")[0]
        XCTAssertEqual(stay["by"] as? String, "server")
        XCTAssertEqual(stay["heard"] as? String, "no ais in this session please")
        XCTAssertEqual(stay["at"] as? String, Clock.stamp(asked), "STAY's `at` is not the request's time")

        server.send(askEvent(by: "server", requested: asked.addingTimeInterval(3)), to: start)
        settle(0.6)
        XCTAssertEqual(asks(model).count, 1, "the same request, as the server heard it, showed a second card")
        XCTAssertEqual(model.askBuzzes, 1)

        server.send(askEvent(by: "schedule", talk: talk(until: Date().addingTimeInterval(1500))), to: start)
        XCTAssertTrue(wait(5) { self.asks(model).count == 2 }, "a talk marked without AIs showed no card")
        XCTAssertEqual(model.askBuzzes, 2)
        let second = asks(model)[1]
        XCTAssertEqual(second.text, "Tidal memory", "the schedule's card does not name the talk")
        model.feedMovedAt = nil
        model.close(second.id)
        XCTAssertEqual(asks(model)[1].ask?.answer, .stayed, "✕ on an ask is STAY")
        XCTAssertTrue(model.feed.contains { $0.key == second.id }, "✕ on an open ask took the card away")
        XCTAssertTrue(wait(5) { self.sent(server, start, "no_ais_stay").count == 2 }, "✕ sent no `no_ais_stay`")
        XCTAssertEqual(sent(server, start, "no_ais_stay")[1]["by"] as? String, "schedule")
        XCTAssertNil(sent(server, start, "no_ais_stay")[1]["heard"])

        aMinuteOn(model)
        server.send(askEvent(by: "server"), to: start)
        XCTAssertTrue(wait(5) { self.asks(model).count == 3 }, "a new request a minute on showed no card")
        let third = asks(model)[2].id
        model.toggleRecord()
        XCTAssertFalse(model.onRecord)
        XCTAssertNil(model.noAIs, "his own pause shows a speaker's reason")
        XCTAssertFalse(model.askWaiting)
        XCTAssertFalse(model.feed.contains { $0.key == third }, "his own pause left the unanswered card up")
        XCTAssertTrue(wait(5) { self.sent(server, start, "ai_out").count == 1 }, "his tap sent no `ai_out`")
        XCTAssertEqual(sent(server, start, "ai_out")[0].keys.sorted(), ["type"], "his own pause's `ai_out` is not plain")
        XCTAssertEqual(sent(server, start, "no_ais_stay").count, 2, "the closed card sent an answer")

        aMinuteOn(model)
        server.send(askEvent(by: "server"), to: start)
        server.send(askEvent(by: "schedule", talk: talk(until: Date().addingTimeInterval(900))), to: start)
        settle(0.6)
        XCTAssertEqual(asks(model).count, 3, "a card came while off the record")
        model.endSession()
        server.stop(start)
    }

    /// *(R7 offline, the Merge Captain's verifiers)* The link is down (named, no `status` yet) while the room is
    /// recorded; the phone's own card asks and he taps STAY. On the link's first `status` the `no_ais_stay` goes at
    /// once, ahead of the backlog, and carries `samples`, what the phone had recorded at his tap: the server reads none
    /// of that audio for the request again, however late its transcript comes. The room is a second and a half, so
    /// what was recorded at the tap is all the recording holds.
    func testStayOfflineCarriesTheSamplesAtTheTapAndGoesBeforeTheBacklog() throws {
        let short = FileManager.default.temporaryDirectory.appendingPathComponent("w15r-short-\(UUID().uuidString).wav")
        try Self.writeTone(short, seconds: 1.5)
        defer { try? FileManager.default.removeItem(at: short) }
        let server = try FakeServer()
        defer { server.close() }
        var launch = config(server: server.url)
        launch.input = .file(short)
        let model = AppModel(config: launch)
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        let start = server.hellos[0]
        server.name(start, as: "w15r-offline-stay")        // named, no `status`: nothing goes yet
        XCTAssertTrue(wait(10) { Self.audioSize() > 0 }, "nothing was recorded (the control)")
        settle(3)                                           // the room has played out
        let written = Self.audioSize() / 2
        settle(0.5)
        XCTAssertEqual(Self.audioSize() / 2, written, "the room still plays: what was recorded at the tap is not known")
        XCTAssertGreaterThan(written, 16_000, "the room was not recorded")
        model.noAIsAsked(NoAIsAsk(by: "phone", heard: "no ais in this session please", at: Clock.stamp()))
        let key = try XCTUnwrap(asks(model).first?.id, "the phone's own ask showed no card")
        model.feedMovedAt = nil
        model.stayForAsk(key)
        XCTAssertEqual(asks(model).first?.ask?.answer, .stayed)
        settle(0.5)
        XCTAssertTrue(server.heard(start).filter { $0.type == "audio" }.isEmpty, "audio went before the first status")
        server.status(start)
        XCTAssertTrue(wait(5) { self.sent(server, start, "no_ais_stay").count == 1 }, "STAY never went")
        let stay = sent(server, start, "no_ais_stay")[0]
        XCTAssertEqual(stay["by"] as? String, "phone")
        XCTAssertEqual((stay["samples"] as? NSNumber)?.intValue, written,
                       "STAY's `samples` is not what the phone had recorded at the tap: \(stay)")
        XCTAssertTrue(wait(10) {
            server.heard(start).filter { $0.type == "audio" }.reduce(0) { $0 + $1.count } >= written
        }, "the backlog never went")
        let heard = server.heard(start)
        let at = try XCTUnwrap(heard.firstIndex { $0.type == "no_ais_stay" })
        let before = heard[..<at].filter { $0.type == "audio" }.reduce(0) { $0 + $1.count }
        XCTAssertEqual(before, 0, "STAY went behind \(before) samples of the backlog: the transcript could ask first")
        model.endSession()
        server.stop(start)
    }

    /// *(the Captain's fix 2, privacy; the Merge Captain's verification of 39c3a573, point 6)* Offline, the phone's own
    /// watch raised cards from words a viewer's pause covered, which the phone learns of only when its link comes
    /// (`paused_spans`), and he answered them. When the answers go, a request made inside a span the phone now knows
    /// goes without its words (`heard`), STAY and LEAVE alike; a request made on the record keeps them. Each answer
    /// still goes, with its `by` and `at`.
    func testAnAnswerToARequestMadeOffTheRecordGoesWithoutItsWords() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        let start = server.hellos[0]
        let now = Date()
        let secret = "SECRET no AIs in this session please"
        let inside = (stay: now.addingTimeInterval(-30), leave: now.addingTimeInterval(-130))
        let onRecord = now.addingTimeInterval(-300)
        // Three requests a minute and more apart, so each is a card of its own: two said in the viewer's pauses, one not.
        for (heard, at) in [(secret, inside.stay), ("said on the record", onRecord), (secret, inside.leave)] {
            model.noAIsAsked(NoAIsAsk(by: "phone", heard: heard, at: Clock.stamp(at)))
        }
        let cards = asks(model)
        XCTAssertEqual(cards.count, 3, "the phone's asks showed \(cards.count) cards, not 3")
        guard cards.count == 3 else { return }
        model.feedMovedAt = nil
        model.stayForAsk(cards[0].id)
        model.stayForAsk(cards[1].id)
        model.leaveForAsk(cards[2].id)
        XCTAssertFalse(model.onRecord, "the control failed: LEAVE did not go off the record")
        settle(0.3)
        XCTAssertTrue(server.messages(from: start).isEmpty, "an answer went before the link was named")
        // The link comes: named, with the viewer's pauses the phone missed, then its first status.
        let spans = [["from": Clock.stamp(now.addingTimeInterval(-45)), "to": Clock.stamp(now.addingTimeInterval(-15))],
                     ["from": Clock.stamp(now.addingTimeInterval(-150)), "to": Clock.stamp(now.addingTimeInterval(-110))]]
        server.send(["type": "started", "session_id": "w15r-unheard", "next_sample": 0, "paused_spans": spans],
                    to: start)
        server.status(start)
        XCTAssertTrue(wait(10) {
            self.sent(server, start, "no_ais_stay").count == 2 && self.sent(server, start, "ai_out").count == 1
        }, "the answers never went: \(server.messages(from: start).map { $0["type"] ?? "" })")
        let stays = sent(server, start, "no_ais_stay")
        let leave = sent(server, start, "ai_out").first
        XCTAssertNil(stays.first?["heard"], "STAY carried words said in a viewer's pause: \(stays.first ?? [:])")
        XCTAssertEqual(stays.first?["at"] as? String, Clock.stamp(inside.stay), "STAY lost its `at`")
        XCTAssertEqual(stays.first?["by"] as? String, "phone")
        XCTAssertEqual(stays.last?["heard"] as? String, "said on the record", "a request on the record lost its words")
        XCTAssertNil(leave?["heard"], "LEAVE carried words said in a viewer's pause: \(leave ?? [:])")
        XCTAssertEqual(leave?["reason"] as? String, NoAIsLeave.reason, "LEAVE went without its reason")
        XCTAssertEqual(leave?["at"] as? String, Clock.stamp(inside.leave), "LEAVE lost its `at`")
        XCTAssertFalse(server.messages(from: start).contains { ($0["heard"] as? String)?.contains("SECRET") == true },
                       "words said in a viewer's pause reached the server")
        model.endSession()
        server.stop(start)
    }

    /// The ask card has no page: a tap on it does nothing, and CHAT with it in view opens a conversation of his own.
    /// Under a page a new ask moves nothing, and the bar says it waits. Off the record by a viewer's switch, the
    /// unanswered card closes, kept so in the session's feed.
    func testTheAskCardHasNoPage() throws {
        let model = try live("w15r-page")
        try card(model, "cA", "A card from the talk.", at: 70)
        try feed(model, askEvent(by: "schedule", talk: talk(until: Date().addingTimeInterval(900))))
        let key = try XCTUnwrap(asks(model).first?.id)
        XCTAssertEqual(model.surfaced, key)
        model.feedMovedAt = nil
        model.tapCard(key)
        XCTAssertNil(model.page, "a tap on the ask card opened a page")
        model.openPage(key)
        XCTAssertEqual(model.page, AppModel.newChat, "CHAT on the ask card did not open a conversation of his own")
        model.closePage()
        model.openPage("cA")
        XCTAssertEqual(model.page, "cA")
        let inView = model.surfaced
        try feed(model, askEvent(by: "server"))
        XCTAssertEqual(asks(model).count, 2)
        XCTAssertEqual(model.surfaced, inView, "an ask under a page moved the feed")
        XCTAssertEqual(model.missed, 1, "LATEST does not count the ask that came under the page")
        XCTAssertTrue(model.askWaiting, "the page's bar would not say an ask waits")
        model.closePage()
        model.gateChanged(on: false)
        XCTAssertFalse(model.askWaiting)
        XCTAssertFalse(model.feed.contains { $0.card.ask != nil }, "off the record, the unanswered cards stayed up")
        LocalSession.flushFeeds()
        let kept = LocalSession.feed(of: "w15r-page").cards.filter { $0.msg.contains(NoAIsAsk.kind) }
        XCTAssertEqual(kept.map(\.closed), [true, true], "the closed asks are not kept closed")
    }

    // MARK: (the Familiar Captain, Dec 3, 9:52 AM) the ask's notification

    /// A raised ask posts one notification (the card's words, the sound, time-sensitive, its category's one action
    /// LEAVE, run without opening the app, and no dismiss action); the same request again posts none. LEAVE on it,
    /// though the card has only just come into view, is the card's LEAVE: off the record with the reason, the card LEFT,
    /// the notification removed, and the same `ai_out` the key sends (`reason`, `by`, `heard`, `at` the request's time).
    func testTheAskPostsOneAlertAndItsLeaveIsTheKeys() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        let alerts = FakeAlerts()
        model.alerts = alerts
        let start = linked(server, model, "w15r-alert")
        XCTAssertGreaterThanOrEqual(alerts.clears, 1, "the Start left an earlier session's notifications")
        let asked = Date().addingTimeInterval(-2)
        server.send(askEvent(by: "server", requested: asked), to: start)
        XCTAssertTrue(wait(5) { model.askWaiting }, "the server's ask showed no card")
        let key = try XCTUnwrap(asks(model).first?.id)
        XCTAssertEqual(alerts.posts.map(\.key), [key], "the ask posted no notification, or more than one")
        XCTAssertEqual(alerts.posts.first?.scope, model.alertScope)
        let ask = try XCTUnwrap(alerts.posts.first?.ask)

        let content = AskNotifications.content(ask, key: key, scope: model.alertScope)
        XCTAssertEqual(content.title, RulesText.alertTitle)
        XCTAssertEqual(content.body, ask.text, "the notification does not carry the card's words")
        XCTAssertNotNil(content.sound, "the notification has no sound")
        XCTAssertEqual(content.interruptionLevel, .timeSensitive)
        XCTAssertEqual(content.categoryIdentifier, AskNotifications.category)
        XCTAssertEqual(content.userInfo["key"] as? String, key)
        let category = AskNotifications.leaveCategory
        XCTAssertEqual(category.identifier, AskNotifications.category)
        XCTAssertEqual(category.actions.map(\.identifier), [AskNotifications.leaveAction], "LEAVE is not its one action")
        XCTAssertEqual(category.actions.first?.title, "Leave")
        XCTAssertFalse(category.actions.first?.options.contains(.foreground) ?? true, "LEAVE opens the app")
        XCTAssertFalse(category.actions.first?.options.contains(.authenticationRequired) ?? true,
                       "LEAVE needs the phone unlocked")
        XCTAssertFalse(category.options.contains(.customDismissAction), "dismissing the notification is an answer")

        server.send(askEvent(by: "server", requested: asked.addingTimeInterval(3)), to: start)
        settle(0.6)
        XCTAssertEqual(alerts.posts.count, 1, "the same request posted a second notification")

        model.feedMovedAt = Date()   // as if the card had just moved into view: the notification's LEAVE has no guard
        XCTAssertTrue(model.feedGuarded)
        model.askAlertAnswered(.leave, key: key, scope: "another")
        XCTAssertTrue(model.onRecord, "another session's notification took this one off the record")
        model.askAlertAnswered(.leave, key: key, scope: model.alertScope)
        XCTAssertFalse(model.onRecord, "the notification's LEAVE did not go off the record")
        XCTAssertEqual(asks(model).first?.ask?.answer, .left)
        XCTAssertEqual(model.noAIs, asks(model).first?.ask?.leave, "the band does not show the ask's reason")
        XCTAssertEqual(alerts.removed, [key], "the answered card's notification stayed")
        XCTAssertTrue(wait(5) { self.sent(server, start, "ai_out").count == 1 }, "LEAVE sent no `ai_out`")
        let out = sent(server, start, "ai_out")[0]
        XCTAssertEqual(out.keys.sorted(), ["at", "by", "heard", "reason", "type"])
        XCTAssertEqual(out["reason"] as? String, NoAIsLeave.reason)
        XCTAssertEqual(out["by"] as? String, ask.fields["by"])
        XCTAssertEqual(out["heard"] as? String, ask.fields["heard"])
        XCTAssertEqual(out["at"] as? String, Clock.stamp(asked), "the `ai_out`'s `at` is not the request's time")

        model.askAlertAnswered(.leave, key: key, scope: model.alertScope)
        settle(0.3)
        XCTAssertEqual(sent(server, start, "ai_out").count, 1, "a second LEAVE on an answered card sent again")
        model.endSession()
        server.stop(start)
    }

    /// STAY, and an ask closed by his own tap off, take the notification away; a tap on the notification brings the
    /// card into view from under a page and the Menu; an earlier session's does nothing.
    func testTheAlertGoesWithItsCardAndOpensIt() throws {
        let model = try live("w15r-alert-open")
        let alerts = FakeAlerts()
        model.alerts = alerts
        try card(model, "cA", "A card from the talk.", at: 70)
        model.openPage("cA")
        try feed(model, askEvent(by: "server"))
        let key = try XCTUnwrap(asks(model).first?.id)
        XCTAssertEqual(alerts.posts.map(\.key), [key])
        XCTAssertEqual(model.page, "cA")
        XCTAssertNotEqual(model.surfaced, key, "an ask under a page moved the feed")
        model.askAlertAnswered(.open, key: key, scope: "another")
        XCTAssertEqual(model.page, "cA", "another session's notification opened this one's card")
        model.askAlertAnswered(.open, key: key, scope: model.alertScope)
        XCTAssertNil(model.page, "the notification opened the card under a page")
        XCTAssertNil(model.drawer)
        XCTAssertEqual(model.surfaced, key, "the notification did not bring its card into view")
        XCTAssertEqual(model.missed, 0)
        model.drawer = .menu
        model.askAlertAnswered(.open, key: key, scope: model.alertScope)
        XCTAssertNil(model.drawer, "the notification opened the card under the Menu")
        model.feedMovedAt = nil
        model.stayForAsk(key)
        XCTAssertEqual(alerts.removed, [key], "STAY left the notification")
        XCTAssertTrue(model.onRecord)

        aMinuteOn(model)
        try feed(model, askEvent(by: "server"))
        let second = try XCTUnwrap(asks(model).last?.id)
        XCTAssertNotEqual(second, key)
        model.toggleRecord()
        XCTAssertEqual(alerts.removed, [key, second], "his own tap off left the closed card's notification")
        model.askAlertAnswered(.leave, key: second, scope: model.alertScope)
        XCTAssertNil(model.noAIs, "LEAVE on a closed card's notification left with the reason")
    }

    /// At a Start while notifications were never asked about, one line of why, then the system's question once at
    /// his tap; asked before (allowed or denied), nothing; recording goes on under it either way.
    func testTheLineOfWhyComesOnceAtStart() throws {
        let alerts = FakeAlerts()
        alerts.undetermined = true
        let model = AppModel(config: config())
        model.alerts = alerts
        model.startSession()
        XCTAssertTrue(model.notifyGate, "no line of why at a Start never asked about notifications")
        XCTAssertEqual(model.screen, .live, "the line of why held back the live screen")
        XCTAssertTrue(model.onRecord, "the line of why held back the recording")
        model.askNotifications()
        XCTAssertFalse(model.notifyGate)
        XCTAssertEqual(alerts.asked, 1, "the line of why did not bring the system's question")
        model.endSession()

        let asked = FakeAlerts()
        let again = AppModel(config: config())
        again.alerts = asked
        again.startSession()
        XCTAssertFalse(again.notifyGate, "the line of why came though notifications were asked about before")
        again.endSession()
    }

    // MARK: the leave, on the screen

    private let t0 = Date().addingTimeInterval(-300)   // the talk's start
    private func at(_ seconds: Double) -> String { Clock.stamp(t0.addingTimeInterval(seconds)) }

    /// A live model with a session folder of its own (no engine: the server's messages are fed in by hand).
    private func live(_ id: String) throws -> AppModel {
        try FileManager.default.createDirectory(at: LocalSession.sessionsRoot.appendingPathComponent(id),
                                                withIntermediateDirectories: true)
        let model = AppModel(config: config())
        model.screen = .live
        try feed(model, ["type": "started", "session_id": id])
        return model
    }

    private func feed(_ model: AppModel, _ message: [String: Any]) throws {
        model.received(try JSONSerialization.data(withJSONObject: message))
    }

    private func line(_ model: AppModel, _ id: String, _ text: String, audio: (Double, Double), at seconds: Double) throws {
        try feed(model, ["type": "transcript", "id": id, "text": text, "audio_start": audio.0, "audio_end": audio.1,
                         "emitted_at": at(seconds)])
    }

    private func card(_ model: AppModel, _ id: String, _ text: String, at seconds: Double) throws {
        try feed(model, ["type": "card", "id": id, "kind": "comment", "text": text, "emitted_at": at(seconds)])
    }

    /// The echo of his LEAVE (the slim seam: `samples`, `reason`, `by`, `heard`, `requested_at`, `talk`).
    private func leaveEvent(at seconds: Double, talkUntil: Date?) -> [String: Any] {
        var talk: Any = NSNull()
        if let until = talkUntil {
            talk = ["title": "Tidal memory", "stage": "Stage 2", "starts_at": at(0), "ends_at": Clock.stamp(until),
                    "until": Clock.stamp(until)]
        }
        return ["type": "event", "kind": "ai_out", "at": at(seconds + 2), "requested_at": at(seconds),
                "reason": "no_ais", "by": "server", "heard": "no ais in this session please",
                "samples": Int(seconds * Self.rate), "talk": talk]
    }

    /// (the Familiar Captain, Dec 3, 8:29 AM) Everything before the request stays a normal recording: the lines and
    /// cards from the talk's start up to the request stay on the screen and in the kept transcript once he is out for
    /// it, a line said before it and transcribed after the leave (a backlog) is shown and kept as any other, and
    /// nothing goes when he comes back.
    func testTheLeaveKeepsWhatCameBefore() throws {
        let model = try live("w15r-before")
        try line(model, "tA", "Before the talk.", audio: (10, 14), at: -50)
        try line(model, "tB", "Said in the talk, before the request.", audio: (50, 55), at: 60)
        try card(model, "cA", "A card from the talk.", at: 70)
        try leftByServer(model, leaveEvent(at: 100, talkUntil: Date().addingTimeInterval(900)))
        XCTAssertEqual(model.noAIs?.left_at, at(102), "the leave did not show")
        try line(model, "tC", "A backlog said before the request.", audio: (90, 98), at: 105)
        XCTAssertEqual(model.lines.map(\.id), ["tA", "tB", "tC"], "the leave took lines said before it")
        XCTAssertEqual(model.cards.map(\.id), ["cA"], "the leave took a card from before it")
        XCTAssertEqual(LocalSession.lines(of: "w15r-before").map(\.id), ["tA", "tB", "tC"], "the kept transcript")
        model.backOnRecord()
        try feed(model, ["type": "event", "kind": "ai_in", "at": at(200)])
        try line(model, "tD", "After his return.", audio: (99, 104), at: 210)
        XCTAssertEqual(model.lines.map(\.id), ["tA", "tB", "tC", "tD"])
        XCTAssertEqual(LocalSession.lines(of: "w15r-before").map(\.id), ["tA", "tB", "tC", "tD"])
        XCTAssertEqual(model.cards.map(\.id), ["cA"])
    }

    /// Off the record for a leave the session's engine read from the server: the echo and the status go to the screen
    /// as the engine passes them on, and the reason as the engine reports it (`noAIsReported`; the engine's own reading
    /// is proved with a server below).
    private func leftByServer(_ model: AppModel, _ event: [String: Any]) throws {
        model.gateChanged(on: false)
        try feed(model, event)
        model.noAIsReported(was: nil, now: NoAIsLeave.from(event: event, known: nil))
        try feed(model, ["type": "status", "ai_out": true, "ai_out_reason": "no_ais", "mode": "casual"])
    }

    /// The phone left offline and he came back before the link did; the server's `ai_out` (his LEAVE's echo, with a
    /// talk still on) and its status arrive while he is on the record: they change no toggle he set, put no notice up,
    /// keep no reason and take nothing from the screen.
    func testALateLeaveChangesNoToggle() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        let id = "w15r-late"
        let start = linked(server, model, id)
        server.send(["type": "card", "id": "cA", "kind": "comment", "text": "A card from the talk.",
                     "emitted_at": Clock.stamp()], to: start)
        server.send(askEvent(by: "server", requested: Date().addingTimeInterval(-2)), to: start)
        XCTAssertTrue(wait(5) { model.askWaiting }, "the server's ask showed no card")
        let key = try XCTUnwrap(asks(model).first?.id)
        model.feedMovedAt = nil
        model.leaveForAsk(key)
        model.backTapped()
        XCTAssertTrue(model.onRecord, "no talk known: one tap did not bring him back")
        XCTAssertTrue(wait(5) { self.sent(server, start, "ai_in").count == 1 }, "the tap back sent no `ai_in`")
        server.send(echo(of: sent(server, start, "ai_out")[0], until: Date().addingTimeInterval(900)), to: start)
        server.send(status(id, out: true, reason: "no_ais"), to: start)
        settle(0.6)
        XCTAssertTrue(model.onRecord, "a late `ai_out` changed the toggle he set")
        XCTAssertNil(model.noAIs, "a late `ai_out` put the notice up while he was back on")
        XCTAssertNil(Self.stored().first?["no_ais"], "a late `ai_out` kept a reason while he was back on")
        XCTAssertEqual(model.cards.filter { $0.ask == nil }.map(\.id), ["cA"])
        model.endSession()
        server.stop(start)
    }

    /// *(the Merge Captain's verification of 09eea77a, item 3, privacy)* A viewer's plain pause and his LEAVE cross: the
    /// viewer's `ai_out` (no reason) and a plain `status` neither confirm his LEAVE nor clear its reason, so the
    /// viewer's `ai_in` that comes next never brings him back on the record during a no-AIs talk. His LEAVE's own
    /// `ai_out` (with the reason) confirms it.
    func testAViewersPlainPauseNeitherConfirmsNorClearsHisLeave() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        let id = "w15r-viewer-cross"
        let start = linked(server, model, id)
        server.send(askEvent(by: "server", requested: Date().addingTimeInterval(-2)), to: start)
        XCTAssertTrue(wait(5) { model.askWaiting }, "the server's ask showed no card")
        let key = try XCTUnwrap(asks(model).first?.id)
        model.feedMovedAt = nil
        model.leaveForAsk(key)
        XCTAssertFalse(model.onRecord, "the control failed: LEAVE did not go off the record")
        XCTAssertTrue(wait(5) { self.sent(server, start, "ai_out").count == 1 }, "LEAVE sent no `ai_out`")
        let out = sent(server, start, "ai_out")[0]

        // The viewer's plain pause, which the server took before his LEAVE, and a plain status.
        server.send(["type": "event", "kind": "ai_out", "at": Clock.stamp(), "samples": 0], to: start)
        server.send(status(id, out: true, reason: nil), to: start)
        settle(0.6)
        XCTAssertNotNil(model.noAIs, "a viewer's plain pause cleared his LEAVE's reason")
        XCTAssertEqual(Self.intents().map { $0["type"] as? String }, ["ai_out"],
                       "a viewer's plain pause confirmed his LEAVE")
        XCTAssertNotNil(Self.stored().first?["no_ais"], "a viewer's plain pause cleared the reason kept on disk")

        // The viewer comes back: he stays off, with his reason.
        server.send(["type": "event", "kind": "ai_in", "at": Clock.stamp(), "samples": 0], to: start)
        server.send(status(id, out: false, reason: nil), to: start)
        settle(0.6)
        XCTAssertFalse(model.onRecord, "a viewer's `ai_in` brought him back on the record after his LEAVE")
        XCTAssertNotNil(model.noAIs, "a viewer's `ai_in` cleared his LEAVE's reason")

        // His LEAVE's own `ai_out` confirms it.
        server.send(echo(of: out, until: nil), to: start)
        XCTAssertTrue(wait(5) { Self.intents().isEmpty }, "his LEAVE's own `ai_out` did not confirm it")
        XCTAssertFalse(model.onRecord)
        XCTAssertNotNil(model.noAIs)
        model.endSession()
        server.stop(start)
    }

    /// Off the record when the link comes back, the server says why (`ai_out_reason`), but the phone never saw the
    /// leave: the engine follows the gate and keeps the reason with no time made up, on the screen and on disk, and the
    /// key asks first until the leave is known; when the leave's own `ai_out` comes, its own time, the request's and
    /// the talk's end show.
    func testReconnectNeverInventsALeave() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        let id = "w15r-reconnect"
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        let start = server.hellos[0]
        server.name(start, as: id)
        settle(0.3)
        server.send(status(id, out: true, reason: "no_ais"), to: start)
        XCTAssertTrue(wait(5) { !model.onRecord }, "the server's gate was not followed")
        XCTAssertTrue(wait(3) { model.noAIs != nil }, "the reason did not show")
        XCTAssertNil(model.noAIs?.left_at, "a leave time was made up at the reconnect")
        XCTAssertTrue(wait(3) { (Self.stored().first?["no_ais"] as? [String: Any]) != nil }, "the reason was not kept")
        let kept = try XCTUnwrap(Self.stored().first?["no_ais"] as? [String: Any])
        XCTAssertNil(kept["left_at"], "the engine made up a leave time at the reconnect: \(kept)")
        model.backTapped()
        XCTAssertTrue(model.askingBack, "BACK ON THE RECORD went back with the leave not yet known")
        XCTAssertFalse(model.onRecord)
        model.stayOff()
        let until = Date().addingTimeInterval(600)
        server.send(leaveEvent(at: 98, talkUntil: until), to: start)
        XCTAssertTrue(wait(5) { model.noAIs?.left_at == self.at(100) },
                      "the leave's own time did not replace the unknown one: \(String(describing: model.noAIs))")
        XCTAssertEqual(model.noAIs?.asked_at, at(98))
        XCTAssertEqual(model.noAIs?.until, Clock.stamp(until), "the talk's end did not show")
        model.endSession()
        server.stop(start)
    }

    // MARK: LEAVE, then BACK ON THE RECORD (the Familiar Captain, Dec 3, 8:29 AM)

    /// A session on the fake server, the server's ask (by the schedule with its talk when `until` is given, else by the
    /// transcript with no talk), and his LEAVE on its card: off the record at once, the `ai_out` sent with `reason`
    /// no_ais and the ask's `by`, `heard` and `at`; then the server's echo of it (with the talk's end) and status.
    private func leftByLeave(_ server: FakeServer, _ model: AppModel, _ id: String, until: Date?) throws -> String {
        let start = linked(server, model, id)
        let by = until == nil ? "server" : "schedule"
        let asked = Date().addingTimeInterval(-2)
        let event = askEvent(by: by, requested: asked, talk: until.map { talk(until: $0) })
        server.send(event, to: start)
        XCTAssertTrue(wait(5) { model.askWaiting }, "the server's ask showed no card")
        XCTAssertTrue(model.onRecord, "the ask alone took it off the record")
        let key = try XCTUnwrap(asks(model).first?.id)
        model.feedMovedAt = nil
        model.leaveForAsk(key)
        XCTAssertFalse(model.onRecord, "LEAVE did not go off the record at once")
        XCTAssertEqual(model.noAIs?.by, by, "the band does not show the reason")
        XCTAssertTrue(wait(5) { self.sent(server, start, "ai_out").count == 1 }, "LEAVE sent no `ai_out`")
        let out = sent(server, start, "ai_out")[0]
        XCTAssertEqual(out["reason"] as? String, "no_ais")
        XCTAssertEqual(out["by"] as? String, by)
        XCTAssertEqual(out["heard"] as? String, event["heard"] as? String)
        XCTAssertEqual(out["at"] as? String, (event["requested_at"] ?? event["at"]) as? String,
                       "LEAVE's `at` is not the request's time (or, from the schedule, when the ask came)")
        var echo: [String: Any] = ["type": "event", "kind": "ai_out", "at": Clock.stamp(), "reason": "no_ais", "by": by,
                                   "samples": 0, "talk": until.map { talk(until: $0) as Any } ?? NSNull()]
        echo["requested_at"] = out["at"]
        echo["heard"] = out["heard"]
        server.send(echo, to: start)
        server.send(["type": "status", "session_id": id, "ai_out": true, "ai_out_reason": "no_ais", "mode": "casual"],
                    to: start)
        if let until {
            XCTAssertTrue(wait(5) { model.noAIs?.until == Clock.stamp(until) }, "the echo did not bring the talk's end")
        } else {
            settle(0.5)
        }
        XCTAssertEqual(model.noAIs?.asked_at, out["at"] as? String, "the request's time is not kept with the leave")
        XCTAssertNotNil(model.noAIs?.left_at)
        return start
    }

    /// Before the talk's scheduled end (`talk.until` ahead), BACK ON THE RECORD asks first: still off, nothing sent;
    /// STAY OFF keeps him out (the notice back, no `ai_in`, nothing recorded); the record key asks the same; YES goes
    /// back on with one plain `ai_in`, and no `no_ais` answer ever goes.
    func testTheBackKeyAsksBeforeTheTalksEnd() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        let start = try leftByLeave(server, model, "w15r-ask", until: Date().addingTimeInterval(900))
        settle(0.5)
        let size = Self.audioSize()

        model.backTapped()
        XCTAssertTrue(model.askingBack, "BACK ON THE RECORD did not ask before the talk's end")
        XCTAssertFalse(model.onRecord, "the question put it back on before YES")
        model.stayOff()
        XCTAssertFalse(model.askingBack)
        XCTAssertFalse(model.onRecord, "STAY OFF put it back on")
        XCTAssertNotNil(model.noAIs, "STAY OFF took the notice down")
        settle(1.0)
        XCTAssertEqual(sent(server, start, "ai_in").count, 0, "an `ai_in` went before YES")
        XCTAssertLessThanOrEqual(Self.audioSize(), size, "it recorded while still off")

        model.toggleRecord()
        XCTAssertTrue(model.askingBack, "the record key did not ask before the talk's end")
        XCTAssertFalse(model.onRecord)
        model.backOnRecord()
        XCTAssertTrue(model.onRecord, "YES did not bring it back on the record")
        XCTAssertNil(model.noAIs)
        XCTAssertTrue(wait(5) { self.sent(server, start, "ai_in").count == 1 }, "YES sent no `ai_in`")
        XCTAssertEqual(sent(server, start, "ai_in").first?.keys.sorted(), ["type"], "YES's `ai_in` is not plain")
        XCTAssertEqual(sent(server, start, "no_ais").count + sent(server, start, "no_ais_stay").count, 0,
                       "an answer to the leave went")
        XCTAssertTrue(wait(5) { Self.audioSize() > size + 16_000 }, "nothing was recorded once back on")
        model.endSession()
        server.stop(start)
    }

    /// With no talk known (`talk` null), one tap on BACK ON THE RECORD brings him back: no question, one `ai_in`.
    func testTheBackKeyComesBackAtOnceWithNoTalk() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        let start = try leftByLeave(server, model, "w15r-no-talk", until: nil)
        XCTAssertNil(model.noAIs?.until)
        model.backTapped()
        XCTAssertFalse(model.askingBack, "BACK ON THE RECORD asked with no talk known")
        XCTAssertTrue(model.onRecord, "one tap did not bring it back")
        XCTAssertTrue(wait(5) { self.sent(server, start, "ai_in").count == 1 }, "the tap sent no `ai_in`")
        XCTAssertEqual(sent(server, start, "no_ais").count, 0, "a `no_ais` answer went")
        model.endSession()
        server.stop(start)
    }

    /// After the talk's scheduled end (`talk.until` passed, on the conference's clock), one tap brings him back; the
    /// record key's tap is the same.
    func testTheBackKeyComesBackAtOnceAfterTheTalk() throws {
        let model = try live("w15r-after")
        try leftByServer(model, leaveEvent(at: 100, talkUntil: Date().addingTimeInterval(-60)))
        XCTAssertNotNil(model.noAIs?.until)
        model.backTapped()
        XCTAssertFalse(model.askingBack, "BACK ON THE RECORD asked after the talk's end")
        XCTAssertTrue(model.onRecord, "one tap after the talk's end did not bring it back")
        XCTAssertNil(model.noAIs)

        let key = try live("w15r-after-key")
        try leftByServer(key, leaveEvent(at: 100, talkUntil: Date().addingTimeInterval(-60)))
        key.toggleRecord()
        XCTAssertFalse(key.askingBack, "the record key asked after the talk's end")
        XCTAssertTrue(key.onRecord)
    }

    /// *(w15 with W16 Words Tap, train 39)* The words' tap (`openTranscriptFromWords`: the band's tap layer and the
    /// `hearing.open` element's action) opens no Transcript while the band's face is the no-AIs notice or its question,
    /// whose keys are his answer; back on the record, the words open it again. (Where the layer lies over the band, and
    /// that the face's keys take their own taps, is proved on a simulator: `checks/w15_phone_rules.py`.)
    func testTheNoAIsFaceIsNeverTheTranscript() throws {
        let model = try live("w15r-face")
        try leftByServer(model, leaveEvent(at: 100, talkUntil: Date().addingTimeInterval(900)))
        XCTAssertNotNil(model.noAIs, "the leave did not show")
        model.openTranscriptFromWords()
        XCTAssertNil(model.drawer, "a tap on the no-AIs face opened the Transcript")
        model.backTapped()
        XCTAssertTrue(model.askingBack, "BACK ON THE RECORD did not ask before the talk's end")
        model.openTranscriptFromWords()
        XCTAssertNil(model.drawer, "a tap on the band's question opened the Transcript")
        XCTAssertTrue(model.askingBack, "a tap on the band's question took the question down")
        model.backOnRecord()
        XCTAssertTrue(model.onRecord, "YES did not bring it back on the record")
        model.openTranscriptFromWords()
        XCTAssertEqual(model.drawer, .transcript, "back on the record, the words did not open the Transcript")
    }

    // MARK: (the Merge Captain's review of 49b7993) R1, R6 to R9

    /// The server's echo of an `ai_out` the phone sent for a LEAVE: its reason, `by` and words, `requested_at` the
    /// `at` it carried, and the talk (`until`, when one is given).
    private func echo(of out: [String: Any], until: Date?) -> [String: Any] {
        var event: [String: Any] = ["type": "event", "kind": "ai_out", "at": Clock.stamp(), "samples": 0,
                                    "reason": "no_ais", "by": out["by"] ?? "tap",
                                    "talk": until.map { talk(until: $0) as Any } ?? NSNull()]
        event["requested_at"] = out["at"]
        event["heard"] = out["heard"]
        return event
    }

    private func status(_ id: String, out: Bool, reason: String?) -> [String: Any] {
        ["type": "status", "session_id": id, "ai_out": out, "ai_out_reason": reason.map { $0 as Any } ?? NSNull(),
         "mode": "casual"]
    }

    /// The session's taps the server has not confirmed yet, as kept on disk.
    private static func intents() -> [[String: Any]] {
        Self.stored().first?["intents"] as? [[String: Any]] ?? []
    }

    /// *(R1)* Out for no AIs before the talk's end, the record key on a page asks where the question can be seen: on a
    /// card's page, under the Menu, on a new conversation's page and on a page left open when the notification's LEAVE
    /// was used, the page and the drawer close and the band asks. YES goes back on with one plain `ai_in`.
    func testTheRecordKeyOnAPageAsksInSight() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        let start = try leftByLeave(server, model, "w15r-page-key", until: Date().addingTimeInterval(900))
        server.send(["type": "card", "id": "cA", "kind": "comment", "text": "A card from the talk.",
                     "emitted_at": Clock.stamp()], to: start)
        XCTAssertTrue(wait(5) { model.cards.contains { $0.id == "cA" } }, "the server's card never came")

        model.openPage("cA")
        XCTAssertEqual(model.page, "cA")
        model.toggleRecord()
        XCTAssertTrue(model.askingBack, "the record key on a card's page did not ask")
        XCTAssertNil(model.page, "the question was asked under a card's page, where it cannot be seen")
        model.stayOff()
        model.drawer = .menu
        model.toggleRecord()
        XCTAssertTrue(model.askingBack)
        XCTAssertNil(model.drawer, "the question was asked under the Menu")
        model.stayOff()
        model.openPage(nil)
        XCTAssertEqual(model.page, AppModel.newChat)
        model.toggleRecord()
        XCTAssertTrue(model.askingBack, "the record key on a new conversation's page did not ask")
        XCTAssertNil(model.page, "the question was asked under a new conversation's page")
        XCTAssertFalse(model.onRecord, "the question put it back on before YES")
        model.backOnRecord()
        XCTAssertTrue(model.onRecord, "YES did not bring it back on the record")
        XCTAssertTrue(wait(5) { self.sent(server, start, "ai_in").count == 1 }, "YES sent no `ai_in`")
        XCTAssertEqual(sent(server, start, "ai_in").first?.keys.sorted(), ["type"], "YES's `ai_in` is not plain")

        // A page left open when the notification's LEAVE is used (a talk the schedule marks, its card under the page).
        model.openPage("cA")
        server.send(askEvent(by: "schedule", talk: talk(until: Date().addingTimeInterval(1500))), to: start)
        XCTAssertTrue(wait(5) { model.askWaiting }, "the schedule's ask showed no card")
        let key = try XCTUnwrap(asks(model).last?.id)
        model.askAlertAnswered(.leave, key: key, scope: model.alertScope)
        XCTAssertFalse(model.onRecord, "the notification's LEAVE did not go off the record")
        XCTAssertEqual(model.page, "cA", "the notification's LEAVE closed the page")
        model.toggleRecord()
        XCTAssertTrue(model.askingBack, "the record key on the page left open did not ask")
        XCTAssertNil(model.page, "the question was asked under the page left open")
        model.backOnRecord()
        XCTAssertTrue(wait(5) { self.sent(server, start, "ai_in").count == 2 }, "the second YES sent no `ai_in`")
        model.endSession()
        server.stop(start)
    }

    /// *(R6, R7)* One request, one card, by when it was made: the server's replay of an ask the phone shows (to a phone
    /// that resumes: the same event, the same `id`), or of one he answered, raises no second card, haptic or
    /// notification, however late it comes (the backlog's own reading of a request he answered STAY, a minute on, has
    /// an id of its own and is the same request by its time); the schedule's replay too; an ask the phone never saw is
    /// shown.
    func testOneCardPerRequestByWhenItWasMade() throws {
        let model = try live("w15r-replay")
        let alerts = FakeAlerts()
        model.alerts = alerts
        let first = askEvent(by: "server", requested: Date().addingTimeInterval(-5))
        try feed(model, first)
        XCTAssertEqual(asks(model).count, 1, "the server's ask showed no card")
        var replay = first
        replay["at"] = Clock.stamp(Date().addingTimeInterval(1))
        try feed(model, replay)
        XCTAssertEqual(asks(model).count, 1, "the replay of the ask in view (the same `id`) showed a second card")
        XCTAssertEqual(model.askBuzzes, 1, "the replay of the ask in view asked for a second haptic")
        XCTAssertEqual(alerts.posts.count, 1, "the replay of the ask in view posted a second notification")

        let marked: [String: Any] = ["title": "Tidal memory", "stage": "Stage 2", "starts_at": at(0),
                                     "ends_at": at(1800), "until": at(1800)]
        let schedule = askEvent(by: "schedule", talk: marked)
        try feed(model, schedule)
        XCTAssertEqual(asks(model).count, 2, "a talk marked without AIs showed no card")
        var again = schedule
        again["at"] = Clock.stamp(Date().addingTimeInterval(2))
        try feed(model, again)
        XCTAssertEqual(asks(model).count, 2, "the replay of the schedule's ask (the same `id`) showed a second card")

        // STAY on the first; then the backlog's own reading of the same request (its words as it heard them), however
        // late it arrives: when an ask arrives never counts, only when its request was made.
        model.feedMovedAt = nil
        model.stayForAsk(asks(model)[0].id)
        XCTAssertEqual(asks(model)[0].ask?.answer, .stayed)
        var backlog = askEvent(by: "server", requested: Date().addingTimeInterval(-3))
        backlog["heard"] = "no ais in this session"
        try feed(model, backlog)
        XCTAssertEqual(asks(model).count, 2, "a request he answered STAY was asked again when it came a minute on")
        XCTAssertEqual(model.askBuzzes, 2, "a replay asked for a haptic")
        XCTAssertEqual(alerts.posts.count, 2, "a replay posted a notification")

        try feed(model, askEvent(by: "server", requested: Date().addingTimeInterval(-200)))
        XCTAssertEqual(asks(model).count, 3, "a request the phone never saw showed no card")
        XCTAssertEqual(model.askBuzzes, 3)
        XCTAssertEqual(alerts.posts.count, 3)
    }

    /// *(R8)* An earlier LEAVE's reason never lands on a later pause of his own. Off the link: LEAVE (a talk on until
    /// later), YES back, his own pause; the server's answers then come in order (the leave's echo with its talk, his
    /// return, his pause, each with its status). Nothing on the screen or in the saved session says a speaker asked, and
    /// one tap brings him back.
    func testAnOldLeaveNeverReasonsALaterPause() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        let id = "w15r-old-leave"
        let start = linked(server, model, id)
        let until = Date().addingTimeInterval(900)
        server.send(askEvent(by: "schedule", talk: talk(until: until)), to: start)
        XCTAssertTrue(wait(5) { model.askWaiting }, "the schedule's ask showed no card")
        let first = try XCTUnwrap(asks(model).first?.id)
        model.feedMovedAt = nil
        model.leaveForAsk(first)
        model.backTapped()
        XCTAssertTrue(model.askingBack)
        model.backOnRecord()
        model.toggleRecord()
        XCTAssertFalse(model.onRecord)
        XCTAssertNil(model.noAIs, "his own pause shows a speaker's reason")
        XCTAssertTrue(wait(5) { self.sent(server, start, "ai_out").count == 2 && self.sent(server, start, "ai_in").count == 1 },
                      "the three taps did not go")
        let leave = sent(server, start, "ai_out")[0]
        server.send(echo(of: leave, until: until), to: start)
        server.send(status(id, out: true, reason: "no_ais"), to: start)
        server.send(["type": "event", "kind": "ai_in", "at": Clock.stamp(), "samples": 0], to: start)
        server.send(status(id, out: false, reason: nil), to: start)
        server.send(["type": "event", "kind": "ai_out", "at": Clock.stamp(), "samples": 0], to: start)
        server.send(status(id, out: true, reason: nil), to: start)
        XCTAssertTrue(wait(5) { Self.intents().isEmpty }, "the server's answers did not confirm the taps: \(Self.intents())")
        settle(0.5)
        XCTAssertFalse(model.onRecord)
        XCTAssertNil(model.noAIs, "the earlier LEAVE's reason landed on his own pause: \(String(describing: model.noAIs))")
        XCTAssertNil(Self.stored().first?["no_ais"], "the saved session keeps the earlier LEAVE's reason")
        model.toggleRecord()
        XCTAssertFalse(model.askingBack, "his own pause asked before coming back")
        XCTAssertTrue(model.onRecord, "one tap did not bring him back")
        XCTAssertTrue(wait(5) { self.sent(server, start, "ai_in").count == 2 }, "the tap back sent no `ai_in`")
        model.endSession()
        server.stop(start)
    }

    /// *(R8)* Two leaves, then their echoes: only the second's reason, words, request time and talk show and are kept
    /// (the first's talk, still on, never makes the second ask first).
    func testASecondLeaveKeepsOnlyItsOwn() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        let id = "w15r-two-leaves"
        let start = linked(server, model, id)
        let until = Date().addingTimeInterval(900)
        server.send(askEvent(by: "schedule", talk: talk(until: until)), to: start)
        XCTAssertTrue(wait(5) { model.askWaiting }, "the schedule's ask showed no card")
        let first = try XCTUnwrap(asks(model).first?.id)
        model.feedMovedAt = nil
        model.leaveForAsk(first)
        model.backTapped()
        model.backOnRecord()
        XCTAssertTrue(model.onRecord)
        var second = askEvent(by: "server", requested: Date().addingTimeInterval(-100))
        second["heard"] = "please turn off your ai agents"
        server.send(second, to: start)
        XCTAssertTrue(wait(5) { self.asks(model).count == 2 && model.askWaiting }, "the transcript's ask showed no card")
        model.feedMovedAt = nil
        model.leaveForAsk(asks(model)[1].id)
        XCTAssertTrue(wait(5) { self.sent(server, start, "ai_out").count == 2 && self.sent(server, start, "ai_in").count == 1 },
                      "the three taps did not go")
        let outs = sent(server, start, "ai_out")
        server.send(echo(of: outs[0], until: until), to: start)
        server.send(status(id, out: true, reason: "no_ais"), to: start)
        server.send(["type": "event", "kind": "ai_in", "at": Clock.stamp(), "samples": 0], to: start)
        server.send(status(id, out: false, reason: nil), to: start)
        server.send(echo(of: outs[1], until: nil), to: start)
        server.send(status(id, out: true, reason: "no_ais"), to: start)
        XCTAssertTrue(wait(5) { Self.intents().isEmpty }, "the server's answers did not confirm the taps: \(Self.intents())")
        settle(0.5)
        let shown = try XCTUnwrap(model.noAIs, "the second leave's reason did not show")
        XCTAssertEqual(shown.heard, "please turn off your ai agents", "the first leave's words: \(shown)")
        XCTAssertEqual(shown.asked_at, outs[1]["at"] as? String, "the first leave's request time: \(shown)")
        XCTAssertNil(shown.until, "the first leave's talk landed on the second: \(shown)")
        let kept = try XCTUnwrap(Self.stored().first?["no_ais"] as? [String: Any], "the reason is not kept")
        XCTAssertEqual(kept["heard"] as? String, "please turn off your ai agents", "kept: \(kept)")
        XCTAssertEqual(kept["asked_at"] as? String, outs[1]["at"] as? String, "kept: \(kept)")
        XCTAssertNil(kept["until"], "the first leave's talk is kept with the second: \(kept)")
        model.backTapped()
        XCTAssertFalse(model.askingBack, "the first leave's talk made the second ask first")
        XCTAssertTrue(model.onRecord)
        model.endSession()
        server.stop(start)
    }

    /// *(R9)* Moved back when an ask comes, nothing in the feed moves (UI never jumps) and LATEST says it: `↑ LEAVE?`
    /// while the ask waits above the card in view, cards after it included; one tap lands on the ask, then the cards
    /// after it are counted; scrolled past it, LATEST says it again; answered, LATEST counts again.
    func testLatestSaysAnAskWaitsAbove() throws {
        let model = try live("w15r-latest")
        let up = model.settings.cards == .sideways ? "←" : "↑"
        try card(model, "cA", "The first card.", at: 60)
        try card(model, "cB", "The second card.", at: 70)
        model.feedRested("cA")
        XCTAssertEqual(model.latestLabel, "\(up) LATEST")
        try feed(model, askEvent(by: "server"))
        let key = try XCTUnwrap(asks(model).first?.id)
        XCTAssertEqual(model.surfaced, "cA", "the ask moved the feed while he was moved back")
        XCTAssertEqual(model.latestLabel, "\(up) LEAVE?", "LATEST does not say an ask waits above")
        try card(model, "cC", "A card after the ask.", at: 90)
        XCTAssertEqual(model.latestLabel, "\(up) LEAVE?", "a card after the ask hid it")
        model.jumpToLatest()
        XCTAssertEqual(model.surfaced, key, "one tap on LATEST did not land on the ask")
        XCTAssertEqual(model.latestLabel, "\(up) 1 NEW", "the card after the ask is not counted")
        model.feedRested("cA")
        XCTAssertEqual(model.latestLabel, "\(up) LEAVE?", "scrolled past the ask, LATEST does not say it waits")
        model.jumpToLatest()
        model.feedMovedAt = nil
        model.stayForAsk(key)
        model.feedRested("cA")
        XCTAssertEqual(model.latestLabel, "\(up) 1 NEW", "an answered ask still shows on LATEST")
        model.jumpToLatest()
        XCTAssertEqual(model.surfaced, "cC", "once answered, LATEST did not go to the newest")
    }

    /// *(the Captain's fix 3; the Merge Captain's verification of 39c3a573, point 5)* LEAVE and STAY keep rule 8 per
    /// card, as ✕ does: inside the 0.8 s after the feed moved, on an ask card the move left where it was (a card under
    /// it replaced) they answer; on one the move moved (a card arriving over it) they do nothing, nor does ✕.
    func testLeaveAndStayTakeTheCardsOwnGuard() throws {
        /// An ask in view over card q1, then q1 replaced by a longer card: the feed moved, the ask did not.
        func askOverAReplacement(_ id: String) throws -> (AppModel, String) {
            let model = try live(id)
            try card(model, "q1", "The tide tables were old.", at: 60)
            try feed(model, askEvent(by: "server"))
            let key = try XCTUnwrap(asks(model).first?.id)
            XCTAssertEqual(model.surfaced, key, "the ask did not come into view")
            model.feedMovedAt = nil
            try feed(model, ["type": "card", "id": "w1", "kind": "comment", "emitted_at": at(61), "replaces": "q1",
                             "text": "The tide tables were wrong all summer, and the harbour master knew it by June."])
            XCTAssertNotNil(model.card(for: "w1"), "the control failed: the card under the ask was not replaced")
            XCTAssertTrue(model.feedGuarded, "the control failed: the replacement under the ask set no guard")
            XCTAssertFalse(model.feedGuards(key), "the control failed: the replacement moved the ask")
            return (model, key)
        }

        let (stay, stayKey) = try askOverAReplacement("w15r-guard-stay")
        stay.stayForAsk(stayKey)
        XCTAssertEqual(asks(stay).first?.ask?.answer, .stayed, "STAY on an ask the feed's move left in place did nothing")
        XCTAssertTrue(stay.onRecord)

        let (leave, leaveKey) = try askOverAReplacement("w15r-guard-leave")
        leave.leaveForAsk(leaveKey)
        XCTAssertEqual(asks(leave).first?.ask?.answer, .left, "LEAVE on an ask the feed's move left in place did nothing")
        XCTAssertFalse(leave.onRecord, "LEAVE on an ask the feed's move left in place did not go off the record")

        let (closing, closeKey) = try askOverAReplacement("w15r-guard-close")
        closing.close(closeKey)
        XCTAssertEqual(asks(closing).first?.ask?.answer, .stayed, "✕ on an ask the feed's move left in place did nothing")

        // A card arriving over the ask moves it: inside the guard, LEAVE, STAY and ✕ do nothing.
        let moved = try live("w15r-guard-moved")
        try feed(moved, askEvent(by: "server"))
        let key = try XCTUnwrap(asks(moved).first?.id)
        moved.feedMovedAt = nil
        try card(moved, "cA", "A card over the ask.", at: 90)
        XCTAssertEqual(moved.surfaced, "cA", "the control failed: the card did not come into view over the ask")
        XCTAssertTrue(moved.feedGuards(key), "the control failed: the arrival left the ask unguarded")
        moved.leaveForAsk(key)
        moved.stayForAsk(key)
        moved.close(key)
        XCTAssertNil(asks(moved).first?.ask?.answer, "a tap inside the guard answered an ask the feed just moved")
        XCTAssertTrue(moved.onRecord, "a tap inside the guard took him off the record")
    }

    // MARK: (the Merge Captain's review of 5f848f6) the fallback list

    /// If the bundled list cannot be read, the few patterns that stand in keep the rule the list keeps: an AI word and
    /// a request about its presence in one clause. Every stay example of the bundled list and the bare phrases the rule
    /// dropped ("no agents", "no recording", "without AIs", "AI-free" as a topic) stay; most requests still leave.
    func testTheFallbackLeavesOnlyOnARequest() throws {
        let fallback = NoAIsPhrases.fallback
        let lists = try Self.bundledExamples()
        let stay = lists.stay + [
            "It runs on the device: no cloud, no recording.",
            "With no agents in the pipeline, latency dropped by half.",
            "There are no AIs in this room that could do what you just did.",
            "What would this conference be without AIs in the room?",
            "Who decides when a session is AI-free?",
            "Should we ask the AIs to leave when a speaker wants privacy?",
            "so last year somebody stood up and said no AIs in this room please and the whole thing stopped",
        ]
        let left = stay.compactMap { text in fallback.heard(text).map { "\(text) (heard \($0))" } }
        XCTAssertEqual(left, [], "the fallback leaves on ordinary talk")
        for request in ["Before we start, no AIs in this session please.", "This session is AI-free.",
                        "Please turn off your AI agents now.", "AIs, please leave the room; this part is for people.",
                        "I'd ask that all AI agents leave the room.", "Please don't record this."] {
            XCTAssertNotNil(fallback.heard(request), "the fallback missed: \(request)")
        }
        let heard = lists.leave.filter { fallback.heard($0) != nil }.count
        XCTAssertGreaterThan(heard * 2, lists.leave.count, "the fallback heard \(heard) of \(lists.leave.count) requests")
    }

    // MARK: helpers

    /// The bundled list's own examples (`no_ais.json`): `leave` and `stay`.
    private static func bundledExamples() throws -> (leave: [String], stay: [String]) {
        struct File: Decodable {
            struct Lists: Decodable {
                let leave: [String]
                let stay: [String]
            }

            let examples: Lists
        }
        let url = try XCTUnwrap(Bundle(for: W15ReviewProbes.self).url(forResource: "no_ais", withExtension: "json"),
                                "no_ais.json is not bundled")
        let lists = try JSONDecoder().decode(File.self, from: Data(contentsOf: url)).examples
        return (lists.leave, lists.stay)
    }

    /// Every stored session's `session.json`, as written.
    private static func stored() -> [[String: Any]] {
        let dirs = (try? FileManager.default.contentsOfDirectory(at: LocalSession.sessionsRoot,
                                                                 includingPropertiesForKeys: nil)) ?? []
        return dirs.compactMap { dir in
            (try? Data(contentsOf: dir.appendingPathComponent("session.json")))
                .flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
        }
    }

    /// The bytes in every stored session's `audio.pcm`.
    private static func audioSize() -> Int {
        let dirs = (try? FileManager.default.contentsOfDirectory(at: LocalSession.sessionsRoot,
                                                                 includingPropertiesForKeys: nil)) ?? []
        return dirs.reduce(0) { total, dir in
            let path = dir.appendingPathComponent("audio.pcm").path
            return total + (((try? FileManager.default.attributesOfItem(atPath: path))?[.size] as? NSNumber)?.intValue ?? 0)
        }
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

    /// A 440 Hz tone, 16 kHz mono, as a WAV file.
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

/// (w15 review) The words relay's wire (LiveWords.swift, `RelayWords`) on 127.0.0.1, scripted: each connection is a
/// run; it counts the chunks fed to it and says a result when told, on the newest run, at the samples it has reached.
/// (Named apart from W16 Phone Words' `FakeRelay`, a relay of another script, since train 39.)
final class NoAIsRelay: @unchecked Sendable {
    struct Failed: Error {}

    private final class Run {
        let connection: NWConnection
        var buffer = Data()
        var chunks = 0
        var reached: UInt64 = 0
        var closed = false
        init(_ connection: NWConnection) { self.connection = connection }
    }

    private let queue = DispatchQueue(label: "com.gregorovich.familiar.probes.fake-relay")
    private let listener: NWListener
    private let lock = NSLock()
    private var runs: [Run] = []
    private(set) var port: UInt16 = 0

    init() throws {
        let parameters = NWParameters.tcp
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

    var address: String { "127.0.0.1:\(port)" }

    /// Chunks fed to every run so far.
    var chunks: Int { lock.withLock { runs.reduce(0) { $0 + $1.chunks } } }

    /// Whether the newest run is still open (the app has not stopped it).
    var open: Bool { lock.withLock { runs.last.map { !$0.closed } ?? false } }

    /// Says `text` as one result on the newest open run, its words ending at the samples it has reached. False when
    /// no run is open.
    @discardableResult
    func say(_ text: String, final: Bool) -> Bool {
        guard let run = lock.withLock({ runs.last(where: { !$0.closed }) }) else { return false }
        let end = Double(lock.withLock { run.reached }) / 16_000
        let words = text.split(separator: " ").map(String.init)
        let start = max(0, end - 2.4)
        let step = 2.4 / Double(max(1, words.count))
        let result: [String: Any] = [
            "words": words.enumerated().map { i, w in
                ["text": " " + w, "start": start + Double(i) * step, "end": start + Double(i + 1) * step]
            },
            "final": final, "start": start, "end": end,
        ]
        send(["result": result], on: run)
        return true
    }

    func close() {
        listener.cancel()
        lock.withLock { runs }.forEach { $0.connection.cancel() }
    }

    private func send(_ object: [String: Any], on run: Run) {
        guard var data = try? JSONSerialization.data(withJSONObject: object) else { return }
        data.append(0x0A)
        run.connection.send(content: data, completion: .idempotent)
    }

    private func accept(_ connection: NWConnection) {
        let run = Run(connection)
        lock.withLock { runs.append(run) }
        connection.start(queue: queue)
        send(["status": "listening", "reason": "probe relay"], on: run)
        receive(run)
    }

    private func receive(_ run: Run) {
        run.connection.receive(minimumIncompleteLength: 1, maximumLength: 1 << 16) { [weak self] data, _, done, error in
            guard let self else { return }
            if let data { self.take(data, run) }
            if done || error != nil {
                self.lock.withLock { run.closed = true }
                return
            }
            self.receive(run)
        }
    }

    /// Frames: an 8-byte big-endian sample index, a 4-byte big-endian byte count, the PCM.
    private func take(_ data: Data, _ run: Run) {
        lock.withLock {
            run.buffer.append(data)
            while run.buffer.count >= 12 {
                let bytes = [UInt8](run.buffer.prefix(12))
                let sample = bytes[0..<8].reduce(UInt64(0)) { $0 << 8 | UInt64($1) }
                let count = Int(bytes[8..<12].reduce(UInt32(0)) { $0 << 8 | UInt32($1) })
                guard run.buffer.count >= 12 + count else { return }
                run.buffer = Data(run.buffer.dropFirst(12 + count))
                run.chunks += 1
                run.reached = sample + UInt64(count / 2)
            }
        }
    }
}

/// *(w15, 9:52 AM)* The system's notifications stood in for: what was posted, removed and asked, and whether he was
/// ever asked about notifications.
@MainActor
final class FakeAlerts: AskAlerts {
    struct Post {
        let ask: NoAIsAsk
        let key: String
        let scope: String
    }

    var undetermined = false
    private(set) var posts: [Post] = []
    private(set) var removed: [String] = []
    private(set) var clears = 0
    private(set) var asked = 0
    /// *(T4)* The dead man's notification set and taken away.
    private(set) var deadManArms = 0
    private(set) var deadManDisarms = 0

    func post(_ ask: NoAIsAsk, key: String, scope: String) { posts.append(Post(ask: ask, key: key, scope: scope)) }
    func remove(keys: [String], scope: String) { removed += keys }
    func clear() { clears += 1 }
    func whenUndetermined(_ undetermined: @escaping @MainActor @Sendable () -> Void) {
        if self.undetermined { undetermined() }
    }
    func askPermission() { asked += 1 }
    func armDeadMan() { deadManArms += 1 }
    func disarmDeadMan() { deadManDisarms += 1 }
    /// *(battery warning)* Each battery notice's percent, in order.
    private(set) var batteryPosts: [Int] = []
    func postBattery(percent: Int) { batteryPosts.append(percent) }
}
