import AVFoundation
import XCTest

/// W10 Relaunch. A3 at 2d14def: End waited on the engine's queue behind the input's close for over 3 s, the app was
/// killed meanwhile, and the next launch resumed the session he had ended as a live one, recording into it. Then the
/// Familiar Captain's four (Dec 1): (A) End never waits for the audio system; (B) the relaunch probe uses an input
/// that exists, so it can catch an input opened for an ended session; (C) an ended session waiting for its server
/// never holds up a new Start; (D) End holds a background task until the server confirms it.
final class W10Probes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w10-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 30)
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    /// Silent, no words, a server nothing listens on unless one is given (the recording begins at Start, link or no
    /// link), and the tone as the room.
    private func config(server: URL = URL(string: "ws://127.0.0.1:9/ws")!) -> LaunchConfig {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.server = server
        config.input = .file(room)
        return config
    }

    /// (A) The audio system stuck (its queue held) while the session opens its input: End still returns at once, and
    /// the End is on disk when it does.
    @MainActor func testEndNeverWaitsForTheAudioSystem() throws {
        let stuck = DispatchSemaphore(value: 0)
        AudioCapture.lifecycle.async { _ = stuck.wait(timeout: .now() + 8) }
        defer { stuck.signal() }
        let model = AppModel(config: config())
        model.startSession()
        settle(0.5)   // the engine has asked for its input by now, and the audio system has not answered
        let tapped = Date()
        model.endSession()
        let took = Date().timeIntervalSince(tapped)
        XCTAssertLessThan(took, 1, String(format: "End waited %.1f s for the audio system: a swipe-away meanwhile "
                                          + "loses it", took))
        let stored = Self.stored()
        XCTAssertEqual(stored.count, 1)
        XCTAssertNotNil(stored.first?["end_sample"], "End was not on disk when the tap returned")
    }

    /// (B) The input exists and opens (the control: `capturing`, on a live session whose end the server then
    /// confirms), so a launch that opened it for an ended session would be caught: a session ended but not confirmed,
    /// as a kill right after End leaves it, finishes unseen at the next launch and never asks for an input. One engine
    /// per recording throughout.
    @MainActor func testAnEndedSessionNeverOpensTheInputAgain() throws {
        let server = try FakeServer()
        defer { server.close() }
        let first = AppModel(config: config(server: server.url))
        first.startSession()
        XCTAssertTrue(wait(10) { first.capturing }, "the control failed: the input never opened for a live session")
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the control session never reached the server")
        first.endSession()
        server.stop(server.hellos[0])
        XCTAssertTrue(wait(10) { Self.stored().allSatisfy { $0["stopped_at"] != nil } && first.finishing.isEmpty },
                      "the control session never finished once its server confirmed the end")

        do {   // the ended session the kill left: on disk, no engine
            let ended = try LocalSession.begin(startID: "w10-ended", server: URL(string: "ws://127.0.0.1:9/ws")!,
                                               realm: .personal, mode: .casual, agent: "gregorovich", consented: true,
                                               offRecord: false)
            try ended.append(Data(count: Int(AudioCapture.sampleRate) * 2))
            ended.markEnd(at: ended.samplesWritten)
        }
        let next = AppModel(config: config())
        next.launched()
        settle(0.2)
        XCTAssertEqual(next.screen, .start, "the next launch showed the session he ended")
        XCTAssertNil(next.sessionID)
        XCTAssertEqual(next.finishing.count, 1, "the next launch did not take up the ended session to finish it")
        let finishing = try XCTUnwrap(next.finishing.first)
        settle(1.5)
        XCTAssertEqual(finishing.inputOpenCount, 0, "the next launch asked for an input for a session he ended")
        XCTAssertFalse(next.capturing)
    }

    /// (C) End with no answer from the server: the start screen shows at once, and a new session starts and records
    /// on its own recording. Its `start` waits until the server has named the ended session, so the server names them
    /// in the order they began (its newest is the live one). When the server confirms the first end, it finishes
    /// unseen and the new session goes on.
    @MainActor func testAnEndedSessionNeverHoldsUpANewStart() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the first session never reached the server")
        let firstStart = server.hellos[0]
        model.endSession()
        XCTAssertTrue(wait(1) { model.screen == .start }, "End held the screen on the ended session")

        model.startSession()
        XCTAssertEqual(model.screen, .live, "a new Start waited for the ended session")
        XCTAssertTrue(wait(10) { model.capturing }, "the new session never opened its input")
        let stored = Self.stored()
        XCTAssertEqual(stored.count, 2, "want two recordings, the ended one and the new one")
        XCTAssertEqual(stored.filter { $0["end_sample"] != nil }.map { $0["start_id"] as? String }, [firstStart])

        settle(1)
        XCTAssertEqual(server.hellos, [firstStart], "the new session's start went before the ended one was named")
        server.name(firstStart, as: "w10-first")
        XCTAssertTrue(wait(10) { server.hellos.count == 2 },
                      "the new session's start never went once the ended session was named")

        server.stop(firstStart)
        XCTAssertTrue(wait(10) {
            Self.stored().contains { $0["start_id"] as? String == firstStart && $0["stopped_at"] != nil }
        }, "the ended session never finished once its server confirmed")
        let second = try XCTUnwrap(Self.stored().first { $0["start_id"] as? String != firstStart })
        XCTAssertNil(second["stopped_at"], "the new session ended with the old one")
        XCTAssertNil(second["end_sample"])
        XCTAssertTrue(model.finishing.isEmpty)
        XCTAssertEqual(model.screen, .live, "the old session's finish changed the new session's screen")
        XCTAssertTrue(model.capturing)
    }

    /// (D) End asks iOS for time to finish (he may lock the phone at once) and gives it back once the server has
    /// confirmed the end.
    @MainActor func testEndHoldsBackgroundTimeUntilTheServerConfirms() throws {
        let server = try FakeServer()
        defer { server.close() }
        let time = CountedTime()
        let model = AppModel(config: config(server: server.url), background: time)
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        XCTAssertEqual(time.begun, 0)
        model.endSession()
        XCTAssertEqual(time.begun, 1, "End asked iOS for no time to finish the end")
        XCTAssertEqual(time.givenBack, 0, "the time was given back before the server confirmed the end")
        server.stop(server.hellos[0])
        XCTAssertTrue(wait(10) { time.givenBack == 1 }, "the time was never given back after the server confirmed")
        XCTAssertEqual(time.begun, 1)
    }

    // MARK: helpers

    /// Every stored session's `session.json`, as written.
    private static func stored() -> [[String: Any]] {
        let dirs = (try? FileManager.default.contentsOfDirectory(at: LocalSession.sessionsRoot,
                                                                 includingPropertiesForKeys: nil)) ?? []
        return dirs.compactMap { dir in
            (try? Data(contentsOf: dir.appendingPathComponent("session.json")))
                .flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
        }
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

/// Background time as the probes count it.
@MainActor
private final class CountedTime: BackgroundTime {
    private(set) var begun = 0
    private(set) var givenBack = 0

    func begin(_ name: String) -> @MainActor @Sendable () -> Void {
        begun += 1
        let given = Given()
        return { [weak self] in
            guard !given.done else { return }
            given.done = true
            self?.givenBack += 1
        }
    }

    @MainActor
    private final class Given {
        var done = false
    }
}
