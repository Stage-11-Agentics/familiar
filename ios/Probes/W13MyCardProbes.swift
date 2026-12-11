import AVFoundation
import XCTest

/// *(w13 My Card)* The card he leaves (MY CARD on the record) goes on the session's own link, after the audio recorded
/// before it, and again on every new link until the server answers its ref; it is on disk for a relaunch; his own tap
/// off the record drops what waits (the review of 9e134f3: M2, M3, M5, M6). Against `FakeServer`, with the tone as
/// the room.
final class W13MyCardProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w13-card-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 60)
    }

    override func tearDown() {
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    @MainActor func testACardLeftGoesBehindItsAudioAndAgainUntilAnswered() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && model.capturing }, "the session never started")
        settle(1.5)
        let id = server.hellos[0]
        server.name(id, as: "w13-card")
        server.status(id)
        model.openLeave(with: "  Mara   Lin ")
        model.leave.close()
        XCTAssertTrue(wait(10) { server.heard(id).contains { $0.type == "leave" } }, "the card left never went")
        let heard = server.heard(id)
        let at = try XCTUnwrap(heard.firstIndex { $0.type == "leave" })
        let ref = heard[at].ref
        let before = heard[..<at].filter { $0.type == "audio" }.reduce(0) { $0 + $1.count }
        XCTAssertGreaterThanOrEqual(before, Int(AudioCapture.sampleRate), "the card left went after \(before) "
                                    + "samples, ahead of the audio recorded before it")
        XCTAssertFalse(ref.isEmpty)
        XCTAssertTrue(wait(5) { model.cardsLeftWaiting == 1 })
        let kept = try XCTUnwrap(LocalSession.unfinished()?.cardsLeft.first, "not on disk for a relaunch")
        XCTAssertEqual(kept.ref, ref)
        XCTAssertEqual(kept.with, "Mara Lin")
        XCTAssertEqual(kept.tz, TimeZone.current.identifier)
        XCTAssertNotNil(Clock.parse(kept.at))

        // No answer, and the link drops: it goes again on the next one (a `resume` of the named session), same ref.
        let named = "w13-card"
        server.drop(id)
        XCTAssertTrue(wait(15) { server.hellos.count >= 2 }, "the app never came back")
        reopen(server, named)
        XCTAssertTrue(wait(10) { server.heard(named).contains { $0.type == "leave" && $0.ref == ref } },
                      "the card left was not sent again on the new link")

        // Answered: never sent again, on this link or the next.
        server.send(#"{"type":"leave","ref":"\#(ref)","kept":true}"#, to: named)
        XCTAssertTrue(wait(5) { model.cardsLeftWaiting == 0 }, "the answer did not settle it")
        XCTAssertEqual(LocalSession.unfinished()?.cardsLeft.count, 0)
        let sent = server.heard(named).filter { $0.type == "leave" }.count
        server.drop(named)
        XCTAssertTrue(wait(15) { server.hellos.count >= 3 })
        reopen(server, named)
        settle(2)
        XCTAssertEqual(server.heard(named).filter { $0.type == "leave" }.count, sent, "an answered card left went again")

        // Off the record by his own tap: what waits is dropped; off the record, an open records nothing.
        server.drop(named)
        settle(0.5)
        model.openLeave()
        model.leave.close()
        XCTAssertTrue(wait(5) { model.cardsLeftWaiting == 1 })
        model.toggleRecord()
        XCTAssertTrue(wait(5) { model.cardsLeftWaiting == 0 }, "going off the record kept a card left waiting")
        model.openLeave()
        model.leave.close()
        settle(0.5)
        XCTAssertEqual(model.cardsLeftWaiting, 0, "an open off the record was recorded")
        XCTAssertEqual(LocalSession.unfinished()?.cardsLeft.count, 0)
    }

    /// *(The verifier's MC4, 11:25 AM)* A card left offline, inside a pause the panel made that the phone learns of only
    /// when the link comes back (`paused_spans`): he was off the record when he left it, so it goes with the span's
    /// audio and is never sent. A card left after that pause is kept, and carries its place (`sample`).
    @MainActor func testACardLeftInsideAPauseLearnedLaterIsDropped() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && model.capturing }, "the session never started")
        let named = "w13-pause", first = server.hellos[0]   // the first link is known by its start id
        server.name(first, as: named)
        server.status(first)
        settle(1.0)
        server.drop(first)
        settle(1.5)
        let paused = Date()
        settle(1.0)
        model.openLeave()
        model.leave.close()
        XCTAssertTrue(wait(5) { model.cardsLeftWaiting == 1 })
        settle(1.0)
        let back = Date()
        settle(1.5)
        model.openLeave()
        model.leave.close()
        XCTAssertTrue(wait(5) { model.cardsLeftWaiting == 2 })
        let after = try XCTUnwrap(LocalSession.unfinished()?.cardsLeft.last)
        XCTAssertTrue(wait(15) { server.hellos.count >= 2 }, "the app never came back")
        let spans = #"[{"from":"\#(Clock.stamp(paused))","to":"\#(Clock.stamp(back))"}]"#
        server.send(#"{"type":"resumed","session_id":"\#(named)","next_sample":0,"paused_spans":\#(spans)}"#, to: named)
        server.status(named)
        XCTAssertTrue(wait(5) { model.cardsLeftWaiting == 1 }, "a card left inside the pause was kept")
        XCTAssertEqual(LocalSession.unfinished()?.cardsLeft.map(\.ref), [after.ref])
        XCTAssertTrue(wait(10) { server.heard(named).contains { $0.type == "leave" && $0.ref == after.ref } },
                      "the card left after the pause never went")
        settle(1.0)
        XCTAssertEqual(server.heard(named).filter { $0.type == "leave" }.map(\.ref), [after.ref],
                       "the card left inside the pause was sent")
        let moved = try XCTUnwrap(LocalSession.unfinished()?.cardsLeft.first)
        XCTAssertLessThan(moved.sample, after.sample, "its place did not move with the cut")
        XCTAssertEqual(server.heard(named).first { $0.type == "leave" }?.sample, moved.sample,
                       "it went without its place, or with its place before the cut")
    }

    // MARK: helpers

    /// A `resume` of the named session answered as a server does: `resumed` from the start, then the gate on.
    @MainActor private func reopen(_ server: FakeServer, _ named: String) {
        server.send(#"{"type":"resumed","session_id":"\#(named)","next_sample":0,"paused_spans":[]}"#, to: named)
        server.status(named)
    }

    /// Silent, no words, the server given, and the tone as the room.
    private func config(server: URL) -> LaunchConfig {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.server = server
        config.input = .file(room)
        return config
    }

    private static func endEveryRecorder() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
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
