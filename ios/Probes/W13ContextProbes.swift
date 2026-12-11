import AVFoundation
import XCTest

/// (w13) The review's item 6 (A6): a card of an earlier session keeps the lines said around it. Two sessions run as the
/// phone runs them, on a server that only names and stops them (`FakeServer`); the lines and cards come in through the
/// model as the engine hands them over. Session A's lines and cards, End, then session B with its own lines and a card
/// of the same id: on A's cards' pages the lines said just before are A's, and the line that named A's person is A's.
@MainActor
final class W13ContextProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        // (w12) Recorders are one list for the whole process: one left by another probe would be taken up by this
        // probe's Start (ended, and counted among `finishing` against a server long closed).
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w13-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 30)
    }

    override func tearDown() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    func testAnEarlierSessionsCardKeepsItsOwnLines() throws {
        let server = try FakeServer()
        defer { server.close() }
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.server = server.url
        config.input = .file(room)
        let model = AppModel(config: config)
        let base = Date().addingTimeInterval(-600)

        // Session A: five lines, a card after the third, a person named in the fifth.
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "session A never reached the server")
        server.name(server.hellos[0], as: "w13-a")
        XCTAssertTrue(wait(10) { model.sessionID == "w13-a" }, "session A was never named")
        let aLines = ["The tide tables were wrong all summer.", "Nobody checked them against the gauge.",
                      "Marta found the error in August.", "Then the harbour board asked us.",
                      "Ilse Varnholt runs the gauge now."]
        for (i, text) in aLines.enumerated() {
            try line(model, "t\(i + 1)", text, at: base.addingTimeInterval(Double(i) * 5))
        }
        try card(model, "c1", at: base.addingTimeInterval(11))          // after t3 (10 s), before t4 (15 s)
        try person(model, "c2", at: base.addingTimeInterval(20.5))      // just after t5 (20 s), which named her
        model.endSession()
        server.stop(server.hellos[0])
        XCTAssertTrue(wait(10) { model.screen == .start && model.finishing.isEmpty }, "session A never finished")

        // Session B: its own lines, later, and a card numbered c1 as A's was.
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 2 }, "session B never reached the server")
        server.name(server.hellos[1], as: "w13-b")
        XCTAssertTrue(wait(10) { model.sessionID == "w13-b" }, "session B was never named")
        let bLines = ["Welcome back to the second session.", "The budget comes first today."]
        for (i, text) in bLines.enumerated() {
            try line(model, "t\(i + 1)", text, at: base.addingTimeInterval(300 + Double(i) * 5))
        }
        try card(model, "c1", at: base.addingTimeInterval(306))
        XCTAssertEqual(model.feed.map(\.key), ["c1", "w13-a/c2", "w13-a/c1"], "the day: B's card, then A's")

        let aCard = try XCTUnwrap(model.card(for: "w13-a/c1"))
        XCTAssertEqual(CardBody.lines(before: 4, card: aCard, key: "w13-a/c1", model: model).map(\.text),
                       Array(aLines.prefix(3)), "an earlier session's card: the lines said just before it, in A")
        let aPerson = try XCTUnwrap(model.card(for: "w13-a/c2"))
        XCTAssertEqual(CardBody.lines(before: 1, card: aPerson, key: "w13-a/c2", model: model).last?.text,
                       aLines[4], "an earlier session's person: the line that named her, in A")
        let bCard = try XCTUnwrap(model.card(for: "c1"))
        XCTAssertEqual(CardBody.lines(before: 4, card: bCard, key: "c1", model: model).map(\.text), bLines,
                       "this session's card: its own lines, none of A's")

        model.endSession()
        server.stop(server.hellos[1])
        XCTAssertTrue(wait(10) { model.finishing.isEmpty }, "session B never finished")
    }

    // MARK: helpers

    private func receive(_ model: AppModel, _ message: [String: Any]) throws {
        model.received(try JSONSerialization.data(withJSONObject: message))
    }

    private func line(_ model: AppModel, _ id: String, _ text: String, at: Date) throws {
        try receive(model, ["type": "transcript", "id": id, "text": text, "audio_start": 0, "audio_end": 4,
                            "emitted_at": Clock.stamp(at)])
    }

    private func card(_ model: AppModel, _ id: String, at: Date) throws {
        try receive(model, ["type": "card", "id": id, "kind": "fact", "text": "The gauge was moved in June.",
                            "emitted_at": Clock.stamp(at)])
    }

    private func person(_ model: AppModel, _ id: String, at: Date) throws {
        try receive(model, ["type": "card", "id": id, "kind": "person", "text": "Ilse Varnholt", "heard": "mentioned",
                            "emitted_at": Clock.stamp(at),
                            "person": ["slug": "ilse", "name": "Ilse Varnholt", "one_line": "Runs the tide gauge."]])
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
