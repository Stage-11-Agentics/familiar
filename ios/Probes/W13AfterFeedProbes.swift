import AVFoundation
import XCTest

/// (w13) Three follow-ups to 0.8's feed, each on the phone's own code: C, a feed write in the gap of a session's naming
/// never leaves a pending folder (and one left by an older build goes at the next launch); F6, the reply to a question
/// asked on a card he closed brings the card back; F7, a rating still on its way at End is delivered by its own
/// session's engine, after a relaunch too, and its card shows what came of it; no other session ever sends it.
/// Sessions run on `FakeServer`, which names, answers and stops them only when told.
@MainActor
final class W13AfterFeedProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        // (w12) Recorders are one list for the whole process: one left by another probe would be taken up by this
        // probe's Start (ended, and counted among `finishing` against a server long closed).
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w13-after-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 30)
    }

    override func tearDown() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    // MARK: C: the pending folder and the naming's gap

    /// C, the exact window: `adopt` moves `pending-<start_id>` to the server's id and only then writes the metadata
    /// with the new name. A feed write for the pending name in between finds no pending folder and metadata that still
    /// says pending: it must not make the folder again (a folder holding only `feed.json`, the write lost to the
    /// named session). Here the gap is made by hand, as a kill inside it would leave it on disk.
    func testAFeedWriteInTheNamingsGapLeavesNoPendingFolder() throws {
        let startID = UUID().uuidString
        let pendingID = LocalSession.pendingPrefix + startID
        _ = try begin(startID)
        try FileManager.default.moveItem(at: folder(pendingID), to: folder("s-gap"))
        XCTAssertEqual(try storedID(in: folder("s-gap")), pendingID, "the gap was not made")

        LocalSession.keepFeed(feedFile("written in the gap"), in: pendingID)
        LocalSession.flushFeeds()
        XCTAssertFalse(FileManager.default.fileExists(atPath: folder(pendingID).path),
                       "a feed write in the naming's gap made the pending folder again, holding only feed.json")
    }

    /// C, through the real `adopt`: feed writes for the pending name run back to back on another thread while the
    /// session is named, two hundred times (before the fix about one round in forty left one); none leaves a pending
    /// folder, and what was written before the naming moved with the folder.
    func testFeedWritesRacingTheNamingLeaveNoPendingFolder() throws {
        var orphans: [Int] = []
        for round in 0..<200 {
            let startID = UUID().uuidString
            let pendingID = LocalSession.pendingPrefix + startID
            let session = try begin(startID)
            let file = feedFile("round \(round)")
            let stop = Flag()
            let done = DispatchSemaphore(value: 0)
            DispatchQueue.global(qos: .userInitiated).async {
                while !stop.on {
                    LocalSession.keepFeed(file, in: pendingID)
                    LocalSession.flushFeeds()
                }
                done.signal()
            }
            let first = folder(pendingID).appendingPathComponent("feed.json")
            let until = Date().addingTimeInterval(5)
            while !FileManager.default.fileExists(atPath: first.path) && Date() < until { usleep(200) }
            try session.adopt("s-race-\(round)")
            usleep(2_000)
            stop.on = true
            done.wait()
            LocalSession.flushFeeds()
            if FileManager.default.fileExists(atPath: folder(pendingID).path) { orphans.append(round) }
            let kept = try? Data(contentsOf: folder("s-race-\(round)").appendingPathComponent("feed.json"))
            XCTAssertNotNil(kept.flatMap { try? JSONDecoder().decode(LocalSession.FeedFile.self, from: $0) },
                            "round \(round): the feed written before the naming did not move with its folder")
        }
        XCTAssertEqual(orphans, [], "feed writes in the naming's gap left pending folders (rounds \(orphans))")
    }

    /// C at the next launch: a pending folder with no `session.json` (one an older build left) is not a session left
    /// open, nor one of the day's; the launch removes it. A pending session with its metadata stays, left open.
    func testAnOrphanPendingFolderIsRemovedAtLaunch() throws {
        let server = try FakeServer()
        defer { server.close() }
        let orphan = folder(LocalSession.pendingPrefix + UUID().uuidString)
        try FileManager.default.createDirectory(at: orphan, withIntermediateDirectories: true)
        try JSONEncoder().encode(feedFile("an orphan")).write(to: orphan.appendingPathComponent("feed.json"))
        let real = try begin(UUID().uuidString)

        XCTAssertEqual(LocalSession.unfinished()?.id, real.id, "the orphan was taken for the session left open")
        XCTAssertTrue(LocalSession.ended().isEmpty)
        let day = try XCTUnwrap(Calendar.current.dateInterval(of: .day, for: Date()))
        XCTAssertTrue(LocalSession.sessions(on: day, except: nil).isEmpty, "a pending folder is in the day")

        let m = AppModel(config: config(server))
        m.launched()
        XCTAssertEqual(m.screen, .leftOpen, "the real pending session was not shown left open")
        XCTAssertFalse(FileManager.default.fileExists(atPath: orphan.path), "the launch left the orphan pending folder")
        XCTAssertTrue(FileManager.default.fileExists(atPath: folder(real.id).path), "the launch removed a real session")
    }

    // MARK: F6: ✕ on a card with a question out

    /// F6: he closes a card while the question he typed on it waits. Its reply (an answer, after UNDO's 5 s or within
    /// them; or a refusal) goes in its conversation and brings the card back into the feed where it was: unread, its
    /// conversation line fresh, kept so. The feed does not move: the card in view stays, and LATEST counts a card that
    /// came back above it. UNDO goes once its card is back.
    func testAReplyBringsBackACardClosedWhileItsQuestionWaited() throws {
        let server = try FakeServer()
        defer { server.close() }
        let m = AppModel(config: config(server))
        try start(m, on: server, as: "f6-a")
        for id in ["c1", "c2", "c3"] { card(m, id) }
        XCTAssertEqual(m.surfaced, "c3")

        XCTAssertTrue(m.ask("Why noon?", on: "c3"))
        let one = try XCTUnwrap(m.threads["c3"]?.waiting)
        m.close("c3")
        XCTAssertEqual(m.feed.map(\.key), ["c2", "c1"])
        XCTAssertEqual(m.surfaced, "c2")
        XCTAssertTrue(wait(AppModel.undoFor + 2) { m.undo == nil }, "UNDO never went")
        answer(m, "a1", "Because of the tide.", ref: one)
        XCTAssertEqual(m.threads["c3"]?.messages.last?.text, "Because of the tide.")
        XCTAssertEqual(m.feed.map(\.key), ["c3", "c2", "c1"],
                       "the answer to his question left its card closed: it shows only in the Transcript")
        XCTAssertEqual(m.surfaced, "c2", "the feed moved")
        XCTAssertEqual(m.card(for: "c3")?.read, false, "the card came back read")
        XCTAssertEqual(m.threads["c3"]?.fresh, true)
        XCTAssertEqual(m.missed, 1, "LATEST does not count the card back above the one in view")
        LocalSession.flushFeeds()
        XCTAssertEqual(LocalSession.feed(of: "f6-a").cards.map(\.closed), [false, false, false], "kept closed")

        XCTAssertTrue(m.ask("And the gauge?", on: "c1"))
        let two = try XCTUnwrap(m.threads["c1"]?.waiting)
        m.close("c1")
        XCTAssertEqual(m.undo, "c1")
        answer(m, "a2", "It moved in June.", ref: two)
        XCTAssertEqual(m.feed.map(\.key), ["c3", "c2", "c1"], "an answer within UNDO's 5 s left its card closed")
        XCTAssertNil(m.undo, "UNDO still offered for a card already back")
        XCTAssertEqual(m.surfaced, "c2", "the feed moved")
        XCTAssertEqual(m.missed, 1, "LATEST counts a card that came back below the one in view")

        XCTAssertTrue(m.ask("Who said so?", on: "c2"))
        let three = try XCTUnwrap(m.threads["c2"]?.waiting)
        m.close("c2")
        XCTAssertEqual(m.surfaced, "c1")
        receive(m, ["type": "error", "code": "bad_message", "message": "the line was refused", "ref": three])
        XCTAssertEqual(m.threads["c2"]?.messages.last?.text, "the line was refused")
        XCTAssertEqual(m.feed.map(\.key), ["c3", "c2", "c1"], "a refusal of his question left its card closed")
        XCTAssertEqual(m.surfaced, "c1", "the feed moved")

        m.endSession()
        server.stop(server.hellos[0])
        XCTAssertTrue(wait(10) { m.finishing.isEmpty }, "the session never finished")
    }

    // MARK: F7: a rating on its way at End

    /// F7: two ratings go out and End comes before their answers. The ended session's own engine hears them (one
    /// recorded, one refused) while the next session runs: the earlier cards read Sent and Not sent with the server's
    /// reason, kept so for the rest of the day, and nothing went through the next session.
    func testARatingOnItsWayAtEndShowsWhatItsOwnSessionHeard() throws {
        let server = try FakeServer()
        defer { server.close() }
        server.acking = true
        let m = AppModel(config: config(server))
        let a = try start(m, on: server, as: "f7-a")
        card(m, "c1")
        card(m, "c2")
        m.give(.excellent, on: "c1")
        m.give(.notGreat, on: "c2")
        let kept = try XCTUnwrap(m.sends["c1"]?.ref)
        let refused = try XCTUnwrap(m.sends["c2"]?.ref)
        XCTAssertTrue(wait(10) { server.heard(a).filter { $0.type == "react" }.count >= 2 }, "the ratings never went")
        m.endSession()
        XCTAssertTrue(wait(5) { m.screen == .start })

        let b = try start(m, on: server, as: "f7-b")
        let one = AppModel.key("f7-a", "c1"), two = AppModel.key("f7-a", "c2")
        XCTAssertEqual(m.sends[one]?.state, .sending, "before its answer the rating is on its way")
        server.send(#"{"type":"event","kind":"react","target_id":"c1","verdict":"excellent","via":"phone","ref":"\#(kept)"}"#,
                    to: a)
        server.send(#"{"type":"error","code":"unknown_id","message":"no card or proposal 'c2' was sent in this session","ref":"\#(refused)"}"#,
                    to: a)
        XCTAssertTrue(wait(5) { m.sends[one]?.state == .sent }, "what the ended session heard never reached its card")
        XCTAssertTrue(wait(5) { m.sends[two]?.state == .failed })
        XCTAssertEqual(m.feedbackLine(one, at: Date()).text, "Sent: Like · Excellent")
        XCTAssertEqual(m.feedbackLine(two, at: Date()).text,
                       "Not sent: no card or proposal 'c2' was sent in this session")
        settle(1)
        XCTAssertFalse(server.heard(b).contains { $0.type == "react" }, "a rating went through another session")

        // The rest of the day: the next session reads them from the phone as they came out.
        m.endSession()
        XCTAssertTrue(wait(5) { m.screen == .start })
        let c = try start(m, on: server, as: "f7-c")
        XCTAssertEqual(m.feedbackLine(one, at: Date()).text, "Sent: Like · Excellent")
        XCTAssertEqual(m.feedbackLine(two, at: Date()).text,
                       "Not sent: no card or proposal 'c2' was sent in this session")
        settle(1)
        XCTAssertFalse(server.heard(c).contains { $0.type == "react" }, "a rating went through another session")

        m.endSession()
        for startID in [a, b, c] { server.stop(startID) }
        XCTAssertTrue(wait(10) { m.finishing.isEmpty }, "the sessions never finished")
    }

    /// F7 after a relaunch: a rating on its way at End, then a new session, then the app is killed. At the relaunch the
    /// ended session finishes on an engine of its own, which sends the rating again with its ref; its answer shows on
    /// the earlier card. The session left open and resumed never sends it (it went there as `<session>/<id>` and came
    /// back `unknown_id`).
    func testARatingOnItsWayAtEndGoesWithItsOwnSessionAfterARelaunch() throws {
        let server = try FakeServer()
        defer { server.close() }
        server.acking = true
        var first: AppModel? = AppModel(config: config(server))
        let a = try start(first!, on: server, as: "f7-a")
        card(first!, "c1")
        first!.give(.excellent, on: "c1")
        let ref = try XCTUnwrap(first!.sends["c1"]?.ref)
        XCTAssertTrue(wait(10) { server.heard(a).contains { $0.type == "react" } }, "the rating never went")
        first!.endSession()
        XCTAssertTrue(wait(5) { first!.screen == .start })
        try start(first!, on: server, as: "f7-b")
        try kill(&first)

        let next = AppModel(config: config(server))
        next.launched()
        XCTAssertEqual(next.screen, .leftOpen, "the relaunch did not show the session left open")
        XCTAssertTrue(wait(10) { server.hellos.contains("f7-a") }, "the ended session did not finish after the relaunch")
        server.send(#"{"type":"resumed","session_id":"f7-a","next_sample":0}"#, to: "f7-a")
        server.status("f7-a")
        next.resumeLeftOpen()
        XCTAssertTrue(wait(10) { server.hellos.contains("f7-b") }, "RESUME did not resume the session left open")
        server.send(#"{"type":"resumed","session_id":"f7-b","next_sample":0}"#, to: "f7-b")
        server.status("f7-b")
        XCTAssertTrue(wait(10) { next.link == .live })

        let key = AppModel.key("f7-a", "c1")
        XCTAssertTrue(wait(10) { server.heard("f7-a").contains { $0.type == "react" } },
                      "the ended session's own engine never sent its rating after the relaunch")
        server.send(#"{"type":"event","kind":"react","target_id":"c1","verdict":"excellent","via":"phone","ref":"\#(ref)"}"#,
                    to: "f7-a")
        XCTAssertTrue(wait(5) { next.sends[key]?.state == .sent }, "the earlier card never showed its answer")
        XCTAssertEqual(next.feedbackLine(key, at: Date()).text, "Sent: Like · Excellent")
        settle(1)
        XCTAssertFalse(server.heard("f7-b").contains { $0.type == "react" },
                       "the resumed session sent the earlier session's rating")
        LocalSession.flushFeeds()
        XCTAssertEqual(LocalSession.feed(of: "f7-a").cards.first?.sendState, "sent")

        next.endSession()
        for startID in ["f7-a", "f7-b"] { server.stop(startID) }
        XCTAssertTrue(wait(10) { next.finishing.isEmpty }, "the sessions never finished")
    }

    /// The Merge Captain's follow-up: a kill between `adopt`'s move and its save leaves the folder under the server's
    /// name and its metadata still pending. The relaunch reads it under the folder's name: RESUME shows his card, and
    /// once the server has the session again nothing he had is written over (it read the feed under the pending name,
    /// found none, and wrote an empty one over his cards and chats).
    func testAKillBetweenTheNamingsMoveAndItsSaveLosesNoCard() throws {
        let server = try FakeServer()
        defer { server.close() }
        server.acking = true
        var first: AppModel? = AppModel(config: config(server))
        let startID = try start(first!, on: server, as: "s-kill")
        card(first!, "c1")
        LocalSession.flushFeeds()
        XCTAssertEqual(LocalSession.feed(of: "s-kill").cards.count, 1, "the control failed: his card was not kept")
        try kill(&first)
        let meta = folder("s-kill").appendingPathComponent("session.json")
        var stored = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: meta)) as? [String: Any])
        stored["session_id"] = LocalSession.pendingPrefix + startID   // the kill fell between the move and the save
        try JSONSerialization.data(withJSONObject: stored).write(to: meta, options: .atomic)

        let next = AppModel(config: config(server))
        next.launched()
        XCTAssertEqual(next.screen, .leftOpen, "the relaunch did not show the session left open")
        let before = server.hellos.count
        next.resumeLeftOpen()
        XCTAssertEqual(next.cards.count, 1, "RESUME did not show his card")
        XCTAssertTrue(wait(10) { server.hellos.count > before }, "RESUME never said hello")
        let hello = try XCTUnwrap(server.hellos.last)
        if hello == "s-kill" {
            server.send(#"{"type":"resumed","session_id":"s-kill","next_sample":0}"#, to: hello)
        } else {
            server.name(hello, as: "s-kill")
        }
        server.status(hello)
        XCTAssertTrue(wait(10) { next.link == .live }, "the session never went live again")
        settle(0.5)
        LocalSession.flushFeeds()
        XCTAssertEqual(next.cards.count, 1, "his card left the screen once the server had the session")
        XCTAssertEqual(LocalSession.feed(of: "s-kill").cards.count, 1, "his card was written over in the feed")
        XCTAssertFalse(FileManager.default.fileExists(atPath: folder(LocalSession.pendingPrefix + startID).path))

        next.endSession()
        server.stop(hello)
        XCTAssertTrue(wait(10) { next.finishing.isEmpty }, "the session never finished")
    }

    // MARK: helpers

    /// The session id kept in a folder's `session.json`, as written (not as a launch reads it).
    private func storedID(in dir: URL) throws -> String? {
        let data = try Data(contentsOf: dir.appendingPathComponent("session.json"))
        return (try JSONSerialization.jsonObject(with: data) as? [String: Any])?["session_id"] as? String
    }

    private func config(_ server: FakeServer) -> LaunchConfig {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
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

    private func card(_ model: AppModel, _ id: String) {
        receive(model, ["type": "card", "id": id, "kind": "fact", "text": "The first cut is at noon.",
                        "emitted_at": Clock.stamp()])
        model.feedMovedAt = nil
    }

    private func answer(_ model: AppModel, _ id: String, _ text: String, ref: String) {
        receive(model, ["type": "card", "id": id, "kind": "answer", "text": text, "ref": ref,
                        "emitted_at": Clock.stamp()])
    }

    private func begin(_ startID: String) throws -> LocalSession {
        try LocalSession.begin(startID: startID, server: URL(string: "ws://127.0.0.1:9/ws")!, realm: .personal,
                               mode: .talk, agent: "gregorovich", consented: true, offRecord: false)
    }

    private func folder(_ id: String) -> URL {
        LocalSession.sessionsRoot.appendingPathComponent(id, isDirectory: true)
    }

    private func feedFile(_ text: String) -> LocalSession.FeedFile {
        LocalSession.FeedFile(cards: [LocalSession.StoredCard(
            msg: #"{"type":"card","id":"y1","kind":"chat","text":"\#(text)","emitted_at":"\#(Clock.stamp())"}"#)])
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

/// A flag two threads read and set.
private final class Flag: @unchecked Sendable {
    private let lock = NSLock()
    private var value = false

    var on: Bool {
        get { lock.withLock { value } }
        set { lock.withLock { value = newValue } }
    }
}
