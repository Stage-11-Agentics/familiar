import AVFoundation
import UIKit
import XCTest

/// *(w15 head B; the Merge Captain's verification of bb30816d, points 5 and 6)* His STAY waiting to go is kept with his
/// other taps (`LocalSession.Intent`, type `no_ais_stay`): a span removed from the recording before it lowers its
/// `samples` by what was removed, and a relaunch still sends it, once, until the server's `no_ais_stay` event says it
/// has it. Run: `ios/probe.py W15StayProbes` on Atlas.
@MainActor
final class W15StayProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w15s-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 1.5)
    }

    override func tearDown() {
        NotificationCenter.default.post(name: UIApplication.willEnterForegroundNotification, object: nil)
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    /// The link is down (named, no `status`) while the room is recorded; he taps STAY on the phone's own ask. Then a
    /// viewer's pause from inside that recording (an `ai_out` event, `at` before his tap) removes its tail from the
    /// file before anything went. On the first `status` the STAY goes, ahead of the backlog, and its `samples` is what
    /// the file holds before his tap now: lowered by what was removed.
    func testAQueuedStaysSamplesMoveWithARemoval() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        let start = server.hellos[0]
        server.name(start, as: "w15s-cut")                    // named, no `status`: nothing goes yet
        XCTAssertTrue(wait(10) { Self.audioSize() > 0 }, "nothing was recorded (the control)")
        let began = Date()
        settle(3)                                             // the room has played out
        let written = Self.audioSize() / 2
        XCTAssertGreaterThan(written, 16_000, "the room was not recorded")
        let key = try ask(model)
        model.stayForAsk(key)
        XCTAssertEqual(model.cards.first { $0.id == key }?.ask?.answer, .stayed)
        settle(0.5)

        server.send(["type": "event", "id": "e1", "kind": "ai_out", "at": Clock.stamp(began.addingTimeInterval(0.6)),
                     "samples": 0], to: start)
        XCTAssertTrue(wait(5) { Self.audioSize() / 2 < written }, "the viewer's pause removed nothing (the control)")
        let left = Self.audioSize() / 2
        server.status(start)
        XCTAssertTrue(wait(5) { self.sent(server, start, "no_ais_stay").count == 1 }, "STAY never went")
        let stay = sent(server, start, "no_ais_stay")[0]
        XCTAssertEqual((stay["samples"] as? NSNumber)?.intValue, left,
                       "STAY's `samples` did not move with the removal (\(written) recorded, \(left) left): \(stay)")
        settle(0.5)
        XCTAssertEqual(sent(server, start, "no_ais_stay").count, 1, "STAY went twice")
        model.endSession()
        server.stop(start)
    }

    /// STAY tapped with the link down, then the app killed before it went: the relaunch's RESUME sends it, once, with
    /// the samples recorded at his tap, ahead of the backlog. The server's `no_ais_stay` event confirms it: a second
    /// relaunch sends nothing.
    func testAQueuedStayOutlivesARelaunch() throws {
        let server = try FakeServer()
        defer { server.close() }
        let id = "w15s-relaunch"
        var first: AppModel? = AppModel(config: config(server: server.url))
        first!.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        let start = server.hellos[0]
        server.name(start, as: id)                            // named, no `status`: nothing goes yet
        XCTAssertTrue(wait(10) { Self.audioSize() > 0 }, "nothing was recorded (the control)")
        settle(3)
        let written = Self.audioSize() / 2
        let key = try ask(first!)
        first!.stayForAsk(key)
        settle(0.5)
        XCTAssertTrue(sent(server, start, "no_ais_stay").isEmpty, "STAY went before the first status")
        try kill(&first)

        var next: AppModel? = try relaunch(server, id)
        XCTAssertEqual(next!.cards.first { $0.id == key }?.ask?.answer, .stayed, "the card's answer was not kept")
        XCTAssertTrue(wait(5) { self.sent(server, id, "no_ais_stay").count == 1 }, "the relaunch never sent his STAY")
        let stay = sent(server, id, "no_ais_stay")[0]
        XCTAssertEqual(stay["by"] as? String, "phone")
        XCTAssertEqual((stay["samples"] as? NSNumber)?.intValue, written, "STAY's `samples` after the relaunch: \(stay)")
        let heard = server.heard(id)
        let at = try XCTUnwrap(heard.firstIndex { $0.type == "no_ais_stay" })
        XCTAssertTrue(heard[..<at].filter { $0.type == "audio" }.isEmpty, "audio went before the STAY")
        server.send(["type": "event", "id": "e2", "kind": "no_ais_stay", "by": "phone", "samples": written], to: id)
        settle(0.5)
        XCTAssertEqual(sent(server, id, "no_ais_stay").count, 1, "STAY went twice")

        try kill(&next)
        let third = try relaunch(server, id, resumes: 2)
        settle(1)
        XCTAssertEqual(sent(server, id, "no_ais_stay").count, 1, "a STAY the server confirmed went again")
        third.endSession()
        server.stop(id)
    }

    /// *(the Merge Captain, Dec 3, 2:14 PM; found by the Chat Offer verifier)* A relaunch off the record with an ask
    /// still open and a question on its way: the relaunch closes the ask, as at the time it went off, and saves the
    /// feed, and that save must still list the question, so a crash before the next save never loses it. The state is
    /// the one a kill leaves between the engine saving a gate the server reported off (a viewer's pause) and the app
    /// closing the ask on the main queue; staged here by saving that gate after the kill.
    func testARelaunchOffTheRecordKeepsTheQuestionsOnTheirWay() throws {
        let server = try FakeServer()
        defer { server.close() }
        let id = "w15s-asking"
        var first: AppModel? = AppModel(config: config(server: server.url))
        first!.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        server.name(server.hellos[0], as: id)                // named, no `status`: the question waits
        XCTAssertTrue(wait(10) { first!.sessionID == id }, "the session was never named")
        let key = try ask(first!)
        XCTAssertTrue(first!.ask("Who funds this work?", on: nil), "the question was not asked")
        let ref = try XCTUnwrap(first!.asking.last?.ref)
        LocalSession.flushFeeds()
        XCTAssertEqual(LocalSession.feed(of: id).asking?.map(\.ref), [ref], "the question was not kept (the control)")
        try kill(&first)
        settle(0.5)
        let stored = try XCTUnwrap(LocalSession.all().first { $0.id == id }, "the session was not kept")
        stored.setGates(consented: true, offRecord: true)     // the server's off, saved; the app gone before the close

        let next = AppModel(config: config(server: server.url))
        next.launched()
        XCTAssertEqual(next.screen, .leftOpen, "the relaunch did not show the session left open")
        next.resumeLeftOpen()
        XCTAssertFalse(next.onRecord, "the relaunch was not off the record (the control)")
        XCTAssertTrue(next.closed.contains(key), "the ask left open was not closed (the control)")
        LocalSession.flushFeeds()                             // what a crash now would leave
        XCTAssertEqual(LocalSession.feed(of: id).asking?.map(\.ref), [ref],
                       "the relaunch's save dropped the question on its way")
        XCTAssertEqual(next.asking.map(\.ref), [ref], "the relaunch did not keep the question on its way")
        XCTAssertTrue(wait(10) {
            server.greetings.contains { $0["type"] as? String == "resume" && $0["session_id"] as? String == id }
        }, "the relaunch never said hello")
        server.send(["type": "resumed", "session_id": id, "next_sample": 0, "paused_spans": []], to: id)
        next.endSession()
        server.stop(id)
    }

    // MARK: helpers

    /// The phone's own ask, its card in view and the feed's guard past.
    private func ask(_ model: AppModel) throws -> String {
        model.noAIsAsked(NoAIsAsk(by: "phone", heard: "no ais in this session please", at: Clock.stamp()))
        let key = try XCTUnwrap(model.cards.first { $0.ask != nil }?.id, "the phone's own ask showed no card")
        model.feedMovedAt = nil
        return key
    }

    /// The app launched again: the session left open, RESUME, the server's `resumed` and `status` (`resumes`: which
    /// resume of `id` this is).
    private func relaunch(_ server: FakeServer, _ id: String, resumes: Int = 1) throws -> AppModel {
        let model = AppModel(config: config(server: server.url))
        model.launched()
        XCTAssertEqual(model.screen, .leftOpen, "the relaunch did not show the session left open")
        model.resumeLeftOpen()
        XCTAssertTrue(wait(10) {
            server.greetings.filter { $0["type"] as? String == "resume" && $0["session_id"] as? String == id }.count
                >= resumes
        }, "the relaunch never said hello")
        server.send(["type": "resumed", "session_id": id, "next_sample": 0, "paused_spans": []], to: id)
        server.status(id)
        XCTAssertTrue(wait(5) { model.link == .live }, "the resumed link never came up")
        return model
    }

    private func config(server: URL) -> LaunchConfig {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.badge = false
        config.words = .off
        config.server = server
        config.input = .file(room)
        return config
    }

    private func sent(_ server: FakeServer, _ start: String, _ type: String) -> [[String: Any]] {
        server.messages(from: start).filter { $0["type"] as? String == type }
    }

    private func kill(_ model: inout AppModel?) throws {
        weak var gone = model
        model = nil
        XCTAssertTrue(wait(5) { gone == nil }, "the killed model stayed in memory")
    }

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
